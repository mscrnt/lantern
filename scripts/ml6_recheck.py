#!/usr/bin/env python
"""Re-check the 15 discovery candidates WITH and WITHOUT the dense channel.

This is the scientifically interesting half of M-L6 and the measurement behind
the gate's G4 condition. Both checks run back to back in one session against the
same corpus snapshot and the same live Europe PMC index, so the ONLY difference
between them is the semantic arm:

* arm A — ``studies/literature-novelty-v1.yaml`` (scope v3, lexical only);
* arm B — ``studies/literature-novelty-v2-semantic.yaml`` (scope v4, the same
  lexical templates verbatim PLUS the dense channel).

Neither run touches the checked discovery run: it is opened read-only, exactly
as M-L4 does.

Long-running (live API + an 8B model): run under tmux.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:  # pragma: no cover - script bootstrap
    sys.path.insert(0, str(REPO_ROOT / "src"))

from lantern.datasets.literature.client import EuropePmcClient  # noqa: E402
from lantern.literature.check import run_literature_check  # noqa: E402
from lantern.literature.embeddings import (  # noqa: E402
    QWEN3_EMBEDDING_8B,
    SentenceTransformerEmbedder,
)
from lantern.literature.novelty import load_novelty_config  # noqa: E402
from lantern.literature.semantic import SemanticChannel, SemanticChannelConfig  # noqa: E402
from lantern.literature.store import LiteratureStore  # noqa: E402
from lantern.storage import DuckDBStore  # noqa: E402


def summarise(summary: Any) -> dict[str, dict[str, Any]]:
    """Per-candidate outcome view of one check run."""
    return {
        result.symbol: {
            "outcome": result.outcome,
            "local_hits": result.local_hits,
            "live_hits": result.live_hits,
            "semantic_hits": result.semantic_hits,
            "cards": len(result.cards),
            "semantic_only_cards": len(result.semantic_only_cards),
            "retrieval_corroborated": result.retrieval_corroborated,
            "citations": list(result.citations),
            "semantic_citations": [
                card.source.source_id
                for card in result.cards
                if result.card_channels.get(card.card_id) == "semantic"
            ],
        }
        for result in summary.results
    }


def main() -> int:
    """Run both arms and write the comparison."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default="2026-08-17-msi-high-discovery-012")
    parser.add_argument("--corpus-release", default="2026-08-17-2")
    parser.add_argument("--data-root", default=str(REPO_ROOT / "data"))
    parser.add_argument("--runs-root", default=str(REPO_ROOT / "runs"))
    parser.add_argument("--offline", action="store_true", help="Skip the live Europe PMC arm.")
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    data_root = Path(args.data_root)
    runs_root = Path(args.runs_root)
    lexical_config = REPO_ROOT / "studies" / "literature-novelty-v1.yaml"
    semantic_config = REPO_ROOT / "studies" / "literature-novelty-v2-semantic.yaml"

    print("=== ARM A: lexical only (scope v3) ===", flush=True)
    client_a = None if args.offline else EuropePmcClient()
    arm_a = run_literature_check(
        args.run_id,
        data_root=data_root,
        runs_root=runs_root,
        config_path=lexical_config,
        client=client_a,
    )
    print(f"arm A run {arm_a.run_id}: {arm_a.outcomes}", flush=True)

    print("=== ARM B: lexical + semantic (scope v4) ===", flush=True)
    store = LiteratureStore(data_root, corpus_release=args.corpus_release)
    sources = store.read_sources()
    check_config = load_novelty_config(semantic_config)
    assert check_config.semantic is not None
    print(f"loading {QWEN3_EMBEDDING_8B.model_id} ...", flush=True)
    embedder = SentenceTransformerEmbedder(QWEN3_EMBEDDING_8B, device="cuda", batch_size=8)
    embedder._model.max_seq_length = 2048

    with DuckDBStore(data_root / "lantern.duckdb") as duck:
        channel = SemanticChannel(
            store=store,
            duck=duck,
            embedder=embedder,
            sources=sources,
            config=SemanticChannelConfig.from_spec(check_config.semantic),
        )
        client_b = None if args.offline else EuropePmcClient()
        arm_b = run_literature_check(
            args.run_id,
            data_root=data_root,
            runs_root=runs_root,
            config_path=semantic_config,
            client=client_b,
            semantic=channel,
        )
    print(f"arm B run {arm_b.run_id}: {arm_b.outcomes}", flush=True)

    view_a = summarise(arm_a)
    view_b = summarise(arm_b)
    changed = {
        symbol: {"before": view_a[symbol]["outcome"], "after": view_b[symbol]["outcome"]}
        for symbol in view_a
        if view_a[symbol]["outcome"] != view_b[symbol]["outcome"]
    }
    baseline_negatives = [
        symbol for symbol, view in view_a.items() if view["outcome"] == "NOVELTY-CHECKED-NEGATIVE"
    ]
    new_inconclusive = [
        symbol
        for symbol in baseline_negatives
        if view_b[symbol]["outcome"] == "NOVELTY-CHECK-FAILED"
    ]
    upgraded = [
        symbol
        for symbol in baseline_negatives
        if view_b[symbol]["outcome"] in {"KNOWN-LITERATURE", "KNOWN-BASELINE"}
    ]

    payload = {
        "checked_run_id": args.run_id,
        "corpus_release": args.corpus_release,
        "live_arm": not args.offline,
        "arm_a": {
            "run_id": arm_a.run_id,
            "config": str(lexical_config),
            "scope": "v3-lexical-europepmc",
            "outcomes": arm_a.outcomes,
            "per_candidate": view_a,
        },
        "arm_b": {
            "run_id": arm_b.run_id,
            "config": str(semantic_config),
            "scope": "v4-lexical-plus-semantic-qwen3-8b",
            "outcomes": arm_b.outcomes,
            "per_candidate": view_b,
        },
        "outcomes_changed": changed,
        "baseline_negative_candidates": sorted(baseline_negatives),
        "negatives_that_became_inconclusive": sorted(new_inconclusive),
        "negatives_that_gained_literature": sorted(upgraded),
        "g4_new_inconclusive": len(new_inconclusive),
        "note": (
            "Both arms ran back to back against the same snapshot and the same live "
            "index, so the only difference between them is the dense channel. An "
            "unchanged outcome STRENGTHENS the recorded negative: a second, "
            "independent recall instrument searched the same corpus and also "
            "returned nothing for that candidate."
        ),
    }
    out = Path(args.out) if args.out else REPO_ROOT / "data" / "results" / "ml6_recheck.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    headline = {k: payload[k] for k in ("outcomes_changed", "g4_new_inconclusive")}
    print(json.dumps(headline, indent=2))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
