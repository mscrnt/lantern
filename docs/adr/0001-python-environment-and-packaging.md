# ADR-0001: Python environment and packaging

- **Status:** Accepted
- **Date:** 2026-08-16

## Context

LANTERN is a Python research platform developed on a single Linux/WSL2
workstation (Python 3.12.3 system default; uv 0.10.6 and Poetry 2.1.3 both
installed — see `docs/architecture/environment.md`). Reproducibility is a core
requirement: two checkouts of the same commit must resolve identical
dependency versions. The project needs an importable package (`lantern`), a
console script (`lantern`), locked dependencies, and no system-wide installs.

## Decision

- **Interpreter:** Python 3.12 (`requires-python = ">=3.12"`).
- **Tooling:** `uv` manages the environment and lockfile. The virtual
  environment lives at the project-local `.venv/`; all commands run through
  `uv run` (wrapped by Makefile targets, ADR-0007). Nothing is installed
  system-wide.
- **Lockfile:** `uv.lock` is committed. Dependency upgrades are deliberate
  (`uv lock --upgrade`) and reviewed like code.
- **Layout:** src layout — code in `src/lantern/`, tests flat in `tests/`.
  The package cannot be imported from the repo root by accident, so tests
  always exercise the installed (editable) package.
- **Build backend:** `hatchling`. Console script entry point:
  `lantern = "lantern.cli.main:app"`.
- **Runtime dependencies** (deliberately minimal):
  - `typer` — typed CLI framework (drives the `lantern` command).
  - `rich` — console rendering and the human-readable log handler.
  - `pydantic` (v2) — typed models for settings, provenance records, and
    hypothesis documents; validation at every serialization boundary.
  - `pyyaml` — YAML analysis configs and settings files.
  - `duckdb` — local analytical SQL over Parquet; metadata catalog (ADR-0002).
  - `pyarrow` — Parquet read/write.
  - `pandas` — tabular manipulation for dependency matrices and cohorts.
  - `scipy` — established statistical tests, effect-size support, FDR control
    (`scipy.stats`); no custom statistics heuristics.
  - `matplotlib` — run figures.

  `numpy` is intentionally not pinned directly: it arrives transitively via
  pandas/scipy/pyarrow and its version is governed by `uv.lock`; importing it
  directly is permitted.
- **Dev dependencies** (PEP 735 `[dependency-groups] dev`): `pytest`,
  `pytest-cov`, `ruff`, `mypy`, `pandas-stubs`, `types-PyYAML`.
- **Rejected for now** (revisit via new ADRs only when a milestone needs
  them): FastAPI/uvicorn (the `api/` package is a stub), workflow engines
  (Snakemake, Prefect, Airflow — the run system is plain directories),
  statsmodels (scipy covers current tests; add when regression modelling is
  needed), requests/httpx (no network code in the foundation phase), ML
  frameworks (GPU components are optional extras, added modularly later).

## Alternatives Considered

- **Poetry** (installed on this machine): mature, but slower resolution, a
  second lockfile format, and its own venv conventions; uv covers the same
  ground faster and doubles as the runner (`uv run`). No feature Poetry has
  that LANTERN needs is missing from uv.
- **pip + venv + requirements.txt**: no real lockfile semantics
  (hash-complete, cross-platform resolution) without bolting on pip-tools;
  more moving parts to keep reproducible by hand.
- **conda/mamba**: valuable when compiled scientific stacks need non-Python
  binaries; everything LANTERN needs ships as manylinux wheels, and conda
  environments are harder to lock and slower to create.
- **setuptools instead of hatchling**: works, but hatchling has cleaner src
  layout defaults and less legacy configuration surface; uv works with either.

## Consequences

- Reproducible environments: `uv sync` recreates `.venv/` exactly from
  `uv.lock` on any machine with uv installed.
- Contributors need uv (single static binary) — an acceptable prerequisite.
- The minimal dependency set keeps install time and supply-chain surface
  small, but means some future features (HTTP adapters, API server, ML
  models) require a dependency addition plus an ADR note before
  implementation.
- Because tests import the installed package, `uv sync` (editable install)
  must run before pytest — encoded in the Makefile so it is not forgotten.
