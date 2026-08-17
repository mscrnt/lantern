"""Analysis stages of a Discovery Mode run, as independently testable functions.

Each stage is a pure function over DataFrames and FROZEN parameters. No I/O
here — the pipeline wires files. The stages are:

* :func:`scan_arm_moderated` — the lineage-adjusted moderated scan (ADR-0013)
  run side by side with the naive unadjusted Welch scan of study 0001 on the
  IDENTICAL pre-registered gene family, so the moderated-vs-naive delta
  reflects the model and nothing else.
* :func:`moderated_naive_delta` — that delta, as a reported result: which
  associations appear only after lineage adjustment and which vanish under it.
* :func:`permutation_calibration` — the seeded lineage-preserving permutation
  null, retained from study 0001 and extended to the moderated statistic.
* :func:`select_candidates` — the frozen cross-arm rule. A support arm that
  never measured a gene yields NOT-MEASURED (an absent layer), never a
  negative result; a support arm that measured it and failed the frozen rule
  disqualifies the candidate and is reported as negative evidence.
* :func:`build_prism_auc_matrix` / :func:`map_compound_targets` — the PRISM
  drug-sensitivity stage: an AUC matrix scanned with the same moderated model,
  and exact-gene-symbol target mapping with the mapping rule recorded.

Nothing in this module produces a verdict, a ranking by significance alone, or
a claim of efficacy.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from lantern.analysis.statistics import (
    grouped_permutation_masks,
    moderated_permutation_hit_counts,
    moderated_scan,
    permutation_hit_counts,
    permutation_masks,
)
from lantern.datasets.prism import split_annotation_list
from lantern.reproduce.config import Guardrails as ReproduceGuardrails
from lantern.reproduce.stages import ArmScan, scan_arm

if TYPE_CHECKING:
    import numpy.typing as npt

    from lantern.discover.config import (
        CandidateCriteria,
        DependencyGuardrails,
        PrismConfig,
        PrismGuardrails,
        RegressionGate,
        ScanConfig,
    )
    from lantern.reproduce.cohort import ArmCohort

#: How many example genes each delta bucket lists in the report payload.
_DELTA_EXAMPLES = 25

#: Support-arm statuses (never a verdict vocabulary).
SUPPORT_SUPPORTED = "SUPPORTED"
SUPPORT_FAILED = "FAILED"
SUPPORT_NOT_MEASURED = "NOT-MEASURED"

#: ``delta_class`` of a family column the moderated model never estimated. It
#: is NOT a moderated non-hit: a column that was never fit cannot be evidence
#: that lineage adjustment removed anything.
DELTA_UNTESTED = "untested_by_moderated_model"


class DiscoveryStageError(RuntimeError):
    """A discovery stage failed in a way that must halt the run."""


def gene_symbol(column: str) -> str:
    """Return the bare symbol of a matrix column (``'WRN (7486)'`` -> ``'WRN'``).

    PRISM compound columns carry no space, so the same rule returns the
    compound id unchanged.
    """
    return column.split(" ", 1)[0]


def reproduce_guardrails(
    guardrails: DependencyGuardrails | PrismGuardrails,
    *,
    confidence_level: float,
    ranking_note: str,
) -> ReproduceGuardrails:
    """Adapt frozen discovery guardrails to the reproduction scan's guardrail model.

    Reuses study 0001's coverage and hit machinery verbatim (:func:`scan_arm`)
    instead of restating the same floors in a second place: minimum models per
    cohort arm, maximum missing fraction per cohort arm, BH q threshold and
    absolute effect floor all map one-to-one.
    """
    return ReproduceGuardrails(
        min_models_per_arm=guardrails.min_per_cohort_arm,
        max_missing_fraction_per_arm=guardrails.max_missing_fraction_per_arm,
        hit_q_threshold=guardrails.q_threshold,
        hit_min_abs_mean_difference=guardrails.min_abs_effect_floor,
        confidence_level=confidence_level,
        ranking_note=ranking_note,
    )


@dataclass(frozen=True)
class ArmDiscoveryScan:
    """Moderated and naive scans of one arm over one pre-registered gene family.

    ``results`` has one row per family column with both statistics side by
    side: the moderated (lineage-adjusted) coefficient with its moderated CI,
    t, p, ``q_bh`` (primary FDR) and ``q_by`` (dependence-robust sensitivity),
    and the naive Welch mean difference, q and hit flag. ``delta_class`` is
    ``both`` / ``moderated_only`` / ``naive_only`` / ``neither`` /
    :data:`DELTA_UNTESTED` — the last for family columns the moderated model
    could not estimate at all, which are NEVER counted as removed-by-adjustment
    because they were never fit.

    ``naive`` is the full reproduction-style scan over EVERY matrix column
    (untested columns keep their exclusion reason), so nothing is dropped
    silently; ``family`` is the subset both scans were run on;
    ``n_moderated_tested`` is that family minus the columns the moderated model
    could not estimate — i.e. the ACTUAL BH/BY denominator of this arm.
    """

    arm_id: str
    role: str
    layer: str
    display_name: str
    score_units: str
    n_positive: int
    n_negative: int
    n_matrix_genes: int
    family: list[str]
    results: pd.DataFrame
    naive: ArmScan
    design_columns: list[str]
    reference_lineage: str
    df_prior: float
    s2_prior: float
    values: npt.NDArray[np.float64]
    is_positive: npt.NDArray[np.bool_]
    lineages: list[str]
    n_moderated_tested: int
    n_relevelled: int
    moderated_exclusion_counts: dict[str, int]

    @property
    def n_moderated_hits(self) -> int:
        """Genes meeting the frozen hit rule under the lineage-adjusted model."""
        return int(self.results["moderated_hit"].sum())

    @property
    def n_naive_hits(self) -> int:
        """Genes meeting the same rule under the naive unadjusted model."""
        return int(self.results["naive_hit"].sum())

    @property
    def n_moderated_excluded(self) -> int:
        """Family columns the moderated model could not estimate (never fit)."""
        return len(self.family) - self.n_moderated_tested

    def row(self, symbol: str) -> dict[str, Any] | None:
        """Return the family row for ``symbol`` as a dict, or ``None`` if absent."""
        match = self.results.loc[self.results["symbol"] == symbol]
        if match.empty:
            return None
        if len(match) > 1:
            raise DiscoveryStageError(
                f"gene symbol {symbol!r} is ambiguous in the {self.arm_id} family: "
                f"{list(match['gene'])}"
            )
        return {str(key): value for key, value in match.iloc[0].to_dict().items()}


def scan_arm_moderated(
    arm_id: str,
    matrix: pd.DataFrame,
    cohort: ArmCohort,
    guardrails: DependencyGuardrails | PrismGuardrails,
    scan: ScanConfig,
    *,
    display_name: str,
    score_units: str,
    role: str,
    layer: str,
    ranking_note: str,
) -> ArmDiscoveryScan:
    """Run the moderated and naive scans of one arm on one frozen gene family.

    The family is the set of columns passing the arm's frozen coverage
    guardrails under the naive scan; the moderated scan is then run on exactly
    those columns, so both statistics share a family and a
    multiple-testing denominator. A gene the moderated fit cannot support
    (constant, rank-deficient, too few residual df) keeps its recorded
    exclusion reason and NaN statistics — never a fabricated number.
    """
    reproduce_rails = reproduce_guardrails(
        guardrails, confidence_level=scan.confidence_level, ranking_note=ranking_note
    )
    naive = scan_arm(arm_id, matrix, cohort, reproduce_rails)
    family = list(naive.tested_columns)
    if not family:
        raise DiscoveryStageError(
            f"{arm_id}: no gene passes the frozen coverage guardrails "
            f"(min {reproduce_rails.min_models_per_arm} per cohort arm, max "
            f"{reproduce_rails.max_missing_fraction_per_arm} missing fraction)"
        )
    line_ids = list(cohort.frame["line_id"])
    aligned = matrix.loc[line_ids, family]
    is_positive = cohort.frame["is_msi"].to_numpy(dtype=bool)
    lineages = [str(value) for value in cohort.frame["lineage"]]
    moderated = moderated_scan(
        aligned,
        is_positive,
        lineages,
        min_per_group=reproduce_rails.min_models_per_arm,
        confidence_level=scan.confidence_level,
    )

    table = moderated.table.copy()
    table.insert(1, "symbol", [gene_symbol(str(name)) for name in table["gene"]])
    naive_rows = naive.results.set_index("gene").reindex(family)
    table["naive_mean_difference"] = naive_rows["mean_difference"].to_numpy(dtype=np.float64)
    table["naive_hedges_g"] = naive_rows["hedges_g"].to_numpy(dtype=np.float64)
    table["naive_q_value"] = naive_rows["q_value"].to_numpy(dtype=np.float64)
    table["naive_hit"] = naive_rows["is_hit"].to_numpy(dtype=bool)

    with np.errstate(invalid="ignore"):
        moderated_hit = (
            table["tested"].to_numpy(dtype=bool)
            & (table["q_bh"].to_numpy(dtype=np.float64) < guardrails.q_threshold)
            & (
                np.abs(table["coefficient"].to_numpy(dtype=np.float64))
                >= reproduce_rails.hit_min_abs_mean_difference
            )
        )
    table["moderated_hit"] = moderated_hit
    naive_hit = table["naive_hit"].to_numpy(dtype=bool)
    tested = table["tested"].to_numpy(dtype=bool)
    table["delta_class"] = np.select(
        [
            ~tested,
            moderated_hit & naive_hit,
            moderated_hit & ~naive_hit,
            ~moderated_hit & naive_hit,
        ],
        [DELTA_UNTESTED, "both", "moderated_only", "naive_only"],
        default="neither",
    )
    return ArmDiscoveryScan(
        arm_id=arm_id,
        role=role,
        layer=layer,
        display_name=display_name,
        score_units=score_units,
        n_positive=cohort.n_msi,
        n_negative=cohort.n_mss,
        n_matrix_genes=naive.n_genes,
        family=family,
        results=table,
        naive=naive,
        design_columns=list(moderated.design_columns),
        reference_lineage=moderated.reference_lineage,
        df_prior=moderated.df_prior,
        s2_prior=moderated.s2_prior,
        values=aligned.to_numpy(dtype=np.float64),
        is_positive=is_positive,
        lineages=lineages,
        n_moderated_tested=moderated.n_tested,
        n_relevelled=moderated.n_relevelled,
        moderated_exclusion_counts=dict(moderated.exclusion_counts or {}),
    )


def moderated_naive_delta(scan: ArmDiscoveryScan) -> dict[str, Any]:
    """Summarize which hits appear, vanish or persist under lineage adjustment.

    This delta is a REPORTED RESULT of the study, not a diagnostic: a
    ``naive_only`` gene is an association the unadjusted statistic reports and
    lineage adjustment removes, which on this panel is the signature of
    lineage confounding (study 0001 measured a ~10x hotter unadjusted null).

    Columns the moderated model never estimated are counted SEPARATELY
    (``n_untested_by_moderated_model``, and ``n_naive_hits_untested`` for those
    that were naive hits). A never-fit column is not a moderated non-hit, and
    reporting it as removed-by-adjustment would claim a model comparison that
    never happened.
    """
    table = scan.results
    classes = table["delta_class"].to_numpy(dtype=object)

    def entries(selected: pd.DataFrame, *, moderated: bool = True) -> list[dict[str, Any]]:
        key = "coefficient" if moderated else "naive_mean_difference"
        ordered = selected.reindex(
            selected[key].abs().sort_values(ascending=False, kind="mergesort").index
        )
        rows: list[dict[str, Any]] = []
        for record in ordered.head(_DELTA_EXAMPLES).to_dict("records"):
            row = {str(k): v for k, v in record.items()}
            effect = float(row[key])
            naive_effect = float(row["naive_mean_difference"])
            rows.append(
                {
                    "symbol": str(row["symbol"]),
                    "effect": effect,
                    "effect_source": (
                        "moderated coefficient" if moderated else "naive mean difference"
                    ),
                    "direction": "negative" if effect < 0.0 else "positive",
                    "naive_mean_difference": naive_effect,
                    # Did lineage adjustment SHRINK the effect, or only its
                    # significance? Only the former is lineage-explained.
                    "effect_attenuated": bool(abs(effect) < abs(naive_effect))
                    if moderated
                    else None,
                }
            )
        return rows

    labels = ("both", "moderated_only", "naive_only", DELTA_UNTESTED)
    counts = {label: int((classes == label).sum()) for label in labels}
    untested = table.loc[classes == DELTA_UNTESTED]
    naive_only_frame = table.loc[classes == "naive_only"]
    naive_only = entries(naive_only_frame)
    attenuated = (
        naive_only_frame["coefficient"].abs() < naive_only_frame["naive_mean_difference"].abs()
    )
    return {
        "arm": scan.arm_id,
        "family_size": len(scan.family),
        "n_moderated_tested": scan.n_moderated_tested,
        "n_untested_by_moderated_model": counts[DELTA_UNTESTED],
        "n_naive_hits_untested": int(untested["naive_hit"].sum()),
        "moderated_exclusion_counts": dict(scan.moderated_exclusion_counts),
        "n_relevelled": scan.n_relevelled,
        "n_moderated_hits": scan.n_moderated_hits,
        "n_naive_hits": scan.n_naive_hits,
        "n_hits_both": counts["both"],
        "n_hits_moderated_only": counts["moderated_only"],
        "n_hits_naive_only": counts["naive_only"],
        "moderated_only": entries(table.loc[classes == "moderated_only"]),
        "naive_only": naive_only,
        "n_naive_only_effect_attenuated": int(attenuated.sum()),
        "n_naive_only_effect_not_attenuated": int((~attenuated).sum()),
        "untested_naive_hits": entries(
            untested.loc[untested["naive_hit"].to_numpy(dtype=bool)], moderated=False
        ),
        "examples_capped_at": _DELTA_EXAMPLES,
        "interpretation": (
            "moderated_only = revealed once lineage is absorbed; naive_only = "
            "TESTED under both models and reported only by the unadjusted one; "
            "untested = never estimable under the moderated model, so no "
            "comparison exists and none is claimed. Only moderated hits can "
            "become candidates. A negative effect means the biomarker-positive "
            "cohort is more depleted (dependency arms) or more sensitive "
            "(PRISM). naive_only is NOT uniformly the lineage-confounding "
            "signature: it is only that where the adjusted effect also SHRANK "
            "(effect_attenuated). Where the adjusted effect held or grew, the "
            "association fell below the q threshold on precision — fewer "
            "residual degrees of freedom once lineage is absorbed — and calling "
            "that lineage-explained would misdescribe it, so the two are counted "
            "and flagged apart."
        ),
    }


def _summarize_counts(counts: pd.DataFrame, observed_hits: int) -> dict[str, Any]:
    hits = counts["n_hits"].to_numpy(dtype=np.int64)
    return {
        "mean_n_hits": float(hits.mean()),
        "p95_n_hits": float(np.percentile(hits, 95)),
        "max_n_hits": int(hits.max()),
        "mean_n_significant": float(counts["n_significant"].mean()),
        "empirical_p_observed_or_more": float(
            (1 + int((hits >= observed_hits).sum())) / (len(hits) + 1)
        ),
    }


def permutation_calibration(
    scan: ArmDiscoveryScan,
    guardrails: DependencyGuardrails | PrismGuardrails,
    *,
    n_iterations: int,
    lineage_preserving: bool,
    calibration_family_size: int,
    seed: int,
    min_per_group: int,
    min_abs_effect: float,
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    """Seeded permutation nulls for one arm, naive and moderated.

    Two blocks, both frozen in the study YAML:

    * **full family, naive statistic** — study 0001's calibration verbatim:
      uniform label shuffles and (when enabled) within-lineage shuffles, over
      the arm's whole pre-registered family. Cheap and vectorized.
    * **calibration subsample, both statistics** — the same within-lineage
      shuffles applied to a seeded random subsample of that family, scored
      under BOTH the naive and the moderated statistic, with the observed hit
      count recomputed on the identical subsample. This is the apples-to-apples
      measurement of whether lineage adjustment cooled the null; it runs on a
      subsample because the pinned inmoose refits per gene (~6 ms) whenever any
      value is missing, which makes a full-family moderated null cost hours.

    Deterministic in ``seed``; draw order is (1) the calibration subsample,
    (2) the uniform masks, (3) the within-lineage masks, and the within-lineage
    masks are shared by both blocks.
    """
    rng = np.random.default_rng(seed)
    n_family = len(scan.family)
    subsample_size = min(calibration_family_size, n_family)
    subsample = np.sort(rng.choice(n_family, size=subsample_size, replace=False))
    naive_masks = permutation_masks(scan.is_positive, n_iterations, rng)
    lineage_masks = (
        grouped_permutation_masks(
            scan.is_positive, np.asarray(scan.lineages, dtype=object), n_iterations, rng
        )
        if lineage_preserving
        else None
    )

    observed_hits = scan.n_naive_hits
    payload: dict[str, Any] = {
        "arm": scan.arm_id,
        "n_iterations": n_iterations,
        "seed": seed,
        "full_family": {
            "statistic": "naive Welch (unadjusted) — study 0001's calibration, verbatim",
            "n_family_genes": n_family,
            "observed_n_hits": observed_hits,
            "naive_shuffle": _summarize_counts(
                permutation_hit_counts(
                    scan.values,
                    naive_masks,
                    q_threshold=guardrails.q_threshold,
                    min_abs_mean_difference=min_abs_effect,
                    min_per_group=min_per_group,
                ),
                observed_hits,
            ),
        },
    }
    if lineage_masks is not None:
        payload["full_family"]["lineage_preserving_shuffle"] = _summarize_counts(
            permutation_hit_counts(
                scan.values,
                lineage_masks,
                q_threshold=guardrails.q_threshold,
                min_abs_mean_difference=min_abs_effect,
                min_per_group=min_per_group,
            ),
            observed_hits,
        )

    if lineage_masks is None:
        return payload

    sub_values = scan.values[:, subsample]
    sub_frame = pd.DataFrame(sub_values, columns=[scan.family[i] for i in subsample])
    sub_table = scan.results.iloc[subsample]
    observed_sub_naive = int(sub_table["naive_hit"].sum())
    observed_sub_moderated = int(sub_table["moderated_hit"].sum())
    payload["calibration_subsample"] = {
        "n_family_genes": subsample_size,
        "selection": (
            "seeded uniform random subsample of the arm's pre-registered "
            "family, size frozen in the study YAML; the observed hit counts "
            "below are recomputed on this identical subsample"
        ),
        "shuffle": "within-lineage (labels permuted only inside OncotreeLineage groups)",
        "observed_n_hits_naive": observed_sub_naive,
        "observed_n_hits_moderated": observed_sub_moderated,
        "naive_statistic": _summarize_counts(
            permutation_hit_counts(
                sub_values,
                lineage_masks,
                q_threshold=guardrails.q_threshold,
                min_abs_mean_difference=min_abs_effect,
                min_per_group=min_per_group,
            ),
            observed_sub_naive,
        ),
        "moderated_statistic": _summarize_counts(
            moderated_permutation_hit_counts(
                sub_frame,
                lineage_masks,
                scan.lineages,
                q_threshold=guardrails.q_threshold,
                min_abs_coefficient=min_abs_effect,
                min_per_group=min_per_group,
                progress=progress,
            ),
            observed_sub_moderated,
        ),
        "interpretation": (
            "Both rows use the SAME genes and the SAME label shuffles, so the "
            "difference between them is the statistic alone. A cooler "
            "moderated null is the empirical check that lineage adjustment "
            "removed what the within-lineage permutation detects."
        ),
    }
    return payload


def evaluate_regression_gate(
    gate: RegressionGate, scans: dict[str, ArmDiscoveryScan]
) -> dict[str, Any]:
    """Check the dossier's pre-candidate regression gate and RECORD the result.

    The gate (dossier 0003 §2.1, ADR-0013 decision 10): the anchor gene must
    remain the top biomarker dependency in every declared arm after lineage
    adjustment before any novel candidate is reported. It is evaluated here so
    it leaves an artifact — a gate that leaves no artifact cannot fail a future
    run. Ranks are computed among direction-concordant moderated hits, by BH q
    ascending and by absolute coefficient descending; both must be at or above
    the frozen rank for the arm to pass.
    """
    arms: dict[str, Any] = {}
    for arm_id in gate.arms:
        scan = scans.get(arm_id)
        if scan is None:
            arms[arm_id] = {
                "passed": False,
                "detail": f"arm {arm_id!r} was not scanned in this run",
            }
            continue
        table = scan.results
        hits = table.loc[table["moderated_hit"].to_numpy(dtype=bool)]
        hits = hits.loc[
            [bool(_direction_ok(float(value), gate.direction)) for value in hits["coefficient"]]
        ]
        by_q = list(hits.sort_values(["q_bh", "gene"], kind="mergesort")["symbol"])
        by_effect = list(
            hits.reindex(
                hits["coefficient"].abs().sort_values(ascending=False, kind="mergesort").index
            )["symbol"]
        )
        present = gate.gene in by_q
        rank_by_q = by_q.index(gate.gene) + 1 if present else None
        rank_by_effect = by_effect.index(gate.gene) + 1 if present else None
        passed = (
            rank_by_q is not None
            and rank_by_effect is not None
            and rank_by_q <= gate.max_rank
            and rank_by_effect <= gate.max_rank
        )
        row = scan.row(gate.gene) if present else None
        arms[arm_id] = {
            "passed": passed,
            "n_direction_concordant_hits": len(hits),
            "rank_by_q_bh": rank_by_q,
            "rank_by_abs_effect": rank_by_effect,
            "coefficient": float(row["coefficient"]) if row is not None else None,
            "q_bh": float(row["q_bh"]) if row is not None else None,
            "detail": (
                f"{gate.gene} ranks {rank_by_q} by q_bh and {rank_by_effect} by "
                f"absolute coefficient among {len(hits)} direction-concordant moderated hits"
                if present
                else (
                    f"{gate.gene} is NOT a direction-concordant moderated hit in "
                    f"{arm_id} under the lineage-adjusted model"
                )
            ),
        }
    return {
        "gene": gate.gene,
        "arms_required": list(gate.arms),
        "direction": gate.direction,
        "max_rank": gate.max_rank,
        "rationale": gate.rationale,
        "halt_on_failure": gate.halt_on_failure,
        "passed": all(entry["passed"] for entry in arms.values()),
        "per_arm": arms,
    }


@dataclass(frozen=True)
class CandidateEvidence:
    """One primary-arm hit with its per-support-arm status, before card assembly."""

    symbol: str
    gene: str
    primary: dict[str, Any]
    support: dict[str, dict[str, Any]]


def _direction_ok(coefficient: float, direction: str) -> bool:
    return coefficient < 0.0 if direction == "negative" else coefficient > 0.0


def _support_status(
    symbol: str,
    scan: ArmDiscoveryScan,
    criteria: CandidateCriteria,
) -> dict[str, Any]:
    row = scan.row(symbol)
    if row is None or not bool(row["tested"]):
        detail = (
            f"absent from the {scan.arm_id} matrix"
            if row is None
            else f"present but outside the {scan.arm_id} tested family ({row['exclusion']})"
        )
        return {
            "arm": scan.arm_id,
            "status": SUPPORT_NOT_MEASURED,
            "detail": (
                f"{detail} — NOT-MEASURED is an absent evidence layer, never a negative result"
            ),
        }
    coefficient = float(row["coefficient"])
    p_value = float(row["p_value"])
    direction_ok = _direction_ok(coefficient, criteria.direction)
    effect_ok = abs(coefficient) >= criteria.support_min_abs_effect
    p_ok = p_value < criteria.support_max_p
    status = SUPPORT_SUPPORTED if (direction_ok and effect_ok and p_ok) else SUPPORT_FAILED
    reasons = []
    if not direction_ok:
        reasons.append(f"direction discordant (coefficient {coefficient:+.4f})")
    if not effect_ok:
        reasons.append(
            f"|coefficient| {abs(coefficient):.4f} below the frozen floor "
            f"{criteria.support_min_abs_effect}"
        )
    if not p_ok:
        reasons.append(f"moderated p {p_value:.3g} not below {criteria.support_max_p}")
    return {
        "arm": scan.arm_id,
        "status": status,
        "coefficient": coefficient,
        "ci_low": float(row["ci_low"]),
        "ci_high": float(row["ci_high"]),
        "p_value": p_value,
        "q_bh": float(row["q_bh"]),
        "q_by": float(row["q_by"]),
        "n_positive": int(row["n_biomarker"]),
        "n_negative": int(row["n_reference"]),
        "score_units": scan.score_units,
        "detail": "; ".join(reasons) if reasons else "meets every frozen support criterion",
    }


@dataclass(frozen=True)
class CandidateSelection:
    """The frozen candidate rule's full funnel, every stage accounted for.

    ``discordant`` are primary-arm hits in the OPPOSITE direction to the one
    the study pre-registered (for a dependency scan: the biomarker-positive
    cohort is LESS dependent). They are a result, not noise, and are counted
    and listed rather than silently filtered.
    """

    candidates: list[CandidateEvidence]
    disqualified: list[dict[str, Any]]
    discordant: list[dict[str, Any]]
    funnel: dict[str, Any]


def select_candidates(
    primary: ArmDiscoveryScan,
    supports: dict[str, ArmDiscoveryScan],
    criteria: CandidateCriteria,
) -> CandidateSelection:
    """Apply the FROZEN cross-arm candidate rule to the primary arm's hits.

    Every stage of the funnel is counted: moderated hits -> direction-discordant
    (dropped, listed) -> direction-concordant -> disqualified by a support arm
    that MEASURED the gene and failed it (dropped, listed as first-class
    negative evidence) -> candidates. Nothing leaves the funnel uncounted.
    """
    table = primary.results
    hits = table.loc[table["moderated_hit"].to_numpy(dtype=bool)]
    concordant = np.array(
        [bool(_direction_ok(float(value), criteria.direction)) for value in hits["coefficient"]],
        dtype=bool,
    )
    directional = hits.loc[concordant]
    discordant_frame = hits.loc[~concordant]
    discordant_frame = discordant_frame.reindex(
        discordant_frame["coefficient"].abs().sort_values(ascending=False, kind="mergesort").index
    )
    discordant = [
        {
            "gene": str(row["symbol"]),
            "coefficient": float(row["coefficient"]),
            "q_bh": float(row["q_bh"]),
            "q_by": float(row["q_by"]),
            "direction": "positive" if float(row["coefficient"]) > 0.0 else "negative",
            "reason": (
                f"primary-arm moderated hit in the OPPOSITE direction to the frozen "
                f"candidate direction ({criteria.direction}); not a candidate, and "
                "reported rather than silently dropped"
            ),
        }
        for row in (
            {str(key): value for key, value in record.items()}
            for record in discordant_frame.to_dict("records")
        )
    ]
    candidates: list[CandidateEvidence] = []
    disqualified: list[dict[str, Any]] = []
    for record in directional.to_dict("records"):
        row = {str(key): value for key, value in record.items()}
        symbol = str(row["symbol"])
        primary_row = {
            "arm": primary.arm_id,
            "coefficient": float(row["coefficient"]),
            "ci_low": float(row["ci_low"]),
            "ci_high": float(row["ci_high"]),
            "standard_error": float(row["standard_error"]),
            "t_statistic": float(row["t_statistic"]),
            "p_value": float(row["p_value"]),
            "q_bh": float(row["q_bh"]),
            "q_by": float(row["q_by"]),
            "n_positive": int(row["n_biomarker"]),
            "n_negative": int(row["n_reference"]),
            "score_units": primary.score_units,
            "naive_mean_difference": float(row["naive_mean_difference"]),
            "naive_q_value": float(row["naive_q_value"]),
            "naive_hit": bool(row["naive_hit"]),
            "delta_class": str(row["delta_class"]),
        }
        support = {
            arm_id: _support_status(symbol, scan, criteria) for arm_id, scan in supports.items()
        }
        failed = sorted(
            arm_id for arm_id, entry in support.items() if entry["status"] == SUPPORT_FAILED
        )
        if failed and criteria.require_support_where_measured:
            disqualified.append(
                {
                    "gene": symbol,
                    "primary": primary_row,
                    "failed_arms": failed,
                    "support": support,
                    "reason": (
                        f"primary-arm hit MEASURED in {failed} but failing the frozen "
                        "support rule; disqualified under require_support_where_measured "
                        "and reported as negative evidence rather than dropped"
                    ),
                }
            )
            continue
        candidates.append(
            CandidateEvidence(
                symbol=symbol, gene=str(row["gene"]), primary=primary_row, support=support
            )
        )
    return CandidateSelection(
        candidates=candidates,
        disqualified=disqualified,
        discordant=discordant,
        funnel={
            "primary_arm": primary.arm_id,
            "direction": criteria.direction,
            "n_moderated_hits": len(hits),
            "n_direction_discordant": len(discordant),
            "direction_discordant_genes": [entry["gene"] for entry in discordant],
            "n_direction_concordant": len(directional),
            "n_disqualified_by_support_rule": len(disqualified),
            "disqualified_genes": [entry["gene"] for entry in disqualified],
            "n_candidates": len(candidates),
            "note": (
                "Every primary-arm moderated hit is accounted for by exactly one "
                "outcome: direction-discordant, disqualified by the frozen support "
                "rule, or carded. The counts sum to the hit count by construction."
            ),
        },
    )


def build_prism_auc_matrix(
    dose_response: pd.DataFrame, prism: PrismConfig
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Pivot the PRISM analysis table to a lines x compounds AUC matrix.

    Returns ``(matrix, compound_meta, ledger)``. The matrix is indexed by
    ``depmap_id`` (a DepMap ModelID) with one column per compound-level
    ``broad_core_id``; ``compound_meta`` carries the annotation columns
    (name, MOA, comma-split target list, phase) per compound. Every filter is
    counted in ``ledger``.

    Curve parameters are NEVER averaged: the adapter already marked exactly one
    dedup representative per (compound, line, screen), so a duplicate surviving
    the screen filter means the input is not what this stage assumes and it
    raises rather than silently aggregating.
    """
    required = {
        "depmap_id",
        "screen_id",
        prism.compound_key,
        prism.endpoint,
        "name",
        "moa",
        "target",
        "phase",
    }
    missing = sorted(required - set(dose_response.columns))
    if missing:
        raise DiscoveryStageError(f"PRISM dose-response table is missing columns: {missing}")
    ledger: dict[str, Any] = {"n_rows_input": int(dose_response.shape[0])}
    observed_screens = {str(value) for value in dose_response["screen_id"].dropna().unique()}
    unknown = sorted(set(prism.screen_ids) - observed_screens)
    if unknown:
        raise DiscoveryStageError(
            f"frozen PRISM screen_ids {unknown} are absent from this release "
            f"(observed: {sorted(observed_screens)})"
        )
    frame = dose_response.loc[dose_response["screen_id"].isin(list(prism.screen_ids))].copy()
    ledger["screen_ids"] = list(prism.screen_ids)
    ledger["n_rows_after_screen_filter"] = int(frame.shape[0])
    frame = frame.loc[frame["depmap_id"].notna()]
    ledger["n_rows_with_line_identity"] = int(frame.shape[0])
    ledger["n_rows_missing_endpoint"] = int(frame[prism.endpoint].isna().sum())

    key_columns = ["depmap_id", prism.compound_key]
    duplicated = frame.duplicated(subset=key_columns, keep=False)
    if bool(duplicated.any()):
        examples = frame.loc[duplicated, key_columns].head(5).to_dict("records")
        raise DiscoveryStageError(
            "PRISM analysis table carries more than one row per "
            f"(line, {prism.compound_key}) after the frozen screen filter "
            f"({int(duplicated.sum())} rows, e.g. {examples}). Curve parameters "
            "are never averaged across batches; fix the screen selection or the "
            "adapter dedup rather than aggregating here."
        )
    matrix = frame.pivot(index="depmap_id", columns=prism.compound_key, values=prism.endpoint)
    matrix.index = pd.Index([str(value) for value in matrix.index], name="depmap_id")
    matrix.columns = pd.Index([str(value) for value in matrix.columns], name=prism.compound_key)
    matrix = matrix.astype("float64")

    annotation = frame[[prism.compound_key, "name", "moa", "target", "phase"]].astype(object)
    grouped = annotation.groupby(prism.compound_key, sort=True, observed=True)
    meta_rows: list[dict[str, Any]] = []
    n_multi_name = 0
    for compound_id, group in grouped:
        names = sorted({str(value) for value in group["name"].dropna().unique()})
        if len(names) > 1:
            n_multi_name += 1
        targets = sorted(
            {item for value in group["target"] for item in split_annotation_list(value)}
        )
        moas = sorted({str(value) for value in group["moa"].dropna().unique()})
        phases = sorted({str(value) for value in group["phase"].dropna().unique()})
        meta_rows.append(
            {
                prism.compound_key: str(compound_id),
                "name": names[0] if names else "",
                "all_names": names,
                "moa": "; ".join(moas),
                "targets": targets,
                "phase": "; ".join(phases),
                "n_lines": int(group.shape[0]),
            }
        )
    compound_meta = pd.DataFrame(meta_rows)
    ledger["n_lines"] = int(matrix.shape[0])
    ledger["n_compounds"] = int(matrix.shape[1])
    ledger["n_compounds_with_multiple_names"] = n_multi_name
    ledger["n_compounds_with_target_annotation"] = int(
        sum(1 for row in meta_rows if row["targets"])
    )
    ledger["missing_fraction"] = float(1.0 - matrix.notna().to_numpy().mean())
    ledger["endpoint"] = prism.endpoint
    ledger["endpoint_note"] = (
        "AUC of a dose-response curve fitted to DMSO-normalized viability "
        "(vendored README): ~1.0 is no viability effect at any of the 8 doses "
        "and 0 is complete killing at every dose. ic50 is legitimately missing "
        "for non-responders and is never imputed or used here."
    )
    return matrix, compound_meta, ledger


def map_compound_targets(
    compound_meta: pd.DataFrame, symbols: list[str], *, compound_key: str
) -> dict[str, list[dict[str, Any]]]:
    """Map gene symbols to PRISM compounds by EXACT target-annotation match.

    The rule, recorded in the study contract and applied literally here: a
    compound maps to a gene iff the gene symbol is an exact, case-sensitive
    item of that compound's comma-split ``target`` annotation. No substring
    matching, no synonym expansion, no pathway inference, and ``moa`` is
    carried as context only — it never asserts a target.
    """
    by_symbol: dict[str, list[dict[str, Any]]] = {symbol: [] for symbol in symbols}
    wanted = set(symbols)
    for record in compound_meta.to_dict("records"):
        row = {str(key): value for key, value in record.items()}
        targets = list(row.get("targets") or [])
        for symbol in wanted.intersection(targets):
            by_symbol[symbol].append(
                {
                    "compound_id": str(row[compound_key]),
                    "name": str(row["name"]),
                    "moa": str(row["moa"]),
                    "phase": str(row["phase"]),
                    "targets": targets,
                }
            )
    for entries in by_symbol.values():
        entries.sort(key=lambda entry: (entry["name"], entry["compound_id"]))
    return by_symbol
