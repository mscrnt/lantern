"""MSI-status label adapter — vendored Chan 2019 and Ghandi 2019 supplements.

The MSI labels are the ORIGINAL instrument of the wrn-msi-chan2019 study (no
substitution): Chan et al. 2019 Supplementary Table 1 (keyed by ``CCLE_ID``,
column ``CCLE_MSI`` in {MSI, MSS, indeterminate, NA}, plus per-line WRN
dependency scores) and the upstream same-instrument record Ghandi et al. 2019
CCLE Supplementary Table 7 (``CCLE.MSI.call`` in {inferred-MSI, inferred-MSS,
undetermined}, carrying ``depMapID`` for a direct ModelID join).

Citations (verified):
  * Chan EM et al., Nature 568(7753):551-556, 2019,
    DOI 10.1038/s41586-019-1102-x, PMID 30971823, PMCID PMC6580861.
  * Ghandi et al. 2019, Nature 569:503-508, PMCID PMC6697103.

Both files are NIHMS author-manuscript supplements vendored manually (PMC
gates downloads behind a JavaScript proof-of-work; see the ``RETRIEVAL.txt``
sidecars). License note: research use with citation; do not redistribute.
The supplements have no versioned release, so ``version()`` returns an
md5-anchored identifier — never an invented release string.

Numeric columns contain literal ``'NA'`` strings; parsing is defensive:
``'NA'`` becomes missing in numeric/boolean columns but survives verbatim as
a category level in text columns such as ``CCLE_MSI``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from lantern.datasets.base import (
    AdapterMetadata,
    DatasetAdapter,
    DatasetInfo,
    ImportResult,
)
from lantern.datasets.manifest import read_retrieved_at, verify_md5
from lantern.datasets.registry import register_adapter
from lantern.provenance import ProvenanceRecord, collect_software_versions, sha256_file

_DATASET_ID = "msi-labels"
_PROCESSED_DIRNAME = "msi-labels"

_CHAN_CITATION = (
    "Chan EM et al., Nature 568(7753):551-556, 2019, "
    "DOI 10.1038/s41586-019-1102-x, PMID 30971823, PMCID PMC6580861"
)
_GHANDI_CITATION = "Ghandi et al. 2019, Nature 569:503-508, PMCID PMC6697103"
_LICENSE_NOTE = (
    "NIHMS author-manuscript supplement; research use with citation; do not redistribute"
)
_RETRIEVAL_METHOD = (
    "Vendored via Playwright browser session (PMC supplement gated by JS "
    "proof-of-work); see RETRIEVAL.txt in the raw directory"
)


@dataclass(frozen=True)
class _VendoredSupplement:
    """One vendored supplement file: location under ``data/raw/``, pins, and sheet."""

    subdir: str
    filename: str
    origin_url: str
    md5: str
    size_bytes: int
    sheet: str


_CHAN = _VendoredSupplement(
    subdir="chan2019-supplements",
    filename="Chan2019_Supp_Table_1.xlsx",
    origin_url=(
        "https://pmc.ncbi.nlm.nih.gov/articles/instance/6580861/bin/"
        "NIHMS1522798-supplement-Supp_Table_1.xlsx"
    ),
    md5="1adc34ee627e038e7c54f6cbe1f375dd",
    size_bytes=246004,
    sheet="Supplementary Table 1",
)
_GHANDI = _VendoredSupplement(
    subdir="ccle2019-supplements",
    filename="Ghandi2019_Suppl_Table_7.xlsx",
    origin_url=(
        "https://pmc.ncbi.nlm.nih.gov/articles/instance/6697103/bin/"
        "NIHMS1032762-supplement-Suppl_Table_7.xlsx"
    ),
    md5="bddcc7a1dbbf59f1e374eafeadadcfb0",
    size_bytes=107027,
    sheet="MSI calls",
)

# Literal strings treated as missing-value markers in numeric/boolean columns.
# The real Chan sheet uses 'NA' in most columns and 'NaN' in avg_WRN_dep.
_MISSING_TOKENS = ("NA", "NaN", "")
_NA_POLICY = (
    "literal 'NA'/'NaN' treated as missing in numeric and boolean columns; "
    "preserved verbatim as the string 'NA' in text columns (e.g. CCLE_MSI, GDSC_MSI)"
)


def _normalize_columns(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str]]:
    """Rename columns to identifier-safe names; return the frame and the rename map.

    Non-alphanumeric runs become ``_`` (``CCLE.MSI.call`` -> ``CCLE_MSI_call``);
    original casing is preserved. Raises ``ValueError`` if two columns collide.
    """
    renames: dict[str, str] = {}
    for original in frame.columns:
        normalized = re.sub(r"[^0-9A-Za-z_]+", "_", str(original).strip()).strip("_")
        if normalized != original:
            renames[str(original)] = normalized
    renamed = frame.rename(columns=renames)
    if len(set(renamed.columns)) != len(renamed.columns):
        raise ValueError(f"column name collision after normalization: {list(renamed.columns)}")
    return renamed, renames


def _coerce_defensively(frame: pd.DataFrame, *, key_columns: tuple[str, ...]) -> pd.DataFrame:
    """Type object columns defensively; literal ``'NA'`` becomes missing where numeric.

    For each object column (key columns excluded): values equal to a missing
    token ('NA', 'NaN', or '') are candidate missing values. If every remaining value
    is a bool the column becomes pandas nullable ``boolean``; if every
    remaining value parses as a number it becomes float; otherwise the column
    is left untouched so text labels (including the literal string ``'NA'``)
    survive verbatim.
    """
    out = frame.copy()
    for column in out.columns:
        if column in key_columns or out[column].dtype != object:
            continue
        series = out[column]
        replaced = series.mask(series.isin(list(_MISSING_TOKENS)))
        non_missing = replaced.dropna()
        if non_missing.empty:
            continue  # cannot infer a type; leave verbatim
        if any(isinstance(value, bool) for value in non_missing):
            if all(isinstance(value, bool) for value in non_missing):
                out[column] = replaced.astype("boolean")
            continue  # mixed bool/non-bool: leave verbatim rather than guess
        try:
            out[column] = pd.to_numeric(replaced)
        except (TypeError, ValueError):
            continue  # text column: keep original values verbatim
    return out


def _require_unique_key(frame: pd.DataFrame, column: str, *, table: str) -> None:
    """Raise ``ValueError`` unless ``column`` exists, is non-missing, and is unique."""
    if column not in frame.columns:
        raise ValueError(f"{table}: required key column {column!r} is missing")
    series = frame[column]
    if bool(series.isna().any()) or bool((series == "").any()):
        raise ValueError(f"{table}: key column {column!r} contains missing values")
    if not series.is_unique:
        raise ValueError(f"{table}: key column {column!r} contains duplicate values")


@register_adapter
class MsiLabelsAdapter(DatasetAdapter):
    """Adapter for the vendored Chan 2019 / Ghandi 2019 MSI-status supplements.

    ``download`` raises (the files cannot be fetched unattended; they are
    vendored). ``import_data`` md5-gates both xlsx files before parsing
    (default on), parses defensively, and writes two Parquet tables plus a
    provenance chain with TWO ``source_dataset`` records feeding one
    ``imported_artifact`` — callers must append both source records (see
    :meth:`source_records`) before the import record.
    """

    name = "msilabels"

    def __init__(self, data_root: Path, *, verify_checksums: bool = True) -> None:
        """Create the adapter; ``verify_checksums=False`` is for tiny test fixtures only."""
        super().__init__(data_root)
        self.verify_checksums = verify_checksums
        self._source_records: tuple[ProvenanceRecord, ProvenanceRecord] | None = None

    @property
    def raw_dir(self) -> Path:
        """Root of the vendored supplement directories: ``data/raw/``.

        The two files live in fixed subdirectories ``chan2019-supplements/``
        and ``ccle2019-supplements/`` beneath it (with RETRIEVAL.txt sidecars).
        """
        return self.data_root / "raw"

    @property
    def processed_dir(self) -> Path:
        """Import output directory: ``data/processed/msi-labels/``."""
        return self.data_root / "processed" / _PROCESSED_DIRNAME

    def version(self) -> str | None:
        """Return the md5-anchored identifier for the vendored pair.

        The supplements have no versioned release; the identifier anchors to
        the verified md5s of the vendored files and is never invented.
        """
        return f"chan-{_CHAN.md5[:8]}-ghandi-{_GHANDI.md5[:8]}"

    def metadata(self) -> AdapterMetadata:
        """Return an honest description of the vendored MSI-label instrument."""
        return AdapterMetadata(
            source_name="Chan 2019 & Ghandi 2019 MSI supplements (vendored)",
            homepage_url="https://pmc.ncbi.nlm.nih.gov/articles/PMC6580861/",
            description=(
                "Per-cell-line MSI status labels: Chan et al. 2019 Supplementary "
                "Table 1 (CCLE_MSI in {MSI, MSS, indeterminate, NA}, keyed by "
                "CCLE_ID, with per-line WRN dependency scores) and the upstream "
                "same-instrument Ghandi et al. 2019 Suppl Table 7 (CCLE.MSI.call "
                "in {inferred-MSI, inferred-MSS, undetermined}, carries depMapID). "
                "Vendored xlsx files, md5-anchored; NIHMS supplements: research "
                "use with citation, not redistributable."
            ),
            citation_hint=_CHAN_CITATION,
        )

    def available_datasets(self) -> list[DatasetInfo]:
        """Return the single vendored MSI-labels dataset."""
        return [
            DatasetInfo(
                dataset_id=_DATASET_ID,
                title="MSI status labels (Chan 2019 Supp Table 1 + Ghandi 2019 Suppl Table 7)",
                description=(
                    "Chan2019_Supp_Table_1.xlsx (CCLE_MSI labels + per-line WRN "
                    "scores; literal 'NA' strings in numeric columns) and "
                    "Ghandi2019_Suppl_Table_7.xlsx (CCLE.MSI.call + depMapID)."
                ),
                release=self.version(),
                formats=["xlsx"],
            )
        ]

    def download(self, dataset_id: str, dest: Path | None = None) -> Path:
        """Always raise: the supplements are vendored manually, not auto-downloadable.

        PMC gates these files behind a JavaScript proof-of-work, so they were
        retrieved in a browser session and vendored with md5 pins; see
        ``data/raw/chan2019-supplements/RETRIEVAL.txt`` and
        ``data/raw/ccle2019-supplements/RETRIEVAL.txt``.
        """
        raise NotImplementedError(
            "msilabels files are vendored manually (PMC gates supplement downloads "
            "behind a JS proof-of-work); see the RETRIEVAL.txt sidecars under "
            "data/raw/chan2019-supplements/ and data/raw/ccle2019-supplements/"
        )

    def source_records(self) -> tuple[ProvenanceRecord, ProvenanceRecord]:
        """Return cached ``source_dataset`` records ``(chan_2019, ghandi_2019)``.

        Both must be appended to a provenance chain before the import record,
        which references both ids as inputs.
        """
        if self._source_records is None:
            chan_record = ProvenanceRecord(
                kind="source_dataset",
                name="chan2019-supp-table-1",
                description=(
                    "Chan et al. 2019 Supplementary Table 1: per-cell-line MSI "
                    "status (CCLE_MSI in {MSI, MSS, indeterminate, NA}), GDSC_MSI, "
                    "and per-line WRN dependency scores (CRISPR_WRN_CERES, "
                    "DRIVE_WRN_D2); numeric columns carry literal 'NA' strings. "
                    "Vendored NIHMS supplement, md5-verified; research use with "
                    "citation, not redistributable."
                ),
                source_name="PMC (NIHMS author-manuscript supplement)",
                source_url=_CHAN.origin_url,
                dataset_release=f"md5:{_CHAN.md5}",
                retrieved_at=read_retrieved_at(self.raw_dir / _CHAN.subdir),
                parameters={
                    "citation": _CHAN_CITATION,
                    "filename": _CHAN.filename,
                    "md5": _CHAN.md5,
                    "size_bytes": _CHAN.size_bytes,
                    "sheet": _CHAN.sheet,
                    "license": _LICENSE_NOTE,
                    "retrieval_method": _RETRIEVAL_METHOD,
                    "retrieval_note": (
                        "Byte-identical (same md5) to the DepMap portal "
                        "'Microsatellite Instability' dataset (wrn_paper/"
                        "Chan_et_al_2019_Supplementary_Table_1.xlsx)"
                    ),
                },
                software=collect_software_versions("pandas", "openpyxl"),
            )
            ghandi_record = ProvenanceRecord(
                kind="source_dataset",
                name="ghandi2019-suppl-table-7",
                description=(
                    "Ghandi et al. 2019 (CCLE) Supplementary Table 7: upstream "
                    "same-instrument MSI annotation (CCLE.MSI.call in "
                    "{inferred-MSI, inferred-MSS, undetermined}) with depMapID for "
                    "a direct ModelID join. Vendored NIHMS supplement, "
                    "md5-verified; research use with citation, not redistributable."
                ),
                source_name="PMC (NIHMS author-manuscript supplement)",
                source_url=_GHANDI.origin_url,
                dataset_release=f"md5:{_GHANDI.md5}",
                retrieved_at=read_retrieved_at(self.raw_dir / _GHANDI.subdir),
                parameters={
                    "citation": _GHANDI_CITATION,
                    "filename": _GHANDI.filename,
                    "md5": _GHANDI.md5,
                    "size_bytes": _GHANDI.size_bytes,
                    "sheet": _GHANDI.sheet,
                    "license": _LICENSE_NOTE,
                    "retrieval_method": _RETRIEVAL_METHOD,
                    "retrieval_note": (
                        "Upstream Phase-II CCLE MSI calls, recorded at retrieval as "
                        "1330/1330 concordant with Chan CCLE_MSI"
                    ),
                },
                software=collect_software_versions("pandas", "openpyxl"),
            )
            self._source_records = (chan_record, ghandi_record)
        return self._source_records

    def provenance(self) -> ProvenanceRecord:
        """Return the Chan 2019 record — the study's primary MSI-label instrument.

        This adapter has TWO source records; use :meth:`source_records` to get
        both (Chan and Ghandi) when building a provenance chain — the import
        record references both ids as inputs.
        """
        return self.source_records()[0]

    def _require_dataset_id(self, dataset_id: str) -> None:
        if dataset_id != _DATASET_ID:
            raise ValueError(
                f"unknown msilabels dataset id {dataset_id!r}; available: {_DATASET_ID}"
            )

    def _locate_and_gate(self, raw_root: Path, entry: _VendoredSupplement) -> Path:
        path = raw_root / entry.subdir / entry.filename
        if not path.is_file():
            raise FileNotFoundError(
                f"msilabels vendored file missing: {path} (the supplements are "
                "vendored manually; see the RETRIEVAL.txt sidecars)"
            )
        if self.verify_checksums:
            verify_md5(path, entry.md5, context=f"msilabels vendored file {entry.filename}")
        return path

    def import_data(
        self,
        dataset_id: str,
        source_path: Path | None = None,
        *,
        dest_dir: Path | None = None,
    ) -> ImportResult:
        """Parse both supplements defensively and write two Parquet tables.

        ``source_path`` overrides the raw root (default ``data/raw/``; the two
        files are expected in their fixed subdirectories beneath it). Outputs
        ``chan2019_supp_t1.parquet`` (all columns preserved, normalized names,
        ``CCLE_ID`` key, ``CCLE_MSI`` categorical) and
        ``ghandi2019_msi_calls.parquet`` (all columns preserved, normalized
        names, ``CCLE_MSI_call`` categorical) under
        ``data/processed/msi-labels/``.
        """
        self._require_dataset_id(dataset_id)
        raw_root = source_path if source_path is not None else self.raw_dir
        chan_path = self._locate_and_gate(raw_root, _CHAN)
        ghandi_path = self._locate_and_gate(raw_root, _GHANDI)

        out_dir = dest_dir if dest_dir is not None else self.processed_dir
        out_dir.mkdir(parents=True, exist_ok=True)

        # keep_default_na=False so literal 'NA' strings arrive verbatim and the
        # defensive coercion decides, per column, what counts as missing.
        chan = pd.read_excel(
            chan_path, sheet_name=_CHAN.sheet, engine="openpyxl", keep_default_na=False
        )
        chan, chan_renames = _normalize_columns(chan)
        _require_unique_key(chan, "CCLE_ID", table="chan2019_supp_t1")
        chan = _coerce_defensively(chan, key_columns=("CCLE_ID",))
        if "CCLE_MSI" not in chan.columns:
            raise ValueError("chan2019_supp_t1: required column 'CCLE_MSI' is missing")
        chan["CCLE_MSI"] = chan["CCLE_MSI"].astype("category")
        chan_out = out_dir / "chan2019_supp_t1.parquet"
        chan.to_parquet(chan_out, index=False)

        ghandi = pd.read_excel(
            ghandi_path, sheet_name=_GHANDI.sheet, engine="openpyxl", keep_default_na=False
        )
        ghandi, ghandi_renames = _normalize_columns(ghandi)
        _require_unique_key(ghandi, "CCLE_ID", table="ghandi2019_msi_calls")
        ghandi = _coerce_defensively(ghandi, key_columns=("CCLE_ID", "depMapID"))
        if "CCLE_MSI_call" not in ghandi.columns:
            raise ValueError("ghandi2019_msi_calls: required column 'CCLE_MSI_call' is missing")
        ghandi["CCLE_MSI_call"] = ghandi["CCLE_MSI_call"].astype("category")
        ghandi_out = out_dir / "ghandi2019_msi_calls.parquet"
        ghandi.to_parquet(ghandi_out, index=False)

        chan_msi_counts = {
            str(value): int(count)
            for value, count in chan["CCLE_MSI"].value_counts(dropna=False).items()
        }
        output_paths = [chan_out, ghandi_out]
        output_sha256 = {path.name: sha256_file(path) for path in output_paths}

        chan_record, ghandi_record = self.source_records()
        imported = ProvenanceRecord(
            kind="imported_artifact",
            name="msi-labels-import",
            description=(
                "Parquet import of the vendored Chan 2019 Supp Table 1 and "
                "Ghandi 2019 Suppl Table 7 MSI label tables; defensive parse "
                f"({_NA_POLICY})."
            ),
            source_name="PMC (NIHMS author-manuscript supplements)",
            dataset_release=self.version(),
            checksum_sha256=sha256_file(chan_out),
            input_ids=[chan_record.id, ghandi_record.id],
            parameters={
                "dataset_id": dataset_id,
                "checksum_verified": self.verify_checksums,
                "na_policy": _NA_POLICY,
                "column_renames": {
                    "chan2019_supp_t1": chan_renames,
                    "ghandi2019_msi_calls": ghandi_renames,
                },
                "chan_ccle_msi_counts": chan_msi_counts,
                "n_chan_rows": int(chan.shape[0]),
                "n_ghandi_rows": int(ghandi.shape[0]),
                "output_files": [path.name for path in output_paths],
                "output_sha256": output_sha256,
            },
            software=collect_software_versions("pandas", "openpyxl", "pyarrow"),
        )
        return ImportResult(
            output_paths=output_paths,
            provenance=imported,
            details={
                "n_chan_rows": int(chan.shape[0]),
                "n_ghandi_rows": int(ghandi.shape[0]),
                "chan_ccle_msi_counts": chan_msi_counts,
                "source_provenance_ids": [chan_record.id, ghandi_record.id],
                "output_sha256": output_sha256,
            },
        )
