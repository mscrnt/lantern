"""Secret access and a minimal dependency-free ``.env`` loader (ADR-0006).

Secrets never enter ``LanternSettings``; they are read on demand from the
environment. ``.env`` is uncommitted; ``.env.example`` documents every
recognized variable.
"""

import os
from pathlib import Path


def load_dotenv(path: Path) -> None:
    """Load ``KEY=VALUE`` lines from *path* into ``os.environ``.

    Skips blank lines and ``#`` comment lines, strips optional matching
    single/double quotes around values, and never overwrites variables already
    set in the environment. A missing file is a no-op.
    """
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


def get_secret(name: str, *, required: bool = False) -> str | None:
    """Read secret *name* from the environment.

    Returns ``None`` when unset, unless *required* is true, in which case a
    ``LookupError`` is raised.
    """
    value = os.environ.get(name)
    if value is None and required:
        raise LookupError(f"Required secret {name!r} is not set in the environment")
    return value
