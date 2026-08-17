"""PRISM Repurposing 19Q4 secondary-screen adapter — pinned Figshare files.

Pinned release: Figshare article 9393293, version DOI
``10.6084/m9.figshare.9393293.v4``, license CC BY 4.0, plus ``Confounders.csv``
from Figshare article 10277810 (DOI ``10.6084/m9.figshare.10277810.v1``, the
culture-format/pool confounder matrix used in Corsello et al.). The dataset
version recorded in provenance is the **article version DOI**, not the bare
"19Q4" label — ``.v4`` is immutable, the label is not (Data Release Policy,
``CLAUDE.md``; ADR-0008).

Citation (verified, hyphenation is load-bearing): Corsello SM et al.,
"Discovering the anti-cancer potential of non-oncology drugs by systematic
viability profiling", *Nature Cancer*, 2020, DOI 10.1038/s43018-019-0018-6,
PMID 32613204. The unhyphenated spelling "anticancer" returns zero Europe PMC
hits, so any hardcoded literature query must use "anti-cancer".

Why 19Q4: it carries the **secondary dose-response** screen (8-step, 4-fold
dilution from 10 uM) with per-line AUC/EC50/IC50; the 23Q2 and 24Q2
"Repurposing Public" releases are single-dose only and cannot supply AUC.
Files come from Figshare, the canonical ungated host — the DepMap portal
download API sits behind a Cloudflare interstitial that asks not to be scraped
(see ``docs/research/0003-discovery-mode-groundwork.md`` §3).

Three correctness requirements from that dossier (§3.3) are enforced here, not
left to callers:

1. **STR profiling.** Rows whose ``passed_str_profiling`` is not ``TRUE`` are
   excluded from the analysis table and preserved in full in
   ``dose_response_full.parquet``. In this release those rows carry
   ``depmap_id``/``ccle_name`` = ``NA`` and keep the retracted assignment only
   in ``row_name`` (e.g. ``ACH-000539_FAILED_STR``). That original assignment
   is preserved verbatim and is **never** used as an identity — no silent
   fallback (this release ships none of the ``originally_assigned_*`` columns
   the README documents).
2. **``broad_id`` is a drug-*batch* id, not a drug id.** The collapse rule is
   an explicit, frozen decision recorded in provenance: see :data:`DEDUP_RULE`.
3. **``ic50`` is legitimately missing for non-responders.** It is never imputed
   and no row is ever dropped because ``ic50`` is null; AUC is the primary
   endpoint. Missing counts are recorded in provenance.

Missing-value policy: this source uses R's ``NA`` marker. Literal ``"NA"`` and
empty strings become missing values in **every** column (identity, numeric and
annotation alike) — an ``"NA"`` string in ``depmap_id`` is a retracted
identity, not an id, and an ``"NA"`` MOA is an absent annotation, not a drug
class. Nothing is imputed to replace them.

Two parsing traps, verified in the real files and left un-transformed here:
``target``/``disease.area``/``indication`` are comma-joined lists, and
``smiles`` values are frequently the same structure repeated comma-joined.
:func:`split_annotation_list` is the safe reader for those columns.

Observed source discrepancies (recorded, not silently reconciled): the vendored
README documents a ``convergence`` column that the 19Q4 v4 dose-response file
does not carry, and documents ``str_profiling_notes`` /
``originally_assigned_depmap_id`` / ``originally_assigned_ccle_name`` columns
that its ``cell-line-info`` file does not carry. The README also says 489 cell
lines were screened while depmap.org/repurposing says 499; the pinned file
itself carries 480 STR-passing ``depmap_id`` values in the dose-response table
(measured 2026-08-17 on the md5-verified bytes; the dossier's ~796,000-row
figure was an extrapolation — the real row count is 701,004).
"""

from __future__ import annotations

import shutil
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final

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
from lantern.storage.parquet import write_parquet

if TYPE_CHECKING:
    from collections.abc import Sequence

RELEASE_LABEL: Final = "PRISM Repurposing 19Q4 (secondary screen)"
FIGSHARE_ARTICLE: Final = "9393293"
DOI: Final = "10.6084/m9.figshare.9393293.v4"
CONFOUNDERS_ARTICLE: Final = "10277810"
CONFOUNDERS_DOI: Final = "10.6084/m9.figshare.10277810.v1"
LICENSE: Final = "CC BY 4.0"
CITATION: Final = (
    "Corsello SM et al., 'Discovering the anti-cancer potential of non-oncology "
    "drugs by systematic viability profiling', Nature Cancer, 2020, "
    "DOI 10.1038/s43018-019-0018-6, PMID 32613204"
)
CITATION_QUERY_NOTE: Final = (
    "the title is hyphenated 'anti-cancer'; the unhyphenated 'anticancer' "
    "returns 0 Europe PMC hits, so literature queries must use the hyphen"
)

_RAW_DIRNAME: Final = "prism-repurposing-19q4"
_PROCESSED_DIRNAME: Final = "prism-19q4"
_DATASET_ID: Final = "secondary-screen"
_DOWNLOAD_TIMEOUT_S: Final = 900.0

#: Literal tokens the source uses for "missing" (R's NA marker, and blanks).
MISSING_TOKENS: Final = ("NA", "")

#: Compound-level prefix of a ``broad_id`` drug-batch id, e.g.
#: ``BRD-K71847383-001-12-5`` -> ``BRD-K71847383``.
BROAD_CORE_ID_PATTERN: Final = r"^(BRD-[A-Za-z0-9]+)"

#: Columns the dedup rule groups on. ``screen_id`` is part of the key on
#: purpose: rows from different screens are different measurements, not
#: duplicates, and the HTS002-vs-MTS010 choice stays a separate, explicit
#: analysis-config decision (``screen_ids`` on the adapter).
DEDUP_KEY_COLUMNS: Final = ("broad_core_id", "depmap_id", "screen_id")

#: The frozen ``broad_id`` -> drug collapse rule, recorded verbatim in provenance.
DEDUP_RULE: Final = (
    "broad_id identifies a drug-BATCH, not a drug (1,502 broad_id for 1,448 "
    "drug names in this release). Drug identity is the compound-level core id "
    "parsed from broad_id with " + BROAD_CORE_ID_PATTERN + " (column "
    "'broad_core_id'); rows that do not match keep the full broad_id as their "
    "core id and are counted in 'n_broad_id_without_core_match'. Within each "
    "(broad_core_id, depmap_id, screen_id) group exactly one row is marked the "
    "representative: highest r2 (the README's goodness-of-fit field, missing "
    "sorted last), ties broken by ascending broad_id, then by original file "
    "order. Curve parameters are NEVER averaged across batches — averaging AUC "
    "or IC50 across independently fitted curves would invent a fit that was "
    "never computed. Non-representative rows are dropped from the analysis "
    "table only; every row survives in dose_response_full.parquet with "
    "is_dedup_representative and dedup_group_size recorded."
)

#: The ic50 policy, recorded verbatim in provenance.
IC50_POLICY: Final = (
    "ic50 is legitimately missing for non-responders (no imputation, ever) and "
    "no row is dropped because ic50 is null; AUC is the primary endpoint. "
    "Missing ic50 counts are recorded for both the full and analysis tables."
)

#: The STR-profiling policy, recorded verbatim in provenance.
STR_POLICY: Final = (
    "rows whose passed_str_profiling is not TRUE are excluded from the analysis "
    "table and preserved in dose_response_full.parquet. Their depmap_id and "
    "ccle_name are 'NA' in this release; the retracted assignment survives only "
    "in row_name (e.g. 'ACH-000539_FAILED_STR') and is never used as an "
    "identity — no fallback to the originally assigned line."
)

MISSING_VALUE_POLICY: Final = (
    "literal 'NA' and empty strings are this source's R missing markers and "
    "become missing values in every column (identity, numeric and annotation); "
    "no missing value is ever imputed"
)


@dataclass(frozen=True)
class PrismFile:
    """One pinned PRISM file: the manifest pin plus its Figshare article/DOI and role."""

    file: ManifestFile
    figshare_article: str
    doi: str
    role: str


#: The six pinned files (URLs, md5s and sizes verified against the Figshare API
#: and re-verified against the bytes on disk; see RETRIEVAL.txt in the raw dir).
FILES: Final[tuple[PrismFile, ...]] = (
    PrismFile(
        file=ManifestFile(
            filename="secondary-screen-dose-response-curve-parameters.csv",
            url="https://ndownloader.figshare.com/files/20237739",
            md5="e629b9d505ad3d6bf65fde96f1c54bee",
            size_bytes=264340589,
        ),
        figshare_article=FIGSHARE_ARTICLE,
        doi=DOI,
        role="dose-response curve parameters (AUC/EC50/IC50 payload)",
    ),
    PrismFile(
        file=ManifestFile(
            filename="secondary-screen-replicate-collapsed-treatment-info.csv",
            url="https://ndownloader.figshare.com/files/20237763",
            md5="54765b3639f91cede751378d694e3583",
            size_bytes=3788355,
        ),
        figshare_article=FIGSHARE_ARTICLE,
        doi=DOI,
        role="compound -> dose/target/MOA dictionary",
    ),
    PrismFile(
        file=ManifestFile(
            filename="secondary-screen-cell-line-info.csv",
            url="https://ndownloader.figshare.com/files/20237769",
            md5="6737b4aa9fd85404fd2f0cf825b037e4",
            size_bytes=40979,
        ),
        figshare_article=FIGSHARE_ARTICLE,
        doi=DOI,
        role="cell-line identity, tissue, passed_str_profiling",
    ),
    PrismFile(
        file=ManifestFile(
            filename="secondary-screen-pooling-info.csv",
            url="https://ndownloader.figshare.com/files/20237766",
            md5="74d2e9b1d9c8a574f2a9db3bc206f397",
            size_bytes=264680,
        ),
        figshare_article=FIGSHARE_ARTICLE,
        doi=DOI,
        role="pool_id / detection-pool batch covariates",
    ),
    PrismFile(
        file=ManifestFile(
            filename="secondary-screen-readme.txt",
            url="https://ndownloader.figshare.com/files/20238123",
            md5="421d0bbadec381adc0d7981ee7e16bd7",
            size_bytes=7647,
        ),
        figshare_article=FIGSHARE_ARTICLE,
        doi=DOI,
        role="processing-provenance record (vendored verbatim, never paraphrased)",
    ),
    PrismFile(
        file=ManifestFile(
            filename="Confounders.csv",
            url="https://ndownloader.figshare.com/files/18661922",
            md5="98e6513e334be180a4d55dd7abd48ded",
            size_bytes=63420,
        ),
        figshare_article=CONFOUNDERS_ARTICLE,
        doi=CONFOUNDERS_DOI,
        role="Corsello culture-format/pool confounder matrix (keyed by CCLE name)",
    ),
)

_DOSE_RESPONSE_FILENAME: Final = FILES[0].file.filename
_TREATMENT_FILENAME: Final = FILES[1].file.filename
_CELL_LINE_FILENAME: Final = FILES[2].file.filename
_POOLING_FILENAME: Final = FILES[3].file.filename
_README_FILENAME: Final = FILES[4].file.filename
_CONFOUNDERS_FILENAME: Final = FILES[5].file.filename

_SECONDARY_FILES: Final = tuple(entry for entry in FILES if entry.doi == DOI)
_CONFOUNDER_FILES: Final = tuple(entry for entry in FILES if entry.doi == CONFOUNDERS_DOI)

# Verified raw headers (read from the md5-verified files on 2026-08-17).
_DOSE_RESPONSE_RAW_COLUMNS: Final = (
    "broad_id",
    "depmap_id",
    "ccle_name",
    "screen_id",
    "upper_limit",
    "lower_limit",
    "slope",
    "r2",
    "auc",
    "ec50",
    "ic50",
    "name",
    "moa",
    "target",
    "disease.area",
    "indication",
    "smiles",
    "phase",
    "passed_str_profiling",
    "row_name",
)
_TREATMENT_RAW_COLUMNS: Final = (
    "column_name",
    "broad_id",
    "dose",
    "screen_id",
    "compound_plate",
    "name",
    "moa",
    "target",
    "disease.area",
    "indication",
    "smiles",
    "phase",
)
_CELL_LINE_RAW_COLUMNS: Final = (
    "row_name",
    "depmap_id",
    "ccle_name",
    "primary_tissue",
    "secondary_tissue",
    "tertiary_tissue",
    "passed_str_profiling",
)
_POOLING_RAW_COLUMNS: Final = (
    "row_name",
    "depmap_id",
    "passed_str_profiling",
    "ccle_name",
    "screen_id",
    "analyte_id",
    "detection_pool",
    "minipool_id",
    "pool_id",
)
#: Confounders.csv has a wide, release-dependent block of ``pool_id_*`` dummy
#: columns, so only these are required; every column is kept.
_CONFOUNDERS_REQUIRED_COLUMNS: Final = (
    "ccle_name",
    "cell_culture_Adherent",
    "doubling_time",
    "mean_ssmd",
)

_DOSE_RESPONSE_NUMERIC: Final = (
    "upper_limit",
    "lower_limit",
    "slope",
    "r2",
    "auc",
    "ec50",
    "ic50",
)
_ANNOTATION_COLUMNS: Final = (
    "name",
    "moa",
    "target",
    "disease_area",
    "indication",
    "smiles",
    "phase",
)
_STR_COLUMN: Final = "passed_str_profiling"


def split_annotation_list(value: object) -> list[str]:
    """Split one comma-joined PRISM annotation cell into its unique items, in order.

    Safe reader for ``target``, ``disease_area``, ``indication`` and ``smiles``:
    ``"CYP11A1, CYP19A1"`` -> ``["CYP11A1", "CYP19A1"]``. Non-string values
    (missing markers) yield ``[]``. Duplicates collapse, which is what the
    ``smiles`` column needs — its values are frequently the same structure
    repeated comma-joined. A ``smiles`` result with more than one element means
    genuinely different structures were recorded: report both, never silently
    pick one.
    """
    if not isinstance(value, str):
        return []
    unique: dict[str, None] = {}
    for part in value.split(","):
        item = part.strip()
        if item and item not in MISSING_TOKENS:
            unique.setdefault(item, None)
    return list(unique)


def _normalize_columns(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str]]:
    """Rename dotted source columns to identifier-safe names; return frame and renames.

    ``disease.area`` -> ``disease_area``. The unnamed first column of
    ``Confounders.csv`` is renamed to ``ccle_name`` (its documented content).
    Raises ``ValueError`` on a post-rename collision.
    """
    renames: dict[str, str] = {}
    for position, original in enumerate(frame.columns):
        name = str(original)
        normalized = "ccle_name" if position == 0 and name.startswith("Unnamed:") else name
        normalized = normalized.replace(".", "_")
        if normalized != name:
            renames[name] = normalized
    renamed = frame.rename(columns=renames)
    if len(set(renamed.columns)) != len(renamed.columns):
        raise ValueError(f"column name collision after normalization: {list(renamed.columns)}")
    return renamed, renames


def _require_exact_columns(frame: pd.DataFrame, expected: Sequence[str], *, table: str) -> None:
    """Raise ``ValueError`` unless ``frame`` carries exactly ``expected``, in order."""
    actual = tuple(str(column) for column in frame.columns)
    if actual != tuple(expected):
        raise ValueError(
            f"{table}: unexpected schema; expected columns {list(expected)}, got {list(actual)}"
        )


def _require_columns(frame: pd.DataFrame, required: Sequence[str], *, table: str) -> None:
    """Raise ``ValueError`` unless every column in ``required`` is present."""
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise ValueError(
            f"{table}: required columns missing: {missing} (got {list(frame.columns)})"
        )


def _blank_missing(series: pd.Series) -> pd.Series:
    """Return ``series`` with this source's literal missing markers set to missing."""
    return series.mask(series.isin(list(MISSING_TOKENS)))


def _to_numeric(frame: pd.DataFrame, columns: Sequence[str], *, table: str) -> None:
    """Coerce ``columns`` to float64 in place; the source's 'NA' becomes NaN, never 0.

    float64 is forced rather than inferred so the Parquet schema is stable: a
    column that happens to hold only integers in one release (``upper_limit``
    is a constant 1 here) must not land as int64 and change dtype elsewhere.
    """
    for column in columns:
        try:
            frame[column] = pd.to_numeric(_blank_missing(frame[column])).astype("float64")
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{table}: column {column!r} is not numeric: {exc}") from exc


def _to_boolean(frame: pd.DataFrame, column: str, *, table: str) -> None:
    """Coerce a ``TRUE``/``FALSE``/``NA`` column to nullable boolean in place.

    Raises ``ValueError`` on any other token rather than silently turning it
    into a missing value — an unrecognized STR flag must never read as "passed".
    """
    series = _blank_missing(frame[column])
    observed = {str(value) for value in series.dropna().unique()}
    unexpected = sorted(observed - {"TRUE", "FALSE"})
    if unexpected:
        raise ValueError(
            f"{table}: column {column!r} carries unexpected boolean tokens {unexpected}; "
            "expected TRUE/FALSE (or the source's NA marker)"
        )
    frame[column] = series.map({"TRUE": True, "FALSE": False}).astype("boolean")


def _read_source_csv(path: Path, *, table: str, low_memory: bool = False) -> pd.DataFrame:
    """Read a PRISM CSV as raw strings with the source's own missing markers intact.

    ``keep_default_na=False`` so ``"NA"`` arrives verbatim and this module —
    not pandas' defaults — decides what missing means for each column.
    """
    frame = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[], low_memory=low_memory)
    if frame.empty:
        raise ValueError(f"{table}: source file has no data rows: {path}")
    return frame


def _string_columns(frame: pd.DataFrame, columns: Sequence[str]) -> None:
    """Apply the missing-marker policy to identity/text columns in place."""
    for column in columns:
        frame[column] = _blank_missing(frame[column])


def _categorize(frame: pd.DataFrame, columns: Sequence[str]) -> None:
    """Convert repeated annotation columns to ``category`` dtype in place (memory only)."""
    for column in columns:
        if column in frame.columns:
            frame[column] = frame[column].astype("category")


@register_adapter
class PrismAdapter(DatasetAdapter):
    """Adapter for the pinned PRISM Repurposing 19Q4 secondary screen.

    ``download`` is idempotent: files already on disk are md5-verified and
    kept; only missing files are fetched, and each is md5-verified before it is
    accepted. ``import_data`` md5-gates all six pinned files (default on), then
    writes six Parquet tables under ``data/processed/prism-19q4/`` with a
    provenance chain of TWO ``source_dataset`` records (the 19Q4 secondary
    screen and the separately published confounder matrix) feeding one
    ``imported_artifact``; use :meth:`source_records` to append both before the
    import record.

    ``screen_ids`` freezes the screen selection for the analysis table
    (``None`` keeps every screen and records that choice); the README
    recommends MTS010 where available while noting MTS010 was not in the
    Corsello analysis, so the decision is left explicit and logged rather than
    silently defaulted.
    """

    name = "prism"

    def __init__(
        self,
        data_root: Path,
        *,
        verify_checksums: bool = True,
        screen_ids: Sequence[str] | None = None,
    ) -> None:
        """Create the adapter; ``verify_checksums=False`` is for tiny test fixtures only."""
        super().__init__(data_root)
        self.verify_checksums = verify_checksums
        self.screen_ids: tuple[str, ...] | None = tuple(screen_ids) if screen_ids else None
        self._source_records: tuple[ProvenanceRecord, ProvenanceRecord] | None = None

    @property
    def raw_dir(self) -> Path:
        """Raw download directory: ``data/raw/prism-repurposing-19q4/``."""
        return self.data_root / "raw" / _RAW_DIRNAME

    @property
    def processed_dir(self) -> Path:
        """Import output directory: ``data/processed/prism-19q4/``."""
        return self.data_root / "processed" / _PROCESSED_DIRNAME

    def version(self) -> str | None:
        """Return the pinned article version DOI — the immutable release identifier.

        The bare "19Q4" label is recorded separately as ``release_label``; the
        DOI is what pins the bytes (Data Release Policy).
        """
        return DOI

    def metadata(self) -> AdapterMetadata:
        """Return the PRISM source description with the verified citation."""
        return AdapterMetadata(
            source_name="PRISM Repurposing (Broad DepMap, Figshare article 9393293)",
            homepage_url=f"https://doi.org/{DOI}",
            description=(
                f"{RELEASE_LABEL}: pooled viability profiling of 1,448 compounds "
                "in an 8-step, 4-fold dose response from 10 uM, with per-cell-line "
                "AUC/EC50/IC50 and Repurposing Hub MOA/target/SMILES/phase "
                "annotation. Pinned to version DOI "
                f"{DOI} plus the confounder matrix from article "
                f"{CONFOUNDERS_ARTICLE} (DOI {CONFOUNDERS_DOI}). License: {LICENSE}. "
                "Newer Repurposing Public releases (23Q2, 24Q2) are single-dose "
                "and carry no AUC."
            ),
            citation_hint=CITATION,
        )

    def available_datasets(self) -> list[DatasetInfo]:
        """Return the single pinned secondary-screen dataset (imported as a unit)."""
        return [
            DatasetInfo(
                dataset_id=_DATASET_ID,
                title="PRISM Repurposing 19Q4 — secondary dose-response screen",
                description=(
                    "Six pinned files imported together: dose-response curve "
                    "parameters (analysis + full tables), replicate-collapsed "
                    "treatment info, cell-line info, pooling info, the Corsello "
                    "confounder matrix, and the vendored README."
                ),
                release=DOI,
                formats=["csv", "parquet"],
            )
        ]

    def source_records(self) -> tuple[ProvenanceRecord, ProvenanceRecord]:
        """Return cached ``source_dataset`` records ``(secondary_screen, confounders)``.

        They come from two different Figshare articles with two different
        version DOIs, so they are two records; both must be appended to a
        provenance chain before the import record, which lists both as inputs.
        """
        if self._source_records is None:
            retrieved_at = read_retrieved_at(self.raw_dir)
            secondary = ProvenanceRecord(
                kind="source_dataset",
                name="prism-repurposing-19q4-secondary",
                description=(
                    f"{RELEASE_LABEL} secondary dose-response screen files pinned to "
                    f"Figshare article {FIGSHARE_ARTICLE} (version DOI {DOI}, "
                    f"{LICENSE}); per-file md5s match the Figshare-published values. "
                    "Chosen over 23Q2/24Q2 because those releases are single-dose "
                    "and carry no AUC."
                ),
                source_name="PRISM Repurposing (Broad DepMap, Figshare)",
                source_url=f"https://doi.org/{DOI}",
                dataset_release=DOI,
                retrieved_at=retrieved_at,
                parameters={
                    "release_label": RELEASE_LABEL,
                    "figshare_article": FIGSHARE_ARTICLE,
                    "doi": DOI,
                    "license": LICENSE,
                    "citation": CITATION,
                    "citation_query_note": CITATION_QUERY_NOTE,
                    "files": [_file_params(entry) for entry in _SECONDARY_FILES],
                    "retrieval_note": (
                        "fetched from Figshare (ndownloader.figshare.com), the "
                        "canonical ungated host; the DepMap portal download API "
                        "sits behind a Cloudflare interstitial that asks not to "
                        "be scraped"
                    ),
                },
                software=collect_software_versions("pandas", "pyarrow"),
            )
            confounders = ProvenanceRecord(
                kind="source_dataset",
                name="prism-corsello-confounders",
                description=(
                    "Cell-line feature sets used in Corsello et al. 2020: the "
                    "culture-format / pool_id / doubling-time / mean-SSMD "
                    "confounder matrix keyed by CCLE name, pinned to Figshare "
                    f"article {CONFOUNDERS_ARTICLE} (version DOI {CONFOUNDERS_DOI}, "
                    f"{LICENSE}). Published separately from the screen files."
                ),
                source_name="PRISM Repurposing (Broad DepMap, Figshare)",
                source_url=f"https://doi.org/{CONFOUNDERS_DOI}",
                dataset_release=CONFOUNDERS_DOI,
                retrieved_at=retrieved_at,
                parameters={
                    "figshare_article": CONFOUNDERS_ARTICLE,
                    "doi": CONFOUNDERS_DOI,
                    "license": LICENSE,
                    "citation": CITATION,
                    "files": [_file_params(entry) for entry in _CONFOUNDER_FILES],
                },
                software=collect_software_versions("pandas", "pyarrow"),
            )
            self._source_records = (secondary, confounders)
        return self._source_records

    def provenance(self) -> ProvenanceRecord:
        """Return the secondary-screen ``source_dataset`` record (the primary pin).

        This adapter has TWO source records; use :meth:`source_records` to get
        both — the import record references both ids as inputs.
        """
        return self.source_records()[0]

    def _require_dataset_id(self, dataset_id: str) -> None:
        if dataset_id != _DATASET_ID:
            raise ValueError(f"unknown prism dataset id {dataset_id!r}; available: {_DATASET_ID}")

    def download(self, dataset_id: str, dest: Path | None = None) -> Path:
        """Idempotently fetch the six pinned files into ``dest`` (default :attr:`raw_dir`).

        Existing files are md5-verified first — a mismatch raises
        :class:`~lantern.datasets.manifest.ChecksumMismatchError` before any
        network access and nothing is overwritten. Only missing files are
        fetched; each download lands in a ``.part`` file, is md5-verified, and
        is removed on mismatch. Raw files are never modified after download.
        """
        self._require_dataset_id(dataset_id)
        dest_dir = dest if dest is not None else self.raw_dir
        dest_dir.mkdir(parents=True, exist_ok=True)

        missing: list[ManifestFile] = []
        for entry in FILES:
            path = dest_dir / entry.file.filename
            if path.is_file():
                verify_md5(path, entry.file.md5, context=f"prism raw file {entry.file.filename}")
            else:
                missing.append(entry.file)

        for pinned in missing:
            part = dest_dir / (pinned.filename + ".part")
            _fetch(pinned.url, part)
            try:
                verify_md5(part, pinned.md5, context=f"prism download {pinned.filename}")
            except ChecksumMismatchError:
                part.unlink(missing_ok=True)
                raise
            part.replace(dest_dir / pinned.filename)
        return dest_dir

    def _gate(self, src_dir: Path) -> dict[str, str]:
        """Check every pinned file exists and (unless disabled) matches its md5."""
        for entry in FILES:
            path = src_dir / entry.file.filename
            if not path.is_file():
                raise FileNotFoundError(
                    f"prism raw file missing: {path} (run the prism download first)"
                )
            if self.verify_checksums:
                verify_md5(path, entry.file.md5, context=f"prism raw file {entry.file.filename}")
        return {entry.file.filename: entry.file.md5 for entry in FILES}

    def import_data(
        self,
        dataset_id: str,
        source_path: Path | None = None,
        *,
        dest_dir: Path | None = None,
    ) -> ImportResult:
        """Normalize the pinned PRISM files to Parquet under ``dest_dir``.

        Writes ``dose_response.parquet`` (the analysis table: STR-passing,
        identified, dedup-representative rows within the selected screens),
        ``dose_response_full.parquet`` (every parsed row, same schema, nothing
        hidden), ``treatment_info.parquet``, ``cell_line_info.parquet``,
        ``pooling_info.parquet`` and ``confounders.parquet``. Raw files are
        md5-gated first unless ``verify_checksums`` was disabled (fixtures).
        """
        self._require_dataset_id(dataset_id)
        src_dir = source_path if source_path is not None else self.raw_dir
        source_md5s = self._gate(src_dir)

        out_dir = dest_dir if dest_dir is not None else self.processed_dir
        out_dir.mkdir(parents=True, exist_ok=True)

        full, dose_stats = self._read_dose_response(src_dir / _DOSE_RESPONSE_FILENAME)
        analysis, filter_ledger = self._select_analysis_rows(full)
        treatment = self._read_treatment_info(src_dir / _TREATMENT_FILENAME)
        cell_lines = self._read_cell_line_info(src_dir / _CELL_LINE_FILENAME)
        pooling = self._read_pooling_info(src_dir / _POOLING_FILENAME)
        confounders = self._read_confounders(src_dir / _CONFOUNDERS_FILENAME)

        tables: list[tuple[str, pd.DataFrame, str, str]] = [
            ("dose_response.parquet", analysis, _DOSE_RESPONSE_FILENAME, "analysis"),
            ("dose_response_full.parquet", full, _DOSE_RESPONSE_FILENAME, "full"),
            ("treatment_info.parquet", treatment, _TREATMENT_FILENAME, "metadata"),
            ("cell_line_info.parquet", cell_lines, _CELL_LINE_FILENAME, "metadata"),
            ("pooling_info.parquet", pooling, _POOLING_FILENAME, "metadata"),
            ("confounders.parquet", confounders, _CONFOUNDERS_FILENAME, "covariates"),
        ]
        output_paths: list[Path] = []
        for filename, frame, source_file, role in tables:
            path = out_dir / filename
            write_parquet(
                frame,
                path,
                metadata={
                    "lantern.dataset_id": dataset_id,
                    "lantern.dataset_release": DOI,
                    "lantern.release_label": RELEASE_LABEL,
                    "lantern.license": LICENSE,
                    "lantern.source_file": source_file,
                    "lantern.source_md5": source_md5s[source_file],
                    "lantern.table_role": role,
                },
            )
            output_paths.append(path)
        output_sha256 = {path.name: sha256_file(path) for path in output_paths}

        row_counts = {
            "dose_response": int(analysis.shape[0]),
            "dose_response_full": int(full.shape[0]),
            "treatment_info": int(treatment.shape[0]),
            "cell_line_info": int(cell_lines.shape[0]),
            "pooling_info": int(pooling.shape[0]),
            "confounders": int(confounders.shape[0]),
        }
        analysis_stats = {
            "n_rows": int(analysis.shape[0]),
            "n_distinct_depmap_id": int(analysis["depmap_id"].nunique()),
            "n_distinct_broad_core_id": int(analysis["broad_core_id"].nunique()),
            "n_distinct_broad_id": int(analysis["broad_id"].nunique()),
            "n_distinct_name": int(analysis["name"].nunique()),
            "n_rows_missing_ic50": int(analysis["ic50"].isna().sum()),
            "n_rows_missing_auc": int(analysis["auc"].isna().sum()),
            "screen_id_counts": _value_counts(analysis["screen_id"]),
        }
        str_counts = {
            "cell_line_info": _boolean_counts(cell_lines[_STR_COLUMN]),
            "pooling_info": _boolean_counts(pooling[_STR_COLUMN]),
        }

        secondary_record, confounders_record = self.source_records()
        imported = ProvenanceRecord(
            kind="imported_artifact",
            name="prism-19q4-secondary-screen-import",
            description=(
                f"Parquet import of the pinned {RELEASE_LABEL} files. "
                "dose_response.parquet is the analysis table (STR-passing, "
                "identified, dedup-representative rows); dose_response_full.parquet "
                "preserves every parsed row with the same schema. Curve parameters "
                "are never averaged and ic50 is never imputed."
            ),
            source_name="PRISM Repurposing (Broad DepMap, Figshare)",
            source_url=f"https://doi.org/{DOI}",
            dataset_release=DOI,
            checksum_sha256=output_sha256["dose_response.parquet"],
            input_ids=[secondary_record.id, confounders_record.id],
            parameters={
                "dataset_id": dataset_id,
                "release_label": RELEASE_LABEL,
                "license": LICENSE,
                "checksum_verified": self.verify_checksums,
                "source_md5": source_md5s,
                "readme_file": _README_FILENAME,
                "readme_md5": source_md5s[_README_FILENAME],
                "str_policy": STR_POLICY,
                "dedup_rule": DEDUP_RULE,
                "dedup_key_columns": list(DEDUP_KEY_COLUMNS),
                "ic50_policy": IC50_POLICY,
                "missing_value_policy": MISSING_VALUE_POLICY,
                "screen_selection": (
                    list(self.screen_ids)
                    if self.screen_ids is not None
                    else "all screens retained (no screen filter applied)"
                ),
                "analysis_row_filters": filter_ledger,
                "dose_response_stats": dose_stats,
                "analysis_table_stats": analysis_stats,
                "str_profiling_counts": str_counts,
                "column_renames": {
                    "dose_response": {"disease.area": "disease_area"},
                    "treatment_info": {"disease.area": "disease_area"},
                    "confounders": {"<unnamed first column>": "ccle_name"},
                },
                "observed_source_discrepancies": [
                    "the vendored README documents a 'convergence' column that the "
                    "19Q4 v4 dose-response file does not carry",
                    "the README documents str_profiling_notes / "
                    "originally_assigned_depmap_id / originally_assigned_ccle_name "
                    "columns that the 19Q4 v4 cell-line-info file does not carry, so "
                    "no original-assignment fallback is even possible here",
                    "the README says 489 cell lines were screened; "
                    "depmap.org/repurposing says 499 (recorded, not reconciled)",
                ],
                "row_counts": row_counts,
                "output_files": [path.name for path in output_paths],
                "output_sha256": output_sha256,
            },
            software=collect_software_versions("pandas", "pyarrow"),
        )
        return ImportResult(
            output_paths=output_paths,
            provenance=imported,
            details={
                "row_counts": row_counts,
                "analysis_row_filters": filter_ledger,
                "dose_response_stats": dose_stats,
                "analysis_table_stats": analysis_stats,
                "screen_selection": (
                    list(self.screen_ids) if self.screen_ids is not None else "all"
                ),
                "source_provenance_ids": [secondary_record.id, confounders_record.id],
                "output_sha256": output_sha256,
            },
        )

    # --- per-file readers ---------------------------------------------------

    def _read_dose_response(self, path: Path) -> tuple[pd.DataFrame, dict[str, object]]:
        """Parse the dose-response table and mark STR/dedup status on every row.

        Returns the full frame (no rows dropped) and the measured statistics
        that go into provenance.
        """
        table = "dose_response"
        frame = _read_source_csv(path, table=table, low_memory=False)
        _require_exact_columns(frame, _DOSE_RESPONSE_RAW_COLUMNS, table=table)
        frame, _ = _normalize_columns(frame)
        _to_numeric(frame, _DOSE_RESPONSE_NUMERIC, table=table)
        _to_boolean(frame, _STR_COLUMN, table=table)
        _string_columns(frame, ("broad_id", "depmap_id", "ccle_name", "screen_id", "row_name"))
        _string_columns(frame, _ANNOTATION_COLUMNS)

        core = frame["broad_id"].str.extract(BROAD_CORE_ID_PATTERN, expand=False)
        n_without_core = int((frame["broad_id"].notna() & core.isna()).sum())
        frame["broad_core_id"] = core.fillna(frame["broad_id"])

        str_pass = frame[_STR_COLUMN].fillna(False).astype(bool)
        identified = frame["depmap_id"].notna()
        analysable = str_pass & identified
        subset = frame.loc[analysable]
        keys = list(DEDUP_KEY_COLUMNS)
        ordered = subset.sort_values(
            by=["r2", "broad_id"], ascending=[False, True], kind="stable", na_position="last"
        )
        representative_index = ordered.groupby(keys, sort=False, dropna=False).head(1).index
        group_size = subset.groupby(keys, sort=False, dropna=False)["broad_id"].transform("size")

        frame["is_dedup_representative"] = pd.Series(pd.NA, index=frame.index, dtype="boolean")
        frame.loc[subset.index, "is_dedup_representative"] = False
        frame.loc[representative_index, "is_dedup_representative"] = True
        frame["dedup_group_size"] = pd.Series(pd.NA, index=frame.index, dtype="Int64")
        frame.loc[subset.index, "dedup_group_size"] = group_size.astype("Int64")

        _categorize(frame, _ANNOTATION_COLUMNS)

        is_representative = frame["is_dedup_representative"].fillna(False).astype(bool)
        stats: dict[str, object] = {
            "n_rows": int(frame.shape[0]),
            "n_rows_str_pass": int(str_pass.sum()),
            "n_rows_str_fail": int((~str_pass).sum()),
            "n_str_fail_row_names": int(frame.loc[~str_pass, "row_name"].nunique()),
            "n_rows_missing_depmap_id": int(frame["depmap_id"].isna().sum()),
            "n_rows_missing_ic50": int(frame["ic50"].isna().sum()),
            "n_rows_missing_auc": int(frame["auc"].isna().sum()),
            "n_distinct_broad_id": int(frame["broad_id"].nunique()),
            "n_distinct_broad_core_id": int(frame["broad_core_id"].nunique()),
            "n_distinct_name": int(frame["name"].nunique()),
            "n_broad_id_without_core_match": n_without_core,
            "n_broad_core_ids_with_multiple_batches": int(
                (frame.groupby("broad_core_id", dropna=True)["broad_id"].nunique() > 1).sum()
            ),
            "n_names_with_multiple_broad_core_ids": int(
                (
                    frame.groupby("name", dropna=True, observed=True)["broad_core_id"].nunique() > 1
                ).sum()
            ),
            "n_dedup_groups": int(is_representative.sum()),
            "n_dedup_groups_collapsed": int(
                (frame.loc[is_representative, "dedup_group_size"] > 1).sum()
            ),
            "n_rows_dropped_by_dedup": int(analysable.sum()) - int(is_representative.sum()),
            "screen_id_counts": _value_counts(frame["screen_id"]),
        }
        return frame, stats

    def _select_analysis_rows(self, full: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, object]]:
        """Return the analysis table and the ledger of rows removed by each filter.

        Every filter is explicit and counted; no row leaves silently. The
        analysis table is a strict row-subset of the full table and keeps the
        identical schema.
        """
        ledger: dict[str, object] = {"n_rows_input": int(full.shape[0])}
        frame = full

        str_pass = frame[_STR_COLUMN].fillna(False).astype(bool)
        ledger["n_dropped_str_profiling_not_passed"] = int((~str_pass).sum())
        frame = frame.loc[str_pass]

        identified = frame["depmap_id"].notna()
        ledger["n_dropped_missing_depmap_id"] = int((~identified).sum())
        frame = frame.loc[identified]

        representative = frame["is_dedup_representative"].fillna(False).astype(bool)
        ledger["n_dropped_dedup_non_representative"] = int((~representative).sum())
        frame = frame.loc[representative]

        if self.screen_ids is not None:
            observed = {str(value) for value in full["screen_id"].dropna().unique()}
            unknown = sorted(set(self.screen_ids) - observed)
            if unknown:
                raise ValueError(
                    f"prism screen_ids {unknown} are not present in this release; "
                    f"observed screen ids: {sorted(observed)}"
                )
            selected = frame["screen_id"].isin(list(self.screen_ids))
            ledger["n_dropped_screen_selection"] = int((~selected).sum())
            frame = frame.loc[selected]
        else:
            ledger["n_dropped_screen_selection"] = 0

        ledger["n_rows_output"] = int(frame.shape[0])
        ledger["ic50_rows_kept_with_missing_ic50"] = int(frame["ic50"].isna().sum())
        return frame.reset_index(drop=True), ledger

    def _read_treatment_info(self, path: Path) -> pd.DataFrame:
        """Parse the replicate-collapsed treatment info (compound dictionary)."""
        table = "treatment_info"
        frame = _read_source_csv(path, table=table)
        _require_exact_columns(frame, _TREATMENT_RAW_COLUMNS, table=table)
        frame, _ = _normalize_columns(frame)
        _to_numeric(frame, ("dose",), table=table)
        _string_columns(
            frame, ("column_name", "broad_id", "screen_id", "compound_plate", *_ANNOTATION_COLUMNS)
        )
        frame["broad_core_id"] = (
            frame["broad_id"].str.extract(BROAD_CORE_ID_PATTERN, expand=False)
        ).fillna(frame["broad_id"])
        _categorize(frame, _ANNOTATION_COLUMNS)
        return frame

    def _read_cell_line_info(self, path: Path) -> pd.DataFrame:
        """Parse the cell-line info table (identity, tissue, STR flag)."""
        table = "cell_line_info"
        frame = _read_source_csv(path, table=table)
        _require_exact_columns(frame, _CELL_LINE_RAW_COLUMNS, table=table)
        frame, _ = _normalize_columns(frame)
        _to_boolean(frame, _STR_COLUMN, table=table)
        _string_columns(
            frame,
            (
                "row_name",
                "depmap_id",
                "ccle_name",
                "primary_tissue",
                "secondary_tissue",
                "tertiary_tissue",
            ),
        )
        return frame

    def _read_pooling_info(self, path: Path) -> pd.DataFrame:
        """Parse the pooling info table (pool_id / detection-pool batch covariates)."""
        table = "pooling_info"
        frame = _read_source_csv(path, table=table)
        _require_exact_columns(frame, _POOLING_RAW_COLUMNS, table=table)
        frame, _ = _normalize_columns(frame)
        _to_boolean(frame, _STR_COLUMN, table=table)
        _string_columns(
            frame,
            (
                "row_name",
                "depmap_id",
                "ccle_name",
                "screen_id",
                "analyte_id",
                "detection_pool",
                "minipool_id",
                "pool_id",
            ),
        )
        return frame

    def _read_confounders(self, path: Path) -> pd.DataFrame:
        """Parse Corsello's confounder matrix; the unnamed first column is the CCLE name."""
        table = "confounders"
        frame = _read_source_csv(path, table=table)
        frame, _ = _normalize_columns(frame)
        _require_columns(frame, _CONFOUNDERS_REQUIRED_COLUMNS, table=table)
        _string_columns(frame, ("ccle_name",))
        numeric = [column for column in frame.columns if column != "ccle_name"]
        _to_numeric(frame, numeric, table=table)
        return frame


def _file_params(entry: PrismFile) -> dict[str, object]:
    """Return the provenance-facing description of one pinned file."""
    return {
        "filename": entry.file.filename,
        "url": entry.file.url,
        "md5": entry.file.md5,
        "size_bytes": entry.file.size_bytes,
        "figshare_article": entry.figshare_article,
        "doi": entry.doi,
        "role": entry.role,
    }


def _value_counts(series: pd.Series) -> dict[str, int]:
    """Return ``{value: count}`` for a string/categorical column (missing excluded)."""
    counts = series.value_counts(dropna=True)
    return {str(value): int(count) for value, count in counts.items() if int(count) > 0}


def _boolean_counts(series: pd.Series) -> dict[str, int]:
    """Return ``{"true"/"false"/"missing": count}`` for a nullable boolean column."""
    counts = {"true": 0, "false": 0, "missing": int(series.isna().sum())}
    for value, count in series.value_counts(dropna=True).items():
        counts["true" if bool(value) else "false"] = int(count)
    return counts


def _fetch(url: str, dest: Path) -> None:
    """Stream ``url`` to ``dest`` (network access; module-level so tests can stub it)."""
    request = urllib.request.Request(url, headers={"User-Agent": "lantern-prism-adapter"})
    with (
        urllib.request.urlopen(request, timeout=_DOWNLOAD_TIMEOUT_S) as response,
        dest.open("wb") as handle,
    ):
        shutil.copyfileobj(response, handle)
