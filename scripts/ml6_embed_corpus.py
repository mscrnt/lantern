#!/usr/bin/env python
"""Build the M-L6 dense index for one literature corpus release (GPU, local).

Runs the pinned Qwen3-Embedding-8B over every stored title+abstract and persists
the vectors through the existing store API, which pins model id, revision and
dimension into the Parquet file's metadata and refuses to mix indexes.

Long-running: launch it under tmux and poll the log. Nothing here touches the
network — the model snapshot must already be in the local Hugging Face cache at
the pinned revision, and the corpus must already be ingested.

Usage::

    .venv/bin/python scripts/ml6_embed_corpus.py --corpus-release 2026-08-17-2
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:  # pragma: no cover - script bootstrap
    sys.path.insert(0, str(REPO_ROOT / "src"))

from lantern.literature.embeddings import (  # noqa: E402
    QWEN3_EMBEDDING_8B,
    SentenceTransformerEmbedder,
    build_corpus_index,
)
from lantern.literature.store import LiteratureStore  # noqa: E402


def main() -> int:
    """Embed one corpus release and write the measured build report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus-release", required=True)
    parser.add_argument("--data-root", default=str(REPO_ROOT / "data"))
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--max-seq-length", type=int, default=2048)
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--out", default=None, help="Where to write the JSON build report.")
    args = parser.parse_args()

    store = LiteratureStore(Path(args.data_root), corpus_release=args.corpus_release)
    sources = store.read_sources()
    print(f"[{time.strftime('%H:%M:%S')}] corpus {args.corpus_release}: {len(sources)} sources")

    print(
        f"[{time.strftime('%H:%M:%S')}] loading {QWEN3_EMBEDDING_8B.model_id}@"
        f"{QWEN3_EMBEDDING_8B.revision[:12]} on {args.device} ...",
        flush=True,
    )
    embedder = SentenceTransformerEmbedder(
        QWEN3_EMBEDDING_8B, device=args.device, batch_size=args.batch_size
    )
    # Bound the sequence length explicitly: one stored abstract is ~10k tokens and
    # the truncation policy belongs in the record, not in a library default.
    embedder._model.max_seq_length = args.max_seq_length
    print(
        f"[{time.strftime('%H:%M:%S')}] loaded; conventions verified: "
        f"{json.dumps(embedder.observed_conventions)[:200]}",
        flush=True,
    )

    started = time.time()

    def progress(done: int, total: int) -> None:
        elapsed = time.time() - started
        rate = done / elapsed if elapsed else 0.0
        eta = (total - done) / rate if rate else 0.0
        print(
            f"[{time.strftime('%H:%M:%S')}] {done}/{total} chunks "
            f"({rate:.1f}/s, eta {eta / 60:.1f} min)",
            flush=True,
        )

    report = build_corpus_index(store, embedder, sources=sources, progress=progress)
    payload = report.as_dict()
    payload["max_seq_length"] = args.max_seq_length
    payload["index_metadata"] = store.embedding_index_metadata()
    payload["index_path"] = str(store.table_path("embeddings"))
    out = Path(args.out) if args.out else store.release_dir / "embedding_build_report.json"
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    print(f"[{time.strftime('%H:%M:%S')}] wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
