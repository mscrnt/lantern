"""Raw-payload custody: verbatim bytes on disk, sha256 sidecars, no overwrite.

Every byte fetched from Europe PMC is stored exactly as received under
``data/raw/literature/europepmc/<query-family>/<date>/`` with a ``.sha256``
sidecar. Raw files are never modified or overwritten after they land
(CLAUDE.md Development Principle 4); an attempt to write over an existing
payload raises instead of silently replacing evidence.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

_SIDECAR_SUFFIX = ".sha256"


class PayloadExistsError(RuntimeError):
    """Refusal to overwrite an existing raw payload (raw data is immutable)."""


class PayloadIntegrityError(RuntimeError):
    """A stored payload no longer matches its recorded sha256 sidecar."""


@dataclass(frozen=True)
class PayloadRecord:
    """Custody record for one stored payload: path, sha256, size in bytes."""

    path: Path
    sha256: str
    size_bytes: int


def sha256_bytes(data: bytes) -> str:
    """Return the lowercase hex sha256 of ``data``."""
    return hashlib.sha256(data).hexdigest()


def write_payload(directory: Path, name: str, data: bytes) -> PayloadRecord:
    """Store ``data`` verbatim as ``directory/name`` plus a sha256 sidecar.

    Parent directories are created. Raises :class:`PayloadExistsError` if the
    payload (or its sidecar) already exists — raw payloads are written once
    and never overwritten.
    """
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    sidecar = directory / (name + _SIDECAR_SUFFIX)
    if path.exists() or sidecar.exists():
        raise PayloadExistsError(f"raw payload already exists, refusing to overwrite: {path}")
    digest = sha256_bytes(data)
    path.write_bytes(data)
    sidecar.write_text(f"{digest}  {name}\n", encoding="utf-8")
    return PayloadRecord(path=path, sha256=digest, size_bytes=len(data))


def verify_payload(path: Path) -> str:
    """Recompute ``path``'s sha256 and check it against its sidecar.

    Returns the verified digest; raises :class:`PayloadIntegrityError` on a
    missing sidecar or a mismatch (tampered or truncated payload).
    """
    sidecar = path.with_name(path.name + _SIDECAR_SUFFIX)
    if not sidecar.is_file():
        raise PayloadIntegrityError(f"missing sha256 sidecar for raw payload: {path}")
    recorded = sidecar.read_text(encoding="utf-8").split()[0]
    actual = sha256_bytes(path.read_bytes())
    if actual != recorded:
        raise PayloadIntegrityError(
            f"raw payload {path} sha256 {actual} does not match recorded {recorded}; "
            "refusing to use unverified data"
        )
    return actual
