"""Tests for lantern.provenance: records, chains, serialization, helpers.

All record contents here are synthetic fixtures for infrastructure testing:
SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE.
"""

from __future__ import annotations

import hashlib
import json
import platform
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from lantern.provenance import (
    ProvenanceChain,
    ProvenanceError,
    ProvenanceRecord,
    collect_software_versions,
    sha256_file,
)

SYNTHETIC_LABEL = "SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE"

# Canonical published SHA-256 test vectors (FIPS 180-2 / NIST examples).
SHA256_EMPTY = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
SHA256_ABC = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def _record(
    record_id: str, kind: str, input_ids: list[str] | None = None, **kwargs: Any
) -> ProvenanceRecord:
    """Build a synthetic test record."""
    params = kwargs.pop("parameters", {})
    params.setdefault("label", SYNTHETIC_LABEL)
    return ProvenanceRecord(
        id=record_id,
        kind=kind,  # type: ignore[arg-type]
        name=f"synthetic-{record_id}",
        parameters=params,
        input_ids=input_ids or [],
        **kwargs,
    )


# --- ProvenanceRecord ---------------------------------------------------------


def test_record_defaults() -> None:
    record = ProvenanceRecord(kind="source_dataset", name="synthetic-source")
    assert record.id.startswith("prov-")
    assert len(record.id) == len("prov-") + 12
    assert record.description == ""
    assert record.source_name is None
    assert record.source_url is None
    assert record.dataset_release is None
    assert record.retrieved_at is None
    assert record.checksum_sha256 is None
    assert record.input_ids == []
    assert record.parameters == {}
    assert record.software == {}
    assert record.created_at.tzinfo is not None
    assert record.created_at.utcoffset() == datetime.now(UTC).utcoffset()


def test_record_ids_are_unique() -> None:
    a = ProvenanceRecord(kind="analysis", name="a")
    b = ProvenanceRecord(kind="analysis", name="b")
    assert a.id != b.id


def test_record_rejects_bad_checksum() -> None:
    for bad in ["deadbeef", "Z" * 64, SHA256_ABC.upper(), SHA256_ABC + "00"]:
        with pytest.raises(ValidationError):
            ProvenanceRecord(kind="result", name="r", checksum_sha256=bad)


def test_record_accepts_valid_checksum() -> None:
    record = ProvenanceRecord(kind="result", name="r", checksum_sha256=SHA256_ABC)
    assert record.checksum_sha256 == SHA256_ABC


def test_record_rejects_unknown_kind() -> None:
    with pytest.raises(ValidationError):
        ProvenanceRecord(kind="miracle", name="nope")  # type: ignore[arg-type]


def test_record_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError):
        ProvenanceRecord(kind="result", name="r", confidence="high")  # type: ignore[call-arg]


# --- ProvenanceChain: append validation ---------------------------------------


def test_chain_append_and_lookup() -> None:
    chain = ProvenanceChain()
    record = _record("prov-000000000001", "source_dataset")
    chain.append(record)
    assert len(chain) == 1
    assert "prov-000000000001" in chain
    assert "prov-missing" not in chain
    assert chain.get("prov-000000000001") is record
    with pytest.raises(KeyError):
        chain.get("prov-missing")


def test_chain_append_rejects_duplicate_id() -> None:
    chain = ProvenanceChain()
    chain.append(_record("prov-dup", "source_dataset"))
    with pytest.raises(ProvenanceError, match="duplicate"):
        chain.append(_record("prov-dup", "analysis"))


def test_chain_append_rejects_dangling_input_id() -> None:
    chain = ProvenanceChain()
    with pytest.raises(ProvenanceError, match="unknown input id"):
        chain.append(_record("prov-b", "analysis", input_ids=["prov-not-there"]))
    assert len(chain) == 0


def test_chain_init_appends_with_validation() -> None:
    records = [
        _record("prov-a", "source_dataset"),
        _record("prov-b", "imported_artifact", input_ids=["prov-a"]),
    ]
    chain = ProvenanceChain(records)
    assert [r.id for r in chain.records()] == ["prov-a", "prov-b"]
    with pytest.raises(ProvenanceError):
        ProvenanceChain(reversed(records))


def test_chain_records_returns_defensive_copy() -> None:
    chain = ProvenanceChain([_record("prov-a", "source_dataset")])
    listing = chain.records()
    listing.clear()
    assert len(chain) == 1


# --- lineage ------------------------------------------------------------------


def _six_kind_chain() -> ProvenanceChain:
    """A -> B -> C -> D (also D <- B directly) -> E -> F, one record per kind."""
    return ProvenanceChain(
        [
            _record("prov-a", "source_dataset"),
            _record("prov-b", "imported_artifact", input_ids=["prov-a"]),
            _record("prov-c", "transformation", input_ids=["prov-b"]),
            _record("prov-d", "analysis", input_ids=["prov-c", "prov-b"]),
            _record("prov-e", "result", input_ids=["prov-d"]),
            _record("prov-f", "hypothesis", input_ids=["prov-e"]),
        ]
    )


def test_lineage_full_chain_deduplicated_preorder() -> None:
    chain = _six_kind_chain()
    lineage_ids = [r.id for r in chain.lineage("prov-f")]
    # Depth-first preorder from prov-f; prov-b appears once (first visit via prov-c).
    assert lineage_ids == ["prov-f", "prov-e", "prov-d", "prov-c", "prov-b", "prov-a"]


def test_lineage_partial_and_root() -> None:
    chain = _six_kind_chain()
    assert [r.id for r in chain.lineage("prov-c")] == ["prov-c", "prov-b", "prov-a"]
    assert [r.id for r in chain.lineage("prov-a")] == ["prov-a"]


def test_lineage_unknown_id_raises() -> None:
    with pytest.raises(KeyError):
        _six_kind_chain().lineage("prov-nope")


def test_lineage_is_deterministic() -> None:
    chain = _six_kind_chain()
    first = [r.id for r in chain.lineage("prov-f")]
    assert all([r.id for r in chain.lineage("prov-f")] == first for _ in range(3))


# --- JSON round-trip ----------------------------------------------------------


def _rich_chain() -> ProvenanceChain:
    source = ProvenanceRecord(
        id="prov-src",
        kind="source_dataset",
        name="synthetic-demo-dependency",
        description=SYNTHETIC_LABEL,
        source_name="lantern.datasets.synthetic",
        dataset_release="v1",
        retrieved_at=datetime(2026, 8, 16, 12, 30, 45, 123456, tzinfo=UTC),
        checksum_sha256=SHA256_ABC,
        parameters={"seed": 20260816, "label": SYNTHETIC_LABEL},
        software=collect_software_versions("pydantic"),
    )
    derived = ProvenanceRecord(
        id="prov-derived",
        kind="imported_artifact",
        name="synthetic-import",
        input_ids=["prov-src"],
        parameters={"label": SYNTHETIC_LABEL},
    )
    return ProvenanceChain([source, derived])


def test_json_round_trip_via_string_preserves_everything() -> None:
    chain = _rich_chain()
    restored = ProvenanceChain.from_json(chain.to_json())
    assert restored.records() == chain.records()
    src = restored.get("prov-src")
    assert src.retrieved_at == datetime(2026, 8, 16, 12, 30, 45, 123456, tzinfo=UTC)
    assert src.created_at == chain.get("prov-src").created_at
    assert src.checksum_sha256 == SHA256_ABC
    assert src.parameters["label"] == SYNTHETIC_LABEL


def test_json_round_trip_via_path(tmp_path: Path) -> None:
    chain = _rich_chain()
    out = tmp_path / "provenance.json"
    chain.to_json(out)
    restored = ProvenanceChain.from_json(out)
    assert restored.records() == chain.records()
    assert len(restored) == 2


def test_to_json_writes_utf8_file_with_trailing_newline(tmp_path: Path) -> None:
    chain = _rich_chain()
    out = tmp_path / "provenance.json"
    text = chain.to_json(out)
    on_disk = out.read_text(encoding="utf-8")
    assert on_disk == text
    assert on_disk.endswith("\n")
    payload = json.loads(on_disk)
    assert payload["schema_version"] == 1
    assert [r["id"] for r in payload["records"]] == ["prov-src", "prov-derived"]


def test_from_json_rejects_unknown_schema_version() -> None:
    payload = json.loads(_rich_chain().to_json())
    payload["schema_version"] = 2
    with pytest.raises(ProvenanceError, match="schema_version"):
        ProvenanceChain.from_json(json.dumps(payload))
    del payload["schema_version"]
    with pytest.raises(ProvenanceError, match="schema_version"):
        ProvenanceChain.from_json(json.dumps(payload))


def test_from_json_rejects_malformed_input() -> None:
    with pytest.raises(ProvenanceError):
        ProvenanceChain.from_json("not json at all")
    with pytest.raises(ProvenanceError):
        ProvenanceChain.from_json('{"schema_version": 1, "records": "oops"}')
    with pytest.raises(ProvenanceError):
        ProvenanceChain.from_json("[1, 2, 3]")


def test_from_json_rejects_dangling_reference_in_records() -> None:
    payload = json.loads(_rich_chain().to_json())
    payload["records"] = list(reversed(payload["records"]))  # dependent before its input
    with pytest.raises(ProvenanceError):
        ProvenanceChain.from_json(json.dumps(payload))


def test_empty_chain_round_trip() -> None:
    restored = ProvenanceChain.from_json(ProvenanceChain().to_json())
    assert len(restored) == 0
    assert restored.records() == []


# --- helpers ------------------------------------------------------------------


def test_sha256_file_known_vectors(tmp_path: Path) -> None:
    empty = tmp_path / "empty.bin"
    empty.write_bytes(b"")
    assert sha256_file(empty) == SHA256_EMPTY

    abc = tmp_path / "abc.txt"
    abc.write_bytes(b"abc")
    assert sha256_file(abc) == SHA256_ABC


def test_sha256_file_chunked_matches_hashlib(tmp_path: Path) -> None:
    data = bytes(range(256)) * 8192  # 2 MiB, spans multiple 1 MiB chunks
    big = tmp_path / "big.bin"
    big.write_bytes(data)
    assert sha256_file(big) == hashlib.sha256(data).hexdigest()


def test_collect_software_versions() -> None:
    versions = collect_software_versions("pydantic", "definitely-not-a-real-package-xyz")
    assert versions["python"] == platform.python_version()
    assert "lantern" in versions
    assert versions["pydantic"]  # installed, real version string
    assert "definitely-not-a-real-package-xyz" not in versions
