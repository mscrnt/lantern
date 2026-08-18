#!/usr/bin/env python
"""Reranker ORDERING diagnostic: does the pinned reranker rank better than cosine?

The gate measures the reranker as a set (it keeps ``rerank_keep`` of the admitted
candidates). That conflates two things — the keep depth and the ordering. This
script separates them: for every ground-truth pair, it records the rank the
DENSE ordering gives it and the rank the RERANKER ordering gives it, then reports
recall@k under both orderings over the same admitted candidate pool.

Post-hoc diagnostic. It does not feed the pre-registered gate, and it cannot:
the gate was frozen before any of these numbers existed.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:  # pragma: no cover - script bootstrap
    sys.path.insert(0, str(REPO_ROOT / "src"))

from lantern.literature.check import _release_midnight  # noqa: E402
from lantern.literature.embeddings import (  # noqa: E402
    QWEN3_EMBEDDING_8B,
    SentenceTransformerEmbedder,
)
from lantern.literature.novelty import load_novelty_config  # noqa: E402
from lantern.literature.recall_gate import ground_truth_from_seed_specs  # noqa: E402
from lantern.literature.seed import SEED_SET_VERSION, build_seed_cards  # noqa: E402
from lantern.literature.semantic import (  # noqa: E402
    QWEN3_RERANKER_0_6B,
    Qwen3Reranker,
    SemanticChannel,
    SemanticChannelConfig,
)
from lantern.literature.store import LiteratureStore  # noqa: E402
from lantern.storage import DuckDBStore  # noqa: E402

CORPUS_RELEASE = "2026-08-17-2"


def main() -> int:
    """Compare dense ordering against reranker ordering on the same pool."""
    data_root = REPO_ROOT / "data"
    store = LiteratureStore(data_root, corpus_release=CORPUS_RELEASE)
    sources = store.read_sources()
    config = load_novelty_config(REPO_ROOT / "studies" / "literature-novelty-v2-semantic.yaml")
    assert config.semantic is not None
    seed = build_seed_cards(
        sources,
        corpus_release=CORPUS_RELEASE,
        created_at=_release_midnight(CORPUS_RELEASE),
    )
    truth = ground_truth_from_seed_specs(
        seed.specs, corpus_release=CORPUS_RELEASE, seed_set_version=SEED_SET_VERSION
    )
    # rerank_keep=None so the two orderings cover the IDENTICAL candidate pool.
    base = SemanticChannelConfig.from_spec(config.semantic)
    unbounded = SemanticChannelConfig(
        model_id=base.model_id,
        model_revision=base.model_revision,
        dim=base.dim,
        top_k=base.top_k,
        similarity_threshold=base.similarity_threshold,
        query_template=base.query_template,
        task_instruction=base.task_instruction,
        require_alias_mention=base.require_alias_mention,
        reranker_model_id=base.reranker_model_id,
        reranker_revision=base.reranker_revision,
        rerank_keep=None,
    )
    embedder = SentenceTransformerEmbedder(QWEN3_EMBEDDING_8B, device="cuda", batch_size=8)
    embedder._model.max_seq_length = 2048
    reranker = Qwen3Reranker(QWEN3_RERANKER_0_6B, device="cuda")
    now = datetime.now(UTC)

    ranks: dict[str, list[dict[str, object]]] = {}
    with DuckDBStore(data_root / "lantern.duckdb") as duck:
        channel = SemanticChannel(
            store=store,
            duck=duck,
            embedder=embedder,
            sources=sources,
            config=unbounded,
            reranker=reranker,
        )
        for gene in truth.genes:
            aliases = config.aliases_for(gene)
            _executed, hits = channel.retrieve(aliases, executed_at=now)
            expected = truth.for_gene(gene)
            ranks[gene] = [
                {
                    "source_id": hit.source.source_id,
                    "dense_rank": hit.dense_rank,
                    "rerank_rank": hit.rerank_rank,
                    "similarity": round(hit.similarity, 4),
                    "rerank_score": round(hit.rerank_score or 0.0, 6),
                    "ground_truth": hit.source.source_id in expected,
                }
                for hit in hits
            ]
            print(
                f"{gene}: pool {len(hits)}, gt in pool "
                f"{sum(1 for r in ranks[gene] if r['ground_truth'])}",
                flush=True,
            )

    def recall_at(k: int, key: str) -> tuple[int, int]:
        found = 0
        for gene in truth.genes:
            expected = truth.for_gene(gene)
            in_top = {
                str(row["source_id"])
                for row in ranks[gene]
                if isinstance(row[key], int) and int(row[key]) <= k  # type: ignore[arg-type]
            }
            found += len(expected & in_top)
        return found, len(truth.pairs)

    # Dense rank is a rank in the RAW top-k scan, so re-rank the admitted pool by
    # similarity to compare like with like.
    for gene in ranks:
        by_similarity = sorted(
            ranks[gene], key=lambda row: (-float(row["similarity"]), str(row["source_id"]))
        )
        for position, row in enumerate(by_similarity, start=1):
            row["dense_pool_rank"] = position

    curves = {
        str(k): {
            "dense": recall_at(k, "dense_pool_rank"),
            "reranked": recall_at(k, "rerank_rank"),
        }
        for k in (5, 10, 20, 30, 50)
    }
    payload = {
        "diagnostic": "reranker ordering vs dense ordering over the identical admitted pool",
        "post_hoc": (
            "POST-HOC DIAGNOSTIC, not part of the pre-registered gate: these numbers "
            "did not exist when the gate was frozen and did not influence it."
        ),
        "corpus_release": CORPUS_RELEASE,
        "embedding_model": f"{QWEN3_EMBEDDING_8B.model_id}@{QWEN3_EMBEDDING_8B.revision}",
        "reranker_model": f"{QWEN3_RERANKER_0_6B.model_id}@{QWEN3_RERANKER_0_6B.revision}",
        "gt_pairs": len(truth.pairs),
        "recall_at_k": curves,
        "reranker_peak_vram_gib": round(reranker.peak_vram_bytes()[0] / 2**30, 3),
        "ranks": ranks,
    }
    out = REPO_ROOT / "data" / "results" / "ml6_reranker_diagnostic.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(curves, indent=2))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
