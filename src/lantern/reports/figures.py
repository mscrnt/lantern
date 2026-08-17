"""Matplotlib figure rendering for run reports.

Uses ``matplotlib.figure.Figure`` directly (no pyplot, no GUI backend, no
global state), so figures render identically in headless environments.
Figures are illustrations of computed results, never evidence themselves.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pandas as pd
from matplotlib.figure import Figure

_Q_FLOOR = 1e-300  # guard for -log10 on extremely small q-values
_HIGHLIGHT_COLORS = ("#c0392b", "#2c3e50", "#8e44ad", "#16a085", "#d35400", "#2980b9")


def plot_effect_vs_significance(
    results: pd.DataFrame,
    path: Path,
    *,
    effect_column: str = "cohens_d",
    q_column: str = "q_value",
    gene_column: str = "gene",
    significance_threshold: float = 0.05,
    highlight_gene: str | None = None,
    title: str = "Per-gene effect size vs FDR-adjusted significance",
) -> Path:
    """Scatter each gene's effect size against ``-log10(q)`` and save a PNG.

    Genes with ``q < significance_threshold`` are emphasized, a dashed line
    marks the threshold, and ``highlight_gene`` (when given and present) is
    annotated by name. Parent directories are created; returns ``path``.
    """
    effect = results[effect_column].to_numpy(dtype=np.float64)
    q_values = results[q_column].to_numpy(dtype=np.float64)
    neg_log_q = -np.log10(np.clip(q_values, _Q_FLOOR, None))
    significant = q_values < significance_threshold

    fig = Figure(figsize=(7.5, 5.5), dpi=150)
    ax = fig.subplots()
    ax.scatter(
        effect[~significant],
        neg_log_q[~significant],
        s=30,
        color="#9aa0a6",
        label=f"q >= {significance_threshold:g}",
        zorder=2,
    )
    ax.scatter(
        effect[significant],
        neg_log_q[significant],
        s=42,
        color="#c0392b",
        label=f"q < {significance_threshold:g}",
        zorder=3,
    )
    ax.axhline(
        -np.log10(significance_threshold),
        linestyle="--",
        linewidth=1.0,
        color="#666666",
        zorder=1,
    )

    if highlight_gene is not None:
        genes = results[gene_column].astype(str)
        matches = np.flatnonzero((genes == highlight_gene).to_numpy())
        if matches.size:
            idx = int(matches[0])
            ax.annotate(
                highlight_gene,
                xy=(effect[idx], neg_log_q[idx]),
                xytext=(8, 8),
                textcoords="offset points",
                fontsize=9,
                fontweight="bold",
            )

    ax.set_xlabel("Cohen's d (cohort A - cohort B)")
    ax.set_ylabel("-log10(q)  [Benjamini-Hochberg adjusted]")
    ax.set_title(title, fontsize=10)
    ax.legend(loc="best", fontsize=8)
    ax.grid(True, linewidth=0.3, alpha=0.5)
    fig.tight_layout()

    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    return path


def plot_volcano(
    results: pd.DataFrame,
    path: Path,
    *,
    effect_column: str = "mean_difference",
    q_column: str = "q_value",
    gene_column: str = "gene",
    significance_threshold: float = 0.05,
    highlight_genes: dict[str, str] | None = None,
    title: str = "Volcano: effect size vs FDR-adjusted significance",
    x_label: str = "Mean difference (MSI - MSS)",
) -> Path:
    """Volcano plot: per-gene effect size vs ``-log10(q)``, saved as PNG.

    Rows with NaN q (untested genes) are omitted. ``highlight_genes`` maps a
    display label to the exact gene-column value to annotate (e.g.
    ``{"WRN": "WRN (7486)"}``); labels absent from the data are skipped
    silently — the report text, not the figure, accounts for absences.
    """
    plotted = results.loc[results[q_column].notna()]
    effect = plotted[effect_column].to_numpy(dtype=np.float64)
    q_values = plotted[q_column].to_numpy(dtype=np.float64)
    neg_log_q = -np.log10(np.clip(q_values, _Q_FLOOR, None))
    significant = q_values < significance_threshold

    fig = Figure(figsize=(7.5, 5.5), dpi=150)
    ax = fig.subplots()
    ax.scatter(
        effect[~significant],
        neg_log_q[~significant],
        s=14,
        color="#9aa0a6",
        alpha=0.6,
        label=f"q >= {significance_threshold:g}",
        zorder=2,
    )
    ax.scatter(
        effect[significant],
        neg_log_q[significant],
        s=18,
        color="#e67e22",
        alpha=0.8,
        label=f"q < {significance_threshold:g}",
        zorder=3,
    )
    ax.axhline(
        -np.log10(significance_threshold),
        linestyle="--",
        linewidth=1.0,
        color="#666666",
        zorder=1,
    )
    genes = plotted[gene_column].astype(str).to_numpy()
    for i, (label, column) in enumerate(sorted((highlight_genes or {}).items())):
        matches = np.flatnonzero(genes == column)
        if not matches.size:
            continue
        idx = int(matches[0])
        color = _HIGHLIGHT_COLORS[i % len(_HIGHLIGHT_COLORS)]
        ax.scatter([effect[idx]], [neg_log_q[idx]], s=60, color=color, zorder=4)
        ax.annotate(
            label,
            xy=(effect[idx], neg_log_q[idx]),
            xytext=(6, 6),
            textcoords="offset points",
            fontsize=9,
            fontweight="bold",
            color=color,
        )
    ax.set_xlabel(x_label)
    ax.set_ylabel("-log10(q)  [Benjamini-Hochberg adjusted]")
    ax.set_title(title, fontsize=10)
    ax.legend(loc="best", fontsize=8)
    ax.grid(True, linewidth=0.3, alpha=0.5)
    fig.tight_layout()

    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    return path


def plot_group_comparison(
    group_a: pd.Series,
    group_b: pd.Series,
    path: Path,
    *,
    labels: tuple[str, str] = ("MSI", "MSS"),
    y_label: str = "Gene-effect score",
    title: str = "Per-cohort score distribution",
) -> Path:
    """Box plot plus deterministic strip of per-line scores for two cohorts.

    NaN values are dropped per group. Point jitter is deterministic (evenly
    spaced offsets, no RNG) so re-rendering a run reproduces the figure
    byte-for-byte up to matplotlib versioning.
    """
    values_a = group_a.dropna().to_numpy(dtype=np.float64)
    values_b = group_b.dropna().to_numpy(dtype=np.float64)

    fig = Figure(figsize=(5.5, 5.5), dpi=150)
    ax = fig.subplots()
    ax.boxplot(
        [values_a, values_b],
        positions=[1, 2],
        widths=0.5,
        showfliers=False,
        medianprops={"color": "#2c3e50"},
    )

    def jitter(n: int, center: float) -> npt.NDArray[np.float64]:
        if n == 0:
            return np.empty(0, dtype=np.float64)
        offsets = (np.arange(n) % 7 - 3) / 3.0 * 0.12
        return center + offsets

    ax.scatter(jitter(values_a.size, 1.0), values_a, s=18, color="#c0392b", alpha=0.7, zorder=3)
    ax.scatter(jitter(values_b.size, 2.0), values_b, s=12, color="#7f8c8d", alpha=0.5, zorder=3)
    ax.set_xticks([1, 2])
    ax.set_xticklabels([f"{labels[0]} (n={values_a.size})", f"{labels[1]} (n={values_b.size})"])
    ax.axhline(0.0, linestyle=":", linewidth=0.8, color="#999999")
    ax.set_ylabel(y_label)
    # Long titles (gene + full arm display name) overflow this narrow canvas;
    # wrap deterministically instead of letting matplotlib clip at the edge.
    ax.set_title("\n".join(textwrap.wrap(title, width=48)) or title, fontsize=10)
    ax.grid(True, axis="y", linewidth=0.3, alpha=0.5)
    fig.tight_layout()

    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    return path


def plot_concordance_scatter(
    ours: pd.Series,
    published: pd.Series,
    path: Path,
    *,
    x_label: str,
    y_label: str,
    title: str,
    annotation: str = "",
) -> Path:
    """Scatter of our per-line scores against published per-line scores.

    Draws the identity line for reference and an optional annotation box
    (e.g. Pearson/Spearman/n) in the upper-left corner.
    """
    x = ours.to_numpy(dtype=np.float64)
    y = published.to_numpy(dtype=np.float64)

    fig = Figure(figsize=(5.5, 5.5), dpi=150)
    ax = fig.subplots()
    ax.scatter(x, y, s=16, color="#2980b9", alpha=0.6, zorder=3)
    if x.size:
        low = float(min(np.nanmin(x), np.nanmin(y)))
        high = float(max(np.nanmax(x), np.nanmax(y)))
        ax.plot([low, high], [low, high], linestyle="--", linewidth=1.0, color="#666666")
    if annotation:
        ax.text(
            0.03,
            0.97,
            annotation,
            transform=ax.transAxes,
            fontsize=8,
            verticalalignment="top",
            bbox={"boxstyle": "round", "facecolor": "#f8f8f8", "alpha": 0.9},
        )
    ax.set_xlabel(x_label)
    ax.set_ylabel(y_label)
    ax.set_title(title, fontsize=10)
    ax.grid(True, linewidth=0.3, alpha=0.5)
    fig.tight_layout()

    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    return path
