# LANTERN Architecture Overview

Status: Accepted (foundation phase). Date: 2026-08-16.

LANTERN is a local-first, single-workstation research platform. There are no
services, queues, or clusters: the deliverable of every analysis is a
reproducible **run directory** produced by a CLI invocation, backed by typed
Python modules under `src/lantern/`.

This document defines package boundaries, the data-flow narrative, the on-disk
storage layout, and the structural separation of evidence kinds. Decisions
referenced here are recorded in `docs/adr/`.

---

## 1. Design constraints

- **Local-first**: everything runs on one Linux/WSL2 workstation. GPU is
  optional; the core pipeline is CPU-only (see `docs/architecture/environment.md`).
- **Reproducibility over excitement**: every artifact is traceable to source
  data, code version, parameters, and seeds via the provenance system.
- **Staged pipeline with checkpoints**: each stage persists intermediate
  results; a failure downstream never forces recomputation upstream.
- **Adapters, not couplings**: external datasets (DepMap, GDC, PubChem,
  literature) are reached only through dataset adapters with a common
  interface.
- **Evidence separation is structural, not stylistic**: source data, imported
  artifacts, transformations, analyses, results, and hypotheses are separated
  in the data model, not merely in prose (Section 6).

---

## 2. Package map and responsibilities

All code lives in `src/lantern/` (src layout, ADR-0001). Every subpackage has
an `__init__.py`; packages not yet implemented exist as documented stubs whose
`__init__.py` docstring states their planned responsibility.

```text
src/lantern/
├── __init__.py          version, package docstring
├── logging_setup.py     stdlib logging configuration (Section 7)
├── cli/                 Typer application; thin — parses args, loads settings,
│                        calls library code, prints via rich. No business logic.
├── config/              LanternSettings (pydantic), YAML loading, .env handling
│                        (ADR-0006). No knowledge of analyses.
├── runs/                run IDs, run directory lifecycle, immutable run config
│                        (CLAUDE.md "Runs" contract).
├── provenance/          ProvenanceRecord / provenance chains, ProvenanceKind,
│                        checksum helpers. Every other package depends on
│                        this; it depends on nothing but config.
├── storage/             Parquet read/write helpers + DuckDB catalog access
│                        (ADR-0002). The only package that opens DuckDB
│                        connections or writes Parquet.
├── datasets/            base.py: DatasetAdapter abstract interface
│                        registry.py: name -> adapter registry
│   ├── depmap/          DepMap importer/queries (Milestone 2) — stub for now
│   ├── gdc/             GDC/TCGA adapter — stub
│   ├── pubchem/         PubChem adapter — stub
│   ├── literature/      PubMed / Europe PMC adapter — stub
│   └── synthetic/       deterministic synthetic fixture generator; all output
│                        carries the label
│                        "SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE"
├── analysis/
│   ├── dependency/      cohort-vs-cohort dependency comparison (the demo
│   │                    pipeline's compute stage lives here)
│   ├── genomics/        cohort selection from mutation/lineage criteria — stub
│   ├── statistics/      established statistical tests, effect sizes, FDR;
│   │                    pure functions, no I/O
│   └── validation/      cross-dataset evidence-layer checks — stub
├── compounds/           gene -> drug/compound mapping (Milestone 4) — stub
├── pathways/            gene -> pathway/protein mapping — stub
├── literature/          evidence-card extraction and claims model
│                        (Milestone 5) — stub; distinct from
│                        datasets/literature/, which only fetches records
├── models/              optional local ML models (embeddings, ranking) — stub;
│                        must remain optional (usable when GPU absent)
├── agents/              LLM-assisted workflows (triage, extraction,
│                        hypothesis drafting) — stub; output is always
│                        recorded as kind="hypothesis", never as evidence
├── reports/             Markdown report rendering from run results; groups
│                        content by evidence category
└── api/                 future local HTTP API — stub; nothing depends on it
```

Dependency direction (lower layers never import higher ones):

```text
config, logging_setup
      ^
provenance
      ^
storage, runs
      ^
datasets (base, registry, adapters)
      ^
analysis, compounds, pathways, literature, models, agents
      ^
reports
      ^
cli, api
```

Rules:

- `analysis/statistics/` contains pure, deterministic functions tested against
  known outputs; it never reads or writes files.
- `cli/` and `api/` contain no science: they wire settings, runs, and library
  calls together.
- Only `storage/` talks to DuckDB/Parquet directly; other packages pass
  DataFrames and paths through it so format decisions stay in one place.
- `agents/` and `models/` are optional: importing `lantern` and running the
  core pipeline must work with no LLM configured and no GPU present.

---

## 3. Data-flow narrative

The conceptual pipeline from CLAUDE.md maps onto packages as follows. Each
numbered stage writes its output under the active run's `intermediate/` or
`results/` directory and appends to the run's provenance chain before the next
stage starts, so a later failure never invalidates earlier work.

1. **Question** — a cancer subtype / biomarker (e.g. mutation) stated in a
   version-controlled YAML analysis config. `cli/` loads it; `runs/` creates
   `runs/<run-id>/` and freezes a copy of the config there.
2. **Genomic cohort selection** — `analysis/genomics/` (backed by
   `datasets/depmap/` or `datasets/gdc/` adapters via `storage/`) splits
   samples into biomarker-positive and comparison cohorts. Output: cohort
   tables (Parquet) + provenance records (kind: transformation, linked via
   `input_ids` to the imported source records).
3. **Dependency analysis** — `analysis/dependency/` compares gene dependency
   between cohorts using tests from `analysis/statistics/` (effect sizes,
   confidence intervals, multiple-testing correction — never p-value alone).
   Output: per-gene results table (kind: analysis).
4. **Candidate vulnerability genes** — filtered/ranked slice of stage 3 with
   explicit filter parameters recorded.
5. **Pathway / protein mapping** — `pathways/` (stub today).
6. **Known drug / compound search** — `compounds/` + `datasets/pubchem/`
   (stub today). Output: candidate compound table (observed database facts).
7. **Drug sensitivity evidence** — DepMap drug-response data via
   `datasets/depmap/` (later milestone).
8. **Literature evidence** — `datasets/literature/` fetches records;
   `literature/` extracts structured evidence cards preserving citations;
   `agents/` may triage but its output is labelled LLM-generated.
9. **Cross-dataset validation** — `analysis/validation/` records which
   evidence layers are present, absent, or contradictory. Negative evidence
   is stored, never dropped.
10. **Hypothesis ranking** — transparent evidence-criteria scoring (Milestone
    7); no arbitrary LLM confidence numbers.
11. **Research report** — `reports/` renders `runs/<run-id>/report.md` from
    stored results, with the provenance chain, the present/absent
    evidence-layer checklist, and LLM-generated content (if any) confined to
    its own labelled section.

**Foundation demo path (Milestone 1):** `datasets/synthetic/` generates a
labelled synthetic dependency matrix and cohort labels → `analysis/dependency/`
+ `analysis/statistics/` compare cohorts → `reports/` renders a report. This
exercises runs, provenance, storage, statistics, and reporting end-to-end with
zero downloads, and every artifact carries the literal label
`SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE`.

---

## 4. Storage layout

Storage engine decisions are ADR-0002 (Parquet + DuckDB + filesystem).

```text
data/
├── raw/<source>/<release>/        immutable downloads exactly as retrieved,
│                                  plus manifest.json (URL, date, checksums)
├── processed/<source>/<release>/  normalized Parquet derived from raw/
├── cache/                         re-derivable artifacts; safe to delete
├── results/                       curated cross-run exports (promoted results)
└── lantern.duckdb                 catalog database: dataset registry rows,
                                   import provenance, queryable views over
                                   processed Parquet
runs/
└── <run-id>/                      one directory per analysis execution
    ├── config.yaml                frozen copy of the input config (immutable
    │                              after run creation)
    ├── provenance.json            the run's complete provenance chain
    ├── logs/                      run log (JSON lines)
    ├── intermediate/              per-stage checkpoints (Parquet/JSON)
    ├── results/                   final tables (Parquet) + hypothesis JSON
    ├── figures/                   matplotlib output (PNG/SVG)
    └── report.md                  rendered research report
```

Principles:

- `data/raw/` is append-only; processing never mutates it.
- Everything under `data/processed/` and `data/cache/` is reproducible from
  `data/raw/` plus code plus config; the DuckDB file is a rebuildable catalog,
  never the only home of source data.
- Run IDs follow `YYYY-MM-DD-<slug>-NNN` (e.g. `2026-08-16-kras-g12d-001`).
- Nothing under `data/` or `runs/` is committed to Git except `.gitkeep`.

---

## 5. Runs, configuration, and provenance (cross-cutting)

- **Configuration** (ADR-0006): a typed, frozen pydantic `LanternSettings`
  holds machine/environment facts (project root, data dirs, runs dir, default
  seed). Research parameters live in separate version-controlled YAML files
  validated by their own pydantic models. Environment variables are used only
  for secrets and machine-specific path overrides, supplied via an uncommitted
  `.env` (template: `.env.example`).
- **Runs**: `runs/` package owns run-ID allocation, directory creation, and
  config freezing. A run's `config.yaml` is written once at creation and never
  modified.
- **Provenance**: `provenance/` defines `ProvenanceRecord` (a mandatory
  `kind`, source, dataset release, retrieval identifiers, checksums,
  parameters, software versions, seeds, timestamps, and parent records via
  `input_ids`).
  Every dataset import and every pipeline stage appends records; the chain is
  serialized to `runs/<run-id>/provenance.json`. A result without provenance
  is treated as incomplete.

---

## 6. Evidence-kind separation

CLAUDE.md requires separating observed evidence, computed results, statistical
inference, literature interpretation, and LLM hypotheses. LANTERN enforces
this **structurally** (ADR-0004):

1. Every `ProvenanceRecord` carries a mandatory `kind` field typed as
   `lantern.provenance.ProvenanceKind` — one of `source_dataset`,
   `imported_artifact`, `transformation`, `analysis`, `result`,
   `hypothesis` — mirroring the pipeline's evidence ladder.
2. `kind` has no default: constructing or deserializing a record without it
   fails validation, so no artifact enters a provenance chain uncategorized.
3. Package boundaries align with kinds: dataset adapters emit
   `source_dataset` and `imported_artifact` records; `analysis/` emits
   `transformation` and `analysis` records; ranked outputs are `result`
   records; `agents/` output is only ever `hypothesis` and is never
   presented as experimental evidence. `literature/` records carry citation
   fields preserved verbatim from their sources.
4. `reports/` never interleaves LLM-generated text with computed tables;
   LLM-hypothesis sections carry an explicit "not experimental evidence"
   banner.
5. Anything unverifiable is labelled `UNVERIFIED`; synthetic fixtures always
   carry `SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE` in both metadata and
   rendered output.
6. Tests assert that kind labels and chain structure survive round-trips
   through storage and reporting (provenance tests, Milestone 1).

---

## 7. Logging

Stdlib `logging` configured in `lantern/logging_setup.py` (no third-party
logging framework):

- `get_logger(name)` returns a child of the `"lantern"` root logger.
- Console handler: human-readable, via `rich`.
- Per-run file handler: JSON lines to `runs/<run-id>/logs/run.log.jsonl`,
  attached when a run starts and detached when it ends.
- Log records are diagnostics, never evidence: results live in the run's
  `results/` and `provenance.json`, not in log text.

---

## 8. Related documents

- `docs/architecture/environment.md` — verified workstation environment.
- `docs/adr/0001-python-environment-and-packaging.md` — uv, Python 3.12,
  src layout, hatchling, dependency policy.
- `docs/adr/0002-storage-duckdb-parquet.md` — storage engines.
- `docs/adr/0006-configuration-strategy.md` — settings model and env policy.
- `docs/adr/0007-testing-linting-typing.md` — pytest, ruff, mypy, Makefile.
