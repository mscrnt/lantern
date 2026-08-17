"""Analysis stages of a reproduction run, as independently testable functions.

Each stage is a pure-ish function over DataFrames and pre-registered
parameters: the genome-wide Welch+BH scan (every gene reported, exclusions
reasoned, never silently dropped), per-line concordance against published
scores, the falsification battery (expected ranks, negative controls, seeded
label permutations, lineage-preserving permutations, cross-check-instrument
threshold sensitivity, the lineage-restricted pre-specified-family stage),
and the confounder accounting. No I/O here — the pipeline wires files.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd
from scipy import stats as scipy_stats

from lantern.analysis.statistics import (
    benjamini_hochberg_subset,
    binary_confusion_matrix,
    grouped_permutation_masks,
    hedges_correction,
    permutation_hit_counts,
    permutation_masks,
    pooled_cohens_d,
    welch_confidence_interval,
    welch_scan,
)

if TYPE_CHECKING:
    import numpy.typing as npt

    from lantern.reproduce.cohort import ArmCohort
    from lantern.reproduce.config import (
        CrossCheckInstrument,
        Guardrails,
        RestrictedConfig,
    )

_EXCLUSION_INSUFFICIENT_N = "insufficient_n"
_EXCLUSION_EXCESS_MISSING = "excess_missing"
_MIN_SCAN_GROUP = 2


class StageError(RuntimeError):
    """A pipeline stage failed in a way that must halt the run."""


class ConcordanceHaltError(StageError):
    """Same-data-version concordance fell below the halt threshold.

    This means OUR pipeline has a bug — halt and fix, never report around it.
    """


def resolve_gene_column(columns: list[str], symbol: str) -> str | None:
    """Resolve a gene symbol to its ``'SYMBOL (entrez)'`` matrix column.

    Returns ``None`` when the symbol is absent (the caller must report the
    absence, never silently drop it); raises on an ambiguous symbol.
    """
    matches = [column for column in columns if column.split(" ", 1)[0] == symbol]
    if not matches:
        return None
    if len(matches) > 1:
        raise StageError(f"gene symbol {symbol!r} is ambiguous in the matrix: {matches}")
    return matches[0]


@dataclass(frozen=True)
class ArmScan:
    """Genome-wide scan output for one arm.

    ``results`` has one row for EVERY gene column of the matrix — untested
    genes carry their ``exclusion_reason`` and NaN statistics instead of being
    dropped. ``matrix_values``/``is_msi``/``lineages`` are the aligned arrays
    the permutation battery reuses.
    """

    arm_id: str
    results: pd.DataFrame
    n_msi: int
    n_mss: int
    n_genes: int
    n_tested: int
    n_hits: int
    tested_columns: list[str]
    matrix_values: npt.NDArray[np.float64]
    is_msi: npt.NDArray[np.bool_]
    lineages: list[str]

    def gene_row(self, symbol: str) -> dict[str, Any] | None:
        """Return the results row for ``symbol`` as a dict, or ``None`` if absent."""
        column = resolve_gene_column(list(self.results["gene"]), symbol)
        if column is None:
            return None
        row = self.results.loc[self.results["gene"] == column]
        return {str(k): v for k, v in row.iloc[0].to_dict().items()}


def scan_arm(
    arm_id: str,
    matrix: pd.DataFrame,
    cohort: ArmCohort,
    guardrails: Guardrails,
) -> ArmScan:
    """Per-gene Welch (MSI vs MSS) + BH across the arm's full tested family.

    ``matrix`` is lines x genes with the line id as index. Guardrails (frozen
    before any statistics): a gene is tested only with at least
    ``min_models_per_arm`` non-missing models per arm and at most
    ``max_missing_fraction_per_arm`` missing in each arm. Every gene appears
    in the output with its exclusion reason where applicable.
    """
    cohort_frame = cohort.frame
    missing_lines = [line for line in cohort_frame["line_id"] if line not in matrix.index]
    if missing_lines:
        raise StageError(f"{arm_id}: cohort lines missing from matrix: {missing_lines[:5]}")
    aligned = matrix.loc[list(cohort_frame["line_id"])]
    values = aligned.to_numpy(dtype=np.float64)
    is_msi = cohort_frame["is_msi"].to_numpy(dtype=bool)
    n_msi_total, n_mss_total = int(is_msi.sum()), int((~is_msi).sum())

    scan = welch_scan(values, is_msi[np.newaxis, :], min_per_group=_MIN_SCAN_GROUP)
    ci_low, ci_high = welch_confidence_interval(scan, confidence_level=guardrails.confidence_level)
    d = pooled_cohens_d(scan)
    g = d * hedges_correction(scan.n_a, scan.n_b)

    n_a, n_b = scan.n_a[0], scan.n_b[0]
    frac_missing_msi = 1.0 - n_a / n_msi_total
    frac_missing_mss = 1.0 - n_b / n_mss_total
    enough_n = (n_a >= guardrails.min_models_per_arm) & (n_b >= guardrails.min_models_per_arm)
    missing_ok = (frac_missing_msi <= guardrails.max_missing_fraction_per_arm) & (
        frac_missing_mss <= guardrails.max_missing_fraction_per_arm
    )
    p_finite = np.isfinite(scan.p_value[0])
    tested = enough_n & missing_ok & p_finite

    exclusion = np.full(values.shape[1], None, dtype=object)
    exclusion[~missing_ok] = _EXCLUSION_EXCESS_MISSING
    exclusion[~enough_n] = _EXCLUSION_INSUFFICIENT_N  # insufficient n dominates
    exclusion[~p_finite & enough_n & missing_ok] = "degenerate_variance"

    q = benjamini_hochberg_subset(scan.p_value[0], tested)
    with np.errstate(invalid="ignore"):
        significant = tested & (q < guardrails.hit_q_threshold)
        is_hit = significant & (
            np.abs(scan.mean_difference[0]) >= guardrails.hit_min_abs_mean_difference
        )

    # Full-matrix coverage per gene (ALL screened models, cohort membership
    # irrelevant): a gene column can be "present" in the release matrix while
    # carrying values for only a small fraction of models — 'present' is not
    # 'measured'. Reported so an untested gene's exclusion is attributable to
    # matrix coverage vs label coverage without re-reading the raw CSV.
    n_matrix_models = int(matrix.shape[0])
    n_matrix_models_measured = matrix.notna().sum().to_numpy(dtype=np.int64)

    results = pd.DataFrame(
        {
            "gene": list(matrix.columns),
            "n_msi": n_a.astype(np.int64),
            "n_mss": n_b.astype(np.int64),
            "n_matrix_models_measured": n_matrix_models_measured,
            "n_matrix_models": np.full(values.shape[1], n_matrix_models, dtype=np.int64),
            "frac_missing_msi": frac_missing_msi,
            "frac_missing_mss": frac_missing_mss,
            "tested": tested,
            "exclusion_reason": exclusion,
            "mean_msi": scan.mean_a[0],
            "mean_mss": scan.mean_b[0],
            "mean_difference": scan.mean_difference[0],
            "ci_low": ci_low[0],
            "ci_high": ci_high[0],
            "cohens_d": d[0],
            "hedges_g": g[0],
            "t_statistic": scan.t_statistic[0],
            "p_value": scan.p_value[0],
            "q_value": q,
            "is_hit": is_hit,
        }
    )

    # rank_by_q: q ascending over tested genes (the paper ranked by Q value).
    tested_frame = results.loc[results["tested"]].sort_values(
        ["q_value", "p_value", "gene"], kind="mergesort"
    )
    rank_by_q = pd.Series(range(1, len(tested_frame) + 1), index=tested_frame.index, dtype="Int64")
    # Primary ranking (pre-registered): mean difference ascending (most
    # negative first) AMONG HITS; q is the secondary filter, then gene symbol.
    hits_frame = results.loc[results["is_hit"]].sort_values(
        ["mean_difference", "q_value", "gene"], kind="mergesort"
    )
    rank_by_effect = pd.Series(range(1, len(hits_frame) + 1), index=hits_frame.index, dtype="Int64")
    results["rank_by_q"] = rank_by_q.reindex(results.index)
    results["rank_by_effect"] = rank_by_effect.reindex(results.index)

    return ArmScan(
        arm_id=arm_id,
        results=results,
        n_msi=n_msi_total,
        n_mss=n_mss_total,
        n_genes=int(values.shape[1]),
        n_tested=int(tested.sum()),
        n_hits=int(is_hit.sum()),
        tested_columns=[c for c, t in zip(matrix.columns, tested, strict=True) if t],
        matrix_values=values,
        is_msi=is_msi,
        lineages=[str(value) for value in cohort_frame["lineage"]],
    )


@dataclass(frozen=True)
class ConcordanceResult:
    """Per-line agreement between our scores and a published per-line column."""

    arm_id: str
    gene: str
    chan_column: str
    n: int
    pearson: float
    spearman: float
    mean_abs_diff: float
    max_abs_diff: float
    ours: npt.NDArray[np.float64]
    published: npt.NDArray[np.float64]

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible summary (arrays excluded)."""
        return {
            "arm": self.arm_id,
            "gene": self.gene,
            "chan_column": self.chan_column,
            "n": self.n,
            "pearson": self.pearson,
            "spearman": self.spearman,
            "mean_abs_diff": self.mean_abs_diff,
            "max_abs_diff": self.max_abs_diff,
        }


def per_line_concordance(
    arm_id: str,
    gene: str,
    our_scores: pd.Series,
    labels_frame: pd.DataFrame,
    *,
    key_column: str,
    line_key: str,
    chan_column: str,
    halt_below_pearson: float | None,
) -> ConcordanceResult:
    """Compare our per-line scores for one gene against a published column.

    ``our_scores`` is indexed by matrix line id; ``labels_frame`` carries the
    published column plus ``line_key`` (the column holding matrix line ids).
    Only lines with both values present enter. When ``halt_below_pearson`` is
    set and the observed Pearson r falls below it, the run HALTS
    (:class:`ConcordanceHaltError`): same-data-version disagreement is our
    bug, not a result.
    """
    merged = labels_frame[[key_column, line_key, chan_column]].copy()
    merged["ours"] = merged[line_key].map(our_scores)
    both = merged["ours"].notna() & merged[chan_column].notna()
    ours = merged.loc[both, "ours"].to_numpy(dtype=np.float64)
    published = merged.loc[both, chan_column].to_numpy(dtype=np.float64)
    n = int(both.sum())
    if n >= 2 and np.std(ours) > 0 and np.std(published) > 0:
        pearson = float(np.corrcoef(ours, published)[0, 1])
        spearman = float(scipy_stats.spearmanr(ours, published).statistic)
    else:
        pearson = float("nan")
        spearman = float("nan")
    diffs = np.abs(ours - published)
    result = ConcordanceResult(
        arm_id=arm_id,
        gene=gene,
        chan_column=chan_column,
        n=n,
        pearson=pearson,
        spearman=spearman,
        mean_abs_diff=float(diffs.mean()) if n else float("nan"),
        max_abs_diff=float(diffs.max()) if n else float("nan"),
        ours=ours,
        published=published,
    )
    if halt_below_pearson is not None and not (n >= 2 and pearson >= halt_below_pearson):
        raise ConcordanceHaltError(
            f"{arm_id}/{gene}: per-line concordance vs {chan_column} is "
            f"pearson={pearson!r} over n={n}, below the halt threshold "
            f"{halt_below_pearson} for a same-data-version comparison. This is "
            f"a pipeline bug — halt and fix; do not report around it."
        )
    return result


@dataclass(frozen=True)
class CrossReleaseResult:
    """Per-line agreement of one gene's scores across two LANTERN release imports.

    INTERNAL robustness metric (ADR-0012 internal-control vocabulary): both
    sides are LANTERN's own imports, so this never tests a published claim and
    carries no halt gate.
    """

    arm_id: str
    gene: str
    reference_release: str
    n: int
    pearson: float
    spearman: float
    mean_abs_diff: float
    max_abs_diff: float
    ours: npt.NDArray[np.float64]
    reference: npt.NDArray[np.float64]

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible summary (arrays excluded)."""
        return {
            "arm": self.arm_id,
            "gene": self.gene,
            "reference_release": self.reference_release,
            "n": self.n,
            "pearson": self.pearson,
            "spearman": self.spearman,
            "mean_abs_diff": self.mean_abs_diff,
            "max_abs_diff": self.max_abs_diff,
        }


def cross_release_concordance(
    arm_id: str,
    gene: str,
    our_matrix: pd.DataFrame,
    reference_matrix: pd.DataFrame,
    *,
    reference_release: str,
) -> CrossReleaseResult:
    """Compare one gene's per-line scores across two LANTERN release imports.

    Both matrices are lines x genes indexed by the shared line id (ModelID).
    Gene columns are resolved by symbol so an Entrez-id drift between releases
    cannot silently break the join; an absent symbol raises
    :class:`StageError`. Only lines present with a non-missing value in BOTH
    matrices enter. No halt gate: this is an internal robustness metric — the
    result is reported whatever it is.
    """
    our_column = resolve_gene_column([str(c) for c in our_matrix.columns], gene)
    reference_column = resolve_gene_column([str(c) for c in reference_matrix.columns], gene)
    if our_column is None:
        raise StageError(f"cross-release gene {gene!r} absent from the {arm_id} matrix")
    if reference_column is None:
        raise StageError(
            f"cross-release gene {gene!r} absent from the reference matrix ({reference_release})"
        )
    ours_series = our_matrix[our_column]
    reference_series = reference_matrix[reference_column]
    shared = ours_series.index.intersection(reference_series.index)
    ours_shared = ours_series.loc[shared]
    reference_shared = reference_series.loc[shared]
    both = ours_shared.notna() & reference_shared.notna()
    ours = ours_shared.loc[both].to_numpy(dtype=np.float64)
    reference = reference_shared.loc[both].to_numpy(dtype=np.float64)
    n = int(both.sum())
    if n >= 2 and np.std(ours) > 0 and np.std(reference) > 0:
        pearson = float(np.corrcoef(ours, reference)[0, 1])
        spearman = float(scipy_stats.spearmanr(ours, reference).statistic)
    else:
        pearson = float("nan")
        spearman = float("nan")
    diffs = np.abs(ours - reference)
    return CrossReleaseResult(
        arm_id=arm_id,
        gene=gene,
        reference_release=reference_release,
        n=n,
        pearson=pearson,
        spearman=spearman,
        mean_abs_diff=float(diffs.mean()) if n else float("nan"),
        max_abs_diff=float(diffs.max()) if n else float("nan"),
        ours=ours,
        reference=reference,
    )


def permutation_battery(
    scan: ArmScan,
    guardrails: Guardrails,
    *,
    n_iterations: int,
    seed: int,
    lineage_preserving: bool,
) -> dict[str, Any]:
    """Seeded label-permutation null for the arm's hit count.

    Naive permutations shuffle all labels; lineage-preserving permutations
    shuffle labels only within OncotreeLineage groups — the drop from naive
    to lineage-preserving quantifies lineage confounding. The empirical p is
    ``(1 + #{perm hits >= observed}) / (n + 1)``. Deterministic in ``seed``
    (one generator, naive masks drawn first).
    """
    matrix = scan.matrix_values[:, [c in set(scan.tested_columns) for c in scan.results["gene"]]]
    rng = np.random.default_rng(seed)
    observed_hits = scan.n_hits
    observed_significant = int(
        (scan.results["tested"] & (scan.results["q_value"] < guardrails.hit_q_threshold)).sum()
    )

    def summarize(counts: pd.DataFrame) -> dict[str, Any]:
        hits = counts["n_hits"].to_numpy(dtype=np.int64)
        return {
            "mean_n_hits": float(hits.mean()),
            "max_n_hits": int(hits.max()),
            "p95_n_hits": float(np.percentile(hits, 95)),
            "mean_n_significant": float(counts["n_significant"].mean()),
            "empirical_p_observed_or_more": float(
                (1 + int((hits >= observed_hits).sum())) / (len(hits) + 1)
            ),
        }

    naive_masks = permutation_masks(scan.is_msi, n_iterations, rng)
    naive_counts = permutation_hit_counts(
        matrix,
        naive_masks,
        q_threshold=guardrails.hit_q_threshold,
        min_abs_mean_difference=guardrails.hit_min_abs_mean_difference,
        min_per_group=guardrails.min_models_per_arm,
    )
    payload: dict[str, Any] = {
        "arm": scan.arm_id,
        "n_iterations": n_iterations,
        "seed": seed,
        "family": "genes tested in the real scan",
        "n_family_genes": len(scan.tested_columns),
        "observed_n_hits": observed_hits,
        "observed_n_significant": observed_significant,
        "naive": summarize(naive_counts),
    }
    if lineage_preserving:
        lineage_masks = grouped_permutation_masks(
            scan.is_msi, np.asarray(scan.lineages, dtype=object), n_iterations, rng
        )
        lineage_counts = permutation_hit_counts(
            matrix,
            lineage_masks,
            q_threshold=guardrails.hit_q_threshold,
            min_abs_mean_difference=guardrails.hit_min_abs_mean_difference,
            min_per_group=guardrails.min_models_per_arm,
        )
        payload["lineage_preserving"] = summarize(lineage_counts)
        payload["lineage_preserving_note"] = (
            "labels shuffled within OncotreeLineage groups; the difference in "
            "null hit counts vs the naive permutation quantifies lineage "
            "confounding"
        )
    return payload


def matrix_coverage_phrase(row: dict[str, Any]) -> str | None:
    """``"measured in m/t matrix models"`` for a scan row, or ``None``.

    Uses the full-matrix coverage columns added by :func:`scan_arm`. Returns
    ``None`` for rows lacking them (fixtures or payloads predating the
    columns), so callers fall back to the coverage-free wording rather than
    fabricating a number.
    """
    measured = row.get("n_matrix_models_measured")
    total = row.get("n_matrix_models")
    if measured is None or total is None:
        return None
    return f"measured in {int(measured)}/{int(total)} matrix models"


def negative_control_check(scan: ArmScan, symbols: list[str]) -> list[dict[str, Any]]:
    """Report each negative-control gene's status in one arm.

    An absent gene is reported UNTESTABLE — never silently dropped. Present
    genes report their stats and whether they came out as selective (a hit),
    which negative controls are expected NOT to.
    """
    rows: list[dict[str, Any]] = []
    for symbol in symbols:
        row = scan.gene_row(symbol)
        if row is None:
            rows.append(
                {
                    "gene": symbol,
                    "status": "UNTESTABLE",
                    "detail": f"absent from the {scan.arm_id} matrix",
                }
            )
            continue
        if not bool(row["tested"]):
            coverage = matrix_coverage_phrase(row)
            coverage_note = (
                f"; {coverage} — 'present' is not 'measured'" if coverage is not None else ""
            )
            rows.append(
                {
                    "gene": symbol,
                    "status": "UNTESTABLE",
                    "detail": f"present but not tested ({row['exclusion_reason']}){coverage_note}",
                }
            )
            continue
        selective = bool(row["is_hit"])
        rows.append(
            {
                "gene": symbol,
                "status": "selective (unexpected)" if selective else "non-selective (expected)",
                "detail": (
                    f"q={row['q_value']:.3g}, mean_diff={row['mean_difference']:+.3f}, "
                    f"hedges_g={row['hedges_g']:+.3f}, n={row['n_msi']}/{row['n_mss']}"
                ),
                "is_hit": selective,
                "q_value": float(row["q_value"]),
                "mean_difference": float(row["mean_difference"]),
            }
        )
    return rows


def context_gene_check(scan: ArmScan, symbols: list[str]) -> list[dict[str, Any]]:
    """Report each context gene's statistics factually — NO expectation attached.

    Context genes carry no verified published claim for the study's contrast,
    so unlike negative controls they are never scored expected/unexpected.
    Absent or untested genes are reported as such, never silently dropped.
    """
    rows: list[dict[str, Any]] = []
    for symbol in symbols:
        row = scan.gene_row(symbol)
        if row is None:
            rows.append(
                {
                    "gene": symbol,
                    "status": "ABSENT from matrix",
                    "detail": f"absent from the {scan.arm_id} matrix; reported, not dropped",
                }
            )
            continue
        if not bool(row["tested"]):
            rows.append(
                {
                    "gene": symbol,
                    "status": "present, not tested",
                    "detail": f"exclusion reason: {row['exclusion_reason']}",
                }
            )
            continue
        is_hit = bool(row["is_hit"])
        rows.append(
            {
                "gene": symbol,
                "status": "hit under the frozen guardrails" if is_hit else "not a hit",
                "detail": (
                    f"q={row['q_value']:.3g}, mean_diff={row['mean_difference']:+.3f}, "
                    f"hedges_g={row['hedges_g']:+.3f}, n={row['n_msi']}/{row['n_mss']}"
                ),
                "is_hit": is_hit,
                "q_value": float(row["q_value"]),
                "mean_difference": float(row["mean_difference"]),
                "hedges_g": float(row["hedges_g"]),
                "rank_by_effect": row.get("rank_by_effect"),
                "rank_by_q": row.get("rank_by_q"),
            }
        )
    return rows


def msi_score_cross_check(
    cohort: ArmCohort,
    signatures: pd.DataFrame,
    cross_check: CrossCheckInstrument,
) -> dict[str, Any]:
    """Confusion matrices of the cross-check instrument vs the label instrument.

    CROSS-CHECK ONLY: MSIScore thresholds never define cohorts here. For each
    threshold, lines with a score are classified ``score > threshold`` and
    compared against CCLE_MSI-derived labels.
    """
    score_column = cross_check.score_column
    if score_column not in signatures.columns or "ModelID" not in signatures.columns:
        raise StageError(
            f"cross-check table needs columns ModelID and {score_column!r}; "
            f"got {list(signatures.columns)[:8]}"
        )
    scores = signatures.set_index("ModelID")[score_column]
    frame = cohort.frame.copy()
    frame["score"] = frame["line_id"].map(scores)
    scored = frame.loc[frame["score"].notna()]
    matrices = []
    for threshold in cross_check.thresholds:
        cm = binary_confusion_matrix(
            scored["is_msi"].to_numpy(dtype=bool),
            (scored["score"] > threshold).to_numpy(dtype=bool),
        )
        matrices.append(
            {
                "threshold": threshold,
                "true_positive": cm.true_positive,
                "false_positive": cm.false_positive,
                "false_negative": cm.false_negative,
                "true_negative": cm.true_negative,
                "sensitivity": cm.sensitivity,
                "specificity": cm.specificity,
                "accuracy": cm.accuracy,
            }
        )
    return {
        "instrument": cross_check.instrument,
        "role": cross_check.role,
        "n_cohort_lines": len(frame),
        "n_with_score": len(scored),
        "n_without_score": int(len(frame) - len(scored)),
        "confusion_matrices": matrices,
    }


def _scan_family(
    sub_frame: pd.DataFrame,
    matrix: pd.DataFrame,
    family_columns: list[str],
    guardrails: Guardrails,
) -> list[dict[str, Any]]:
    """Welch + family-BH over the pre-specified family within one sub-cohort."""
    sub_matrix = matrix.loc[list(sub_frame["line_id"]), family_columns]
    values = sub_matrix.to_numpy(dtype=np.float64)
    is_msi = sub_frame["is_msi"].to_numpy(dtype=bool)
    scan_arrays = welch_scan(values, is_msi[np.newaxis, :], min_per_group=_MIN_SCAN_GROUP)
    n_a, n_b = scan_arrays.n_a[0], scan_arrays.n_b[0]
    tested = (
        (n_a >= guardrails.min_models_per_arm)
        & (n_b >= guardrails.min_models_per_arm)
        & np.isfinite(scan_arrays.p_value[0])
    )
    q = (
        benjamini_hochberg_subset(scan_arrays.p_value[0], tested)
        if tested.any()
        else np.full(len(family_columns), np.nan)
    )
    d = pooled_cohens_d(scan_arrays)[0]
    g = d * hedges_correction(scan_arrays.n_a, scan_arrays.n_b)[0]
    rows = []
    for i, column in enumerate(family_columns):
        rows.append(
            {
                "gene": column,
                "n_msi": int(n_a[i]),
                "n_mss": int(n_b[i]),
                "tested": bool(tested[i]),
                "mean_difference": float(scan_arrays.mean_difference[0][i]),
                "hedges_g": float(g[i]),
                "p_value": float(scan_arrays.p_value[0][i]),
                "q_value_family": float(q[i]),
            }
        )
    return rows


def restricted_stage(
    scan: ArmScan,
    cohort: ArmCohort,
    matrix: pd.DataFrame,
    restricted: RestrictedConfig,
    lineage_values: dict[str, str],
    guardrails: Guardrails,
) -> dict[str, Any]:
    """Lineage-restricted confirmation with a PRE-SPECIFIED BH family.

    The BH family is {pan-cancer top-N by the primary ranking} UNION the
    always-include genes — fixed before this stage runs, never grown from its
    results. Genes failing guardrails inside a restricted cohort are reported
    untested.

    Pooled mode (default): one restricted cohort over all configured lineages.
    Per-lineage mode (``restricted.per_lineage``): the same pre-specified
    family is scanned separately WITHIN each configured lineage; a lineage
    whose cohort falls below the frozen ``min_models_per_arm`` floor in either
    arm is reported UNTESTABLE for that lineage — the floor is never relaxed.
    """
    top = scan.results.loc[
        scan.results["rank_by_effect"].notna()
        & (scan.results["rank_by_effect"] <= restricted.family.pan_cancer_top_n)
    ]
    family_columns: list[str] = list(top["gene"])
    absent: list[str] = []
    for symbol in restricted.family.always_include:
        column = resolve_gene_column(list(matrix.columns), symbol)
        if column is None:
            absent.append(symbol)
        elif column not in family_columns:
            family_columns.append(column)

    payload: dict[str, Any] = {
        "arm": scan.arm_id,
        "lineages": {concept: lineage_values[concept] for concept in restricted.lineages},
        "family_definition": (
            f"pan-cancer top-{restricted.family.pan_cancer_top_n} by the primary "
            f"ranking UNION {restricted.family.always_include} (pre-specified)"
        ),
        "family_genes": family_columns,
        "family_symbols_absent_from_matrix": absent,
    }

    if restricted.per_lineage:
        payload["mode"] = "per-lineage"
        payload["min_models_per_arm"] = guardrails.min_models_per_arm
        by_lineage: dict[str, dict[str, Any]] = {}
        for concept in restricted.lineages:
            value = lineage_values[concept]
            sub_frame = cohort.frame.loc[cohort.frame["lineage"] == value]
            n_msi = int(sub_frame["is_msi"].sum())
            n_mss = int((~sub_frame["is_msi"]).sum())
            entry: dict[str, Any] = {"lineage_value": value, "n_msi": n_msi, "n_mss": n_mss}
            if n_msi < guardrails.min_models_per_arm or n_mss < guardrails.min_models_per_arm:
                entry["untestable_reason"] = (
                    f"{concept} cohort below the frozen min-"
                    f"{guardrails.min_models_per_arm}-per-arm floor "
                    f"(n={n_msi}/{n_mss}); reported UNTESTABLE rather than "
                    "relaxing the floor"
                )
                entry["results"] = []
            else:
                entry["results"] = _scan_family(sub_frame, matrix, family_columns, guardrails)
            by_lineage[concept] = entry
        payload["by_lineage"] = by_lineage
        return payload

    wanted = {lineage_values[concept] for concept in restricted.lineages}
    keep = cohort.frame["lineage"].isin(wanted)
    sub_frame = cohort.frame.loc[keep]
    n_msi = int(sub_frame["is_msi"].sum())
    n_mss = int((~sub_frame["is_msi"]).sum())
    payload["n_msi"] = n_msi
    payload["n_mss"] = n_mss
    if n_msi < _MIN_SCAN_GROUP or n_mss < _MIN_SCAN_GROUP:
        payload["untestable_reason"] = f"restricted cohort too small (n_msi={n_msi}, n_mss={n_mss})"
        payload["results"] = []
        return payload
    payload["results"] = _scan_family(sub_frame, matrix, family_columns, guardrails)
    return payload


def confounder_tables(
    scans: dict[str, ArmScan],
    cohorts: dict[str, ArmCohort],
    *,
    covariate_note: str | None = None,
) -> dict[str, Any]:
    """Mandatory confounder accounting for the report.

    Per arm: lineage composition split by label, and the per-gene arm-size
    distribution over tested genes. ``covariate_note`` overrides the default
    study-0001 wording (MSI correlates with GI/endometrial lineage) for
    studies with a different biomarker; every note must state that LANTERN has
    no covariate adjustment — only design-based controls (lineage-restricted
    stage, lineage-preserving permutation).
    """
    lineage_composition: dict[str, list[dict[str, Any]]] = {}
    per_gene_sizes: dict[str, dict[str, Any]] = {}
    for arm_id, cohort in cohorts.items():
        grouped = (
            cohort.frame.groupby("lineage", observed=True)["is_msi"]
            .agg(n_msi="sum", n_total="count")
            .reset_index()
        )
        grouped["n_msi"] = grouped["n_msi"].astype(int)
        grouped["n_mss"] = grouped["n_total"] - grouped["n_msi"]
        grouped = grouped.sort_values(["n_total", "lineage"], ascending=[False, True])
        lineage_composition[arm_id] = [
            {
                "lineage": str(row["lineage"]),
                "n_msi": int(row["n_msi"]),
                "n_mss": int(row["n_mss"]),
            }
            for row in grouped.to_dict("records")
        ]
    for arm_id, scan in scans.items():
        tested = scan.results.loc[scan.results["tested"]]
        per_gene_sizes[arm_id] = {
            "n_tested_genes": len(tested),
            "n_msi": {
                "min": int(tested["n_msi"].min()) if len(tested) else None,
                "median": float(tested["n_msi"].median()) if len(tested) else None,
                "max": int(tested["n_msi"].max()) if len(tested) else None,
            },
            "n_mss": {
                "min": int(tested["n_mss"].min()) if len(tested) else None,
                "median": float(tested["n_mss"].median()) if len(tested) else None,
                "max": int(tested["n_mss"].max()) if len(tested) else None,
            },
        }
    default_note = (
        "MSI status correlates with gastrointestinal/endometrial lineage; "
        "LANTERN applies no covariate adjustment. Controls are design-based "
        "only: the lineage-restricted stage and the lineage-preserving "
        "label permutation."
    )
    return {
        "lineage_composition": lineage_composition,
        "per_gene_arm_sizes": per_gene_sizes,
        "covariate_note": covariate_note if covariate_note is not None else default_note,
    }
