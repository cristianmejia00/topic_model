# Work log

## 2026-11-20 — Environment setup and replica of a filter subquery

### Environment (EC2, Amazon Linux 2023, 8 vCPU, 61 GB RAM, no GPU)

- Installed Python 3.12, gcc/g++ and R 4.5 via `dnf`. The system Python (3.9) is too old for the pinned pandas 3.0 / numpy 2.4.
- Created `.venv/` (Python 3.12) from `requirements.txt` with **CPU-only torch 2.12.1**. The `nvidia-*`, `cuda-*` and `triton` pins were skipped because there is no GPU.
- Added JupyterLab and a Jupyter kernel, "Python (topic_model)", for the step-04 notebooks. Neither is in `requirements.txt`.
- Installed the R packages used by `charts/` (`arrow`, `aws.s3`, `dplyr`, `ggplot2`, `ggrepel`) into `~/R/library`.
- `awsglue` and `pyspark` are not installed because they only run inside AWS Glue jobs.

### AWS access

- `~/.aws/config` has profile `clusterallscience-openalex` (SSO session `fukan`, account `702228044494`, role `AdministratorAccess`, region `ap-northeast-1`).
- `export AWS_PROFILE=clusterallscience-openalex` is in `~/.bashrc`. The scripts don't name a profile, so they depend on this variable.
- To sign in again when the session expires: `aws sso login --use-device-code`
- The OpenAI key is in `.key` at the repo root (gitignored).

### Replica of `filters_ave_py_ge_2023_and_recency_py_ge_0_5_and_size_50`

- Source: snapshot `2026-06-26`, query `q20260629`.
- Replica subquery: `filters_ave_py_ge_2023_and_recency_py_ge_0_5_and_size_50-20261120`
- S3 location: `s3://openalex-results/snapshot_2026-06-26/queries/q20260629/network/clustering/subqueries/<subquery>/`
- The replica went to a new name because step-06 scripts write to S3 with `mode="overwrite"` and have no guard. The original subquery is untouched.

Commands, run from the repo root:

```bash
A="--snapshot 2026-06-26 --query q20260629 --subquery filters_ave_py_ge_2023_and_recency_py_ge_0_5_and_size_50-20261120"
python 06-subquery_reports/run_subquery_search.py --search filters $A \
  --filter 'ave_py>=2023' --filter 'recency_py>=0.5' --filter 'publications>=50'
python 06-subquery_reports/name_clusters.py $A
python 06-subquery_reports/generate_subquery_html_report.py $A
python 06-subquery_reports/generate_subquery_excel_report.py $A
python 06-subquery_reports/generate_utokyo_subquery_excel_report.py $A
```

Results:

- **Filter search:** 191,299 → 1,211 micro clusters (688 meso, 122 macro), the same counts as the original.
  - `article_top10`, `cluster_report_meso`, `cluster_report_macro`, `top_countries` and `top_institutions` are identical to the original row for row.
  - `matches.filters_applied` now lists `publications>=50` explicitly. The original run applied that threshold through the default `--min-size 50`.
  - `cluster_report_micro` has a new `cluster_code` column (added in commit `43b4f65`, after the original run). All other columns are identical.
- **Naming:** 1,211 micro clusters named with `gpt-6-luna`, with no errors and no blank `name`, `short_name` or `description`. The wording differs from the original `gpt-4o-mini` names, as expected for LLM output.
- **HTML report:** written to `docs/snapshot_2026-06-26-q20260629/<subquery>/report/index.html` and uploaded to S3 under `report/`. Its macro colors match the original report.
- **Excel pack:** written to `06-subquery_reports/excel/snapshot_2026-06-26_q20260629/<subquery>/{macro,meso,micro}/`. The countries and institutions summaries are written as `.csv`, not `.xlsx` as the README says.
- **UTokyo workbook:** written to `utokyo/snapshot_2026-06-26-q20260629/<subquery>/utokyo_cluster_and_articles.xlsx`.

### Code changes (uncommitted)

- **OpenAI model:** `gpt-4o-mini` was retired for this key, so the model is now `gpt-6-luna` in:
  - `06-subquery_reports/name_clusters.py`
  - `05-query_reports/name_macro_clusters.py`
  - `05-query_reports/name_macro_clusters_from_topCited.py`
- **`06-subquery_reports/generate_subquery_html_report.py`:**
  - `05-query_reports/` is added to `sys.path`. `macro_palette.py` was moved there, so `import macro_palette` failed.
  - The macro color palette path (`cluster_color_macro/`) is now passed explicitly. The default path was only resolved from `TOPIC_MODEL_*` environment variables, which step 06 doesn't set, so the report silently used fallback colors.

### Known gaps / open items

- **Meso and macro fields:** meso clusters have no `name`, `short_name` or `description`, because no script generates them. Macro clusters have only `name` (from step 05's `cluster_name_macro/`). Their columns in `cluster_profile.xlsx` are therefore always empty.
- **Broken imports:**
  - `06-subquery_reports/explore_subquery.py` imports a missing `subqueries` module.
  - `charts/references/build_enriched_embeddings.py` imports a missing `build_embeddings` module.
  - The `main_plots/*.py` scripts still have the stale `macro_palette` import.
- **Publishing:** the new `docs/snapshot_2026-06-26-q20260629/` folder is untracked. Committing it and pushing to `main` publishes it to GitHub Pages.

## 2026-11-24 — New OpenAlex works snapshot (2026-10-14)

### Step 00: snapshot sync

- Ran `00-update_openalex_snapshot/sync_openalex_works_snapshot.sh` from 03:01 to 08:56 UTC (about 6 h), with no errors.
- Before the sync, `s3://openalex-works/` was completely empty (no old snapshot, no object versions), so the sync's `--delete` removed nothing.
- `s3://openalex-works/snapshot/data/works/` now holds 1,900 objects (675.5 GB): 1,898 data files, `manifest.json` and `deleted_ids.csv.gz`.
- Our `manifest.json` is byte-for-byte identical to upstream, and a follow-up `--dryrun` reports nothing left to sync.
- The sync script ignores any extra flags (it doesn't pass `"$@"` to `aws s3 sync`).

### Snapshot sizes (from OpenAlex manifest versions in `s3://openalex/data/jsonl/works/manifest.json`)

| Snapshot | Works | Compressed | Files |
|---|---|---|---|
| 2026-06-26 | 510,372,821 | 665.7 GB | 2,446 |
| 2026-09-23 | 476,196,327 | 659.0 GB | 2,040 |
| 2026-10-14 | 464,765,485 | 675.3 GB | 1,898 |

- The 2026-10-14 snapshot has 45.6 M fewer works (−8.9%) than June. The OpenAlex release notes don't explain the drop; `deleted_ids.csv.gz` can be used to check it.
- Our June `nodes_snapshot` has 510,372,821 rows, so step 01 kept every work. `edges_snapshot` has 3,086,374,182 rows.

### Query `q20260629` on the June snapshot

| Stage | Works |
|---|---|
| `nodes_query` (1990–2026, `type_openalex='article'`, `language='en'`) | 146,777,398 (28.8% of the snapshot) |
| Clustered (`article_report`; Louvain found 191,300 micro clusters) | 79,963,281 |

- The S3 data for `q20260629/edges_query/` has been deleted, so its Glue table returns 0 rows. Its derived `network/` files still exist.
- The `nodes_query` and `edges_query` tables in database `snapshot_2026-06-26` point to the most recent query run (`quantum_comp_v2`). For a specific query, use its own database `snapshot_{SNAPSHOT}-{QUERY}`.

### AWS buckets (all four are used by the pipeline)

- `openalex-works`: the raw JSONL snapshot (step 00 writes it, step 01 reads it).
- `openalex-results`: all pipeline data, under `snapshot_*/`.
- `openalex-outputs`: Athena staging (`athena-staging/`) and Glue Spark shuffle (`cwts/spark/`, used by step 03). Athena recreated this bucket on 2026-11-20 10:54 UTC during our step-06 run; it hadn't existed before that.
- `aws-glue-assets-702228044494-ap-northeast-1`: Glue job scripts (`scripts/`) and Glue-managed files.

## 2026-11-27 — Domain / field / subfield added to step 01; step 01 run on 2026-10-14

### ETL change (`01-from_JSONL_to_Parquet/glue_jsonl_to_parquet_etl.py`)

- Reads `primary_topic.{domain,field,subfield}.{id,display_name}`. The topic itself (4th level) is not kept.
- Adds six columns to `nodes_snapshot`. Works without a `primary_topic` (about 21% in a 20k sample) get nulls.

  | Column | Type | Example |
  |---|---|---|
  | `domain_id` | int | `2` |
  | `domain` | string | `Social Sciences` |
  | `field_id` | int | `33` |
  | `field` | string | `Social Sciences` |
  | `subfield_id` | int | `3308` |
  | `subfield` | string | `Law` |

- The IDs are the numeric suffix of the OpenAlex ID (`https://openalex.org/domains/3` → `3`).
- `02-get_query_subset/run_query_subset.py`: added the six columns to the `nodes_snapshot` table definition (CREATE EXTERNAL TABLE), so Athena can see them.
- **Still needed before using them downstream:** the `nodes_query.sql` files have explicit `SELECT` lists, so a query's SQL must also list the new columns.
- Tested locally before deploying, with PySpark 3.5.4 (same Spark as Glue 5.0) and stubbed `awsglue` modules, on 20,000 works from the new snapshot. Schema, null counts and domain counts matched a direct JSON parse.

### Snapshot changes noticed

- `type_crossref` is no longer in the OpenAlex works records, so the column is null for every row from 2026-10-14 onward. No pipeline step filters on it.

### Step 01 run

- Deployed the updated script to Glue job `openalex_jsonl_to_parquet` (Glue 5.0, 30 × G.4X).
- Started run `jr_1eb82ddcaa944948ca4746f75a932a79f0a7045723ea050754df700f613c3c6e` at 02:11:57 UTC. Output: `s3://openalex-results/snapshot_2026-10-14/`.
- For comparison, the previous run (2026-07-10) took 47 min and about 95 DPU-hours.
- **Run 1 failed** (`jr_1eb82ddc…`, 02:11–02:40 UTC, about 56 DPU-hours) with S3 `503 SlowDown` while writing `nodes_snapshot`. About 7,000 files had been written and no edges.
  - Cause: `partitionBy("publication_year")` makes every task write one file per year it holds. June's `nodes_snapshot` had 275,868 files (1,050 years, about 780 KB each). That many uploads to a new, unscaled prefix exceeded S3's request rate.
  - Fix: before the write, repartition nodes by `(publication_year, pmod(hash(id), 16))`, so each year gets at most 16 files (about 17k files in total, roughly 16× fewer uploads). The hash is deterministic, so task retries are safe.
  - The new ETL options are `--NODE_FILES_PER_YEAR` (default 16) and `--NODE_WRITE_PARTITIONS` (default 960). Tested locally: at most 16 files per year, and the data is unchanged.
- **Run 2 succeeded** (`jr_005e3e00…`, 02:43–03:23 UTC): 39.5 min and about 79 DPU-hours, faster than June's 47 min.
  - `nodes_snapshot`: 464,765,485 rows (matches the manifest). 202.7 GB in 7,607 files across 595 `publication_year` partitions (June had 275,868 files).
  - `edges_snapshot`: 3,089,492,607 rows. 54.7 GB in 464 files.
- Registered Athena database `snapshot_2026-10-14` (tables `nodes_snapshot` and `edges_snapshot`) with step 02's `ensure_catalog_sources()`, using a temporary config. No query was run.

### Validation (Athena, `snapshot_2026-10-14`)

- **Hierarchy coverage:** 417,447,025 of 464,765,485 works (89.8%) have domain, field and subfield. No row has only some of the three.
- **Within the `q20260629` filter** (1990–2026, article, English): 121,161,635 of 125,475,454 works (96.6%) have the hierarchy.
- **Completeness:** all 4 domains, 26 fields and 252 subfields are present (the full OpenAlex taxonomy).
- **Consistency:** every subfield maps to exactly one field, and every field to exactly one domain.

  | domain_id | domain | Works |
  |---|---|---|
  | 1 | Life Sciences | 55,043,370 |
  | 2 | Social Sciences | 141,044,725 |
  | 3 | Physical Sciences | 159,222,488 |
  | 4 | Health Sciences | 62,136,442 |
  | null | — | 47,318,460 |

- `type_crossref` is null for every row, as expected.
- 15,625,029 works have no `publication_year`; they're in `publication_year=__HIVE_DEFAULT_PARTITION__`. June had 28,347,900.
- **Effect on `q20260629`:** the same filter now gives **125,475,454 works**, down from 146,777,398 in June (−14.5%). That's a bigger drop than the snapshot as a whole (−8.9%).

## 2026-11-27 — Science field, old names and field-colored charts for the emerging-clusters replica

Subquery: `filters_ave_py_ge_2023_and_recency_py_ge_0_5_and_size_50-20261120` (1,211 micro clusters).

### Field inference (`06-subquery_reports/infer_cluster_fields.py`)

- The original field labels of `references/image.png` could not be traced (that figure is from another, older dataset). Fields are now inferred: each paper's OpenAlex `primary_topic` field/subfield -> `openalex_field_to_science_field.csv` -> the cluster's most common science field.
- Because step 01 failed, fields come from the raw 2026-10-14 JSONL via a new Athena table `default.openalex_works_topics_2026_10_14` (id + primary_topic only, partitioned by `updated_date`). Run time 6 min.
- Checks: member counts = `publications` for all clusters; 99.2% of papers found in the 2026-10-14 JSONL, 99.1% with a topic; every cluster got a field. Median `field_share` 0.94 (10th percentile 0.62).
- Result: engineering_and_technology 726, medical_and_health_sciences 280, social_sciences 117, natural_sciences 82, agricultural_and_veterinary_sciences 5, humanities_and_arts 1.
- Also computes `ave_py_exact` (unrounded mean publication year, from `snapshot_2026-06-26.nodes_snapshot`; `nodes_query` for q20260629 is deleted). Matches the stored 1-decimal `ave_py` except 5 clusters at exact .x5 (rounding direction only).
- Output: `cluster_fields/` on S3 under the subquery, and `micro/cluster_fields.csv` locally.

### Workbook (`06-subquery_reports/enrich_cluster_profile.py`)

- `micro/cluster_profile.xlsx` (sheet `micro`) gains `field`, `field_share`, `old_short_name`, `old_name`, `old_description` after `description`, and `field_2nd`, `field_2nd_share`, `openalex_field`, `openalex_field_share` at the end. Old names = `gpt-4o-mini` names from the original subquery (same 1,211 micro_cluster ids).
- Original kept as `micro/cluster_profile.orig.xlsx`.

### Charts (`charts/micro_field_scatterplots.R`)

- `micro/fig_scatter_micro_field_PY_x_citations.png` and `micro/fig_scatter_micro_field_PY_x_rank.png` (Luna short names), plus `*_oldnames.png`.
- 11 clusters with ave_citations > 150 (max 2,922) are drawn as triangles at 150 with the true value in the label.

### Repository/preprint noise (follow-up, same day)

- "Search Provenance" (87-2, the only humanities_and_arts cluster and the most recent) is not a field: 334 Zenodo deposits (DOI 10.5281), 305 with the author "Lee Sharks" and other heteronyms of the same project ("Crimson Hexagonal Archive", "New Human Standing Canon"). Half of them are gone from the 2026-10-14 snapshot (OpenAlex API returns 404).
- Cause: step 02 (`nodes_query.sql`) keeps `type_openalex = 'article'`; OpenAlex types many deposits as articles. In q20260629, 519k of 80M clustered works (0.65%) are Zenodo/figshare/arXiv and about 0.6M more are SSRN. Many figshare items are journal supplementary files (figshare with ACS 10.1021 / PLOS 10.1371 DOIs), e.g. the PRISMA cluster is figshare deposits citing the PRISMA 2020 statement.
- New `06-subquery_reports/noise_sources.py` (repositories + preprint servers, by source name or DOI prefix) and `scan_cluster_quality.py` -> `cluster_quality/`. In the 1,211 clusters: 7,535 of 475,448 papers are noise (4,395 repositories, 3,149 preprint servers). Clusters with noise >= 50%: Search Provenance (100%), PRISMA Evidence Reviews (55.8%). Next: Cardiometabolic Genetics 47.0%, Breast Endocrine Therapy 44.1%, Burden and Cancer Trends 38.9%, AI in Financial Economics 33.3% (SSRN).
- 19 clusters have one author on >= 50% of papers; apart from 87-2 they are lab-driven niches in mainstream journals, kept.
- Profile: `repository_noise` (%) added after `old_description`; all 1,211 rows and all original values unchanged (checked against `cluster_profile.orig.xlsx`).
- Charts: `--max-noise 50` leaves out 87-2 and 3-35 -> 1,209 clusters shown; humanities_and_arts no longer has any cluster.
- Step 02: `02-get_query_subset/templates/nodes_query_articles_no_preprints.sql` for future queries. On the June snapshot it removes 11.4% of 2025 English articles (Zenodo 497k, figshare ~130k, arXiv, SSRN, OSF, ...). q20260629's own SQL is unchanged.
- Not done: re-running steps 02-06 without the noise (would change all clusters). Recomputing cluster stats without noise docs (tested ad hoc) would drop 11 clusters from the filter and add 7.
- Follow-up: "Reactions Weekly" (Springer adverse-drug-reaction digest; items titled e.g. "Naproxen", "Multiple drugs") added to `BANNED_SOURCES` in `noise_sources.py`, so it counts in `repository_noise` and is excluded by the step-02 template. Chart default is now `--max-noise 30`: 9 clusters left out -> 1,202 shown: Search Provenance 100%, ASHP 2024 Posters 98.8%, Inflammatory Small Molecules 76.9%, Thermogel Biomedical Delivery 59.4%, PRISMA Evidence Reviews 55.8%, Cardiometabolic Genetics 47.0%, Breast Endocrine Therapy 44.1%, Burden and Cancer Trends 38.9%, AI in Financial Economics 33.3%. Profile values still unchanged apart from `repository_noise`.
- Other single-source clusters, not acted on: Complement Disease Therapies (99% Immunobiology, ave_py 2025.0), Hand-Based Anatomy Mnemonics (94% Asian Journal of Surgery), NHS Reform and Capacity (94% BMJ), UK Health Policy (87% BMJ).
- Four single-source clusters reviewed; none is a research field. The live OpenAlex API has since re-typed most of their papers. Added to the new `06-subquery_reports/cluster_exclusions.csv` and left out of the charts (`manual_exclusion` column in the profile):
  - 66-1 NHS Reform and Capacity (1,035 papers): BMJ news, 93% single author; now typed mostly "other"/"editorial".
  - 47-5 UK Health Policy (310): BMJ news and opinion.
  - 52-15 Hand-Based Anatomy Mnemonics (62): "Hand as Foot" letters in Asian Journal of Surgery; now typed "letter".
  - 102-3 Complement Disease Therapies (165): one conference-abstract issue, Immunobiology 230(4) 2025.
- Charts now show 1,198 clusters (9 noise >= 30%, 4 manual).
- Research-type scan: `scan_cluster_quality.py` now computes `nonresearch_share` = share of a cluster's papers whose type in the 2026-10-14 JSONL is not in `RESEARCH_TYPES` (article, review, conference-paper, book-chapter; in `noise_sources.py`). New Athena table `default.openalex_works_type_2026_10_14` (id, type). Two full JSONL scans were run (first with a too-strict "not article" rule; the Athena result cache did not hit), ~$7.
  - Clustered papers by current type: article 389,743, conference-paper 67,101, conference-abstract 4,618, review 2,709, preprint 2,701, editorial 1,158, other 845, erratum 492.
  - Only 1 cluster >= 50% (51-10 Advanced NSCLC Therapies, 71% conference abstracts, mostly ASCO/JCO); 11 >= 20% (oncology clusters with ASCO/ASH abstracts, SSRN clusters).
  - The 4 manually excluded clusters score low here (BMJ news 5-7% 'other' in the Oct release), but the live API (late Nov) types 65-75% of them as other/letter/abstract: OpenAlex is re-typing quickly, so the October release lags.
- JSONL fields available for a research-only rule (sample of 123k records): `type` (25 values incl. conference-paper vs conference-abstract, letter, editorial, other, erratum, retraction, book-review, paratext, dataset, dissertation, preprint, supplementary-materials), `is_xpac` (26% true), `is_paratext`, `is_retracted`, `primary_location.source.type` (journal/repository/conference/ebook platform/book series), `primary_location.version`, `indexed_in`, `has_fulltext`. Pass rates in the sample: type whitelist 80.9%, + not xpac 64.1%, + source.type != repository 56.7%.
- Profile: `nonresearch_noise` (%) added after `repository_noise`; values unchanged otherwise. Charts: `--max-nonresearch 30` leaves out 3-10 CD20xCD3 Lymphoma Engagers (35.3%) and 51-10 Advanced NSCLC Therapies (71.0%). Charts now show 1,196 clusters (15 left out: 9 repository/preprint, 2 non-research, 4 manual); the caption summarises this on a second line.
- OpenAlex snapshots are quarterly since 2025-01 (RELEASE_NOTES.txt: second Wednesday of January, April, July, October). Next: 2027-01-13. The user prefers to wait for it before re-running step 01 with the research-type columns. The public bucket also has a parquet copy (`s3://openalex/data/parquet/works/`, 744 GB, 51 columns incl. type, is_xpac, is_paratext, is_retracted, primary_location.source.type/is_core) that step 01 could read instead of JSONL.
- Citation chart cap lowered to 120 (`--y-cap` default): 12 clusters drawn as triangles at the cap.
- Decisions for the January 2027 release (user, 2026-11-27): try OpenAlex's parquet copy for step 01 and keep the new fields (is_xpac, is_paratext, is_retracted, primary source type/version, source.is_core from CWTS); repeat this cleaning and experiment with further cleaning. Articles whose primary location is a repository may be excluded: the goal is high-quality topics, and losing some papers is acceptable.
- Charts: legend shows all 6 fields again (humanities_and_arts included). Added 12 per-field charts in `micro/by_field/` (citations and normalized citations x 6 fields) with the full chart's axes and bubble sizes; humanities_and_arts is empty (its only cluster, Search Provenance, is excluded). Per-field counts: engineering 726, medical 267, social 116, natural 82, agricultural 5, humanities 0 (= 1,196).
- Deck: `Emerging Research 2026.pptx` (16 slides) in the subquery folder, built by the new `charts/build_emerging_deck.py` from the reference deck's design (title slide, OpenAlex process row up to emerging-front detection, figure-slide frame); all DENSO/patent content and media removed. Counts on the methods slide: 510,372,821 → 146,777,398 (1990-2026, English, article) → 79,963,281 (largest component) → 124 macro / 2,510 meso / 191,299 micro → 1,211 fronts; 15 excluded → 1,196 shown. Visual QA with LibreOffice 26.8.3 unpacked in the session scratchpad (not installed system-wide); python-pptx in a scratch venv.
