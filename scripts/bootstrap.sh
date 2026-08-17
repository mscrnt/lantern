#!/usr/bin/env bash
# Bootstrap the LANTERN development environment.
#
# Creates/updates the project-local .venv from uv.lock (all dependency
# groups), then runs the environment doctor. Idempotent; safe to re-run.
# Requires: uv (https://docs.astral.sh/uv/). No system-wide installs.

set -euo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"

if ! command -v uv >/dev/null 2>&1; then
    echo "error: 'uv' not found on PATH." >&2
    echo "Install it first: https://docs.astral.sh/uv/getting-started/installation/" >&2
    exit 1
fi

cd "$repo_root"

echo "==> uv sync --all-groups"
uv sync --all-groups

echo "==> uv run lantern doctor"
uv run lantern doctor

echo
echo "Bootstrap complete. Next steps:"
echo "  uv run lantern --help"
echo "  uv run lantern demo    # end-to-end synthetic demo (SYNTHETIC TEST DATA)"
