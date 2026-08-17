"""Tests for lantern.storage: Parquet round-trips, DuckDB wrapper, artifact store.

All fixture data here is SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from lantern.storage import (
    ArtifactError,
    ArtifactIntegrityError,
    ArtifactNotFoundError,
    ArtifactStore,
    DuckDBStore,
    connect,
    read_parquet,
    read_parquet_metadata,
    write_parquet,
)

SYNTHETIC_LABEL = "SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE"


def make_frame() -> pd.DataFrame:
    """Small mixed-dtype frame of synthetic values (not biological evidence)."""
    return pd.DataFrame(
        {
            "cell_line_id": ["SYNLINE-001", "SYNLINE-002", "SYNLINE-003", "SYNLINE-004"],
            "gene": ["SYNGENE01", "SYNGENE01", "SYNGENE02", "SYNGENE02"],
            "dependency_score": [-0.5, 0.1, 0.25, -0.75],
            "n_reads": pd.array([10, 20, 30, 40], dtype="int64"),
            "mutant": [True, False, True, False],
            "label": [SYNTHETIC_LABEL] * 4,
        }
    )


# --- Parquet ---------------------------------------------------------------


def test_parquet_round_trip_preserves_values_and_dtypes(tmp_path: Path) -> None:
    df = make_frame()
    path = tmp_path / "scores.parquet"
    write_parquet(df, path)
    out = read_parquet(path)
    pd.testing.assert_frame_equal(out, df)


def test_parquet_round_trip_categorical_and_datetime(tmp_path: Path) -> None:
    df = pd.DataFrame(
        {
            "lineage": pd.Categorical(["synth-a", "synth-b", "synth-a"]),
            "measured_at": pd.to_datetime(
                ["2026-08-16T00:00:00", "2026-08-16T01:00:00", "2026-08-16T02:00:00"],
                utc=True,
            ),
            "label": [SYNTHETIC_LABEL] * 3,
        }
    )
    path = tmp_path / "typed.parquet"
    write_parquet(df, path)
    out = read_parquet(path)
    pd.testing.assert_frame_equal(out, df)


def test_write_parquet_creates_parent_dirs(tmp_path: Path) -> None:
    path = tmp_path / "processed" / "synthetic" / "v1" / "scores.parquet"
    write_parquet(make_frame(), path)
    assert path.is_file()


def test_parquet_custom_metadata_round_trip(tmp_path: Path) -> None:
    df = make_frame()
    path = tmp_path / "labeled.parquet"
    meta = {"label": SYNTHETIC_LABEL, "seed": "42"}
    write_parquet(df, path, metadata=meta)
    assert read_parquet_metadata(path) == meta
    # custom metadata must not break dtype restoration
    pd.testing.assert_frame_equal(read_parquet(path), df)


def test_parquet_metadata_empty_when_absent(tmp_path: Path) -> None:
    path = tmp_path / "plain.parquet"
    write_parquet(make_frame(), path)
    assert read_parquet_metadata(path) == {}


# --- DuckDB ----------------------------------------------------------------


def test_connect_in_memory() -> None:
    conn = connect()
    try:
        assert conn.execute("SELECT 41 + 1").fetchone() == (42,)
    finally:
        conn.close()


def test_connect_creates_parent_dirs_and_persists(tmp_path: Path) -> None:
    db_path = tmp_path / "meta" / "lantern.duckdb"
    conn = connect(db_path)
    conn.execute("CREATE TABLE syn_items (id INTEGER, label VARCHAR)")
    conn.execute("INSERT INTO syn_items VALUES (1, ?)", [SYNTHETIC_LABEL])
    conn.close()
    assert db_path.is_file()

    reopened = connect(db_path)
    try:
        assert reopened.execute("SELECT count(*) FROM syn_items").fetchone() == (1,)
    finally:
        reopened.close()


def test_duckdb_store_queries_registered_parquet_view(tmp_path: Path) -> None:
    df = make_frame()
    path = tmp_path / "scores.parquet"
    write_parquet(df, path)

    with DuckDBStore() as store:
        store.register_parquet("dependency", path)

        count = store.query("SELECT count(*) AS n FROM dependency")
        assert count.loc[0, "n"] == len(df)

        agg = store.query(
            "SELECT gene, avg(dependency_score) AS mean_score "
            "FROM dependency GROUP BY gene ORDER BY gene"
        )
        expected = df.groupby("gene", observed=True)["dependency_score"].mean().sort_index()
        assert list(agg["gene"]) == list(expected.index)
        assert agg["mean_score"].tolist() == pytest.approx(expected.tolist())


def test_duckdb_store_parameterized_query(tmp_path: Path) -> None:
    path = tmp_path / "scores.parquet"
    write_parquet(make_frame(), path)
    with DuckDBStore() as store:
        store.register_parquet("dependency", path)
        result = store.query(
            "SELECT cell_line_id FROM dependency WHERE dependency_score < ? ORDER BY cell_line_id",
            [0.0],
        )
        assert result["cell_line_id"].tolist() == ["SYNLINE-001", "SYNLINE-004"]


def test_duckdb_store_file_backed_persists_tables(tmp_path: Path) -> None:
    db_path = tmp_path / "store.duckdb"
    with DuckDBStore(db_path) as store:
        store.execute("CREATE TABLE syn_meta (k VARCHAR, v VARCHAR)")
        store.execute("INSERT INTO syn_meta VALUES ('label', ?)", [SYNTHETIC_LABEL])
    with DuckDBStore(db_path) as store:
        result = store.query("SELECT v FROM syn_meta WHERE k = 'label'")
        assert result["v"].tolist() == [SYNTHETIC_LABEL]


@pytest.mark.parametrize("bad_name", ["bad-name", "1abc", "x; DROP VIEW y", "", "a b"])
def test_register_parquet_rejects_invalid_view_name(tmp_path: Path, bad_name: str) -> None:
    path = tmp_path / "scores.parquet"
    write_parquet(make_frame(), path)
    with DuckDBStore() as store, pytest.raises(ValueError, match="invalid view name"):
        store.register_parquet(bad_name, path)


def test_register_parquet_missing_file(tmp_path: Path) -> None:
    with DuckDBStore() as store, pytest.raises(FileNotFoundError):
        store.register_parquet("dependency", tmp_path / "absent.parquet")


def test_duckdb_store_closed_after_context_exit() -> None:
    store = DuckDBStore()
    with store:
        pass
    with pytest.raises(RuntimeError, match="closed"):
        store.query("SELECT 1")
    store.close()  # idempotent


# --- Artifact store --------------------------------------------------------


def _make_source(tmp_path: Path, name: str = "notes.txt", content: bytes | None = None) -> Path:
    source = tmp_path / name
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(content if content is not None else f"{SYNTHETIC_LABEL}\n".encode())
    return source


def test_artifact_put_records_checksum_and_sidecar(tmp_path: Path) -> None:
    content = f"{SYNTHETIC_LABEL}\nsynthetic-payload-1\n".encode()
    source = _make_source(tmp_path / "src_dir", content=content)
    store = ArtifactStore(tmp_path / "store")

    record = store.put(source)
    expected_sha = hashlib.sha256(content).hexdigest()
    assert record.name == "notes.txt"
    assert record.sha256 == expected_sha
    assert record.size_bytes == len(content)

    sidecar = tmp_path / "store" / "notes.txt.sha256.json"
    assert sidecar.is_file()
    payload = json.loads(sidecar.read_text(encoding="utf-8"))
    assert payload["name"] == "notes.txt"
    assert payload["sha256"] == expected_sha
    assert payload["size_bytes"] == len(content)


def test_artifact_get_round_trip(tmp_path: Path) -> None:
    content = f"{SYNTHETIC_LABEL}\nround-trip\n".encode()
    source = _make_source(tmp_path / "src_dir", content=content)
    store = ArtifactStore(tmp_path / "store")
    store.put(source, "sub/dir/notes.txt")

    stored = store.get("sub/dir/notes.txt")
    assert stored.read_bytes() == content
    assert store.checksum("sub/dir/notes.txt") == hashlib.sha256(content).hexdigest()
    assert "sub/dir/notes.txt" in store


def test_artifact_checksum_stability(tmp_path: Path) -> None:
    content = f"{SYNTHETIC_LABEL}\nstable-bytes\n".encode()
    source = _make_source(tmp_path / "src_dir", content=content)
    store = ArtifactStore(tmp_path / "store")
    first = store.put(source, "a.txt")
    second = store.put(source, "b.txt")
    assert first.sha256 == second.sha256 == hashlib.sha256(content).hexdigest()
    # recomputing from the sidecar is stable across calls
    assert store.checksum("a.txt") == store.checksum("b.txt") == first.sha256


def test_artifact_put_refuses_silent_overwrite(tmp_path: Path) -> None:
    source = _make_source(tmp_path / "src_dir")
    store = ArtifactStore(tmp_path / "store")
    store.put(source, "keep.txt")
    with pytest.raises(ArtifactError, match="already exists"):
        store.put(source, "keep.txt")

    changed = _make_source(tmp_path / "src_dir", "changed.txt", f"{SYNTHETIC_LABEL}\nv2\n".encode())
    record = store.put(changed, "keep.txt", overwrite=True)
    assert record.sha256 == hashlib.sha256(changed.read_bytes()).hexdigest()
    assert store.checksum("keep.txt") == record.sha256


def test_artifact_missing_raises(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path / "store")
    with pytest.raises(ArtifactNotFoundError):
        store.get("absent.txt")
    with pytest.raises(ArtifactNotFoundError):
        store.checksum("absent.txt")
    assert "absent.txt" not in store


def test_artifact_tamper_detection(tmp_path: Path) -> None:
    source = _make_source(tmp_path / "src_dir")
    store = ArtifactStore(tmp_path / "store")
    store.put(source, "guarded.txt")

    (tmp_path / "store" / "guarded.txt").write_bytes(b"tampered bytes\n")
    with pytest.raises(ArtifactIntegrityError):
        store.get("guarded.txt")
    # verification can be skipped explicitly
    assert store.get("guarded.txt", verify=False).is_file()


@pytest.mark.parametrize(
    "bad_name",
    ["../escape.txt", "/abs/path.txt", "a/../b.txt", "", ".", "x.sha256.json", "a\\b.txt"],
)
def test_artifact_invalid_names_rejected(tmp_path: Path, bad_name: str) -> None:
    source = _make_source(tmp_path / "src_dir")
    store = ArtifactStore(tmp_path / "store")
    with pytest.raises(ValueError, match="invalid artifact name"):
        store.put(source, bad_name)


def test_artifact_list_is_sorted(tmp_path: Path) -> None:
    source = _make_source(tmp_path / "src_dir")
    store = ArtifactStore(tmp_path / "store")
    for name in ["z.txt", "a.txt", "sub/m.txt"]:
        store.put(source, name)
    assert store.list_artifacts() == ["a.txt", "sub/m.txt", "z.txt"]
