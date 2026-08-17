# ADR 0004: Provenance Model

**Status:** Accepted
**Date:** 2026-08-16

## Context

CLAUDE.md makes provenance a critical feature: every important conclusion
must be traceable back to its originating data, computation, paper, model,
or API response, and "a result without provenance should be considered
incomplete." Concretely, every dataset import must record source, dataset
name, release, URL/identifier, retrieval date, checksum, transformation
steps, filters, software versions, and parameters — and every derived
artifact must maintain a chain back to its sources, e.g.:

```text
hypothesis -> drug ranking -> dependency result -> DepMap release -> source files
```

We need a representation that is typed (so malformed records fail loudly),
serializable (so it lives inside run directories and survives the process),
simple enough to write and read by hand, and independent of any external
tracking service — LANTERN is local-first.

## Decision

Provenance is modeled as typed **pydantic** records, all of one class,
`ProvenanceRecord`, distinguished by a `kind` field with six values that
mirror the pipeline's evidence ladder:

```text
source_dataset -> imported_artifact -> transformation -> analysis -> result -> hypothesis
```

Each record carries: a unique `id`; `kind`; human-readable `name` and
`description`; source attribution (`source_name`, `source_url`,
`dataset_release`); a `retrieved_at` timestamp for anything fetched from
outside; a `checksum_sha256` for file-backed records; `input_ids` linking to
the records it was derived from; `parameters` (the exact knobs used);
`software` (mapping package name to version); and `created_at`. Optional
fields are `None`/empty when genuinely unknown — they are never guessed or
fabricated. Exact field names and types are pinned in the implementation
contract accompanying this ADR and enforced by tests.

Records are collected in a `ProvenanceChain` container that:

* appends records only if every `input_ids` entry references an id already
  present in the chain (dangling references are rejected at append time,
  which also guarantees the chain is acyclic);
* rejects duplicate ids;
* offers a whole-chain `validate()` for chains loaded from disk;
* serializes to / deserializes from JSON (`to_json` / `from_json`) with a
  `schema_version` field so the format can evolve;
* is written to `provenance.json` inside each run directory (ADR 0005).

Checksums are SHA-256 over file bytes. Timestamps are timezone-aware UTC,
serialized as ISO 8601. Software versions are recorded per package (e.g.
`{"lantern": "0.1.0", "pandas": "2.x.y"}`) at record-creation time.

## Alternatives Considered

### W3C PROV (PROV-O / PROV-JSON)

The standards-grade provenance ontology (Entity/Activity/Agent). Deferred,
not permanently rejected: PROV's generality costs significant modeling
ceremony (every step becomes multiple linked nodes) and none of our tools
consume PROV natively today. Our `kind` + `input_ids` chain is a strict
subset of PROV's derivation graph, so a mechanical export to PROV-JSON can
be added later without changing stored data. Revisit if interoperability
with external provenance consumers becomes a requirement.

### MLflow tracking

Brings a server/UI, experiment tracking, and artifact logging. Rejected:
it is infrastructure-heavy for a local-first project, its data model centers
on ML experiment metrics rather than dataset-to-hypothesis derivation
chains, and it would put our most critical guarantee behind a third-party
service's storage format. Runs and provenance must remain plain files that
survive without any daemon.

### Ad-hoc dicts / free-form JSON

Cheapest to start. Rejected: unvalidated dicts silently accept typos,
missing checksums, and dangling references — the exact failure modes a
provenance system exists to prevent. Typed pydantic models give validation,
defaults, and JSON serialization at essentially no extra cost.

## Consequences

* Positive: every artifact's lineage is a validated, self-contained JSON
  file; a broken chain fails at append time, not at paper-writing time.
* Positive: pydantic models double as documentation and as the JSON schema;
  tests can assert chain integrity with tiny fixtures, offline.
* Positive: a future PROV or graph-database export remains possible because
  the chain is already a DAG with typed nodes.
* Negative: developers must thread provenance records through every import,
  transformation, and analysis — this friction is deliberate; the adapter
  interface (ADR 0003) and run system (ADR 0005) build the records in at
  the API level so skipping provenance is harder than including it.
* Negative: a single flat record type means some fields are meaningless for
  some kinds (e.g. `retrieved_at` on an `analysis`); we accept nullable
  fields in exchange for one simple schema instead of six subclasses.
* JSON files per run do not support global cross-run queries; if that need
  materializes, chains can be additionally indexed into DuckDB without
  changing the on-disk source of truth.
