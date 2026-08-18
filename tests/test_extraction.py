"""Offline tests for the M-L5 extraction and stance stages.

The properties asserted here are the ones the whole milestone rests on, and none
of them needs a network: a proposed quote that is not verbatim is discarded and
counted rather than repaired; an unquotable ``supports`` becomes
``insufficient_text``; a model tier proposal is recorded as advisory and blocked
wherever source metadata already decides; and every LLM-derived provenance
record is a ``hypothesis`` anchored to the checksummed payload.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

from lantern.agents import LlmClient, LlmSettings
from lantern.literature.extraction import (
    ADVISORY_TIER_NOTE,
    ExtractionProposal,
    advisory_tiers_for_cards,
    classify_stance,
    extract_from_source,
    extraction_claim_provenance,
    passage_for,
    stance_record_provenance,
)
from lantern.literature.models import (
    Claim,
    EvidenceCard,
    SourceRecord,
    classify_license,
    derive_card_id,
    sha256_text,
    source_provenance_record,
)
from lantern.provenance import ProvenanceChain

if TYPE_CHECKING:
    from collections.abc import Callable

    from pydantic_ai.messages import ModelMessage
    from pydantic_ai.models.function import AgentInfo

ABSTRACT = (
    "WRN helicase was identified as a synthetic lethal target in microsatellite "
    "unstable (MSI) colorectal cancer cell lines. Knockdown reduced viability in "
    "MSI lines but not microsatellite stable lines. Experiments were performed in "
    "cultured human cell lines."
)

VERBATIM = "Knockdown reduced viability in MSI lines but not microsatellite stable lines."
SYSTEM_QUOTE = "Experiments were performed in cultured human cell lines."
FABRICATED = "WRN inhibition produced durable remissions in patients with MSI-high disease."


def make_source(
    *,
    source_db: str = "MED",
    external_id: str = "1",
    pub_type_list: tuple[str, ...] = ("research-article", "Journal Article"),
    abstract: str = ABSTRACT,
    doi: str | None = "10.1000/example",
) -> SourceRecord:
    """A minimal but fully valid stored source."""
    return SourceRecord(
        source_id=f"{source_db}:{external_id}",
        source_db=source_db,
        external_id=external_id,
        doi=doi,
        title="Test source",
        abstract_text=abstract,
        source_url="https://europepmc.org/article/MED/1",
        pub_type_list=pub_type_list,
        license_raw=None,
        license_class=classify_license(None),
        full_text_status="not_attempted",
        retrieved_at=datetime(2026, 8, 17, tzinfo=UTC),
        query_string="test",
        api_endpoint="https://example.invalid/search",
        raw_payload_path="raw/test.json",
        raw_payload_sha256=sha256_text("payload"),
        corpus_release="2026-08-17-1",
    )


def client_returning(payload: dict[str, object]) -> LlmClient:
    """A client whose model always returns ``payload`` as its JSON output."""
    text = json.dumps(payload)

    def reply(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        return ModelResponse(parts=[TextPart(content=text)])

    return _client(reply)


def _client(fn: Callable[[list[ModelMessage], AgentInfo], ModelResponse]) -> LlmClient:
    settings = LlmSettings(base_url="http://10.0.0.1:8000/v1", model="test/model", seed=11)
    return LlmClient(settings, model=FunctionModel(fn))


def extraction_payload(**overrides: object) -> dict[str, object]:
    """A well-formed extraction proposal, overridable field by field."""
    payload: dict[str, object] = {
        "subject_gene": "WRN",
        "experimental_system": "cell_culture",
        "experimental_system_quote": SYSTEM_QUOTE,
        "claims": [{"text": "WRN knockdown selectively kills MSI lines.", "quote": VERBATIM}],
    }
    payload.update(overrides)
    return payload


# --- extraction ------------------------------------------------------------


def test_a_verbatim_proposal_becomes_a_bound_llm_assisted_claim() -> None:
    source = make_source()
    result = extract_from_source(client=client_returning(extraction_payload()), source=source)
    assert len(result.claims) == 1
    claim = result.claims[0]
    assert claim.assertion_method == "llm_assisted"
    assert claim.asserted_by.startswith("llm:")
    assert claim.quote == VERBATIM
    claim.validate_against(source)
    assert result.discarded_count == 0
    assert result.quote_validation_rate == 1.0
    assert result.subject_gene == "WRN"


def test_a_fabricated_quote_is_discarded_and_counted_never_repaired() -> None:
    source = make_source()
    payload = extraction_payload(
        claims=[
            {"text": "fabrication", "quote": FABRICATED},
            {"text": "real", "quote": VERBATIM},
        ]
    )
    result = extract_from_source(client=client_returning(payload), source=source)
    assert [claim.quote for claim in result.claims] == [VERBATIM]
    assert result.discarded_count == 1
    discard = result.discarded[0]
    assert discard.reason == "quote_not_verbatim"
    assert result.proposed_claim_count == 2
    assert result.quote_validation_rate == 0.5
    # The rejected text itself is never stored — only its hash and length.
    serialized = json.dumps(result.as_dict())
    assert FABRICATED not in serialized
    assert discard.quote_sha256 == sha256_text(FABRICATED)


def test_empty_and_duplicate_proposals_are_recorded_as_discards() -> None:
    payload = extraction_payload(
        claims=[
            {"text": "", "quote": VERBATIM},
            {"text": "no quote", "quote": "   "},
            {"text": "real", "quote": VERBATIM},
            {"text": "real", "quote": VERBATIM},
        ]
    )
    result = extract_from_source(client=client_returning(payload), source=make_source())
    reasons = sorted(item.reason for item in result.discarded)
    assert reasons == ["duplicate_claim", "empty_quote", "empty_text"]
    assert len(result.claims) == 1


def test_claims_beyond_the_limit_are_discarded_not_dropped_silently() -> None:
    text = ABSTRACT
    spans = [
        "WRN helicase was identified as a synthetic lethal target",
        "Knockdown reduced viability in MSI lines",
        "Experiments were performed in cultured human cell lines",
        "microsatellite stable lines",
    ]
    assert all(span in text for span in spans)
    payload = extraction_payload(
        claims=[{"text": f"claim {i}", "quote": span} for i, span in enumerate(spans)]
    )
    result = extract_from_source(
        client=client_returning(payload), source=make_source(), max_claims=2
    )
    assert len(result.claims) == 2
    assert [item.reason for item in result.discarded] == ["claim_limit", "claim_limit"]
    assert result.proposed_claim_count == 4


@pytest.mark.parametrize("spelling", ["  ", "null", "None", "N/A", "unknown", "-"])
def test_absent_subject_gene_spellings_normalize_to_none(spelling: str) -> None:
    """A model may spell "no gene" several ways; only the FORMAT is normalized.

    Measured on the first gate run (prompt v1): the model returned the literal
    string "null" for the two no-gene passages. That is a wire-format artifact,
    not a wrong answer, so it is mapped here — while a genuinely wrong symbol is
    left untouched so the gate can count it.
    """
    result = extract_from_source(
        client=client_returning(extraction_payload(subject_gene=spelling)),
        source=make_source(),
    )
    assert result.subject_gene is None


def test_a_wrong_gene_symbol_is_never_silently_corrected() -> None:
    result = extract_from_source(
        client=client_returning(extraction_payload(subject_gene="MSI")),
        source=make_source(),
    )
    assert result.subject_gene == "MSI"


# --- advisory tiering ------------------------------------------------------


def test_tier_proposal_is_advisory_and_blocked_by_a_mechanical_tier() -> None:
    review = make_source(pub_type_list=("review-article", "Review", "Journal Article"))
    assert review.mechanical_tier == "review_commentary"
    result = extract_from_source(client=client_returning(extraction_payload()), source=review)
    advisory = result.tier_advisory
    assert advisory.blocked_by_mechanical_tier is True
    assert advisory.mechanical_tier == "review_commentary"
    assert advisory.is_actionable is False
    assert advisory.note == ADVISORY_TIER_NOTE
    # nothing in the module applies it
    assert "tier_assigned" not in result.as_dict()


def test_preprint_metadata_blocks_any_proposed_upgrade() -> None:
    preprint = make_source(source_db="PPR", external_id="PPR1", pub_type_list=("Preprint",))
    assert preprint.mechanical_tier == "preprint"
    result = extract_from_source(
        client=client_returning(extraction_payload(experimental_system="clinical_trial")),
        source=preprint,
    )
    assert result.tier_advisory.blocked_by_mechanical_tier is True
    assert result.tier_advisory.is_actionable is False


def test_clinical_trial_without_a_published_identifier_yields_no_tier() -> None:
    bare = make_source(doi=None)
    assert bare.has_publication_identifier is False
    result = extract_from_source(
        client=client_returning(extraction_payload(experimental_system="clinical_trial")),
        source=bare,
    )
    assert result.tier_advisory.proposed_system == "clinical_trial"
    assert result.tier_advisory.tier is None


def test_an_unquotable_system_proposal_is_recorded_as_unvalidated() -> None:
    result = extract_from_source(
        client=client_returning(extraction_payload(experimental_system_quote=FABRICATED)),
        source=make_source(),
    )
    assert result.tier_advisory.quote_validated is False
    assert result.tier_advisory.quote is None
    assert result.tier_advisory.is_actionable is False
    assert result.claims[0].experimental_system is None


def test_advisory_tiers_are_reported_against_cards_without_touching_them() -> None:
    source = make_source()
    result = extract_from_source(client=client_returning(extraction_payload()), source=source)
    card = EvidenceCard(
        card_id=derive_card_id(source.source_id, source.corpus_release),
        corpus_release=source.corpus_release,
        source=source,
        created_at=datetime(2026, 8, 17, tzinfo=UTC),
    )
    mapping = advisory_tiers_for_cards([result], [card])
    assert mapping[card.card_id]["card_tier_display"] == "unrated"
    assert card.tier_assigned is None


# --- stance ----------------------------------------------------------------


def stance_payload(**overrides: object) -> dict[str, object]:
    """A well-formed stance proposal."""
    payload: dict[str, object] = {
        "stance": "supports",
        "quote": VERBATIM,
        "rationale": "The passage reports selective loss of viability in MSI lines.",
    }
    payload.update(overrides)
    return payload


def _claim(source: SourceRecord) -> Claim:
    return Claim.from_source(
        source=source,
        card_id=derive_card_id(source.source_id, source.corpus_release),
        text="anchor",
        quote=VERBATIM,
        assertion_method="source_verbatim",
        asserted_by="test",
    )


def test_a_quoted_support_becomes_an_unreviewed_llm_stance() -> None:
    source = make_source()
    outcome = classify_stance(
        client=client_returning(stance_payload()),
        source=source,
        claim=_claim(source),
        candidate_id="cand-1",
        candidate_symbol="WRN",
        hypothesis="MSI-H cancers depend on WRN.",
        run_id="run-1",
    )
    record = outcome.record
    assert record.stance == "supports"
    assert record.method == "llm_assisted"
    assert record.human_review_status == "unreviewed"
    assert record.human_reviewer is None
    assert record.quote == VERBATIM
    assert record.temperature == 0.0
    assert record.seed == 11
    assert record.prompt_template_sha256
    assert "10.0.0.1" not in json.dumps(record.model_dump(mode="json"))
    record.validate_against(source)
    assert outcome.downgraded is False


def test_an_unquotable_support_is_downgraded_to_insufficient_text() -> None:
    source = make_source()
    outcome = classify_stance(
        client=client_returning(stance_payload(quote=FABRICATED)),
        source=source,
        claim=_claim(source),
        candidate_id="cand-1",
        candidate_symbol="WRN",
        hypothesis="MSI-H cancers depend on WRN.",
        run_id="run-1",
    )
    assert outcome.proposed_stance == "supports"
    assert outcome.record.stance == "insufficient_text"
    assert outcome.record.quote is None
    assert outcome.downgraded is True
    assert outcome.downgrade_reason is not None
    assert "never as a support" in outcome.downgrade_reason
    assert "NOT re-prompted" in outcome.downgrade_reason


def test_an_empty_quoted_contradiction_is_downgraded_too() -> None:
    source = make_source()
    outcome = classify_stance(
        client=client_returning(stance_payload(stance="contradicts", quote="")),
        source=source,
        claim=_claim(source),
        candidate_id="cand-1",
        candidate_symbol="WRN",
        hypothesis="MSI-H cancers depend on WRN.",
        run_id="run-1",
    )
    assert outcome.record.stance == "insufficient_text"
    assert outcome.downgraded is True


def test_an_unrelated_stance_needs_no_quote() -> None:
    source = make_source()
    outcome = classify_stance(
        client=client_returning(stance_payload(stance="unrelated", quote="")),
        source=source,
        claim=_claim(source),
        candidate_id="cand-1",
        candidate_symbol="PELO",
        hypothesis="MSI-H cancers depend on PELO.",
        run_id="run-1",
    )
    assert outcome.record.stance == "unrelated"
    assert outcome.record.quote is None
    assert outcome.downgraded is False


def test_a_stance_record_cannot_carry_a_confidence() -> None:
    source = make_source()
    outcome = classify_stance(
        client=client_returning(stance_payload()),
        source=source,
        claim=_claim(source),
        candidate_id="cand-1",
        candidate_symbol="WRN",
        hypothesis="MSI-H cancers depend on WRN.",
        run_id="run-1",
    )
    assert "confidence" not in outcome.record.model_dump()
    with pytest.raises(ValueError, match="confidence"):
        type(outcome.record)(**outcome.record.model_dump(), confidence=0.9)


def test_a_model_confidence_field_is_refused_by_the_output_schema() -> None:
    with pytest.raises(ValueError, match="confidence"):
        ExtractionProposal(**extraction_payload(), confidence=0.9)  # type: ignore[arg-type]


# --- provenance ------------------------------------------------------------


def test_lineage_reaches_the_checksummed_payload_through_the_call() -> None:
    source = make_source()
    import_record = source_provenance_record(source)
    result = extract_from_source(
        client=client_returning(extraction_payload()),
        source=source,
        source_import_id=import_record.id,
    )
    chain = ProvenanceChain()
    chain.append(import_record)
    chain.append(result.provenance)
    claim_records = extraction_claim_provenance(result, source_import_id=import_record.id)
    for record in claim_records:
        chain.append(record)
    chain.validate()

    assert result.provenance.kind == "hypothesis"
    assert all(record.kind == "hypothesis" for record in claim_records)
    lineage = chain.lineage(claim_records[0].id)
    assert import_record.id in {record.id for record in lineage}
    assert import_record.checksum_sha256 == source.raw_payload_sha256


def test_stance_provenance_chains_through_its_call_record() -> None:
    source = make_source()
    import_record = source_provenance_record(source)
    outcome = classify_stance(
        client=client_returning(stance_payload()),
        source=source,
        claim=_claim(source),
        candidate_id="cand-1",
        candidate_symbol="WRN",
        hypothesis="MSI-H cancers depend on WRN.",
        run_id="run-1",
    )
    stance_record = stance_record_provenance(outcome, source_import_id=import_record.id)
    chain = ProvenanceChain()
    chain.append(import_record)
    chain.append(outcome.provenance)
    chain.append(stance_record)
    chain.validate()
    assert stance_record.kind == "hypothesis"
    assert outcome.provenance.id in stance_record.input_ids


# --- passage ---------------------------------------------------------------


def test_the_passage_is_a_prefix_of_the_searchable_text() -> None:
    source = make_source()
    passage = passage_for(source)
    assert source.searchable_text.startswith(passage)
    assert len(passage_for(source, max_chars=20)) == 20
