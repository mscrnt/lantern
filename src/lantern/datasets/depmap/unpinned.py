"""DepMap Public 26Q1 adapter — an UNPINNED cross-check release (ADR-0008 Track 2).

This is the second release entry of the depmap adapter family. Unlike the
pinned 24Q4 anchor (:mod:`lantern.datasets.depmap.adapter`), the 26Q1 release
is portal-only: it has NO version DOI, NO stable auth-free download URLs, and
NO publisher-published checksums. The md5s embedded below are the
SERVER-SUPPLIED GCS values (``etag`` == ``x-goog-hash md5``) captured at
retrieval time and verified against the local bytes — they are
server-etag-verified, not publisher-published. The full acquisition record is
``data/raw/depmap/depmap-public-26q1-unpinned/RETRIEVAL.txt``.

Consequences implemented here, per ADR-0008 (Track 2 — newest-data
cross-checks):

- ``download()`` always RAISES: the portal serves ~24h-expiring signed URLs
  behind an interactive gate, so the files must pre-exist on disk, acquired
  by the ADR-0008 procedure.
- Every provenance surface carries the UNPINNED cross-check label; results
  derived from these files corroborate but never replace a pinned anchor.
- ``import_data()`` md5-verifies against the acquisition-record manifest and
  never imports unverified bytes; for ``OmicsGlobalSignatures.csv`` it applies
  the ``IsDefaultEntryForModel == "Yes"`` filter (one row per model) AND
  preserves the unfiltered table as a second Parquet artifact.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Final, Literal

import pandas as pd

from lantern.datasets.base import (
    AdapterMetadata,
    DatasetAdapter,
    DatasetInfo,
    ImportResult,
)
from lantern.datasets.depmap.adapter import ChecksumMismatchError, _md5_file
from lantern.datasets.registry import register_adapter
from lantern.provenance import ProvenanceRecord, collect_software_versions, sha256_file
from lantern.storage.parquet import write_parquet

RELEASE_26Q1: Final = "DepMap Public 26Q1"
RELEASE_26Q1_LABEL: Final = "DepMap Public 26Q1 (UNPINNED cross-check per ADR-0008)"
PORTAL_URL: Final = "https://depmap.org/portal/data_page/?tab=allData"
GCS_BUCKET: Final = "depmap-external-downloads"
#: Retrieval timestamp recorded verbatim from the acquisition record
#: (RETRIEVAL.txt beside the raw files); all five files, server-verified.
RETRIEVED_AT_UTC_26Q1: Final = "2026-08-17T08:12:15+00:00"
ADR_0008_PATH: Final = "docs/adr/0008-data-release-pinning.md"

_RAW_SUBDIR: Final = "depmap-public-26q1-unpinned"
_PROCESSED_SUBDIR: Final = "26q1-unpinned"
_RETRIEVAL_FILENAME: Final = "RETRIEVAL.txt"
_MODEL_ID_COLUMN: Final = "ModelID"
_DEFAULT_ENTRY_COLUMN: Final = "IsDefaultEntryForModel"
_DEFAULT_ENTRY_VALUE: Final = "Yes"
_SIGNATURES_UNFILTERED_PARQUET: Final = "global_signatures_unfiltered.parquet"

_CHECKSUM_PROVENANCE_NOTE: Final = (
    "server-etag-verified: md5s are the GCS etag / x-goog-hash values captured "
    "at retrieval and matched against the local bytes; NO publisher-published "
    "checksum exists for this portal-only release (see RETRIEVAL.txt)"
)


class UnpinnedDownloadError(RuntimeError):
    """Programmatic download of the unpinned 26Q1 release is impossible by design.

    The portal serves expiring signed URLs behind an interactive gate; files
    must pre-exist on disk, acquired per the ADR-0008 Track 2 procedure.
    """


@dataclass(frozen=True)
class UnpinnedFile:
    """One file of the unpinned 26Q1 acquisition.

    ``md5`` is the SERVER-SUPPLIED GCS value (``etag`` == ``x-goog-hash``
    md5, hex) captured at retrieval and verified against the local bytes —
    server-etag-verified, not publisher-published. ``sha256`` is the locally
    computed independent digest from the same acquisition. The canonical
    object path is recorded instead of any signed URL (signed URLs expire and
    are deliberately never recorded, per ADR-0008).
    """

    filename: str
    canonical_object_path: str
    md5: str
    sha256: str
    size_bytes: int
    x_goog_generation: str
    last_modified: str


#: Acquisition-record manifest for the 26Q1 files on disk. Every value below
#: was recorded verbatim from the real retrieval
#: (data/raw/depmap/depmap-public-26q1-unpinned/RETRIEVAL.txt) — the md5s are
#: server-etag-verified (GCS etag == x-goog-hash md5), NOT publisher-published;
#: no publisher checksum or version DOI exists for this portal-only release.
UNPINNED_26Q1_FILES: Final[tuple[UnpinnedFile, ...]] = (
    UnpinnedFile(
        filename="CRISPRGeneEffect.csv",
        canonical_object_path=("downloads-by-canonical-id/26q1-public-3b44.1/CRISPRGeneEffect.csv"),
        md5="e4f75f92348388459c91401d20a9724e",
        sha256="e610a4cefb13a82b5b256b47eb08b63ff14843f8dbd0fb164bc0a32688e5b89e",
        size_bytes=440646050,
        x_goog_generation="1774035369205571",
        last_modified="Fri, 20 Mar 2026 19:36:09 GMT",
    ),
    UnpinnedFile(
        filename="Model.csv",
        canonical_object_path="downloads-by-canonical-id/public-26q1-5bbf.37/Model.csv",
        md5="a15d75dffcc5219111ca39598948df9a",
        sha256="ea4e0b2a3bc806f81df62689a5ae75f1a100135727a3d7b8a4c7ccc8815183f8",
        size_bytes=697455,
        x_goog_generation="1774456820332942",
        last_modified="Wed, 25 Mar 2026 16:40:20 GMT",
    ),
    UnpinnedFile(
        filename="OmicsGlobalSignatures.csv",
        canonical_object_path=(
            "downloads-by-canonical-id/public-26q1-5bbf.21/OmicsGlobalSignatures.csv"
        ),
        md5="70795931333b44e188773c9097fb5c0d",
        sha256="d210b664edf42598129a3bb982af4a3b4aa22100411bb61ecb9baa7f81cf6011",
        size_bytes=328507,
        x_goog_generation="1774035573409588",
        last_modified="Fri, 20 Mar 2026 19:39:33 GMT",
    ),
    UnpinnedFile(
        filename="OmicsProfiles.csv",
        canonical_object_path="downloads-by-canonical-id/public-26q1-5bbf.14/OmicsProfiles.csv",
        md5="5943032f3359af5894c30523ca32f2a8",
        sha256="978f9ff9a11214e9d923619c20d2bc36bf4ca3e30fd46a6d9a424ea0e7c49bd2",
        size_bytes=671558,
        x_goog_generation="1774035550660488",
        last_modified="Fri, 20 Mar 2026 19:39:10 GMT",
    ),
    UnpinnedFile(
        filename="README.txt",
        canonical_object_path=("downloads-by-canonical-id/public-26q1-5bbf.44/README.txt.txt"),
        md5="21469e5912e9deb841d0356c65a491da",
        sha256="350161496c7bda9031fe9ebfaa5df51fede813362dcc36b287607af568fcb9b5",
        size_bytes=47292,
        x_goog_generation="1774456719855601",
        last_modified="Wed, 25 Mar 2026 16:38:39 GMT",
    ),
)

_ReadMode = Literal["modelid-index", "plain", "global-signatures"]


@dataclass(frozen=True)
class _UnpinnedDatasetSpec:
    """Maps a 26Q1 dataset id to its raw CSV, output Parquet, and read shape."""

    dataset_id: str
    filename: str
    parquet_name: str
    title: str
    description: str
    mode: _ReadMode


_UNPINNED_DATASET_SPECS: Final[tuple[_UnpinnedDatasetSpec, ...]] = (
    _UnpinnedDatasetSpec(
        dataset_id="crispr-gene-effect",
        filename="CRISPRGeneEffect.csv",
        parquet_name="crispr_gene_effect.parquet",
        title="CRISPR gene effect (Chronos, 26Q1 unpinned)",
        description=(
            "Chronos gene-effect matrix; rows=ModelID (ACH-xxxxxx), wide columns "
            "'SYMBOL (entrez)' kept exactly as published (1,208 x 18,531 verified "
            "at retrieval; RECQL4 (9401) present, unlike 24Q4)."
        ),
        mode="modelid-index",
    ),
    _UnpinnedDatasetSpec(
        dataset_id="model",
        filename="Model.csv",
        parquet_name="model.parquet",
        title="Cell-line model metadata (26Q1 unpinned)",
        description=(
            "Model metadata keyed by the ModelID column (incl. CCLEName and "
            "OncotreeLineage); all columns kept as published."
        ),
        mode="plain",
    ),
    _UnpinnedDatasetSpec(
        dataset_id="global-signatures",
        filename="OmicsGlobalSignatures.csv",
        parquet_name="global_signatures.parquet",
        title="Omics global signature scores (26Q1 unpinned)",
        description=(
            "Per-SequencingID signature scores (incl. MSIScore); replaces 24Q4's "
            "model-keyed OmicsSignatures.csv. The primary Parquet applies the "
            "IsDefaultEntryForModel == 'Yes' filter (one row per model); the "
            "unfiltered table is preserved as a second Parquet artifact."
        ),
        mode="global-signatures",
    ),
)


def _unpinned_by_name() -> dict[str, UnpinnedFile]:
    """Index the acquisition-record manifest by filename (module global at call time)."""
    return {entry.filename: entry for entry in UNPINNED_26Q1_FILES}


@register_adapter
class DepMap26Q1UnpinnedAdapter(DatasetAdapter):
    """DepMap portal adapter for the UNPINNED Public 26Q1 cross-check release.

    ADR-0008 Track 2: results derived through this adapter carry a weaker
    provenance class than anchored results, corroborate but never replace a
    pinned anchor, and every record emitted here says so. ``download`` raises
    by design; ``import_data`` verifies the raw bytes against the
    server-etag-verified acquisition manifest before any transformation.
    """

    name = "depmap-26q1-unpinned"

    def __init__(self, data_root: Path) -> None:
        """Create the adapter; the source provenance record is cached per instance."""
        super().__init__(data_root)
        self._source_record: ProvenanceRecord | None = None

    @property
    def raw_dir(self) -> Path:
        """Raw release directory: ``data/raw/depmap/depmap-public-26q1-unpinned/``."""
        return self.data_root / "raw" / "depmap" / _RAW_SUBDIR

    @property
    def processed_dir(self) -> Path:
        """Import output directory: ``data/processed/depmap/26q1-unpinned/``."""
        return self.data_root / "processed" / "depmap" / _PROCESSED_SUBDIR

    def metadata(self) -> AdapterMetadata:
        """Return the source description, carrying the UNPINNED cross-check label."""
        return AdapterMetadata(
            source_name="DepMap",
            homepage_url="https://depmap.org",
            description=(
                f"UNPINNED cross-check release ({RELEASE_26Q1}, portal-only; "
                "ADR-0008 Track 2). No version DOI, no stable auth-free URLs, no "
                "publisher checksums — per-file md5s are server-etag-verified GCS "
                "values from the acquisition record. Provides the Chronos CRISPR "
                "gene-effect matrix, cell-line model metadata, and per-model "
                "global signature scores (incl. MSIScore via the "
                "IsDefaultEntryForModel filter)."
            ),
            citation_hint=(
                f"{RELEASE_26Q1}, DepMap portal ({PORTAL_URL}); portal-only "
                "release with no version DOI — UNPINNED cross-check per ADR-0008"
            ),
        )

    def version(self) -> str | None:
        """Return the release label, carrying the UNPINNED marker."""
        return RELEASE_26Q1_LABEL

    def available_datasets(self) -> list[DatasetInfo]:
        """Enumerate the three importable datasets of the unpinned release."""
        return [
            DatasetInfo(
                dataset_id=spec.dataset_id,
                title=spec.title,
                description=spec.description,
                release=RELEASE_26Q1_LABEL,
                formats=["csv", "parquet"],
            )
            for spec in _UNPINNED_DATASET_SPECS
        ]

    def provenance(self) -> ProvenanceRecord:
        """Return the ``source_dataset`` record for the unpinned release.

        Cached per adapter instance so every ``import_data`` provenance record
        chains to one stable source id. The record states the provenance class
        explicitly: Track 2, unpinned, server-etag-verified checksums only.
        """
        if self._source_record is None:
            retrieval_path = self.raw_dir / _RETRIEVAL_FILENAME
            self._source_record = ProvenanceRecord(
                kind="source_dataset",
                name="depmap-public-26q1-unpinned",
                description=(
                    f"{RELEASE_26Q1} release files — UNPINNED cross-check per "
                    "ADR-0008 (Track 2): portal-only release with no version DOI, "
                    "no stable auth-free URLs, and no publisher-published "
                    "checksums. Per-file md5s are server-supplied GCS etag/"
                    "x-goog-hash values captured at retrieval and verified "
                    "against the local bytes. Results derived from these files "
                    "corroborate but never replace a pinned anchor."
                ),
                source_name="DepMap",
                source_url=PORTAL_URL,
                dataset_release=RELEASE_26Q1_LABEL,
                retrieved_at=datetime.fromisoformat(RETRIEVED_AT_UTC_26Q1),
                parameters={
                    "provenance_class": "unpinned-cross-check (ADR-0008 Track 2)",
                    "pinned": False,
                    "version_doi": None,
                    "publisher_checksums": None,
                    "checksum_provenance": _CHECKSUM_PROVENANCE_NOTE,
                    "bucket": GCS_BUCKET,
                    "files": [asdict(entry) for entry in UNPINNED_26Q1_FILES],
                    "retrieval_record": (
                        f"{_RAW_SUBDIR}/{_RETRIEVAL_FILENAME}"
                        + (
                            f" (sha256 {sha256_file(retrieval_path)})"
                            if retrieval_path.is_file()
                            else " (not present beside the raw files)"
                        )
                    ),
                    "adr": ADR_0008_PATH,
                },
                software=collect_software_versions("pandas", "pyarrow"),
            )
        return self._source_record

    def download(self, dataset_id: str, dest: Path | None = None) -> Path:
        """Always raise: the unpinned 26Q1 release cannot be downloaded programmatically.

        The DepMap portal serves this release through an interactive gate that
        302-redirects to ~24h-expiring signed storage URLs, so there is no
        stable URL to fetch and nothing safe to retry. The raw files must
        pre-exist at :attr:`raw_dir`, acquired by the ADR-0008 Track 2
        procedure, with server md5s recorded in ``RETRIEVAL.txt``. An unknown
        ``dataset_id`` raises ``ValueError`` first, listing the known ids.
        """
        self._spec_for(dataset_id)
        raise UnpinnedDownloadError(
            f"{RELEASE_26Q1} is an UNPINNED portal-only release: its download "
            "URLs are signed and expire (~24h), so this adapter cannot fetch "
            f"them. The raw files must already exist at {self.raw_dir} with "
            "server-verified md5s recorded in RETRIEVAL.txt. Follow the "
            f"acquisition procedure in {ADR_0008_PATH} (Track 2 — newest-data "
            "cross-checks)."
        )

    def _spec_for(self, dataset_id: str) -> _UnpinnedDatasetSpec:
        """Return the spec for ``dataset_id``; raise ``ValueError`` listing the ids."""
        for spec in _UNPINNED_DATASET_SPECS:
            if spec.dataset_id == dataset_id:
                return spec
        available = ", ".join(spec.dataset_id for spec in _UNPINNED_DATASET_SPECS)
        raise ValueError(
            f"unknown depmap-26q1-unpinned dataset id {dataset_id!r}; available: {available}"
        )

    def import_data(
        self,
        dataset_id: str,
        source_path: Path | None = None,
        *,
        dest_dir: Path | None = None,
    ) -> ImportResult:
        """Verify the raw CSV against the acquisition manifest and write Parquet.

        The md5 check uses the server-etag-verified acquisition values; a
        mismatch raises :class:`ChecksumMismatchError` and nothing is
        imported. ``global-signatures`` emits TWO artifacts: the
        ``IsDefaultEntryForModel == "Yes"`` filtered table (primary, one row
        per model — uniqueness enforced) and the unfiltered table (preserved,
        never discarded). The provenance record is an ``imported_artifact``
        chained to this adapter's UNPINNED ``source_dataset`` record.
        """
        spec = self._spec_for(dataset_id)
        manifest = _unpinned_by_name()[spec.filename]
        src = source_path if source_path is not None else self.raw_dir / spec.filename
        if src.is_dir():
            src = src / spec.filename
        if not src.is_file():
            raise FileNotFoundError(
                f"raw file for depmap-26q1-unpinned dataset {dataset_id!r} not found: "
                f"{src}. This UNPINNED release cannot be downloaded programmatically "
                f"(signed URLs expire); acquire it per {ADR_0008_PATH} (Track 2)."
            )
        actual_md5 = _md5_file(src)
        if actual_md5 != manifest.md5:
            raise ChecksumMismatchError(
                f"raw file {src} has md5 {actual_md5}, expected the server-etag-"
                f"verified value {manifest.md5} ({RELEASE_26Q1_LABEL}); refusing "
                "to import unverified data"
            )

        out_dir = dest_dir if dest_dir is not None else self.processed_dir
        transformations = ["read CSV with pandas defaults"]
        output_paths: list[Path]
        filter_parameters: dict[str, int] = {}
        if spec.mode == "modelid-index":
            frame = pd.read_csv(src, index_col=0)
            frame.index.name = _MODEL_ID_COLUMN
            frame = frame.reset_index()
            transformations.append(
                "unnamed first CSV column read as row index and emitted as 'ModelID' "
                "column; remaining columns kept exactly as published"
            )
            frames: list[tuple[Path, pd.DataFrame]] = [(out_dir / spec.parquet_name, frame)]
        elif spec.mode == "plain":
            frame = pd.read_csv(src)
            transformations.append("all columns kept exactly as published")
            frames = [(out_dir / spec.parquet_name, frame)]
        else:  # global-signatures
            full = pd.read_csv(src, index_col=0).reset_index(drop=True)
            transformations.append(
                "unnamed first CSV column (positional row index) dropped; all "
                "published columns kept"
            )
            for column in (_DEFAULT_ENTRY_COLUMN, _MODEL_ID_COLUMN):
                if column not in full.columns:
                    raise ChecksumMismatchError(
                        f"{spec.filename} is missing the expected column {column!r}; "
                        f"got {list(full.columns)[:8]} — refusing to import a file "
                        "whose schema does not match the verified acquisition record"
                    )
            filtered = full.loc[full[_DEFAULT_ENTRY_COLUMN] == _DEFAULT_ENTRY_VALUE].reset_index(
                drop=True
            )
            n_duplicate = int(filtered[_MODEL_ID_COLUMN].duplicated().sum())
            if n_duplicate:
                raise ChecksumMismatchError(
                    f"{spec.filename}: {_DEFAULT_ENTRY_COLUMN} == "
                    f"{_DEFAULT_ENTRY_VALUE!r} left {n_duplicate} duplicate ModelID "
                    "row(s); the default-entry filter must recover one row per "
                    "model — refusing to import an ambiguous table"
                )
            transformations.append(
                f"primary artifact filtered to {_DEFAULT_ENTRY_COLUMN} == "
                f"{_DEFAULT_ENTRY_VALUE!r} (one row per model, uniqueness "
                "enforced); unfiltered table preserved as "
                f"{_SIGNATURES_UNFILTERED_PARQUET}"
            )
            filter_parameters = {
                "n_rows_unfiltered": int(full.shape[0]),
                "n_rows_default_entry": int(filtered.shape[0]),
                "n_unique_model_ids": int(filtered[_MODEL_ID_COLUMN].nunique()),
            }
            frames = [
                (out_dir / spec.parquet_name, filtered),
                (out_dir / _SIGNATURES_UNFILTERED_PARQUET, full),
            ]
        transformations.append("written as Parquet via lantern.storage.parquet")

        output_paths = []
        for out_path, out_frame in frames:
            write_parquet(
                out_frame,
                out_path,
                metadata={
                    "lantern.dataset_id": dataset_id,
                    "lantern.dataset_release": RELEASE_26Q1_LABEL,
                    "lantern.provenance_class": "unpinned-cross-check (ADR-0008 Track 2)",
                    "lantern.source_file": spec.filename,
                    "lantern.source_md5": actual_md5,
                    "lantern.source_md5_provenance": _CHECKSUM_PROVENANCE_NOTE,
                    "lantern.canonical_object_path": manifest.canonical_object_path,
                },
            )
            output_paths.append(out_path)

        primary = frames[0][1]
        source = self.provenance()
        imported = ProvenanceRecord(
            kind="imported_artifact",
            name=f"depmap-26q1-unpinned-{dataset_id}-import",
            description=(
                f"Parquet import of {spec.filename} ({RELEASE_26Q1_LABEL}); "
                "md5-verified against the server-etag-verified acquisition "
                "manifest (no publisher checksum exists). UNPINNED cross-check "
                "data per ADR-0008 Track 2."
            ),
            source_name="DepMap",
            source_url=f"gs://{GCS_BUCKET}/{manifest.canonical_object_path}",
            dataset_release=RELEASE_26Q1_LABEL,
            checksum_sha256=sha256_file(output_paths[0]),
            input_ids=[source.id],
            parameters={
                "dataset_id": dataset_id,
                "provenance_class": "unpinned-cross-check (ADR-0008 Track 2)",
                "source_file": spec.filename,
                "source_md5": actual_md5,
                "source_md5_provenance": _CHECKSUM_PROVENANCE_NOTE,
                "source_size_bytes": src.stat().st_size,
                "output_files": [path.name for path in output_paths],
                "n_rows": int(primary.shape[0]),
                "n_columns": int(primary.shape[1]),
                "transformations": transformations,
                **filter_parameters,
            },
            software=collect_software_versions("pandas", "pyarrow"),
        )
        return ImportResult(
            output_paths=output_paths,
            provenance=imported,
            details={
                "dataset_id": dataset_id,
                "source_file": str(src),
                "source_md5": actual_md5,
                "n_rows": int(primary.shape[0]),
                "n_columns": int(primary.shape[1]),
                "source_provenance_id": source.id,
            },
        )
