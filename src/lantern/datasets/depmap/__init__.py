"""DepMap dataset adapters — the pinned 24Q4 anchor and the unpinned 26Q1 cross-check.

Two release entries per ADR-0008: ``depmap`` is the pinned DepMap Public 24Q4
anchor (version DOI, publisher md5s, downloadable); ``depmap-26q1-unpinned``
is the portal-only DepMap Public 26Q1 cross-check release (server-etag-verified
md5s from the acquisition record; ``download()`` raises by design).
"""

from lantern.datasets.depmap.adapter import (
    DOI,
    FIGSHARE_ARTICLE,
    LICENSE,
    PINNED_FILES,
    RELEASE,
    ChecksumMismatchError,
    DepMapAdapter,
    PinnedFile,
)
from lantern.datasets.depmap.unpinned import (
    RELEASE_26Q1,
    RELEASE_26Q1_LABEL,
    UNPINNED_26Q1_FILES,
    DepMap26Q1UnpinnedAdapter,
    UnpinnedDownloadError,
    UnpinnedFile,
)

__all__ = [
    "DOI",
    "FIGSHARE_ARTICLE",
    "LICENSE",
    "PINNED_FILES",
    "RELEASE",
    "RELEASE_26Q1",
    "RELEASE_26Q1_LABEL",
    "UNPINNED_26Q1_FILES",
    "ChecksumMismatchError",
    "DepMap26Q1UnpinnedAdapter",
    "DepMapAdapter",
    "PinnedFile",
    "UnpinnedDownloadError",
    "UnpinnedFile",
]
