#!/usr/bin/env python3
"""Infer a science field for each micro cluster of a subquery.

Each paper of a micro cluster gets the OpenAlex `primary_topic` field/subfield,
read from one of two sources (--field-source):
- nodes_snapshot: the step-01 parquet of --field-snapshot, which carries
  domain/field/subfield since 2026-11-27.
- jsonl (default): the raw OpenAlex JSONL in s3://openalex-works/snapshot/data/works/,
  read through an Athena table over `id` and `primary_topic` only
  (default.openalex_works_topics_{snapshot with underscores}). Used because
  the step-01 run on 2026-10-14 failed (S3 SlowDown); scans ~675 GB (~$3.4). OpenAlex fields are then
mapped to six science fields with `openalex_field_to_science_field.csv`, and the
cluster gets the field with the most papers.

The same run also recomputes the unrounded average publication year of each
cluster from the clustering snapshot (`ave_py` in cluster_report_micro is
rounded to one decimal), for plotting.

Output:
- S3:    {subquery_base}cluster_fields/   (parquet)
- local: 06-subquery_reports/excel/snapshot_{SNAPSHOT}_{QUERY}/{SUBQUERY}/micro/cluster_fields.csv
"""

from __future__ import annotations

import argparse
from pathlib import Path

import awswrangler as wr
import pandas as pd

from common_config import DEFAULT_STAGING, DEFAULT_WORKGROUP, resolve_paths

ROOT = Path(__file__).resolve().parent
DEFAULT_MAPPING = ROOT / "openalex_field_to_science_field.csv"
SCIENCE_FIELDS = [
    "agricultural_and_veterinary_sciences",
    "engineering_and_technology",
    "humanities_and_arts",
    "medical_and_health_sciences",
    "natural_sciences",
    "social_sciences",
]

NODES_SNAPSHOT_DDL = """
CREATE EXTERNAL TABLE IF NOT EXISTS nodes_snapshot (
    id string,
    doi string,
    title string,
    abstract string,
    language string,
    type_openalex string,
    type_crossref string,
    citations bigint,
    publication_source string,
    countries array<string>,
    institutions array<string>,
    institutions_ror array<string>,
    institutions_type array<string>,
    authors array<string>,
    domain_id int,
    `domain` string,
    field_id int,
    `field` string,
    subfield_id int,
    `subfield` string
)
PARTITIONED BY (publication_year int)
STORED AS PARQUET
LOCATION 's3://openalex-results/snapshot_{snapshot}/nodes_snapshot/'
""".strip()


JSONL_TOPICS_DDL = """
CREATE EXTERNAL TABLE IF NOT EXISTS {table} (
    id string,
    primary_topic struct<
        subfield: struct<display_name: string>,
        field: struct<display_name: string>
    >
)
PARTITIONED BY (updated_date string)
ROW FORMAT SERDE 'org.openx.data.jsonserde.JsonSerDe'
WITH SERDEPROPERTIES ('ignore.malformed.json' = 'true')
LOCATION '{location}'
""".strip()


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--snapshot", default=None, help="Clustering snapshot, e.g. 2026-06-26.")
    p.add_argument("--query", default=None, help="Query token, e.g. q20260629.")
    p.add_argument("--subquery", default=None, help="Subquery folder name.")
    p.add_argument(
        "--field-snapshot",
        default="2026-10-14",
        help="Snapshot whose nodes_snapshot has domain/field/subfield columns.",
    )
    p.add_argument(
        "--field-source",
        choices=["jsonl", "nodes_snapshot"],
        default="jsonl",
        help="Where paper fields come from (see module docstring).",
    )
    p.add_argument(
        "--jsonl-location",
        default="s3://openalex-works/snapshot/data/works/",
        help="Raw OpenAlex works JSONL root (jsonl source; must be the --field-snapshot release).",
    )
    p.add_argument("--mapping", default=str(DEFAULT_MAPPING), help="OpenAlex field -> science field CSV.")
    p.add_argument("--staging", default=DEFAULT_STAGING)
    p.add_argument("--workgroup", default=DEFAULT_WORKGROUP)
    p.add_argument(
        "--skip-table-setup",
        action="store_true",
        help="Do not create/repair the field source's Glue table (it already exists).",
    )
    return p.parse_args()


def athena(sql: str, *, database: str, staging: str, workgroup: str) -> pd.DataFrame:
    return wr.athena.read_sql_query(
        sql, database=database, s3_output=staging, workgroup=workgroup, ctas_approach=False
    )


def athena_ddl(sql: str, *, database: str, staging: str, workgroup: str) -> None:
    qid = wr.athena.start_query_execution(sql, database=database, s3_output=staging, workgroup=workgroup)
    wr.athena.wait_query(qid)


def ensure_field_snapshot_table(field_snapshot: str, *, staging: str, workgroup: str) -> str:
    """Register nodes_snapshot for the field snapshot (same DDL as step 02)."""
    db = f"snapshot_{field_snapshot}"
    athena_ddl(f"CREATE DATABASE IF NOT EXISTS `{db}`", database="default", staging=staging, workgroup=workgroup)
    athena_ddl(NODES_SNAPSHOT_DDL.format(snapshot=field_snapshot), database=db, staging=staging, workgroup=workgroup)
    athena_ddl("MSCK REPAIR TABLE nodes_snapshot", database=db, staging=staging, workgroup=workgroup)
    print(f"[ok] {db}.nodes_snapshot registered and partitions repaired")
    return db


def ensure_jsonl_topics_table(field_snapshot: str, location: str, *, staging: str, workgroup: str) -> str:
    table = "openalex_works_topics_" + field_snapshot.replace("-", "_")
    athena_ddl(JSONL_TOPICS_DDL.format(table=table, location=location), database="default", staging=staging, workgroup=workgroup)
    athena_ddl(f"MSCK REPAIR TABLE {table}", database="default", staging=staging, workgroup=workgroup)
    print(f"[ok] default.{table} registered over {location}")
    return table


def load_mapping(path: str) -> tuple[dict[str, str], dict[tuple[str, str], str]]:
    m = pd.read_csv(path, dtype=str).fillna("")
    bad = sorted(set(m["science_field"]) - set(SCIENCE_FIELDS))
    if bad:
        raise ValueError(f"Unknown science_field values in {path}: {bad}")
    by_field = {r.openalex_field: r.science_field for r in m.itertuples() if not r.openalex_subfield}
    by_subfield = {
        (r.openalex_field, r.openalex_subfield): r.science_field for r in m.itertuples() if r.openalex_subfield
    }
    return by_field, by_subfield


def main() -> None:
    args = parse_args()
    paths = resolve_paths(snapshot=args.snapshot, query=args.query, subquery=args.subquery)
    kw = dict(staging=args.staging, workgroup=args.workgroup)

    print("[config] database:", paths.database)
    print("[config] subquery:", paths.subquery_base)
    print("[config] field snapshot:", args.field_snapshot)
    print("[config] mapping:", args.mapping)

    by_field, by_subfield = load_mapping(args.mapping)

    if args.field_source == "nodes_snapshot":
        field_db = f"snapshot_{args.field_snapshot}"
        if not args.skip_table_setup:
            ensure_field_snapshot_table(args.field_snapshot, **kw)
        field_rows = f'''SELECT id, "field" AS field, subfield FROM "{field_db}".nodes_snapshot'''
        field_label = f"{field_db}.nodes_snapshot"
    else:
        table = "openalex_works_topics_" + args.field_snapshot.replace("-", "_")
        if not args.skip_table_setup:
            ensure_jsonl_topics_table(args.field_snapshot, args.jsonl_location, **kw)
        field_rows = (
            "SELECT replace(id, 'https://openalex.org/', '') AS id, "
            "primary_topic.field.display_name AS field, "
            "primary_topic.subfield.display_name AS subfield "
            f"FROM \"default\".{table}"
        )
        field_label = f"default.{table}"

    micro = wr.s3.read_parquet(f"{paths.subquery_base}cluster_report_micro/")
    ids = sorted(pd.to_numeric(micro["micro_cluster"]).astype("int64").unique().tolist())
    in_clause = ", ".join(str(i) for i in ids)
    print(f"[info] micro clusters: {len(ids):,}")

    members = f"""
        m AS (
            SELECT DISTINCT id, micro_cluster
            FROM article_report
            WHERE micro_cluster IN ({in_clause})
        )"""

    field_sql = f"""
    WITH {members},
    f AS ({field_rows}),
    n AS (
        SELECT id, arbitrary(field) AS field, arbitrary(subfield) AS subfield
        FROM f
        WHERE id IN (SELECT id FROM m)
        GROUP BY id
    )
    SELECT m.micro_cluster,
           n.field,
           n.subfield,
           COUNT(*) AS papers,
           COUNT(n.id) AS papers_in_field_snapshot
    FROM m LEFT JOIN n ON n.id = m.id
    GROUP BY 1, 2, 3
    """
    print("[run] paper fields from", field_label)
    counts = athena(field_sql, database=paths.database, **kw)

    py_sql = f"""
    WITH {members},
    n AS (
        SELECT id, arbitrary(publication_year) AS publication_year
        FROM "snapshot_{paths.snapshot}".nodes_snapshot
        WHERE id IN (SELECT id FROM m)
        GROUP BY id
    )
    SELECT m.micro_cluster,
           AVG(CAST(n.publication_year AS double)) AS ave_py_exact,
           COUNT(n.publication_year) AS papers_with_year
    FROM m LEFT JOIN n ON n.id = m.id
    GROUP BY 1
    """
    print(f"[run] exact ave_py from snapshot_{paths.snapshot}")
    py = athena(py_sql, database=paths.database, **kw)

    # --- map OpenAlex field/subfield -> science field -----------------------
    counts["field"] = counts["field"].fillna("")
    counts["subfield"] = counts["subfield"].fillna("")
    has_topic = counts["field"] != ""
    unmapped = sorted(set(counts.loc[has_topic, "field"]) - set(by_field))
    if unmapped:
        raise ValueError(f"OpenAlex fields missing from mapping: {unmapped}")
    counts["science_field"] = [
        by_subfield.get((f, s), by_field.get(f, "")) if f else ""
        for f, s in zip(counts["field"], counts["subfield"])
    ]

    totals = counts.groupby("micro_cluster").agg(
        papers=("papers", "sum"), papers_in_field_snapshot=("papers_in_field_snapshot", "sum")
    )
    topical = counts[has_topic]
    totals["papers_with_topic"] = topical.groupby("micro_cluster")["papers"].sum()

    def top_two(frame: pd.DataFrame, col: str, prefix: str) -> pd.DataFrame:
        g = frame.groupby(["micro_cluster", col])["papers"].sum().reset_index()
        g["share"] = g["papers"] / g.groupby("micro_cluster")["papers"].transform("sum")
        g = g.sort_values(["micro_cluster", "papers", col], ascending=[True, False, True])
        g["rank"] = g.groupby("micro_cluster").cumcount() + 1
        first = g[g["rank"] == 1].set_index("micro_cluster")[[col, "share"]]
        first.columns = [prefix, f"{prefix}_share"]
        second = g[g["rank"] == 2].set_index("micro_cluster")[[col, "share"]]
        second.columns = [f"{prefix}_2nd", f"{prefix}_2nd_share"]
        return first.join(second, how="left")

    sci = top_two(topical, "science_field", "field")
    oa = top_two(topical, "field", "openalex_field")[["openalex_field", "openalex_field_share"]]

    out = (
        pd.DataFrame({"micro_cluster": ids})
        .set_index("micro_cluster")
        .join(sci)
        .join(oa)
        .join(totals)
        .join(py.set_index("micro_cluster"))
        .reset_index()
    )
    for c in ["field_share", "field_2nd_share", "openalex_field_share"]:
        out[c] = out[c].round(4)
    out["papers_with_topic"] = out["papers_with_topic"].fillna(0).astype("int64")

    # --- checks ---------------------------------------------------------------
    rep = micro[["micro_cluster", "publications", "ave_py"]].copy()
    rep["micro_cluster"] = pd.to_numeric(rep["micro_cluster"]).astype("int64")
    chk = out.merge(rep, on="micro_cluster")
    n_pub_mismatch = int((chk["papers"] != chk["publications"]).sum())
    n_py_mismatch = int(((chk["ave_py_exact"].round(1) - chk["ave_py"]).abs() > 0.051).sum())
    print(f"[check] clusters whose member count != publications: {n_pub_mismatch}")
    print(f"[check] clusters whose round(ave_py_exact,1) != ave_py: {n_py_mismatch}")
    print(
        "[check] papers found in field snapshot: "
        f"{out['papers_in_field_snapshot'].sum() / out['papers'].sum():.1%}; with a topic: "
        f"{out['papers_with_topic'].sum() / out['papers'].sum():.1%}"
    )
    missing = int(out["field"].isna().sum())
    print(f"[check] clusters without a field: {missing}")
    print("[result] clusters per field:")
    print(out["field"].value_counts(dropna=False).to_string())
    print("[result] field_share quantiles:", out["field_share"].quantile([0.1, 0.25, 0.5]).round(3).to_dict())

    s3_path = f"{paths.subquery_base}cluster_fields/"
    wr.s3.to_parquet(out, path=s3_path, dataset=True, mode="overwrite")
    print(f"[save] {len(out):,} rows -> {s3_path}")

    local = ROOT / "excel" / f"snapshot_{paths.snapshot}_{paths.query}" / paths.subquery / "micro" / "cluster_fields.csv"
    local.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(local, index=False)
    print(f"[save] {local}")


if __name__ == "__main__":
    main()
