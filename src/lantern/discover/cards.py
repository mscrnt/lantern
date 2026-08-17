"""Hypothesis cards: the only output Discovery Mode is allowed to produce.

A card is the CLAUDE.md research-result model (``cancer_type``, ``biomarker``,
``candidate_gene``, ``candidate_compound``, ``dependency_effect``,
``selectivity_score``, ``drug_sensitivity_score``, ``tumor_evidence``,
``literature_support``, ``literature_conflicts``, ``confidence``, ``status``,
``provenance``) plus the fields the Discovery Mode dossier proved
load-bearing: ``nominal_biomarker`` and ``mechanistic_determinant`` as
SEPARATE fields (so no card can assert the unqualified "biomarker implies
dependency" form), the ``evidence_tier`` of every literature record, and the
novelty flag with its scope.

Three rules are structural here, not editorial:

1. **Every layer is displayed, present or absent.** A layer is ``PRESENT``,
   ``ABSENT`` (measured, failed the frozen criterion) or ``NOT-MEASURED``
   (the assay never covered it). ``NOT-MEASURED`` is never reported as a
   negative result, and neither absent status ever counts toward the score.
2. **The score is a COUNT of INDEPENDENT layers.** ``evidence_layer_count`` is
   the number of ``PRESENT`` layers among :data:`COUNTED_LAYERS` — the three
   that are separate measurements. ``lineage_robustness`` compares two
   statistics on the same data and is displayed as a robustness annotation,
   never counted. The count is not a probability, not a composite, and
   ``confidence`` is a mechanical restatement of it — never an LLM confidence
   and never a percentage.
3. **Novelty is a scope, not a claim.** ``UNCHECKED-NOVEL`` means the
   candidate did not match the frozen dossier baseline; because v1 runs no
   literature search, it never means "novel". Every card carries
   ``novelty_check_scope`` verbatim.

``status`` is always ``"hypothesis"``. There is no verdict vocabulary in this
module, and a card is never a finding, a drug recommendation or a treatment.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final, Literal

if TYPE_CHECKING:
    from lantern.discover.config import DiscoveryConfig, NoveltyBaselineEntry

#: CRISPR loss-of-function dependency in the primary arm.
LAYER_CRISPR: Final = "crispr_dependency"
#: Independent RNAi corroboration of the same dependency.
LAYER_RNAI: Final = "rnai_dependency"
#: A PRISM compound annotated against the gene AND selectively active in the
#: biomarker-positive cohort. A drug LINK, never a drug recommendation.
LAYER_DRUG: Final = "drug_sensitivity_link"
#: The association survives the choice of lineage model: it is a hit under the
#: lineage-adjusted moderated scan AND under the naive unadjusted scan.
LAYER_LINEAGE: Final = "lineage_robustness"

#: The four pre-registered layers, in card display order.
EVIDENCE_LAYERS: Final = (LAYER_CRISPR, LAYER_RNAI, LAYER_DRUG, LAYER_LINEAGE)

#: The layers that count toward ``evidence_layer_count``: each is a SEPARATE
#: measurement — a different screen or a different assay — so a count over them
#: is a count of independent corroborations.
#:
#: :data:`LAYER_LINEAGE` is deliberately NOT among them. It compares two
#: statistics computed on the SAME data, cohort and arm, and the study's own
#: calibration argues the naive one is lineage-confounded; counting agreement
#: with a confounded statistic as equal to independent RNAi corroboration would
#: rank a robustness annotation as if it were evidence. It is displayed on
#: every card as a robustness ANNOTATION instead (ADR-0014).
COUNTED_LAYERS: Final = (LAYER_CRISPR, LAYER_RNAI, LAYER_DRUG)

#: The annotation layers: displayed on every card, never counted.
ANNOTATION_LAYERS: Final = (LAYER_LINEAGE,)

#: Adapter -> evidence layer. The assay determines the layer, so a study that
#: swaps in a different CRISPR or RNAi release keeps the same layer semantics.
ADAPTER_LAYER: Final = {"depmap": LAYER_CRISPR, "demeter2": LAYER_RNAI}

#: ``PRESENT`` counts toward the score; ``ABSENT`` means measured and failed;
#: ``NOT-MEASURED`` means the assay never covered it. Neither absent status is
#: ever reported as a null result.
LayerStatus = Literal["PRESENT", "ABSENT", "NOT-MEASURED"]

CARD_STATUS: Final = "hypothesis"

#: Recorded on every card in place of a scalar selectivity score.
SELECTIVITY_SCORE_NOTE: Final = (
    "LANTERN computes NO scalar selectivity score in Discovery Mode v1. A "
    "single number would hide which evidence layers produced it; the "
    "transparent substitute is evidence_layer_count (a count of the present "
    "INDEPENDENT layers, listed individually in "
    "evidence_layers_present_counted) together with the per-arm effect sizes "
    "and confidence intervals recorded in dependency_effect."
)

CONFIDENCE_BASIS: Final = (
    "Mechanical restatement of evidence_layer_count: the number of INDEPENDENT "
    "pre-registered evidence layers observed PRESENT out of three "
    "(crispr_dependency, rnai_dependency, drug_sensitivity_link), under "
    "criteria frozen in the study YAML before execution (ADR-0014). "
    "lineage_robustness is displayed on every card but is NOT counted: it "
    "compares two statistics computed on the same data, cohort and arm, so it "
    "is a robustness annotation rather than independent corroboration. Not a "
    "probability, not a calibrated score, and never an LLM confidence."
)

#: Attached verbatim to every UNCHECKED-NOVEL card.
UNCHECKED_NOVEL_NOTE: Final = (
    "UNCHECKED-NOVEL means NOT CHECKED, not novel: this candidate did not "
    "match the frozen dossier baseline, and Discovery Mode v1 runs no "
    "literature search. No novelty claim is made or implied."
)


@dataclass(frozen=True)
class EvidenceLayerResult:
    """One evidence layer's status with the reason it holds that status."""

    layer: str
    status: LayerStatus
    detail: str

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible representation."""
        return {"layer": self.layer, "status": self.status, "detail": self.detail}


@dataclass(frozen=True)
class HypothesisCard:
    """One computationally supported candidate that may warrant investigation.

    Never a finding, never a treatment claim. :meth:`as_dict` emits the
    CLAUDE.md research-result keys first, then the Discovery Mode extensions,
    so the JSON is readable against the documented model.
    """

    candidate_gene: str
    cancer_type: str
    biomarker: str
    nominal_biomarker: str
    mechanistic_determinant: str
    layers: tuple[EvidenceLayerResult, ...]
    dependency_effect: dict[str, Any]
    drug_sensitivity_score: dict[str, Any] | None
    novelty_flag: str
    novelty_check_scope: str
    novelty_note: str
    fdr_sensitivity: dict[str, Any] | None = None
    literature_support: list[dict[str, Any]] = field(default_factory=list)
    literature_conflicts: list[dict[str, Any]] = field(default_factory=list)
    negative_evidence: list[dict[str, Any]] = field(default_factory=list)
    tumor_evidence: list[dict[str, Any]] = field(default_factory=list)
    candidate_compound: str | None = None
    provenance: list[str] = field(default_factory=list)

    @property
    def evidence_layer_count(self) -> int:
        """Number of INDEPENDENT layers observed PRESENT (the ranking key).

        Counts :data:`COUNTED_LAYERS` only; ``lineage_robustness`` is an
        annotation and never contributes.
        """
        return sum(
            1
            for layer in self.layers
            if layer.status == "PRESENT" and layer.layer in COUNTED_LAYERS
        )

    @property
    def confidence(self) -> str:
        """Mechanical confidence label derived from the present-layer count."""
        return f"evidence-layers-{self.evidence_layer_count}-of-{len(COUNTED_LAYERS)}"

    @property
    def layers_present(self) -> list[str]:
        """Ids of the PRESENT layers, in display order (annotations included)."""
        return [layer.layer for layer in self.layers if layer.status == "PRESENT"]

    @property
    def layers_absent(self) -> list[str]:
        """Ids of the layers that are not PRESENT, in display order."""
        return [layer.layer for layer in self.layers if layer.status != "PRESENT"]

    @property
    def counted_layers_present(self) -> list[str]:
        """Ids of the PRESENT layers that the count is made of."""
        return [layer for layer in self.layers_present if layer in COUNTED_LAYERS]

    @property
    def annotations(self) -> list[dict[str, str]]:
        """Displayed-but-uncounted layers, with their status and reason."""
        return [layer.as_dict() for layer in self.layers if layer.layer in ANNOTATION_LAYERS]

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible card, CLAUDE.md model keys first."""
        return {
            "cancer_type": self.cancer_type,
            "biomarker": self.biomarker,
            "candidate_gene": self.candidate_gene,
            "candidate_compound": self.candidate_compound,
            "dependency_effect": self.dependency_effect,
            "selectivity_score": None,
            "selectivity_score_note": SELECTIVITY_SCORE_NOTE,
            "drug_sensitivity_score": self.drug_sensitivity_score,
            "tumor_evidence": list(self.tumor_evidence),
            "literature_support": list(self.literature_support),
            "literature_conflicts": list(self.literature_conflicts),
            "confidence": self.confidence,
            "confidence_basis": CONFIDENCE_BASIS,
            "status": CARD_STATUS,
            "provenance": list(self.provenance),
            # --- Discovery Mode extensions (dossier 0003 §5.5, §5.7) ---
            "nominal_biomarker": self.nominal_biomarker,
            "mechanistic_determinant": self.mechanistic_determinant,
            "evidence_layers": [layer.as_dict() for layer in self.layers],
            "evidence_layer_count": self.evidence_layer_count,
            "evidence_layers_counted": list(COUNTED_LAYERS),
            "evidence_layers_present": self.layers_present,
            "evidence_layers_present_counted": self.counted_layers_present,
            "evidence_layers_absent": self.layers_absent,
            "evidence_layer_annotations": self.annotations,
            "fdr_sensitivity": self.fdr_sensitivity,
            "negative_evidence": list(self.negative_evidence),
            "novelty_flag": self.novelty_flag,
            "novelty_check_scope": self.novelty_check_scope,
            "novelty_note": self.novelty_note,
        }


def citation_records(study: DiscoveryConfig, keys: list[str]) -> list[dict[str, Any]]:
    """Return the study's verified citation records for ``keys``, tier included.

    Records are emitted verbatim from the study contract — never summarized,
    never re-worded, never invented. A review/commentary record is emitted like
    any other but can satisfy no evidence layer by itself (CLAUDE.md policy);
    the layers in this module are computed from data, never from citations.
    """
    records: list[dict[str, Any]] = []
    for key in keys:
        citation = study.citations[key]
        records.append({"key": key, **citation.model_dump(mode="json")})
    return records


def build_card(
    *,
    study: DiscoveryConfig,
    gene: str,
    layers: list[EvidenceLayerResult],
    dependency_effect: dict[str, Any],
    drug_sensitivity_score: dict[str, Any] | None,
    baseline: NoveltyBaselineEntry | None,
    provenance: list[str],
    fdr_sensitivity: dict[str, Any] | None = None,
) -> HypothesisCard:
    """Assemble one hypothesis card from computed evidence and the study contract.

    ``baseline`` is the matched novelty-baseline entry (``KNOWN``) or ``None``
    (``UNCHECKED-NOVEL``). A KNOWN card carries the baseline's citations as
    ``literature_support``, its recorded conflicts as ``literature_conflicts``,
    and its negative-evidence records — all verbatim from the frozen contract.
    An UNCHECKED-NOVEL card carries none of those and says why.
    """
    if baseline is None:
        novelty_flag = "UNCHECKED-NOVEL"
        novelty_note = UNCHECKED_NOVEL_NOTE
        support: list[dict[str, Any]] = []
        conflicts: list[dict[str, Any]] = []
        negatives: list[dict[str, Any]] = []
    else:
        novelty_flag = "KNOWN"
        matched = f" (matched via alias {gene!r})" if gene != baseline.gene else ""
        novelty_note = (
            f"KNOWN: {baseline.gene} is on the frozen dossier baseline as a "
            f"{baseline.entry_class.replace('_', ' ')}{matched} and must not be "
            f"reported as a discovery. {baseline.note}"
        )
        support = citation_records(study, baseline.citation_keys)
        conflicts = [
            {"key": key, **study.literature_conflicts[key].model_dump(mode="json")}
            for key in baseline.conflict_keys
        ]
        negatives = [
            {"key": key, **study.negative_evidence[key].model_dump(mode="json")}
            for key in baseline.negative_evidence_keys
        ]
    return HypothesisCard(
        candidate_gene=gene,
        cancer_type=(
            f"{study.biomarker.name} cancers (pan-cancer cell-line panel; "
            "no tumour or clinical cohort is analysed)"
        ),
        biomarker=study.biomarker.name,
        nominal_biomarker=study.biomarker.nominal_biomarker,
        mechanistic_determinant=study.biomarker.mechanistic_determinant,
        layers=tuple(layers),
        dependency_effect=dependency_effect,
        drug_sensitivity_score=drug_sensitivity_score,
        fdr_sensitivity=fdr_sensitivity,
        novelty_flag=novelty_flag,
        novelty_check_scope=study.novelty_baseline.scope,
        novelty_note=novelty_note,
        literature_support=support,
        literature_conflicts=conflicts,
        negative_evidence=negatives,
        tumor_evidence=[],
        candidate_compound=None,
        provenance=list(provenance),
    )


def rank_cards(cards: list[HypothesisCard], primary_arm: str) -> list[HypothesisCard]:
    """Sort cards by the frozen ranking rule (never by a composite score).

    Keys, in order: present-layer COUNT descending, absolute primary-arm
    coefficient descending, primary-arm BH q ascending, gene symbol ascending.
    Missing numeric values sort last rather than being imputed.
    """

    def key(card: HypothesisCard) -> tuple[int, float, float, str]:
        arm = card.dependency_effect.get("arms", {}).get(primary_arm, {})
        coefficient = arm.get("coefficient")
        q_value = arm.get("q_bh")
        abs_effect = abs(float(coefficient)) if isinstance(coefficient, int | float) else -1.0
        q_sort = float(q_value) if isinstance(q_value, int | float) else 2.0
        return (-card.evidence_layer_count, -abs_effect, q_sort, card.candidate_gene)

    return sorted(cards, key=key)
