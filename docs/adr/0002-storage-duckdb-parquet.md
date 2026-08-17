# ADR-0002: Storage — Parquet + DuckDB + plain filesystem

- **Status:** Accepted
- **Date:** 2026-08-16

## Context

LANTERN stores three kinds of data on a single workstation (ext4,
738 GB free):

1. **Large tabular datasets** — e.g. DepMap CRISPR dependency matrices
   (~1,000+ cell lines × ~18,000 genes), mutation tables, expression data.
2. **Metadata and catalog information** — dataset registry, import
   provenance, queryable joins across processed tables.
3. **Raw artifacts and run outputs** — downloaded files exactly as retrieved,
   frozen run configs, provenance chains, reports, figures.

Requirements: reproducible, inspectable with standard tools, no server
processes, friendly to pandas/pyarrow, and fast enough for interactive
cohort queries. CLAUDE.md explicitly suggests Parquet + SQLite/DuckDB + JSON +
filesystem and forbids distributed infrastructure the data does not need.

## Decision

- **Parquet** (via pyarrow) for all processed/intermediate tabular data:
  columnar, compressed, typed, language-agnostic, zero-copy into pandas and
  DuckDB. Every Parquet write goes through `lantern.storage` helpers that can
  attach schema-level metadata (dataset, release, provenance ID).
- **DuckDB** for querying and metadata: a single file at
  `data/lantern.duckdb` holding the dataset registry, import records, and
  views over processed Parquet files. DuckDB queries Parquet in place
  (`read_parquet`), so bulk data is never duplicated into the database — the
  DuckDB file remains a rebuildable catalog, never the sole home of data.
- **Plain filesystem** for raw artifacts and run outputs: `data/raw/` is
  append-only and immutable per source/release with a `manifest.json`
  (URL, retrieval date, checksums); `runs/<run-id>/` holds frozen config,
  `provenance.json`, JSON-lines logs, intermediate Parquet, result tables,
  figures, and `report.md`. Structured documents (hypotheses, provenance,
  reports metadata) are JSON.
- Access boundary: only the `lantern.storage` package opens DuckDB
  connections or writes Parquet, keeping format policy in one place.

## Alternatives Considered

- **SQLite**: excellent single-file OLTP store, but row-oriented — analytical
  scans over gene × cell-line matrices are orders of magnitude slower than
  columnar execution, and it cannot query Parquet natively, forcing a full
  import of bulk data into the database.
- **PostgreSQL**: a server process to install, run, back up, and version —
  exactly the operational overhead a single-user local-first tool should
  avoid; no benefit at this scale.
- **Everything in CSV**: human-readable but untyped (silent dtype drift),
  uncompressed (10x+ larger), slow to parse repeatedly, and lossy for
  floating-point round-trips — a direct reproducibility hazard.

## Consequences

- Fast interactive analytics: DuckDB executes columnar SQL over Parquet at
  memory-bandwidth speeds on this hardware; the full DepMap matrices fit
  comfortably.
- Everything is inspectable: Parquet opens in pandas/DuckDB CLI, JSON and
  manifests in any editor; no proprietary formats.
- `data/processed/`, `data/cache/`, and `data/lantern.duckdb` are
  reproducible from `data/raw/` + code + config; deleting them is safe.
- Parquet files are not diff-able in Git — acceptable because no data is
  committed; provenance manifests carry the checksums instead.
- Single-writer DuckDB is fine for one workstation but would need revisiting
  for concurrent multi-user access (out of scope; would require a new ADR).
- Binary formats mean fixture data for tests must be generated
  programmatically (see `datasets/synthetic/`) rather than checked in as
  editable text — which also keeps fixtures deterministic.
