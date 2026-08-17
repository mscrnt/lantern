"""Tests for the M-L4 lexical novelty checker and its CLI.

Fixture-only and offline: no network call is made, no model is loaded, and every
symbol, abstract and identifier below is SYNTHETIC TEST DATA - NOT LITERATURE
EVIDENCE. The live Europe PMC arm is exercised through an injected fake
transport that returns canned payloads.

The tests exist to prove the ladder bites: the frozen baseline wins first, a
failed query can never become a negative, an English-word symbol trips the
ambiguity guard instead of being truncated to a readable top-N, a retrieved
record LANTERN cannot quote leaves the check inconclusive rather than negative,
and two runs over the same inputs produce the same record.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml
from typer.testing import CliRunner

from lantern.cli.main import app
from lantern.datasets.literature.client import EuropePmcClient, HttpResponse
from lantern.discover.config import NOVELTY_SCOPE, NoveltyBaseline
from lantern.literature import (
    NOVELTY_ABSENCE_SENTENCE,
    LiteratureStore,
    LocalCorpus,
    NoveltyCheckConfig,
    NoveltyCheckConfigError,
    NoveltyChecker,
    NoveltyQueryError,
    SourceRecord,
    load_novelty_config,
    sha256_text,
)
from lantern.literature.novelty import parse_query
from lantern.literature.seed import (
    SeedCardSpec,
    SeedClaimSpec,
    build_seed_cards,
    quote_ref_for,
)
from lantern.runs import RunManager

runner = CliRunner()

SYNTHETIC = "SYNTHETIC TEST DATA - NOT LITERATURE EVIDENCE"
RELEASE = "2026-08-17-1"
NOW = datetime(2026, 8, 17, 12, 0, tzinfo=UTC)
RUN_ID = "2026-08-17-literature-check-001"
PAYLOAD_SHA = sha256_text("synthetic-novelty-payload")

MSI_BLOCK = 'TITLE_ABS:"microsatellite instability" OR TITLE_ABS:"MSI-H" OR TITLE_ABS:"dMMR"'
DEP_BLOCK = 'TITLE_ABS:"synthetic lethal" OR TITLE_ABS:"dependency" OR TITLE_ABS:"knockout"'


def make_source(ext_id: str, *, title: str, abstract: str | None, **overrides: Any) -> SourceRecord:
    """Build a synthetic Europe PMC source record."""
    fields: dict[str, Any] = {
        "source_id": f"MED:{ext_id}",
        "source_db": "MED",
        "external_id": ext_id,
        "pmid": ext_id,
        "title": title,
        "abstract_text": abstract,
        "source_url": f"https://europepmc.org/article/MED/{ext_id}",
        "pub_type_list": ("research-article", "Journal Article"),
        "is_open_access": False,
        "license_raw": None,
        "license_class": "other_or_unknown",
        "full_text_status": "not_open_access",
        "first_publication_date": "2026-01-01",
        "retrieved_at": NOW,
        "query_string": "synthetic fixture query",
        "api_endpoint": "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
        "api_version": "6.9",
        "raw_payload_path": "data/raw/literature/europepmc/fixture/response-0000.json",
        "raw_payload_sha256": PAYLOAD_SHA,
        "corpus_release": RELEASE,
    }
    fields.update(overrides)
    return SourceRecord(**fields)


#: A record whose abstract can be quoted for SYNGENE09.
KNOWN_SOURCE = make_source(
    "97000001",
    title=f"{SYNTHETIC}: SYNGENE09 in synthetic MSI-H models",
    abstract=(
        "SYNTHETIC FIXTURE ABSTRACT. In microsatellite instability high models,\n"
        "SYNGENE09 knockout was a synthetic lethal dependency. Nothing here is real."
    ),
)
#: A record that matches on TITLE only and carries no abstract to quote.
UNQUOTABLE_SOURCE = make_source(
    "97000002",
    title=f"{SYNTHETIC}: SYNGENE11 knockout in microsatellite instability models",
    abstract=None,
)
#: A record only the seed set references: no MSI term, so no frozen query
#: retrieves it — it exists to prove seed cards do not consume the budget.
SEED_ONLY_SOURCE = make_source(
    "97000009",
    title=f"{SYNTHETIC}: synthetic background paper on SYNGENE09",
    abstract=(
        "SYNTHETIC FIXTURE ABSTRACT. This curated SYNGENE09 sentence exists for "
        "the seed card only and mentions no frozen query term."
    ),
)
#: Three records mentioning a common English word used as a gene symbol.
AMBIGUOUS_SOURCES = tuple(
    make_source(
        f"9700001{index}",
        title=f"{SYNTHETIC}: SET point {index} in microsatellite instability",
        abstract=(
            "SYNTHETIC FIXTURE ABSTRACT. The word SET appears here in its ordinary "
            "English sense alongside microsatellite instability, which is exactly "
            "the ambiguity the guard exists for."
        ),
    )
    for index in range(3)
)

CORPUS_SOURCES = (KNOWN_SOURCE, UNQUOTABLE_SOURCE, *AMBIGUOUS_SOURCES)


def config_dict(**overrides: Any) -> dict[str, Any]:
    """A minimal valid frozen check contract."""
    payload: dict[str, Any] = {
        "schema_version": 1,
        "check_id": "fixture-novelty",
        "scope_version": "v2-lexical-europepmc",
        "corpus_release": RELEASE,
        "synonym": False,
        "ambiguity_ceiling": 2,
        "ambiguity_rationale": "fixture ceiling",
        "date_window": "fixture window",
        "max_cards_per_candidate": 3,
        "templates": [
            {
                "id": "evidence",
                "purpose": "evidence",
                "template": f'TITLE_ABS:"{{alias}}" AND ({MSI_BLOCK}) AND ({DEP_BLOCK})',
                "note": "fixture evidence probe",
            },
            {
                "id": "ambiguity",
                "purpose": "ambiguity",
                "template": f'TITLE_ABS:"{{alias}}" AND ({MSI_BLOCK})',
                "note": "fixture ambiguity probe",
            },
        ],
        "aliases": {"SYNGENE09": ["SYNALIAS09"]},
        "alias_source": "fixture",
        "alias_coverage_gap": "fixture alias gap declaration",
    }
    payload.update(overrides)
    return payload


def make_config(**overrides: Any) -> NoveltyCheckConfig:
    """Validate a fixture config."""
    return NoveltyCheckConfig.model_validate(config_dict(**overrides))


def make_checker(**kwargs: Any) -> NoveltyChecker:
    """Build a checker over the fixture corpus with fixed time."""
    config = kwargs.pop("config", None) or make_config()
    corpus = kwargs.pop("corpus", None) or LocalCorpus(CORPUS_SOURCES, corpus_release=RELEASE)
    return NoveltyChecker(config, corpus=corpus, now=lambda: NOW, **kwargs)


def make_baseline(gene: str = "SYNGENE09") -> NoveltyBaseline:
    """A frozen baseline containing one entry."""
    return NoveltyBaseline.model_validate(
        {
            "scope": NOVELTY_SCOPE,
            "scope_declaration": "fixture baseline declaration",
            "entries": [
                {
                    "gene": gene,
                    "aliases": [],
                    "entry_class": "published_dependency",
                    "note": "fixture baseline entry",
                    "citation_keys": ["fixture2026"],
                }
            ],
        }
    )


class FakeTransport:
    """Canned Europe PMC transport: fixed hit counts, or a failure."""

    def __init__(self, hit_count: int = 0, *, status: int = 200) -> None:
        self.hit_count = hit_count
        self.status = status
        self.urls: list[str] = []

    def request(self, url: str, *, data: bytes | None = None, headers: Any = None) -> HttpResponse:
        """Return a canned search payload (or an error status)."""
        self.urls.append(url)
        body = json.dumps(
            {"version": "6.9", "hitCount": self.hit_count, "resultList": {"result": []}}
        ).encode("utf-8")
        return HttpResponse(status=self.status, body=body, url=url)


def fake_client(hit_count: int = 0, *, status: int = 200) -> EuropePmcClient:
    """A rate-limit-free client over :class:`FakeTransport`."""
    return EuropePmcClient(
        FakeTransport(hit_count, status=status),
        min_interval_s=0.0,
        max_retries=0,
        backoff_base_s=0.0,
        sleep=lambda _seconds: None,
        monotonic=lambda: 0.0,
    )


# --- the frozen query language ---------------------------------------------


def test_word_boundary_matching_keeps_symbols_apart() -> None:
    """``SET`` must not match ``SETD2`` or ``offset`` — the precision the guard needs."""
    node = parse_query('TITLE_ABS:"SET"')
    assert node.matches(make_source("1", title="SET is a word", abstract=None))
    assert not node.matches(make_source("2", title="SETD2 is a gene", abstract=None))
    assert not node.matches(make_source("3", title="an offset value", abstract=None))


def test_src_field_selects_the_database() -> None:
    """``SRC:"PPR"`` matches preprints only, so they can be queried explicitly."""
    node = parse_query('SRC:"PPR"')
    preprint = make_source(
        "4",
        title="fixture preprint",
        abstract=None,
        source_id="PPR:PPR4",
        source_db="PPR",
        external_id="PPR4",
        pmid=None,
        pub_type_list=("Preprint",),
        source_url="https://europepmc.org/article/PPR/PPR4",
    )
    assert node.matches(preprint)
    assert not node.matches(make_source("5", title="fixture article", abstract=None))


def test_unknown_field_is_refused_not_silently_empty() -> None:
    """The local mirror of the dossier's silent-zero trap: refuse, never return 0."""
    with pytest.raises(NoveltyQueryError, match="unknown query field"):
        parse_query('NOTAFIELD:"x"')


def test_unfielded_term_is_refused() -> None:
    """Fielded queries are mandatory; a bare term cannot enter a frozen template."""
    with pytest.raises(NoveltyQueryError, match="unfielded"):
        parse_query('WRN AND TITLE_ABS:"microsatellite instability"')


def test_mixed_operators_require_parentheses() -> None:
    """Precedence is never guessed on the author's behalf."""
    with pytest.raises(NoveltyQueryError, match="mixes AND and OR"):
        parse_query('TITLE_ABS:"a" AND TITLE_ABS:"b" OR TITLE_ABS:"c"')


# --- the frozen contract ----------------------------------------------------


def test_shipped_config_loads(tmp_path: Path) -> None:
    """The contract LANTERN actually ships validates, templates and all."""
    shipped = Path(__file__).resolve().parents[1] / "studies" / "literature-novelty-v1.yaml"
    config = load_novelty_config(shipped)
    assert config.scope_version == "v3-lexical-europepmc"
    assert config.ambiguity_template.purpose == "ambiguity"
    assert config.evidence_templates
    assert config.aliases_for("TTC37") == ("TTC37", "SKIC3")


def test_shipped_msi_block_is_shared_by_every_template() -> None:
    """The ambiguity probe is a superset of the evidence probes BY CONSTRUCTION.

    The MSI block is defined once (``term_blocks``) and referenced by all three
    templates, so a record matching an evidence probe's MSI terms can never be
    invisible to the ambiguity probe that gates it.
    """
    shipped = Path(__file__).resolve().parents[1] / "studies" / "literature-novelty-v1.yaml"
    config = load_novelty_config(shipped)
    msi_block = config.term_blocks["msi"]
    assert "mismatch repair deficient" in msi_block  # the 7-term block, not a subset
    for template in config.templates:
        assert msi_block in template.template, template.id


def test_shipped_templates_declare_the_databases_they_search() -> None:
    """Every template's SRC restriction matches its declared database set."""
    shipped = Path(__file__).resolve().parents[1] / "studies" / "literature-novelty-v1.yaml"
    config = load_novelty_config(shipped)
    for template in config.templates:
        for database in template.databases:
            assert f'SRC:"{database}"' in template.template, (template.id, database)


def test_term_block_expansion_and_unknown_block_refusal(tmp_path: Path) -> None:
    """``{block:NAME}`` expands from term_blocks; an undefined name is an error."""
    payload = config_dict(
        term_blocks={"msi": f"({MSI_BLOCK})"},
        templates=[
            {
                "id": "evidence",
                "purpose": "evidence",
                "template": 'TITLE_ABS:"{alias}" AND {block:msi}',
                "note": "fixture evidence probe",
            },
            {
                "id": "ambiguity",
                "purpose": "ambiguity",
                "template": 'TITLE_ABS:"{alias}" AND {block:msi}',
                "note": "fixture ambiguity probe",
            },
        ],
    )
    path = tmp_path / "blocks.yaml"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    config = load_novelty_config(path)
    assert MSI_BLOCK in config.templates[0].template
    assert "{block:" not in config.templates[0].template

    payload["templates"][0]["template"] = 'TITLE_ABS:"{alias}" AND {block:undefined}'
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    with pytest.raises(NoveltyCheckConfigError, match="undefined term block"):
        load_novelty_config(path)


def test_template_without_alias_placeholder_is_refused() -> None:
    """A template that ignores the symbol searches for something else."""
    payload = config_dict()
    payload["templates"][0]["template"] = f'TITLE_ABS:"WRN" AND ({MSI_BLOCK})'
    with pytest.raises(ValueError, match="alias"):
        NoveltyCheckConfig.model_validate(payload)


def test_unfielded_template_is_refused_at_load() -> None:
    """Unfielded retrieval was measured to be worthless; it cannot be frozen in."""
    payload = config_dict()
    payload["templates"][0]["template"] = '{alias} AND TITLE_ABS:"MSI-H"'
    with pytest.raises(ValueError, match="unfielded"):
        NoveltyCheckConfig.model_validate(payload)


def test_exactly_one_ambiguity_probe_is_required() -> None:
    """Two ceilings would be two scopes; zero would drop a mandatory guard."""
    payload = config_dict()
    payload["templates"][1]["purpose"] = "evidence"
    with pytest.raises(ValueError, match="ambiguity"):
        NoveltyCheckConfig.model_validate(payload)


def test_unregistered_scope_version_is_refused() -> None:
    """A checker release registers its scope string before it can record a search."""
    with pytest.raises(ValueError, match="scope_version"):
        NoveltyCheckConfig.model_validate(config_dict(scope_version="v9-unregistered"))


def test_alias_that_would_rewrite_a_query_is_refused() -> None:
    """An alias may fill in a query's subject, never change its structure."""
    with pytest.raises(ValueError, match="alias table"):
        NoveltyCheckConfig.model_validate(
            config_dict(aliases={"SYNGENE09": ['X" OR TITLE_ABS:"cancer']})
        )


def test_missing_config_file_raises(tmp_path: Path) -> None:
    """A missing contract is an error, never a default scope."""
    with pytest.raises(NoveltyCheckConfigError):
        load_novelty_config(tmp_path / "nope.yaml")


def test_corpus_release_must_match_the_config(tmp_path: Path) -> None:
    """A recorded scope names the snapshot it actually searched."""
    corpus = LocalCorpus(CORPUS_SOURCES, corpus_release="2026-01-01-1")
    with pytest.raises(NoveltyCheckConfigError, match="corpus release"):
        NoveltyChecker(make_config(), corpus=corpus)


# --- the five outcomes ------------------------------------------------------


def test_baseline_match_is_dispositive_and_evaluated_first() -> None:
    """A baseline gene is KNOWN-BASELINE even though literature was also retrieved."""
    checker = make_checker(baseline=make_baseline())
    result = checker.check("SYNGENE09", run_id=RUN_ID, previous_flag="KNOWN")
    assert result.outcome == "KNOWN-BASELINE"
    assert result.search.outcome == "KNOWN-BASELINE"
    assert result.search.baseline_entry_gene == "SYNGENE09"
    assert result.retrieval_corroborated  # the attached claim came from retrieval
    assert not result.seed_cards_attached  # no seed set in this fixture
    assert "dispositive" in result.note
    assert "returned by this run's queries" in result.note
    payload = result.as_dict()
    assert payload["retrieval_corroborated"] is True
    assert payload["seed_cards_attached"] is False
    assert "literature_corroborated" not in payload  # the conflated field is gone


def test_baseline_note_never_reports_seed_cards_as_retrieved() -> None:
    """Curated seed claims and retrieved claims are counted separately.

    The regression: WRN's run-015 note said 'the search additionally retrieved
    25 quote-bound claim(s)' when all attached cards were curated seed cards.
    """
    spec = SeedCardSpec(
        key="fixtureseed",
        source_id="MED:97000001",
        citation_key=None,
        genes=("SYNGENE09",),
        tier_assigned="cell_culture",
        tier_method="human_confirmed",
        tier_rationale_ref=None,
        claims=(
            SeedClaimSpec(
                text="Curated synthetic claim.",
                quote_ref=quote_ref_for(
                    KNOWN_SOURCE, "SYNGENE09 knockout was a synthetic lethal dependency"
                ),
            ),
        ),
        dossier_reference="fixture",
    )
    seed = build_seed_cards(CORPUS_SOURCES, corpus_release=RELEASE, created_at=NOW, specs=[spec])
    checker = make_checker(baseline=make_baseline(), seed_cards=seed)
    result = checker.check("SYNGENE09", run_id=RUN_ID)
    assert result.outcome == "KNOWN-BASELINE"
    assert result.seed_cards_attached
    # The seed card holds MED:97000001, so retrieval attaches nothing new here.
    assert not result.retrieval_corroborated
    assert "curated seed-set claim(s)" in result.note
    assert "the search retrieved" not in result.note


def test_baseline_outcome_still_reports_failed_queries() -> None:
    """A dispositive baseline match with a partly failed scope says so.

    The latent bug: the baseline branch returned before the failed-query check,
    so a candidate whose live arm errored on every probe exited KNOWN-BASELINE
    with failure_detail=None and a note that never mentioned the failure.
    """
    checker = make_checker(baseline=make_baseline(), client=fake_client(status=500))
    result = checker.check("SYNGENE09", run_id=RUN_ID)
    assert result.outcome == "KNOWN-BASELINE"  # the baseline is still dispositive
    assert result.search.failed_queries
    assert result.search.failure_detail is not None
    assert "did not complete" in result.search.failure_detail
    assert "did not complete" in result.note
    assert "PARTIAL" in result.note


def test_retrieved_and_quoted_literature_is_known_literature() -> None:
    """Without a baseline entry, a quote-bound retrieval reads as KNOWN-LITERATURE."""
    result = make_checker().check("SYNGENE09", run_id=RUN_ID, previous_flag="UNCHECKED-NOVEL")
    assert result.outcome == "KNOWN-LITERATURE"
    assert result.search.supporting_claim_ids
    assert result.citations == ("MED:97000001",)
    claim = result.cards[0].claims[0]
    assert "SYNGENE09" in claim.quote
    assert claim.quote in (KNOWN_SOURCE.abstract_text or "")
    assert "no stance" in claim.text.lower()


def test_zero_hits_is_a_recorded_negative_with_the_absence_sentence() -> None:
    """A negative names its scope and carries the verbatim absence sentence."""
    result = make_checker().check("SYNGENE404", run_id=RUN_ID, previous_flag="UNCHECKED-NOVEL")
    assert result.outcome == "NOVELTY-CHECKED-NEGATIVE"
    assert result.search.scope_sentence == NOVELTY_ABSENCE_SENTENCE
    assert result.search.queries, "a negative without recorded queries is not a negative"
    assert result.search.total_hits == 0
    assert all(query.hit_count is not None for query in result.search.queries)


def test_common_word_symbol_trips_the_ambiguity_guard() -> None:
    """``SET`` exceeds the frozen ceiling and is queued, never truncated."""
    result = make_checker().check("SET", run_id=RUN_ID)
    assert result.outcome == "NOVELTY-AMBIGUOUS-SYMBOL"
    assert result.ambiguity_max_hits > result.search.ambiguity_ceiling
    assert result.cards == ()
    assert "human query refinement" in result.note
    assert result.search.supporting_claim_ids == ()


def test_failed_query_is_never_downgraded_to_a_negative() -> None:
    """A transport failure records the error and forces NOVELTY-CHECK-FAILED."""
    checker = make_checker(client=fake_client(status=500))
    result = checker.check("SYNGENE404", run_id=RUN_ID)
    assert result.outcome == "NOVELTY-CHECK-FAILED"
    assert result.search.failed_queries
    assert result.search.failure_detail
    assert "no negative may be reported" in result.note


def test_retrieved_but_unquotable_is_inconclusive_not_negative() -> None:
    """A record LANTERN cannot quote leaves the check inconclusive, awaiting review."""
    result = make_checker().check("SYNGENE11", run_id=RUN_ID)
    assert result.outcome == "NOVELTY-CHECK-FAILED"
    assert result.search.total_hits > 0
    assert "did not conclude" in result.note
    assert "M-L5" in result.note


def test_live_arm_hit_counts_are_recorded_separately() -> None:
    """Both arms are executed and neither is folded into the other."""
    checker = make_checker(client=fake_client(hit_count=7))
    result = checker.check("SYNGENE404", run_id=RUN_ID)
    endpoints = {query.api_endpoint for query in result.search.queries}
    assert len(endpoints) == 2, "local and live arms are recorded as distinct instruments"
    assert result.live_hits > 0
    assert result.local_hits == 0
    assert result.outcome != "NOVELTY-CHECKED-NEGATIVE", "live hits forbid a clean negative"


def test_live_arm_disabled_is_recorded_on_the_result() -> None:
    """A degraded channel is written down, never silent."""
    result = make_checker().check("SYNGENE404", run_id=RUN_ID)
    payload = result.as_dict()
    assert payload["live_arm"] == "disabled"
    assert "LIVE ARM DISABLED" in payload["live_arm_note"]
    assert payload["novelty_search_record"]["semantic_channel"] == "disabled"


def test_aliases_are_searched_and_recorded() -> None:
    """Every declared alias is queried and the coverage gap travels with the record."""
    result = make_checker().check("SYNGENE09", run_id=RUN_ID)
    assert result.search.aliases_searched == ("SYNGENE09", "SYNALIAS09")
    assert result.search.alias_coverage_gaps == ("fixture alias gap declaration",)
    queried = {query.query_string for query in result.search.queries}
    assert any("SYNALIAS09" in query for query in queried)


def test_seed_cards_attach_to_their_symbol() -> None:
    """The seed set is the checker's regression fixture: its symbols stay KNOWN."""
    spec = SeedCardSpec(
        key="fixtureseed",
        source_id="MED:97000001",
        citation_key=None,
        genes=("SYNGENE09",),
        tier_assigned="cell_culture",
        tier_method="human_confirmed",
        tier_rationale_ref=None,
        claims=(
            SeedClaimSpec(
                text="Curated synthetic claim.",
                quote_ref=quote_ref_for(
                    KNOWN_SOURCE, "SYNGENE09 knockout was a synthetic lethal dependency"
                ),
            ),
        ),
        dossier_reference="fixture",
    )
    seed = build_seed_cards(CORPUS_SOURCES, corpus_release=RELEASE, created_at=NOW, specs=[spec])
    result = make_checker(seed_cards=seed).check("SYNGENE09", run_id=RUN_ID)
    assert result.outcome == "KNOWN-LITERATURE"
    assert result.seed_card_keys == ("fixtureseed",)
    assert "fixtureseed" in result.note
    assert result.seed_cards_attached
    assert "curated seed-set claim(s)" in result.note


def test_seed_cards_do_not_consume_the_retrieved_card_budget() -> None:
    """``max_cards_per_candidate`` caps RETRIEVED cards only.

    The regression: WRN entered with 13 seed cards against a budget of 6, so
    its effective retrieval budget was zero and none of what the search found
    was surfaced.
    """
    spec = SeedCardSpec(
        key="fixtureseed",
        source_id="MED:97000009",  # a source the queries do NOT retrieve
        citation_key=None,
        genes=("SYNGENE09",),
        tier_assigned="cell_culture",
        tier_method="human_confirmed",
        tier_rationale_ref=None,
        claims=(
            SeedClaimSpec(
                text="Curated synthetic claim.",
                quote_ref=quote_ref_for(SEED_ONLY_SOURCE, "curated SYNGENE09 sentence"),
            ),
        ),
        dossier_reference="fixture",
    )
    corpus = LocalCorpus((*CORPUS_SOURCES, SEED_ONLY_SOURCE), corpus_release=RELEASE)
    seed = build_seed_cards(
        (*CORPUS_SOURCES, SEED_ONLY_SOURCE), corpus_release=RELEASE, created_at=NOW, specs=[spec]
    )
    # Budget of 1: with the old cap the seed card would exhaust it and the
    # retrieved KNOWN_SOURCE co-mention could never attach.
    checker = make_checker(
        config=make_config(max_cards_per_candidate=1), corpus=corpus, seed_cards=seed
    )
    result = checker.check("SYNGENE09", run_id=RUN_ID)
    assert result.seed_card_keys == ("fixtureseed",)
    attached_ids = {card.source.source_id for card in result.cards}
    assert "MED:97000001" in attached_ids, "the retrieved record must use its own budget"
    assert result.retrieval_corroborated and result.seed_cards_attached


def test_comention_cards_never_satisfy_an_evidence_layer() -> None:
    """A retrieved co-mention card is stance-less, so no tier can make it a layer.

    The regression: PELO's retrieved preprint card carried tier 'preprint'
    (not in NON_EVIDENCE_TIERS) and so published may_satisfy_evidence_layer=true
    on a card whose own claim text says no stance has been assigned.
    """
    result = make_checker().check("SYNGENE09", run_id=RUN_ID)
    assert result.outcome == "KNOWN-LITERATURE"
    for card in result.cards:
        assert card.is_comention_only
        assert card.may_satisfy_evidence_layer is False
    payload = result.as_dict()
    for citation in payload["literature_support"]:
        assert citation["may_satisfy_evidence_layer"] is False


def test_quote_prefers_context_bearing_prose_sentences() -> None:
    """The bound quote carries the context that made the record match.

    First alias sentence has no MSI/dependency term; a later one does — the
    later one is quoted. A sentence carrying raw markup is avoided when a clean
    prose sentence exists, and never rewritten (verbatim custody).
    """
    context_source = make_source(
        "97000006",
        title=f"{SYNTHETIC}: SYNGENE09 context-selection fixture",
        abstract=(
            "SYNTHETIC FIXTURE ABSTRACT. SYNGENE09 was reviewed in general terms. "
            "In microsatellite instability models, SYNGENE09 knockout was a "
            "synthetic lethal dependency. Trailing note without the symbol."
        ),
    )
    corpus = LocalCorpus((context_source,), corpus_release=RELEASE)
    result = make_checker(corpus=corpus).check("SYNGENE09", run_id=RUN_ID)
    (card,) = result.cards
    quote = card.claims[0].quote
    assert "microsatellite instability" in quote, "the context-bearing sentence wins"
    assert quote != "SYNGENE09 was reviewed in general terms."

    markup_source = make_source(
        "97000007",
        title=f"{SYNTHETIC}: SYNGENE09 markup fixture",
        abstract=(
            "SYNTHETIC FIXTURE ABSTRACT. "
            "<p>SYNGENE09 relates to microsatellite instability</p> with markup and "
            "a knockout dependency term. "
            "SYNGENE09 appears in this clean prose sentence too."
        ),
    )
    corpus = LocalCorpus((markup_source,), corpus_release=RELEASE)
    result = make_checker(corpus=corpus).check("SYNGENE09", run_id=RUN_ID)
    (card,) = result.cards
    assert "<p>" not in card.claims[0].quote, "markup avoided when clean prose exists"


def test_check_is_deterministic() -> None:
    """Same corpus, same contract, same symbol: byte-identical search records."""
    first = make_checker().check("SYNGENE09", run_id=RUN_ID)
    second = make_checker().check("SYNGENE09", run_id=RUN_ID)
    assert first.search.search_id == second.search.search_id
    assert first.search.model_dump_json() == second.search.model_dump_json()
    assert [card.card_id for card in first.cards] == [card.card_id for card in second.cards]


# --- the CLI ----------------------------------------------------------------


def _write_fixture_run(runs_root: Path) -> str:
    """Create a minimal discovery run with two candidates."""
    manager = RunManager(runs_root)
    run = manager.create_run(
        "msi-fixture-discovery",
        {
            "study_id": "fixture-study",
            "novelty_baseline": {
                "scope": NOVELTY_SCOPE,
                "scope_declaration": "fixture baseline declaration",
                "entries": [
                    {
                        "gene": "SYNGENE09",
                        "aliases": [],
                        "entry_class": "published_dependency",
                        "note": "fixture baseline entry",
                        "citation_keys": ["fixture2026"],
                    }
                ],
            },
        },
        seed=1234,
    )
    (run.results_dir / "discovery.json").write_text(
        json.dumps(
            {
                "study_id": "fixture-study",
                "candidates": [
                    {"candidate_gene": "SYNGENE09", "novelty_flag": "KNOWN"},
                    {"candidate_gene": "SYNGENE404", "novelty_flag": "UNCHECKED-NOVEL"},
                ],
            }
        ),
        encoding="utf-8",
    )
    run.finalize("completed")
    return run.run_id


def _write_fixture_corpus(data_root: Path) -> None:
    store = LiteratureStore(data_root, corpus_release=RELEASE)
    store.write_sources(list(CORPUS_SOURCES))


def _write_fixture_config(path: Path) -> None:
    path.write_text(yaml.safe_dump(config_dict(), sort_keys=False), encoding="utf-8")


def test_cli_check_writes_a_new_run_and_leaves_the_original_alone(tmp_path: Path) -> None:
    """CLI smoke: a second run appears, the checked run is untouched."""
    runs_root = tmp_path / "runs"
    data_root = tmp_path / "data"
    config_path = tmp_path / "novelty.yaml"
    source_run_id = _write_fixture_run(runs_root)
    _write_fixture_corpus(data_root)
    _write_fixture_config(config_path)

    discovery_path = runs_root / source_run_id / "results" / "discovery.json"
    before = discovery_path.read_bytes()
    config_before = (runs_root / source_run_id / "config.yaml").read_bytes()

    result = runner.invoke(
        app,
        [
            "literature",
            "check",
            source_run_id,
            "--config",
            str(config_path),
            "--offline",
        ],
        env={
            "LANTERN_PROJECT_ROOT": str(tmp_path),
            "LANTERN_DATA_DIR": str(data_root),
            "LANTERN_RUNS_DIR": str(runs_root),
        },
    )
    assert result.exit_code == 0, result.output
    assert "NOT modified" in result.output

    check_runs = [
        path for path in runs_root.iterdir() if path.name.endswith("-literature-check-002")
    ]
    assert len(check_runs) == 1
    check_run = check_runs[0]
    payload = json.loads((check_run / "results" / "novelty.json").read_text(encoding="utf-8"))
    assert payload["checked_run_id"] == source_run_id
    assert payload["llm_used"] is False
    assert payload["outcomes"] == {"KNOWN-BASELINE": 1, "NOVELTY-CHECKED-NEGATIVE": 1}
    report = (check_run / "report.md").read_text(encoding="utf-8")
    assert "Upgraded flags" in report
    assert "NOT A NOVELTY CLAIM" in report
    assert "not a novelty claim" in report
    provenance = json.loads((check_run / "provenance.json").read_text(encoding="utf-8"))
    assert provenance["records"]

    assert discovery_path.read_bytes() == before
    assert (runs_root / source_run_id / "config.yaml").read_bytes() == config_before


def test_cli_check_refuses_a_run_without_candidates(tmp_path: Path) -> None:
    """A run with no discovery output is an error, never an empty check."""
    runs_root = tmp_path / "runs"
    data_root = tmp_path / "data"
    config_path = tmp_path / "novelty.yaml"
    manager = RunManager(runs_root)
    run = manager.create_run("empty-fixture", {"study_id": "fixture"}, seed=1)
    _write_fixture_corpus(data_root)
    _write_fixture_config(config_path)

    result = runner.invoke(
        app,
        ["literature", "check", run.run_id, "--config", str(config_path), "--offline"],
        env={
            "LANTERN_PROJECT_ROOT": str(tmp_path),
            "LANTERN_DATA_DIR": str(data_root),
            "LANTERN_RUNS_DIR": str(runs_root),
        },
    )
    assert result.exit_code == 1
    assert "discovery.json" in result.output


def test_cli_seed_reports_missing_sources_without_inventing_cards(tmp_path: Path) -> None:
    """``literature seed`` against a corpus without the seed sources invents nothing."""
    data_root = tmp_path / "data"
    _write_fixture_corpus(data_root)
    result = runner.invoke(
        app,
        ["literature", "seed", "--corpus-release", RELEASE, "--dry-run"],
        env={
            "LANTERN_PROJECT_ROOT": str(tmp_path),
            "LANTERN_DATA_DIR": str(data_root),
            "LANTERN_RUNS_DIR": str(tmp_path / "runs"),
        },
    )
    assert result.exit_code == 0
    assert "ABSENT from the corpus" in result.output
    assert "hasResults=false" in result.output
    assert not (data_root / "processed" / "literature" / RELEASE / "seed_cards.json").exists()
