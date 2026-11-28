#!/usr/bin/env Rscript
# Micro-cluster scatterplots colored by science field (style of references/image.png).
#
#   1) Average publication year vs average citations
#   2) Average publication year vs average normalized citations (yearly_rank_citations)
#
# Point size = publications. Labels (ggrepel) = short_name (--names new) or
# old_short_name (--names old). Clusters with repository_noise >= --max-noise
# (default 30, in %) are left out, and so are clusters with a non-empty
# manual_exclusion (from 06-subquery_reports/cluster_exclusions.csv), and clusters
# with nonresearch_noise >= --max-nonresearch (default 30, in %).
#
# Input: 06-subquery_reports/excel/snapshot_{SNAPSHOT}_{QUERY}/{SUBQUERY}/micro/cluster_profile_micro.csv
#        written by 06-subquery_reports/enrich_cluster_profile.py
# Output (same folder):
#   fig_scatter_micro_field_PY_x_citations[_oldnames].png
#   fig_scatter_micro_field_PY_x_rank[_oldnames].png
#   by_field/fig_scatter_micro_field_{PY_x_citations,PY_x_rank}_{field}[_oldnames].png
#     one pair per field (--by-field yes|no, default yes), same axes, bubble sizes
#     and legend as the full charts
#
# Example:
#   Rscript charts/micro_field_scatterplots.R --snapshot 2026-06-26 --query q20260629 \
#     --subquery filters_ave_py_ge_2023_and_recency_py_ge_0_5_and_size_50-20261120

suppressPackageStartupMessages({
  library(dplyr)
  library(ggplot2)
  library(ggrepel)
})

`%||%` <- function(x, y) if (!is.null(x) && nzchar(trimws(as.character(x)))) x else y

parse_cli_args <- function(args) {
  out <- list()
  i <- 1
  while (i <= length(args)) {
    tok <- args[[i]]
    if (!startsWith(tok, "--")) stop(sprintf("Unexpected argument: %s", tok), call. = FALSE)
    if (grepl("=", tok, fixed = TRUE)) {
      out[[sub("^--([^=]+)=.*$", "\\1", tok)]] <- sub("^--[^=]+=", "", tok)
      i <- i + 1
    } else {
      if (i == length(args)) stop(sprintf("Missing value for %s", tok), call. = FALSE)
      out[[sub("^--", "", tok)]] <- args[[i + 1]]
      i <- i + 2
    }
  }
  out
}

# Colors sampled from the legend of references/image.png and un-blended from
# white at alpha 0.7, so points drawn at POINT_ALPHA reproduce the reference.
FIELD_COLORS <- c(
  agricultural_and_veterinary_sciences = "#0B3320",
  engineering_and_technology           = "#818E98",
  humanities_and_arts                  = "#EEEC3D",
  medical_and_health_sciences          = "#3491FC",
  natural_sciences                     = "#87D3B3",
  social_sciences                      = "#FB8431"
)
POINT_ALPHA <- 0.7

get_script_dir <- function() {
  a <- commandArgs(trailingOnly = FALSE)
  f <- a[grepl("^--file=", a)]
  if (length(f) > 0) dirname(normalizePath(sub("^--file=", "", f[[1]]))) else getwd()
}

# Pick which points get a label, like the reference figure: the largest
# clusters first, then points in the sparsest parts of the plot. A candidate is
# skipped when it sits too close to an already labeled point, so labels spread
# out instead of piling up in the dense core.
select_labels <- function(x, y, size, n_labels, n_largest, radius = 0.05, min_gap = 0.035) {
  nx <- (x - min(x)) / max(diff(range(x)), 1e-9)
  ny <- (y - min(y)) / max(diff(range(y)), 1e-9)
  d <- sqrt(outer(nx, nx, "-")^2 + outer(ny, ny, "-")^2)
  density <- rowSums(d < radius)

  chosen <- integer(0)
  try_add <- function(i) {
    if (length(chosen) >= n_labels) return(invisible(FALSE))
    if (length(chosen) == 0 || min(d[i, chosen]) >= min_gap) chosen <<- c(chosen, i)
  }
  for (i in order(-size)[seq_len(min(n_largest, length(size)))]) try_add(i)
  for (i in order(density, -size)) try_add(i)
  sort(chosen)
}

# Plot y after capping (used both for drawing and for fixing the axis range).
capped_y <- function(df, y_col, y_cap) {
  y <- df[[y_col]]
  if (!is.na(y_cap)) pmin(y, y_cap) else y
}

build_plot <- function(df, y_col, y_title, title, subtitle, n_labels, n_largest, y_cap = NA_real_, note = "",
                       x_limits = NULL, y_limits = NULL, size_limits = NULL) {
  d <- df %>% mutate(y = .data[[y_col]], capped = FALSE)
  if (!is.na(y_cap)) {
    d <- d %>% mutate(capped = y > y_cap, y = pmin(y, y_cap))
  }

  idx <- if (nrow(d) > 0) select_labels(d$x, d$y, d$publications, n_labels, n_largest) else integer(0)
  idx <- sort(union(idx, which(d$capped)))
  d$label <- rep("", nrow(d))
  d$label[idx] <- d$name_label[idx]
  capped_idx <- which(d$capped)
  d$label[capped_idx] <- sprintf("%s (%s)", d$name_label[capped_idx],
                                 prettyNum(round(d[[y_col]][capped_idx]), big.mark = ",", preserve.width = "none"))

  caption <- paste0("Data points sized by number of publications.", note)
  if (length(capped_idx) > 0) {
    caption <- sprintf(
      "Triangles: %d clusters above %s, drawn at the cap; the true value is in brackets. %s",
      length(capped_idx), format(y_cap, big.mark = ","), caption
    )
  }

  # Draw big points first so small ones stay visible on top.
  d <- d %>% arrange(desc(publications))

  # Invisible corners keep the axes, ticks and grid even when a chart has no points.
  corners <- if (!is.null(x_limits) && !is.null(y_limits)) data.frame(x = x_limits, y = y_limits) else d[0, c("x", "y")]

  ggplot(d, aes(x = x, y = y)) +
    geom_blank(data = corners, aes(x = x, y = y), inherit.aes = FALSE) +
    # show.legend = TRUE keeps legend keys for fields with no points (ggplot2 >= 3.5).
    geom_point(aes(color = field, size = publications, shape = capped), alpha = POINT_ALPHA, stroke = 0,
               show.legend = TRUE) +
    geom_text_repel(
      aes(label = label),
      size = 3.1,
      family = "sans",
      max.overlaps = Inf,
      box.padding = 0.4,
      point.padding = 0.2,
      min.segment.length = 0.2,
      segment.color = "grey35",
      segment.size = 0.35,
      force = 2,
      max.time = 5,
      max.iter = 50000,
      seed = 42,
      show.legend = FALSE
    ) +
    scale_color_manual(values = FIELD_COLORS, limits = names(FIELD_COLORS), drop = FALSE, name = "Fields") +
    scale_shape_manual(values = c(`FALSE` = 16, `TRUE` = 17), limits = c(FALSE, TRUE), guide = "none") +
    scale_size_area(max_size = 12, limits = size_limits, breaks = c(1000, 2000, 3000), name = "Publications") +
    scale_x_continuous(breaks = scales::breaks_width(0.5)) +
    coord_cartesian(xlim = x_limits, ylim = y_limits) +
    labs(title = title, subtitle = subtitle, x = "Average Publication Year (ave_PY)", y = y_title,
         caption = caption) +
    guides(
      color = guide_legend(order = 1, nrow = 2, byrow = FALSE,
                           override.aes = list(size = 5, alpha = POINT_ALPHA, shape = 16)),
      size = guide_legend(order = 2, nrow = 1, override.aes = list(color = "grey20", alpha = 0.8, shape = 16))
    ) +
    theme_minimal(base_size = 13) +
    theme(
      plot.title = element_text(face = "bold", hjust = 0.5, size = 16),
      plot.subtitle = element_text(hjust = 0.5, color = "grey30"),
      plot.caption = element_text(face = "italic", color = "grey20"),
      panel.grid.minor.y = element_blank(),
      legend.position = "bottom",
      legend.box = "horizontal",
      legend.title = element_text(size = 13),
      legend.text = element_text(size = 11),
      plot.background = element_rect(fill = "white", color = NA)
    )
}

main <- function() {
  args <- parse_cli_args(commandArgs(trailingOnly = TRUE))
  snapshot <- args[["snapshot"]] %||% stop("--snapshot is required", call. = FALSE)
  query <- args[["query"]] %||% stop("--query is required", call. = FALSE)
  subquery <- args[["subquery"]] %||% stop("--subquery is required", call. = FALSE)
  names_mode <- tolower(args[["names"]] %||% "new")
  if (!names_mode %in% c("new", "old")) stop("--names must be 'new' or 'old'", call. = FALSE)
  n_labels <- as.integer(args[["n-labels"]] %||% "75")
  n_largest <- as.integer(args[["n-largest"]] %||% "15")
  y_cap <- as.numeric(args[["y-cap"]] %||% "120")
  max_noise <- as.numeric(args[["max-noise"]] %||% "30")
  max_nonresearch <- as.numeric(args[["max-nonresearch"]] %||% "30")
  width <- as.numeric(args[["width"]] %||% "16")
  height <- as.numeric(args[["height"]] %||% "10")
  dpi <- as.numeric(args[["dpi"]] %||% "300")
  subtitle <- args[["subtitle"]] %||% NULL
  by_field <- tolower(args[["by-field"]] %||% "yes") %in% c("yes", "true", "1")

  repo_root <- normalizePath(file.path(get_script_dir(), ".."), mustWork = FALSE)
  micro_dir <- file.path(repo_root, "06-subquery_reports", "excel",
                         sprintf("snapshot_%s_%s", snapshot, query), subquery, "micro")
  in_csv <- args[["input"]] %||% file.path(micro_dir, "cluster_profile_micro.csv")
  micro_dir <- args[["out-dir"]] %||% micro_dir
  if (!file.exists(in_csv)) stop(sprintf("Missing %s; run enrich_cluster_profile.py first.", in_csv), call. = FALSE)

  raw <- read.csv(in_csv, stringsAsFactors = FALSE, check.names = FALSE)
  name_col <- if (names_mode == "old") "old_short_name" else "short_name"
  if (!name_col %in% names(raw)) stop(sprintf("Column %s not found in %s", name_col, in_csv), call. = FALSE)

  df <- raw %>%
    mutate(
      x = if ("ave_py_exact" %in% names(raw)) coalesce(as.numeric(ave_py_exact), as.numeric(ave_py)) else as.numeric(ave_py),
      field = factor(field, levels = names(FIELD_COLORS)),
      name_label = trimws(.data[[name_col]])
    ) %>%
    filter(!is.na(x), !is.na(field))

  if (nrow(df) < nrow(raw)) cat(sprintf("[warn] dropped %d rows without x or field\n", nrow(raw) - nrow(df)))

  # Tag clusters to leave out: mostly repository/preprint deposits, mostly non-research
  # items (letters, news, conference abstracts, ...), or excluded by hand
  # (06-subquery_reports/cluster_exclusions.csv). The first matching reason wins.
  df$excl <- NA_character_
  if ("repository_noise" %in% names(df)) {
    df$excl[is.na(df$excl) & !is.na(df$repository_noise) & df$repository_noise >= max_noise] <- "noise"
  } else {
    cat("[warn] repository_noise column missing; no noise filter applied\n")
  }
  if ("nonresearch_noise" %in% names(df)) {
    df$excl[is.na(df$excl) & !is.na(df$nonresearch_noise) & df$nonresearch_noise >= max_nonresearch] <- "nonresearch"
  }
  if ("manual_exclusion" %in% names(df)) {
    df$excl[is.na(df$excl) & !is.na(df$manual_exclusion) & trimws(df$manual_exclusion) != ""] <- "manual"
  }
  excl_labels <- c(
    noise = sprintf("with >= %g%% repository/preprint papers", max_noise),
    nonresearch = sprintf("with >= %g%% non-research items", max_nonresearch),
    manual = "after manual review"
  )
  for (k in names(excl_labels)) {
    e <- df %>% filter(excl == k)
    cat(sprintf("[filter] %s %s: %d\n", k, excl_labels[[k]], nrow(e)))
    for (i in seq_len(nrow(e))) cat(sprintf("  - %s %s\n", e$cluster_code[i], e$name_label[i]))
  }
  excl_note <- function(rows) {
    counts <- table(factor(rows$excl, levels = names(excl_labels)))
    parts <- sprintf("%d %s", counts, excl_labels)[counts > 0]
    if (length(parts) == 0) return("")
    sprintf("\nNot shown: %d %s (%s).", sum(counts), if (sum(counts) == 1) "cluster" else "clusters",
            paste(parts, collapse = ", "))
  }
  all_rows <- df
  df <- df %>% filter(is.na(excl))
  noise_note <- excl_note(all_rows)

  subtitle <- subtitle %||% sprintf("%s emerging micro clusters, colored by field", format(nrow(df), big.mark = ","))
  suffix <- if (names_mode == "old") "_oldnames" else ""

  cat(sprintf("[config] input: %s\n[config] labels: %s (%d labels, %d largest)\n", in_csv, name_col, n_labels, n_largest))
  print(table(df$field))

  charts <- list(
    list(y_col = "ave_citations", y_title = "Average Citations (ave_citations)",
         title = "Average Citations vs. Average Publication Year", stem = "PY_x_citations", y_cap = y_cap),
    list(y_col = "yearly_rank_citations", y_title = "Average Normalized Citations, ranked (yearly_rank_citations)",
         title = "Average Normalized Citations vs. Average Publication Year", stem = "PY_x_rank", y_cap = NA_real_)
  )
  # Axis ranges and bubble sizes come from the full chart, so the per-field charts
  # have the same dimensions and are directly comparable.
  x_limits <- range(df$x)
  size_limits <- c(0, max(df$publications))
  by_field_dir <- file.path(micro_dir, "by_field")

  for (ch in charts) {
    y_limits <- range(capped_y(df, ch$y_col, ch$y_cap), na.rm = TRUE)
    p <- build_plot(df, ch$y_col, ch$y_title, ch$title, subtitle, n_labels, n_largest,
                    y_cap = ch$y_cap, note = noise_note,
                    x_limits = x_limits, y_limits = y_limits, size_limits = size_limits)
    out <- file.path(micro_dir, sprintf("fig_scatter_micro_field_%s%s.png", ch$stem, suffix))
    ggsave(out, p, width = width, height = height, dpi = dpi, bg = "white")
    cat(sprintf("[done] %s\n", out))

    if (!by_field) next
    dir.create(by_field_dir, showWarnings = FALSE, recursive = TRUE)
    for (f in names(FIELD_COLORS)) {
      fd <- df %>% filter(field == f)
      pretty_field <- tools::toTitleCase(gsub("_", " ", f))
      f_sub <- sprintf("%s of %s emerging micro clusters: %s", format(nrow(fd), big.mark = ","),
                       format(nrow(df), big.mark = ","), pretty_field)
      p <- build_plot(fd, ch$y_col, ch$y_title, sprintf("%s: %s", ch$title, pretty_field), f_sub,
                      n_labels, n_largest, y_cap = ch$y_cap, note = excl_note(all_rows %>% filter(field == f)),
                      x_limits = x_limits, y_limits = y_limits, size_limits = size_limits)
      out <- file.path(by_field_dir, sprintf("fig_scatter_micro_field_%s_%s%s.png", ch$stem, f, suffix))
      ggsave(out, p, width = width, height = height, dpi = dpi, bg = "white")
      cat(sprintf("[done] %s (%d clusters)\n", out, nrow(fd)))
    }
  }
}

main()
