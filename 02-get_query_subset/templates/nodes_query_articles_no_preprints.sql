-- Template for 02-get_query_subset/{SNAPSHOT}/{QUERY}/nodes_query.sql
-- English articles 1990-2026, WITHOUT deposit repositories (Zenodo, figshare, arXiv),
-- preprint / working-paper servers (SSRN, RePEc, bioRxiv/medRxiv, OSF, ...) and
-- banned non-research digests (Reactions Weekly).
-- OpenAlex types many of those deposits as 'article', so type_openalex alone lets them in.
-- The exclusion condition is generated from 06-subquery_reports/noise_sources.py
-- (python 06-subquery_reports/noise_sources.py); keep the two in sync.
-- Copy this file into the query folder and adjust the other filters as needed.
CREATE TABLE nodes_query
WITH (
    format = 'PARQUET',
    partitioned_by = ARRAY['publication_year'],
    external_location = 's3://openalex-results/snapshot_{SNAPSHOT}/queries/{QUERY}/nodes_query/'
) AS
SELECT
    id,
    doi,
    title,
    abstract,
    language,
    type_openalex,
    citations,
    publication_source,
    countries,
    institutions,
    authors,
    publication_year
FROM
    nodes_snapshot
WHERE
    publication_year >= 1990
    AND publication_year <= 2026
    AND type_openalex = 'article'
    AND language = 'en'
    AND NOT COALESCE(
    (publication_source IN ('Zenodo (CERN European Organization for Nuclear Research)', 'Figshare', 'arXiv (Cornell University)', 'ArXiv.org', 'SSRN Electronic Journal', 'RePEc: Research Papers in Economics', 'Munich Personal RePEc Archive (Ludwig Maximilian University of Munich)', 'Munich Personal RePEc Archive (Munich University)', 'EconStor Preprints', 'bioRxiv (Cold Spring Harbor Laboratory)', 'medRxiv', 'OSF Preprints', 'SocArXiv', 'PsyArXiv', 'CrimRxiv', 'INA-Rxiv', 'IACAPAP ArXiv', 'AI-EDU arxiv.', 'ChemRxiv', 'TechRxiv', 'Preprints.org', 'Preprints', 'Research Square', 'Research square', 'Research Square (Research Square)', 'Authorea', 'Authorea (Authorea)', 'Qeios', 'AIJR Preprints', 'Keldysh Institute Preprints', 'Reactions Weekly')
     OR lower(publication_source) LIKE '%figshare%'
     OR lower(publication_source) LIKE '%(osf preprints)'
     OR regexp_extract(doi, '10\.\d+') IN ('10.5281', '10.6084', '10.48550', '10.2139', '10.21203', '10.20944', '10.31219', '10.31234', '10.31235', '10.26434', '10.36227', '10.22541', '10.32388')), false);
