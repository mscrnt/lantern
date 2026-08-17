"""Thin DuckDB wrapper: connections, SQL queries, and Parquet-backed views.

Only :mod:`lantern.storage` touches the duckdb API directly. The wrapper is
deliberately minimal — SQL in, :class:`pandas.DataFrame` out — with no ORM
and no global state.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

import duckdb
import pandas as pd

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from types import TracebackType

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def connect(db_path: Path | None = None) -> duckdb.DuckDBPyConnection:
    """Open a DuckDB connection to ``db_path``, or in-memory when ``None``.

    Parent directories of ``db_path`` are created if missing.
    """
    if db_path is None:
        return duckdb.connect()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(db_path))


class DuckDBStore:
    """Context-managed DuckDB database handle for metadata and querying.

    Wraps a single connection opened by :func:`connect`. Closing the store
    (or leaving its ``with`` block) closes the connection; further use raises
    ``RuntimeError``.
    """

    def __init__(self, db_path: Path | None = None) -> None:
        """Open a persistent database at ``db_path``, or in-memory when ``None``."""
        self._db_path = db_path
        self._connection: duckdb.DuckDBPyConnection | None = connect(db_path)

    @property
    def db_path(self) -> Path | None:
        """Database file path, or ``None`` for an in-memory database."""
        return self._db_path

    @property
    def connection(self) -> duckdb.DuckDBPyConnection:
        """The underlying DuckDB connection; raises ``RuntimeError`` if closed."""
        if self._connection is None:
            raise RuntimeError("DuckDBStore is closed")
        return self._connection

    def execute(
        self, sql: str, parameters: Sequence[Any] | Mapping[str, Any] | None = None
    ) -> None:
        """Execute ``sql`` for its side effects (DDL/DML), discarding any result."""
        self.connection.execute(sql, parameters)

    def query(
        self, sql: str, parameters: Sequence[Any] | Mapping[str, Any] | None = None
    ) -> pd.DataFrame:
        """Run ``sql`` (with optional ``?`` or ``$name`` parameters) as a DataFrame."""
        return self.connection.execute(sql, parameters).df()

    def register_parquet(self, name: str, path: Path) -> None:
        """Create or replace SQL view ``name`` over the Parquet file at ``path``.

        ``name`` must be a plain SQL identifier (letters, digits, underscores,
        not starting with a digit); anything else raises ``ValueError``. A
        missing file raises ``FileNotFoundError``.
        """
        if not _IDENTIFIER_RE.fullmatch(name):
            raise ValueError(f"invalid view name {name!r}: must match {_IDENTIFIER_RE.pattern}")
        if not path.is_file():
            raise FileNotFoundError(f"Parquet file not found: {path}")
        escaped = str(path.resolve()).replace("'", "''")
        self.connection.execute(
            f"CREATE OR REPLACE VIEW {name} AS SELECT * FROM read_parquet('{escaped}')"
        )

    def close(self) -> None:
        """Close the connection; idempotent."""
        if self._connection is not None:
            self._connection.close()
            self._connection = None

    def __enter__(self) -> DuckDBStore:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
