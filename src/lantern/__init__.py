"""LANTERN: Learning-Assisted Network for Tumor Evidence, Research, and Nomination.

Local-first computational cancer research platform for discovering,
reproducing, and ranking testable hypotheses from public biomedical datasets.
"""

from importlib import metadata

__version__ = "0.1.0"


def get_version() -> str:
    """Return the installed package version, falling back to the source-tree version."""
    try:
        return metadata.version("lantern")
    except metadata.PackageNotFoundError:
        return __version__
