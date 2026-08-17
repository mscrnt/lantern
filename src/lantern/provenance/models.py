"""Provenance data models and chain container.

Every LANTERN artifact — dataset import, transformation, analysis, result,
hypothesis — must be traceable to its origins. These models capture that
lineage as an append-only chain of records. Source facts (URLs, releases,
checksums, retrieval times) are recorded verbatim from real operations and
never guessed or fabricated; unknown values stay ``None``.
"""

from __future__ import annotations

import hashlib
import json
import platform
import re
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

if TYPE_CHECKING:
    from collections.abc import Iterable

ProvenanceKind = Literal[
    "source_dataset",
    "imported_artifact",
    "transformation",
    "analysis",
    "result",
    "hypothesis",
]

_SCHEMA_VERSION = 1
_CHECKSUM_RE = re.compile(r"^[0-9a-f]{64}$")
_CHUNK_SIZE = 1024 * 1024  # 1 MiB


class ProvenanceError(Exception):
    """Invalid provenance: duplicate or dangling record ids, or bad serialized form."""


def _new_record_id() -> str:
    return f"prov-{uuid4().hex[:12]}"


def _utc_now() -> datetime:
    return datetime.now(UTC)


class ProvenanceRecord(BaseModel):
    """One node in a provenance chain.

    ``input_ids`` reference the records this one derives from. Optional source
    fields default to ``None`` and are filled only with verified values.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=_new_record_id)
    kind: ProvenanceKind
    name: str
    description: str = ""
    source_name: str | None = None
    source_url: str | None = None
    dataset_release: str | None = None
    retrieved_at: datetime | None = None
    checksum_sha256: str | None = None
    input_ids: list[str] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    software: dict[str, str] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=_utc_now)

    @field_validator("checksum_sha256")
    @classmethod
    def _validate_checksum(cls, value: str | None) -> str | None:
        if value is not None and not _CHECKSUM_RE.fullmatch(value):
            raise ValueError("checksum_sha256 must be 64 lowercase hex characters")
        return value


def collect_software_versions(*packages: str) -> dict[str, str]:
    """Return installed versions for ``packages`` plus ``python`` and ``lantern``.

    Versions come from :mod:`importlib.metadata`; packages that are not
    installed are omitted, never invented. The ``lantern`` version falls back
    to ``"0.0.0"`` when the package metadata is unavailable.
    """
    versions: dict[str, str] = {"python": platform.python_version()}
    try:
        versions["lantern"] = metadata.version("lantern")
    except metadata.PackageNotFoundError:
        versions["lantern"] = "0.0.0"
    for package in packages:
        try:
            versions[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            continue
    return versions


def sha256_file(path: Path) -> str:
    """Return the lowercase hex sha256 of the file's bytes (1 MiB chunked read)."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


class ProvenanceChain:
    """Append-only, insertion-ordered collection of :class:`ProvenanceRecord`.

    ``append`` requires every ``input_ids`` entry to reference a record already
    in the chain, so the chain is acyclic by construction.
    """

    def __init__(self, records: Iterable[ProvenanceRecord] | None = None) -> None:
        """Build a chain, appending each record (append validation applies)."""
        self._records: dict[str, ProvenanceRecord] = {}
        for record in records or ():
            self.append(record)

    def append(self, record: ProvenanceRecord) -> None:
        """Add a record; raise :class:`ProvenanceError` on duplicate or dangling ids."""
        if record.id in self._records:
            raise ProvenanceError(f"duplicate provenance record id: {record.id!r}")
        for input_id in record.input_ids:
            if input_id not in self._records:
                raise ProvenanceError(
                    f"record {record.id!r} references unknown input id: {input_id!r}"
                )
        self._records[record.id] = record

    def get(self, record_id: str) -> ProvenanceRecord:
        """Return the record with ``record_id``; raise ``KeyError`` if absent."""
        return self._records[record_id]

    def records(self) -> list[ProvenanceRecord]:
        """Return the records in insertion order (defensive copy of the list)."""
        return list(self._records.values())

    def lineage(self, record_id: str) -> list[ProvenanceRecord]:
        """Return the record plus all transitive inputs, deduplicated.

        Deterministic order: depth-first preorder starting at ``record_id``,
        visiting each record's ``input_ids`` in their declared order; each
        record appears once, at its first visit. Raises ``KeyError`` for an
        unknown ``record_id``.
        """
        if record_id not in self._records:
            raise KeyError(record_id)
        ordered: list[str] = []
        seen: set[str] = set()

        def visit(rid: str) -> None:
            if rid in seen:
                return
            seen.add(rid)
            ordered.append(rid)
            for input_id in self._records[rid].input_ids:
                visit(input_id)

        visit(record_id)
        return [self._records[rid] for rid in ordered]

    def validate(self) -> None:
        """Re-check chain integrity; raise :class:`ProvenanceError` on failure.

        Ids are unique by construction; this verifies every ``input_ids`` entry
        resolves to a record appearing earlier in insertion order.
        """
        seen: set[str] = set()
        for record in self._records.values():
            for input_id in record.input_ids:
                if input_id not in seen:
                    raise ProvenanceError(
                        f"record {record.id!r} references unresolved input id: {input_id!r}"
                    )
            seen.add(record.id)

    def to_json(self, path: Path | None = None, *, indent: int = 2) -> str:
        """Serialize to a JSON string; also write it to ``path`` when given.

        Format: ``{"schema_version": 1, "records": [...]}`` with datetimes as
        ISO 8601 strings. The string ends with a newline; files are UTF-8.
        """
        payload = {
            "schema_version": _SCHEMA_VERSION,
            "records": [record.model_dump(mode="json") for record in self._records.values()],
        }
        text = json.dumps(payload, indent=indent) + "\n"
        if path is not None:
            path.write_text(text, encoding="utf-8")
        return text

    @classmethod
    def from_json(cls, source: str | Path) -> ProvenanceChain:
        """Load a chain from a JSON string or a file path.

        Rejects unknown ``schema_version`` with :class:`ProvenanceError`;
        records are re-appended in order and the chain fully re-validated.
        """
        text = source.read_text(encoding="utf-8") if isinstance(source, Path) else source
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ProvenanceError(f"invalid provenance JSON: {exc}") from exc
        if not isinstance(payload, dict):
            raise ProvenanceError("provenance JSON must be an object")
        if payload.get("schema_version") != _SCHEMA_VERSION:
            raise ProvenanceError(
                f"unsupported provenance schema_version: {payload.get('schema_version')!r}"
                f" (expected {_SCHEMA_VERSION})"
            )
        raw_records = payload.get("records")
        if not isinstance(raw_records, list):
            raise ProvenanceError("provenance JSON 'records' must be a list")
        chain = cls()
        for raw in raw_records:
            chain.append(ProvenanceRecord.model_validate(raw))
        chain.validate()
        return chain

    def __len__(self) -> int:
        return len(self._records)

    def __contains__(self, record_id: str) -> bool:
        return record_id in self._records
