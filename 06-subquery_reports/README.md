# Subqueries Pipeline Guide

This folder contains the step-06 workflow for building one subquery dataset,
naming its micro clusters, generating HTML/Excel outputs, and exploring results.

## Required Context Contract

All step-06 scripts now resolve context from:

1. CLI arguments
2. Environment variables

Required context keys:

- `snapshot`: `--snapshot` or `TOPIC_MODEL_SNAPSHOT`
- `query`: `--query` or `TOPIC_MODEL_QUERY`
- `subquery`: `--subquery` or `TOPIC_MODEL_SUBQUERY`

Compatibility alias:

- `--query-folder` and `TOPIC_MODEL_QUERY_FOLDER` are supported as aliases for `subquery`.

Derived database name:

- `snapshot_{SNAPSHOT}-{QUERY}`

Only these defaults remain:

- Athena staging: `s3://openalex-outputs/athena-staging/`
- Athena workgroup: `primary`

## Scripts in This Folder

- `run_subquery_search.py`
	- Entry point for `topic`, `filters`, or `passthrough` search.
- `subquery_search_by_topic.py`
	- Topic-embedding search over micro centroids.
- `subquery_search_by_filters.py`
	- Numeric filter search (repeated `--filter` combined with `AND`).
- `subquery_search_passthrough.py`
	- No-filter export of all micro clusters.
- `name_clusters.py`
	- LLM naming for matched micro clusters.
- `generate_subquery_html_report.py`
	- Builds static HTML and uploads `report/` to S3.
- `generate_subquery_excel_report.py`
	- Builds local 4-file Excel report pack with top-20 articles per micro,
	  including `authors` and `publication_source` enrichment from query-level
	  `nodes_query/`.
- `generate_utokyo_subquery_excel_report.py`
	- Builds local UTokyo-focused workbook.
- `explore_subquery.py`
	- Terminal explorer for generated subsets.
- `explore_names.py`
	- Prints generated cluster names from S3.
- `common_config.py`
	- Shared context/path resolution for step-06.

## Execution Order

Recommended run sequence after step-05 Athena + BERTopic inputs are available:

1. Run one search mode.
2. Name clusters.
3. Generate HTML and/or Excel outputs.
4. Explore outputs for QC (optional).

```bash
source .venv/bin/activate

SNAPSHOT=2026-06-26
QUERY=q20260629
SUBQUERY=quantum_computing

# 1) choose one search mode
python 06-subquery_reports/run_subquery_search.py \
	--search topic \
	--snapshot "$SNAPSHOT" \
	--query "$QUERY" \
	--subquery "$SUBQUERY"

# alternate search modes:
# python 06-subquery_reports/run_subquery_search.py --search filters --snapshot "$SNAPSHOT" --query "$QUERY" --subquery filters_ave_py_ge_2023_and_recency_py_ge_0_5_and_size_50 --filter 'ave_py>=2023' --filter 'recency_py>=0.5' --filter 'publications>=50'
# python 06-subquery_reports/run_subquery_search.py --search passthrough --snapshot "$SNAPSHOT" --query "$QUERY" --subquery everything

# 2) name matched clusters
python 06-subquery_reports/name_clusters.py \
	--snapshot "$SNAPSHOT" \
	--query "$QUERY" \
	--subquery "$SUBQUERY"

# 3) build reports
python 06-subquery_reports/generate_subquery_html_report.py \
	--snapshot "$SNAPSHOT" \
	--query "$QUERY" \
	--subquery "$SUBQUERY"

python 06-subquery_reports/generate_subquery_excel_report.py \
	--snapshot "$SNAPSHOT" \
	--query "$QUERY" \
	--subquery "$SUBQUERY"

python 06-subquery_reports/generate_utokyo_subquery_excel_report.py \
	--snapshot "$SNAPSHOT" \
	--query "$QUERY" \
	--subquery "$SUBQUERY"

# 4) optional QC
python 06-subquery_reports/explore_subquery.py \
	--snapshot "$SNAPSHOT" \
	--query "$QUERY" \
	--subquery "$SUBQUERY"
```

### Science field and old names (optional)

```bash
# 1) Infer one of 6 science fields per micro cluster from the OpenAlex primary_topic of its papers
python 06-subquery_reports/infer_cluster_fields.py \
	--snapshot "$SNAPSHOT" --query "$QUERY" --subquery "$SUBQUERY"
# 2) Scan clusters for repository/preprint noise, single-author dominance and removed papers
python 06-subquery_reports/scan_cluster_quality.py \
	--snapshot "$SNAPSHOT" --query "$QUERY" --subquery "$SUBQUERY"
# 3) Add field, old names and repository_noise to micro/cluster_profile.xlsx
python 06-subquery_reports/enrich_cluster_profile.py \
	--snapshot "$SNAPSHOT" --query "$QUERY" --subquery "$SUBQUERY" \
	--old-names-subquery <subquery with the previous cluster_names>
# 4) Charts (clusters with repository_noise >= 30% are left out)
Rscript charts/micro_field_scatterplots.R --snapshot "$SNAPSHOT" --query "$QUERY" --subquery "$SUBQUERY"
```

- Field method: each paper's OpenAlex `primary_topic` field/subfield is mapped to a
  science field with `openalex_field_to_science_field.csv`; the cluster gets the field
  with most papers (`field`, `field_share`, runner-up `field_2nd`, and the top raw
  OpenAlex field). Edit the CSV to change the mapping. Choices that follow the
  reference figure rather than strict OECD: Biochemistry/Genetics/Molecular Biology,
  Immunology/Microbiology and Neuroscience -> medical_and_health_sciences;
  Computer Science -> engineering_and_technology.
- Field source: `--field-source jsonl` (default) reads the raw JSONL in
  `s3://openalex-works/` through `default.openalex_works_topics_<snapshot>`;
  `--field-source nodes_snapshot` reads step-01 parquet once it has the field columns.
- `repository_noise` (in the profile) = % of a cluster's papers from deposit repositories
  (Zenodo, figshare, arXiv), preprint servers (SSRN, RePEc, bioRxiv/medRxiv, OSF, ...)
  or banned sources (Reactions Weekly), by source name or DOI prefix; the list is in `noise_sources.py`. `scan_cluster_quality.py`
  also writes `cluster_quality/` with repo/preprint split, top source, top author share
  and the share of papers removed from the newer snapshot.
- `nonresearch_noise` (in the profile) = % of a cluster's papers whose type in the
  newer OpenAlex release is not in `RESEARCH_TYPES` (article, review, conference-paper,
  book-chapter), from `scan_cluster_quality.py` (`nonresearch_share`; one full JSONL scan).
- `cluster_exclusions.csv`: clusters left out by hand after review (snapshot, query,
  subquery, micro_cluster, reason). Shown as `manual_exclusion` in the profile; the
  charts leave these out.
- `enrich_cluster_profile.py` rewrites the workbook in place (keeps a one-time
  `cluster_profile.orig.xlsx`) and is safe to re-run.

## Canonical Output Layout

All S3 outputs for step-06 land under:

`s3://openalex-results/snapshot_{SNAPSHOT}/queries/{QUERY}/network/clustering/subqueries/{SUBQUERY}/`

Expected datasets:

- `matches/`
- `article_top10/`
- `cluster_report_micro/`
- `cluster_report_meso/`
- `cluster_report_macro/`
- `top_countries/`
- `top_institutions/`
- `cluster_names/` (after naming)
- `cluster_fields/` (after infer_cluster_fields.py)
- `cluster_quality/` (after scan_cluster_quality.py)
- `report/` (after HTML generation)

Local outputs:

- HTML: `docs/{database}/{subquery}/report/index.html`
- Excel pack:
	- `excel/snapshot_{SNAPSHOT}_{QUERY}/{subquery}/macro/article_report_top20.xlsx`
	- `excel/snapshot_{SNAPSHOT}_{QUERY}/{subquery}/macro/cluster_profile.xlsx`
	- `excel/snapshot_{SNAPSHOT}_{QUERY}/{subquery}/macro/countries_summary.xlsx`
	- `excel/snapshot_{SNAPSHOT}_{QUERY}/{subquery}/macro/institutions_summary.xlsx`
	- `excel/snapshot_{SNAPSHOT}_{QUERY}/{subquery}/meso/article_report_top20.xlsx`
	- `excel/snapshot_{SNAPSHOT}_{QUERY}/{subquery}/meso/cluster_profile.xlsx`
	- `excel/snapshot_{SNAPSHOT}_{QUERY}/{subquery}/meso/countries_summary.xlsx`
	- `excel/snapshot_{SNAPSHOT}_{QUERY}/{subquery}/meso/institutions_summary.xlsx`
	- `excel/snapshot_{SNAPSHOT}_{QUERY}/{subquery}/micro/article_report_top20.xlsx`
	- `excel/snapshot_{SNAPSHOT}_{QUERY}/{subquery}/micro/cluster_profile.xlsx`
	- `excel/snapshot_{SNAPSHOT}_{QUERY}/{subquery}/micro/countries_summary.xlsx`
	- `excel/snapshot_{SNAPSHOT}_{QUERY}/{subquery}/micro/institutions_summary.xlsx`
- UTokyo workbook:
	- `utokyo/{database}/{subquery}/utokyo_cluster_and_articles.xlsx`

Excel report notes:

- The S3 subset `article_top10/` is still produced by step-06 search scripts.
  The Excel exporter independently queries `article_report` to build top-20
	article rows per macro, meso, and micro clusters.
- `article_report_top20.xlsx` includes `authors` and `publication_source` using
  query-level `nodes_query/` (`s3://openalex-results/snapshot_{SNAPSHOT}/queries/{QUERY}/nodes_query/`).
- Each level has its own `cluster_profile.xlsx` with exactly two sheets:
	`info` and the corresponding level sheet (`macro`, `meso`, or `micro`).
- Exported cluster profile sheets do not include `display_id`.
- If `cluster_code` is missing/blank/invalid in `cluster_report_micro`, the
  exporter recomputes it with deterministic publication-based ranking.

## Quick Validation

```bash
.venv/bin/python -m py_compile \
	06-subquery_reports/common_config.py \
	06-subquery_reports/run_subquery_search.py \
	06-subquery_reports/subquery_search_by_topic.py \
	06-subquery_reports/subquery_search_by_filters.py \
	06-subquery_reports/subquery_search_passthrough.py \
	06-subquery_reports/name_clusters.py \
	06-subquery_reports/generate_subquery_html_report.py \
	06-subquery_reports/generate_subquery_excel_report.py \
	06-subquery_reports/generate_utokyo_subquery_excel_report.py \
	06-subquery_reports/explore_subquery.py \
	06-subquery_reports/explore_names.py
```