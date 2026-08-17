"""Mechanical verdict assignment from pre-declared criteria.

Every verdict is computed by a FIXED rule per target kind, parameterized only
by the study YAML — never a judgment call at runtime. The vocabulary is the
fixed set from CLAUDE.md ("Reproduction Verdicts"): REPRODUCED-DIRECTION,
REPRODUCED-MAGNITUDE, ATTENUATED, DISCORDANT, UNTESTABLE. A claim with no
published effect size can never earn REPRODUCED-MAGNITUDE.

Rule logic per kind (pre-registered with the study, frozen before analysis):

``rank_primary``
    UNTESTABLE if the gene is absent or untested; REPRODUCED-DIRECTION if it
    is a hit at exactly the expected primary rank with the expected
    direction; ATTENUATED if the direction matches and q < hit threshold
    (effect exists but weaker than published, e.g. wrong rank or effect below
    the hit floor); otherwise DISCORDANT.

``rank_by_q``
    Same, with the rank taken from the q-value ranking.

``direction_hit``
    For qualitative published claims with no rank component (e.g. "mutant
    lines remained substantially enriched over wild-type"). UNTESTABLE if the
    gene is absent or untested; REPRODUCED-DIRECTION if the direction matches
    AND the gene is a hit under the frozen guardrails (q < hit threshold AND
    |mean difference| >= the effect floor); ATTENUATED if the direction
    matches but the hit criteria fail; otherwise DISCORDANT. The gene's ranks
    are reported as observations, never criteria.

``negative_control``
    For published statements that a gene is NOT preferentially essential.
    UNTESTABLE if the gene is absent or untested; the holds-outcome
    (REPRODUCED-DIRECTION / DIRECTION-HOLDS) if the gene is NOT a hit under
    the frozen guardrails (q >= threshold OR |mean difference| < the effect
    floor); the fails-outcome (DISCORDANT / DIRECTION-FAILS) if it IS a hit.
    Binary by design — there is no weak branch.

``per_line_concordance``
    UNTESTABLE below ``min_n`` lines; REPRODUCED-MAGNITUDE when Pearson r >=
    ``min_pearson`` AND mean |diff| <= ``max_mean_abs_diff`` (published
    per-line values matched within stated tolerance); ATTENUATED when only
    the correlation criterion holds; otherwise DISCORDANT.

``cross_release_concordance``
    Internal-control ONLY (both sides are LANTERN's own imports). UNTESTABLE
    below ``min_n`` shared lines; DIRECTION-HOLDS when Pearson r >=
    ``min_pearson``; DIRECTION-WEAK when r >= ``weak_min_pearson``; otherwise
    DIRECTION-FAILS. No halt gate — a robustness metric, reported whatever it
    is.

``effect_stability``
    Internal-control ONLY (the reference value comes from LANTERN's own
    pinned run). UNTESTABLE if the gene is absent or untested;
    DIRECTION-HOLDS if the mean difference is within
    ``tolerance_fraction * |reference|`` of ``reference_mean_difference`` AND
    the primary rank equals ``expected_rank``; DIRECTION-WEAK if the primary
    rank is <= ``weak_max_rank`` with the expected direction; otherwise
    DIRECTION-FAILS.

``restricted_direction``
    UNTESTABLE if the gene is untested in the restricted cohort;
    REPRODUCED-DIRECTION if the direction matches with family-BH
    q < hit threshold; ATTENUATED if only the direction matches; otherwise
    DISCORDANT. When the restricted stage runs per lineage, the target names
    its lineage and the rule is applied to that lineage's entry — a lineage
    below the frozen per-arm floor is UNTESTABLE, never re-floored.

``untestable``
    Always UNTESTABLE, with the pre-declared reason (say why).

Target classes (ADR-0012): a ``published-claim`` target (the default) uses the
CLAUDE.md verdict vocabulary above. An ``internal-control`` target — LANTERN's
own pre-registered control with NO published statement behind it, e.g. a
lineage-restricted confounder check — runs the SAME mechanical branch logic
but reports under the ``DIRECTION-HOLDS`` / ``DIRECTION-WEAK`` /
``DIRECTION-FAILS`` / ``UNTESTABLE`` vocabulary, because REPRODUCED-* is
reserved strictly for published claims.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from lantern.reproduce.config import (
        Guardrails,
        Outcome,
        TargetClass,
        VerdictTarget,
    )
    from lantern.reproduce.stages import ArmScan, ConcordanceResult, CrossReleaseResult


class VerdictError(RuntimeError):
    """A verdict target references data the run did not produce."""


@dataclass(frozen=True)
class VerdictResult:
    """One target's verdict with the observed values and the mechanical rule."""

    target_id: str
    verdict: Outcome
    criterion: str
    observed: dict[str, Any]
    published: str
    description: str
    target_class: TargetClass = "published-claim"

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible representation."""
        return {
            "target_id": self.target_id,
            "verdict": self.verdict,
            "criterion": self.criterion,
            "observed": dict(self.observed),
            "published": self.published,
            "description": self.description,
            "target_class": self.target_class,
        }


def _untested_observed(target: VerdictTarget, row: dict[str, Any]) -> dict[str, Any]:
    """Observed payload for a present-but-untested gene.

    Includes the gene's full-matrix coverage when the scan carries it (see
    ``scan_arm``), so an UNTESTABLE verdict row states whether the exclusion
    is a matrix-coverage fact ('present' in the release matrix is not
    'measured' across its models) without the reader re-deriving it from the
    raw matrix. Rows predating the coverage columns omit the key.
    """
    observed: dict[str, Any] = {
        "reason": f"{target.gene} not tested ({row['exclusion_reason']})",
        "n_msi": int(row["n_msi"]),
        "n_mss": int(row["n_mss"]),
    }
    measured = row.get("n_matrix_models_measured")
    total = row.get("n_matrix_models")
    if measured is not None and total is not None:
        observed["full_matrix_coverage"] = f"measured in {int(measured)}/{int(total)} matrix models"
    return observed


def _outcome_labels(target: VerdictTarget) -> tuple[Outcome, Outcome, Outcome, str]:
    """The (holds, weak, fails) outcome labels plus a criterion suffix.

    Published-claim targets keep the CLAUDE.md vocabulary; internal-control
    targets get the DIRECTION-* vocabulary and an explicit criterion note
    (ADR-0012). The branch logic that SELECTS among the three labels is
    identical for both classes.
    """
    if target.target_class == "internal-control":
        note = (
            " Internal-control target (ADR-0012): LANTERN's own pre-registered "
            "control, not a published claim, so the outcome vocabulary is "
            "DIRECTION-*, never REPRODUCED-*."
        )
        return "DIRECTION-HOLDS", "DIRECTION-WEAK", "DIRECTION-FAILS", note
    return "REPRODUCED-DIRECTION", "ATTENUATED", "DISCORDANT", ""


def _direction_matches(mean_difference: float, expected_direction: str) -> bool:
    if math.isnan(mean_difference):
        return False
    return mean_difference < 0 if expected_direction == "negative" else mean_difference > 0


def _rank_value(row: dict[str, Any], column: str) -> int | None:
    value = row.get(column)
    if value is None:
        return None
    try:
        if isinstance(value, float) and math.isnan(value):
            return None
    except TypeError:  # pragma: no cover - defensive
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _evaluate_rank(
    target: VerdictTarget,
    scan: ArmScan,
    guardrails: Guardrails,
    *,
    rank_column: str,
    rank_label: str,
) -> VerdictResult:
    assert target.gene is not None and target.expected_rank is not None
    assert target.expected_direction is not None
    holds, weak, fails, class_note = _outcome_labels(target)
    criterion = (
        f"UNTESTABLE if {target.gene} absent/untested; {holds} if "
        f"{rank_label} == {target.expected_rank} with {target.expected_direction} "
        f"mean difference; {weak} if direction matches and q < "
        f"{guardrails.hit_q_threshold}; else {fails}.{class_note}"
    )
    row = scan.gene_row(target.gene)
    if row is None:
        return VerdictResult(
            target_id=target.target_id,
            verdict="UNTESTABLE",
            criterion=criterion,
            observed={"reason": f"{target.gene} absent from the {scan.arm_id} matrix"},
            published=target.published,
            description=target.description,
            target_class=target.target_class,
        )
    if not bool(row["tested"]):
        return VerdictResult(
            target_id=target.target_id,
            verdict="UNTESTABLE",
            criterion=criterion,
            observed=_untested_observed(target, row),
            published=target.published,
            description=target.description,
            target_class=target.target_class,
        )
    mean_difference = float(row["mean_difference"])
    q_value = float(row["q_value"])
    rank = _rank_value(row, rank_column)
    observed = {
        "gene_column": row["gene"],
        "rank_by_effect": _rank_value(row, "rank_by_effect"),
        "rank_by_q": _rank_value(row, "rank_by_q"),
        "mean_difference": mean_difference,
        "hedges_g": float(row["hedges_g"]),
        "q_value": q_value,
        "is_hit": bool(row["is_hit"]),
        "n_msi": int(row["n_msi"]),
        "n_mss": int(row["n_mss"]),
    }
    direction_ok = _direction_matches(mean_difference, target.expected_direction)
    verdict: Outcome
    if direction_ok and rank == target.expected_rank:
        verdict = holds
    elif direction_ok and not math.isnan(q_value) and q_value < guardrails.hit_q_threshold:
        verdict = weak
    else:
        verdict = fails
    return VerdictResult(
        target_id=target.target_id,
        verdict=verdict,
        criterion=criterion,
        observed=observed,
        published=target.published,
        description=target.description,
        target_class=target.target_class,
    )


def _evaluate_direction_hit(
    target: VerdictTarget,
    scan: ArmScan,
    guardrails: Guardrails,
) -> VerdictResult:
    assert target.gene is not None and target.expected_direction is not None
    holds, weak, fails, class_note = _outcome_labels(target)
    criterion = (
        f"UNTESTABLE if {target.gene} absent/untested; {holds} if the "
        f"mean difference is {target.expected_direction} AND q < "
        f"{guardrails.hit_q_threshold} AND |mean difference| >= "
        f"{guardrails.hit_min_abs_mean_difference} (the frozen hit criteria); "
        f"{weak} if the direction matches but the hit criteria fail; else "
        f"{fails}. Rank is reported as an observation, never a criterion.{class_note}"
    )
    row = scan.gene_row(target.gene)
    if row is None:
        return VerdictResult(
            target_id=target.target_id,
            verdict="UNTESTABLE",
            criterion=criterion,
            observed={"reason": f"{target.gene} absent from the {scan.arm_id} matrix"},
            published=target.published,
            description=target.description,
            target_class=target.target_class,
        )
    if not bool(row["tested"]):
        return VerdictResult(
            target_id=target.target_id,
            verdict="UNTESTABLE",
            criterion=criterion,
            observed=_untested_observed(target, row),
            published=target.published,
            description=target.description,
            target_class=target.target_class,
        )
    mean_difference = float(row["mean_difference"])
    observed = {
        "gene_column": row["gene"],
        "rank_by_effect": _rank_value(row, "rank_by_effect"),
        "rank_by_q": _rank_value(row, "rank_by_q"),
        "mean_difference": mean_difference,
        "hedges_g": float(row["hedges_g"]),
        "q_value": float(row["q_value"]),
        "is_hit": bool(row["is_hit"]),
        "n_msi": int(row["n_msi"]),
        "n_mss": int(row["n_mss"]),
    }
    direction_ok = _direction_matches(mean_difference, target.expected_direction)
    verdict: Outcome
    if direction_ok and bool(row["is_hit"]):
        verdict = holds
    elif direction_ok:
        verdict = weak
    else:
        verdict = fails
    return VerdictResult(
        target_id=target.target_id,
        verdict=verdict,
        criterion=criterion,
        observed=observed,
        published=target.published,
        description=target.description,
        target_class=target.target_class,
    )


def _evaluate_negative_control(
    target: VerdictTarget,
    scan: ArmScan,
    guardrails: Guardrails,
) -> VerdictResult:
    assert target.gene is not None
    holds, _weak, fails, class_note = _outcome_labels(target)
    criterion = (
        f"UNTESTABLE if {target.gene} absent/untested; {holds} if {target.gene} "
        f"is NOT a hit under the frozen criteria (q >= {guardrails.hit_q_threshold} "
        f"OR |mean difference| < {guardrails.hit_min_abs_mean_difference}); "
        f"{fails} if it IS a hit. Binary by design — no weak branch.{class_note}"
    )
    row = scan.gene_row(target.gene)
    if row is None:
        return VerdictResult(
            target_id=target.target_id,
            verdict="UNTESTABLE",
            criterion=criterion,
            observed={"reason": f"{target.gene} absent from the {scan.arm_id} matrix"},
            published=target.published,
            description=target.description,
            target_class=target.target_class,
        )
    if not bool(row["tested"]):
        return VerdictResult(
            target_id=target.target_id,
            verdict="UNTESTABLE",
            criterion=criterion,
            observed=_untested_observed(target, row),
            published=target.published,
            description=target.description,
            target_class=target.target_class,
        )
    is_hit = bool(row["is_hit"])
    observed = {
        "gene_column": row["gene"],
        "is_hit": is_hit,
        "mean_difference": float(row["mean_difference"]),
        "hedges_g": float(row["hedges_g"]),
        "q_value": float(row["q_value"]),
        "rank_by_effect": _rank_value(row, "rank_by_effect"),
        "rank_by_q": _rank_value(row, "rank_by_q"),
        "n_msi": int(row["n_msi"]),
        "n_mss": int(row["n_mss"]),
    }
    return VerdictResult(
        target_id=target.target_id,
        verdict=fails if is_hit else holds,
        criterion=criterion,
        observed=observed,
        published=target.published,
        description=target.description,
        target_class=target.target_class,
    )


def _evaluate_effect_stability(
    target: VerdictTarget,
    scan: ArmScan,
) -> VerdictResult:
    assert target.gene is not None and target.expected_direction is not None
    assert target.reference_mean_difference is not None
    assert target.tolerance_fraction is not None
    assert target.expected_rank is not None and target.weak_max_rank is not None
    holds, weak, fails, class_note = _outcome_labels(target)
    reference = target.reference_mean_difference
    tolerance_abs = target.tolerance_fraction * abs(reference)
    criterion = (
        f"UNTESTABLE if {target.gene} absent/untested; {holds} if the mean "
        f"difference is within +/-{target.tolerance_fraction:g} x |reference| of "
        f"the reference value {reference:g} (i.e. within {tolerance_abs:.4g} "
        f"absolute) AND primary rank == {target.expected_rank}; {weak} if "
        f"primary rank <= {target.weak_max_rank} with {target.expected_direction} "
        f"mean difference; else {fails}.{class_note}"
    )
    row = scan.gene_row(target.gene)
    if row is None:
        return VerdictResult(
            target_id=target.target_id,
            verdict="UNTESTABLE",
            criterion=criterion,
            observed={"reason": f"{target.gene} absent from the {scan.arm_id} matrix"},
            published=target.published,
            description=target.description,
            target_class=target.target_class,
        )
    if not bool(row["tested"]):
        return VerdictResult(
            target_id=target.target_id,
            verdict="UNTESTABLE",
            criterion=criterion,
            observed=_untested_observed(target, row),
            published=target.published,
            description=target.description,
            target_class=target.target_class,
        )
    mean_difference = float(row["mean_difference"])
    rank = _rank_value(row, "rank_by_effect")
    within_tolerance = (
        not math.isnan(mean_difference) and abs(mean_difference - reference) <= tolerance_abs
    )
    observed = {
        "gene_column": row["gene"],
        "mean_difference": mean_difference,
        "reference_mean_difference": reference,
        "tolerance_abs": tolerance_abs,
        "within_tolerance": within_tolerance,
        "rank_by_effect": rank,
        "rank_by_q": _rank_value(row, "rank_by_q"),
        "hedges_g": float(row["hedges_g"]),
        "q_value": float(row["q_value"]),
        "is_hit": bool(row["is_hit"]),
        "n_msi": int(row["n_msi"]),
        "n_mss": int(row["n_mss"]),
    }
    direction_ok = _direction_matches(mean_difference, target.expected_direction)
    verdict: Outcome
    if within_tolerance and rank == target.expected_rank:
        verdict = holds
    elif rank is not None and rank <= target.weak_max_rank and direction_ok:
        verdict = weak
    else:
        verdict = fails
    return VerdictResult(
        target_id=target.target_id,
        verdict=verdict,
        criterion=criterion,
        observed=observed,
        published=target.published,
        description=target.description,
        target_class=target.target_class,
    )


def _evaluate_cross_release(
    target: VerdictTarget,
    result: CrossReleaseResult,
) -> VerdictResult:
    assert target.min_pearson is not None and target.weak_min_pearson is not None
    assert target.min_n is not None
    holds, weak, fails, class_note = _outcome_labels(target)
    criterion = (
        f"UNTESTABLE if n < {target.min_n} shared lines; {holds} if Pearson r >= "
        f"{target.min_pearson}; {weak} if Pearson r >= {target.weak_min_pearson}; "
        f"else {fails}. No halt gate — an internal robustness metric, reported "
        f"whatever it is.{class_note}"
    )
    observed = result.as_dict()
    verdict: Outcome
    if result.n < target.min_n:
        verdict = "UNTESTABLE"
        observed["reason"] = f"only {result.n} shared lines with values in both releases"
    elif result.pearson >= target.min_pearson:
        verdict = holds
    elif result.pearson >= target.weak_min_pearson:
        verdict = weak
    else:
        verdict = fails
    return VerdictResult(
        target_id=target.target_id,
        verdict=verdict,
        criterion=criterion,
        observed=observed,
        published=target.published,
        description=target.description,
        target_class=target.target_class,
    )


def _evaluate_concordance(target: VerdictTarget, concordance: ConcordanceResult) -> VerdictResult:
    assert target.min_pearson is not None and target.max_mean_abs_diff is not None
    assert target.min_n is not None
    criterion = (
        f"UNTESTABLE if n < {target.min_n}; REPRODUCED-MAGNITUDE if pearson >= "
        f"{target.min_pearson} and mean |diff| <= {target.max_mean_abs_diff}; "
        f"ATTENUATED if only the pearson criterion holds; else DISCORDANT."
    )
    observed = concordance.as_dict()
    # per_line_concordance is published-claim by construction (config forbids
    # internal-control here), so the CLAUDE.md vocabulary applies verbatim.
    verdict: Outcome
    if concordance.n < target.min_n:
        verdict = "UNTESTABLE"
        observed["reason"] = f"only {concordance.n} lines with both values"
    elif (
        concordance.pearson >= target.min_pearson
        and concordance.mean_abs_diff <= target.max_mean_abs_diff
    ):
        verdict = "REPRODUCED-MAGNITUDE"
    elif concordance.pearson >= target.min_pearson:
        verdict = "ATTENUATED"
    else:
        verdict = "DISCORDANT"
    return VerdictResult(
        target_id=target.target_id,
        verdict=verdict,
        criterion=criterion,
        observed=observed,
        published=target.published,
        description=target.description,
        target_class=target.target_class,
    )


def _evaluate_restricted(
    target: VerdictTarget,
    restricted_payload: dict[str, Any],
    guardrails: Guardrails,
) -> VerdictResult:
    assert target.gene is not None and target.expected_direction is not None
    scope = (
        "the restricted cohort"
        if target.lineage is None
        else f"the restricted {target.lineage} cohort"
    )
    holds, weak, fails, class_note = _outcome_labels(target)
    criterion = (
        f"UNTESTABLE if {target.gene} untested in {scope}; "
        f"{holds} if the {target.expected_direction} direction holds "
        f"with family-BH q < {guardrails.hit_q_threshold}; {weak} if only the "
        f"direction holds; else {fails}.{class_note}"
    )
    if target.lineage is not None:
        by_lineage = restricted_payload.get("by_lineage")
        if not isinstance(by_lineage, dict) or target.lineage not in by_lineage:
            raise VerdictError(
                f"target {target.target_id!r}: no per-lineage restricted result "
                f"for lineage {target.lineage!r}"
            )
        restricted_payload = by_lineage[target.lineage]
    rows: list[dict[str, Any]] = list(restricted_payload.get("results", []))
    row = next(
        (r for r in rows if str(r["gene"]).split(" ", 1)[0] == target.gene),
        None,
    )
    if row is None or not bool(row.get("tested")):
        reason = restricted_payload.get(
            "untestable_reason",
            f"{target.gene} absent or untested in {scope}",
        )
        return VerdictResult(
            target_id=target.target_id,
            verdict="UNTESTABLE",
            criterion=criterion,
            observed={"reason": str(reason)},
            published=target.published,
            description=target.description,
            target_class=target.target_class,
        )
    mean_difference = float(row["mean_difference"])
    q_family = float(row["q_value_family"])
    observed = {
        "gene_column": row["gene"],
        "n_msi": int(row["n_msi"]),
        "n_mss": int(row["n_mss"]),
        "mean_difference": mean_difference,
        "hedges_g": float(row["hedges_g"]),
        "p_value": float(row["p_value"]),
        "q_value_family": q_family,
    }
    direction_ok = _direction_matches(mean_difference, target.expected_direction)
    verdict: Outcome
    if direction_ok and not math.isnan(q_family) and q_family < guardrails.hit_q_threshold:
        verdict = holds
    elif direction_ok:
        verdict = weak
    else:
        verdict = fails
    return VerdictResult(
        target_id=target.target_id,
        verdict=verdict,
        criterion=criterion,
        observed=observed,
        published=target.published,
        description=target.description,
        target_class=target.target_class,
    )


def evaluate_targets(
    targets: list[VerdictTarget],
    guardrails: Guardrails,
    *,
    scans: dict[str, ArmScan],
    concordances: dict[tuple[str, str], ConcordanceResult],
    restricted: dict[str, dict[str, Any]],
    cross_release: dict[tuple[str, str], CrossReleaseResult] | None = None,
) -> list[VerdictResult]:
    """Evaluate every verdict target mechanically; order preserved.

    ``concordances`` and ``cross_release`` are keyed by ``(arm_id,
    gene_symbol)``; ``restricted`` by arm id. Missing referenced data raises
    :class:`VerdictError` — a target must never be silently skipped.
    """
    cross_release_results = cross_release if cross_release is not None else {}
    results: list[VerdictResult] = []
    for target in targets:
        if target.kind == "untestable":
            assert target.reason is not None
            results.append(
                VerdictResult(
                    target_id=target.target_id,
                    verdict="UNTESTABLE",
                    criterion="Pre-declared untestable with the pinned data (say why).",
                    observed={"reason": target.reason},
                    published=target.published,
                    description=target.description,
                    target_class=target.target_class,
                )
            )
            continue
        assert target.arm is not None
        if target.kind in ("rank_primary", "rank_by_q"):
            scan = scans.get(target.arm)
            if scan is None:
                raise VerdictError(f"target {target.target_id!r}: no scan for arm {target.arm!r}")
            rank_column = "rank_by_effect" if target.kind == "rank_primary" else "rank_by_q"
            rank_label = (
                "primary rank (effect size among hits)"
                if target.kind == "rank_primary"
                else "rank by q"
            )
            results.append(
                _evaluate_rank(
                    target, scan, guardrails, rank_column=rank_column, rank_label=rank_label
                )
            )
        elif target.kind == "direction_hit":
            scan = scans.get(target.arm)
            if scan is None:
                raise VerdictError(f"target {target.target_id!r}: no scan for arm {target.arm!r}")
            results.append(_evaluate_direction_hit(target, scan, guardrails))
        elif target.kind == "negative_control":
            scan = scans.get(target.arm)
            if scan is None:
                raise VerdictError(f"target {target.target_id!r}: no scan for arm {target.arm!r}")
            results.append(_evaluate_negative_control(target, scan, guardrails))
        elif target.kind == "effect_stability":
            scan = scans.get(target.arm)
            if scan is None:
                raise VerdictError(f"target {target.target_id!r}: no scan for arm {target.arm!r}")
            results.append(_evaluate_effect_stability(target, scan))
        elif target.kind == "cross_release_concordance":
            assert target.gene is not None
            cross_result = cross_release_results.get((target.arm, target.gene))
            if cross_result is None:
                raise VerdictError(
                    f"target {target.target_id!r}: no cross-release result for "
                    f"({target.arm!r}, {target.gene!r})"
                )
            results.append(_evaluate_cross_release(target, cross_result))
        elif target.kind == "per_line_concordance":
            assert target.gene is not None
            concordance = concordances.get((target.arm, target.gene))
            if concordance is None:
                raise VerdictError(
                    f"target {target.target_id!r}: no concordance result for "
                    f"({target.arm!r}, {target.gene!r})"
                )
            results.append(_evaluate_concordance(target, concordance))
        elif target.kind == "restricted_direction":
            payload = restricted.get(target.arm)
            if payload is None:
                raise VerdictError(
                    f"target {target.target_id!r}: no restricted-stage result for "
                    f"arm {target.arm!r}"
                )
            results.append(_evaluate_restricted(target, payload, guardrails))
        else:  # pragma: no cover - schema forbids unknown kinds
            raise VerdictError(f"unknown verdict kind: {target.kind!r}")
    return results
