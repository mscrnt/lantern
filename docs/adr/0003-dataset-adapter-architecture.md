# ADR 0003: Dataset Adapter Architecture

**Status:** Accepted
**Date:** 2026-08-16

## Context

LANTERN must integrate several heterogeneous public data sources — DepMap
(CRISPR dependency, cell-line metadata, mutations, expression), NCI GDC/TCGA
(tumor genomics), PubChem (compounds, targets, bioassays), and PubMed /
Europe PMC (literature). Each source has different access mechanisms (bulk
file downloads, REST APIs, paginated queries), different release/versioning
schemes, and different native formats (CSV, TSV, JSON, XML).

The project philosophy (CLAUDE.md) requires:

* adapters rather than tight coupling to any one dataset;
* preserved raw data;
* a provenance record for every import;
* reproducible, deterministic transformations;
* testability without downloading gigabytes of real data.

We also need a purely synthetic data source so the run/provenance/analysis
infrastructure can be exercised end-to-end before any real biological data is
downloaded. Synthetic data must be impossible to mistake for evidence.

## Decision

Every data source is wrapped in an adapter implementing a single abstract
base class, `DatasetAdapter`, defined in `src/lantern/datasets/base.py`.

Core contract (full field-level detail lives in the implementation contract
and will be enforced by tests):

* `name` — stable lowercase registry key (`"depmap"`, `"gdc"`, `"pubchem"`,
  `"literature"`, `"synthetic"`).
* `metadata()` — returns an `AdapterMetadata` describing the source (source
  name, homepage URL, description, optional citation hint). A citation hint
  is `None` until a real, verified citation is recorded; it is **never
  fabricated**.
* `available_datasets()` — enumerates the datasets the adapter knows how to
  handle, as `DatasetInfo` records.
* `download(dataset_id, dest)` — fetches raw source files. Raw downloads
  **always** land under `data/raw/<source>/<release>/`, are never modified
  after download, and are checksummed (SHA-256). Adapters that are not yet
  implemented raise `NotImplementedError` with a message stating that the
  integration is a documented stub and pointing to this ADR.
* `import_data(...)` — transforms previously downloaded raw files into
  normalized Parquet tables under `data/processed/<source>/<release>/` and
  returns an `ImportResult` containing the output paths **and** a
  `ProvenanceRecord` (see ADR 0004). An import without a provenance record
  is invalid by construction.
* `version()` — returns the pinned source release string, or `None` while no
  real release has been pinned. Adapters never invent version strings for
  real sources.
* `provenance()` — returns the `ProvenanceRecord` describing the pinned
  source dataset, or `None` when nothing is pinned.

Adapters are registered in a simple module-level dictionary in
`src/lantern/datasets/registry.py`, keyed by adapter name, with
`register_adapter()`, `get_adapter(name, data_root)` (where `data_root` is
the repo `data/` directory), and `list_adapters()` functions.
Registration happens via explicit import (no entry points, no scanning).

Directory conventions:

```text
data/raw/<source>/<release>/        # immutable raw files, as downloaded
data/processed/<source>/<release>/  # normalized Parquet outputs of import_data
```

The first concrete adapter is `synthetic` (in
`src/lantern/datasets/synthetic/`), which generates a small deterministic
dataset from a seed. Every synthetic table and file carries the literal
label `SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE`, and its designed
effect exists **by construction** — it validates infrastructure only and
supports no biological conclusion. DepMap, GDC, PubChem, and literature
adapters begin life as documented stubs whose `download()` raises
`NotImplementedError`.

## Alternatives Considered

### Per-source ad-hoc scripts

One standalone script per source (e.g. `scripts/download_depmap.py`).
Rejected: scripts drift apart in behavior, each reinvents checksumming,
directory layout, and provenance, and none of it is uniformly testable or
discoverable from the CLI (`lantern datasets list` needs a registry). This
is precisely the tight coupling CLAUDE.md forbids.

### Heavyweight plugin frameworks (pluggy, stevedore, setuptools entry points)

These provide dynamic discovery, hook ordering, and third-party extension
loading. Rejected for now: LANTERN has a small, known, in-repo set of
sources; dynamic plugin loading adds indirection, complicates debugging and
reproducibility (which code ran depends on the installed environment), and
buys nothing over an explicit dict. If external adapter packages ever become
a real need, this decision can be revisited in a new ADR.

## Consequences

* Positive: every source gains checksums, raw-data preservation, release
  pinning, Parquet normalization, and provenance emission for free by
  implementing one interface; the CLI and tests can treat all sources
  uniformly; the synthetic adapter lets the full pipeline run offline.
* Positive: unimplemented adapters are visible, documented stubs rather than
  missing features — `lantern datasets list` can honestly report status.
* Negative: adapters for API-driven sources (GDC, PubChem, literature) must
  map query-based retrieval onto a file-download-shaped interface; the
  `download()` step for those will materialize API responses as files under
  `data/raw/` so the same immutability and checksum rules apply.
* Negative: adding a source requires writing a class and registering it —
  slightly more ceremony than a one-off script, accepted deliberately.
* The registry is process-local and explicit; there is no runtime plugin
  discovery. Third-party extensibility is out of scope until needed.
