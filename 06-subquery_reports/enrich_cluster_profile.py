#!/usr/bin/env python3
"""Add old cluster names and the inferred science field to micro/cluster_profile.xlsx.

Inputs:
- micro/cluster_profile.xlsx written by generate_subquery_excel_report.py
  (rewritten in place; a one-time copy is kept as cluster_profile.orig.xlsx)
- {subquery_base}cluster_fields/ written by infer_cluster_fields.py
- {subquery_base}cluster_quality/ written by scan_cluster_quality.py (optional;
  gives `repository_noise`)
- cluster_exclusions.csv (optional): clusters left out by hand, with a reason
  (`manual_exclusion` column; blank when kept)
- optionally, cluster_names/ of another subquery with the same micro clusters
  (--old-names-subquery), added as old_short_name / old_name / old_description

Columns added to the `micro` sheet, right after `description`:
  field, field_share, old_short_name, old_name, old_description, repository_noise,
  nonresearch_noise, manual_exclusion
(repository_noise = % of the cluster's papers from deposit repositories,
preprint servers or banned sources; nonresearch_noise = % of its papers whose type in
the newer OpenAlex release is not research (letter, editorial, news, conference
abstract, ...), see noise_sources.py; existing values are not changed)
and at the end:
  field_2nd, field_2nd_share, openalex_field, openalex_field_share

Also writes micro/cluster_profile_micro.csv (the enriched micro sheet plus
ave_py_exact) for the R charts, since readxl is not installed.
Re-running is safe: added columns are dropped and rebuilt.
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import awswrangler as wr
import pandas as pd

from common_config import resolve_paths

ROOT = Path(__file__).resolve().parent
OLD_COLS = ["old_short_name", "old_name", "old_description"]
FIELD_MAIN = ["field", "field_share"]
NOISE_COLS = ["repository_noise", "nonresearch_noise"]
EXCLUSION_COLS = ["manual_exclusion"]
EXCLUSIONS_CSV = ROOT / "cluster_exclusions.csv"
FIELD_EXTRA = ["field_2nd", "field_2nd_share", "openalex_field", "openalex_field_share"]


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--snapshot", default=None)
    p.add_argument("--query", default=None)
    p.add_argument("--subquery", default=None)
    p.add_argument(
        "--old-names-subquery",
        default=None,
        help="Subquery whose cluster_names become old_* columns (must cover the same micro clusters).",
    )
    return p.parse_args()


def write_workbook(path: Path, sheets: dict[str, pd.DataFrame]) -> None:
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for name, df in sheets.items():
            df.to_excel(writer, sheet_name=name, index=False)
            ws = writer.sheets[name]
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions


def main() -> None:
    args = parse_args()
    paths = resolve_paths(snapshot=args.snapshot, query=args.query, subquery=args.subquery)
    micro_dir = ROOT / "excel" / f"snapshot_{paths.snapshot}_{paths.query}" / paths.subquery / "micro"
    xlsx = micro_dir / "cluster_profile.xlsx"
    backup = micro_dir / "cluster_profile.orig.xlsx"
    if not backup.exists():
        shutil.copy2(xlsx, backup)
        print(f"[backup] {backup}")

    sheets = pd.read_excel(xlsx, sheet_name=None)
    micro = sheets["micro"]
    micro = micro.drop(columns=[c for c in OLD_COLS + FIELD_MAIN + FIELD_EXTRA + NOISE_COLS + EXCLUSION_COLS if c in micro.columns])
    n0 = len(micro)

    fields = wr.s3.read_parquet(f"{paths.subquery_base}cluster_fields/")
    micro = micro.merge(fields[["micro_cluster"] + FIELD_MAIN + FIELD_EXTRA], on="micro_cluster", how="left")
    print(f"[merge] field: {micro['field'].notna().sum():,}/{n0:,} clusters")

    added = list(FIELD_MAIN)
    if args.old_names_subquery:
        old_path = f"{paths.subqueries_root}{args.old_names_subquery}/cluster_names/"
        old = wr.s3.read_parquet(old_path)[["micro_cluster", "short_name", "name", "description"]]
        old = old.drop_duplicates("micro_cluster").rename(
            columns={"short_name": "old_short_name", "name": "old_name", "description": "old_description"}
        )
        missing = set(micro["micro_cluster"]) - set(old["micro_cluster"])
        if missing:
            raise RuntimeError(f"{len(missing)} micro clusters have no old name in {old_path}")
        micro = micro.merge(old, on="micro_cluster", how="left")
        added += OLD_COLS
        print(f"[merge] old names from {old_path}")

    try:
        quality = wr.s3.read_parquet(f"{paths.subquery_base}cluster_quality/")
        quality = quality[["micro_cluster", "noise_share"] + (["nonresearch_share"] if "nonresearch_share" in quality else [])]
        micro = micro.merge(quality, on="micro_cluster", how="left")
        micro["repository_noise"] = (micro.pop("noise_share") * 100).round(1)
        added.append("repository_noise")
        print(f"[merge] repository_noise: {micro['repository_noise'].notna().sum():,}/{n0:,} clusters")
        if "nonresearch_share" in micro:
            micro["nonresearch_noise"] = (pd.to_numeric(micro.pop("nonresearch_share"), errors="coerce") * 100).round(1)
            added.append("nonresearch_noise")
            print(f"[merge] nonresearch_noise: {micro['nonresearch_noise'].notna().sum():,}/{n0:,} clusters")
    except Exception as exc:
        print(f"[warn] cluster_quality not available, repository_noise skipped: {exc}")

    if EXCLUSIONS_CSV.exists():
        ex = pd.read_csv(EXCLUSIONS_CSV, dtype={"micro_cluster": "int64"})
        ex = ex[(ex["snapshot"] == paths.snapshot) & (ex["query"] == paths.query) & (ex["subquery"] == paths.subquery)]
        unknown = set(ex["micro_cluster"]) - set(micro["micro_cluster"])
        if unknown:
            raise RuntimeError(f"cluster_exclusions.csv lists micro clusters not in this subquery: {sorted(unknown)}")
        reasons = dict(zip(ex["micro_cluster"], ex["reason"]))
        micro["manual_exclusion"] = micro["micro_cluster"].map(reasons).fillna("")
        added += EXCLUSION_COLS
        print(f"[merge] manual exclusions: {len(reasons)} clusters")

    assert len(micro) == n0, "row count changed during merge"
    cols = [c for c in micro.columns if c not in added + FIELD_EXTRA]
    pos = cols.index("description") + 1
    micro = micro[cols[:pos] + added + cols[pos:] + FIELD_EXTRA]

    sheets["micro"] = micro
    write_workbook(xlsx, sheets)
    print(f"[save] {xlsx}")

    csv = micro_dir / "cluster_profile_micro.csv"
    micro.merge(fields[["micro_cluster", "ave_py_exact"]], on="micro_cluster", how="left").to_csv(csv, index=False)
    print(f"[save] {csv}")


if __name__ == "__main__":
    main()
