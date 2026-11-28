#!/usr/bin/env python3
"""Build the "Emerging Research 2026" deck from the field-colored micro scatterplots.

Starts from references/10.3_DENSO_UTokyo_Briefing_v2.pptx to reuse its design
(title slide, data-and-methods process figure, figure-slide frame) and removes all
other content. Slides:
  1      title
  2      data and methods (OpenAlex process row of the reference, with counts)
  3-16   the 14 charts of charts/micro_field_scatterplots.R, one per slide:
         all fields (citations, normalized citations), then each field from most
         to fewest clusters (citations, then normalized citations)

Inputs (run micro_field_scatterplots.R and enrich_cluster_profile.py first):
  micro/cluster_profile_micro.csv, micro/fig_scatter_micro_field_*.png,
  micro/by_field/*.png under 06-subquery_reports/excel/snapshot_{SNAPSHOT}_{QUERY}/{SUBQUERY}/

Requires python-pptx (not in requirements.txt):
  python charts/build_emerging_deck.py --out "<path>/Emerging Research 2026.pptx"
"""

from __future__ import annotations

import argparse
import copy
from pathlib import Path

import pandas as pd
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "references" / "10.3_DENSO_UTokyo_Briefing_v2.pptx"
SNAPSHOT, QUERY = "2026-06-26", "q20260629"
SUBQUERY = "filters_ave_py_ge_2023_and_recency_py_ge_0_5_and_size_50-20261120"

NAVY = RGBColor(0x1E, 0x27, 0x61)
INK = RGBColor(0x1F, 0x24, 0x30)
GREY = RGBColor(0x8A, 0x8A, 0x86)
RED = RGBColor(0xE0, 0x1B, 0x22)
FONT = "Arial"

# Same colors as charts/micro_field_scatterplots.R, as rendered at alpha 0.7 on white.
FIELD_SWATCH = {
    "engineering_and_technology": "A7B0B7",
    "medical_and_health_sciences": "71B2FD",
    "social_sciences": "FCA96F",
    "natural_sciences": "ABE0CA",
    "agricultural_and_veterinary_sciences": "546F63",
    "humanities_and_arts": "F3F277",
}
FIELD_NAME = {
    "engineering_and_technology": "Engineering and technology",
    "medical_and_health_sciences": "Medical and health sciences",
    "social_sciences": "Social sciences",
    "natural_sciences": "Natural sciences",
    "agricultural_and_veterinary_sciences": "Agricultural and veterinary sciences",
    "humanities_and_arts": "Humanities and arts",
}
MAX_NOISE, MAX_NONRESEARCH = 30, 30  # same defaults as the R charts

SOURCE_FIG = (
    "Source: OpenAlex snapshot 2026-06-26 (query q20260629). Bubble size = papers; labels = LLM short names; "
    "{extra}"
)


# ----------------------------------------------------------------------------- helpers
def delete_slides_after(prs: Presentation, keep: int) -> None:
    sld_ids = prs.slides._sldIdLst
    for sld_id in list(sld_ids)[keep:]:
        prs.part.drop_rel(sld_id.get(qn("r:id")))
        sld_ids.remove(sld_id)


def delete_slide(prs: Presentation, index: int) -> None:
    sld_ids = prs.slides._sldIdLst
    sld_id = list(sld_ids)[index]
    prs.part.drop_rel(sld_id.get(qn("r:id")))
    sld_ids.remove(sld_id)


def shape(slide, name):
    for s in slide.shapes:
        if s.name == name:
            return s
    raise KeyError(name)


def remove(shp) -> None:
    shp._element.getparent().remove(shp._element)


def set_text(shp, text: str) -> None:
    """Replace a shape's text, keeping the first run's formatting. '\n' starts a new paragraph."""
    tf = shp.text_frame
    p0 = tf.paragraphs[0]
    r0 = copy.deepcopy(p0.runs[0]._r) if p0.runs else None
    txbody = tf._txBody
    for p in list(txbody.findall(qn("a:p")))[1:]:
        txbody.remove(p)
    for r in list(p0._p.findall(qn("a:r"))) + list(p0._p.findall(qn("a:br"))):
        p0._p.remove(r)
    lines = text.split("\n")
    for i, line in enumerate(lines):
        p = p0._p if i == 0 else copy.deepcopy(p0._p)
        if i > 0:
            for r in list(p.findall(qn("a:r"))):
                p.remove(r)
            txbody.append(p)
        r = copy.deepcopy(r0)
        r.find(qn("a:t")).text = line
        end = p.find(qn("a:endParaRPr"))
        if end is not None:
            end.addprevious(r)
        else:
            p.append(r)


def add_text(slide, x, y, w, h, runs, *, align=PP_ALIGN.LEFT, name=None, space_after=0):
    """runs: list of paragraphs; each paragraph is a list of (text, size, bold, color)."""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, para in enumerate(runs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        if space_after:
            p.space_after = Pt(space_after)
        for text, size, bold, color in para:
            r = p.add_run()
            r.text = text
            f = r.font
            f.name, f.size, f.bold, f.color.rgb = FONT, Pt(size), bold, color
    return tb


def add_swatch(slide, x, y, size, hex_color):
    from pptx.enum.shapes import MSO_SHAPE

    sq = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(size), Inches(size))
    sq.fill.solid()
    sq.fill.fore_color.rgb = RGBColor.from_string(hex_color)
    sq.line.fill.background()
    sq.shadow.inherit = False
    return sq


def set_notes(slide, text: str, template_slide=None) -> None:
    """Write speaker notes. The reference's notes master has no body placeholder, so new
    slides get one copied from a notes page that has it (template_slide)."""
    ns = slide.notes_slide
    if ns.notes_text_frame is None:
        src = template_slide.notes_slide
        body = next(sp for sp in src.placeholders if sp.placeholder_format.type is not None
                    and "BODY" in str(sp.placeholder_format.type))
        ns.shapes._spTree.append(copy.deepcopy(body._element))
    ns.notes_text_frame.text = text


def fmt(n) -> str:
    return f"{int(n):,}"


# ----------------------------------------------------------------------------- data
def load_fronts(micro_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    d = pd.read_csv(micro_dir / "cluster_profile_micro.csv")
    excluded = (
        (d["repository_noise"] >= MAX_NOISE)
        | (d["nonresearch_noise"] >= MAX_NONRESEARCH)
        | (d["manual_exclusion"].fillna("").str.strip() != "")
    )
    kept = d[~excluded].copy()
    kept["x"] = kept["ave_py_exact"].fillna(kept["ave_py"])
    return d, kept


# ----------------------------------------------------------------------------- slides
def build_title(slide) -> None:
    set_text(shape(slide, "TextBox 2"), "Emerging Research 2026")
    shape(slide, "TextBox 3").top = Inches(3.0)
    set_text(
        shape(slide, "TextBox 3"),
        "1,211 emerging research fronts in OpenAlex: topics whose papers are mostly from 2023 onwards",
    )
    set_text(shape(slide, "TextBox 4"), "The University of Tokyo  ·  November 2026  ·  Draft for discussion")
    slide.notes_slide.notes_text_frame.text = (
        "Emerging research fronts are small citation-based clusters of papers (micro clusters) whose papers "
        "are recent: average publication year 2023 or later, at least half of the papers from 2024 onwards, "
        "and at least 50 papers. Source: OpenAlex snapshot 2026-06-26."
    )


def build_methods(slide, d: pd.DataFrame, kept: pd.DataFrame) -> None:
    set_text(shape(slide, "Title"), "Data and methods: from 510 million records to 1,211 emerging fronts")

    # Remove the patent row, semantic matching and the domain-mapping step.
    for n in ["TextBox 42", "Magnetic Disk 45", "TextBox 46", "Multidocument 47", "TextBox 48", "Connector 27",
              "Picture 50", "TextBox 51", "Connector 30", "Picture 53", "TextBox 54", "Connector 33",
              "TextBox 34", "Method heatmap", "TextBox 36", "Picture 40", "TextBox 44"]:
        remove(shape(slide, n))
    for s in [s for s in slide.shapes if s.name in ("Connector 37", "Connector 21")]:
        # Two 'Connector 37' (patent arrow, diagonal) and two 'Connector 21' (last OpenAlex arrows).
        if s.name == "Connector 37" or Emu(s.left).inches > 9:
            remove(s)

    # Re-lay the OpenAlex process row across the slide width.
    header = shape(slide, "TextBox 4")
    header.top = Inches(1.15)
    steps = [  # (icon shape, label shape, incoming connector)
        ("Magnetic Disk 5", "TextBox 6", None),
        ("Picture 7", "TextBox 8", "Connector 9"),
        ("Picture 10", "TextBox 11", "Connector 12"),
        ("Picture 13", "TextBox 14", "Connector 15"),
        ("Picture 16", "TextBox 17", "Connector 18"),
        ("Picture 19", "TextBox 20", "Connector 21"),
    ]
    icon_top, gap = 1.72, 2.08
    centers = [1.45 + i * gap for i in range(len(steps))]
    for i, (icon_n, label_n, conn_n) in enumerate(steps):
        icon, label = shape(slide, icon_n), shape(slide, label_n)
        cx = centers[i]
        w = Emu(icon.width).inches
        h = Emu(icon.height).inches
        icon.left = Inches(cx - w / 2)
        icon.top = Inches(icon_top + (0.85 - h) / 2)
        label.width = Inches(1.95)
        label.left = Inches(cx - 0.975)
        label.top = Inches(2.66)
        if conn_n:
            conn = shape(slide, conn_n)
            x0 = centers[i - 1] + 0.525 + 0.18
            x1 = cx - 0.525 - 0.18
            conn.left, conn.width = Inches(x0), Inches(x1 - x0)
            conn.top, conn.height = Inches(icon_top + 0.425), 0
    set_text(shape(slide, "TextBox 8"), "Selection and\ncitation network")
    set_text(shape(slide, "TextBox 20"), "Emerging front\ndetection")

    n_fronts = len(d)
    stats = [
        ("510,372,821", "records, full June snapshot: all types (incl. preprints, theses) and languages"),
        ("146,777,398", "records 1990–2026, English, typed 'article' by OpenAlex"),
        ("79,963,281", "papers in the largest connected component"),
        ("124 · 2,510", "macro · meso clusters (Louvain)"),
        ("191,299", "micro clusters (research topics)"),
        (fmt(n_fronts), "emerging fronts"),
    ]
    for i, (num, sub) in enumerate(stats):
        cx = centers[i]
        color = RED if i == len(stats) - 1 else NAVY
        add_text(slide, cx - 1.0, 3.3, 2.0, 0.34, [[(num, 17, True, color)]], align=PP_ALIGN.CENTER,
                 name=f"Count {i + 1}")
        add_text(slide, cx - 0.98, 3.68, 1.96, 0.62, [[(sub, 10, False, INK)]], align=PP_ALIGN.CENTER,
                 name=f"Count label {i + 1}")

    # Table: 3 columns (drop the row-label column and the second body row).
    gf = shape(slide, "Table 39")
    tbl = gf._element.find(".//" + qn("a:tbl"))
    grid = tbl.find(qn("a:tblGrid"))
    grid.remove(grid.findall(qn("a:gridCol"))[0])
    rows = tbl.findall(qn("a:tr"))
    tbl.remove(rows[2])
    for tr in rows[:2]:
        tr.remove(tr.findall(qn("a:tc"))[0])
    col_w = [Inches(3.6), Inches(4.6), Inches(4.13)]
    for gc, w in zip(grid.findall(qn("a:gridCol")), col_w):
        gc.set("w", str(int(w)))
    gf.left, gf.top, gf.width = Inches(0.5), Inches(4.75), sum(col_w)
    table = gf.table
    n_papers = int(d["publications"].sum())
    n_shown = len(kept)
    excluded = n_fronts - n_shown
    head = ["Emerging fronts", "Quality review for the charts", "Fields, labels and axes"]
    body = [
        f"Micro clusters with average publication year ≥ 2023, ≥ 50% of papers from 2024 onwards "
        f"(recency ≥ 0.5) and ≥ 50 papers: {fmt(n_fronts)} fronts with {fmt(n_papers)} papers.",
        f"{excluded} fronts are not shown in the charts: 9 with ≥ 30% papers from repositories, preprint "
        f"servers or digests (Zenodo, figshare, arXiv, SSRN, Reactions Weekly), 2 with ≥ 30% non-research "
        f"items (conference abstracts), 4 after manual review (news, letters, an abstract issue). "
        f"{fmt(n_shown)} fronts are shown.",
        "Field: the most common of 6 fields among a front's papers (OpenAlex primary topic, 26 fields mapped "
        "to 6). Labels: short names written by an LLM from each front's keywords and 10 most-cited titles. "
        "Normalized citations: mean within-year citation percentile of the papers (0–1).",
    ]
    for j in range(3):
        set_text(table.cell(0, j), head[j])
        set_text(table.cell(1, j), body[j])
    rows = tbl.findall(qn("a:tr"))
    rows[0].set("h", str(int(Inches(0.42))))
    rows[1].set("h", str(int(Inches(1.2))))

    drop_unused_rels(slide)
    set_text(
        shape(slide, "Source"),
        "Sources: OpenAlex snapshot 2026-06-26 (query q20260629, emerging-fronts subquery of 2026-11-20); "
        "paper types for the quality review from the 2026-10-14 release.",
    )
    slide.notes_slide.notes_text_frame.text = (
        "Process: the full OpenAlex snapshot of 2026-06-26 (510,372,821 records of every type and language) is "
        "narrowed to English records typed 'article' and published 1990-2026 (146,777,398). Their citation "
        "network is built and its largest connected component (79,963,281 papers) is clustered with Louvain "
        "at three levels: 124 macro, 2,510 meso and 191,299 micro clusters. Emerging fronts are micro clusters "
        "with average publication year >= 2023, recency >= 0.5 and >= 50 papers (1,211). "
        "Before charting, 15 fronts were left out: their papers are mostly repository or preprint deposits, "
        "digest items, conference abstracts, news or letters rather than research articles. "
        "Field colors come from the OpenAlex primary topic of each paper; the front gets its most common field."
    )


def drop_unused_rels(slide) -> None:
    """Remove relationships (e.g. images of deleted pictures) the slide XML no longer uses,
    so their media is not saved."""
    xml = slide._element.xml
    for rid, rel in list(slide.part.rels.items()):
        if rel.is_external or "notesSlide" in rel.reltype or "slideLayout" in rel.reltype:
            continue
        if f'"{rid}"' not in xml:
            slide.part.drop_rel(rid)


def frame_from(base_slide, slide, title: str, source: str, number: int) -> None:
    """Copy title, source and slide-number boxes of the reference figure slide."""
    for n in ("Title", "Source", "Slide number"):
        el = copy.deepcopy(shape(base_slide, n)._element)
        slide.shapes._spTree.append(el)
    set_text(shape(slide, "Title"), title)
    set_text(shape(slide, "Source"), source)
    set_text(shape(slide, "Slide number"), str(number))


def panel(slide, kept: pd.DataFrame, fields: list[str] | None, kind: str) -> None:
    """Right-hand key-numbers panel. fields=None means all fields."""
    x, w = 10.2, 2.63
    g = kept if fields is None else kept[kept["field"].isin(fields)]
    n, total = len(g), len(kept)
    paras = [[(fmt(n), 40, True, NAVY)]]
    if fields is None:
        paras.append([("emerging fronts shown", 14, False, INK)])
        paras.append([(f"{fmt(g['publications'].sum())} papers", 12, False, GREY)])
    else:
        paras.append([("emerging fronts" if n != 1 else "emerging front", 14, False, INK)])
        pct = "<1%" if 0 < n / total < 0.005 else f"{n / total:.0%}"
        share = f"{pct} of {fmt(total)} · " if n else ""
        paras.append([(f"{share}{fmt(g['publications'].sum())} papers", 12, False, GREY)])
    add_text(slide, x, 1.25, w, 1.4, paras, name="Key number")

    y = 2.85
    if n == 0:
        add_text(slide, x, y, w, 2.5, [
            [("No front left after cleaning", 14, True, NAVY)],
            [("The only candidate, Search Provenance (334 papers), was a network of Zenodo deposits from one "
              "self-publishing project, not a research field.", 12, False, INK)],
        ], name="Panel text", space_after=6)
        return

    if fields is None and kind == "citations":
        add_text(slide, x, y, w, 0.3, [[("Fronts by field", 14, True, NAVY)]], name="Panel header")
        counts = kept["field"].value_counts()
        yy = y + 0.42
        for f in FIELD_NAME:
            add_swatch(slide, x, yy + 0.04, 0.16, FIELD_SWATCH[f])
            add_text(slide, x + 0.26, yy, w - 0.26 - 0.55, 0.42, [[(FIELD_NAME[f], 12, False, INK)]],
                     name=f"Field {f}")
            add_text(slide, x + w - 0.55, yy, 0.55, 0.3, [[(fmt(counts.get(f, 0)), 12, True, INK)]],
                     align=PP_ALIGN.RIGHT, name=f"Field count {f}")
            yy += 0.5
        return

    if kind == "citations":
        header = "Largest fronts (papers)"
        top = g.nlargest(3, "publications")
        items = [(r.short_name, fmt(r.publications)) for r in top.itertuples()]
        foot = f"Median average citations: {g['ave_citations'].median():.1f}"
    else:
        header = "Highest normalized citations"
        top = g.nlargest(3, "yearly_rank_citations")
        items = [(r.short_name, f"{r.yearly_rank_citations:.2f}") for r in top.itertuples()]
        foot = f"Median normalized citations: {g['yearly_rank_citations'].median():.2f}"
    paras = [[(header, 14, True, NAVY)]]
    for name, val in items:
        paras.append([(f"{name}  ", 12, False, INK), (val, 12, True, INK)])
    paras.append([(foot, 12, False, GREY)])
    add_text(slide, x, y, w, 3.2, paras, name="Panel text", space_after=6)


def build_figure_slides(prs, base_index: int, micro_dir: Path, kept: pd.DataFrame) -> None:
    base = prs.slides[base_index]
    blank = base.slide_layout
    order = kept["field"].value_counts().reindex(list(FIELD_NAME), fill_value=0)
    order = sorted(FIELD_NAME, key=lambda f: (-order[f], list(FIELD_NAME).index(f)))
    charts = [("citations", "PY_x_citations", "average citations"), ("rank", "PY_x_rank", "normalized citations")]
    specs = [(None, kind, micro_dir / f"fig_scatter_micro_field_{stem}.png", label) for kind, stem, label in charts]
    for f in order:
        for kind, stem, label in charts:
            specs.append((f, kind, micro_dir / "by_field" / f"fig_scatter_micro_field_{stem}_{f}.png", label))

    number = base_index + 1
    for f, kind, png, label in specs:
        if not png.exists():
            raise FileNotFoundError(png)
        slide = prs.slides.add_slide(blank)
        n = len(kept) if f is None else int((kept["field"] == f).sum())
        who = f"All fields ({fmt(n)} fronts)" if f is None else f"{FIELD_NAME[f]} ({fmt(n)} fronts)"
        title = f"{who}: {label}"
        extra = "citations capped at 120 (triangles)." if kind == "citations" else "x = exact average publication year."
        frame_from(base, slide, title, SOURCE_FIG.format(extra=extra), number)
        pic = slide.shapes.add_picture(str(png), Inches(0.45), Inches(1.02), height=Inches(5.9))
        pic.name = f"Chart {kind} {f or 'all'}"
        pic._element.nvPicPr.cNvPr.set("descr", f"Scatterplot of emerging fronts ({label} vs. average publication "
                                                 f"year), {('all fields' if f is None else FIELD_NAME[f])}")
        panel(slide, kept, None if f is None else [f], kind)
        set_notes(slide, template_slide=base, text=(
            f"Each bubble is one emerging front (micro cluster); x = average publication year of its papers, "
            f"y = {'average citations per paper (capped at 120; triangles show the true value in brackets)' if kind == 'citations' else 'mean within-year citation percentile of its papers (0-1)'}; "
            f"bubble size = papers; color = field. Axes and bubble sizes are the same on every chart, so the "
            f"charts can be compared directly. Labels are LLM short names for a selection of fronts."
        ))
        number += 1
    delete_slide(prs, base_index)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--micro-dir", default=str(ROOT / "06-subquery_reports" / "excel" /
                                               f"snapshot_{SNAPSHOT}_{QUERY}" / SUBQUERY / "micro"))
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    micro_dir = Path(args.micro_dir)

    d, kept = load_fronts(micro_dir)
    prs = Presentation(str(REFERENCE))
    delete_slides_after(prs, 3)
    prs.core_properties.title = "Emerging Research 2026"
    prs.core_properties.subject = "Emerging research fronts in OpenAlex (snapshot 2026-06-26)"
    build_title(prs.slides[0])
    build_methods(prs.slides[1], d, kept)
    build_figure_slides(prs, 2, micro_dir, kept)
    prs.save(args.out)
    print(f"[save] {args.out} ({len(prs.slides)} slides)")


if __name__ == "__main__":
    main()
