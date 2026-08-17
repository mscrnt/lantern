"""Study configuration schema for reproduction studies.

A study YAML under ``studies/`` is the version-controlled contract of one
reproduction: the verbatim published claim with verified citations, the
declared deltas from the original methodology, the label instrument, the
per-arm dataset bindings, the frozen pre-registered guardrails, the
falsification battery, and MECHANICAL verdict criteria. The pipeline resolves
the study at run time and freezes the resolved copy into the run's immutable
``config.yaml``.

Guardrails and verdict criteria are pre-registered: they are loaded before
any statistics run and are never adjusted after seeing results — tuning
parameters to force an expected answer is falsification and forbidden.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, Final, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

#: Fixed verdict vocabulary (see CLAUDE.md "Reproduction Verdicts"); the word
#: "confirmed" is deliberately excluded.
Verdict = Literal[
    "REPRODUCED-DIRECTION",
    "REPRODUCED-MAGNITUDE",
    "ATTENUATED",
    "DISCORDANT",
    "UNTESTABLE",
]

#: Outcome vocabulary for INTERNAL-CONTROL targets (ADR-0012). REPRODUCED-* is
#: reserved strictly for published claims; a target that is LANTERN's own
#: pre-registered control (e.g. a lineage-restricted confounder check with no
#: published lineage contrast behind it) reports the SAME mechanical branch
#: outcome under a vocabulary that cannot be mistaken for a reproduction.
InternalOutcome = Literal[
    "DIRECTION-HOLDS",
    "DIRECTION-WEAK",
    "DIRECTION-FAILS",
    "UNTESTABLE",
]

#: Every outcome a verdict target can carry: the published-claim vocabulary or
#: the internal-control vocabulary, per the target's ``target_class``.
Outcome = Verdict | InternalOutcome

#: ``published-claim`` (default) targets test a claim the paper actually makes
#: and use the CLAUDE.md verdict vocabulary. ``internal-control`` targets are
#: LANTERN's own pre-registered controls with NO published statement behind
#: them; they use the ``InternalOutcome`` vocabulary (ADR-0012).
TargetClass = Literal["published-claim", "internal-control"]

VerdictKind = Literal[
    "rank_primary",
    "rank_by_q",
    "direction_hit",
    "negative_control",
    "per_line_concordance",
    "cross_release_concordance",
    "effect_stability",
    "restricted_direction",
    "untestable",
]

#: Verdict kinds that compare LANTERN against LANTERN (a prior run or another
#: release import of our own pipeline). They can never test a published claim,
#: so ADR-0012 forces them into the internal-control vocabulary.
_INTERNAL_ONLY_KINDS: Final = ("cross_release_concordance", "effect_stability")

#: ``cohort_rule`` marks a LANTERN-DEFINED cohort definition where the original
#: paper published none — a LANTERN decision, never a reproduction of a
#: published choice, and never buried in a footnote.
DeltaClass = Literal["data_version", "statistic", "scope", "cohort_rule"]
Direction = Literal["negative", "positive"]

_ARM_SCOPES = ("both", "study")


class StudyConfigError(ValueError):
    """A study YAML is missing, malformed, or fails cross-field validation."""


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Citation(_StrictModel):
    """One verified citation. ``verified_at_url`` records where it was checked."""

    text: str
    doi: str | None = None
    pmid: str | None = None
    pmcid: str | None = None
    verified_at_url: str
    note: str | None = None


class PublishedCohort(_StrictModel):
    """Published cohort sizes for one arm (as stated in the paper)."""

    n_msi: int = Field(ge=1)
    n_mss: int = Field(ge=1)


class ClaimBlock(_StrictModel):
    """The verbatim published claim under reproduction."""

    verbatim: str
    citation_key: str
    figure: str | None = None
    published_cohorts: dict[str, PublishedCohort] = Field(default_factory=dict)


class DeclaredDelta(_StrictModel):
    """One declared deviation from the original study (never a footnote)."""

    delta_class: DeltaClass
    arm: str
    description: str


class CrossCheckInstrument(_StrictModel):
    """A cross-check-only label instrument (never the cohort definition)."""

    instrument: str
    role: Literal["cross-check-only"]
    score_column: str
    thresholds: list[float] = Field(min_length=1)


class LabelInstrument(_StrictModel):
    """A published per-line label table as the cohort instrument (e.g. Chan xlsx).

    ``substitution`` must be declared honestly. ``instrument_type`` defaults to
    ``"msi-xlsx"`` so existing study YAMLs validate unchanged.
    """

    instrument_type: Literal["msi-xlsx"] = "msi-xlsx"
    name: str
    substitution: Literal["none"]  # a substituted instrument would need its own declaration
    key_column: str
    label_column: str
    msi_value: str
    mss_value: str
    excluded_values: list[str] = Field(min_length=1)
    upstream_validation: str
    cross_check: CrossCheckInstrument | None = None

    @property
    def group_labels(self) -> tuple[str, str]:
        """Display labels for the (positive, negative) cohorts."""
        return (self.msi_value, self.mss_value)


class HotspotLabelInstrument(_StrictModel):
    """Binary mutant/wild-type labels from one gene column of the hotspot matrix.

    Sources cohort labels from the pinned DepMap hotspot mutation matrix
    (``hotspot_mutations.parquet``): a NONZERO entry in ``gene_column`` labels
    the model mutant, a ZERO entry labels it wild-type, and models absent from
    the matrix (or carrying a missing entry) are EXCLUDED-MISSING with counts
    reported — never folded into wild-type.

    ``cohort_rule`` is forced to ``"lantern-defined"``: this instrument exists
    for claims whose paper published NO cohort filter, so the rule is a LANTERN
    decision. It must be declared prominently (``declaration``), recorded as a
    ``cohort_rule`` declared delta, and documented in an ADR — it is never a
    reproduction of a published choice.
    """

    instrument_type: Literal["hotspot-matrix"]
    name: str
    cohort_rule: Literal["lantern-defined"]
    declaration: str
    key_column: str
    gene_column: str
    hotspot_definition: str
    mutant_label: str
    wildtype_label: str
    cross_check: CrossCheckInstrument | None = None

    @property
    def group_labels(self) -> tuple[str, str]:
        """Display labels for the (mutant, wild-type) cohorts."""
        return (self.mutant_label, self.wildtype_label)


#: Union of supported label instruments. A plain (smart) union — both models
#: forbid extra fields and have disjoint required fields, so validation is
#: unambiguous and existing YAMLs without ``instrument_type`` keep loading.
AnyLabelInstrument = LabelInstrument | HotspotLabelInstrument


class DataTrack(_StrictModel):
    """ADR-0008 data-track declaration for the study.

    ``pinned-anchor`` marks a study anchored to a pinned release (version DOI,
    publisher checksums). ``unpinned-cross-check`` marks a Track 2 study
    anchored to an unpinnable source; its ``banner`` is rendered near the top
    of every report surface and must carry the UNPINNED CROSS-CHECK label —
    an unpinned study whose banner omits it is rejected at load time.
    """

    track: Literal["pinned-anchor", "unpinned-cross-check"]
    banner: str = Field(min_length=1)

    @model_validator(mode="after")
    def _check_banner(self) -> DataTrack:
        if self.track == "unpinned-cross-check" and "UNPINNED CROSS-CHECK" not in self.banner:
            raise ValueError(
                "data_track.banner must carry the literal label 'UNPINNED "
                "CROSS-CHECK' (ADR-0008 wording) for an unpinned-cross-check study"
            )
        return self


class CrossReleaseReference(_StrictModel):
    """Reference for the cross-release per-line concordance stage.

    Compares one arm's per-line gene scores against LANTERN's OWN processed
    import of another release (e.g. the pinned anchor's Parquet — deterministic
    and on disk), never against published values: an internal robustness
    metric with no halt gate. ``reference_parquet`` is relative to the data
    root.
    """

    reference_release: str
    reference_parquet: str
    key_column: str = "ModelID"
    arm: str
    genes: list[str] = Field(min_length=1)
    note: str


class ArmJoin(_StrictModel):
    """How arm score rows join to the label instrument (documented strategy)."""

    primary: str
    validation: str | None = None
    fallback: str | None = None


class ArmConfig(_StrictModel):
    """One reproduction arm: dataset binding plus join strategy.

    ``published_cohort_note`` explains the arm's expected difference between
    the final matrix-level cohort and the published cohort sizes — with the
    correct attribution per arm (e.g. a declared data-version delta vs mere
    matrix-level-versus-per-gene counting). It supports the placeholders
    ``{n_msi}``/``{n_mss}`` (final matrix-level cohort),
    ``{published_n_msi}``/``{published_n_mss}``, ``{claim_gene}``, and
    ``{claim_n_msi}``/``{claim_n_mss}`` (the claim gene's per-gene cohort
    after per-line missingness), filled by the pipeline at run time.
    """

    display_name: str
    adapter: str
    dataset_id: str
    score_units: str
    join: ArmJoin
    published_q_note: str | None = None
    published_cohort_note: str | None = None


class Guardrails(_StrictModel):
    """Pre-registered analysis guardrails — FROZEN before any statistics run."""

    min_models_per_arm: int = Field(ge=2)
    max_missing_fraction_per_arm: float = Field(ge=0.0, le=1.0)
    hit_q_threshold: float = Field(gt=0.0, lt=1.0)
    hit_min_abs_mean_difference: float = Field(ge=0.0)
    confidence_level: float = Field(gt=0.0, lt=1.0)
    ranking_note: str


class PermutationConfig(_StrictModel):
    """Label-permutation settings for the falsification battery."""

    n_iterations: int = Field(ge=1)
    lineage_preserving: bool = True


class RestrictedFamily(_StrictModel):
    """Pre-specified BH family for the lineage-restricted stage."""

    pan_cancer_top_n: int = Field(ge=1)
    always_include: list[str] = Field(min_length=1)


class RestrictedConfig(_StrictModel):
    """Lineage-restricted confirmation stage settings.

    ``per_lineage`` False (default) pools the configured lineages into one
    restricted cohort (study-0001 behavior). ``per_lineage`` True runs the
    pre-specified family separately WITHIN each configured lineage; a lineage
    whose cohort falls below the frozen ``min_models_per_arm`` floor is
    reported UNTESTABLE rather than the floor being relaxed.
    """

    lineages: list[str] = Field(min_length=1)
    family: RestrictedFamily
    per_lineage: bool = False


class FalsificationConfig(_StrictModel):
    """Falsification battery: run and report even when everything passes.

    ``expected_top_gene`` is the claim gene (figures, focus tables, battery).
    ``expect_rank1`` False marks studies whose paper does NOT claim the gene is
    the top selective dependency: the observed top genes are then REPORTED with
    no pass/fail. ``context_genes`` are reported factually with NO published
    expectation attached (``context_note`` must say exactly why).
    """

    expected_top_gene: str
    expect_rank1: bool = True
    negative_controls: list[str] = Field(default_factory=list)
    context_genes: list[str] = Field(default_factory=list)
    context_note: str | None = None
    permutations: PermutationConfig
    restricted: RestrictedConfig

    @model_validator(mode="after")
    def _check_context(self) -> FalsificationConfig:
        if self.context_genes and not self.context_note:
            raise ValueError(
                "context_genes requires context_note stating that no published "
                "expectation is attached (and why)"
            )
        return self


class LineageMapping(_StrictModel):
    """Concept -> actual lineage value mapping, read from the real metadata file."""

    source_column: str
    read_from: str
    values: dict[str, str] = Field(min_length=1)
    note: str


class ConcordanceCheck(_StrictModel):
    """Per-line concordance of one arm's gene scores vs a published column.

    ``halt_below_pearson`` marks a same-data-version validation: falling below
    it means OUR pipeline has a bug, and the run halts instead of reporting.
    """

    arm: str
    gene: str
    chan_column: str
    halt_below_pearson: float | None = None


class AnomalyCheck(_StrictModel):
    """A published-vs-instrument count consistency check to investigate and report."""

    check_id: str
    chan_column: str
    published_n_msi: int = Field(ge=1)
    published_n_mss: int = Field(ge=1)
    note: str


class VerdictTarget(_StrictModel):
    """One claim receiving a verdict, with MECHANICAL pre-declared criteria.

    The rule logic per ``kind`` is fixed in :mod:`lantern.reproduce.verdicts`;
    only the parameters live here. Assignment is never a judgment call at
    runtime.
    """

    target_id: str
    kind: VerdictKind
    description: str
    published: str
    #: ``internal-control`` marks a target that is LANTERN's own pre-registered
    #: control, not a published claim; its outcome uses the DIRECTION-*
    #: vocabulary and can never read as REPRODUCED-* (ADR-0012).
    target_class: TargetClass = "published-claim"
    arm: str | None = None
    gene: str | None = None
    lineage: str | None = None
    expected_rank: int | None = Field(default=None, ge=1)
    expected_direction: Direction | None = None
    min_pearson: float | None = Field(default=None, gt=0.0, le=1.0)
    max_mean_abs_diff: float | None = Field(default=None, ge=0.0)
    min_n: int | None = Field(default=None, ge=2)
    #: ``cross_release_concordance`` only: Pearson floor for the WEAK branch
    #: (below it the outcome FAILS); must not exceed ``min_pearson``.
    weak_min_pearson: float | None = Field(default=None, gt=0.0, le=1.0)
    #: ``effect_stability`` only: the reference mean difference from the pinned
    #: run (nonzero — the tolerance is relative to it).
    reference_mean_difference: float | None = None
    #: ``effect_stability`` only: relative tolerance around the reference value
    #: (0.5 = within +/-50%).
    tolerance_fraction: float | None = Field(default=None, gt=0.0)
    #: ``effect_stability`` only: worst primary rank still accepted by the WEAK
    #: branch (with matching direction).
    weak_max_rank: int | None = Field(default=None, ge=1)
    reason: str | None = None

    @model_validator(mode="after")
    def _check_kind_fields(self) -> VerdictTarget:
        def require(*fields: str) -> None:
            missing = [name for name in fields if getattr(self, name) is None]
            if missing:
                raise ValueError(
                    f"verdict target {self.target_id!r} (kind={self.kind}) "
                    f"requires fields: {missing}"
                )

        if self.kind in ("rank_primary", "rank_by_q"):
            require("arm", "gene", "expected_rank", "expected_direction")
        elif self.kind == "direction_hit":
            require("arm", "gene", "expected_direction")
        elif self.kind == "negative_control":
            require("arm", "gene")
        elif self.kind == "per_line_concordance":
            require("arm", "gene", "min_pearson", "max_mean_abs_diff", "min_n")
        elif self.kind == "cross_release_concordance":
            require("arm", "gene", "min_pearson", "weak_min_pearson", "min_n")
            assert self.min_pearson is not None and self.weak_min_pearson is not None
            if self.weak_min_pearson > self.min_pearson:
                raise ValueError(
                    f"verdict target {self.target_id!r}: weak_min_pearson "
                    f"({self.weak_min_pearson}) must not exceed min_pearson "
                    f"({self.min_pearson})"
                )
        elif self.kind == "effect_stability":
            require(
                "arm",
                "gene",
                "reference_mean_difference",
                "tolerance_fraction",
                "expected_rank",
                "weak_max_rank",
                "expected_direction",
            )
            if self.reference_mean_difference == 0.0:
                raise ValueError(
                    f"verdict target {self.target_id!r}: reference_mean_difference "
                    "must be nonzero (the tolerance is relative to it)"
                )
        elif self.kind == "restricted_direction":
            require("arm", "gene", "expected_direction")
        elif self.kind == "untestable":
            require("reason")
        if self.lineage is not None and self.kind != "restricted_direction":
            raise ValueError(
                f"verdict target {self.target_id!r}: lineage is only valid for "
                f"kind restricted_direction (got kind={self.kind})"
            )
        if self.target_class == "internal-control" and self.kind == "per_line_concordance":
            raise ValueError(
                f"verdict target {self.target_id!r}: per_line_concordance compares "
                "against published per-line values by definition and cannot be an "
                "internal-control target"
            )
        if self.kind in _INTERNAL_ONLY_KINDS and self.target_class != "internal-control":
            raise ValueError(
                f"verdict target {self.target_id!r}: kind {self.kind} compares "
                "LANTERN against LANTERN's own prior results, never a published "
                "claim, so it must be an internal-control target (ADR-0012)"
            )
        return self


class StudyConfig(_StrictModel):
    """A complete reproduction study contract, loaded from a YAML under ``studies/``."""

    schema_version: Literal[1]
    study_id: str
    slug: str
    title: str
    seed: int
    claim: ClaimBlock
    citations: dict[str, Citation] = Field(min_length=1)
    declared_deltas: list[DeclaredDelta] = Field(min_length=1)
    label_instrument: AnyLabelInstrument
    arms: dict[str, ArmConfig] = Field(min_length=1)
    guardrails: Guardrails
    falsification: FalsificationConfig
    lineage_mapping: LineageMapping
    #: ADR-0008 data-track declaration; an unpinned-cross-check study's banner
    #: is rendered near the top of every report surface. ``None`` keeps the
    #: pre-existing (pinned-anchor) rendering unchanged.
    data_track: DataTrack | None = None
    concordance: list[ConcordanceCheck] = Field(default_factory=list)
    #: Cross-release per-line concordance against LANTERN's OWN processed
    #: import of another release (internal robustness metric, no halt gate).
    cross_release: CrossReleaseReference | None = None
    anomaly_checks: list[AnomalyCheck] = Field(default_factory=list)
    verdict_targets: Annotated[list[VerdictTarget], Field(min_length=1)]
    #: Study-specific confounder note for the mandatory confounder table;
    #: ``None`` keeps the study-0001 MSI/lineage wording.
    covariate_note: str | None = None
    limitations: list[str] = Field(min_length=1)
    negative_untested: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def _cross_validate(self) -> StudyConfig:
        if self.claim.citation_key not in self.citations:
            raise ValueError(f"claim.citation_key {self.claim.citation_key!r} is not in citations")
        for arm_id in self.claim.published_cohorts:
            if arm_id not in self.arms:
                raise ValueError(f"published_cohorts references unknown arm {arm_id!r}")
        for delta in self.declared_deltas:
            if delta.arm not in self.arms and delta.arm not in _ARM_SCOPES:
                raise ValueError(
                    f"declared delta references unknown arm {delta.arm!r} "
                    f"(known: {sorted(self.arms)} plus {list(_ARM_SCOPES)})"
                )
        for check in self.concordance:
            if check.arm not in self.arms:
                raise ValueError(f"concordance check references unknown arm {check.arm!r}")
        concordance_keys = {(check.arm, check.gene) for check in self.concordance}
        if self.cross_release is not None and self.cross_release.arm not in self.arms:
            raise ValueError(f"cross_release references unknown arm {self.cross_release.arm!r}")
        cross_release_keys = (
            {(self.cross_release.arm, gene) for gene in self.cross_release.genes}
            if self.cross_release is not None
            else set()
        )
        target_ids = [target.target_id for target in self.verdict_targets]
        if len(set(target_ids)) != len(target_ids):
            raise ValueError(f"verdict target ids must be unique: {target_ids}")
        for target in self.verdict_targets:
            if target.arm is not None and target.arm not in self.arms:
                raise ValueError(
                    f"verdict target {target.target_id!r} references unknown arm {target.arm!r}"
                )
            if target.kind == "per_line_concordance" and (
                (target.arm, target.gene) not in concordance_keys
            ):
                raise ValueError(
                    f"verdict target {target.target_id!r} has no matching concordance "
                    f"check for arm={target.arm!r} gene={target.gene!r}"
                )
            if target.kind == "cross_release_concordance" and (
                (target.arm, target.gene) not in cross_release_keys
            ):
                raise ValueError(
                    f"verdict target {target.target_id!r} has no matching "
                    f"cross_release entry for arm={target.arm!r} gene={target.gene!r} "
                    "(declare the reference under the study's cross_release block)"
                )
        unmapped = set(self.falsification.restricted.lineages) - set(self.lineage_mapping.values)
        if unmapped:
            raise ValueError(
                f"restricted lineages missing from lineage_mapping.values: {sorted(unmapped)}"
            )
        if isinstance(self.label_instrument, HotspotLabelInstrument):
            non_depmap = sorted(
                arm_id for arm_id, arm in self.arms.items() if arm.adapter != "depmap"
            )
            if non_depmap:
                raise ValueError(
                    "hotspot-matrix label instrument requires every arm to use the "
                    f"depmap adapter (hotspot labels are keyed by ModelID); got "
                    f"non-depmap arms: {non_depmap}"
                )
            if self.concordance:
                raise ValueError(
                    "hotspot-matrix label instrument supports no per-line concordance "
                    "checks (they read published per-line columns of the xlsx label "
                    "table); declare the absence of published per-line values instead"
                )
            if self.anomaly_checks:
                raise ValueError(
                    "hotspot-matrix label instrument supports no anomaly checks (they "
                    "count non-missing values of xlsx label-table columns)"
                )
        per_lineage = self.falsification.restricted.per_lineage
        restricted_lineages = set(self.falsification.restricted.lineages)
        for target in self.verdict_targets:
            if target.kind != "restricted_direction":
                continue
            if per_lineage and target.lineage is None:
                raise ValueError(
                    f"verdict target {target.target_id!r}: restricted.per_lineage is "
                    "true, so every restricted_direction target must name its lineage"
                )
            if not per_lineage and target.lineage is not None:
                raise ValueError(
                    f"verdict target {target.target_id!r}: lineage requires "
                    "falsification.restricted.per_lineage: true"
                )
            if target.lineage is not None and target.lineage not in restricted_lineages:
                raise ValueError(
                    f"verdict target {target.target_id!r}: lineage {target.lineage!r} "
                    f"is not in falsification.restricted.lineages "
                    f"({sorted(restricted_lineages)})"
                )
        return self


def load_study(path: Path) -> StudyConfig:
    """Load and validate a study YAML; raise :class:`StudyConfigError` on failure."""
    if not path.is_file():
        raise StudyConfigError(f"study file not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise StudyConfigError(f"invalid YAML in {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise StudyConfigError(f"study file must contain a mapping: {path}")
    try:
        return StudyConfig.model_validate(raw)
    except ValueError as exc:
        raise StudyConfigError(f"invalid study config {path}: {exc}") from exc


def study_config_dict(study: StudyConfig) -> dict[str, Any]:
    """Return the study as a plain JSON-compatible dict (for the frozen run config)."""
    return study.model_dump(mode="json")
