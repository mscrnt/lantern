# ADR-0007: Testing, linting, and typing

- **Status:** Accepted
- **Date:** 2026-08-16

## Context

LANTERN's credibility rests on correctness: statistical functions, provenance
chains, and data transformations must be verifiably right, and tests must run
in seconds on a laptop-class machine without downloading gigabytes of research
data, without network access, and without a GPU. The project is single-user
with no hosted CI at this stage, so quality gates must be trivially runnable
locally.

## Decision

- **pytest** for all tests, flat under `tests/` as `test_<area>.py`
  (e.g. `test_config.py`, `test_provenance.py`, `test_statistics.py`).
  - No network, no GPU, no large downloads — ever. Fixture data is tiny and
    generated deterministically by `lantern.datasets.synthetic` (seeded), and
    always carries the label
    `SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE`.
  - Statistical functions are tested against known outputs (hand-computed or
    scipy-reference values), not merely for "runs without error".
  - Test layers per CLAUDE.md: unit, data transformation, statistical sanity,
    provenance round-trip; adapter integration tests run against local
    fixture files, never live APIs.
  - `pytest-cov` available via `make cov`; coverage is a diagnostic, not a
    gate.
- **ruff** for both linting and formatting (replaces flake8 + isort + black
  with one tool). Configured in `pyproject.toml`; notable rule sets include
  `I` (import order), `B` (bugbear), `UP` (modernization), and `PTH`
  (enforce pathlib — a project rule).
- **mypy** in strict mode over `src/lantern` only (tests are lint-checked but
  not strictly typed), with the pydantic plugin and
  `ignore_missing_imports` overrides for untyped scientific libraries
  (scipy, matplotlib, pyarrow). `pandas-stubs` and `types-PyYAML` supply
  third-party stubs.
- **No CI service for now.** Quality gates are Makefile targets, runnable
  identically by humans and coding agents:

  ```make
  setup      # uv sync --all-groups (creates/updates .venv from uv.lock)
  test       # uv run pytest
  cov        # uv run pytest --cov=lantern --cov-report=term-missing
  lint       # uv run ruff check src tests && uv run ruff format --check src tests
  format     # uv run ruff format src tests && uv run ruff check --fix src tests
  typecheck  # uv run mypy src/lantern
  qa         # lint + typecheck + test (the pre-commit bar)
  demo       # uv run lantern demo
  doctor     # uv run lantern doctor
  ```

  `make qa` must pass before any commit.

## Alternatives Considered

- **flake8 + black + isort**: three tools, three configs, slower; ruff
  implements the union in one pass.
- **pyright instead of mypy**: excellent checker, but a Node runtime
  dependency; mypy integrates with the pydantic plugin and the chosen stub
  packages, and one checker is enough.
- **GitHub Actions CI now**: the repo is local-first and single-user; a CI
  pipeline would duplicate the Makefile without adding assurance. Revisit
  when the project gains a remote with collaborators.
- **unittest**: no fixtures/parametrize ergonomics; pytest is the ecosystem
  standard.
- **Committed binary fixture datasets**: opaque in review and prone to rot;
  generated-on-the-fly seeded synthetic data is self-documenting and
  deterministic.

## Consequences

- The full quality gate runs locally in seconds; there is no "works on CI"
  split-brain.
- Strict mypy on `src/lantern` forces full type hints on public APIs from day
  one — slightly slower to write, much safer to refactor.
- No CI means discipline is procedural (`make qa` before commit) rather
  than enforced; an agent or human can forget. Acceptable at current team
  size; an ADR update will introduce CI when collaboration starts.
- Because tests must never touch the network, future dataset adapters need
  recorded/fixture responses from day one — a design pressure that keeps
  adapters testable and their transformations pure.
