"""Pinned-file manifests and integrity gates for real-source dataset adapters.

Real-source adapters pin exact files (filename, origin URL, md5, size in
bytes). These helpers verify the bytes on disk against those pins before
anything is parsed, and read the retrieval timestamp recorded in a
``RETRIEVAL.txt`` sidecar when one is present. Checksums and timestamps are
always computed or read from disk, never assumed or fabricated.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

_CHUNK_SIZE = 1024 * 1024  # 1 MiB
_RETRIEVAL_FILENAME = "RETRIEVAL.txt"
_RETRIEVED_AT_KEY = "retrieved_at_utc="


class ChecksumMismatchError(ValueError):
    """Bytes on disk do not match the pinned checksum for a manifest file."""


@dataclass(frozen=True)
class ManifestFile:
    """One pinned source file: exact filename, origin URL, md5, and size in bytes."""

    filename: str
    url: str
    md5: str
    size_bytes: int


def md5_file(path: Path) -> str:
    """Return the lowercase hex md5 of the file's bytes (1 MiB chunked read).

    md5 is used here as a release-integrity pin (matching publisher-supplied
    values), not as a cryptographic guarantee.
    """
    digest = hashlib.md5()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def verify_md5(path: Path, expected_md5: str, *, context: str) -> None:
    """Raise :class:`ChecksumMismatchError` unless the file's md5 equals ``expected_md5``."""
    actual = md5_file(path)
    if actual != expected_md5:
        raise ChecksumMismatchError(
            f"{context}: md5 mismatch for {path} "
            f"(expected {expected_md5}, got {actual}); refusing to use the file"
        )


def read_retrieved_at(directory: Path) -> datetime | None:
    """Parse ``retrieved_at_utc=`` from ``directory/RETRIEVAL.txt`` when present.

    The value is the first whitespace-separated token after ``=`` (sidecars may
    append a free-text retrieval note). Returns ``None`` when the sidecar or
    the key is absent or the timestamp does not parse — a missing retrieval
    time is recorded honestly as unknown, never invented.
    """
    path = directory / _RETRIEVAL_FILENAME
    if not path.is_file():
        return None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(_RETRIEVED_AT_KEY):
            token = line[len(_RETRIEVED_AT_KEY) :].strip().split(" ", 1)[0]
            try:
                return datetime.fromisoformat(token)
            except ValueError:
                return None
    return None
