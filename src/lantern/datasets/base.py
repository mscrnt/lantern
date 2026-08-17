"""Dataset adapter interface and support models.

Every LANTERN data source is wrapped in a :class:`DatasetAdapter` so that raw-data
preservation, checksums, release pinning, Parquet normalization, and provenance
emission are uniform across sources. See
``docs/adr/0003-dataset-adapter-architecture.md``.

Source facts (releases, citations, URLs) are recorded verbatim from real
operations and never guessed; unknown values stay ``None``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, Field

from lantern.provenance import ProvenanceRecord

ADR_REFERENCE = "docs/adr/0003-dataset-adapter-architecture.md"
UNVERSIONED = "unversioned"


class AdapterMetadata(BaseModel):
    """Static description of a data source.

    ``citation_hint`` stays ``None`` until a real, verified citation is
    recorded — it is never fabricated.
    """

    model_config = ConfigDict(extra="forbid")

    source_name: str
    homepage_url: str
    description: str
    citation_hint: str | None = None


class DatasetInfo(BaseModel):
    """One dataset an adapter knows how to handle."""

    model_config = ConfigDict(extra="forbid")

    dataset_id: str
    title: str
    description: str = ""
    release: str | None = None
    formats: list[str] = Field(default_factory=list)


class ImportResult(BaseModel):
    """Outcome of :meth:`DatasetAdapter.import_data`.

    An import without a provenance record is invalid by construction.
    """

    model_config = ConfigDict(extra="forbid")

    output_paths: list[Path]
    provenance: ProvenanceRecord
    details: dict[str, Any] = Field(default_factory=dict)


class DatasetAdapter(ABC):
    """Abstract interface to one data source.

    Subclasses set the class attribute ``name`` (lowercase registry key) and are
    registered explicitly via :func:`lantern.datasets.registry.register_adapter`.
    Adapters hold no global state: the repo ``data/`` directory is injected via
    the constructor.
    """

    name: ClassVar[str]

    def __init__(self, data_root: Path) -> None:
        """Create an adapter rooted at ``data_root`` (the repo ``data/`` directory)."""
        self.data_root = data_root

    @property
    def raw_dir(self) -> Path:
        """Default raw-download directory: ``data/raw/<name>/<release>/``."""
        return self.data_root / "raw" / self.name / (self.version() or UNVERSIONED)

    @property
    def processed_dir(self) -> Path:
        """Default import output directory: ``data/processed/<name>/<release>/``."""
        return self.data_root / "processed" / self.name / (self.version() or UNVERSIONED)

    @abstractmethod
    def metadata(self) -> AdapterMetadata:
        """Return the static description of this source."""

    @abstractmethod
    def available_datasets(self) -> list[DatasetInfo]:
        """Enumerate the datasets this adapter knows how to handle."""

    @abstractmethod
    def download(self, dataset_id: str, dest: Path | None = None) -> Path:
        """Fetch raw source files into ``dest`` (default :attr:`raw_dir`).

        Returns the directory (or file) written. Raw files are never modified
        after download.
        """

    @abstractmethod
    def import_data(
        self,
        dataset_id: str,
        source_path: Path | None = None,
        *,
        dest_dir: Path | None = None,
    ) -> ImportResult:
        """Normalize raw data to Parquet under ``dest_dir`` (default :attr:`processed_dir`).

        Returns an :class:`ImportResult` carrying the output paths and a
        provenance record with real checksums where practical.
        """

    def version(self) -> str | None:
        """Return the pinned real release string, or ``None`` while unpinned.

        Real-source adapters never invent version strings.
        """
        return None

    def provenance(self) -> ProvenanceRecord | None:
        """Return a ``source_dataset`` record for the pinned release, or ``None``."""
        return None


class StubDatasetAdapter(DatasetAdapter):
    """Base for documented, not-yet-implemented source adapters.

    Stubs are registered so ``lantern datasets list`` can honestly report their
    status, but ``download``/``import_data`` raise :class:`NotImplementedError`
    pointing at the ADR and the planned milestone.
    """

    planned_milestone: ClassVar[str]

    def _not_implemented(self, operation: str) -> NotImplementedError:
        return NotImplementedError(
            f"The {self.name!r} adapter is a documented stub; {operation} is not "
            f"implemented yet (planned: {self.planned_milestone}). See {ADR_REFERENCE}."
        )

    def available_datasets(self) -> list[DatasetInfo]:
        """Return ``[]``: no datasets are handled until the integration lands."""
        return []

    def download(self, dataset_id: str, dest: Path | None = None) -> Path:
        """Raise :class:`NotImplementedError`; this integration is a documented stub."""
        raise self._not_implemented("download")

    def import_data(
        self,
        dataset_id: str,
        source_path: Path | None = None,
        *,
        dest_dir: Path | None = None,
    ) -> ImportResult:
        """Raise :class:`NotImplementedError`; this integration is a documented stub."""
        raise self._not_implemented("import_data")
