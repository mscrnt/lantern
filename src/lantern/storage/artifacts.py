"""Checksummed filesystem artifact store.

Files are stored under a root directory; each artifact ``<name>`` lives at
``root/<name>`` with a JSON sidecar ``root/<name>.sha256.json`` recording its
sha256, size, and storage time. The checksum feeds provenance records
(:class:`lantern.provenance.ProvenanceRecord.checksum_sha256`).
"""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from pydantic import BaseModel, ConfigDict

from lantern.provenance import sha256_file

_SIDECAR_SUFFIX = ".sha256.json"


class ArtifactError(Exception):
    """Base error for artifact store operations."""


class ArtifactNotFoundError(ArtifactError):
    """The named artifact (or its sidecar) does not exist in the store."""


class ArtifactIntegrityError(ArtifactError):
    """The stored file's bytes no longer match the recorded sha256."""


class ArtifactRecord(BaseModel):
    """Sidecar contents for one stored artifact."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    sha256: str
    size_bytes: int
    stored_at: datetime


class ArtifactStore:
    """Filesystem store keeping files plus sha256 sidecars under a root dir.

    Artifact names are relative POSIX-style paths (subdirectories allowed);
    absolute paths, ``.``/``..`` segments, and the reserved sidecar suffix
    are rejected.
    """

    def __init__(self, root: Path) -> None:
        """Create the store rooted at ``root`` (directory created if missing)."""
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def put(
        self, source: Path, name: str | None = None, *, overwrite: bool = False
    ) -> ArtifactRecord:
        """Copy ``source`` into the store as ``name`` (default: source filename).

        Computes the sha256 of the stored bytes, writes the sidecar, and
        returns the :class:`ArtifactRecord`. Raises :class:`ArtifactError` if
        the name is already taken and ``overwrite`` is false.
        """
        if not source.is_file():
            raise FileNotFoundError(f"source file not found: {source}")
        artifact_name = name if name is not None else source.name
        dest = self._path_for(artifact_name)
        if dest.exists() and not overwrite:
            raise ArtifactError(
                f"artifact {artifact_name!r} already exists; pass overwrite=True to replace it"
            )
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
        record = ArtifactRecord(
            name=artifact_name,
            sha256=sha256_file(dest),
            size_bytes=dest.stat().st_size,
            stored_at=datetime.now(UTC),
        )
        sidecar = self._sidecar_for(artifact_name)
        sidecar.write_text(
            json.dumps(record.model_dump(mode="json"), indent=2) + "\n", encoding="utf-8"
        )
        return record

    def get(self, name: str, *, verify: bool = True) -> Path:
        """Return the path of stored artifact ``name``.

        With ``verify`` (default), recompute the file's sha256 and raise
        :class:`ArtifactIntegrityError` on mismatch with the sidecar record.
        """
        path = self._path_for(name)
        record = self.record(name)
        if verify and sha256_file(path) != record.sha256:
            raise ArtifactIntegrityError(
                f"artifact {name!r} bytes do not match recorded sha256 {record.sha256}"
            )
        return path

    def record(self, name: str) -> ArtifactRecord:
        """Return the sidecar record for ``name``; raise if artifact is missing."""
        path = self._path_for(name)
        sidecar = self._sidecar_for(name)
        if not path.is_file() or not sidecar.is_file():
            raise ArtifactNotFoundError(f"artifact {name!r} not found in {self.root}")
        return ArtifactRecord.model_validate(json.loads(sidecar.read_text(encoding="utf-8")))

    def checksum(self, name: str) -> str:
        """Return the recorded sha256 (lowercase hex) for artifact ``name``."""
        return self.record(name).sha256

    def list_artifacts(self) -> list[str]:
        """Return sorted names of all artifacts that have both file and sidecar."""
        names: list[str] = []
        for sidecar in self.root.rglob(f"*{_SIDECAR_SUFFIX}"):
            relative = sidecar.relative_to(self.root).as_posix()
            artifact_name = relative[: -len(_SIDECAR_SUFFIX)]
            if (self.root / artifact_name).is_file():
                names.append(artifact_name)
        return sorted(names)

    def __contains__(self, name: str) -> bool:
        try:
            self.record(name)
        except (ArtifactNotFoundError, ValueError):
            return False
        return True

    def _path_for(self, name: str) -> Path:
        """Validate ``name`` and return its path under the store root."""
        pure = PurePosixPath(name)
        if (
            not name
            or not pure.parts
            or pure.is_absolute()
            or "\\" in name
            or any(part in {".", ".."} for part in pure.parts)
            or name.endswith(_SIDECAR_SUFFIX)
        ):
            raise ValueError(
                f"invalid artifact name {name!r}: must be a relative POSIX path without "
                f"'.'/'..' segments or backslashes, not ending in {_SIDECAR_SUFFIX!r}"
            )
        return self.root / pure

    def _sidecar_for(self, name: str) -> Path:
        return self._path_for(name).with_name(PurePosixPath(name).name + _SIDECAR_SUFFIX)
