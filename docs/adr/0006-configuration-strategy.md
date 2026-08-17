# ADR-0006: Configuration strategy

- **Status:** Accepted
- **Date:** 2026-08-16

## Context

CLAUDE.md draws a hard line: research parameters belong in version-controlled
YAML/TOML files; environment variables are only for API keys, credentials,
machine-specific paths, and secrets. Configuration must be explicit,
reproducible, and frozen per run. The obvious library choice would be
`pydantic-settings`, which merges env vars, dotenv files, and other sources
into one model — but that merging is exactly what blurs the line between
reproducible research parameters and machine-local state.

## Decision

A **pydantic-settings-free** approach using plain pydantic v2:

- **`LanternSettings`** (`lantern/config/settings.py`) is a frozen
  `pydantic.BaseModel` describing the machine/environment only: project root,
  data directories, runs directory, default random seed, log level. It
  contains no research parameters.
- **Loading order** (later wins), implemented in
  `load_settings(config_file: Path | None = None)`:
  1. built-in defaults (paths derived from the project root);
  2. optional YAML settings file (`lantern.yaml` at the project root, or an
     explicit path);
  3. environment variable overrides — **paths only** (`LANTERN_PROJECT_ROOT`,
     `LANTERN_DATA_DIR`, `LANTERN_RUNS_DIR`), for machine-specific relocation.
- **Secrets never enter `LanternSettings`.** API keys and credentials are
  read on demand from the environment via a small `get_secret(name)` helper.
  A tiny dependency-free loader reads an uncommitted `.env` (KEY=VALUE lines)
  into `os.environ` without overwriting variables already set. `.env.example`
  documents every recognized variable; `.env` is gitignored.
- **Research parameters** (cohort criteria, statistical thresholds, dataset
  releases, seeds for a specific analysis) live in separate YAML files
  validated by their own pydantic models owned by the relevant analysis
  package, and are frozen into `runs/<run-id>/config.yaml` at run creation.
  They are never sourced from environment variables.

## Alternatives Considered

- **pydantic-settings**: convenient, but its automatic env-var binding on
  every field invites configuring research parameters through the
  environment, which would make runs irreproducible from their config files
  alone. Also one more dependency for behavior that is ~40 lines of explicit
  code.
- **python-dotenv**: solid `.env` loader, but the needed subset (parse
  KEY=VALUE, skip comments, do not override existing env) is trivial;
  avoiding it keeps the dependency set minimal (ADR-0001).
- **Everything in env vars (12-factor style)**: appropriate for deployed
  services, wrong for research reproducibility — invisible state that never
  lands in a run directory.
- **Single merged config file for settings + research parameters**: couples
  machine layout to science; copying a colleague's analysis config would drag
  their disk paths along.

## Consequences

- A run is reproducible from `runs/<run-id>/config.yaml` alone on any machine
  whose `.env`/settings point at the same datasets — machine state and
  research parameters cannot contaminate each other by construction.
- Explicit loading code (defaults → YAML → path env overrides) is a few dozen
  lines that must be maintained and tested (`tests/test_config.py`), instead
  of delegated to a framework.
- New secrets require touching `.env.example` and the docs — deliberate
  friction that keeps the recognized-variable list documented.
- `LanternSettings` being frozen means components receive settings by
  argument passing, not by mutating a global — slightly more plumbing, much
  easier testing.
