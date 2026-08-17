"""Parquet read/write helpers.

Only :mod:`lantern.storage` touches pyarrow APIs directly. The writers keep
pyarrow's pandas schema metadata so DataFrames round-trip with their original
dtypes, and support attaching custom key-value metadata (e.g. provenance
labels) to the file schema.
"""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

_PANDAS_METADATA_KEY = b"pandas"


def write_parquet(df: pd.DataFrame, path: Path, *, metadata: dict[str, str] | None = None) -> None:
    """Write ``df`` to ``path`` as Parquet, preserving the pandas schema.

    Parent directories are created if missing. Optional ``metadata`` key-value
    pairs are merged into the file's schema metadata (readable back via
    :func:`read_parquet_metadata`); the internal pandas schema entry is kept so
    :func:`read_parquet` restores the original dtypes.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pandas(df)
    if metadata:
        merged = dict(table.schema.metadata or {})
        for key, value in metadata.items():
            merged[key.encode("utf-8")] = value.encode("utf-8")
        table = table.replace_schema_metadata(merged)
    pq.write_table(table, path)


def read_parquet(path: Path) -> pd.DataFrame:
    """Read a Parquet file into a DataFrame, restoring pandas dtypes."""
    return cast(pd.DataFrame, pq.read_table(path).to_pandas())


def read_parquet_metadata(path: Path) -> dict[str, str]:
    """Return the custom key-value metadata stored by :func:`write_parquet`.

    The internal pyarrow pandas schema entry is excluded. Returns an empty
    dict when the file carries no custom metadata.
    """
    schema = pq.read_schema(path)
    raw = schema.metadata or {}
    return {
        key.decode("utf-8"): value.decode("utf-8")
        for key, value in raw.items()
        if key != _PANDAS_METADATA_KEY
    }
