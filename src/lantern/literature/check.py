"""Run-level novelty check: evaluate a discovery run's cards, mutate nothing.

``lantern literature check <run-id>`` reads a completed Discovery Mode run,
re-evaluates every candidate against the frozen baseline and the literature
corpus, and writes the outcome into a **new** run directory that references the
original by id and config checksum. The checked run is opened read-only and is
never touched: its ``config.yaml`` is immutable by construction (ADR-0005), its
``discovery.json`` keeps the flags the scan actually produced, and an upgraded
flag lives in the new run beside the search record that earned it.

Wiring these outcomes back into Discovery Mode's own card contract is M-L7 and a
breaking contract change (ADR-0017 Decision 6): ``NoveltyFlag`` would widen from
``KNOWN``/``UNCHECKED-NOVEL`` to the six-outcome vocabulary, and
``NOVELTY_SCOPE`` would become a versioned registry lookup. Nothing in this
module edits ``discover/``.

Zero LLM, as with the rest of M-L1..M-L4.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

from lantern.discover.config import NoveltyBaseline
from lantern.literature.models import novelty_provenance_record
from lantern.literature.novelty import (
    LIVE_ARM_DISABLED_NOTE,
    LOCAL_ARM_NOTE,
    SEMANTIC_ARM_ENABLED_NOTE,
    LocalCorpus,
    NoveltyChecker,
    load_novelty_config,
)
from lantern.literature.seed import (
    REGISTRY_CUSTODY_NOTE,
    SEED_SET_VERSION,
    build_seed_cards,
)
from lantern.literature.store import LiteratureStore
from lantern.provenance import (
    ProvenanceChain,
    ProvenanceRecord,
    collect_software_versions,
    sha256_file,
)
from lantern.reports.literature import render_literature_check_report
from lantern.runs import RunManager
from lantern.storage import DuckDBStore

if TYPE_CHECKING:
    from collections.abc import Callable

    from lantern.datasets.literature.client import EuropePmcClient
    from lantern.literature.novelty import NoveltyCheckResult
    from lantern.literature.seed import SeedCardSet
    from lantern.literature.semantic import SemanticChannel

__all__ = [
    "CHECK_BANNER",
    "DEFAULT_CONFIG_RELPATH",
    "LiteratureCheckError",
    "LiteratureCheckSummary",
    "run_literature_check",
    "seed_corpus_cards",
]

_SCHEMA_VERSION: Final = 1
_SLUG: Final = "literature-check"
_SOFTWARE: Final = ("pandas", "pyarrow", "duckdb", "pydantic")

#: Printed on the run and written into its output.
CHECK_BANNER: Final = "LITERATURE NOVELTY CHECK — RECORDED SEARCH SCOPE, NOT A NOVELTY CLAIM"

#: Default location of the frozen check contract, relative to the project root.
DEFAULT_CONFIG_RELPATH: Final = Path("studies") / "literature-novelty-v1.yaml"


class LiteratureCheckError(RuntimeError):
    """The literature check cannot run against the given run or corpus."""


@dataclass(frozen=True)
class LiteratureCheckSummary:
    """What one literature-check run produced."""

    run_id: str
    run_root: Path
    source_run_id: str
    corpus_release: str
    n_candidates: int
    outcomes: dict[str, int]
    results: tuple[NoveltyCheckResult, ...]
    seed_cards: SeedCardSet
    report_path: Path
    json_path: Path
    live_arm: bool
    semantic_arm: bool = False


def _release_midnight(corpus_release: str) -> datetime:
    """Deterministic ``created_at`` for seed cards: the release date at 00:00 UTC.

    Derived rather than "now" so that re-seeding the same corpus release writes
    byte-identical cards; the store is append-only within a release and refuses
    to rewrite a stored record with different content.
    """
    return datetime.fromisoformat(corpus_release.rsplit("-", 1)[0]).replace(tzinfo=UTC)


def _semantic_scope(semantic: SemanticChannel | None) -> Any:
    """The semantic channel's full scope, or the literal string ``"disabled"``.

    A disabled channel is written down as disabled; an enabled one is written
    down in full (model, revision, dim, depth, threshold, admission rule,
    reranker), because a scope the reader cannot see is not a recorded scope.
    """
    if semantic is None:
        return "disabled"
    return {**semantic.config.as_dict(), "corpus_size": semantic.corpus_size}


def _open_corpus(data_root: Path, corpus_release: str) -> tuple[LiteratureStore, LocalCorpus]:
    store = LiteratureStore(data_root, corpus_release=corpus_release)
    if not store.table_path("sources").is_file():
        raise LiteratureCheckError(
            f"no literature corpus at {store.table_path('sources')}: run the Europe PMC "
            "ingest for release "
            f"{corpus_release} before checking novelty against it"
        )
    sources = store.read_sources()
    if not sources:
        raise LiteratureCheckError(f"literature corpus {corpus_release} holds no sources")
    return store, LocalCorpus(sources, corpus_release=corpus_release)


def seed_corpus_cards(
    *,
    data_root: Path,
    corpus_release: str,
    write: bool = True,
) -> SeedCardSet:
    """Build (and optionally store) the M-L3 seeded WRN card set.

    Every quote is validated verbatim against the stored source text as the
    cards are built, and the store re-validates on write and again on read.
    ``write=False`` builds the set without touching the store — the mode the
    novelty check uses, since it only needs the cards in memory.
    """
    store, _corpus = _open_corpus(data_root, corpus_release)
    seed = build_seed_cards(
        store.read_sources(),
        corpus_release=corpus_release,
        created_at=_release_midnight(corpus_release),
    )
    if write and seed.cards:
        store.write_cards(list(seed.cards))
        payload = seed.as_dict()
        out_path = store.release_dir / "seed_cards.json"
        out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return seed


def run_literature_check(
    run_id: str,
    *,
    data_root: Path,
    runs_root: Path,
    config_path: Path,
    client: EuropePmcClient | None = None,
    semantic: SemanticChannel | None = None,
    now: Callable[[], datetime] | None = None,
) -> LiteratureCheckSummary:
    """Check one discovery run's candidates and write a new run recording the scope.

    ``client`` enables the live Europe PMC arm; ``None`` runs the local arm only
    and records the degradation on every result (:data:`LIVE_ARM_DISABLED_NOTE`).

    ``semantic`` enables the OPTIONAL M-L6 dense recall channel. It defaults to
    ``None``: the check is complete without a GPU, and every search record states
    which state the channel ran in rather than leaving it implied.
    """
    manager = RunManager(runs_root)
    source_run = manager.load_run(run_id)
    discovery_path = source_run.results_dir / "discovery.json"
    if not discovery_path.is_file():
        raise LiteratureCheckError(
            f"run {run_id} has no results/discovery.json: only a completed Discovery "
            "Mode run carries candidate cards to check"
        )
    discovery = json.loads(discovery_path.read_text(encoding="utf-8"))
    candidates = discovery.get("candidates") or []
    if not candidates:
        raise LiteratureCheckError(f"run {run_id} recorded no candidates to check")
    source_metadata = source_run.read_metadata()
    source_config = source_run.read_config()
    baseline_raw = source_config.get("novelty_baseline")
    if not isinstance(baseline_raw, dict):
        raise LiteratureCheckError(
            f"run {run_id} config carries no novelty_baseline: the frozen baseline is "
            "evaluated first and is dispositive, so it cannot be skipped"
        )
    baseline = NoveltyBaseline.model_validate(baseline_raw)

    config = load_novelty_config(config_path)
    store, corpus = _open_corpus(data_root, config.corpus_release)
    seed = build_seed_cards(
        store.read_sources(),
        corpus_release=config.corpus_release,
        created_at=_release_midnight(config.corpus_release),
    )

    run_config: dict[str, Any] = {
        "mode": "literature-novelty-check",
        "schema_version": _SCHEMA_VERSION,
        "banner": CHECK_BANNER,
        "source_run": {
            "run_id": run_id,
            "study_id": discovery.get("study_id"),
            "config_sha256": source_metadata.config_sha256,
            "seed": source_metadata.seed,
            "discovery_json_sha256": sha256_file(discovery_path),
            "note": (
                "The checked run is READ-ONLY here. Its cards keep the flags its own "
                "scan produced; upgraded flags live in this run only. Wiring them back "
                "into Discovery Mode's card contract is M-L7 (ADR-0017 Decision 6)."
            ),
        },
        "novelty_check_config": {
            "path": str(config_path),
            "sha256": sha256_file(config_path),
            **config.model_dump(mode="json"),
        },
        "corpus": {
            "corpus_release": config.corpus_release,
            "sources": len(corpus),
            "sources_parquet_sha256": sha256_file(store.table_path("sources")),
            # The anchor for every stored custody pointer: raw_payload_path and
            # full_text_path on source records are relative to THIS directory,
            # not to the repository root or the cwd.
            "data_root": str(data_root.resolve()),
        },
        "seed_card_set": {
            "seed_set_version": SEED_SET_VERSION,
            "n_cards": len(seed.cards),
            "missing_source_ids": list(seed.missing_source_ids),
        },
        "arms": {
            "local": LOCAL_ARM_NOTE,
            "live": "enabled" if client is not None else LIVE_ARM_DISABLED_NOTE,
        },
        "llm": "NONE. Neither the lexical checker nor the semantic channel runs a "
        "generative model; the review stage is M-L5 (ADR-0016).",
        "semantic_channel": _semantic_scope(semantic),
    }
    run = manager.create_run(_SLUG, run_config, seed=source_metadata.seed)
    run.write_metadata(status="running")

    checker = NoveltyChecker(
        config,
        corpus=corpus,
        baseline=baseline,
        seed_cards=seed,
        client=client,
        semantic=semantic,
        now=now,
    )
    results = tuple(
        checker.check(
            str(card["candidate_gene"]),
            run_id=run.run_id,
            previous_flag=str(card.get("novelty_flag")) if card.get("novelty_flag") else None,
        )
        for card in candidates
    )

    outcomes: dict[str, int] = {}
    for result in results:
        outcomes[result.outcome] = outcomes.get(result.outcome, 0) + 1

    payload: dict[str, Any] = {
        "schema_version": _SCHEMA_VERSION,
        "mode": "literature-novelty-check",
        "banner": CHECK_BANNER,
        "run_id": run.run_id,
        "checked_run_id": run_id,
        "checked_run_study_id": discovery.get("study_id"),
        "checked_run_unmodified": True,
        "corpus_release": config.corpus_release,
        "corpus_sources": len(corpus),
        "check_id": config.check_id,
        "scope_version": config.scope_version,
        "ambiguity_ceiling": config.ambiguity_ceiling,
        "live_arm": "enabled" if client is not None else "disabled",
        "live_arm_note": None if client is not None else LIVE_ARM_DISABLED_NOTE,
        "local_arm_note": LOCAL_ARM_NOTE,
        "semantic_channel": _semantic_scope(semantic),
        "semantic_arm": "enabled" if semantic is not None else "disabled",
        "semantic_arm_note": SEMANTIC_ARM_ENABLED_NOTE if semantic is not None else None,
        "llm_used": False,
        "n_candidates": len(results),
        "outcomes": outcomes,
        "results": [result.as_dict() for result in results],
        "seed_card_set": seed.as_dict(),
        "registry_custody": REGISTRY_CUSTODY_NOTE,
        "limitations": [
            "A lexical co-mention is a bibliographic fact, not evidence that a "
            "retrieved paper supports (or contradicts) the candidate: no stance is "
            "judged here, and no evidence layer is added to any Discovery card.",
            "NOVELTY-CHECKED-NEGATIVE means the recorded queries returned nothing in "
            "the recorded scope. It is the absence of retrieved evidence, never "
            "evidence of novelty.",
            "Alias coverage is a hand-curated table: a candidate whose literature uses "
            "an undeclared synonym is searched under a name that literature may not use.",
            (
                "No semantic/embedding channel ran in this check, so a paper that never "
                "uses the frozen terms is invisible to it."
                if semantic is None
                else "The semantic channel widens the CONTEXT requirement, not the SYMBOL "
                "requirement: its admission rule still needs the symbol (or a declared "
                "alias) to appear in the stored title or abstract, so a paper that "
                "discusses the biology without naming the gene remains invisible to "
                "both channels. Only titles and abstracts are embedded; stored OA full "
                "text is not in the dense index."
            ),
            "The checked Discovery run is unchanged; its cards still carry the flags "
            "its own scan produced.",
            "Cards built from records retrieved by THIS check live in this run's "
            "novelty.json only and are not written into the corpus store; the store "
            "holds the curated seed card set, whose ids and timestamps are derived "
            "and therefore stable across re-runs.",
        ],
    }
    json_path = run.results_dir / "novelty.json"
    json_path.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    render_literature_check_report(payload, run.report_path)

    software = collect_software_versions(*_SOFTWARE)
    chain = ProvenanceChain()
    corpus_record = ProvenanceRecord(
        kind="imported_artifact",
        name=f"literature-corpus-{config.corpus_release}",
        description=(
            f"Literature corpus snapshot searched by this check: {len(corpus)} stored "
            "Europe PMC source records with sha256 payload custody"
        ),
        source_name="Europe PMC",
        dataset_release=config.corpus_release,
        checksum_sha256=sha256_file(store.table_path("sources")),
        parameters={"sources": len(corpus), "path": str(store.table_path("sources"))},
        software=software,
    )
    chain.append(corpus_record)
    scan_record = ProvenanceRecord(
        kind="imported_artifact",
        name=f"discovery-run-{run_id}",
        description=(
            f"Discovery Mode run {run_id} read read-only: its candidate cards are the "
            "input to this check and are not modified"
        ),
        checksum_sha256=sha256_file(discovery_path),
        parameters={
            "run_id": run_id,
            "config_sha256": source_metadata.config_sha256,
            "n_candidates": len(candidates),
        },
        software=software,
    )
    chain.append(scan_record)
    seed_record = ProvenanceRecord(
        kind="transformation",
        name=f"literature-seed-cards-{config.corpus_release}",
        description=(
            f"M-L3 seeded WRN card set: {len(seed.cards)} evidence card(s) whose every "
            "claim quote was validated verbatim against its stored source"
        ),
        dataset_release=config.corpus_release,
        input_ids=[corpus_record.id],
        parameters={
            "seed_set_version": SEED_SET_VERSION,
            "cards": len(seed.cards),
            "missing_source_ids": list(seed.missing_source_ids),
        },
        software=software,
    )
    chain.append(seed_record)

    search_ids: list[str] = []
    with DuckDBStore(data_root / "lantern.duckdb") as duck:
        store.register_views(duck)
        for result in results:
            store.append_novelty_search(duck, result.search)
            record = novelty_provenance_record(
                result.search, input_ids=[corpus_record.id, scan_record.id, seed_record.id]
            )
            chain.append(record)
            search_ids.append(record.id)

    chain.append(
        ProvenanceRecord(
            kind="result",
            name=f"literature-novelty-check-{run.run_id}",
            description=(
                "Recorded novelty outcomes for every candidate of the checked run, with "
                "the executed queries, hit counts and scope behind each one. Outcomes "
                "are scopes, never novelty claims."
            ),
            checksum_sha256=sha256_file(json_path),
            input_ids=[corpus_record.id, scan_record.id, seed_record.id, *search_ids],
            parameters={
                "schema_version": _SCHEMA_VERSION,
                "checked_run_id": run_id,
                "outcomes": outcomes,
                "scope_version": config.scope_version,
                "live_arm": client is not None,
                "semantic_arm": semantic is not None,
                "semantic_scope": _semantic_scope(semantic),
            },
            software=software,
        )
    )
    run.save_provenance(chain)
    run.finalize("completed")

    return LiteratureCheckSummary(
        run_id=run.run_id,
        run_root=run.root,
        source_run_id=run_id,
        corpus_release=config.corpus_release,
        n_candidates=len(results),
        outcomes=outcomes,
        results=results,
        seed_cards=seed,
        report_path=run.report_path,
        json_path=json_path,
        live_arm=client is not None,
        semantic_arm=semantic is not None,
    )
