#!/usr/bin/env python
"""Run the PRE-REGISTERED M-L6 recall gate (GPU, local).

The measurement definition and the pass marks live in
:mod:`lantern.literature.recall_gate` and were frozen and hashed before this
script was ever executed; nothing here chooses a number. This script only:

1. rebuilds the ground truth from the M-L3 seed card specs,
2. measures the LEXICAL channel's retrieval sets on that ground truth (the
   channel exactly as M-L4 ships it),
3. measures the SEMANTIC channel's retrieval sets, with and without the pinned
   reranker,
4. measures their union,
5. applies the frozen criteria and writes the verdict.

Long-running (loads an 8B embedder and, optionally, a reranker): run it under
tmux and poll the log.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:  # pragma: no cover - script bootstrap
    sys.path.insert(0, str(REPO_ROOT / "src"))

from lantern.literature.check import _release_midnight  # noqa: E402
from lantern.literature.embeddings import (  # noqa: E402
    QWEN3_EMBEDDING_8B,
    SentenceTransformerEmbedder,
)
from lantern.literature.novelty import LocalCorpus, load_novelty_config  # noqa: E402
from lantern.literature.recall_gate import (  # noqa: E402
    GATE_CRITERIA,
    GATE_VERSION,
    channel_measurement,
    decide_gate,
    gate_sha256,
    ground_truth_from_seed_specs,
)
from lantern.literature.seed import SEED_SET_VERSION, build_seed_cards  # noqa: E402
from lantern.literature.semantic import (  # noqa: E402
    QWEN3_RERANKER_0_6B,
    Qwen3Reranker,
    SemanticChannel,
    SemanticChannelConfig,
)
from lantern.literature.store import LiteratureStore  # noqa: E402
from lantern.storage import DuckDBStore  # noqa: E402


def lexical_retrieval(corpus: LocalCorpus, config: Any, gene: str) -> set[str]:
    """The lexical channel's retrieval set for one gene: EVIDENCE probes only.

    Exactly what ``NoveltyChecker.check`` collects into ``local_hits`` before any
    card budget is applied — the ambiguity probe is a guard, not a retrieval arm,
    so it is excluded here just as it is there.
    """
    found: set[str] = set()
    for alias in config.aliases_for(gene):
        for template in config.evidence_templates:
            found.update(source.source_id for source in corpus.search(template.render(alias)))
    return found


def main() -> int:
    """Measure both channels against the frozen ground truth and decide."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus-release", default="2026-08-17-2")
    parser.add_argument("--data-root", default=str(REPO_ROOT / "data"))
    parser.add_argument(
        "--config", default=str(REPO_ROOT / "studies" / "literature-novelty-v2-semantic.yaml")
    )
    parser.add_argument("--no-reranker", action="store_true")
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    print(f"gate {GATE_VERSION} sha256={gate_sha256()}")
    print(f"criteria (frozen before measurement): {json.dumps(GATE_CRITERIA.as_dict())}")

    data_root = Path(args.data_root)
    store = LiteratureStore(data_root, corpus_release=args.corpus_release)
    sources = store.read_sources()
    corpus = LocalCorpus(sources, corpus_release=args.corpus_release)
    check_config = load_novelty_config(Path(args.config))
    seed = build_seed_cards(
        sources,
        corpus_release=args.corpus_release,
        created_at=_release_midnight(args.corpus_release),
    )
    truth = ground_truth_from_seed_specs(
        seed.specs, corpus_release=args.corpus_release, seed_set_version=SEED_SET_VERSION
    )
    print(f"ground truth: {len(truth.pairs)} pairs over {len(truth.genes)} genes: {truth.genes}")

    print("measuring LEXICAL channel ...", flush=True)
    started = time.perf_counter()
    lexical_sets = {gene: lexical_retrieval(corpus, check_config, gene) for gene in truth.genes}
    lexical_seconds = time.perf_counter() - started
    lexical = channel_measurement(
        "lexical (M-L4 as shipped, evidence probes, local arm)",
        {gene: sorted(ids) for gene, ids in lexical_sets.items()},
        truth,
        notes=(
            "Frozen fielded TITLE_ABS queries over the same corpus snapshot; "
            "retrieval set before the per-candidate card budget."
        ),
    )
    print(
        f"  lexical recall {lexical.hits}/{lexical.gt_pairs} = {lexical.recall:.3f} "
        f"({lexical_seconds:.2f} s)"
    )

    print(f"loading {QWEN3_EMBEDDING_8B.model_id} ...", flush=True)
    embedder = SentenceTransformerEmbedder(QWEN3_EMBEDDING_8B, device="cuda", batch_size=8)
    embedder._model.max_seq_length = 2048
    semantic_spec = check_config.semantic
    assert semantic_spec is not None, "the gate contract must carry a semantic block"
    base_config = SemanticChannelConfig.from_spec(semantic_spec)

    with DuckDBStore(data_root / "lantern.duckdb") as duck:
        from datetime import UTC, datetime

        now = datetime.now(UTC)
        channel = SemanticChannel(
            store=store,
            duck=duck,
            embedder=embedder,
            sources=sources,
            config=base_config,
        )
        print("measuring SEMANTIC channel (no reranker) ...", flush=True)
        started = time.perf_counter()
        semantic_sets: dict[str, list[str]] = {}
        similarity_detail: dict[str, list[list[Any]]] = {}
        for gene in truth.genes:
            aliases = check_config.aliases_for(gene)
            executed, hits = channel.retrieve(aliases, executed_at=now)
            semantic_sets[gene] = sorted({hit.source.source_id for hit in hits})
            similarity_detail[gene] = [
                [hit.source.source_id, round(hit.similarity, 4), hit.dense_rank] for hit in hits
            ]
            print(
                f"  {gene}: {executed.hit_count} admitted (query latency "
                f"{channel.last_latency_seconds:.2f} s)",
                flush=True,
            )
        semantic_seconds = time.perf_counter() - started
        semantic = channel_measurement(
            "semantic dense (Qwen3-Embedding-8B, no reranker)",
            semantic_sets,
            truth,
            notes=(
                f"top_k={base_config.top_k}, threshold={base_config.similarity_threshold}, "
                f"admission requires the symbol/alias in the stored title or abstract."
            ),
        )
        union_sets = {
            gene: sorted(set(lexical_sets.get(gene, set())) | set(semantic_sets.get(gene, [])))
            for gene in truth.genes
        }
        union = channel_measurement("union (lexical OR semantic)", union_sets, truth)

        reranked = reranked_union = None
        rerank_seconds = 0.0
        rerank_vram = (0, 0)
        reranked_sets: dict[str, list[str]] = {}
        if not args.no_reranker and semantic_spec.reranker_model_id:
            print("unloading embedder, loading reranker ...", flush=True)
            embedder.unload()
            reranker = Qwen3Reranker(QWEN3_RERANKER_0_6B, device="cuda")
            # A second embedder instance is needed for the query vectors; the
            # index is unchanged, so this is the same pinned model and index.
            embedder2 = SentenceTransformerEmbedder(QWEN3_EMBEDDING_8B, device="cuda", batch_size=8)
            embedder2._model.max_seq_length = 2048
            channel2 = SemanticChannel(
                store=store,
                duck=duck,
                embedder=embedder2,
                sources=sources,
                config=base_config,
                reranker=reranker,
            )
            started = time.perf_counter()
            for gene in truth.genes:
                aliases = check_config.aliases_for(gene)
                executed, hits = channel2.retrieve(aliases, executed_at=now)
                reranked_sets[gene] = sorted({hit.source.source_id for hit in hits})
                print(f"  [rerank] {gene}: {executed.hit_count} kept", flush=True)
            rerank_seconds = time.perf_counter() - started
            rerank_vram = reranker.peak_vram_bytes()
            reranked = channel_measurement(
                f"semantic dense + reranker ({QWEN3_RERANKER_0_6B.model_id})",
                reranked_sets,
                truth,
                notes=f"rerank_keep={base_config.rerank_keep}",
            )
            reranked_union = channel_measurement(
                "union (lexical OR semantic+reranker)",
                {
                    gene: sorted(
                        set(lexical_sets.get(gene, set())) | set(reranked_sets.get(gene, []))
                    )
                    for gene in truth.genes
                },
                truth,
            )

    report = decide_gate(
        lexical=lexical,
        semantic=semantic,
        union=union,
        new_inconclusive=0,
        new_inconclusive_detail=(
            "G4 is evaluated by the outcome re-run (scripts/ml6_recheck.py), which "
            "compares the 15 candidates' outcomes with the channel on and off; this "
            "figure is filled in there."
        ),
        reranked=reranked,
        reranked_union=reranked_union,
    )
    payload = report.as_dict()
    payload["ground_truth"] = truth.as_dict()
    payload["timings"] = {
        "lexical_seconds": round(lexical_seconds, 3),
        "semantic_seconds": round(semantic_seconds, 3),
        "rerank_seconds": round(rerank_seconds, 3),
    }
    payload["semantic_scope"] = base_config.as_dict()
    payload["similarity_detail"] = similarity_detail
    payload["retrieval_sets"] = {
        "lexical": {gene: sorted(ids) for gene, ids in lexical_sets.items()},
        "semantic": semantic_sets,
        "semantic_reranked": reranked_sets,
    }
    payload["reranker_peak_vram_gib"] = round(rerank_vram[0] / 2**30, 3)
    payload["note"] = (
        "G4 (negative-control stability) is measured by the outcome re-run and is "
        "reported as 0 here; read the final decision from the re-run's combined "
        "report, not from this file alone."
    )
    out = Path(args.out) if args.out else REPO_ROOT / "data" / "results" / "ml6_recall_gate.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: payload[k] for k in ("decision", "conditions")}, indent=2))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
