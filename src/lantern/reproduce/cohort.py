"""Cohort construction for reproduction studies, with a per-step count ledger.

Every join and exclusion step records its counts: excluded label values,
unmapped lines, join-path usage, join conflicts, duplicates, and lines
missing from the score matrix. Nothing is silently dropped — the ledger is
rendered verbatim into the report's cohort-construction section and the
confounder table.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import pandas as pd

if TYPE_CHECKING:
    from collections.abc import Sequence

    from lantern.reproduce.config import HotspotLabelInstrument, LabelInstrument

_UNKNOWN_LINEAGE = "unknown"


class CohortError(ValueError):
    """Cohort construction failed (missing columns or empty cohorts)."""


@dataclass(frozen=True)
class CohortStep:
    """One accounted step of cohort construction."""

    step: str
    detail: str
    counts: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, object]:
        """JSON-compatible representation."""
        return {"step": self.step, "detail": self.detail, "counts": dict(self.counts)}


@dataclass(frozen=True)
class LabelTable:
    """Binary cohort labels keyed by the instrument key column.

    ``is_msi`` is the SCHEMA-STABLE in-group boolean column name: True marks
    the positive cohort of the study (MSI lines for the xlsx instrument,
    mutant lines for the hotspot instrument). Reports render the study's own
    display labels; only the machine keys reuse the historical name.

    ``frame`` columns: the key column, ``is_msi`` (bool), plus all original
    instrument columns (for concordance and anomaly checks).
    """

    frame: pd.DataFrame
    key_column: str
    label_counts: dict[str, int]
    steps: list[CohortStep]


@dataclass(frozen=True)
class ArmCohort:
    """Final analysis cohort of one arm.

    ``frame`` columns: ``line_id`` (the arm matrix row key), the label key
    column, ``is_msi``, and ``lineage`` (string; ``"unknown"`` when the line
    could not be mapped to lineage metadata).
    """

    arm_id: str
    frame: pd.DataFrame
    steps: list[CohortStep]

    @property
    def n_msi(self) -> int:
        """Number of MSI lines in the final cohort."""
        return int(self.frame["is_msi"].sum())

    @property
    def n_mss(self) -> int:
        """Number of MSS lines in the final cohort."""
        return int((~self.frame["is_msi"]).sum())


def _require_columns(frame: pd.DataFrame, columns: Sequence[str], *, table: str) -> None:
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise CohortError(f"{table}: required column(s) missing: {missing}")


def build_label_table(chan: pd.DataFrame, instrument: LabelInstrument) -> LabelTable:
    """Build binary MSI/MSS labels from the instrument table.

    Rows whose label is in ``excluded_values`` (e.g. ``indeterminate``,
    literal ``NA``) are EXCLUDED WITH COUNTS REPORTED; only ``msi_value`` and
    ``mss_value`` rows survive. Unexpected label values raise
    :class:`CohortError` rather than being silently binned.
    """
    key, label_col = instrument.key_column, instrument.label_column
    _require_columns(chan, [key, label_col], table="label instrument")
    labels = chan[label_col].astype(str)
    counts = {str(value): int(count) for value, count in labels.value_counts(dropna=False).items()}
    known = {instrument.msi_value, instrument.mss_value, *instrument.excluded_values}
    unexpected = sorted(set(counts) - known)
    if unexpected:
        raise CohortError(
            f"label instrument contains unexpected {label_col} values: {unexpected} "
            f"(known: {sorted(known)})"
        )
    keep = labels.isin([instrument.msi_value, instrument.mss_value])
    frame = chan.loc[keep].copy()
    frame["is_msi"] = labels.loc[keep] == instrument.msi_value
    n_excluded = {value: counts.get(value, 0) for value in instrument.excluded_values}
    steps = [
        CohortStep(
            step="label-instrument-rows",
            detail=f"rows in {instrument.name}",
            counts={"total": len(chan), **counts},
        ),
        CohortStep(
            step="label-exclusions",
            detail=(
                f"rows excluded because {label_col} is in "
                f"{list(instrument.excluded_values)} (excluded with counts, never hidden)"
            ),
            counts={**n_excluded, "total_excluded": sum(n_excluded.values())},
        ),
        CohortStep(
            step="labeled-lines",
            detail=f"lines labeled {instrument.msi_value} or {instrument.mss_value}",
            counts={
                "n_msi": int(frame["is_msi"].sum()),
                "n_mss": int((~frame["is_msi"]).sum()),
            },
        ),
    ]
    return LabelTable(frame=frame, key_column=key, label_counts=counts, steps=steps)


def build_hotspot_label_table(
    hotspot: pd.DataFrame, instrument: HotspotLabelInstrument
) -> LabelTable:
    """Build binary mutant/wild-type labels from one hotspot-matrix gene column.

    Encoding per the pinned-release README: 0 = no hotspot mutation in the
    gene; 1/2 = at least one hotspot mutation (2 when the summed allele
    frequency exceeds 0.95). The pre-registered rule is mechanical: a NONZERO
    ``gene_column`` entry labels the model mutant (``is_msi`` True — the
    schema-stable in-group column), ZERO labels it wild-type. Rows with a
    MISSING entry are EXCLUDED WITH COUNTS REPORTED, never folded into
    wild-type; models absent from the matrix entirely are counted per arm by
    :func:`matrix_missing_label_step`. The rule is a LANTERN decision (the
    target paper published no cohort filter) and is declared as such in the
    study config.
    """
    key, gene_column = instrument.key_column, instrument.gene_column
    _require_columns(hotspot, [key, gene_column], table="hotspot label instrument")
    values = pd.to_numeric(hotspot[gene_column])
    present = values.notna()
    n_missing_entry = int((~present).sum())
    frame = hotspot.loc[present, [key, gene_column]].copy()
    frame["is_msi"] = values.loc[present] != 0
    n_mutant = int(frame["is_msi"].sum())
    n_wildtype = int((~frame["is_msi"]).sum())
    value_counts: dict[str, int] = {}
    for value, count in values.value_counts(dropna=True).sort_index().items():
        value_counts[f"value_{float(str(value)):g}"] = int(count)
    label_counts = {
        instrument.mutant_label: n_mutant,
        instrument.wildtype_label: n_wildtype,
        "missing_entry_excluded": n_missing_entry,
    }
    steps = [
        CohortStep(
            step="hotspot-matrix-rows",
            detail=(
                f"models with a row in {instrument.name}; raw {gene_column} "
                "value counts (0 = no hotspot mutation, 1/2 = hotspot mutation)"
            ),
            counts={"total": len(hotspot), **value_counts, "missing_entry": n_missing_entry},
        ),
        CohortStep(
            step="hotspot-label-rule",
            detail=(
                f"LANTERN-DEFINED cohort rule (no published filter exists; declared "
                f"in the study config): nonzero {gene_column} -> "
                f"{instrument.mutant_label}, zero -> {instrument.wildtype_label}; "
                "rows with a missing entry EXCLUDED WITH COUNTS, never folded into "
                "wild-type"
            ),
            counts={
                "n_mutant": n_mutant,
                "n_wildtype": n_wildtype,
                "missing_entry_excluded": n_missing_entry,
            },
        ),
    ]
    return LabelTable(frame=frame, key_column=key, label_counts=label_counts, steps=steps)


def matrix_missing_label_step(
    arm_id: str, matrix_line_ids: Sequence[str], labels: LabelTable
) -> CohortStep:
    """Count score-matrix models with no usable label row (EXCLUDED-MISSING).

    Covers models absent from the label instrument entirely and models whose
    label entry was excluded as missing — both are EXCLUDED-MISSING, reported
    with counts and never folded into either cohort.
    """
    labeled = {str(value) for value in labels.frame[labels.key_column]}
    n_missing = sum(1 for line in matrix_line_ids if line not in labeled)
    return CohortStep(
        step=f"{arm_id}-matrix-models-without-label",
        detail=(
            f"models present in the {arm_id} score matrix but carrying no usable "
            "label (absent from the label instrument, or a missing entry) — "
            "EXCLUDED-MISSING with counts, never folded into either cohort"
        ),
        counts={"matrix_models": len(matrix_line_ids), "excluded_missing": n_missing},
    )


def matrix_unlabeled_models_step(
    arm_id: str, matrix_line_ids: Sequence[str], labeled_line_ids: set[str]
) -> CohortStep:
    """Count score-matrix models with no usable label from the instrument.

    For an instrument published at a fixed point in time (e.g. a 2019
    supplement), models screened later carry no label at all; others lost
    their label to exclusions or an unresolvable join. All are
    EXCLUDED-UNLABELED with counts, never folded into either cohort. Newer
    releases shrink label coverage relative to the matrix, so this count is
    reported prominently in cohort construction.
    """
    n_unlabeled = sum(1 for line in matrix_line_ids if line not in labeled_line_ids)
    return CohortStep(
        step=f"{arm_id}-matrix-models-unlabeled",
        detail=(
            f"models present in the {arm_id} score matrix but carrying no usable "
            "label from the instrument (absent from it, label excluded, or "
            "unmappable) — EXCLUDED-UNLABELED with counts, never folded into "
            "either cohort"
        ),
        counts={"matrix_models": len(matrix_line_ids), "excluded_unlabeled": n_unlabeled},
    )


def _lineage_by_model_id(model: pd.DataFrame, lineage_column: str) -> pd.Series:
    _require_columns(model, ["ModelID", lineage_column], table="model metadata")
    series = model.set_index("ModelID")[lineage_column]
    return series.fillna(_UNKNOWN_LINEAGE).astype(str)


def map_labels_to_model_ids(
    labels: LabelTable,
    ghandi: pd.DataFrame,
    model: pd.DataFrame,
) -> tuple[pd.DataFrame, list[CohortStep]]:
    """Attach a DepMap ``ModelID`` to each labeled line, accounting every path.

    Primary join: Ghandi ``depMapID`` by the label key column. Validation
    join: label key -> ``Model.csv`` ``CCLEName`` -> ``ModelID``. Rows where
    both joins resolve but DISAGREE are excluded and counted; rows absent from
    Ghandi fall back to the CCLEName join (counted); rows with no ModelID from
    either path are excluded (counted); rows whose resolved ModelID is absent
    from ``Model.csv`` (a stale id from the 2019 Ghandi supplement that the
    study's release no longer carries) are excluded and counted SEPARATELY from
    lines that are in the release but unscreened; duplicate ModelIDs keep the
    first occurrence in key order (counted).
    """
    key = labels.key_column
    _require_columns(ghandi, [key, "depMapID"], table="ghandi msi calls")
    _require_columns(model, ["ModelID", "CCLEName"], table="model metadata")

    frame = labels.frame.copy()
    ghandi_map = ghandi.set_index(key)["depMapID"]
    ccle_map = model.dropna(subset=["CCLEName"]).set_index("CCLEName")["ModelID"]
    frame["model_id_ghandi"] = frame[key].map(ghandi_map)
    frame["model_id_ccle"] = frame[key].map(ccle_map)

    both = frame["model_id_ghandi"].notna() & frame["model_id_ccle"].notna()
    conflict = both & (frame["model_id_ghandi"] != frame["model_id_ccle"])
    agree = both & ~conflict
    ghandi_only = frame["model_id_ghandi"].notna() & frame["model_id_ccle"].isna()
    ccle_only = frame["model_id_ghandi"].isna() & frame["model_id_ccle"].notna()
    unmapped = frame["model_id_ghandi"].isna() & frame["model_id_ccle"].isna()

    frame["model_id"] = frame["model_id_ghandi"].where(
        frame["model_id_ghandi"].notna(), frame["model_id_ccle"]
    )
    # Validate every resolved ModelID against the study release's Model.csv
    # (pinned or unpinned, whichever the study declares): a 2019 Ghandi
    # depMapID absent from Model.csv is a STALE id, not merely an unscreened
    # line, and must be counted as its own exclusion cause.
    valid_model_ids = set(model["ModelID"].dropna())
    stale = ~conflict & ~unmapped & ~frame["model_id"].isin(valid_model_ids)
    resolved = frame.loc[~conflict & ~unmapped & ~stale].copy()
    resolved = resolved.sort_values(key, kind="mergesort")
    duplicated = resolved["model_id"].duplicated(keep="first")
    n_duplicates = int(duplicated.sum())
    resolved = resolved.loc[~duplicated]

    steps = [
        CohortStep(
            step="modelid-join",
            detail=(
                "primary join Ghandi depMapID -> ModelID, validated against "
                "CCLE_ID -> Model.CCLEName -> ModelID; CCLEName join used as "
                "fallback for lines absent from Ghandi; resolved ModelIDs "
                "validated against Model.csv ModelID (ids absent from the "
                "study release excluded as stale, never folded into "
                "unscreened-line exclusions)"
            ),
            counts={
                "agree_both_paths": int(agree.sum()),
                "ghandi_only": int(ghandi_only.sum()),
                "ccle_name_fallback": int(ccle_only.sum()),
                "conflicts_excluded": int(conflict.sum()),
                "unmapped_excluded": int(unmapped.sum()),
                "stale_model_id_excluded": int(stale.sum()),
                "duplicate_model_ids_excluded": n_duplicates,
                "mapped": len(resolved),
            },
        )
    ]
    if conflict.any():
        conflict_keys = sorted(str(value) for value in frame.loc[conflict, key])
        steps.append(
            CohortStep(
                step="modelid-join-conflicts",
                detail=f"lines whose two join paths disagree (excluded): {conflict_keys}",
                counts={"n": len(conflict_keys)},
            )
        )
    if stale.any():
        stale_keys = sorted(str(value) for value in frame.loc[stale, key])
        steps.append(
            CohortStep(
                step="modelid-join-stale",
                detail=(
                    "lines whose resolved ModelID is absent from the study "
                    f"release's Model.csv (excluded as stale ids): {stale_keys}"
                ),
                counts={"n": len(stale_keys)},
            )
        )
    return resolved, steps


def build_matrix_cohort(
    arm_id: str,
    mapped: pd.DataFrame,
    *,
    key_column: str,
    line_id_column: str,
    matrix_line_ids: Sequence[str],
    model: pd.DataFrame,
    lineage_column: str,
) -> ArmCohort:
    """Intersect mapped labeled lines with the arm's score-matrix rows.

    ``line_id_column`` names the column of ``mapped`` that matches the matrix
    row ids (``model_id`` for DepMap matrices, the label key column itself
    for DRIVE). Lines without a screen are excluded with per-label counts.
    Lineage is attached via ``ModelID`` where available, else ``"unknown"``.
    """
    _require_columns(mapped, [key_column, line_id_column, "is_msi"], table=f"{arm_id} mapping")
    available = set(matrix_line_ids)
    in_matrix = mapped[line_id_column].isin(available)
    excluded = mapped.loc[~in_matrix]
    cohort = mapped.loc[in_matrix].copy()
    cohort["line_id"] = cohort[line_id_column]

    lineage_map = _lineage_by_model_id(model, lineage_column)
    if "model_id" in cohort.columns:
        cohort["lineage"] = cohort["model_id"].map(lineage_map).fillna(_UNKNOWN_LINEAGE).astype(str)
    else:
        cohort["lineage"] = _UNKNOWN_LINEAGE
    cohort = cohort[[c for c in cohort.columns if not c.startswith("model_id_")]]
    cohort = cohort.reset_index(drop=True)

    steps = [
        CohortStep(
            step=f"{arm_id}-matrix-intersection",
            detail=f"labeled, mapped lines present in the {arm_id} score matrix",
            counts={
                "candidates": len(mapped),
                "no_screen_excluded_msi": int(excluded["is_msi"].sum()),
                "no_screen_excluded_mss": int((~excluded["is_msi"]).sum()),
                "n_msi": int(cohort["is_msi"].sum()),
                "n_mss": int((~cohort["is_msi"]).sum()),
            },
        )
    ]
    result = ArmCohort(arm_id=arm_id, frame=cohort, steps=steps)
    if result.n_msi == 0 or result.n_mss == 0:
        raise CohortError(
            f"{arm_id}: cohort has an empty arm (n_msi={result.n_msi}, n_mss={result.n_mss})"
        )
    return result


def anomaly_counts(labels: LabelTable, score_column: str) -> dict[str, int]:
    """Count labeled lines with a non-missing value in ``score_column``.

    Used by the anomaly checks: e.g. Chan rows with non-NA CRISPR_WRN_CERES
    split by MSI/MSS, compared against the published Fig 1c cohort sizes.
    """
    _require_columns(labels.frame, [score_column], table="label instrument")
    present = labels.frame[score_column].notna()
    return {
        "n_msi": int((labels.frame["is_msi"] & present).sum()),
        "n_mss": int((~labels.frame["is_msi"] & present).sum()),
    }
