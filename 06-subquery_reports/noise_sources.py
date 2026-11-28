"""Sources counted as "noise": deposit repositories, preprint servers and banned sources.

OpenAlex types many deposits on these platforms as 'article', so they pass a
`type_openalex = 'article'` filter. Used by scan_cluster_quality.py (per-cluster
`noise_share` / `repository_noise`) and by the step-02 template
02-get_query_subset/templates/nodes_query_articles_no_preprints.sql, whose
exclusion condition is generated from this module:

    python 06-subquery_reports/noise_sources.py   # prints the SQL condition

A work is noise when its `publication_source` (primary_location.source.display_name)
matches the lists/patterns below, or its DOI prefix belongs to one of the platforms.

Not counted: HAL (open archive, mostly deposited copies of published papers),
F1000Research / Wellcome Open Research / Open Research Europe / Gates Open Research
(peer-reviewed publishing platforms), and conference "Preprints of Papers" series.
"""

from __future__ import annotations

# Deposit repositories (Zenodo, figshare, arXiv).
REPOSITORY_SOURCES = [
    "Zenodo (CERN European Organization for Nuclear Research)",
    "Figshare",
    "arXiv (Cornell University)",
    "ArXiv.org",
]
REPOSITORY_SOURCE_PATTERNS = ["%figshare%"]  # institutional figshare instances; matched on lower()
REPOSITORY_DOI_PREFIXES = ["10.5281", "10.6084", "10.48550"]

# Preprint and working-paper servers.
PREPRINT_SOURCES = [
    "SSRN Electronic Journal",
    "RePEc: Research Papers in Economics",
    "Munich Personal RePEc Archive (Ludwig Maximilian University of Munich)",
    "Munich Personal RePEc Archive (Munich University)",
    "EconStor Preprints",
    "bioRxiv (Cold Spring Harbor Laboratory)",
    "medRxiv",
    "OSF Preprints",
    "SocArXiv",
    "PsyArXiv",
    "CrimRxiv",
    "INA-Rxiv",
    "IACAPAP ArXiv",
    "AI-EDU arxiv.",
    "ChemRxiv",
    "TechRxiv",
    "Preprints.org",
    "Preprints",
    "Research Square",
    "Research square",
    "Research Square (Research Square)",
    "Authorea",
    "Authorea (Authorea)",
    "Qeios",
    "AIJR Preprints",
    "Keldysh Institute Preprints",
]
PREPRINT_SOURCE_PATTERNS = ["%(osf preprints)"]  # OSF family (AfricArXiv, LawArXiv, EarthArXiv, ...)
PREPRINT_DOI_PREFIXES = [
    "10.2139",   # SSRN
    "10.21203",  # Research Square
    "10.20944",  # Preprints.org
    "10.31219",  # OSF Preprints
    "10.31234",  # PsyArXiv
    "10.31235",  # SocArXiv
    "10.26434",  # ChemRxiv
    "10.36227",  # TechRxiv
    "10.22541",  # Authorea
    "10.32388",  # Qeios
]
# bioRxiv/medRxiv DOIs (10.1101) are shared with Cold Spring Harbor journals, so
# they are matched by source name only.

# Other banned sources: digests / newsletters whose items are typed 'article' but are
# not research papers. Matched by exact source name (their DOI prefixes are shared
# with real journals).
BANNED_SOURCES = [
    "Reactions Weekly",  # Springer adverse-drug-reaction case digest (e.g. cluster "ASHP 2024 Posters")
]


# OpenAlex `type` values that count as research output (original research, reviews,
# full conference papers, book chapters). Everything else (letter, editorial, other
# [news], conference-abstract, erratum, retraction, paratext, book-review, dataset,
# dissertation, preprint, supplementary-materials, ...) is not a target.
RESEARCH_TYPES = ["article", "review", "conference-paper", "book-chapter"]


def sql_list(values: list[str]) -> str:
    return ", ".join("'" + v.replace("'", "''") + "'" for v in values)


def condition(sources: list[str], patterns: list[str], prefixes: list[str], *, src: str, doi: str) -> str:
    """SQL boolean: the work's source or DOI prefix matches. `src`/`doi` are column expressions."""
    parts = [f"{src} IN ({sql_list(sources)})"]
    parts += [f"lower({src}) LIKE '{p}'" for p in patterns]
    parts.append(f"regexp_extract({doi}, '10\\.\\d+') IN ({sql_list(prefixes)})")
    return "(" + "\n     OR ".join(parts) + ")"


def repository_condition(src: str = "publication_source", doi: str = "doi") -> str:
    return condition(REPOSITORY_SOURCES, REPOSITORY_SOURCE_PATTERNS, REPOSITORY_DOI_PREFIXES, src=src, doi=doi)


def preprint_condition(src: str = "publication_source", doi: str = "doi") -> str:
    return condition(PREPRINT_SOURCES, PREPRINT_SOURCE_PATTERNS, PREPRINT_DOI_PREFIXES, src=src, doi=doi)


def noise_condition(src: str = "publication_source", doi: str = "doi") -> str:
    return condition(
        REPOSITORY_SOURCES + PREPRINT_SOURCES + BANNED_SOURCES,
        REPOSITORY_SOURCE_PATTERNS + PREPRINT_SOURCE_PATTERNS,
        REPOSITORY_DOI_PREFIXES + PREPRINT_DOI_PREFIXES,
        src=src,
        doi=doi,
    )


if __name__ == "__main__":
    print(noise_condition())
