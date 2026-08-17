"""Storage layer: Parquet I/O, DuckDB querying, and checksummed artifacts.

Only this package touches duckdb/pyarrow APIs directly; the rest of LANTERN
goes through these helpers so storage details stay in one place.
"""

from lantern.storage.artifacts import (
    ArtifactError,
    ArtifactIntegrityError,
    ArtifactNotFoundError,
    ArtifactRecord,
    ArtifactStore,
)
from lantern.storage.duckdb import DuckDBStore, connect
from lantern.storage.parquet import read_parquet, read_parquet_metadata, write_parquet

__all__ = [
    "ArtifactError",
    "ArtifactIntegrityError",
    "ArtifactNotFoundError",
    "ArtifactRecord",
    "ArtifactStore",
    "DuckDBStore",
    "connect",
    "read_parquet",
    "read_parquet_metadata",
    "write_parquet",
]
