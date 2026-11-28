#!/usr/bin/env python3
"""Scan the micro clusters of a subquery for signs that they are not research fields.

Per micro cluster (papers looked up in the clustering snapshot's nodes_snapshot):
- repo_share:          papers deposited on Zenodo, figshare or arXiv.
- preprint_share:      papers on preprint/working-paper servers (SSRN, RePEc,
                       bioRxiv/medRxiv, OSF, Research Square, Preprints.org, ...).
- noise_share:         papers in either group or from a banned source such as
                       Reactions Weekly (definition in noise_sources.py). These
                       pass the step-02 filter because OpenAlex types many deposits
                       as 'article'. Shown as `repository_noise` (%) in cluster_profile.xlsx.
- top_source, top_source_share
- top_author, top_author_share: the author name on most papers of the cluster.
- removed_share:       papers no longer in the field snapshot (from cluster_fields/,
                       run infer_cluster_fields.py first).
- nonresearch_share:   of the papers still in the newer OpenAlex release (raw JSONL,
                       --type-snapshot), the share whose current type is not in
                       noise_sources.RESEARCH_TYPES (e.g. news -> 'other', 'letter',
                       'editorial', 'conference-abstract'); top_nonresearch_type is the
                       most common such type. Skipped with --skip-retyped. Reads default.openalex_works_type_{snapshot}
                       (id + type only; one full JSONL scan, ~675 GB, ~$3.4).

Flags (thresholds are options): flag_noise, flag_single_author, flag_removed, flag_nonresearch,
and `quality_flags`, a comma-separated summary.

Output:
- S3:    {subquery_base}cluster_quality/
- local: excel/snapshot_{SNAPSHOT}_{QUERY}/{SUBQUERY}/micro/cluster_quality.csv
"""

from __future__ import annotations

import argparse
from pathlib import Path

import awswrangler as wr
import pandas as pd

from common_config import DEFAULT_STAGING, DEFAULT_WORKGROUP, resolve_paths

ROOT = Path(__file__).resolve().parent

from noise_sources import RESEARCH_TYPES, noise_condition, preprint_condition, repository_condition


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--snapshot", default=None)
    p.add_argument("--query", default=None)
    p.add_argument("--subquery", default=None)
    p.add_argument("--noise-threshold", type=float, default=0.5, help="Flag when noise_share >= this.")
    p.add_argument("--author-threshold", type=float, default=0.5, help="Flag when top_author_share >= this.")
    p.add_argument("--removed-threshold", type=float, default=0.3, help="Flag when removed_share >= this.")
    p.add_argument("--nonresearch-threshold", type=float, default=0.5, help="Flag when nonresearch_share >= this.")
    p.add_argument("--type-snapshot", default="2026-10-14", help="OpenAlex release of the raw JSONL used for nonresearch_share.")
    p.add_argument("--jsonl-location", default="s3://openalex-works/snapshot/data/works/")
    p.add_argument("--skip-retyped", action="store_true", help="Do not compute nonresearch_share.")
    p.add_argument("--staging", default=DEFAULT_STAGING)
    p.add_argument("--workgroup", default=DEFAULT_WORKGROUP)
    return p.parse_args()


TYPE_TABLE_DDL = """
CREATE EXTERNAL TABLE IF NOT EXISTS {table} (
    id string,
    type string
)
PARTITIONED BY (updated_date string)
ROW FORMAT SERDE 'org.openx.data.jsonserde.JsonSerDe'
WITH SERDEPROPERTIES ('ignore.malformed.json' = 'true')
LOCATION '{location}'
""".strip()


def ensure_type_table(snapshot: str, location: str, *, staging: str, workgroup: str) -> str:
    table = "openalex_works_type_" + snapshot.replace("-", "_")
    for sql in (TYPE_TABLE_DDL.format(table=table, location=location), f"MSCK REPAIR TABLE {table}"):
        qid = wr.athena.start_query_execution(sql, database="default", s3_output=staging, workgroup=workgroup)
        wr.athena.wait_query(qid)
    print(f"[ok] default.{table} registered over {location}")
    return table


def main() -> None:
    args = parse_args()
    paths = resolve_paths(snapshot=args.snapshot, query=args.query, subquery=args.subquery)

    def athena(sql: str) -> pd.DataFrame:
        return wr.athena.read_sql_query(
            sql, database=paths.database, s3_output=args.staging, workgroup=args.workgroup, ctas_approach=False
        )

    def athena_cached(sql: str) -> pd.DataFrame:
        return wr.athena.read_sql_query(
            sql, database=paths.database, s3_output=args.staging, workgroup=args.workgroup,
            ctas_approach=False, athena_cache_settings={"max_cache_seconds": 7 * 24 * 3600},
        )

    micro = wr.s3.read_parquet(f"{paths.subquery_base}cluster_report_micro/")
    ids = sorted(pd.to_numeric(micro["micro_cluster"]).astype("int64").unique().tolist())
    in_clause = ", ".join(str(i) for i in ids)
    print(f"[info] micro clusters: {len(ids):,}")

    base = f"""
    m AS (SELECT DISTINCT id, micro_cluster FROM article_report WHERE micro_cluster IN ({in_clause})),
    n AS (
        SELECT id,
               arbitrary(publication_source) AS src,
               arbitrary(doi) AS doi,
               arbitrary(authors) AS authors
        FROM "snapshot_{paths.snapshot}".nodes_snapshot
        WHERE id IN (SELECT id FROM m)
        GROUP BY id
    ),
    j AS (SELECT m.micro_cluster, m.id, n.src, n.doi, n.authors FROM m LEFT JOIN n ON n.id = m.id)
    """

    shares = athena(f"""
    WITH {base}
    SELECT micro_cluster,
           COUNT(*) AS papers,
           SUM(CASE WHEN {repository_condition("src", "doi")} THEN 1 ELSE 0 END) AS repo_papers,
           SUM(CASE WHEN {preprint_condition("src", "doi")} THEN 1 ELSE 0 END) AS preprint_papers,
           SUM(CASE WHEN {noise_condition("src", "doi")} THEN 1 ELSE 0 END) AS noise_papers
    FROM j GROUP BY 1
    """)

    top_src = athena(f"""
    WITH {base},
    c AS (SELECT micro_cluster, COALESCE(src, '(none)') AS src, COUNT(*) AS c FROM j GROUP BY 1, 2),
    r AS (SELECT *, row_number() OVER (PARTITION BY micro_cluster ORDER BY c DESC, src) AS rk FROM c)
    SELECT micro_cluster, src AS top_source, c AS top_source_papers FROM r WHERE rk = 1
    """)

    top_author = athena(f"""
    WITH {base},
    a AS (SELECT micro_cluster, trim(author) AS author, COUNT(DISTINCT id) AS c
          FROM j CROSS JOIN UNNEST(authors) AS t(author)
          WHERE authors IS NOT NULL AND trim(author) <> ''
          GROUP BY 1, 2),
    r AS (SELECT *, row_number() OVER (PARTITION BY micro_cluster ORDER BY c DESC, author) AS rk FROM a)
    SELECT micro_cluster, author AS top_author, c AS top_author_papers FROM r WHERE rk = 1
    """)

    out = shares.merge(top_src, on="micro_cluster", how="left").merge(top_author, on="micro_cluster", how="left")

    if args.skip_retyped:
        out["nonresearch_share"] = pd.NA
        out["top_nonresearch_type"] = pd.NA
    else:
        table = ensure_type_table(args.type_snapshot, args.jsonl_location, staging=args.staging, workgroup=args.workgroup)
        # Cached: re-running the scan within a week reuses this full-JSONL query result.
        types = athena_cached(f"""
        WITH m AS (SELECT DISTINCT id, micro_cluster FROM article_report WHERE micro_cluster IN ({in_clause})),
        t AS (
            SELECT replace(id, 'https://openalex.org/', '') AS id, arbitrary(type) AS type
            FROM "default".{table}
            GROUP BY 1
        )
        SELECT m.micro_cluster, t.type, COUNT(*) AS c
        FROM m JOIN t ON t.id = m.id
        GROUP BY 1, 2
        """)
        found = types.groupby("micro_cluster")["c"].sum()
        nonres = types[~types["type"].fillna("").isin(RESEARCH_TYPES)]
        share = (nonres.groupby("micro_cluster")["c"].sum() / found).reindex(found.index).fillna(0)
        top_t = (
            nonres.groupby(["micro_cluster", "type"])["c"].sum().reset_index()
            .sort_values(["micro_cluster", "c"], ascending=[True, False])
            .drop_duplicates("micro_cluster")
            .set_index("micro_cluster")["type"]
        )
        out["nonresearch_share"] = out["micro_cluster"].map(share).round(4)
        out["top_nonresearch_type"] = out["micro_cluster"].map(top_t)
        print("[result] papers by current type:", types.groupby("type")["c"].sum().sort_values(ascending=False).head(8).to_dict())
    out["repo_share"] = (out["repo_papers"] / out["papers"]).round(4)
    out["preprint_share"] = (out["preprint_papers"] / out["papers"]).round(4)
    out["noise_share"] = (out["noise_papers"] / out["papers"]).round(4)
    out["top_source_share"] = (out["top_source_papers"] / out["papers"]).round(4)
    out["top_author_share"] = (out["top_author_papers"].fillna(0) / out["papers"]).round(4)

    try:
        fields = wr.s3.read_parquet(f"{paths.subquery_base}cluster_fields/")[
            ["micro_cluster", "papers_in_field_snapshot"]
        ]
        out = out.merge(fields, on="micro_cluster", how="left")
        out["removed_share"] = (1 - out["papers_in_field_snapshot"] / out["papers"]).round(4)
        out = out.drop(columns=["papers_in_field_snapshot"])
    except Exception as exc:  # cluster_fields is optional
        print(f"[warn] cluster_fields not available, removed_share skipped: {exc}")
        out["removed_share"] = pd.NA

    out["flag_noise"] = out["noise_share"] >= args.noise_threshold
    out["flag_single_author"] = out["top_author_share"] >= args.author_threshold
    out["flag_removed"] = out["removed_share"].fillna(0) >= args.removed_threshold
    out["flag_nonresearch"] = pd.to_numeric(out["nonresearch_share"], errors="coerce").fillna(0) >= args.nonresearch_threshold
    flag_names = {"flag_noise": "noise", "flag_single_author": "single_author", "flag_removed": "removed", "flag_nonresearch": "nonresearch"}
    out["quality_flags"] = out.apply(
        lambda r: ",".join(v for k, v in flag_names.items() if bool(r[k])), axis=1
    )

    cols = [
        "micro_cluster", "papers", "noise_papers", "repo_papers", "preprint_papers", "quality_flags",
        "noise_share", "repo_share", "preprint_share", "top_source", "top_source_share",
        "top_author", "top_author_share", "removed_share", "nonresearch_share", "top_nonresearch_type",
        "flag_noise", "flag_single_author", "flag_removed", "flag_nonresearch",
    ]
    out = out[cols].sort_values("micro_cluster").reset_index(drop=True)

    print("[result] flagged clusters:", int((out["quality_flags"] != "").sum()))
    print(out["quality_flags"].replace("", "(none)").value_counts().to_string())
    print("[result] noise_share quantiles:", out["noise_share"].quantile([0.5, 0.9, 0.99, 1.0]).to_dict())
    print("[result] noise papers in these clusters:", int(out["noise_papers"].sum()), "of", int(out["papers"].sum()),
          f"(repositories {int(out['repo_papers'].sum())}, preprint servers {int(out['preprint_papers'].sum())}, "
          f"banned sources {int((out['noise_papers'] - out['repo_papers'] - out['preprint_papers']).sum())})")

    s3_path = f"{paths.subquery_base}cluster_quality/"
    wr.s3.to_parquet(out, path=s3_path, dataset=True, mode="overwrite")
    print(f"[save] {len(out):,} rows -> {s3_path}")
    local = ROOT / "excel" / f"snapshot_{paths.snapshot}_{paths.query}" / paths.subquery / "micro" / "cluster_quality.csv"
    out.to_csv(local, index=False)
    print(f"[save] {local}")


if __name__ == "__main__":
    main()
