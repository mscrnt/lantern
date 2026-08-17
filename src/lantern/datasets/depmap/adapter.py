"""DepMap dataset adapter — pinned to the DepMap Public 24Q4 release.

Implements download (md5-verified, idempotent) and Parquet import for the four
files LANTERN's wrn-msi-chan2019 reproduction study needs, plus the release
README. The release is pinned to a Figshare version DOI per the Data Release
Policy in CLAUDE.md; every manifest value below (URLs, md5s, sizes) was
recorded verbatim from the real retrieval and the Figshare-published checksums,
never guessed.

Raw files are never modified after download: a checksum mismatch always raises
:class:`ChecksumMismatchError` and never silently overwrites or re-fetches.
"""

from __future__ import annotations

import hashlib
import urllib.request
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

import pandas as pd

from lantern.datasets.base import (
    AdapterMetadata,
    DatasetAdapter,
    DatasetInfo,
    ImportResult,
)
from lantern.datasets.registry import register_adapter
from lantern.provenance import ProvenanceRecord, collect_software_versions, sha256_file
from lantern.storage.parquet import write_parquet

RELEASE: Final = "DepMap Public 24Q4"
FIGSHARE_ARTICLE: Final = 27993248
DOI: Final = "10.25452/figshare.plus.27993248.v1"
LICENSE: Final = "CC BY 4.0"

_RAW_SUBDIR: Final = "depmap-public-24q4"
_PROCESSED_SUBDIR: Final = "24q4"
_RETRIEVAL_FILENAME: Final = "RETRIEVAL.txt"
_MODEL_ID_COLUMN: Final = "ModelID"
_CHUNK_SIZE: Final = 1024 * 1024  # 1 MiB
_DOWNLOAD_TIMEOUT_S: Final = 600.0


class ChecksumMismatchError(RuntimeError):
    """A file's md5 does not match the pinned manifest.

    Raised instead of ever silently overwriting or importing the mismatched
    file; the message names the file, the expected md5, and the actual md5.
    """


@dataclass(frozen=True)
class PinnedFile:
    """One file of the pinned release: filename, ndownloader URL, md5, size."""

    filename: str
    url: str
    md5: str
    size_bytes: int


#: Pinned manifest for Figshare article 27993248 (DOI 10.25452/figshare.plus.27993248.v1,
#: CC BY 4.0). md5s and sizes match the Figshare-published values; URLs recorded
#: verbatim from the real retrieval (see RETRIEVAL.txt beside the raw files).
PINNED_FILES: Final[tuple[PinnedFile, ...]] = (
    PinnedFile(
        filename="CRISPRGeneEffect.csv",
        url="https://ndownloader.figshare.com/files/51064667",
        md5="6edf7ade09b9b34199210b559d4745d3",
        size_bytes=428678699,
    ),
    PinnedFile(
        filename="Model.csv",
        url="https://ndownloader.figshare.com/files/51065297",
        md5="675210d17675f3517b0ce39a3c274f16",
        size_bytes=645696,
    ),
    PinnedFile(
        filename="OmicsSomaticMutationsMatrixHotspot.csv",
        url="https://ndownloader.figshare.com/files/51065750",
        md5="a5aeb1deef897ead3c955c372148d840",
        size_bytes=4210723,
    ),
    PinnedFile(
        filename="OmicsSignatures.csv",
        url="https://ndownloader.figshare.com/files/51065726",
        md5="14bdb13656a584dab52e2959a1e11c5a",
        size_bytes=131912,
    ),
    PinnedFile(
        filename="README.txt",
        url="https://ndownloader.figshare.com/files/51065795",
        md5="54628c15a10b9ff6536db245cfed5231",
        size_bytes=43103,
    ),
)


@dataclass(frozen=True)
class _DatasetSpec:
    """Maps a dataset id to its raw CSV, output Parquet name, and read shape."""

    dataset_id: str
    filename: str
    parquet_name: str
    title: str
    description: str
    unnamed_modelid_index: bool  # first CSV column is an unnamed ModelID index


_DATASET_SPECS: Final[tuple[_DatasetSpec, ...]] = (
    _DatasetSpec(
        dataset_id="crispr-gene-effect",
        filename="CRISPRGeneEffect.csv",
        parquet_name="crispr_gene_effect.parquet",
        title="CRISPR gene effect (Chronos)",
        description=(
            "Chronos gene-effect matrix; rows=ModelID (ACH-xxxxxx), wide columns "
            "'SYMBOL (entrez)' kept exactly as published."
        ),
        unnamed_modelid_index=True,
    ),
    _DatasetSpec(
        dataset_id="model",
        filename="Model.csv",
        parquet_name="model.parquet",
        title="Cell-line model metadata",
        description=(
            "Model metadata keyed by the ModelID column (incl. CCLEName and "
            "OncotreeLineage); all columns kept as published."
        ),
        unnamed_modelid_index=False,
    ),
    _DatasetSpec(
        dataset_id="omics-signatures",
        filename="OmicsSignatures.csv",
        parquet_name="omics_signatures.parquet",
        title="Omics signature scores",
        description=(
            "Per-model signature scores (incl. MSIScore); rows=ModelID as an "
            "unnamed index column in the CSV."
        ),
        unnamed_modelid_index=True,
    ),
    _DatasetSpec(
        dataset_id="hotspot-mutations",
        filename="OmicsSomaticMutationsMatrixHotspot.csv",
        parquet_name="hotspot_mutations.parquet",
        title="Hotspot somatic mutation matrix",
        description=(
            "Hotspot mutation indicator matrix; rows=ModelID, wide columns "
            "'SYMBOL (entrez)' kept exactly as published."
        ),
        unnamed_modelid_index=True,
    ),
)


def _pinned_by_name() -> dict[str, PinnedFile]:
    """Index the current pinned manifest by filename (module global at call time)."""
    return {pinned.filename: pinned for pinned in PINNED_FILES}


def _md5_file(path: Path) -> str:
    """Return the lowercase hex md5 of the file's bytes (1 MiB chunked read)."""
    digest = hashlib.md5()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def _read_retrieval_info(path: Path) -> dict[str, str]:
    """Parse a ``key=value`` RETRIEVAL.txt into a dict (malformed lines skipped)."""
    info: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or "=" not in line:
            continue
        key, _, value = line.partition("=")
        info[key.strip()] = value.strip()
    return info


def _parse_retrieved_at(value: str | None) -> datetime | None:
    """Parse an ISO 8601 timestamp; return ``None`` rather than guessing on failure."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


@register_adapter
class DepMapAdapter(DatasetAdapter):
    """DepMap portal adapter pinned to the DepMap Public 24Q4 release.

    ``download`` verifies existing files against the pinned md5s, fetches only
    missing ones, and never overwrites a mismatched file. ``import_data``
    verifies the source md5 and writes one Parquet per dataset with a full
    ``source_dataset -> imported_artifact`` provenance chain.
    """

    name = "depmap"

    def __init__(self, data_root: Path) -> None:
        """Create the adapter; the source provenance record is cached per instance."""
        super().__init__(data_root)
        self._source_record: ProvenanceRecord | None = None

    @property
    def raw_dir(self) -> Path:
        """Raw release directory: ``data/raw/depmap/depmap-public-24q4/``."""
        return self.data_root / "raw" / self.name / _RAW_SUBDIR

    @property
    def processed_dir(self) -> Path:
        """Import output directory: ``data/processed/depmap/24q4/``."""
        return self.data_root / "processed" / self.name / _PROCESSED_SUBDIR

    def metadata(self) -> AdapterMetadata:
        """Return the DepMap source description with the verified release citation."""
        return AdapterMetadata(
            source_name="DepMap",
            homepage_url="https://depmap.org",
            description=(
                f"Pinned to the {RELEASE} release (Figshare article {FIGSHARE_ARTICLE}, "
                f"DOI {DOI}, {LICENSE}). Provides the Chronos CRISPR gene-effect "
                "matrix, cell-line model metadata, omics signature scores (incl. "
                "MSIScore), and the hotspot somatic mutation matrix."
            ),
            citation_hint=(
                f"{RELEASE}, Figshare article {FIGSHARE_ARTICLE}, DOI {DOI} ({LICENSE})"
            ),
        )

    def version(self) -> str | None:
        """Return the pinned release string ``"DepMap Public 24Q4"``."""
        return RELEASE

    def available_datasets(self) -> list[DatasetInfo]:
        """Enumerate the four importable datasets of the pinned release."""
        return [
            DatasetInfo(
                dataset_id=spec.dataset_id,
                title=spec.title,
                description=spec.description,
                release=RELEASE,
                formats=["csv", "parquet"],
            )
            for spec in _DATASET_SPECS
        ]

    def provenance(self) -> ProvenanceRecord:
        """Return the ``source_dataset`` record for the pinned release.

        Cached per adapter instance so every ``import_data`` provenance record
        chains to one stable source id. Retrieval info is read from
        ``RETRIEVAL.txt`` beside the raw files when present; unknown values
        stay ``None``.
        """
        if self._source_record is None:
            retrieval_path = self.raw_dir / _RETRIEVAL_FILENAME
            retrieval: dict[str, str] | None = None
            if retrieval_path.is_file():
                retrieval = _read_retrieval_info(retrieval_path)
            retrieved_at = _parse_retrieved_at(
                retrieval.get("retrieved_at_utc") if retrieval else None
            )
            self._source_record = ProvenanceRecord(
                kind="source_dataset",
                name="depmap-public-24q4",
                description=(
                    f"{RELEASE} release files pinned to Figshare article "
                    f"{FIGSHARE_ARTICLE} (version DOI {DOI}, {LICENSE}); per-file "
                    "md5s match the Figshare-published values."
                ),
                source_name="DepMap",
                source_url=f"https://doi.org/{DOI}",
                dataset_release=RELEASE,
                retrieved_at=retrieved_at,
                parameters={
                    "figshare_article": FIGSHARE_ARTICLE,
                    "doi": DOI,
                    "license": LICENSE,
                    "files": [asdict(pinned) for pinned in PINNED_FILES],
                    "retrieval": retrieval,
                },
                software=collect_software_versions("pandas", "pyarrow"),
            )
        return self._source_record

    def download(self, dataset_id: str, dest: Path | None = None) -> Path:
        """Ensure the whole pinned release is present and md5-verified in ``dest``.

        The release is handled as a unit (one Figshare article): existing files
        are md5-verified and skipped; only missing files are fetched, so the
        call is idempotent. An existing file whose md5 mismatches the manifest
        raises :class:`ChecksumMismatchError` and is never overwritten. When at
        least one file was fetched and no ``RETRIEVAL.txt`` exists yet, one is
        written recording the retrieval time and URLs. Returns the directory.
        """
        self._spec_for(dataset_id)  # validate the id; the release downloads as a unit
        dest_dir = dest if dest is not None else self.raw_dir
        dest_dir.mkdir(parents=True, exist_ok=True)
        fetched: list[str] = []
        for pinned in PINNED_FILES:
            path = dest_dir / pinned.filename
            if path.exists():
                actual = _md5_file(path)
                if actual != pinned.md5:
                    raise ChecksumMismatchError(
                        f"existing file {path} has md5 {actual}, expected {pinned.md5} "
                        f"({RELEASE}); refusing to overwrite — investigate or remove it"
                    )
                continue
            self._fetch(pinned, path)
            fetched.append(pinned.filename)
        retrieval_path = dest_dir / _RETRIEVAL_FILENAME
        if fetched and not retrieval_path.exists():
            self._write_retrieval_file(retrieval_path)
        return dest_dir

    def _fetch(self, pinned: PinnedFile, dest_path: Path) -> None:
        """Stream one pinned file to disk, verify its md5, then move into place.

        Downloads to a ``.part`` temp file; on md5 mismatch the temp file is
        deleted and :class:`ChecksumMismatchError` raised, so a bad transfer
        never lands at the destination path.
        """
        tmp_path = dest_path.with_name(dest_path.name + ".part")
        request = urllib.request.Request(  # redirects followed by the default opener
            pinned.url, headers={"User-Agent": "lantern-depmap-adapter"}
        )
        with (
            urllib.request.urlopen(request, timeout=_DOWNLOAD_TIMEOUT_S) as response,
            tmp_path.open("wb") as out,
        ):
            while chunk := response.read(_CHUNK_SIZE):
                out.write(chunk)
        actual_md5 = _md5_file(tmp_path)
        actual_size = tmp_path.stat().st_size
        if actual_md5 != pinned.md5:
            tmp_path.unlink()
            raise ChecksumMismatchError(
                f"downloaded {pinned.filename} from {pinned.url} has md5 {actual_md5} "
                f"({actual_size} bytes), expected {pinned.md5} ({pinned.size_bytes} "
                f"bytes); temp file removed, nothing overwritten"
            )
        tmp_path.replace(dest_path)

    def _write_retrieval_file(self, path: Path) -> None:
        """Record retrieval time, release pin, and URLs in ``RETRIEVAL.txt``."""
        now_utc = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines = [
            f"retrieved_at_utc={now_utc}",
            f"release={RELEASE}",
            f"figshare_article={FIGSHARE_ARTICLE}",
            f"doi={DOI}",
            f"license={LICENSE}",
        ]
        lines.extend(f"url[{pinned.filename}]={pinned.url}" for pinned in PINNED_FILES)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def _spec_for(self, dataset_id: str) -> _DatasetSpec:
        """Return the spec for ``dataset_id``; raise ``ValueError`` listing the ids."""
        for spec in _DATASET_SPECS:
            if spec.dataset_id == dataset_id:
                return spec
        available = ", ".join(spec.dataset_id for spec in _DATASET_SPECS)
        raise ValueError(f"unknown depmap dataset id {dataset_id!r}; available: {available}")

    def import_data(
        self,
        dataset_id: str,
        source_path: Path | None = None,
        *,
        dest_dir: Path | None = None,
    ) -> ImportResult:
        """Verify the raw CSV's md5, normalize to Parquet, and emit provenance.

        For matrix files whose first CSV column is an unnamed ModelID index,
        the index is emitted as an explicit ``ModelID`` column; wide gene
        columns are kept exactly as published (``'SYMBOL (entrez)'``). No
        values are transformed. The returned provenance is an
        ``imported_artifact`` record (real sha256 of the Parquet) chained via
        ``input_ids`` to this adapter's ``source_dataset`` record.
        """
        spec = self._spec_for(dataset_id)
        pinned = _pinned_by_name()[spec.filename]
        src = source_path if source_path is not None else self.raw_dir / spec.filename
        if src.is_dir():
            src = src / spec.filename
        if not src.is_file():
            raise FileNotFoundError(
                f"raw file for depmap dataset {dataset_id!r} not found: {src}; run download first"
            )
        actual_md5 = _md5_file(src)
        if actual_md5 != pinned.md5:
            raise ChecksumMismatchError(
                f"raw file {src} has md5 {actual_md5}, expected {pinned.md5} "
                f"({RELEASE}); refusing to import unverified data"
            )

        transformations = ["read CSV with pandas defaults"]
        if spec.unnamed_modelid_index:
            frame = pd.read_csv(src, index_col=0)
            frame.index.name = _MODEL_ID_COLUMN
            frame = frame.reset_index()
            transformations.append(
                "unnamed first CSV column read as row index and emitted as 'ModelID' "
                "column; remaining columns kept exactly as published"
            )
        else:
            frame = pd.read_csv(src)
            transformations.append("all columns kept exactly as published")
        transformations.append("written as Parquet via lantern.storage.parquet")

        out_dir = dest_dir if dest_dir is not None else self.processed_dir
        out_path = out_dir / spec.parquet_name
        write_parquet(
            frame,
            out_path,
            metadata={
                "lantern.dataset_id": dataset_id,
                "lantern.dataset_release": RELEASE,
                "lantern.doi": DOI,
                "lantern.license": LICENSE,
                "lantern.source_file": spec.filename,
                "lantern.source_md5": actual_md5,
            },
        )

        source = self.provenance()
        imported = ProvenanceRecord(
            kind="imported_artifact",
            name=f"depmap-24q4-{dataset_id}-import",
            description=(
                f"Parquet import of {spec.filename} ({RELEASE}); md5-verified "
                "against the pinned manifest, values unchanged."
            ),
            source_name="DepMap",
            source_url=pinned.url,
            dataset_release=RELEASE,
            checksum_sha256=sha256_file(out_path),
            input_ids=[source.id],
            parameters={
                "dataset_id": dataset_id,
                "source_file": spec.filename,
                "source_md5": actual_md5,
                "source_size_bytes": src.stat().st_size,
                "output_file": spec.parquet_name,
                "n_rows": int(frame.shape[0]),
                "n_columns": int(frame.shape[1]),
                "transformations": transformations,
            },
            software=collect_software_versions("pandas", "pyarrow"),
        )
        return ImportResult(
            output_paths=[out_path],
            provenance=imported,
            details={
                "dataset_id": dataset_id,
                "source_file": str(src),
                "source_md5": actual_md5,
                "n_rows": int(frame.shape[0]),
                "n_columns": int(frame.shape[1]),
                "source_provenance_id": source.id,
            },
        )
