"""Tests for the M-L3 seeded evidence card set.

Fixture-only and offline. Every source, quote and symbol constructed here is
SYNTHETIC TEST DATA - NOT LITERATURE EVIDENCE: no real abstract text is
reproduced in this file (stored abstracts are storable but not
redistributable), so the tests exercise the seed MACHINERY on synthetic specs
and check the shipped specs' STRUCTURE only. The shipped specs carry NO quote
text at all — only offset + sha256 references (``QuoteRef``) — and are resolved
against the real stored corpus when the set is built: ``build_seed_cards``
hash-verifies every referenced span or raises.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from lantern.datasets.literature.queries import SEED_SUPPLEMENT_IDS
from lantern.literature import (
    LiteratureStore,
    QuoteNotFoundError,
    SourceRecord,
    sha256_text,
)
from lantern.literature.seed import (
    DHX9_TRIAL_REGISTRY_RECORDS,
    SEED_CARD_SPECS,
    SEED_NEGATIVE_EVIDENCE,
    SEED_SOURCE_IDS,
    WRN_TRIAL_REGISTRY_RECORDS,
    QuoteRef,
    SeedCardSpec,
    SeedClaimSpec,
    build_seed_cards,
    card_summary,
    quote_ref_for,
)

SYNTHETIC = "SYNTHETIC TEST DATA - NOT LITERATURE EVIDENCE"
RELEASE = "2026-08-17-1"
NOW = datetime(2026, 8, 17, tzinfo=UTC)
PAYLOAD_SHA = sha256_text("synthetic-seed-payload")

ABSTRACT = (
    "SYNTHETIC FIXTURE ABSTRACT. Cells carrying the synthetic marker SYNMARK-2\n"
    "showed reduced viability after knockout of SYNGENE07 in culture. A second\n"
    "synthetic sentence records that nothing here is a real finding."
)
QUOTE = "reduced viability after knockout of SYNGENE07 in culture"


def make_source(**overrides: Any) -> SourceRecord:
    """Build a synthetic Europe PMC source record (never a real publication)."""
    fields: dict[str, Any] = {
        "source_id": "MED:98000001",
        "source_db": "MED",
        "external_id": "98000001",
        "pmid": "98000001",
        "title": f"{SYNTHETIC}: synthetic SYNGENE07 dependency",
        "abstract_text": ABSTRACT,
        "source_url": "https://europepmc.org/article/MED/98000001",
        "pub_type_list": ("research-article", "Journal Article"),
        "is_open_access": False,
        "license_raw": None,
        "license_class": "other_or_unknown",
        "full_text_status": "not_open_access",
        "retrieved_at": NOW,
        "query_string": 'TITLE_ABS:"SYNGENE07"',
        "api_endpoint": "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
        "api_version": "6.9",
        "raw_payload_path": "data/raw/literature/europepmc/seed/response-0000.json",
        "raw_payload_sha256": PAYLOAD_SHA,
        "corpus_release": RELEASE,
    }
    fields.update(overrides)
    return SourceRecord(**fields)


def make_spec(**overrides: Any) -> SeedCardSpec:
    """Build a synthetic seed-card spec (quotes travel as refs, never text)."""
    ref = quote_ref_for(make_source(), QUOTE)
    fields: dict[str, Any] = {
        "key": "synthetic2026",
        "source_id": "MED:98000001",
        "citation_key": None,
        "genes": ("SYNGENE07",),
        "tier_assigned": "cell_culture",
        "tier_method": "human_confirmed",
        "tier_rationale_ref": ref,
        "claims": (
            SeedClaimSpec(
                text="Synthetic claim restating the synthetic quote.",
                quote_ref=ref,
                experimental_system="synthetic cell culture",
                cancer_types=("synthetic carcinoma",),
            ),
        ),
        "dossier_reference": "synthetic fixture, no dossier section",
    }
    fields.update(overrides)
    return SeedCardSpec(**fields)


# --- the shipped specs: structure only -------------------------------------


def test_shipped_specs_are_internally_consistent() -> None:
    """Keys and sources are unique, and every spec is completely specified."""
    keys = [spec.key for spec in SEED_CARD_SPECS]
    assert len(set(keys)) == len(keys)
    source_ids = [spec.source_id for spec in SEED_CARD_SPECS]
    assert len(set(source_ids)) == len(source_ids)
    for spec in SEED_CARD_SPECS:
        assert spec.genes, f"{spec.key}: a seed card must name the symbols it is about"
        assert spec.claims, f"{spec.key}: a seed card without a claim carries no evidence"
        assert (spec.tier_assigned is None) == (spec.tier_method is None)
        assert spec.dossier_reference
        for claim in spec.claims:
            ref = claim.quote_ref
            assert 0 <= ref.char_start < ref.char_end, f"{spec.key}: ref must span text"
            assert len(ref.sha256) == 64 and int(ref.sha256, 16) >= 0
            assert claim.text.strip()
            # M-L3 is zero-LLM: nothing in the shipped set may be llm_assisted.
            assert claim.assertion_method != "llm_assisted"


def test_shipped_specs_carry_no_quote_text() -> None:
    """The committed spec constants ship offsets + hashes only, never spans.

    Abstract text is storable for local research but NOT redistributable
    (0006 §3.4); a literal quote in this repository would redistribute it. The
    machine-checkable invariant: no spec dict contains a 'quote' string field.
    """
    for spec in SEED_CARD_SPECS:
        payload = spec.as_dict()
        assert "tier_rationale_quote" not in payload
        for claim in payload["claims"]:
            assert "quote" not in claim
            assert set(claim["quote_ref"]) == {"char_start", "char_end", "sha256"}


def test_mechanically_tiered_specs_use_source_metadata() -> None:
    """Preprint/review cards declare ``source_metadata``, never a human tier."""
    for spec in SEED_CARD_SPECS:
        if spec.tier_assigned in {"preprint", "review_commentary"}:
            assert spec.tier_method == "source_metadata"
            assert spec.tier_rationale_ref is None


def test_seed_supplement_ids_match_the_seed_spec() -> None:
    """The fetch contract and the card spec cannot drift apart."""
    supplement = {f"{source}:{ext_id}" for source, ext_id in SEED_SUPPLEMENT_IDS}
    assert supplement <= set(SEED_SOURCE_IDS)


# --- registry records and negative evidence --------------------------------


def test_registry_records_are_registrations_not_results() -> None:
    """Six WRN programs plus the cautionary precedent, every one hasResults=false."""
    assert len(WRN_TRIAL_REGISTRY_RECORDS) == 6
    assert len(DHX9_TRIAL_REGISTRY_RECORDS) == 1
    for record in (*WRN_TRIAL_REGISTRY_RECORDS, *DHX9_TRIAL_REGISTRY_RECORDS):
        assert record.has_results is False
        assert record.evidence_tier == "trial_registry_record"
        assert record.registry_id.startswith("NCT")
        assert record.source
    unverified = [record for record in WRN_TRIAL_REGISTRY_RECORDS if record.identity_unverified]
    assert len(unverified) == 1, "the VVD-214/VVD-133214 identity case must be held apart"
    assert unverified[0].note is not None


def test_four_negative_evidence_records_including_the_unresolved_conflict() -> None:
    """The dossier mandates four; the conflict carries both sides and no resolution."""
    assert len(SEED_NEGATIVE_EVIDENCE) == 4
    by_key = {record.key: record for record in SEED_NEGATIVE_EVIDENCE}
    assert set(by_key) == {
        "wrn-no-clinical-results",
        "wrn-on-target-resistance",
        "dhx9-atx559-terminated",
        "wrn-mus81-vs-mrn",
    }
    no_results = by_key["wrn-no-clinical-results"]
    assert len(no_results.registry_ids) == 6
    assert no_results.status_line is not None
    conflict = by_key["wrn-mus81-vs-mrn"]
    assert conflict.is_conflict
    assert len(conflict.source_ids) == 2, "both sides of a conflict are recorded"
    assert "resolve" not in conflict.description.lower() or "not resolved" in (
        conflict.description.lower()
    )


# --- the builder ------------------------------------------------------------


def test_build_seed_cards_binds_every_quote_verbatim() -> None:
    """A built card carries the located quote and the curated tier."""
    seed = build_seed_cards(
        [make_source()], corpus_release=RELEASE, created_at=NOW, specs=[make_spec()]
    )
    assert seed.missing_source_ids == ()
    (card,) = seed.cards
    (claim,) = card.claims
    assert claim.quote == QUOTE
    assert claim.assertion_method == "source_verbatim"
    assert "zero LLM" in claim.asserted_by
    assert card.tier_assigned == "cell_culture"
    assert card.tier_method == "human_confirmed"
    assert seed.card_by_key["synthetic2026"] is card
    assert seed.cards_for_symbol("syngene07") == ((seed.specs[0], card),)


def test_missing_source_yields_no_card_and_is_reported() -> None:
    """A source the corpus does not hold is recorded as missing, never invented."""
    seed = build_seed_cards([], corpus_release=RELEASE, created_at=NOW, specs=[make_spec()])
    assert seed.cards == ()
    assert seed.missing_source_ids == ("MED:98000001",)
    assert seed.as_dict()["missing_source_ids"] == ["MED:98000001"]


def test_drifted_quote_raises_rather_than_seeding() -> None:
    """A ref whose span no longer hashes to the curated sha cannot become a card.

    The drift case: the stored abstract changed (a re-fetch, a tamper) so the
    offsets now select different text. The hash check catches it loudly.
    """
    good = quote_ref_for(make_source(), QUOTE)
    drifted = QuoteRef(
        char_start=good.char_start,
        char_end=good.char_end,
        sha256=sha256_text("a curated span the stored text no longer contains"),
    )
    spec = make_spec(
        claims=(SeedClaimSpec(text="Paraphrase presented as a quote.", quote_ref=drifted),)
    )
    with pytest.raises(QuoteNotFoundError, match="drifted"):
        build_seed_cards([make_source()], corpus_release=RELEASE, created_at=NOW, specs=[spec])


def test_out_of_range_ref_raises() -> None:
    """A ref that does not fit the stored text is refused, never clamped."""
    bad = QuoteRef(char_start=10, char_end=100_000, sha256=sha256_text(QUOTE))
    spec = make_spec(claims=(SeedClaimSpec(text="Out-of-range ref.", quote_ref=bad),))
    with pytest.raises(QuoteNotFoundError, match="does not fit"):
        build_seed_cards([make_source()], corpus_release=RELEASE, created_at=NOW, specs=[spec])


def test_tier_rationale_ref_must_also_verify() -> None:
    """The tier's own justification is held to the same standard as a claim."""
    good = quote_ref_for(make_source(), QUOTE)
    spec = make_spec(
        tier_rationale_ref=QuoteRef(
            char_start=good.char_start,
            char_end=good.char_end,
            sha256=sha256_text("a rationale nobody published"),
        )
    )
    with pytest.raises((ValidationError, QuoteNotFoundError), match="drifted"):
        build_seed_cards([make_source()], corpus_release=RELEASE, created_at=NOW, specs=[spec])


def test_mechanical_tier_beats_the_seed_spec() -> None:
    """A preprint cannot be seeded as peer-reviewed cell-culture evidence."""
    preprint = make_source(
        source_id="PPR:PPR98001",
        source_db="PPR",
        external_id="PPR98001",
        pmid=None,
        pub_type_list=("Preprint",),
        source_url="https://europepmc.org/article/PPR/PPR98001",
    )
    spec = make_spec(source_id="PPR:PPR98001", tier_assigned="cell_culture")
    with pytest.raises((ValidationError, ValueError)):
        build_seed_cards([preprint], corpus_release=RELEASE, created_at=NOW, specs=[spec])


def test_corpus_release_mismatch_is_refused() -> None:
    """A card may not mix a source captured in another snapshot."""
    with pytest.raises(ValueError, match="corpus release"):
        build_seed_cards(
            [make_source(corpus_release="2026-08-16-1")],
            corpus_release=RELEASE,
            created_at=NOW,
            specs=[make_spec()],
        )


def test_card_summary_carries_licence_but_no_source_text() -> None:
    """Emitted cards travel with a licence note and only the bound quote."""
    seed = build_seed_cards(
        [make_source()], corpus_release=RELEASE, created_at=NOW, specs=[make_spec()]
    )
    payload = card_summary(seed.cards[0])
    assert "abstract_text" not in payload["source"]
    assert "full_text" not in payload["source"]
    assert payload["source"]["license_class"] == "other_or_unknown"
    assert "NOT" in payload["source"]["redistribution_note"]
    assert payload["claims"][0]["quote"] == QUOTE


def test_seed_set_round_trips_through_the_store(tmp_path: Path) -> None:
    """Cards written to the store come back identical, re-validated on read."""
    source = make_source()
    store = LiteratureStore(tmp_path, corpus_release=RELEASE)
    store.write_sources([source])
    seed = build_seed_cards([source], corpus_release=RELEASE, created_at=NOW, specs=[make_spec()])
    store.write_cards(list(seed.cards))

    reread = LiteratureStore(tmp_path, corpus_release=RELEASE)
    stored = reread.read_cards()
    assert len(stored) == 1
    assert stored[0].card_id == seed.cards[0].card_id
    assert stored[0].claims[0].quote == QUOTE
    assert stored[0].tier_display == "cell_culture"
    # Re-seeding the same release is a no-op rather than a conflict: ids and
    # created_at are derived, so identical inputs write identical content.
    reread.write_cards(list(seed.cards))
    assert len(reread.read_cards()) == 1
