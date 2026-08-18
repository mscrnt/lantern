"""The M-L6 gate: the recall measurement, FROZEN before it was run.

Dossier 0006 §4.5 states the M-L6 acceptance condition in five words —
**"If it adds nothing, it does not ship."** That is only meaningful if the
measurement and the pass mark are fixed *before* the numbers exist, so this
module is written and its sha256 recorded first, and the measurement is run
against it afterwards. :func:`gate_sha256` is what the research record cites.

--------------------------------------------------------------------------
GROUND TRUTH
--------------------------------------------------------------------------
The relevance ground truth is the **M-L3 seeded WRN-program card set**: 18
human-curated evidence cards over corpus release ``2026-08-17-2``, each naming
the genes it is literature *about* (``SeedCardSpec.genes``). Flattening those
gives **(gene, source_id) pairs that a competent recall channel searching for
that gene ought to return** — they were selected by a human as the literature of
this program, before any embedding model existed, and every one of them is
present in the searched snapshot.

* **Query set Q** = the distinct genes appearing in the seed specs.
* **A hit** = the channel's retrieval set for gene *g* contains source *s*, for a
  ground-truth pair *(g, s)*. Retrieval set, not attached-card set: the card
  budget (6 per candidate) is a reporting cap, not a property of the channel.
* **Recall** = ``|retrieved ∩ GT| / |GT|``, pooled over all pairs. Per-gene
  recall is also reported, but the gate is decided on the pooled figure.
* **GT-precision-proxy** = ``|retrieved ∩ GT| / |retrieved|`` pooled over Q. This
  is a **LOWER BOUND on precision, not precision**: the ground truth is not an
  exhaustive relevance judgement of the 3,277-record corpus, so a retrieved
  record outside GT may be perfectly relevant. It is used ONLY to compare
  channels against each other on identical data, never as an absolute quality
  number.

--------------------------------------------------------------------------
WHAT THIS GROUND TRUTH IS NOT (stated here, and repeated in the report)
--------------------------------------------------------------------------
1. **It is small.** Tens of pairs, not thousands. A single pair moves pooled
   recall by percentage points, and no confidence interval quoted from it is
   narrow.
2. **It is partly self-referential.** The seed set was curated from the same
   WRN-program literature the lexical channel was designed around, and the
   secondary layer (:data:`GT_LAYER_B`) is literally the lexical channel's own
   output. The measurement can show that the dense channel finds things the
   lexical one misses; it CANNOT establish either channel's absolute recall
   against the literature, because nothing here samples what both channels miss.
3. **It is gene-imbalanced.** WRN dominates. Pooled recall is therefore weighted
   toward one gene's literature, which is why per-gene recall is reported beside
   it rather than instead of it.
4. **It measures retrieval, not evidence.** A retrieved record is a bibliographic
   fact. Nothing in this module judges whether a paper supports or contradicts a
   candidate; that is the review stage (M-L5), and it does not run here.

--------------------------------------------------------------------------
PRE-REGISTERED SHIP CRITERION
--------------------------------------------------------------------------
All four conditions must hold for the channel to ship ENABLED. Any failure means
the code stays behind a default-off flag and the negative result is published.
See :data:`GATE_CRITERIA` for the frozen numbers.

* **G1 — recall delta (the point of the milestone).** Of the ground-truth pairs
  the lexical channel MISSES, the semantic channel must retrieve at least
  ``min_missed_recovery`` of them. If the lexical channel misses nothing, G1
  fails by construction: a channel with nothing to add does not ship.
* **G2 — no recall regression.** Union recall must be ≥ lexical recall.
* **G3 — precision cost bound.** The union's GT-precision-proxy must be at least
  ``min_precision_ratio`` x the lexical channel's, so recall is not bought by
  flooding every candidate with loosely related records.
* **G4 — negative-control stability.** Across the 11 candidates that the M-L4
  lexical check resolved ``NOVELTY-CHECKED-NEGATIVE``, enabling the channel may
  turn at most ``max_new_inconclusive`` of them into ``NOVELTY-CHECK-FAILED``
  (retrieved but no bindable quote). Converting a decided negative into an
  undecided outcome is a cost, not a find; genuinely finding literature for one
  of them (a quote-bound ``KNOWN-LITERATURE``) is the desired outcome and is NOT
  penalised by G4.

The reranker is a **separate, separately measured stage**: it is pinned only if
it improves GT-precision-proxy without losing ground-truth recall relative to the
embedder alone. A reranker that fails that is recorded and left off.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

__all__ = [
    "GATE_CRITERIA",
    "GATE_DEFINITION",
    "GATE_LIMITATIONS",
    "GATE_VERSION",
    "GT_LAYER_B",
    "ChannelMeasurement",
    "GateCriteria",
    "GateReport",
    "GroundTruth",
    "channel_measurement",
    "decide_gate",
    "gate_sha256",
    "ground_truth_from_seed_specs",
]

GATE_VERSION: Final = "ml6-recall-gate-v1"

GATE_DEFINITION: Final = (
    "M-L6 semantic-channel recall gate, version ml6-recall-gate-v1. GROUND TRUTH: "
    "the (gene, source_id) pairs obtained by flattening the 18 curated M-L3 seed "
    "card specs of corpus release 2026-08-17-2 over their declared genes. QUERY "
    "SET: the distinct genes in those pairs. HIT: a channel's retrieval set for a "
    "gene contains the ground-truth source for that gene. RECALL: pooled "
    "|retrieved AND GT| / |GT| over all pairs, computed on retrieval sets before "
    "any card budget is applied. GT-PRECISION-PROXY: pooled |retrieved AND GT| / "
    "|retrieved|, a LOWER BOUND on precision used only to compare channels on "
    "identical data. CHANNELS MEASURED: lexical (as shipped in M-L4), semantic "
    "(dense embedding, with and without reranker), and their union. This "
    "definition and the criteria below were frozen and hashed BEFORE any channel "
    "was measured."
)

GATE_LIMITATIONS: Final[tuple[str, ...]] = (
    "The ground truth is SMALL (tens of pairs): one pair moves pooled recall by "
    "percentage points, and nothing here supports a narrow confidence interval.",
    "The ground truth is PARTLY SELF-REFERENTIAL: the seed set was curated from "
    "the same WRN-program literature the lexical channel was built around, and "
    "the secondary layer is the lexical channel's own retrieved output. This can "
    "show that one channel finds what the other misses; it cannot establish "
    "either channel's absolute recall against the literature.",
    "It is GENE-IMBALANCED: WRN contributes far more pairs than any other gene, "
    "so pooled recall is weighted toward one gene's literature. Per-gene recall "
    "is reported alongside it.",
    "It measures RETRIEVAL, not evidence: no stance is judged, no evidence layer "
    "is added, and a retrieved record is a bibliographic fact only.",
    "Nothing samples what BOTH channels miss, so the union's recall is a recall "
    "over a curated set, never over the literature.",
)

#: The secondary ground-truth layer, used as a DIAGNOSTIC and never in the gate
#: arithmetic: the lexical channel's own retrieval sets are known-retrievable, so
#: the fraction of them the dense channel also returns says whether the dense arm
#: subsumes or merely complements the lexical one.
GT_LAYER_B: Final = (
    "LAYER B (diagnostic only, not part of any gate condition): the lexical "
    "channel's own retrieved source set per gene. These records are "
    "known-retrievable by construction, so semantic coverage of them measures "
    "overlap, not correctness."
)


@dataclass(frozen=True)
class GateCriteria:
    """The pass marks. Frozen before measurement; changing them is a new gate."""

    #: G1: fraction of the lexically-missed GT pairs the dense channel must find.
    min_missed_recovery: float = 0.30
    #: G2: union recall must be at least this multiple of lexical recall.
    min_union_recall_ratio: float = 1.0
    #: G3: union GT-precision-proxy must be at least this multiple of lexical's.
    min_precision_ratio: float = 0.50
    #: G4: how many of the 11 M-L4 negatives may become inconclusive.
    max_new_inconclusive: int = 3
    #: The M-L4 lexical baseline this gate is measured against (study 0007).
    baseline_negative_candidates: int = 11

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible criteria."""
        return {
            "G1_min_missed_recovery": self.min_missed_recovery,
            "G2_min_union_recall_ratio": self.min_union_recall_ratio,
            "G3_min_precision_ratio": self.min_precision_ratio,
            "G4_max_new_inconclusive": self.max_new_inconclusive,
            "baseline_negative_candidates": self.baseline_negative_candidates,
        }


GATE_CRITERIA: Final = GateCriteria()


def gate_sha256() -> str:
    """Hash of the frozen definition + criteria, cited by the research record.

    If either changes, this hash changes, and a report quoting the old hash is
    visibly measuring a different gate.
    """
    payload = json.dumps(
        {
            "version": GATE_VERSION,
            "definition": GATE_DEFINITION,
            "limitations": list(GATE_LIMITATIONS),
            "layer_b": GT_LAYER_B,
            "criteria": GATE_CRITERIA.as_dict(),
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class GroundTruth:
    """The frozen (gene, source_id) relevance pairs and their query set."""

    pairs: tuple[tuple[str, str], ...]
    corpus_release: str
    seed_set_version: str

    @property
    def genes(self) -> tuple[str, ...]:
        """The query set, sorted."""
        return tuple(sorted({gene for gene, _source in self.pairs}))

    def for_gene(self, gene: str) -> frozenset[str]:
        """Ground-truth source ids for one gene."""
        return frozenset(source for candidate, source in self.pairs if candidate == gene)

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible ground truth."""
        return {
            "corpus_release": self.corpus_release,
            "seed_set_version": self.seed_set_version,
            "n_pairs": len(self.pairs),
            "n_genes": len(self.genes),
            "genes": list(self.genes),
            "pairs": [list(pair) for pair in self.pairs],
        }


def ground_truth_from_seed_specs(
    specs: Iterable[Any], *, corpus_release: str, seed_set_version: str
) -> GroundTruth:
    """Flatten seed card specs into (gene, source_id) relevance pairs.

    Accepts anything with ``genes`` and ``source_id`` attributes (the real
    :class:`~lantern.literature.seed.SeedCardSpec`) or the equivalent mapping, so
    the gate can be exercised offline against a fixture.
    """
    pairs: set[tuple[str, str]] = set()
    for spec in specs:
        if isinstance(spec, dict):
            genes = spec["genes"]
            source_id = spec["source_id"]
        else:
            genes = spec.genes
            source_id = spec.source_id
        for gene in genes:
            pairs.add((str(gene).strip().upper(), str(source_id)))
    return GroundTruth(
        pairs=tuple(sorted(pairs)),
        corpus_release=corpus_release,
        seed_set_version=seed_set_version,
    )


@dataclass(frozen=True)
class ChannelMeasurement:
    """One channel's measured performance on the frozen ground truth."""

    name: str
    retrieved_pairs: int
    gt_pairs: int
    hits: int
    per_gene_recall: dict[str, tuple[int, int]] = field(default_factory=dict)
    missed_pairs: tuple[tuple[str, str], ...] = ()
    notes: str = ""

    @property
    def recall(self) -> float:
        """Pooled recall over the ground-truth pairs."""
        return (self.hits / self.gt_pairs) if self.gt_pairs else 0.0

    @property
    def gt_precision_proxy(self) -> float:
        """Pooled lower bound on precision (see the module docstring)."""
        return (self.hits / self.retrieved_pairs) if self.retrieved_pairs else 0.0

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible measurement."""
        return {
            "channel": self.name,
            "gt_pairs": self.gt_pairs,
            "hits": self.hits,
            "recall": round(self.recall, 4),
            "retrieved_pairs": self.retrieved_pairs,
            "gt_precision_proxy": round(self.gt_precision_proxy, 4),
            "gt_precision_proxy_note": (
                "LOWER BOUND ONLY: the ground truth is not an exhaustive relevance "
                "judgement of the corpus, so a retrieved record outside it may still "
                "be relevant. Comparable across channels, meaningless in isolation."
            ),
            "per_gene_recall": {
                gene: {"hits": hits, "gt": total}
                for gene, (hits, total) in sorted(self.per_gene_recall.items())
            },
            "missed_pairs": [list(pair) for pair in self.missed_pairs],
            "notes": self.notes,
        }


def channel_measurement(
    name: str,
    retrieved: Mapping[str, Sequence[str]],
    ground_truth: GroundTruth,
    *,
    notes: str = "",
) -> ChannelMeasurement:
    """Score one channel's per-gene retrieval sets against the ground truth."""
    hits = 0
    missed: list[tuple[str, str]] = []
    per_gene: dict[str, tuple[int, int]] = {}
    retrieved_pairs = sum(len(set(sources)) for sources in retrieved.values())
    for gene in ground_truth.genes:
        expected = ground_truth.for_gene(gene)
        got = set(retrieved.get(gene, ()))
        found = expected & got
        hits += len(found)
        per_gene[gene] = (len(found), len(expected))
        missed.extend(sorted((gene, source) for source in expected - got))
    return ChannelMeasurement(
        name=name,
        retrieved_pairs=retrieved_pairs,
        gt_pairs=len(ground_truth.pairs),
        hits=hits,
        per_gene_recall=per_gene,
        missed_pairs=tuple(missed),
        notes=notes,
    )


@dataclass(frozen=True)
class GateReport:
    """The gate's verdict with every number that produced it."""

    decision: str
    conditions: dict[str, dict[str, Any]]
    lexical: ChannelMeasurement
    semantic: ChannelMeasurement
    union: ChannelMeasurement
    reranked: ChannelMeasurement | None = None
    reranked_union: ChannelMeasurement | None = None
    new_inconclusive: int = 0
    new_inconclusive_detail: tuple[str, ...] = ()
    #: The criteria this verdict was actually decided under. Reported verbatim,
    #: because a report quoting the frozen marks while the verdict used other
    #: ones would be the exact failure pre-registration exists to prevent.
    criteria: GateCriteria = GATE_CRITERIA

    @property
    def ship(self) -> bool:
        """Whether the channel ships enabled."""
        return self.decision == "SHIP"

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible gate report."""
        return {
            "gate_version": GATE_VERSION,
            "gate_sha256": gate_sha256(),
            "gate_definition": GATE_DEFINITION,
            "gate_criteria_frozen": GATE_CRITERIA.as_dict(),
            "gate_criteria_applied": self.criteria.as_dict(),
            "gate_criteria_are_the_frozen_ones": self.criteria == GATE_CRITERIA,
            "gate_limitations": list(GATE_LIMITATIONS),
            "ground_truth_layer_b": GT_LAYER_B,
            "decision": self.decision,
            "conditions": self.conditions,
            "channels": {
                "lexical": self.lexical.as_dict(),
                "semantic": self.semantic.as_dict(),
                "union": self.union.as_dict(),
                "semantic_reranked": (
                    self.reranked.as_dict() if self.reranked is not None else None
                ),
                "union_reranked": (
                    self.reranked_union.as_dict() if self.reranked_union is not None else None
                ),
            },
            "new_inconclusive": self.new_inconclusive,
            "new_inconclusive_detail": list(self.new_inconclusive_detail),
        }


def decide_gate(
    *,
    lexical: ChannelMeasurement,
    semantic: ChannelMeasurement,
    union: ChannelMeasurement,
    new_inconclusive: int,
    new_inconclusive_detail: Sequence[str] = (),
    reranked: ChannelMeasurement | None = None,
    reranked_union: ChannelMeasurement | None = None,
    criteria: GateCriteria = GATE_CRITERIA,
) -> GateReport:
    """Apply the pre-registered criteria. No number here is chosen after the fact."""
    lexical_missed = set(lexical.missed_pairs)
    semantic_found = {pair for pair in lexical_missed if pair not in set(semantic.missed_pairs)}
    recovery = (len(semantic_found) / len(lexical_missed)) if lexical_missed else 0.0
    g1 = bool(lexical_missed) and recovery >= criteria.min_missed_recovery
    g2 = union.recall >= criteria.min_union_recall_ratio * lexical.recall
    g3 = union.gt_precision_proxy >= criteria.min_precision_ratio * lexical.gt_precision_proxy
    g4 = new_inconclusive <= criteria.max_new_inconclusive

    conditions: dict[str, dict[str, Any]] = {
        "G1_recall_delta": {
            "passed": g1,
            "lexically_missed_pairs": len(lexical_missed),
            "recovered_by_semantic": len(semantic_found),
            "recovery_rate": round(recovery, 4),
            "required": criteria.min_missed_recovery,
            "recovered_pairs": [list(pair) for pair in sorted(semantic_found)],
            "note": (
                "If the lexical channel misses nothing, G1 fails by construction: a "
                "channel with nothing to add does not ship."
            ),
        },
        "G2_no_recall_regression": {
            "passed": g2,
            "lexical_recall": round(lexical.recall, 4),
            "union_recall": round(union.recall, 4),
            "required_ratio": criteria.min_union_recall_ratio,
        },
        "G3_precision_cost": {
            "passed": g3,
            "lexical_gt_precision_proxy": round(lexical.gt_precision_proxy, 4),
            "union_gt_precision_proxy": round(union.gt_precision_proxy, 4),
            "required_ratio": criteria.min_precision_ratio,
        },
        "G4_negative_control_stability": {
            "passed": g4,
            "new_inconclusive": new_inconclusive,
            "allowed": criteria.max_new_inconclusive,
            "of_baseline_negatives": criteria.baseline_negative_candidates,
            "detail": list(new_inconclusive_detail),
        },
    }
    decision = "SHIP" if (g1 and g2 and g3 and g4) else "DO-NOT-SHIP"
    return GateReport(
        decision=decision,
        conditions=conditions,
        lexical=lexical,
        semantic=semantic,
        union=union,
        reranked=reranked,
        reranked_union=reranked_union,
        new_inconclusive=new_inconclusive,
        new_inconclusive_detail=tuple(new_inconclusive_detail),
        criteria=criteria,
    )
