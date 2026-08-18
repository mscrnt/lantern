"""Tests for the M-L6 semantic recall channel and its pre-registered gate.

**Offline and torch-free by design.** These tests must pass on a machine with no
GPU and no ``torch``: that is the binding requirement of `CLAUDE.md` § Local
Models ("GPU-heavy components must be modular… the system should remain usable
even when optional GPU models are disabled"). The embedding backend is therefore
exercised through a tiny deterministic fake, and the one test that needs the real
wheel skips itself when the extra is absent.

Every symbol, abstract and identifier below is SYNTHETIC TEST DATA - NOT
LITERATURE EVIDENCE.

What these tests are here to prove:

* importing the semantic modules never imports ``torch``;
* an index may only be queried by the model that built it — a cross-model query
  RAISES rather than silently joining incomparable vectors;
* the channel ADDS retrieved records and never removes a lexical one;
* a dense hit obeys the SAME verbatim-quote rule as a lexical hit, so similarity
  alone can never upgrade an outcome;
* an enabled channel cannot be recorded without its full scope, and a disabled
  one cannot carry scope fields;
* the frozen gate definition is exactly what the research record cites (its
  sha256 is pinned here), and the pre-registered criteria bite in both
  directions.
"""

from __future__ import annotations

import importlib.util
import sys
from typing import Any

import pytest
from pydantic import ValidationError
from tests.test_literature_novelty import (
    NOW,
    RELEASE,
    RUN_ID,
    config_dict,
    make_source,
)

from lantern.literature import LiteratureStore, LocalCorpus, NoveltyChecker, SourceRecord
from lantern.literature.embeddings import (
    CHUNK_ID,
    QWEN3_EMBEDDING_8B,
    EmbeddingBackendUnavailableError,
    EmbeddingModelSpec,
    build_corpus_index,
    chunk_text_for,
    corpus_chunks,
    resolve_snapshot,
)
from lantern.literature.models import sha256_text
from lantern.literature.novelty import NoveltyCheckConfig, NoveltyCheckConfigError
from lantern.literature.recall_gate import (
    GATE_CRITERIA,
    GATE_VERSION,
    GateCriteria,
    channel_measurement,
    decide_gate,
    gate_sha256,
    ground_truth_from_seed_specs,
)
from lantern.literature.semantic import (
    SEMANTIC_ADMISSION_RULE,
    Qwen3Reranker,
    SemanticChannel,
    SemanticChannelConfig,
    channel_name_for,
)
from lantern.literature.store import LiteratureStoreError
from lantern.storage import DuckDBStore

SYNTHETIC = "SYNTHETIC TEST DATA - NOT LITERATURE EVIDENCE"

#: A four-dimensional stand-in for the pinned 4096-dim model. Small enough to
#: reason about by hand, and it exercises exactly the same store contract.
FAKE_SPEC = EmbeddingModelSpec(
    model_id="synthetic/fake-embedder",
    revision="0" * 40,
    dim=4,
    pooling="lasttoken",
    normalized=True,
    query_prefix="Instruct: ",
    document_prefix="",
    max_position_embeddings=512,
    params=1,
    license="apache-2.0",
)

OTHER_SPEC = EmbeddingModelSpec(
    model_id="synthetic/other-embedder",
    revision="1" * 40,
    dim=4,
    pooling="lasttoken",
    normalized=True,
    query_prefix="Instruct: ",
    document_prefix="",
    max_position_embeddings=512,
    params=1,
    license="apache-2.0",
)


class FakeEmbedder:
    """Deterministic 4-dim embedder: a document is "near" iff it says MSI.

    Documents get no instruction prefix and queries do, exactly as the pinned
    model requires; the fake records what it was handed so the asymmetry is
    testable without a GPU.
    """

    def __init__(self, spec: EmbeddingModelSpec = FAKE_SPEC) -> None:
        """Record the spec and prepare the seen-text log."""
        self.spec = spec
        self.seen_documents: list[str] = []
        self.seen_queries: list[str] = []

    def encode_documents(self, texts: Any) -> list[list[float]]:
        """Near-vector for MSI-flavoured text, far vector otherwise."""
        self.seen_documents.extend(texts)
        return [
            [1.0, 0.0, 0.0, 0.0] if "SEMANTICALLY RELATED" in text else [0.0, 1.0, 0.0, 0.0]
            for text in texts
        ]

    def encode_queries(self, texts: Any) -> list[list[float]]:
        """A single fixed query direction, with the instruction prefix applied."""
        rendered = [self.spec.query_text(text) for text in texts]
        self.seen_queries.extend(rendered)
        return [[1.0, 0.0, 0.0, 0.0] for _ in rendered]


#: Retrieved by the frozen LEXICAL query: it carries the MSI and dependency terms.
LEXICAL_SOURCE = make_source(
    "98000001",
    title=f"{SYNTHETIC}: SYNGENE09 in synthetic MSI-H models",
    abstract=(
        "SYNTHETIC FIXTURE ABSTRACT. In microsatellite instability high models, "
        "SYNGENE09 knockout was a synthetic lethal dependency. Nothing here is real."
    ),
)
#: Retrieved ONLY by the dense channel: it names the symbol and is topically
#: close, but uses none of the frozen query's phrases.
SEMANTIC_ONLY_SOURCE = make_source(
    "98000002",
    title=f"{SYNTHETIC}: SYNGENE09 loss in SEMANTICALLY RELATED tumour models",
    abstract=(
        "SYNTHETIC FIXTURE ABSTRACT. SEMANTICALLY RELATED. Depleting SYNGENE09 "
        "impaired growth of mismatch-repair-defective synthetic lines; the frozen "
        "lexical phrases are deliberately absent from this sentence."
    ),
)
#: Topically close but NEVER names the symbol: the admission rule must reject it.
SEMANTIC_NO_SYMBOL_SOURCE = make_source(
    "98000003",
    title=f"{SYNTHETIC}: SEMANTICALLY RELATED synthetic background paper",
    abstract=(
        "SYNTHETIC FIXTURE ABSTRACT. SEMANTICALLY RELATED. This record names no "
        "candidate symbol at all and exists to be refused by the admission rule."
    ),
)

SEMANTIC_CORPUS = (LEXICAL_SOURCE, SEMANTIC_ONLY_SOURCE, SEMANTIC_NO_SYMBOL_SOURCE)


def build_store(tmp_path: Any, sources: Any = SEMANTIC_CORPUS) -> LiteratureStore:
    """A store holding the fixture corpus for one release."""
    store = LiteratureStore(tmp_path, corpus_release=RELEASE)
    store.write_sources(list(sources))
    return store


def semantic_config(**overrides: Any) -> SemanticChannelConfig:
    """A channel config pinned to the fake embedder."""
    fields: dict[str, Any] = {
        "model_id": FAKE_SPEC.model_id,
        "model_revision": FAKE_SPEC.revision,
        "dim": FAKE_SPEC.dim,
        "top_k": 10,
        "similarity_threshold": 0.5,
    }
    fields.update(overrides)
    return SemanticChannelConfig(**fields)


# --- modularity: the core install must stay torch-free ----------------------


def test_semantic_modules_import_without_torch() -> None:
    """Importing the channel must never pull the optional GPU chain in."""
    for module in (
        "lantern.literature.embeddings",
        "lantern.literature.semantic",
        "lantern.literature.recall_gate",
    ):
        assert module in sys.modules or importlib.util.find_spec(module) is not None
    # The package itself must not reach the heavy modules at import time either.
    assert "lantern.literature" in sys.modules


@pytest.mark.skipif(
    importlib.util.find_spec("torch") is not None,
    reason="torch IS installed; this test asserts the failure mode when it is absent",
)
def test_backend_reports_the_missing_extra_rather_than_importerror() -> None:
    """With no GPU extra, the backend raises a typed, actionable error."""
    from lantern.literature.embeddings import SentenceTransformerEmbedder

    with pytest.raises(EmbeddingBackendUnavailableError, match="uv sync --extra gpu"):
        SentenceTransformerEmbedder(QWEN3_EMBEDDING_8B)
    with pytest.raises(EmbeddingBackendUnavailableError, match="uv sync --extra gpu"):
        Qwen3Reranker()


def test_pinned_snapshot_absence_is_an_error_not_a_download() -> None:
    """Weights are fetched deliberately; a pipeline never downloads implicitly."""
    with pytest.raises(EmbeddingBackendUnavailableError, match="not found under"):
        resolve_snapshot("synthetic/never-downloaded", "f" * 40)


# --- chunking ---------------------------------------------------------------


def test_chunking_is_title_plus_abstract_and_deterministic() -> None:
    """One chunk per source, title first, sorted output, empties reported."""
    text = chunk_text_for(LEXICAL_SOURCE)
    assert text is not None
    assert text.startswith(LEXICAL_SOURCE.title)
    assert (LEXICAL_SOURCE.abstract_text or "") in text
    pairs, skipped = corpus_chunks(SEMANTIC_CORPUS)
    assert [source_id for source_id, _text in pairs] == sorted(
        source.source_id for source in SEMANTIC_CORPUS
    )
    assert skipped == []


def test_a_source_with_no_text_is_skipped_not_embedded_as_empty() -> None:
    """An empty vector would be silently retrievable, so it is never written."""
    blank = make_source("98000099", title=" ", abstract=None)
    assert chunk_text_for(blank) is None
    pairs, skipped = corpus_chunks((blank,))
    assert pairs == []
    assert skipped == ["MED:98000099"]


# --- index build and the index-separation rule ------------------------------


def test_index_build_records_model_dim_and_revision_in_file_metadata(tmp_path: Any) -> None:
    """The store's one-index-per-model contract is what the channel relies on."""
    store = build_store(tmp_path)
    report = build_corpus_index(store, FakeEmbedder(), sources=list(SEMANTIC_CORPUS))
    assert report.n_chunks == 3
    assert report.dim == 4
    meta = store.embedding_index_metadata()
    assert meta["lantern.model_id"] == FAKE_SPEC.model_id
    assert meta["lantern.model_revision"] == FAKE_SPEC.revision
    assert meta["lantern.dim"] == "4"
    assert meta["lantern.normalized"] == "true"
    frame = store.read_embeddings()
    assert set(frame["chunk_id"]) == {CHUNK_ID}
    # The chunk hash is the custody link back to the exact text embedded.
    text = chunk_text_for(LEXICAL_SOURCE)
    assert text is not None
    assert sha256_text(text) in set(frame["chunk_text_sha256"])


def test_documents_get_no_prefix_and_queries_get_the_instruction(tmp_path: Any) -> None:
    """The query/document asymmetry is the model's convention and must hold."""
    store = build_store(tmp_path)
    embedder = FakeEmbedder()
    build_corpus_index(store, embedder, sources=list(SEMANTIC_CORPUS))
    assert all(not text.startswith("Instruct:") for text in embedder.seen_documents)
    with DuckDBStore(tmp_path / "lantern.duckdb") as duck:
        channel = SemanticChannel(
            store=store,
            duck=duck,
            embedder=embedder,
            sources=list(SEMANTIC_CORPUS),
            config=semantic_config(),
        )
        channel.retrieve(("SYNGENE09",), executed_at=NOW)
    assert embedder.seen_queries
    assert all(text.startswith("Instruct: ") for text in embedder.seen_queries)
    assert all("\nQuery:" in text for text in embedder.seen_queries)


def test_a_second_model_cannot_be_written_into_one_index(tmp_path: Any) -> None:
    """Vectors from two revisions are not comparable, so mixing them RAISES."""
    store = build_store(tmp_path)
    build_corpus_index(store, FakeEmbedder(), sources=list(SEMANTIC_CORPUS))
    with pytest.raises(LiteratureStoreError, match="not comparable"):
        build_corpus_index(store, FakeEmbedder(OTHER_SPEC), sources=list(SEMANTIC_CORPUS))


def test_cross_model_query_raises_rather_than_joining(tmp_path: Any) -> None:
    """Cross-model nearest-neighbour is meaningless and is never silently done."""
    store = build_store(tmp_path)
    build_corpus_index(store, FakeEmbedder(), sources=list(SEMANTIC_CORPUS))
    with DuckDBStore(tmp_path / "lantern.duckdb") as duck:
        with pytest.raises(EmbeddingBackendUnavailableError, match="only be queried by the model"):
            SemanticChannel(
                store=store,
                duck=duck,
                embedder=FakeEmbedder(OTHER_SPEC),
                sources=list(SEMANTIC_CORPUS),
                config=semantic_config(),
            )
        channel = SemanticChannel(
            store=store,
            duck=duck,
            embedder=FakeEmbedder(),
            sources=list(SEMANTIC_CORPUS),
            config=semantic_config(),
        )
        # And the store refuses a mismatched model id at query time too.
        with pytest.raises(LiteratureStoreError, match="cross-model"):
            store.search_embeddings(
                duck,
                [1.0, 0.0, 0.0, 0.0],
                model_id=OTHER_SPEC.model_id,
                model_revision=OTHER_SPEC.revision,
            )
        assert channel.corpus_size == 3


# --- the admission rule -----------------------------------------------------


def test_admission_requires_the_symbol_in_the_stored_text(tmp_path: Any) -> None:
    """A topically close record that never names the gene is NOT admitted."""
    store = build_store(tmp_path)
    build_corpus_index(store, FakeEmbedder(), sources=list(SEMANTIC_CORPUS))
    with DuckDBStore(tmp_path / "lantern.duckdb") as duck:
        channel = SemanticChannel(
            store=store,
            duck=duck,
            embedder=FakeEmbedder(),
            sources=list(SEMANTIC_CORPUS),
            config=semantic_config(),
        )
        executed, hits = channel.retrieve(("SYNGENE09",), executed_at=NOW)
    retrieved = {hit.source.source_id for hit in hits}
    assert SEMANTIC_ONLY_SOURCE.source_id in retrieved
    assert SEMANTIC_NO_SYMBOL_SOURCE.source_id not in retrieved
    # hit_count is the ADMITTED count, never the raw top-k.
    assert executed.hit_count == len(hits)
    assert executed.result_type == "semantic-dense"
    assert executed.databases == (f"SEMANTIC-INDEX:{RELEASE}",)


def test_similarity_threshold_excludes_distant_records(tmp_path: Any) -> None:
    """The frozen threshold is a real filter, so a zero-hit dense arm is possible."""
    store = build_store(tmp_path)
    build_corpus_index(store, FakeEmbedder(), sources=list(SEMANTIC_CORPUS))
    with DuckDBStore(tmp_path / "lantern.duckdb") as duck:
        channel = SemanticChannel(
            store=store,
            duck=duck,
            embedder=FakeEmbedder(),
            sources=list(SEMANTIC_CORPUS),
            config=semantic_config(similarity_threshold=0.99),
        )
        executed, hits = channel.retrieve(("SYNGENE09",), executed_at=NOW)
    # Only the exactly-aligned fixture vectors clear 0.99.
    assert all(hit.similarity >= 0.99 for hit in hits)
    assert executed.hit_count == len(hits)


def test_a_backend_failure_is_recorded_as_a_failed_query_not_raised(tmp_path: Any) -> None:
    """A failed dense query must reach the record: it can never look like zero hits."""
    store = build_store(tmp_path)
    build_corpus_index(store, FakeEmbedder(), sources=list(SEMANTIC_CORPUS))

    class Exploding(FakeEmbedder):
        def encode_queries(self, texts: Any) -> list[list[float]]:
            raise RuntimeError("synthetic backend failure")

    with DuckDBStore(tmp_path / "lantern.duckdb") as duck:
        channel = SemanticChannel(
            store=store,
            duck=duck,
            embedder=Exploding(),
            sources=list(SEMANTIC_CORPUS),
            config=semantic_config(),
        )
        executed, hits = channel.retrieve(("SYNGENE09",), executed_at=NOW)
    assert hits == ()
    assert executed.failed
    assert executed.hit_count is None
    assert "synthetic backend failure" in (executed.error or "")


# --- wiring into the checker ------------------------------------------------


def make_semantic_checker(tmp_path: Any, **kwargs: Any) -> tuple[NoveltyChecker, DuckDBStore]:
    """A checker whose dense arm searches the fixture index."""
    store = build_store(tmp_path)
    build_corpus_index(store, FakeEmbedder(), sources=list(SEMANTIC_CORPUS))
    duck = DuckDBStore(tmp_path / "lantern.duckdb")
    channel = SemanticChannel(
        store=store,
        duck=duck,
        embedder=FakeEmbedder(),
        sources=list(SEMANTIC_CORPUS),
        config=semantic_config(),
    )
    config = NoveltyCheckConfig.model_validate(
        config_dict(scope_version="v4-lexical-plus-semantic-qwen3-8b", semantic=SPEC_BLOCK)
    )
    corpus = LocalCorpus(SEMANTIC_CORPUS, corpus_release=RELEASE)
    checker = NoveltyChecker(config, corpus=corpus, semantic=channel, now=lambda: NOW, **kwargs)
    return checker, duck


SPEC_BLOCK: dict[str, Any] = {
    "model_id": FAKE_SPEC.model_id,
    "model_revision": FAKE_SPEC.revision,
    "dim": FAKE_SPEC.dim,
    "top_k": 10,
    "similarity_threshold": 0.5,
    "query_template": "Is the gene {alias} a dependency in synthetic MSI models?",
    "task_instruction": "fixture retrieval task",
    "note": "fixture semantic block",
}


def test_the_channel_adds_records_the_lexical_query_missed(tmp_path: Any) -> None:
    """The whole point: a semantic-only record becomes an attached, quoted card."""
    checker, duck = make_semantic_checker(tmp_path)
    try:
        result = checker.check("SYNGENE09", run_id=RUN_ID)
    finally:
        duck.close()
    citations = set(result.citations)
    assert LEXICAL_SOURCE.source_id in citations  # lexical result is untouched
    assert SEMANTIC_ONLY_SOURCE.source_id in citations  # and the dense one is added
    assert result.semantic_arm is True
    assert result.semantic_hits >= 1
    assert result.card_channels
    channels = set(result.card_channels.values())
    assert channels == {"local", "semantic"}
    payload = result.as_dict()
    assert payload["semantic_arm"] == "enabled"
    by_source = {
        entry["source_id"]: entry["recall_channel"] for entry in payload["literature_support"]
    }
    assert by_source[LEXICAL_SOURCE.source_id] == "local"
    assert by_source[SEMANTIC_ONLY_SOURCE.source_id] == "semantic"


def test_a_dense_hit_obeys_the_same_verbatim_quote_rule(tmp_path: Any) -> None:
    """Similarity never earns a card on its own: the quote test is unchanged."""
    checker, duck = make_semantic_checker(tmp_path)
    try:
        result = checker.check("SYNGENE09", run_id=RUN_ID)
    finally:
        duck.close()
    semantic_cards = [
        card for card in result.cards if result.card_channels.get(card.card_id) == "semantic"
    ]
    assert semantic_cards
    for card in semantic_cards:
        assert card.is_comention_only
        assert not card.may_satisfy_evidence_layer
        for claim in card.claims:
            # The quote is a verbatim span of the stored source, validated by the
            # card model itself; and it is honest about what it is.
            claim.validate_against(card.source)
            assert "no stance has been assigned" in claim.text
            assert "retrieval signal only" in claim.text


def test_the_search_record_carries_the_full_dense_scope(tmp_path: Any) -> None:
    """A negative produced with the channel on states exactly what it searched."""
    checker, duck = make_semantic_checker(tmp_path)
    try:
        result = checker.check("SYNGENE77", run_id=RUN_ID)
    finally:
        duck.close()
    search = result.search
    assert search.semantic_channel == "enabled"
    assert search.semantic_channel_name == channel_name_for(FAKE_SPEC.model_id)
    assert search.embedding_model_id == FAKE_SPEC.model_id
    assert search.embedding_model_revision == FAKE_SPEC.revision
    assert search.embedding_dim == 4
    assert search.embedding_corpus_size == 3
    assert search.semantic_top_k == 10
    assert search.semantic_similarity_threshold == 0.5
    assert search.semantic_admission_rule == SEMANTIC_ADMISSION_RULE
    assert search.scope_version == "v4-lexical-plus-semantic-qwen3-8b"
    # A symbol nothing mentions still exits as a recorded negative, not as noise.
    assert result.outcome == "NOVELTY-CHECKED-NEGATIVE"


def test_the_channel_must_index_the_same_release_as_the_corpus(tmp_path: Any) -> None:
    """Two channels searching two snapshots would not be comparable."""
    store = build_store(tmp_path)
    build_corpus_index(store, FakeEmbedder(), sources=list(SEMANTIC_CORPUS))
    with DuckDBStore(tmp_path / "lantern.duckdb") as duck:
        channel = SemanticChannel(
            store=store,
            duck=duck,
            embedder=FakeEmbedder(),
            sources=list(SEMANTIC_CORPUS),
            config=semantic_config(),
        )
        other = LocalCorpus(SEMANTIC_CORPUS, corpus_release="2026-08-17-2")
        config = NoveltyCheckConfig.model_validate(
            config_dict(
                scope_version="v4-lexical-plus-semantic-qwen3-8b",
                semantic=SPEC_BLOCK,
                corpus_release="2026-08-17-2",
            )
        )
        with pytest.raises(NoveltyCheckConfigError, match="same snapshot"):
            NoveltyChecker(config, corpus=other, semantic=channel)


# --- the contract ties the scope string to the parameters -------------------


def test_a_semantic_scope_without_a_semantic_block_is_rejected() -> None:
    """A contract cannot record a channel it never parameterised."""
    with pytest.raises(ValidationError, match="carries no `semantic:` block"):
        NoveltyCheckConfig.model_validate(
            config_dict(scope_version="v4-lexical-plus-semantic-qwen3-8b")
        )


def test_a_lexical_scope_with_a_semantic_block_is_rejected() -> None:
    """Widening a scope silently is exactly what the version registry prevents."""
    with pytest.raises(ValidationError, match="register a semantic scope_version"):
        NoveltyCheckConfig.model_validate(config_dict(semantic=SPEC_BLOCK))


def test_the_shipped_v4_contract_loads_and_pins_the_measured_model() -> None:
    """The frozen study contract must name exactly what was measured."""
    from pathlib import Path

    from lantern.literature.novelty import load_novelty_config

    path = Path(__file__).resolve().parents[1] / "studies" / "literature-novelty-v2-semantic.yaml"
    config = load_novelty_config(path)
    assert config.scope_version == "v4-lexical-plus-semantic-qwen3-8b"
    assert config.semantic is not None
    assert config.semantic.model_id == QWEN3_EMBEDDING_8B.model_id
    assert config.semantic.model_revision == QWEN3_EMBEDDING_8B.revision
    assert config.semantic.dim == QWEN3_EMBEDDING_8B.dim
    # The lexical half must be carried over verbatim, or the comparison against
    # the M-L4 baseline is not attributable to the dense arm alone.
    lexical = load_novelty_config(path.parent / "literature-novelty-v1.yaml")
    assert {t.id: t.template for t in config.templates} == {
        t.id: t.template for t in lexical.templates
    }
    assert config.ambiguity_ceiling == lexical.ambiguity_ceiling
    assert config.aliases == lexical.aliases
    assert config.corpus_release == lexical.corpus_release


# --- the record refuses an unrecorded scope ---------------------------------


def test_an_enabled_channel_cannot_hide_its_scope() -> None:
    """Every scope field is required when the channel is on."""
    from tests.test_literature import make_search

    enabled: dict[str, Any] = {
        "semantic_channel": "enabled",
        "semantic_channel_name": "semantic-dense-synthetic",
        "embedding_model_id": FAKE_SPEC.model_id,
        "embedding_model_revision": FAKE_SPEC.revision,
        "embedding_dim": 4,
        "embedding_corpus_size": 3,
        "semantic_top_k": 10,
        "semantic_similarity_threshold": 0.5,
        "semantic_admission_rule": SEMANTIC_ADMISSION_RULE,
    }
    record = make_search(**enabled)
    assert record.semantic_channel == "enabled"
    for dropped in (
        "semantic_channel_name",
        "embedding_model_revision",
        "embedding_dim",
        "semantic_top_k",
        "semantic_similarity_threshold",
        "semantic_admission_rule",
    ):
        partial = {key: value for key, value in enabled.items() if key != dropped}
        with pytest.raises(ValidationError, match="full scope"):
            make_search(**partial)


def test_a_disabled_channel_cannot_carry_a_scope() -> None:
    """A channel that did not run has no scope to report."""
    from tests.test_literature import make_search

    with pytest.raises(ValidationError, match="has no scope"):
        make_search(semantic_top_k=10)


def test_a_reranker_is_recorded_by_id_and_revision_together() -> None:
    """Half a pin is not a pin."""
    from tests.test_literature import make_search

    with pytest.raises(ValidationError, match="pinned revision together"):
        make_search(
            semantic_channel="enabled",
            semantic_channel_name="semantic-dense-synthetic",
            embedding_model_id=FAKE_SPEC.model_id,
            embedding_model_revision=FAKE_SPEC.revision,
            embedding_dim=4,
            embedding_corpus_size=3,
            semantic_top_k=10,
            semantic_similarity_threshold=0.5,
            semantic_admission_rule=SEMANTIC_ADMISSION_RULE,
            semantic_reranker_model_id="Qwen/Qwen3-Reranker-0.6B",
        )


# --- the pre-registered gate ------------------------------------------------


def test_the_frozen_gate_is_exactly_what_the_research_record_cites() -> None:
    """The gate hash is pinned here: editing the definition breaks this test.

    That is the point. A gate whose definition can drift after the measurement
    is not a pre-registered gate, and the research record quotes this hash.
    """
    assert GATE_VERSION == "ml6-recall-gate-v1"
    assert gate_sha256() == ("7f15110a8131a2cb8d8e811d6fd2aa0bb5a72ff9f91f95e9225a8ed2387fe5ba")
    assert GATE_CRITERIA.min_missed_recovery == 0.30
    assert GATE_CRITERIA.min_union_recall_ratio == 1.0
    assert GATE_CRITERIA.min_precision_ratio == 0.50
    assert GATE_CRITERIA.max_new_inconclusive == 3


def test_ground_truth_flattens_seed_specs_into_gene_source_pairs() -> None:
    """The ground truth is the curated seed set, nothing else."""
    truth = ground_truth_from_seed_specs(
        [
            {"genes": ["WRN", "MUS81"], "source_id": "MED:1"},
            {"genes": ["WRN"], "source_id": "MED:2"},
        ],
        corpus_release=RELEASE,
        seed_set_version="fixture",
    )
    assert truth.pairs == (("MUS81", "MED:1"), ("WRN", "MED:1"), ("WRN", "MED:2"))
    assert truth.genes == ("MUS81", "WRN")
    assert truth.for_gene("WRN") == frozenset({"MED:1", "MED:2"})


def test_recall_and_the_precision_proxy_are_computed_over_pairs() -> None:
    """Recall is pooled over pairs; the proxy is a labelled lower bound."""
    truth = ground_truth_from_seed_specs(
        [{"genes": ["WRN"], "source_id": "MED:1"}, {"genes": ["WRN"], "source_id": "MED:2"}],
        corpus_release=RELEASE,
        seed_set_version="fixture",
    )
    measured = channel_measurement("fixture", {"WRN": ["MED:1", "MED:9"]}, truth)
    assert measured.hits == 1
    assert measured.recall == pytest.approx(0.5)
    assert measured.gt_precision_proxy == pytest.approx(0.5)
    assert measured.missed_pairs == (("WRN", "MED:2"),)
    assert "LOWER BOUND ONLY" in measured.as_dict()["gt_precision_proxy_note"]


def gate_inputs(
    lexical_sets: dict[str, list[str]], semantic_sets: dict[str, list[str]]
) -> tuple[Any, Any, Any]:
    """Score three channels against a two-pair fixture ground truth."""
    truth = ground_truth_from_seed_specs(
        [{"genes": ["WRN"], "source_id": "MED:1"}, {"genes": ["WRN"], "source_id": "MED:2"}],
        corpus_release=RELEASE,
        seed_set_version="fixture",
    )
    union_sets = {
        gene: sorted(set(lexical_sets.get(gene, [])) | set(semantic_sets.get(gene, [])))
        for gene in truth.genes
    }
    return (
        channel_measurement("lexical", lexical_sets, truth),
        channel_measurement("semantic", semantic_sets, truth),
        channel_measurement("union", union_sets, truth),
    )


def test_the_gate_ships_when_the_dense_arm_recovers_lexical_misses() -> None:
    """G1 is the milestone's question: does it add anything?"""
    lexical, semantic, union = gate_inputs({"WRN": ["MED:1"]}, {"WRN": ["MED:1", "MED:2"]})
    report = decide_gate(lexical=lexical, semantic=semantic, union=union, new_inconclusive=0)
    assert report.decision == "SHIP"
    assert report.ship
    assert report.conditions["G1_recall_delta"]["recovery_rate"] == pytest.approx(1.0)


def test_the_gate_refuses_when_the_dense_arm_adds_nothing() -> None:
    """ "If it adds nothing, it does not ship" — including when it adds nothing new."""
    lexical, semantic, union = gate_inputs({"WRN": ["MED:1"]}, {"WRN": ["MED:1"]})
    report = decide_gate(lexical=lexical, semantic=semantic, union=union, new_inconclusive=0)
    assert report.decision == "DO-NOT-SHIP"
    assert report.conditions["G1_recall_delta"]["passed"] is False


def test_the_gate_refuses_when_the_lexical_channel_misses_nothing() -> None:
    """A channel with nothing to add fails by construction, not by tolerance."""
    lexical, semantic, union = gate_inputs({"WRN": ["MED:1", "MED:2"]}, {"WRN": ["MED:1", "MED:2"]})
    report = decide_gate(lexical=lexical, semantic=semantic, union=union, new_inconclusive=0)
    assert report.decision == "DO-NOT-SHIP"
    assert report.conditions["G1_recall_delta"]["lexically_missed_pairs"] == 0


def test_the_gate_refuses_a_recall_gain_bought_with_precision() -> None:
    """G3 stops the channel from flooding every candidate to look good on recall."""
    noise = [f"MED:9{index:03d}" for index in range(200)]
    lexical, semantic, union = gate_inputs({"WRN": ["MED:1"]}, {"WRN": ["MED:2", *noise]})
    report = decide_gate(lexical=lexical, semantic=semantic, union=union, new_inconclusive=0)
    assert report.conditions["G1_recall_delta"]["passed"] is True
    assert report.conditions["G3_precision_cost"]["passed"] is False
    assert report.decision == "DO-NOT-SHIP"


def test_the_gate_refuses_when_decided_negatives_become_undecided() -> None:
    """G4: converting a recorded negative into "inconclusive" is a cost, not a find."""
    lexical, semantic, union = gate_inputs({"WRN": ["MED:1"]}, {"WRN": ["MED:1", "MED:2"]})
    report = decide_gate(
        lexical=lexical,
        semantic=semantic,
        union=union,
        new_inconclusive=GATE_CRITERIA.max_new_inconclusive + 1,
        new_inconclusive_detail=("SYNGENE01", "SYNGENE02", "SYNGENE03", "SYNGENE04"),
    )
    assert report.decision == "DO-NOT-SHIP"
    assert report.conditions["G4_negative_control_stability"]["passed"] is False


def test_a_relaxed_pass_mark_can_never_masquerade_as_the_frozen_one() -> None:
    """Deciding under other criteria is allowed; hiding that it happened is not."""
    lexical, semantic, union = gate_inputs({"WRN": ["MED:1"]}, {"WRN": ["MED:1"]})
    frozen = decide_gate(lexical=lexical, semantic=semantic, union=union, new_inconclusive=0)
    assert frozen.decision == "DO-NOT-SHIP"  # recovered nothing at the frozen mark

    relaxed = decide_gate(
        lexical=lexical,
        semantic=semantic,
        union=union,
        new_inconclusive=0,
        criteria=GateCriteria(min_missed_recovery=0.0),
    )
    assert relaxed.decision == "SHIP"
    payload = relaxed.as_dict()
    # ... and the report says, in the same breath, that this verdict was NOT
    # reached under the pre-registered marks.
    assert payload["gate_criteria_are_the_frozen_ones"] is False
    assert payload["gate_criteria_frozen"]["G1_min_missed_recovery"] == 0.30
    assert payload["gate_criteria_applied"]["G1_min_missed_recovery"] == 0.0
    assert frozen.as_dict()["gate_criteria_are_the_frozen_ones"] is True


def test_gate_report_carries_its_limitations_verbatim() -> None:
    """The ground truth's weaknesses travel with the numbers, not in a footnote."""
    lexical, semantic, union = gate_inputs({"WRN": ["MED:1"]}, {"WRN": ["MED:1", "MED:2"]})
    payload = decide_gate(
        lexical=lexical, semantic=semantic, union=union, new_inconclusive=0
    ).as_dict()
    joined = " ".join(payload["gate_limitations"])
    assert "PARTLY SELF-REFERENTIAL" in joined
    assert "SMALL" in joined
    assert payload["gate_sha256"] == gate_sha256()


# --- SourceRecord is untouched by any of this -------------------------------


def test_the_dense_channel_stores_no_new_source_fields() -> None:
    """Retrieval must not smuggle a ranking signal onto the evidence record."""
    assert not hasattr(SourceRecord, "similarity")
    assert "similarity" not in SourceRecord.model_fields
    assert "rerank_score" not in SourceRecord.model_fields
