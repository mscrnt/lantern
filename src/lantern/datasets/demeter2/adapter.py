"""DEMETER2 v6 RNAi dependency adapter — pinned DRIVE-screen files.

Pinned release: Figshare article 6025238, DOI 10.6084/m9.figshare.6025238.v6,
license CC BY 4.0. The three pinned DRIVE files are byte-identical (same
Figshare file ids and md5s) to the v4 archive cited by Chan et al. 2019
(DOI 10.6084/m9.figshare.6025238.v4), so analyses built on them carry zero
data-version delta relative to that paper's DRIVE arm. Citation:
McFarland et al. 2018, Nat Commun 9:4610, DOI 10.1038/s41467-018-06916-5,
PMID 30389920.

The raw gene-dependency CSV is genes (rows, 'SYMBOL (entrez)') x CCLE
cell-line names (columns) — transposed relative to the DepMap layout.
``import_data`` transposes it to cell-line rows (column ``CCLE_ID``) x
'SYMBOL (entrez)' gene columns; joining to DepMap ``ModelID`` goes through
``Model.csv`` ``CCLEName`` downstream.
"""

from __future__ import annotations

import shutil
import urllib.request
from pathlib import Path

import pandas as pd

from lantern.datasets.base import (
    AdapterMetadata,
    DatasetAdapter,
    DatasetInfo,
    ImportResult,
)
from lantern.datasets.manifest import (
    ChecksumMismatchError,
    ManifestFile,
    read_retrieved_at,
    verify_md5,
)
from lantern.datasets.registry import register_adapter
from lantern.provenance import ProvenanceRecord, collect_software_versions, sha256_file

_RELEASE = "v6"
_DIRNAME = "demeter2-v6"
_DATASET_ID = "d2-drive"
_FIGSHARE_ARTICLE = "6025238"
_DOI = "10.6084/m9.figshare.6025238.v6"
_DOI_CITED_BY_CHAN = "10.6084/m9.figshare.6025238.v4"
_LICENSE = "CC BY 4.0"
_CITATION = (
    "McFarland et al. 2018, Nat Commun 9:4610, DOI 10.1038/s41467-018-06916-5, PMID 30389920"
)

_GENE_DEP_FILENAME = "D2_DRIVE_gene_dep_scores.csv"
_CL_DATA_FILENAME = "D2_DRIVE_CL_data.csv"
_SAMPLE_INFO_FILENAME = "sample_info.csv"

_FILES: tuple[ManifestFile, ...] = (
    ManifestFile(
        filename=_GENE_DEP_FILENAME,
        url="https://ndownloader.figshare.com/files/11489693",
        md5="69b13ed329a027cad2d28166e1af20b0",
        size_bytes=58652780,
    ),
    ManifestFile(
        filename=_CL_DATA_FILENAME,
        url="https://ndownloader.figshare.com/files/11489684",
        md5="62d90078ec8815a3a9b554496799d5fa",
        size_bytes=43938,
    ),
    ManifestFile(
        filename=_SAMPLE_INFO_FILENAME,
        url="https://ndownloader.figshare.com/files/11489717",
        md5="5e563f94ef9ba26c86bfefe9ea62eff7",
        size_bytes=76352,
    ),
)


def _fetch(url: str, dest: Path) -> None:
    """Stream ``url`` to ``dest`` (network access; module-level so tests can stub it)."""
    with urllib.request.urlopen(url) as response, dest.open("wb") as handle:
        shutil.copyfileobj(response, handle)


@register_adapter
class Demeter2Adapter(DatasetAdapter):
    """Adapter for the pinned DEMETER2 v6 DRIVE RNAi dependency files.

    ``download`` is idempotent: files already on disk are md5-verified and
    kept, missing files are fetched and md5-verified before being accepted.
    ``import_data`` md5-gates the raw files (default on), transposes the
    gene-dependency matrix to cell-line rows, and writes Parquet plus a
    provenance chain ``source_dataset -> imported_artifact``.
    """

    name = "demeter2"

    def __init__(self, data_root: Path, *, verify_checksums: bool = True) -> None:
        """Create the adapter; ``verify_checksums=False`` is for tiny test fixtures only."""
        super().__init__(data_root)
        self.verify_checksums = verify_checksums
        self._source_record: ProvenanceRecord | None = None

    @property
    def raw_dir(self) -> Path:
        """Raw directory pinned by the study contract: ``data/raw/demeter2-v6/``."""
        return self.data_root / "raw" / _DIRNAME

    @property
    def processed_dir(self) -> Path:
        """Import output directory: ``data/processed/demeter2-v6/``."""
        return self.data_root / "processed" / _DIRNAME

    def version(self) -> str | None:
        """Return ``"v6"``: the pinned Figshare article version of DEMETER2 Data."""
        return _RELEASE

    def metadata(self) -> AdapterMetadata:
        """Return the DEMETER2 source description with the verified citation."""
        return AdapterMetadata(
            source_name="DEMETER2 (Figshare article 6025238)",
            homepage_url=f"https://doi.org/{_DOI}",
            description=(
                "DEMETER2 v6 RNAi gene-dependency estimates; pinned files cover the "
                "DRIVE screen (gene dependency scores, cell-line fit data, sample "
                "info). The DRIVE files are byte-identical (same Figshare file ids "
                "and md5s) to the v4 archive cited by Chan et al. 2019. "
                f"License: {_LICENSE}."
            ),
            citation_hint=_CITATION,
        )

    def available_datasets(self) -> list[DatasetInfo]:
        """Return the single pinned DRIVE dataset."""
        return [
            DatasetInfo(
                dataset_id=_DATASET_ID,
                title="DEMETER2 v6 — DRIVE RNAi gene dependency (D2 scores)",
                description=(
                    "Three pinned files: D2_DRIVE_gene_dep_scores.csv (genes x 397 "
                    "CCLE cell-line names; transposed to cell-line rows on import), "
                    "D2_DRIVE_CL_data.csv, sample_info.csv."
                ),
                release=_RELEASE,
                formats=["csv"],
            )
        ]

    def provenance(self) -> ProvenanceRecord:
        """Return the cached ``source_dataset`` record for the pinned v6 release.

        ``retrieved_at`` is read from ``RETRIEVAL.txt`` in :attr:`raw_dir` when
        present, else honestly ``None``.
        """
        if self._source_record is None:
            self._source_record = ProvenanceRecord(
                kind="source_dataset",
                name="demeter2-v6-drive",
                description=(
                    "DEMETER2 v6 RNAi gene-dependency estimates, DRIVE screen files. "
                    "Byte-identical (same Figshare file ids and md5s) to the v4 "
                    "archive cited by Chan et al. 2019 "
                    f"(DOI {_DOI_CITED_BY_CHAN}). License: {_LICENSE}."
                ),
                source_name="DEMETER2 (Figshare article 6025238)",
                source_url=f"https://doi.org/{_DOI}",
                dataset_release=_RELEASE,
                retrieved_at=read_retrieved_at(self.raw_dir),
                parameters={
                    "figshare_article": _FIGSHARE_ARTICLE,
                    "doi": _DOI,
                    "doi_cited_by_chan": _DOI_CITED_BY_CHAN,
                    "license": _LICENSE,
                    "citation": _CITATION,
                    "files": [
                        {
                            "filename": entry.filename,
                            "url": entry.url,
                            "md5": entry.md5,
                            "size_bytes": entry.size_bytes,
                        }
                        for entry in _FILES
                    ],
                },
                software=collect_software_versions("pandas", "pyarrow"),
            )
        return self._source_record

    def _require_dataset_id(self, dataset_id: str) -> None:
        if dataset_id != _DATASET_ID:
            raise ValueError(
                f"unknown demeter2 dataset id {dataset_id!r}; available: {_DATASET_ID}"
            )

    def download(self, dataset_id: str, dest: Path | None = None) -> Path:
        """Idempotently fetch the pinned files into ``dest`` (default :attr:`raw_dir`).

        Existing files are md5-verified first — a mismatch raises
        :class:`ChecksumMismatchError` before any network access. Only missing
        files are fetched; each download is md5-verified before being accepted
        (partial files are removed on mismatch). Raw files are never modified.
        """
        self._require_dataset_id(dataset_id)
        dest_dir = dest if dest is not None else self.raw_dir
        dest_dir.mkdir(parents=True, exist_ok=True)

        missing: list[ManifestFile] = []
        for entry in _FILES:
            path = dest_dir / entry.filename
            if path.is_file():
                verify_md5(path, entry.md5, context=f"demeter2 raw file {entry.filename}")
            else:
                missing.append(entry)

        for entry in missing:
            part = dest_dir / (entry.filename + ".part")
            _fetch(entry.url, part)
            try:
                verify_md5(part, entry.md5, context=f"demeter2 download {entry.filename}")
            except ChecksumMismatchError:
                part.unlink(missing_ok=True)
                raise
            part.replace(dest_dir / entry.filename)
        return dest_dir

    def import_data(
        self,
        dataset_id: str,
        source_path: Path | None = None,
        *,
        dest_dir: Path | None = None,
    ) -> ImportResult:
        """Normalize the pinned DRIVE files to Parquet under ``dest_dir``.

        Writes ``drive_gene_dep_scores.parquet`` (transposed to cell-line rows,
        column ``CCLE_ID``, gene columns keep their 'SYMBOL (entrez)' names),
        ``drive_cl_data.parquet``, and ``sample_info.parquet``. Raw files are
        md5-gated first unless ``verify_checksums`` was disabled (fixtures).
        """
        self._require_dataset_id(dataset_id)
        src_dir = source_path if source_path is not None else self.raw_dir
        for entry in _FILES:
            path = src_dir / entry.filename
            if not path.is_file():
                raise FileNotFoundError(
                    f"demeter2 raw file missing: {path} (run the demeter2 download first)"
                )
            if self.verify_checksums:
                verify_md5(path, entry.md5, context=f"demeter2 raw file {entry.filename}")

        out_dir = dest_dir if dest_dir is not None else self.processed_dir
        out_dir.mkdir(parents=True, exist_ok=True)

        # Raw orientation is genes (rows) x CCLE names (columns): transpose to
        # cell-line rows so the layout matches DepMap gene-effect matrices.
        scores = (
            pd.read_csv(src_dir / _GENE_DEP_FILENAME, index_col=0)
            .transpose()
            .rename_axis("CCLE_ID")
            .reset_index()
        )
        scores_path = out_dir / "drive_gene_dep_scores.parquet"
        scores.to_parquet(scores_path, index=False)

        cl_data = (
            pd.read_csv(src_dir / _CL_DATA_FILENAME, index_col=0)
            .rename_axis("CCLE_ID")
            .reset_index()
        )
        cl_data_path = out_dir / "drive_cl_data.parquet"
        cl_data.to_parquet(cl_data_path, index=False)

        sample_info = pd.read_csv(src_dir / _SAMPLE_INFO_FILENAME)
        sample_info_path = out_dir / "sample_info.parquet"
        sample_info.to_parquet(sample_info_path, index=False)

        n_cell_lines = int(scores.shape[0])
        n_genes = int(scores.shape[1] - 1)
        output_paths = [scores_path, cl_data_path, sample_info_path]
        output_sha256 = {path.name: sha256_file(path) for path in output_paths}

        source = self.provenance()
        imported = ProvenanceRecord(
            kind="imported_artifact",
            name="demeter2-v6-drive-import",
            description=(
                "Parquet import of the pinned DEMETER2 v6 DRIVE files. The "
                "gene-dependency matrix is transposed from the raw genes-x-lines "
                "CSV to cell-line rows (column 'CCLE_ID') x 'SYMBOL (entrez)' "
                "gene columns to match the DepMap orientation."
            ),
            source_name="DEMETER2 (Figshare article 6025238)",
            dataset_release=_RELEASE,
            checksum_sha256=sha256_file(scores_path),
            input_ids=[source.id],
            parameters={
                "dataset_id": dataset_id,
                "transformation": (
                    "transpose genes-x-lines -> lines-x-genes; index promoted to 'CCLE_ID' column"
                ),
                "checksum_verified": self.verify_checksums,
                "n_cell_lines": n_cell_lines,
                "n_genes": n_genes,
                "output_files": [path.name for path in output_paths],
                "output_sha256": output_sha256,
            },
            software=collect_software_versions("pandas", "pyarrow"),
        )
        return ImportResult(
            output_paths=output_paths,
            provenance=imported,
            details={
                "n_cell_lines": n_cell_lines,
                "n_genes": n_genes,
                "n_cl_data_rows": int(cl_data.shape[0]),
                "n_sample_info_rows": int(sample_info.shape[0]),
                "orientation": "rows=CCLE_ID cell lines, columns='SYMBOL (entrez)' genes",
                "source_provenance_id": source.id,
                "output_sha256": output_sha256,
            },
        )
