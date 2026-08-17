# ADR 0005: Run Directory Architecture

**Status:** Accepted
**Date:** 2026-08-16

## Context

CLAUDE.md requires that every analysis execution receive a run ID, that each
run own a self-contained directory of configuration, logs, intermediates,
results, figures, and report, and that "the original configuration must
remain immutable after execution." Reproducibility is the project's core
value: given a run directory, anyone must be able to see exactly what was
asked (config), what happened (logs, metadata), what was produced (results,
figures, report), and where every number came from (provenance).

Intermediate results must be persisted per stage so a failed later stage
never forces recomputing the whole pipeline. The solution must be plain
files on the local filesystem — no tracking server, no cloud service.

## Decision

Runs live under `runs/` at the repository root, one directory per run:

```text
runs/<run-id>/
├── config.yaml        # exact input configuration; write-once, then chmod 0o444
├── metadata.json      # execution environment + status (mutable via API only)
├── provenance.json    # ProvenanceChain for the run (ADR 0004)
├── logs/              # per-run log files
├── intermediate/      # per-stage intermediate artifacts (Parquet/JSON)
├── results/           # final tabular/structured outputs
├── figures/           # generated plots
└── report.md          # human-readable run report
```

**Run ID format:** `YYYY-MM-DD-<slug>-NNN`, e.g. `2026-08-16-kras-g12d-001`.
The slug is a short lowercase hyphenated description supplied by the caller;
`NNN` is a zero-padded per-day sequence computed by scanning existing run
directories that share the same date prefix and taking the maximum sequence
plus one. Run IDs are unique, sortable, and human-readable.

**Config immutability:** `config.yaml` is written exactly once at run
creation, its file mode is set to read-only (`0o444`), and its SHA-256 is
recorded in `metadata.json` as `config_sha256`. The run API exposes no way
to rewrite it; any attempt raises an error, and loading a run re-verifies
the recorded hash so out-of-band tampering is detected.

**metadata.json** records the execution environment: run id, creation time,
app/Python versions, git commit (nullable when unavailable), hostname,
platform, random seed, command-line argv, config hash, run status
(`created` / `running` / `completed` / `failed`), and the dataset releases
used (`dataset_versions`). Status transitions and dataset versions are
updated through the run API; identity fields are frozen.

A `RunManager` (in `src/lantern/runs/`) is the single entry point:
`create_run(slug, config, seed)`, `load_run(run_id)`, `list_runs()`. It
returns `Run` objects exposing the directory paths and metadata helpers.
Exact signatures are pinned in the implementation contract and enforced by
tests.

## Alternatives Considered

### MLflow tracking

Mature experiment tracking with UI and artifact store. Rejected: requires a
tracking server or SQLite backend with an MLflow-private schema, centers on
metric logging rather than immutable config + provenance chains, and makes
run inspection depend on MLflow tooling. Plain directories are inspectable
with `ls` and `cat` forever.

### Weights & Biases (wandb)

Cloud-hosted experiment tracking. Rejected outright: LANTERN is local-first
and must not depend on an external service for its record of what was
computed; research runs should not leave the machine by default.

### Timestamped flat files

Dumping outputs as `results-2026-08-16T21-33-02.parquet` in a shared
directory. Rejected: no grouping of config/logs/results per execution, no
place for a provenance chain or report, immutability unenforceable, and
name collisions or ambiguity as soon as two analyses run the same day.

## Consequences

* Positive: a run directory is a complete, portable, self-describing record;
  reproducing a run means reading one `config.yaml` with a recorded seed.
* Positive: per-stage `intermediate/` outputs let failed pipelines resume
  without recomputation, satisfying the pipeline checkpointing requirement.
* Positive: no services to operate; `rsync`/backup of `runs/` preserves the
  full research record.
* Negative: no built-in web UI or cross-run metric comparison; comparisons
  are done by reading run directories (a DuckDB index over `runs/` can be
  added later without changing the layout).
* Negative: `chmod 0o444` is advisory on POSIX (owners can still chmod
  back) and weaker on some Windows filesystems; the recorded `config_sha256`
  plus load-time verification is the real integrity check, and both
  mechanisms are used together.
* The per-day sequence requires listing `runs/` at creation time; with a
  local single-user workflow this race window is acceptable.
