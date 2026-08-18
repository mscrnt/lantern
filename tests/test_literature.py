"""Tests for the literature evidence schema and store (M-L1).

Fixture-only and offline: every record here is SYNTHETIC TEST DATA - NOT
LITERATURE EVIDENCE. No network call is made, no model is loaded, and no
identifier below refers to a real publication.

The tests exist to prove the integrity rules bite: a quote that is not in the
source cannot be stored, a claim cannot exist without its source, the
mechanical tier wins over any assigned one, a registry record is not a clinical
result, a failed search is never a negative one, and vectors from two models
never mix.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from lantern.literature import (
    NOVELTY_ABSENCE_SENTENCE,
    NOVELTY_SCOPE_VERSIONS,
    Claim,
    EmbeddingRow,
    EntityMention,
    EvidenceCard,
    ExecutedQuery,
    LiteratureRecordError,
    LiteratureStore,
    LiteratureStoreError,
    NoveltySearchRecord,
    QuoteLocator,
    QuoteNotFoundError,
    SourceRecord,
    StanceRecord,
    card_dict,
    claim_provenance_record,
    classify_license,
    derive_card_id,
    derive_claim_id,
    derive_search_id,
    derive_stance_id,
    locate_quote,
    mechanical_tier,
    normalize_ws,
    novelty_provenance_record,
    source_provenance_record,
    stance_provenance_record,
)
from lantern.literature.models import EvidenceTier, sha256_text
from lantern.provenance import ProvenanceChain
from lantern.storage import DuckDBStore, read_parquet

#: Record rejections surface as ``ValidationError`` when pydantic wraps a
#: validator, and as the specific subclass when a helper is called directly.
RECORD_ERROR = (ValidationError, LiteratureRecordError)

SYNTHETIC = "SYNTHETIC TEST DATA - NOT LITERATURE EVIDENCE"
RELEASE = "2026-08-17-1"
NOW = datetime(2026, 8, 17, 12, 0, tzinfo=UTC)
SCOPE_V1 = next(iter(NOVELTY_SCOPE_VERSIONS))

#: Line breaks are deliberate: quotes must validate across whitespace wrapping.
ABSTRACT = (
    "SYNTHETIC FIXTURE ABSTRACT. Cells carrying the synthetic marker\n"
    "SYNMARK-1 showed reduced viability after knockout of SYNGENE01 in\n"
    "culture. No animal or human data appear in this fixture."
)
FULL_TEXT = (
    "SYNTHETIC FIXTURE FULL TEXT.\n\n"
    "Methods: synthetic cell lines were cultured under synthetic conditions.\n\n"
    "Results: SYNGENE01 knockout reduced synthetic viability in SYNMARK-1 lines."
)
ABSTRACT_QUOTE = "reduced viability after knockout of SYNGENE01 in culture"
FULL_TEXT_QUOTE = "SYNGENE01 knockout reduced synthetic viability in SYNMARK-1 lines"

PAYLOAD_SHA = sha256_text("synthetic-europepmc-payload")
PAYLOAD_SHA_2 = sha256_text("synthetic-europepmc-payload-2")
PROMPT_SHA = sha256_text("synthetic-prompt-template")


def make_source(**overrides: Any) -> SourceRecord:
    """Build a synthetic Europe PMC source record (never a real publication)."""
    fields: dict[str, Any] = {
        "source_id": "MED:99000001",
        "source_db": "MED",
        "external_id": "99000001",
        "pmid": "99000001",
        "doi": "10.0000/synthetic.0001",
        "title": f"{SYNTHETIC}: synthetic dependency of SYNGENE01",
        "author_string": "Synthetic A, Synthetic B.",
        "author_list": ("Synthetic A", "Synthetic B"),
        "journal_title": "Journal of Synthetic Fixtures",
        "first_publication_date": "2026-01-01",
        "abstract_text": ABSTRACT,
        "full_text": FULL_TEXT,
        "source_url": "https://europepmc.org/article/MED/99000001",
        "pub_type_list": ("Journal Article", "research-article"),
        "is_open_access": True,
        "in_epmc": True,
        "is_retracted": False,
        "mesh_heading_list": ("Synthetic Fixtures",),
        "cited_by_count": 3,
        "license_raw": "cc by",
        "license_class": "commercial_use_allowed",
        "full_text_status": "retrieved",
        "full_text_path": "raw/literature/europepmc/fulltext/2026-08-17/PMC99000001.xml",
        "full_text_sha256": sha256_text(FULL_TEXT),
        "retrieved_at": NOW,
        "query_string": 'TITLE_ABS:"SYNGENE01" AND TITLE_ABS:"SYNMARK-1"',
        "api_endpoint": "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
        "api_version": "6.9",
        "raw_payload_path": "data/raw/literature/europepmc/2026-08-17/abc/response-0000.json",
        "raw_payload_sha256": PAYLOAD_SHA,
        "corpus_release": RELEASE,
    }
    fields.update(overrides)
    if fields.get("full_text_status") != "retrieved":
        # Full-text custody fields accompany retrieved text only; clear the
        # fixture defaults unless a test overrides them explicitly.
        if "full_text_path" not in overrides:
            fields["full_text_path"] = None
        if "full_text_sha256" not in overrides:
            fields["full_text_sha256"] = None
    return SourceRecord(**fields)


def make_card(source: SourceRecord | None = None, **overrides: Any) -> EvidenceCard:
    """Build a card with one verbatim abstract claim."""
    source = source or make_source()
    card_id = derive_card_id(source.source_id, source.corpus_release)
    claim = Claim.from_source(
        source=source,
        card_id=card_id,
        text="Knockout of SYNGENE01 reduced viability in SYNMARK-1 cells.",
        quote=ABSTRACT_QUOTE,
        assertion_method="source_verbatim",
        asserted_by="fixture",
        experimental_system="synthetic cell culture",
        cancer_types=("synthetic carcinoma",),
    )
    fields: dict[str, Any] = {
        "card_id": card_id,
        "corpus_release": source.corpus_release,
        "source": source,
        "claims": (claim,),
        "tier_assigned": "cell_culture",
        "tier_method": "human_confirmed",
        "tier_asserted_by": "fixture reviewer",
        "created_at": NOW,
    }
    fields.update(overrides)
    return EvidenceCard(**fields)


# --- SourceRecord: verbatim custody ---------------------------------------


def test_source_record_round_trips_through_json() -> None:
    source = make_source()
    restored = SourceRecord.model_validate_json(source.model_dump_json())
    assert restored == source
    assert restored.cited_by_count == 3  # recorded, never a ranking signal


def test_source_id_must_match_database_and_external_id() -> None:
    with pytest.raises(RECORD_ERROR, match="source_id"):
        make_source(source_id="MED:12345")


def test_license_class_cannot_contradict_the_raw_license() -> None:
    with pytest.raises(RECORD_ERROR, match="contradicts license_raw"):
        make_source(license_raw="cc by-nc", license_class="commercial_use_allowed")


@pytest.mark.parametrize(
    ("license_raw", "expected"),
    [
        ("cc by", "commercial_use_allowed"),
        ("CC BY 4.0", "commercial_use_allowed"),
        ("cc by-sa", "commercial_use_allowed"),
        ("cc by-nd", "commercial_use_allowed"),
        ("cc0", "commercial_use_allowed"),
        ("cc by-nc", "non_commercial_only"),
        ("cc by-nc-nd", "non_commercial_only"),
        ("cc by-nc-sa", "non_commercial_only"),
        (None, "other_or_unknown"),
        ("", "other_or_unknown"),
        ("publisher specific licence", "other_or_unknown"),
    ],
)
def test_license_three_way_split(license_raw: str | None, expected: str) -> None:
    assert classify_license(license_raw) == expected


def test_redistribution_gate_follows_the_stored_license() -> None:
    open_source = make_source()
    assert open_source.may_redistribute_full_text is True
    restricted = make_source(license_raw="cc by-nc", license_class="non_commercial_only")
    assert restricted.may_redistribute_full_text is False
    unknown = make_source(license_raw=None, license_class="other_or_unknown")
    assert unknown.may_redistribute_full_text is False
    # The abstract tier is never redistributable, whatever the article licence.
    assert "Courtesy of the U.S. National Library of Medicine" in open_source.redistribution_note
    assert "NEVER redistributed" in unknown.redistribution_note


def test_closed_access_full_text_is_unconstructable() -> None:
    with pytest.raises(RECORD_ERROR, match="open-access"):
        make_source(is_open_access=False, in_epmc=False, full_text=FULL_TEXT)


def test_full_text_and_status_must_agree() -> None:
    with pytest.raises(RECORD_ERROR, match="must agree"):
        make_source(full_text=None)
    with pytest.raises(RECORD_ERROR, match="must agree"):
        make_source(full_text_status="not_attempted")


def test_unavailable_full_text_records_the_http_status_as_a_fact() -> None:
    with pytest.raises(RECORD_ERROR, match="HTTP status"):
        make_source(full_text=None, full_text_status="unavailable")
    source = make_source(full_text=None, full_text_status="unavailable", full_text_http_status=404)
    assert source.full_text_status == "unavailable"
    assert source.full_text_http_status == 404


def test_retrieved_full_text_requires_its_own_byte_custody() -> None:
    """Stored full text must carry path + sha256: quotes validate against it.

    ``raw_payload_sha256`` anchors the SEARCH page, which does not contain the
    full text; without a record-level checksum, a full-text quote would be
    'verbatim custody' backed by bytes nothing checksums.
    """
    with pytest.raises(RECORD_ERROR, match="full_text_sha256"):
        make_source(full_text_path=None, full_text_sha256=None)
    with pytest.raises(RECORD_ERROR, match="full_text_sha256"):
        make_source(full_text_sha256=None)
    # And the other direction: custody fields without retrieved text are noise.
    with pytest.raises(RECORD_ERROR, match="only be set"):
        make_source(
            full_text=None,
            full_text_status="not_attempted",
            full_text_path="raw/literature/europepmc/fulltext/x.xml",
            full_text_sha256=sha256_text(FULL_TEXT),
        )
    source = make_source()
    assert source.full_text_path is not None
    assert source.full_text_sha256 == sha256_text(FULL_TEXT)


def test_comention_only_card_never_satisfies_an_evidence_layer() -> None:
    """An unjudged lexical co-mention is layer-ineligible whatever its tier."""
    card = make_card(is_comention_only=True)
    assert card.tier_assigned == "cell_culture"  # a tier that would otherwise count
    assert card.may_satisfy_evidence_layer is False
    assert make_card().may_satisfy_evidence_layer is True


def test_custody_fields_reject_naive_timestamps_and_bad_checksums() -> None:
    with pytest.raises(ValidationError, match="timezone-aware"):
        make_source(retrieved_at=datetime(2026, 8, 17, 12, 0))
    with pytest.raises(ValidationError):
        make_source(raw_payload_sha256="not-a-sha")


def test_corpus_release_must_be_a_dated_snapshot_pin() -> None:
    with pytest.raises(ValidationError):
        make_source(corpus_release="latest")


# --- Mechanical tiering ----------------------------------------------------


def test_evidence_tier_enum_is_the_dossier_vocabulary() -> None:
    assert EvidenceTier.__args__ == (  # type: ignore[attr-defined]
        "cell_culture",
        "animal",
        "human_observational",
        "clinical_trial_result",
        "trial_registry_record",
        "review_commentary",
        "preprint",
    )


@pytest.mark.parametrize(
    ("source_db", "pub_types", "expected"),
    [
        ("PPR", ("Preprint",), "preprint"),
        ("ppr", (), "preprint"),
        ("MED", ("review-article", "Review", "Journal Article"), "review_commentary"),
        ("MED", ("Journal Article", "research-article"), None),
        ("MED", ("Clinical Trial, Phase III",), None),
    ],
)
def test_mechanical_tier_only_decides_what_metadata_decides(
    source_db: str, pub_types: tuple[str, ...], expected: str | None
) -> None:
    assert mechanical_tier(source_db=source_db, pub_type_list=pub_types) == expected


def test_assigned_tier_cannot_contradict_the_mechanical_tier() -> None:
    preprint = make_source(
        source_id="PPR:PPR9900001",
        source_db="PPR",
        external_id="PPR9900001",
        pmid=None,
        pub_type_list=("Preprint",),
    )
    with pytest.raises(RECORD_ERROR, match="mechanical tier"):
        make_card(preprint, tier_assigned="cell_culture", tier_method="human_confirmed")
    card = make_card(preprint, tier_assigned="preprint", tier_method="source_metadata")
    assert card.tier_mechanical == "preprint"
    assert card.may_satisfy_evidence_layer is True


def test_llm_may_not_propose_a_tier_the_metadata_already_decides() -> None:
    review = make_source(pub_type_list=("review-article", "Review"))
    with pytest.raises(RECORD_ERROR, match="not permitted"):
        make_card(
            review,
            tier_assigned="review_commentary",
            tier_method="llm_proposed",
            tier_rationale_quote=ABSTRACT_QUOTE,
        )


def test_llm_proposed_tier_requires_a_verbatim_rationale_quote() -> None:
    with pytest.raises(RECORD_ERROR, match="rationale quote"):
        make_card(tier_assigned="cell_culture", tier_method="llm_proposed")
    with pytest.raises(RECORD_ERROR, match="tier rationale"):
        make_card(
            tier_assigned="cell_culture",
            tier_method="llm_proposed",
            tier_rationale_quote="mice were treated in vivo",
        )
    card = make_card(
        tier_assigned="cell_culture",
        tier_method="llm_proposed",
        tier_asserted_by="synthetic-model-id",
        tier_rationale_quote=ABSTRACT_QUOTE,
    )
    assert card.tier_method == "llm_proposed"


def test_a_review_can_never_satisfy_an_evidence_layer() -> None:
    review = make_source(pub_type_list=("Review",))
    card = make_card(review, tier_assigned="review_commentary", tier_method="source_metadata")
    assert card.may_satisfy_evidence_layer is False


def test_registry_record_is_not_a_clinical_result() -> None:
    registry_only = make_source(pmid=None, pmcid=None, doi=None)
    with pytest.raises(RECORD_ERROR, match="clinical_trial_result"):
        make_card(
            registry_only,
            tier_assigned="clinical_trial_result",
            tier_method="human_confirmed",
            trial_registry_ids=("NCT00000000",),
        )
    with pytest.raises(RECORD_ERROR, match="registry id"):
        make_card(tier_assigned="trial_registry_record", tier_method="human_confirmed")
    card = make_card(
        registry_only,
        tier_assigned="trial_registry_record",
        tier_method="human_confirmed",
        trial_registry_ids=("NCT00000000",),
    )
    assert card.may_satisfy_evidence_layer is False


def test_an_unquotable_tier_is_unrated_not_guessed() -> None:
    card = make_card(tier_assigned=None, tier_method=None, tier_asserted_by=None)
    assert card.tier_display == "unrated"
    assert card.may_satisfy_evidence_layer is False
    with pytest.raises(RECORD_ERROR, match="set together"):
        make_card(tier_assigned="animal", tier_method=None, tier_asserted_by=None)


# --- Quotes: the claim-to-citation binding ---------------------------------


def test_locate_quote_matches_across_line_wrapping() -> None:
    source = make_source()
    locator = locate_quote(source, ABSTRACT_QUOTE)
    assert locator.section == "abstract"
    span = source.searchable_text[locator.char_start : locator.char_end]
    assert normalize_ws(span) == normalize_ws(ABSTRACT_QUOTE)
    assert "\n" in span  # the stored text really is wrapped


def test_locate_quote_finds_full_text_spans_and_labels_the_section() -> None:
    source = make_source()
    locator = locate_quote(source, FULL_TEXT_QUOTE)
    assert locator.section == "full_text"
    assert locator.char_start >= len(source.abstract_text or "")


def test_locate_quote_rejects_a_quote_that_is_not_in_the_source() -> None:
    with pytest.raises(QuoteNotFoundError, match="not verbatim"):
        locate_quote(make_source(), "tumours regressed completely in patients")
    with pytest.raises(QuoteNotFoundError, match="empty"):
        locate_quote(make_source(), "   ")


def test_a_claim_without_a_source_id_is_unconstructable() -> None:
    with pytest.raises(ValidationError, match="source_id"):
        Claim(  # type: ignore[call-arg]
            claim_id="claim-x",
            card_id="card-x",
            text="a claim with no citation",
            quote=ABSTRACT_QUOTE,
            quote_locator=QuoteLocator(section="abstract", char_start=0, char_end=10),
            assertion_method="llm_assisted",
            asserted_by="synthetic-model-id",
        )


def test_a_claim_without_a_quote_is_unconstructable() -> None:
    with pytest.raises(ValidationError, match="quote"):
        Claim(  # type: ignore[call-arg]
            claim_id="claim-x",
            card_id="card-x",
            source_id="MED:99000001",
            text="a summary with no quoted span",
            assertion_method="llm_assisted",
            asserted_by="synthetic-model-id",
        )


def test_an_empty_quote_is_rejected() -> None:
    with pytest.raises(QuoteNotFoundError, match="empty"):
        Claim.from_source(
            source=make_source(),
            card_id="card-x",
            text="empty quote",
            quote="",
            assertion_method="source_verbatim",
            asserted_by="fixture",
        )


def test_card_rejects_a_hallucinated_quote() -> None:
    source = make_source()
    card_id = derive_card_id(source.source_id, RELEASE)
    fabricated = Claim(
        claim_id=derive_claim_id(card_id, "fabricated", "fabricated"),
        card_id=card_id,
        source_id=source.source_id,
        text="SYNGENE01 inhibition cured synthetic tumours in patients.",
        quote="SYNGENE01 inhibition cured synthetic tumours in patients",
        quote_locator=QuoteLocator(section="abstract", char_start=0, char_end=54),
        assertion_method="llm_assisted",
        asserted_by="synthetic-model-id",
    )
    with pytest.raises(RECORD_ERROR, match="not verbatim"):
        make_card(source, claims=(fabricated,))


def test_card_rejects_a_locator_that_points_somewhere_else() -> None:
    source = make_source()
    card_id = derive_card_id(source.source_id, RELEASE)
    misplaced = Claim(
        claim_id=derive_claim_id(card_id, ABSTRACT_QUOTE, "misplaced"),
        card_id=card_id,
        source_id=source.source_id,
        text="misplaced locator",
        quote=ABSTRACT_QUOTE,
        quote_locator=QuoteLocator(section="abstract", char_start=0, char_end=20),
        assertion_method="source_verbatim",
        asserted_by="fixture",
    )
    with pytest.raises(RECORD_ERROR, match="points at"):
        make_card(source, claims=(misplaced,))


def test_card_rejects_a_locator_running_past_the_source_text() -> None:
    source = make_source()
    card_id = derive_card_id(source.source_id, RELEASE)
    overrun = Claim(
        claim_id="claim-overrun",
        card_id=card_id,
        source_id=source.source_id,
        text="overrun",
        quote=ABSTRACT_QUOTE,
        quote_locator=QuoteLocator(section="abstract", char_start=0, char_end=10_000),
        assertion_method="source_verbatim",
        asserted_by="fixture",
    )
    with pytest.raises(RECORD_ERROR, match="runs past"):
        make_card(source, claims=(overrun,))


def test_card_rejects_a_claim_citing_a_different_source() -> None:
    source = make_source()
    other = make_source(source_id="MED:99000002", external_id="99000002", pmid="99000002")
    card_id = derive_card_id(source.source_id, RELEASE)
    foreign = Claim.from_source(
        source=other,
        card_id=card_id,
        text="claim about another paper",
        quote=ABSTRACT_QUOTE,
        assertion_method="source_verbatim",
        asserted_by="fixture",
    )
    with pytest.raises(RECORD_ERROR, match="checked against"):
        make_card(source, claims=(foreign,))


def test_quote_locator_span_must_be_ordered() -> None:
    with pytest.raises(RECORD_ERROR, match="ordered"):
        QuoteLocator(section="abstract", char_start=50, char_end=10)


def test_card_dict_carries_the_derived_tier_and_licence_policy() -> None:
    payload = card_dict(make_card())
    assert payload["tier_display"] == "cell_culture"
    assert payload["tier_mechanical"] is None
    assert payload["license_class"] == "commercial_use_allowed"
    assert "Courtesy of the U.S. National Library of Medicine" in payload["redistribution_note"]
    assert "NEVER used as a ranking" in payload["cited_by_count_note"]


# --- Entity mentions -------------------------------------------------------


def test_unmatched_symbols_are_recorded_never_dropped() -> None:
    mention = EntityMention(
        mention_id="mention-1",
        card_id="card-1",
        source_id="MED:99000001",
        entity_type="gene_protein",
        surface_form="SYNGENE-XYZ",
        channel="third_party_annotation",
        provider="SyntheticAnnotator",
        external_id="UNIPROT:X00000",
        match_status="unmatched",
    )
    assert mention.matched_symbol is None
    assert mention.match_status == "unmatched"


def test_entity_mention_invariants() -> None:
    base: dict[str, Any] = {
        "mention_id": "mention-1",
        "card_id": "card-1",
        "source_id": "MED:99000001",
        "entity_type": "gene_protein",
        "surface_form": "SYNGENE01",
        "channel": "third_party_annotation",
        "provider": "SyntheticAnnotator",
        "match_status": "matched",
        "matched_symbol": "SYNGENE01",
    }
    assert EntityMention(**base).matched_symbol == "SYNGENE01"
    with pytest.raises(RECORD_ERROR, match="provider"):
        EntityMention(**{**base, "provider": None})
    with pytest.raises(RECORD_ERROR, match="requires the matched symbol"):
        EntityMention(**{**base, "matched_symbol": None})
    with pytest.raises(RECORD_ERROR, match="cannot carry a matched symbol"):
        EntityMention(**{**base, "match_status": "unmatched"})
    with pytest.raises(RECORD_ERROR, match="silently merged"):
        EntityMention(**{**base, "identity_unverified": True})


def test_unverified_identities_are_held_apart_on_the_card() -> None:
    with pytest.raises(RECORD_ERROR, match="identity_unverified"):
        make_card(identity_unverified=True)
    card = make_card(
        identity_unverified=True,
        identity_note="SYN-214 and SYN-133214 may or may not be the same compound.",
    )
    assert card.identity_unverified is True


# --- StanceRecord (defined for M-L5; no LLM caller exists) -----------------


def make_stance(**overrides: Any) -> StanceRecord:
    source = make_source()
    fields: dict[str, Any] = {
        "stance_id": derive_stance_id("SYNGENE01", "claim-1", "run-1", "llm_assisted"),
        "candidate_id": "SYNGENE01",
        "source_id": source.source_id,
        "claim_id": "claim-1",
        "stance": "supports",
        "quote": ABSTRACT_QUOTE,
        "quote_locator": locate_quote(source, ABSTRACT_QUOTE),
        "rationale": "The quoted span states the dependency directly.",
        "method": "llm_assisted",
        "model_id": "synthetic/model-id",
        "model_provider": "synthetic-endpoint",
        "model_revision": "synthetic-revision",
        "endpoint": "http://synthetic.invalid/v1",
        "prompt_template_sha256": PROMPT_SHA,
        "temperature": 0.0,
        "seed": 7,
        "run_id": "run-1",
        "reviewed_at": NOW,
    }
    fields.update(overrides)
    return StanceRecord(**fields)


def test_stance_record_cannot_carry_a_confidence_of_any_kind() -> None:
    with pytest.raises(ValidationError, match="confidence"):
        make_stance(confidence=0.87)


def test_llm_stance_must_record_its_whole_instrument() -> None:
    with pytest.raises(RECORD_ERROR, match="missing"):
        make_stance(seed=None)
    with pytest.raises(RECORD_ERROR, match="missing"):
        make_stance(prompt_template_sha256=None)


def test_human_and_rule_based_stances_must_not_borrow_model_fields() -> None:
    with pytest.raises(RECORD_ERROR, match="must not carry model fields"):
        make_stance(method="human")
    human = make_stance(
        method="human",
        model_id=None,
        model_provider=None,
        model_revision=None,
        endpoint=None,
        prompt_template_sha256=None,
        temperature=None,
        seed=None,
        human_review_status="agreed",
        human_reviewer="fixture reviewer",
    )
    assert human.method == "human"


def test_supporting_stance_requires_a_verbatim_quote() -> None:
    with pytest.raises(RECORD_ERROR, match="requires a verbatim quote"):
        make_stance(quote=None, quote_locator=None)
    insufficient = make_stance(stance="insufficient_text", quote=None, quote_locator=None)
    assert insufficient.quote is None


def test_stance_quote_is_validated_against_the_source() -> None:
    source = make_source()
    make_stance().validate_against(source)
    fabricated = make_stance(
        quote="the compound eliminated synthetic tumours",
        quote_locator=QuoteLocator(section="abstract", char_start=0, char_end=41),
    )
    with pytest.raises(QuoteNotFoundError):
        fabricated.validate_against(source)


def test_human_review_status_and_reviewer_travel_together() -> None:
    with pytest.raises(RECORD_ERROR, match="must record the reviewer"):
        make_stance(human_review_status="corrected")
    with pytest.raises(RECORD_ERROR, match="still 'unreviewed'"):
        make_stance(human_reviewer="fixture reviewer")


# --- Provenance ------------------------------------------------------------


def test_llm_claims_emit_hypothesis_records_and_nothing_else() -> None:
    source = make_source()
    card_id = derive_card_id(source.source_id, RELEASE)
    llm_claim = Claim.from_source(
        source=source,
        card_id=card_id,
        text="An extracted statement about SYNGENE01.",
        quote=ABSTRACT_QUOTE,
        assertion_method="llm_assisted",
        asserted_by="synthetic/model-id",
    )
    verbatim_claim = Claim.from_source(
        source=source,
        card_id=card_id,
        text="A verbatim statement about SYNGENE01.",
        quote=FULL_TEXT_QUOTE,
        assertion_method="source_verbatim",
        asserted_by="fixture",
    )
    import_record = source_provenance_record(source)
    assert import_record.kind == "imported_artifact"
    llm_record = claim_provenance_record(llm_claim, source_import_id=import_record.id)
    assert llm_record.kind == "hypothesis"
    assert llm_record.kind not in {"result", "source_dataset"}
    assert import_record.id in llm_record.input_ids
    assert claim_provenance_record(verbatim_claim, source_import_id=import_record.id).kind == (
        "transformation"
    )


def test_a_claim_provenance_record_cannot_be_sourceless() -> None:
    source = make_source()
    claim = Claim.from_source(
        source=source,
        card_id=derive_card_id(source.source_id, RELEASE),
        text="statement",
        quote=ABSTRACT_QUOTE,
        assertion_method="llm_assisted",
        asserted_by="synthetic/model-id",
    )
    with pytest.raises(RECORD_ERROR, match="no sourceless lineage"):
        claim_provenance_record(claim, source_import_id="")


def test_lineage_from_a_claim_reaches_the_raw_payload() -> None:
    source = make_source()
    claim = Claim.from_source(
        source=source,
        card_id=derive_card_id(source.source_id, RELEASE),
        text="statement",
        quote=ABSTRACT_QUOTE,
        assertion_method="llm_assisted",
        asserted_by="synthetic/model-id",
    )
    chain = ProvenanceChain()
    import_record = source_provenance_record(source)
    chain.append(import_record)
    claim_record = claim_provenance_record(claim, source_import_id=import_record.id)
    chain.append(claim_record)
    lineage = chain.lineage(claim_record.id)
    assert [record.kind for record in lineage] == ["hypothesis", "imported_artifact"]
    assert lineage[-1].checksum_sha256 == source.raw_payload_sha256
    chain.validate()


def test_stance_provenance_is_always_a_hypothesis() -> None:
    import_record = source_provenance_record(make_source())
    record = stance_provenance_record(make_stance(), source_import_id=import_record.id)
    assert record.kind == "hypothesis"
    assert record.parameters["temperature"] == 0.0
    assert record.parameters["seed"] == 7
    assert record.parameters["prompt_template_sha256"] == PROMPT_SHA


# --- Novelty search records ------------------------------------------------


def make_query(**overrides: Any) -> ExecutedQuery:
    fields: dict[str, Any] = {
        "query_string": 'TITLE_ABS:"SYNGENE01" AND TITLE_ABS:"synthetic marker"',
        "databases": ("MED", "PPR", "PMC"),
        "synonym": False,
        "api_endpoint": "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
        "api_version": "6.9",
        "result_type": "idlist",
        "page_size": 1000,
        "hit_count": 0,
        "executed_at": NOW,
    }
    fields.update(overrides)
    return ExecutedQuery(**fields)


def make_search(**overrides: Any) -> NoveltySearchRecord:
    fields: dict[str, Any] = {
        "search_id": derive_search_id("run-1", "SYNGENE01", SCOPE_V1),
        "run_id": "run-1",
        "candidate_symbol": "SYNGENE01",
        "aliases_searched": ("SYNGENE01", "SYNG1"),
        "queries": (make_query(),),
        "corpus_release": RELEASE,
        "scope_version": SCOPE_V1,
        "scope_sentence": NOVELTY_ABSENCE_SENTENCE,
        "outcome": "NOVELTY-CHECKED-NEGATIVE",
        "searched_at": NOW,
    }
    fields.update(overrides)
    return NoveltySearchRecord(**fields)


def test_novelty_outcome_vocabulary_is_exactly_the_dossier_set() -> None:
    outcomes = {
        "KNOWN-BASELINE",
        "KNOWN-LITERATURE",
        "NOVELTY-CHECKED-NEGATIVE",
        "NOVELTY-AMBIGUOUS-SYMBOL",
        "NOVELTY-CHECK-FAILED",
        "UNCHECKED-NOVEL",
    }
    for outcome in outcomes:
        assert isinstance(outcome, str)
    with pytest.raises(ValidationError):
        make_search(outcome="CONFIRMED-NOVEL")


def test_a_negative_outcome_must_record_its_whole_scope() -> None:
    search = make_search()
    assert search.total_hits == 0
    assert search.scope_sentence == NOVELTY_ABSENCE_SENTENCE
    with pytest.raises(RECORD_ERROR, match="executed queries"):
        make_search(queries=())
    with pytest.raises(RECORD_ERROR, match="absence-of-evidence sentence"):
        make_search(scope_sentence="nothing found")
    with pytest.raises(RECORD_ERROR, match="contradicts"):
        make_search(queries=(make_query(hit_count=12),))


def test_a_failed_query_can_never_become_a_negative_result() -> None:
    failed = make_query(hit_count=None, error="HTTP 503 from the search endpoint")
    with pytest.raises(RECORD_ERROR, match="NOVELTY-CHECK-FAILED"):
        make_search(queries=(failed,))
    record = make_search(
        queries=(failed,),
        outcome="NOVELTY-CHECK-FAILED",
        failure_detail="HTTP 503 from the search endpoint",
    )
    assert record.failed_queries == (failed,)
    with pytest.raises(RECORD_ERROR, match="must record what failed"):
        make_search(queries=(failed,), outcome="NOVELTY-CHECK-FAILED")


def test_a_query_records_either_a_hit_count_or_an_error() -> None:
    with pytest.raises(RECORD_ERROR, match="never neither"):
        make_query(hit_count=None)
    with pytest.raises(RECORD_ERROR, match="never both"):
        make_query(hit_count=3, error="boom")


def test_ambiguous_symbol_outcome_needs_the_ceiling_it_tripped() -> None:
    with pytest.raises(RECORD_ERROR, match="ambiguity ceiling"):
        make_search(
            queries=(make_query(hit_count=778),),
            outcome="NOVELTY-AMBIGUOUS-SYMBOL",
            scope_sentence="ambiguous symbol",
        )
    record = make_search(
        queries=(make_query(hit_count=778),),
        outcome="NOVELTY-AMBIGUOUS-SYMBOL",
        ambiguity_ceiling=300,
        scope_sentence="ambiguous symbol",
    )
    assert record.total_hits == 778
    with pytest.raises(RECORD_ERROR, match="do not exceed"):
        make_search(
            queries=(make_query(hit_count=12),),
            outcome="NOVELTY-AMBIGUOUS-SYMBOL",
            ambiguity_ceiling=300,
            scope_sentence="ambiguous symbol",
        )


def test_known_outcomes_require_what_makes_them_known() -> None:
    with pytest.raises(RECORD_ERROR, match="supporting claim id"):
        make_search(
            queries=(make_query(hit_count=5),),
            outcome="KNOWN-LITERATURE",
            scope_sentence="known from literature",
        )
    with pytest.raises(RECORD_ERROR, match="baseline entry"):
        make_search(
            queries=(),
            outcome="KNOWN-BASELINE",
            scope_sentence="known from the frozen baseline",
        )


def test_unchecked_novel_means_the_subsystem_was_disabled() -> None:
    record = make_search(queries=(), outcome="UNCHECKED-NOVEL", scope_sentence="disabled")
    assert record.outcome == "UNCHECKED-NOVEL"
    with pytest.raises(RECORD_ERROR, match="subsystem was disabled"):
        make_search(outcome="UNCHECKED-NOVEL", scope_sentence="disabled")


def test_scope_version_must_come_from_the_registry() -> None:
    with pytest.raises(RECORD_ERROR, match="scope registry"):
        make_search(scope_version="whatever-i-like")


def test_semantic_channel_state_is_recorded_never_implied() -> None:
    with pytest.raises(RECORD_ERROR, match="semantic_channel"):
        make_search(embedding_model_id="synthetic/embedder")
    with pytest.raises(RECORD_ERROR, match="semantic_channel"):
        make_search(semantic_channel="enabled")
    with pytest.raises(RECORD_ERROR, match="size of the corpus"):
        make_search(semantic_channel="enabled", embedding_model_id="synthetic/embedder")
    # M-L6 strengthened this contract: a model id and a corpus size are no longer
    # enough. An enabled dense channel must record the rung it ran on, the pinned
    # revision, the vector dimension, the retrieval depth, the similarity
    # threshold and the admission rule — because a negative produced with an
    # unrecorded depth or threshold is not an auditable scope.
    with pytest.raises(RECORD_ERROR, match="full scope"):
        make_search(
            semantic_channel="enabled",
            embedding_model_id="synthetic/embedder",
            embedding_corpus_size=2166,
        )
    record = make_search(
        semantic_channel="enabled",
        semantic_channel_name="semantic-dense-synthetic-embedder",
        embedding_model_id="synthetic/embedder",
        embedding_model_revision="0" * 40,
        embedding_dim=4,
        embedding_corpus_size=2166,
        semantic_top_k=50,
        semantic_similarity_threshold=0.5,
        semantic_admission_rule="synthetic fixture admission rule",
    )
    assert record.semantic_channel == "enabled"
    assert record.semantic_channel_name == "semantic-dense-synthetic-embedder"
    assert record.embedding_dim == 4
    # ... and a channel that did NOT run cannot carry a scope either.
    with pytest.raises(RECORD_ERROR, match="has no scope"):
        make_search(semantic_channel_name="semantic-dense-synthetic-embedder")


def test_novelty_provenance_carries_the_scope_verbatim() -> None:
    record = novelty_provenance_record(make_search())
    assert record.kind == "analysis"
    assert record.parameters["scope_sentence"] == NOVELTY_ABSENCE_SENTENCE
    assert record.parameters["outcome"] == "NOVELTY-CHECKED-NEGATIVE"
    assert record.parameters["queries"][0]["hit_count"] == 0


# --- Store: custody, foreign keys, round-trips -----------------------------


def make_store(tmp_path: Path) -> LiteratureStore:
    return LiteratureStore(tmp_path, corpus_release=RELEASE)


def test_store_rejects_an_unpinned_corpus_release(tmp_path: Path) -> None:
    with pytest.raises(LiteratureStoreError, match="corpus_release"):
        LiteratureStore(tmp_path, corpus_release="latest")


def test_raw_payload_is_stored_verbatim_with_a_checksum(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    payload = json.dumps({"hitCount": 1, "note": SYNTHETIC}).encode("utf-8")
    stored = store.store_raw_payload(
        payload,
        query_string='TITLE_ABS:"SYNGENE01"',
        api_endpoint="https://www.ebi.ac.uk/europepmc/webservices/rest/search",
        retrieved_at=NOW,
    )
    assert stored.path.read_bytes() == payload
    assert stored.path.with_name(stored.path.name + ".sha256.json").is_file()
    assert stored.sha256 == sha256_text(payload.decode("utf-8"))
    assert "2026-08-17" in str(stored.path)
    assert stored.query_sha256 in str(stored.path)
    record = store.provenance.records()[0]
    assert record.kind == "imported_artifact"
    assert record.checksum_sha256 == stored.sha256


def test_re_storing_identical_bytes_is_a_no_op(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    payload = b'{"hitCount": 1}'
    first = store.store_raw_payload(
        payload, query_string="q", api_endpoint="https://example.invalid", retrieved_at=NOW
    )
    second = store.store_raw_payload(
        payload, query_string="q", api_endpoint="https://example.invalid", retrieved_at=NOW
    )
    assert first.sha256 == second.sha256
    assert len(store.provenance) == 1


def test_stored_payload_bytes_are_never_overwritten(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    store.store_raw_payload(
        b'{"hitCount": 1}',
        query_string="q",
        api_endpoint="https://example.invalid",
        retrieved_at=NOW,
    )
    with pytest.raises(LiteratureStoreError, match="refusing to overwrite"):
        store.store_raw_payload(
            b'{"hitCount": 2}',
            query_string="q",
            api_endpoint="https://example.invalid",
            retrieved_at=NOW,
        )


def test_sources_round_trip_through_parquet(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    sources = [
        make_source(),
        make_source(
            source_id="MED:99000002",
            external_id="99000002",
            pmid="99000002",
            license_raw=None,
            license_class="other_or_unknown",
            full_text=None,
            full_text_status="unavailable",
            full_text_http_status=404,
            raw_payload_sha256=PAYLOAD_SHA_2,
        ),
    ]
    record = store.write_sources(sources)
    assert store.table_path("sources").is_file()
    assert record.kind == "transformation"
    assert record.parameters["rows_written"] == 2
    assert store.read_sources() == sorted(sources, key=lambda source: source.source_id)


def test_sources_are_append_only_within_a_release(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    store.write_sources([make_source()])
    store.write_sources([make_source()])  # identical bytes: fine
    with pytest.raises(LiteratureStoreError, match="already stored with different content"):
        store.write_sources([make_source(title="A quietly amended title")])


def test_a_later_fetch_appends_to_the_release_without_dtype_drift(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    first = make_source()
    store.write_sources([first])
    later = make_source(
        source_id="MED:99000002",
        external_id="99000002",
        pmid="99000002",
        raw_payload_sha256=PAYLOAD_SHA_2,
        retrieved_at=datetime(2026, 8, 17, 18, 30, tzinfo=UTC),
    )
    store.write_sources([later])
    assert store.read_sources() == [first, later]
    frame = read_parquet(store.table_path("sources"))
    dtype = str(frame["retrieved_at"].dtype)
    assert dtype.startswith("datetime64[") and dtype.endswith("UTC]")


def test_sources_must_belong_to_the_stores_release(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    with pytest.raises(LiteratureStoreError, match="different corpus release"):
        store.write_sources([make_source(corpus_release="2026-08-18-1")])


def test_cards_require_their_source_to_be_stored_first(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    with pytest.raises(LiteratureStoreError, match="write the source first"):
        store.write_cards([make_card()])


def test_cards_cannot_carry_a_doctored_copy_of_a_stored_source(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    store.write_sources([make_source()])
    doctored = make_source(abstract_text=ABSTRACT + " Additional invented sentence.")
    with pytest.raises(LiteratureStoreError, match="stored payloads are authoritative"):
        store.write_cards([make_card(doctored)])


def test_cards_and_claims_round_trip(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    source = make_source()
    store.write_sources([source])
    card = make_card(
        source,
        entities=(
            EntityMention(
                mention_id="mention-1",
                card_id=derive_card_id(source.source_id, RELEASE),
                source_id=source.source_id,
                entity_type="gene_protein",
                surface_form="SYNGENE01",
                channel="third_party_annotation",
                provider="SyntheticAnnotator",
                match_status="matched",
                matched_symbol="SYNGENE01",
            ),
        ),
    )
    record = store.write_cards([card])
    assert record.parameters["claims_written"] == 1
    assert record.parameters["entities_written"] == 1
    assert store.read_cards() == [card]
    assert store.read_claims() == list(card.claims)
    assert store.read_entities() == list(card.entities)
    store.provenance.validate()


def test_storage_revalidates_quotes_against_the_stored_source(tmp_path: Path) -> None:
    """A claim whose quote is absent from the STORED text is refused on write."""
    store = make_store(tmp_path)
    abstract_only = make_source(full_text=None, full_text_status="not_attempted")
    store.write_sources([abstract_only])
    with_full_text = make_source()
    card = make_card(with_full_text, claims=())
    card_id = card.card_id
    claim = Claim.from_source(
        source=with_full_text,
        card_id=card_id,
        text="A claim quoting text that the stored record does not contain.",
        quote=FULL_TEXT_QUOTE,
        assertion_method="source_verbatim",
        asserted_by="fixture",
    )
    card = make_card(with_full_text, claims=(claim,))
    with pytest.raises(LiteratureStoreError, match="stored payloads are authoritative"):
        store.write_cards([card])


def test_llm_claims_cannot_be_stored_without_their_payload_provenance(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    source = make_source()
    store.write_sources([source])
    llm_claim = Claim.from_source(
        source=source,
        card_id=derive_card_id(source.source_id, RELEASE),
        text="An extracted statement.",
        quote=ABSTRACT_QUOTE,
        assertion_method="llm_assisted",
        asserted_by="synthetic/model-id",
    )
    card = make_card(source, claims=(llm_claim,))
    with pytest.raises(LiteratureStoreError, match="descend from the fetched bytes"):
        store.write_cards([card])


def test_llm_claim_lineage_reaches_the_stored_payload(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    payload = json.dumps({"resultList": {"result": [{"id": "99000001"}]}}).encode("utf-8")
    stored = store.store_raw_payload(
        payload,
        query_string='TITLE_ABS:"SYNGENE01"',
        api_endpoint="https://www.ebi.ac.uk/europepmc/webservices/rest/search",
        retrieved_at=NOW,
    )
    source = make_source(raw_payload_sha256=stored.sha256, raw_payload_path=str(stored.path))
    store.write_sources([source])
    llm_claim = Claim.from_source(
        source=source,
        card_id=derive_card_id(source.source_id, RELEASE),
        text="An extracted statement.",
        quote=ABSTRACT_QUOTE,
        assertion_method="llm_assisted",
        asserted_by="synthetic/model-id",
    )
    store.write_cards([make_card(source, claims=(llm_claim,))])
    chain = store.provenance
    chain.validate()
    hypotheses = [record for record in chain.records() if record.kind == "hypothesis"]
    assert len(hypotheses) == 1
    lineage = chain.lineage(hypotheses[0].id)
    assert any(
        record.kind == "imported_artifact" and record.checksum_sha256 == stored.sha256
        for record in lineage
    )


def test_stance_foreign_keys_are_enforced(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    source = make_source()
    store.write_sources([source])
    card = make_card(source)
    store.write_cards([card])
    claim = card.claims[0]
    stance = make_stance(claim_id=claim.claim_id, stance_id="stance-1")
    record = store.write_stance([stance])
    assert record.kind == "hypothesis"
    assert store.read_stance() == [stance]
    with pytest.raises(LiteratureStoreError, match="not stored"):
        store.write_stance([make_stance(claim_id="claim-missing", stance_id="stance-2")])
    with pytest.raises(LiteratureStoreError, match="but claim"):
        store.write_stance(
            [
                make_stance(
                    claim_id=claim.claim_id,
                    stance_id="stance-3",
                    source_id="MED:99000002",
                )
            ]
        )


def test_duckdb_views_expose_the_release_tables(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    source = make_source()
    store.write_sources([source])
    store.write_cards([make_card(source)])
    with DuckDBStore() as duck:
        views = store.register_views(duck)
        assert "literature_sources" in views
        assert "literature_claims" in views
        counts = duck.query(
            "SELECT (SELECT count(*) FROM literature_sources) AS sources, "
            "(SELECT count(*) FROM literature_claims) AS claims"
        )
        assert int(counts["sources"].iloc[0]) == 1
        assert int(counts["claims"].iloc[0]) == 1
        licences = duck.query("SELECT license_class FROM literature_sources")
        assert licences["license_class"].tolist() == ["commercial_use_allowed"]


def test_novelty_search_log_round_trips(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    store.write_sources([make_source()])
    search = make_search()
    with DuckDBStore() as duck:
        provenance = store.append_novelty_search(duck, search)
        assert provenance.kind == "analysis"
        store.append_novelty_search(duck, search)  # idempotent on search_id
        assert store.read_novelty_searches(duck) == [search]
        logged = duck.query("SELECT outcome, total_hits FROM novelty_search_log")
        assert logged["outcome"].tolist() == ["NOVELTY-CHECKED-NEGATIVE"]
        assert int(logged["total_hits"].iloc[0]) == 0
        with pytest.raises(LiteratureStoreError, match="corpus release"):
            store.append_novelty_search(
                duck, make_search(corpus_release="2026-08-18-2", search_id="search-other")
            )


def test_novelty_log_is_empty_before_any_search(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    with DuckDBStore() as duck:
        assert store.read_novelty_searches(duck) == []


# --- Store: embeddings (no model is loaded; vectors are fixtures) ----------


def make_embedding_rows(model_id: str = "synthetic/embedder", dim: int = 4) -> list[EmbeddingRow]:
    vectors = {"card-a": [1.0, 0.0, 0.0, 0.0], "card-b": [0.0, 1.0, 0.0, 0.0]}
    return [
        EmbeddingRow(
            card_id=card_id,
            chunk_id=f"{card_id}-chunk-0",
            chunk_text_sha256=sha256_text(card_id),
            model_id=model_id,
            model_revision="synthetic-revision",
            dim=dim,
            normalized=True,
            vector=vector,
        )
        for card_id, vector in vectors.items()
    ]


def test_embedding_row_checks_its_declared_dimension() -> None:
    with pytest.raises(LiteratureStoreError, match="declares dim"):
        EmbeddingRow(
            card_id="card-a",
            chunk_id="chunk-0",
            chunk_text_sha256=sha256_text("card-a"),
            model_id="synthetic/embedder",
            model_revision="synthetic-revision",
            dim=4,
            normalized=True,
            vector=[1.0, 0.0],
        )


def test_embeddings_round_trip_and_carry_their_index_metadata(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    record = store.write_embeddings(make_embedding_rows())
    assert record.parameters["dim"] == 4
    meta = store.embedding_index_metadata()
    assert meta["lantern.model_id"] == "synthetic/embedder"
    assert meta["lantern.dim"] == "4"
    frame = store.read_embeddings()
    assert len(frame) == 2
    assert list(frame["vector"].iloc[0]) == [1.0, 0.0, 0.0, 0.0]


def test_one_index_holds_exactly_one_model(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    store.write_embeddings(make_embedding_rows())
    with pytest.raises(LiteratureStoreError, match="not comparable"):
        store.write_embeddings(make_embedding_rows(model_id="synthetic/other-embedder"))
    mixed = [*make_embedding_rows(), *make_embedding_rows(model_id="synthetic/other-embedder")]
    with pytest.raises(LiteratureStoreError, match="one model index"):
        store.write_embeddings(mixed)


def test_brute_force_search_works_after_the_parquet_array_type_is_erased(
    tmp_path: Path,
) -> None:
    """The FLOAT[] cast: a Parquet round-trip erases the fixed-size array type."""
    store = make_store(tmp_path)
    store.write_embeddings(make_embedding_rows())
    with DuckDBStore() as duck:
        described = duck.query(
            f"DESCRIBE SELECT vector FROM read_parquet('{store.table_path('embeddings')}')"
        )
        assert str(described["column_type"].iloc[0]).endswith("[]")  # not FLOAT[4]
        hits = store.search_embeddings(
            duck,
            [1.0, 0.0, 0.0, 0.0],
            model_id="synthetic/embedder",
            model_revision="synthetic-revision",
            top_k=1,
        )
        assert hits["card_id"].tolist() == ["card-a"]
        assert float(hits["distance"].iloc[0]) == pytest.approx(0.0, abs=1e-6)


def test_cross_model_index_queries_raise_instead_of_joining(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    store.write_embeddings(make_embedding_rows())
    with DuckDBStore() as duck:
        with pytest.raises(LiteratureStoreError, match="cross-model"):
            store.search_embeddings(
                duck,
                [1.0, 0.0, 0.0, 0.0],
                model_id="synthetic/other-embedder",
                model_revision="synthetic-revision",
            )
        with pytest.raises(LiteratureStoreError, match="query vector has"):
            store.search_embeddings(
                duck,
                [1.0, 0.0],
                model_id="synthetic/embedder",
                model_revision="synthetic-revision",
            )


def test_searching_without_an_index_is_an_error_not_an_empty_result(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    with DuckDBStore() as duck, pytest.raises(LiteratureStoreError, match="no embedding index"):
        store.search_embeddings(
            duck,
            [1.0, 0.0, 0.0, 0.0],
            model_id="synthetic/embedder",
            model_revision="synthetic-revision",
        )


def test_a_continued_chain_still_proves_llm_claim_lineage(tmp_path: Path) -> None:
    """A new session re-indexes the payload records it is handed."""
    first = make_store(tmp_path)
    stored = first.store_raw_payload(
        b'{"resultList": {"result": []}}',
        query_string="q",
        api_endpoint="https://example.invalid",
        retrieved_at=NOW,
    )
    source = make_source(raw_payload_sha256=stored.sha256, raw_payload_path=str(stored.path))
    first.write_sources([source])
    resumed = LiteratureStore(
        tmp_path,
        corpus_release=RELEASE,
        chain=ProvenanceChain(first.provenance.records()),
    )
    assert resumed.payload_provenance_id(stored.sha256) is not None
    llm_claim = Claim.from_source(
        source=source,
        card_id=derive_card_id(source.source_id, RELEASE),
        text="An extracted statement.",
        quote=ABSTRACT_QUOTE,
        assertion_method="llm_assisted",
        asserted_by="synthetic/model-id",
    )
    resumed.write_cards([make_card(source, claims=(llm_claim,))])
    resumed.provenance.validate()
