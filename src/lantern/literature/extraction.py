"""M-L5: LLM-assisted extraction and stance classification — proposals only.

This module is the first place in LANTERN where a generative model's output can
reach stored records, and the whole design is about what it is *not* allowed to
do:

* **An LLM output never becomes a `Claim` directly.** It proposes a quote span.
  The span must then pass the four-layer verbatim-quote binding that already
  exists (ADR-0017 Decision 2): located in the stored source text, re-checked at
  its locator by the card validator, re-checked again at write time against the
  STORED source, and anchored in provenance to the checksummed raw payload. A
  proposed quote that does not validate is **discarded and counted** — never
  repaired, never re-prompted until it passes.
* **Mechanical tiering stays authoritative.** A tier the model proposes is
  recorded as an :class:`AdvisoryTier` and nothing else. Where the source's own
  metadata decides the tier (``SRC:PPR`` → preprint, a ``Review`` publication
  type → review_commentary), the advisory is marked
  ``blocked_by_mechanical_tier`` and cannot be applied by any code path here.
* **A stance is not evidence.** :func:`classify_stance` emits the existing
  :class:`~lantern.literature.models.StanceRecord` with
  ``method="llm_assisted"`` and ``human_review_status="unreviewed"``. It carries
  no confidence field — the model is `extra="forbid"`, so one cannot be added at
  call time. A stance never enters ``evidence_layer_count`` and never raises a
  tier; it gates the novelty flag and nothing else.
* **An unquotable judgement is `insufficient_text`, never a support.** When the
  model answers ``supports``/``contradicts`` but its span does not validate, the
  stance is DOWNGRADED here and the downgrade is recorded on the outcome.

Nothing in this module decides whether a biological claim is true. It records
what a passage says, who said the passage says it, and with which instrument.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field

from lantern.agents import (
    EXTRACTION_PROMPT,
    STANCE_PROMPT,
    LlmStamp,
    llm_call_provenance_record,
    llm_skip_provenance_record,
    stance_user_message,
)
from lantern.literature.models import (
    Claim,
    EvidenceTier,
    QuoteNotFoundError,
    Stance,
    StanceRecord,
    claim_provenance_record,
    derive_card_id,
    derive_stance_id,
    locate_quote,
    normalize_ws,
    sha256_text,
    stance_provenance_record,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from lantern.agents import LlmClient
    from lantern.literature.models import EvidenceCard, SourceRecord
    from lantern.provenance import ProvenanceRecord

__all__ = [
    "ADVISORY_TIER_NOTE",
    "DEFAULT_MAX_CLAIMS",
    "DEFAULT_PASSAGE_CHARS",
    "EXTRACTION_SCHEMA_NAME",
    "STANCE_SCHEMA_NAME",
    "AdvisoryTier",
    "DiscardReason",
    "DiscardedProposal",
    "ExperimentalSystem",
    "ExtractionProposal",
    "ExtractionResult",
    "ProposedClaim",
    "StanceOutcome",
    "StanceProposal",
    "advisory_tiers_for_cards",
    "classify_stance",
    "extract_from_source",
    "extraction_claim_provenance",
    "llm_skip_provenance_record",
    "passage_for",
    "stance_record_provenance",
]

EXTRACTION_SCHEMA_NAME: Final = "literature_extraction"
STANCE_SCHEMA_NAME: Final = "literature_stance"

#: At most this many claims are kept from one extraction; extras are discarded
#: and counted. A bounded output keeps the call cheap and makes the discard
#: bookkeeping total.
DEFAULT_MAX_CLAIMS: Final = 3

#: Passage size handed to the model. Abstracts average ~1.5k characters
#: (0006 §3.3); full texts are truncated so a call stays inside the 32k context
#: and the passage is reproducible from the record.
DEFAULT_PASSAGE_CHARS: Final = 12_000

#: Recorded verbatim on every advisory tier so a reader cannot mistake it for an
#: assignment.
ADVISORY_TIER_NOTE: Final = (
    "ADVISORY ONLY. This experimental-system proposal came from a language model "
    "and is NOT an assigned evidence tier. Mechanical tiering derived from source "
    "metadata is authoritative (ADR-0017 Decision 3); where metadata decides the "
    "tier, this proposal is blocked and recorded only. Applying an advisory tier "
    "to a card requires a human confirmation step that this module does not "
    "perform."
)

#: The model's experimental-system vocabulary. Deliberately NOT the
#: ``EvidenceTier`` enum: a tier is a stored decision about a card, this is a
#: proposal about a passage. ``clinical_trial`` maps to ``clinical_trial_result``
#: only when the source carries a published result identifier.
ExperimentalSystem = Literal[
    "cell_culture", "animal", "human_observational", "clinical_trial", "unclear"
]

_SYSTEM_TO_TIER: Final[dict[str, EvidenceTier | None]] = {
    "cell_culture": "cell_culture",
    "animal": "animal",
    "human_observational": "human_observational",
    "clinical_trial": "clinical_trial_result",
    "unclear": None,
}

#: Why a proposed span or claim was thrown away. Every discard is counted; a
#: silent drop would hide exactly the failure mode this stage exists to expose.
DiscardReason = Literal[
    "quote_not_verbatim",
    "empty_quote",
    "empty_text",
    "duplicate_claim",
    "claim_limit",
]


class ProposedClaim(BaseModel):
    """One claim the model proposes: a restatement plus the span it says carries it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    quote: str


class ExtractionProposal(BaseModel):
    """Raw, unvalidated model output for one passage.

    Empty strings are the "absent" wire value rather than JSON ``null``: a
    schema without nullable fields is the one every strict-decoding backend
    handles identically, and the normalization happens immediately below.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    subject_gene: str = Field(description="gene/protein the passage is about, or empty")
    experimental_system: ExperimentalSystem
    experimental_system_quote: str = Field(description="verbatim span justifying the system")
    claims: list[ProposedClaim] = Field(description="at most three quoted claims")


class StanceProposal(BaseModel):
    """Raw, unvalidated model judgement about one passage and one hypothesis."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    stance: Stance
    quote: str = Field(description="verbatim span, or empty when none can be copied")
    rationale: str


@dataclass(frozen=True)
class DiscardedProposal:
    """A proposal that did not survive validation.

    The rejected text is NOT stored: a fabricated span must not become quotable
    downstream, and a near-verbatim span of a non-redistributable abstract must
    not leak into run outputs. Its sha256 and length are kept so two runs can be
    compared and a repeated failure is recognizable.
    """

    reason: DiscardReason
    detail: str
    quote_sha256: str
    quote_length: int

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible record of the discard (no rejected text)."""
        return {
            "reason": self.reason,
            "detail": self.detail,
            "quote_sha256": self.quote_sha256,
            "quote_length": self.quote_length,
        }


@dataclass(frozen=True)
class AdvisoryTier:
    """A model's experimental-system proposal, recorded and never applied."""

    proposed_system: ExperimentalSystem
    tier: EvidenceTier | None
    quote: str | None
    quote_validated: bool
    mechanical_tier: EvidenceTier | None
    blocked_by_mechanical_tier: bool
    note: str = ADVISORY_TIER_NOTE

    @property
    def is_actionable(self) -> bool:
        """Whether a human COULD later confirm this proposal onto a card.

        True only when the metadata decides nothing, the model proposed a real
        tier, and its rationale span validated verbatim. Even then, nothing in
        this module applies it.
        """
        return (
            not self.blocked_by_mechanical_tier and self.tier is not None and self.quote_validated
        )

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible advisory record, note included."""
        return {
            "proposed_system": self.proposed_system,
            "tier": self.tier,
            "quote": self.quote,
            "quote_validated": self.quote_validated,
            "mechanical_tier": self.mechanical_tier,
            "blocked_by_mechanical_tier": self.blocked_by_mechanical_tier,
            "is_actionable": self.is_actionable,
            "note": self.note,
        }


@dataclass(frozen=True)
class ExtractionResult:
    """Everything one extraction call produced, kept and discarded alike."""

    source_id: str
    card_id: str
    subject_gene: str | None
    claims: tuple[Claim, ...]
    discarded: tuple[DiscardedProposal, ...]
    proposed_claim_count: int
    tier_advisory: AdvisoryTier
    stamp: LlmStamp
    provenance: ProvenanceRecord

    @property
    def discarded_count(self) -> int:
        """How many proposals were thrown away by validation."""
        return len(self.discarded)

    @property
    def quote_validation_rate(self) -> float | None:
        """Fraction of proposed claim spans that validated, or ``None`` if none proposed."""
        if not self.proposed_claim_count:
            return None
        return len(self.claims) / self.proposed_claim_count

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible summary for a run's results directory."""
        return {
            "source_id": self.source_id,
            "card_id": self.card_id,
            "subject_gene": self.subject_gene,
            "claim_ids": [claim.claim_id for claim in self.claims],
            "proposed_claim_count": self.proposed_claim_count,
            "kept_claim_count": len(self.claims),
            "discarded": [item.as_dict() for item in self.discarded],
            "tier_advisory": self.tier_advisory.as_dict(),
            "instrument": self.stamp.model_dump(mode="json"),
        }


@dataclass(frozen=True)
class StanceOutcome:
    """One stance record plus the instrument and any downgrade applied to it."""

    record: StanceRecord
    stamp: LlmStamp
    provenance: ProvenanceRecord
    proposed_stance: Stance
    downgraded: bool
    downgrade_reason: str | None

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible summary of the judgement and how it was constrained."""
        return {
            "stance": self.record.model_dump(mode="json"),
            "proposed_stance": self.proposed_stance,
            "downgraded": self.downgraded,
            "downgrade_reason": self.downgrade_reason,
            "instrument": self.stamp.model_dump(mode="json"),
        }


def passage_for(source: SourceRecord, *, max_chars: int = DEFAULT_PASSAGE_CHARS) -> str:
    """Return the text handed to the model for ``source``.

    The abstract when there is one (quotes then validate against a string the
    model actually saw), otherwise a truncated prefix of the full text. Either
    way the result is a prefix of ``source.searchable_text``, so any verbatim
    span of it locates in the stored source.
    """
    abstract = source.abstract_text or ""
    if abstract.strip():
        return abstract[:max_chars]
    return source.searchable_text[:max_chars]


#: Wire-format spellings of "absent" that a model may emit into a string field.
#: Normalizing these to ``None`` is a FORMAT fix, not a content fix: a wrong gene
#: symbol is left exactly as the model returned it so the gate can count it.
_ABSENT_SENTINELS: Final = frozenset({"", "null", "none", "n/a", "na", "-", "unknown"})


def _normalize_subject_gene(value: str) -> str | None:
    """Map a model's "no gene" spelling to ``None``; leave every real answer alone."""
    cleaned = normalize_ws(value).strip(" .,;:")
    return None if cleaned.lower() in _ABSENT_SENTINELS else cleaned


def _sha_and_len(text: str) -> tuple[str, int]:
    return sha256_text(normalize_ws(text)), len(text)


def _validated_span(source: SourceRecord, quote: str) -> str | None:
    """Return the located span for ``quote``, or ``None`` when it is not verbatim."""
    if not quote.strip():
        return None
    try:
        locate_quote(source, quote)
    except QuoteNotFoundError:
        return None
    return quote


def _advisory_tier(source: SourceRecord, proposal: ExtractionProposal) -> AdvisoryTier:
    mechanical = source.mechanical_tier
    validated = _validated_span(source, proposal.experimental_system_quote)
    tier = _SYSTEM_TO_TIER[proposal.experimental_system]
    if tier == "clinical_trial_result" and not source.has_publication_identifier:
        # A registry record is not a result (ADR-0017 Decision 3). Without a
        # published identifier the proposal cannot become this tier at all.
        tier = None
    return AdvisoryTier(
        proposed_system=proposal.experimental_system,
        tier=tier,
        quote=validated,
        quote_validated=validated is not None,
        mechanical_tier=mechanical,
        blocked_by_mechanical_tier=mechanical is not None,
    )


def extract_from_source(
    *,
    client: LlmClient,
    source: SourceRecord,
    card_id: str | None = None,
    max_claims: int = DEFAULT_MAX_CLAIMS,
    source_import_id: str | None = None,
    max_chars: int = DEFAULT_PASSAGE_CHARS,
) -> ExtractionResult:
    """Extract quoted claims from ``source`` — every span validated or discarded.

    Raises the wrapper's typed errors (:class:`~lantern.agents.LlmUnavailableError`,
    :class:`~lantern.agents.LlmOutputRejectedError`) rather than returning a
    degraded result: a caller that cannot reach the model must record the skip,
    not carry on.
    """
    passage = passage_for(source, max_chars=max_chars)
    result = client.generate(
        prompt=EXTRACTION_PROMPT,
        user_content=f"PASSAGE:\n{passage}",
        output_type=ExtractionProposal,
        schema_name=EXTRACTION_SCHEMA_NAME,
    )
    proposal = result.output
    stamp = result.stamp
    resolved_card_id = card_id or derive_card_id(source.source_id, source.corpus_release)
    advisory = _advisory_tier(source, proposal)

    claims: list[Claim] = []
    discarded: list[DiscardedProposal] = []
    seen: set[str] = set()
    for index, proposed in enumerate(proposal.claims):
        quote_sha, quote_len = _sha_and_len(proposed.quote)
        if len(claims) >= max_claims:
            discarded.append(
                DiscardedProposal(
                    reason="claim_limit",
                    detail=f"proposal {index} exceeds max_claims={max_claims}",
                    quote_sha256=quote_sha,
                    quote_length=quote_len,
                )
            )
            continue
        if not proposed.text.strip():
            discarded.append(
                DiscardedProposal(
                    reason="empty_text",
                    detail=f"proposal {index} carried no claim text",
                    quote_sha256=quote_sha,
                    quote_length=quote_len,
                )
            )
            continue
        if not proposed.quote.strip():
            discarded.append(
                DiscardedProposal(
                    reason="empty_quote",
                    detail=f"proposal {index} carried no quote",
                    quote_sha256=quote_sha,
                    quote_length=quote_len,
                )
            )
            continue
        try:
            claim = Claim.from_source(
                source=source,
                card_id=resolved_card_id,
                text=proposed.text,
                quote=proposed.quote,
                assertion_method="llm_assisted",
                asserted_by=stamp.asserted_by,
                experimental_system=(
                    proposal.experimental_system
                    if advisory.quote_validated and proposal.experimental_system != "unclear"
                    else None
                ),
            )
        except QuoteNotFoundError:
            # The rejected span is deliberately NOT echoed into the detail: a
            # fabricated quote must not become quotable downstream, and a
            # near-verbatim span of a non-redistributable abstract must not
            # leak into run outputs. Its hash and length identify it instead.
            discarded.append(
                DiscardedProposal(
                    reason="quote_not_verbatim",
                    detail=(
                        f"proposal {index}: the proposed span is not verbatim in "
                        f"stored source {source.source_id}"
                    ),
                    quote_sha256=quote_sha,
                    quote_length=quote_len,
                )
            )
            continue
        if claim.claim_id in seen:
            discarded.append(
                DiscardedProposal(
                    reason="duplicate_claim",
                    detail=f"proposal {index} duplicates claim {claim.claim_id}",
                    quote_sha256=quote_sha,
                    quote_length=quote_len,
                )
            )
            continue
        seen.add(claim.claim_id)
        claims.append(claim)

    subject_gene = _normalize_subject_gene(proposal.subject_gene)
    provenance = llm_call_provenance_record(
        stamp,
        name=f"literature-extraction-{resolved_card_id}",
        description=(
            f"LLM extraction proposal for source {source.source_id}: "
            f"{len(claims)} quoted claim(s) kept, {len(discarded)} discarded. "
            "Proposals only — every kept quote passed verbatim validation "
            "against the stored source text."
        ),
        input_ids=[source_import_id] if source_import_id else (),
        parameters={
            "source_id": source.source_id,
            "card_id": resolved_card_id,
            "subject_gene": subject_gene,
            "proposed_claim_count": len(proposal.claims),
            "kept_claim_count": len(claims),
            "discarded": [item.as_dict() for item in discarded],
            "tier_advisory": advisory.as_dict(),
            "passage_chars": len(passage),
            "passage_sha256": sha256_text(normalize_ws(passage)),
        },
    )
    return ExtractionResult(
        source_id=source.source_id,
        card_id=resolved_card_id,
        subject_gene=subject_gene,
        claims=tuple(claims),
        discarded=tuple(discarded),
        proposed_claim_count=len(proposal.claims),
        tier_advisory=advisory,
        stamp=stamp,
        provenance=provenance,
    )


def extraction_claim_provenance(
    result: ExtractionResult, *, source_import_id: str
) -> tuple[ProvenanceRecord, ...]:
    """Per-claim provenance for an extraction, chained through the call record.

    Each record's inputs are the checksummed raw payload AND the LLM call, so a
    lineage walk from a claim reaches both the bytes it quotes and the
    instrument that proposed it. ``assertion_method="llm_assisted"`` forces
    ``kind="hypothesis"``.
    """
    return tuple(
        claim_provenance_record(
            claim,
            source_import_id=source_import_id,
            extra_input_ids=[result.provenance.id],
        )
        for claim in result.claims
    )


def classify_stance(
    *,
    client: LlmClient,
    source: SourceRecord,
    claim: Claim,
    candidate_id: str,
    candidate_symbol: str,
    hypothesis: str,
    run_id: str,
    max_chars: int = DEFAULT_PASSAGE_CHARS,
    reviewed_at: datetime | None = None,
) -> StanceOutcome:
    """Judge whether ``source`` supports the hypothesis about ``candidate_symbol``.

    The returned :class:`~lantern.literature.models.StanceRecord` is
    ``method="llm_assisted"`` and ``human_review_status="unreviewed"``: visibly
    unreviewed, never evidence. A ``supports``/``contradicts`` answer whose span
    does not validate is downgraded to ``insufficient_text`` here, and the
    downgrade is recorded on the outcome.
    """
    passage = passage_for(source, max_chars=max_chars)
    result = client.generate(
        prompt=STANCE_PROMPT,
        user_content=stance_user_message(
            hypothesis=hypothesis, candidate_symbol=candidate_symbol, passage=passage
        ),
        output_type=StanceProposal,
        schema_name=STANCE_SCHEMA_NAME,
    )
    proposal = result.output
    stamp = result.stamp

    validated = _validated_span(source, proposal.quote)
    stance: Stance = proposal.stance
    downgraded = False
    downgrade_reason: str | None = None
    rationale = normalize_ws(proposal.rationale) or "(no rationale returned)"

    if stance in {"supports", "contradicts"} and validated is None:
        downgraded = True
        downgrade_reason = (
            f"proposed stance {proposal.stance!r} carried no verbatim span "
            "(quote absent or not present in the stored source), so the "
            "judgement is unquotable: recorded as 'insufficient_text', never as "
            "a support. The proposal was NOT re-prompted."
        )
        stance = "insufficient_text"
    elif validated is None and proposal.quote.strip():
        downgrade_reason = (
            "the proposed span was not verbatim in the stored source and was "
            "discarded; the stance itself needs no quote."
        )

    quote_locator = locate_quote(source, validated) if validated is not None else None
    stance_id = derive_stance_id(candidate_id, claim.claim_id, run_id, "llm_assisted")
    record = StanceRecord(
        stance_id=stance_id,
        candidate_id=candidate_id,
        source_id=source.source_id,
        claim_id=claim.claim_id,
        stance=stance,
        quote=validated,
        quote_locator=quote_locator,
        rationale=rationale,
        method="llm_assisted",
        model_id=stamp.model_id,
        model_provider=stamp.model_provider,
        model_revision=stamp.model_revision,
        endpoint=stamp.endpoint_ref,
        prompt_template_sha256=stamp.prompt_template_sha256,
        temperature=stamp.temperature,
        seed=stamp.seed,
        run_id=run_id,
        reviewed_at=reviewed_at or datetime.now(UTC),
        human_review_status="unreviewed",
    )
    record.validate_against(source)
    provenance = llm_call_provenance_record(
        stamp,
        name=f"literature-stance-call-{stance_id}",
        description=(
            f"LLM stance {stance!r} for candidate {candidate_symbol} against "
            f"source {source.source_id}; a judgement, never evidence"
        ),
        parameters={
            "candidate_id": candidate_id,
            "claim_id": claim.claim_id,
            "hypothesis": hypothesis,
            "proposed_stance": proposal.stance,
            "recorded_stance": stance,
            "downgraded": downgraded,
            "downgrade_reason": downgrade_reason,
            "quote_validated": validated is not None,
        },
    )
    return StanceOutcome(
        record=record,
        stamp=stamp,
        provenance=provenance,
        proposed_stance=proposal.stance,
        downgraded=downgraded,
        downgrade_reason=downgrade_reason,
    )


def stance_record_provenance(outcome: StanceOutcome, *, source_import_id: str) -> ProvenanceRecord:
    """Provenance for the stored stance, chained through its LLM call record.

    Inputs are the checksummed raw payload of the judged source AND the call
    that produced the judgement, so the lineage walk reaches both. The kind is
    always ``hypothesis`` — ``stance_provenance_record`` enforces it.
    """
    return stance_provenance_record(
        outcome.record,
        source_import_id=source_import_id,
        extra_input_ids=[outcome.provenance.id],
    )


def advisory_tiers_for_cards(
    results: Sequence[ExtractionResult], cards: Sequence[EvidenceCard]
) -> dict[str, dict[str, Any]]:
    """Map card id → advisory-tier record, for a run's results directory.

    A convenience for reporting: it records advisories against the cards they
    describe and applies none of them. Cards without an extraction are absent
    rather than defaulted.
    """
    by_card = {card.card_id: card for card in cards}
    out: dict[str, dict[str, Any]] = {}
    for result in results:
        if result.card_id not in by_card:
            continue
        payload = result.tier_advisory.as_dict()
        payload["card_tier_display"] = by_card[result.card_id].tier_display
        out[result.card_id] = payload
    return out
