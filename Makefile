# LANTERN developer targets (ADR-0007). `make qa` must pass before any commit.
# Everything runs inside the project-local .venv via `uv run` — no system installs.

.PHONY: setup test cov lint format typecheck qa demo doctor

setup:
	uv sync --all-groups

test:
	uv run pytest

cov:
	uv run pytest --cov=lantern --cov-report=term-missing

lint:
	uv run ruff check src tests
	uv run ruff format --check src tests

format:
	uv run ruff format src tests
	uv run ruff check --fix src tests

typecheck:
	uv run mypy src/lantern

qa: lint typecheck test

demo:
	uv run lantern demo

doctor:
	uv run lantern doctor
