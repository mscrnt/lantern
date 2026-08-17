"""Study configuration schema for Discovery Mode studies.

A discovery study YAML under ``studies/`` is the version-controlled contract
of one hypothesis-generation run: the biomarker and its label instrument, the
per-arm dataset bindings, the moderated-scan settings, the FROZEN guardrails
and effect floors, the seeded permutation calibration, the cross-arm candidate
criteria, the PRISM drug-mapping rules, and the verbatim novelty baseline the
scan must not "discover". The pipeline resolves the study at run time and
freezes the resolved copy into the run's immutable ``config.yaml``.

Discovery Mode has NO verdicts. A reproduction study judges a published claim
against a fixed vocabulary; a discovery study emits hypothesis cards that show
which evidence layers are present and which are absent. Nothing in this module
defines, imports or re-exports a verdict.

Two integrity rules are enforced at load time rather than left to reviewers:

1. ``novelty_baseline.scope`` must be exactly :data:`NOVELTY_SCOPE`. v1 runs no
   literature search, so every card must carry that scope string and a
   non-matching candidate is ``UNCHECKED-NOVEL`` — which means "not checked",
   never "novel".
2. Every effect floor carries a mandatory ``effect_floor_rationale``. A
   threshold without a recorded derivation is a threshold that can be quietly
   tuned.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, Final, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from lantern.reproduce.config import Citation

#: The evidence tier of one literature record (dossier 0003 §5.7). The two
#: separations this enum exists for: a registered trial is NOT a clinical
#: result, and a preprint is NOT peer-reviewed. ``review_commentary`` can never
#: satisfy an evidence layer on its own (CLAUDE.md policy).
EvidenceTier = Literal[
    "cell_culture",
    "animal",
    "human_observational",
    "clinical_trial_result",
    "trial_registry_record",
    "review_commentary",
    "preprint",
]

#: The BINDING novelty-check scope string for v1. Every hypothesis card carries
#: it verbatim; a study declaring anything else is rejected at load time.
NOVELTY_SCOPE: Final = "dossier-baseline-only (full literature agent pending)"

#: Novelty flag vocabulary. ``KNOWN`` means the candidate matched the frozen
#: dossier baseline (citation attached). ``UNCHECKED-NOVEL`` means it did not
#: match — which is NOT a novelty claim, because no literature search was run.
NoveltyFlag = Literal["KNOWN", "UNCHECKED-NOVEL"]

#: What a baseline entry is: a published MSI-selective dependency, or a
#: published modifier of one (the dossier's "do not nominate as novel" list).
BaselineEntryClass = Literal["published_dependency", "published_modifier"]

ArmRole = Literal["primary", "support"]
Direction = Literal["negative", "positive"]

_MIN_GROUP_FLOOR = 3


class DiscoveryConfigError(ValueError):
    """A discovery study YAML is missing, malformed, or fails cross-field validation."""


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TieredCitation(Citation):
    """A verified citation carrying its dossier §5.7 evidence tier.

    Extends the reproduction-study :class:`~lantern.reproduce.config.Citation`
    (same verbatim text, ids and ``verified_at_url`` discipline) with the one
    field a hypothesis card additionally needs: what KIND of evidence the
    record is.
    """

    evidence_tier: EvidenceTier


class BiomarkerConfig(_StrictModel):
    """The biomarker under scan and the label instrument that operationalizes it.

    ``nominal_biomarker`` and ``mechanistic_determinant`` are separate FIELDS,
    not prose, so that no card can assert the unqualified "biomarker X implies
    dependency on gene Y" when the literature attributes the dependency to a
    determinant the study does not measure (dossier §5.5).
    ``substitution_declaration`` is rendered in the claim section of the
    report, never a footnote (CLAUDE.md "Instrument Substitutions").
    """

    name: str
    nominal_biomarker: str
    mechanistic_determinant: str
    instrument_type: Literal["msilabels-ghandi"]
    instrument_name: str
    key_column: str
    id_column: str
    label_column: str
    positive_value: str
    negative_value: str
    excluded_values: list[str] = Field(min_length=1)
    positive_label: str
    negative_label: str
    substitution_declaration: str = Field(min_length=1)
    citation_key: str

    @property
    def group_labels(self) -> tuple[str, str]:
        """Display labels for the (positive, negative) cohorts."""
        return (self.positive_label, self.negative_label)


class DiscoveryArm(_StrictModel):
    """One scanned arm: dataset binding plus its role in the candidate rule."""

    display_name: str
    adapter: Literal["depmap", "demeter2"]
    dataset_id: str
    score_units: str
    role: ArmRole
    direction_note: str


class ScanConfig(_StrictModel):
    """Moderated-scan settings (ADR-0013) plus the naive side-by-side comparison."""

    lineage_covariate: bool
    lineage_column: str
    lineage_source: str
    unknown_lineage_value: str = "unknown"
    confidence_level: float = Field(gt=0.0, lt=1.0)
    naive_comparison: bool
    family_definition: str

    @model_validator(mode="after")
    def _require_lineage_covariate(self) -> ScanConfig:
        if not self.lineage_covariate:
            raise ValueError(
                "scan.lineage_covariate must be true: ADR-0013 makes lineage a "
                "mandatory covariate for Discovery Mode, and study 0001 measured "
                "a ~10x hotter permutation null without it"
            )
        return self


class DependencyGuardrails(_StrictModel):
    """FROZEN coverage and hit thresholds for the dependency arms."""

    min_models_per_arm: int = Field(ge=_MIN_GROUP_FLOOR)
    max_missing_fraction_per_arm: float = Field(ge=0.0, le=1.0)
    q_threshold: float = Field(gt=0.0, lt=1.0)
    min_abs_effect: float = Field(gt=0.0)
    effect_floor_rationale: str = Field(min_length=1)

    @property
    def min_per_cohort_arm(self) -> int:
        """Coverage floor, under the name shared with every guardrail block."""
        return self.min_models_per_arm

    @property
    def min_abs_effect_floor(self) -> float:
        """Absolute effect floor, under the name shared with every guardrail block."""
        return self.min_abs_effect


class PrismGuardrails(_StrictModel):
    """FROZEN coverage and hit thresholds for the PRISM AUC sensitivity scan."""

    min_lines_per_arm: int = Field(ge=_MIN_GROUP_FLOOR)
    max_missing_fraction_per_arm: float = Field(ge=0.0, le=1.0)
    q_threshold: float = Field(gt=0.0, lt=1.0)
    min_abs_auc_difference: float = Field(gt=0.0)
    effect_floor_rationale: str = Field(min_length=1)

    @property
    def min_per_cohort_arm(self) -> int:
        """Coverage floor, under the name shared with every guardrail block."""
        return self.min_lines_per_arm

    @property
    def min_abs_effect_floor(self) -> float:
        """Absolute effect floor, under the name shared with every guardrail block."""
        return self.min_abs_auc_difference


class Guardrails(_StrictModel):
    """All frozen guardrails of the study, by stage."""

    dependency: DependencyGuardrails
    prism: PrismGuardrails


class PermutationConfig(_StrictModel):
    """Seeded permutation calibration settings.

    The naive null runs on each arm's full pre-registered family; the moderated
    null reruns the whole lmFit/eBayes fit per shuffle and therefore runs on a
    seeded random subsample of that same family, with the observed hit count
    recomputed on the identical subsample. Both the iteration count and the
    subsample size are frozen here.
    """

    n_iterations: int = Field(ge=1)
    lineage_preserving: bool
    moderated_calibration_family_size: int = Field(ge=10)
    moderated_calibration_note: str = Field(min_length=1)


class CandidateCriteria(_StrictModel):
    """FROZEN cross-arm candidate rule.

    A candidate is a hit in ``primary_arm`` under the moderated model with the
    declared ``direction``. Support arms corroborate but are not FDR-gated (see
    ``support_rule``); when ``require_support_where_measured`` is set, a gene
    that IS measured in a support arm and fails the rule is disqualified and
    reported as negative evidence, while a gene that is NOT measured there
    keeps candidacy with that layer marked ``NOT-MEASURED``.
    """

    primary_arm: str
    direction: Direction
    support_arms: list[str] = Field(default_factory=list)
    require_support_where_measured: bool
    support_max_p: float = Field(gt=0.0, lt=1.0)
    support_min_abs_effect: float = Field(ge=0.0)
    support_rule: str = Field(min_length=1)


class RankingConfig(_StrictModel):
    """FROZEN ranking rule for the candidate cards."""

    max_cards: int = Field(ge=1)
    keys: str = Field(min_length=1)
    note: str = Field(min_length=1)


class PrismConfig(_StrictModel):
    """PRISM sensitivity-scan and target-mapping settings, frozen before execution.

    ``statistic_declaration`` is mandatory: the dossier §3.5 design named a
    rank-based statistic with Cliff's delta, so a study fitting anything else
    must declare the substitution and its rationale in the contract rather than
    leave a reader to discover it from the code (CLAUDE.md "Instrument
    Substitutions", applied to the statistic).
    """

    enabled: bool
    dataset_id: str
    endpoint: Literal["auc"]
    screen_ids: list[str] = Field(min_length=1)
    screen_rationale: str = Field(min_length=1)
    compound_key: Literal["broad_core_id"]
    compound_identity_note: str = Field(min_length=1)
    target_mapping_rule: str = Field(min_length=1)
    moa_aggregation: Literal["report_only"]
    moa_note: str = Field(min_length=1)
    statistic_declaration: str = Field(min_length=1)


class RegressionGate(_StrictModel):
    """The pre-candidate regression gate: an anchor result that must still hold.

    Dossier 0003 §2.1 and ADR-0013 decision 10: the reproduced anchor
    dependency must remain the top biomarker dependency in every declared arm
    under the lineage-adjusted model BEFORE any candidate is reported. Evaluated
    and recorded on every run; with ``halt_on_failure`` the run stops rather
    than publishing candidates behind a broken anchor.
    """

    gene: str
    arms: list[str] = Field(min_length=1)
    direction: Direction
    max_rank: int = Field(ge=1)
    halt_on_failure: bool
    rationale: str = Field(min_length=1)


class NoveltyBaselineEntry(_StrictModel):
    """One gene the scan must not report as novel, with its citations.

    ``aliases`` are matched with the same exact-symbol rule as ``gene`` so an
    entry recorded under one symbol still flags a candidate reported under the
    other (e.g. ``TTC37``/``SKIC3``).
    """

    gene: str
    aliases: list[str] = Field(default_factory=list)
    entry_class: BaselineEntryClass
    note: str = Field(min_length=1)
    citation_keys: list[str] = Field(min_length=1)
    conflict_keys: list[str] = Field(default_factory=list)
    negative_evidence_keys: list[str] = Field(default_factory=list)

    @property
    def symbols(self) -> tuple[str, ...]:
        """The gene symbol plus every alias, all matched exactly."""
        return (self.gene, *self.aliases)


class NoveltyBaseline(_StrictModel):
    """The frozen baseline plus the binding declaration of its scope."""

    scope: str
    scope_declaration: str = Field(min_length=1)
    entries: list[NoveltyBaselineEntry] = Field(min_length=1)

    @model_validator(mode="after")
    def _check_scope(self) -> NoveltyBaseline:
        if self.scope != NOVELTY_SCOPE:
            raise ValueError(
                f"novelty_baseline.scope must be exactly {NOVELTY_SCOPE!r} "
                f"(got {self.scope!r}): v1 runs no literature search, so every "
                "card must carry that scope verbatim"
            )
        return self

    def match(self, symbol: str) -> NoveltyBaselineEntry | None:
        """Return the baseline entry matching ``symbol`` exactly, or ``None``."""
        for entry in self.entries:
            if symbol in entry.symbols:
                return entry
        return None


class LiteratureConflict(_StrictModel):
    """A recorded disagreement between sources. LANTERN records; it never resolves."""

    description: str = Field(min_length=1)
    citation_keys: list[str] = Field(min_length=1)


class NegativeEvidence(_StrictModel):
    """One first-class negative-evidence record carried onto the cards that cite it."""

    description: str = Field(min_length=1)
    evidence_tier: EvidenceTier
    citation_keys: list[str] = Field(default_factory=list)
    registry_ids: list[str] = Field(default_factory=list)
    source: str = Field(min_length=1)

    @model_validator(mode="after")
    def _check_registry_tier(self) -> NegativeEvidence:
        if self.registry_ids and self.evidence_tier == "clinical_trial_result":
            raise ValueError(
                "a registry record is not a clinical result: use evidence_tier "
                "'trial_registry_record' for entries carrying registry_ids "
                "unless a published result is actually cited"
            )
        return self


class DiscoveryConfig(_StrictModel):
    """A complete Discovery Mode study contract, loaded from a YAML under ``studies/``."""

    schema_version: Literal[1]
    study_id: str
    slug: str
    title: str
    seed: int
    question: str = Field(min_length=1)
    biomarker: BiomarkerConfig
    arms: dict[str, DiscoveryArm] = Field(min_length=1)
    scan: ScanConfig
    guardrails: Guardrails
    permutation: PermutationConfig
    candidate_criteria: CandidateCriteria
    regression_gate: RegressionGate
    ranking: RankingConfig
    prism: PrismConfig
    novelty_baseline: NoveltyBaseline
    citations: dict[str, TieredCitation] = Field(min_length=1)
    literature_conflicts: dict[str, LiteratureConflict] = Field(default_factory=dict)
    negative_evidence: dict[str, NegativeEvidence] = Field(default_factory=dict)
    pre_declared_absent_evidence: Annotated[list[str], Field(min_length=1)]
    limitations: Annotated[list[str], Field(min_length=1)]

    @property
    def primary_arm(self) -> str:
        """The arm whose hits define candidacy."""
        return self.candidate_criteria.primary_arm

    @model_validator(mode="after")
    def _cross_validate(self) -> DiscoveryConfig:
        primary_arms = sorted(arm_id for arm_id, arm in self.arms.items() if arm.role == "primary")
        if len(primary_arms) != 1:
            raise ValueError(f"exactly one arm must have role 'primary'; got {primary_arms}")
        if self.candidate_criteria.primary_arm != primary_arms[0]:
            raise ValueError(
                f"candidate_criteria.primary_arm {self.candidate_criteria.primary_arm!r} "
                f"is not the arm declared role 'primary' ({primary_arms[0]!r})"
            )
        unknown_support = sorted(set(self.candidate_criteria.support_arms) - set(self.arms))
        if unknown_support:
            raise ValueError(
                f"candidate_criteria.support_arms reference unknown arms: {unknown_support}"
            )
        if self.candidate_criteria.primary_arm in self.candidate_criteria.support_arms:
            raise ValueError("the primary arm cannot also be one of its own support arms")
        support_roles = sorted(
            arm_id
            for arm_id in self.candidate_criteria.support_arms
            if self.arms[arm_id].role != "support"
        )
        if support_roles:
            raise ValueError(f"support arms must declare role 'support': {support_roles}")
        unknown_gate_arms = sorted(set(self.regression_gate.arms) - set(self.arms))
        if unknown_gate_arms:
            raise ValueError(f"regression_gate.arms reference unknown arms: {unknown_gate_arms}")
        if self.biomarker.citation_key not in self.citations:
            raise ValueError(
                f"biomarker.citation_key {self.biomarker.citation_key!r} is not in citations"
            )
        overlap = {self.biomarker.positive_value, self.biomarker.negative_value} & set(
            self.biomarker.excluded_values
        )
        if overlap:
            raise ValueError(
                f"biomarker excluded_values overlap the cohort values: {sorted(overlap)}"
            )
        for key, conflict in self.literature_conflicts.items():
            missing = sorted(set(conflict.citation_keys) - set(self.citations))
            if missing:
                raise ValueError(
                    f"literature conflict {key!r} references unknown citations: {missing}"
                )
        for key, negative in self.negative_evidence.items():
            missing = sorted(set(negative.citation_keys) - set(self.citations))
            if missing:
                raise ValueError(
                    f"negative evidence {key!r} references unknown citations: {missing}"
                )
        seen_symbols: dict[str, str] = {}
        for entry in self.novelty_baseline.entries:
            missing = sorted(set(entry.citation_keys) - set(self.citations))
            if missing:
                raise ValueError(
                    f"novelty baseline entry {entry.gene!r} references unknown citations: {missing}"
                )
            unknown_conflicts = sorted(set(entry.conflict_keys) - set(self.literature_conflicts))
            if unknown_conflicts:
                raise ValueError(
                    f"novelty baseline entry {entry.gene!r} references unknown "
                    f"literature_conflicts: {unknown_conflicts}"
                )
            unknown_negative = sorted(
                set(entry.negative_evidence_keys) - set(self.negative_evidence)
            )
            if unknown_negative:
                raise ValueError(
                    f"novelty baseline entry {entry.gene!r} references unknown "
                    f"negative_evidence: {unknown_negative}"
                )
            for symbol in entry.symbols:
                if symbol in seen_symbols:
                    raise ValueError(
                        f"novelty baseline symbol {symbol!r} appears twice "
                        f"({seen_symbols[symbol]!r} and {entry.gene!r}); the match must "
                        "be unambiguous"
                    )
                seen_symbols[symbol] = entry.gene
        return self


def load_discovery_study(path: Path) -> DiscoveryConfig:
    """Load and validate a discovery study YAML; raise :class:`DiscoveryConfigError`."""
    if not path.is_file():
        raise DiscoveryConfigError(f"discovery study file not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise DiscoveryConfigError(f"invalid YAML in {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise DiscoveryConfigError(f"discovery study file must contain a mapping: {path}")
    try:
        return DiscoveryConfig.model_validate(raw)
    except ValueError as exc:
        raise DiscoveryConfigError(f"invalid discovery study config {path}: {exc}") from exc


def discovery_config_dict(study: DiscoveryConfig) -> dict[str, Any]:
    """Return the study as a plain JSON-compatible dict (for the frozen run config)."""
    return study.model_dump(mode="json")
