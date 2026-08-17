"""Explicit dataset adapter registry.

A plain module-level dict keyed by adapter name. Registration happens via
explicit import (``lantern/datasets/__init__.py`` imports each adapter
subpackage); there is no entry-point or scanning magic. See
``docs/adr/0003-dataset-adapter-architecture.md``.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from lantern.datasets.base import DatasetAdapter

if TYPE_CHECKING:
    from pathlib import Path

_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

_ADAPTERS: dict[str, type[DatasetAdapter]] = {}


def register_adapter[AdapterT: DatasetAdapter](cls: type[AdapterT]) -> type[AdapterT]:
    """Register an adapter class under its ``name``; usable as a decorator.

    Raises ``ValueError`` if ``name`` is missing/invalid or already registered.
    """
    name = getattr(cls, "name", None)
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        raise ValueError(
            f"adapter class {cls.__name__!r} needs a lowercase 'name' class attribute "
            f"matching {_NAME_RE.pattern!r}; got {name!r}"
        )
    if name in _ADAPTERS:
        raise ValueError(f"dataset adapter name already registered: {name!r}")
    _ADAPTERS[name] = cls
    return cls


def get_adapter(name: str, data_root: Path) -> DatasetAdapter:
    """Instantiate the adapter registered as ``name`` with the given data root.

    Raises ``KeyError`` listing the sorted available names when unknown.
    """
    try:
        cls = _ADAPTERS[name]
    except KeyError:
        available = ", ".join(sorted(_ADAPTERS))
        raise KeyError(f"unknown dataset adapter {name!r}; available: {available}") from None
    return cls(data_root)


def list_adapters() -> list[str]:
    """Return the sorted registered adapter names."""
    return sorted(_ADAPTERS)
