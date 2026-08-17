"""Run the real Europe PMC literature-corpus ingest (M-L2).

The one sanctioned network activity of the literature workflow: fetches the
pre-registered CORE and DRUG-baseline query families with verbatim raw-payload
custody, then imports each snapshot to a SourceRecord Parquet.

Usage (from the repo root, inside the project venv):

    python scripts/ingest_literature_corpus.py [--family core] [--family drug-baseline]

Politely rate-limited (single-threaded, <=2.5 req/s, jittered backoff); the
CORE run performs on the order of 2,000 requests (mostly OA full-text probes)
and takes tens of minutes. Run it in a tmux session.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from lantern.config.settings import load_settings  # noqa: E402
from lantern.datasets.literature import LiteratureAdapter  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--family",
        action="append",
        choices=["core", "drug-baseline"],
        help="family to ingest (repeatable; default: both)",
    )
    parser.add_argument(
        "--skip-download",
        action="store_true",
        help="import the latest existing snapshot without fetching",
    )
    args = parser.parse_args()
    families = args.family or ["core", "drug-baseline"]

    settings = load_settings()
    adapter = LiteratureAdapter(settings.data_dir)
    summary: dict[str, dict[str, object]] = {}
    for family in families:
        dataset_id = f"europepmc-{family}"
        started = time.monotonic()
        if not args.skip_download:
            print(f"[{family}] downloading (this is the real, rate-limited ingest) ...")
            raw_dir = adapter.download(dataset_id)
            print(f"[{family}] raw snapshot complete: {raw_dir}")
        result = adapter.import_data(dataset_id)
        elapsed = time.monotonic() - started
        summary[family] = {
            "records": result.details["records"],
            "duplicates": result.details["duplicates"],
            "corpus_release": result.details["corpus_release"],
            "parquet": str(result.output_paths[0]),
            "parquet_sha256": result.provenance.checksum_sha256,
            "elapsed_s": round(elapsed, 1),
        }
        print(f"[{family}] imported: {json.dumps(summary[family], indent=2)}")

    # Subsystem-level table: write every family through the M-L1 store's
    # public API (lantern.literature.LiteratureStore.write_sources).
    from lantern.datasets.literature.bridge import export_snapshots_to_store

    export = export_snapshots_to_store(adapter, [f"europepmc-{family}" for family in families])
    summary["store"] = {
        "corpus_release": export.corpus_release,
        "records_written": export.records_written,
        "rejections": list(export.rejections),
        "cross_family_overlap": len(export.cross_family_overlap),
        "sources_parquet": str(export.sources_parquet),
    }
    if export.rejections:
        print(f"STORE REJECTIONS ({len(export.rejections)}) — recorded, not dropped:")
        for source_id, error in export.rejections:
            print(f"  {source_id}: {error}")
    print("INGEST COMPLETE")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
