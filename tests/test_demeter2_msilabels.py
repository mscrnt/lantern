"""Tests for the demeter2 and msilabels adapters.

All fixtures here are tiny in-test constructions mimicking the verified real
schemas — SYNTHETIC TEST DATA, NOT BIOLOGICAL EVIDENCE. No network access and
no real data files are required.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

import openpyxl
import pandas as pd
import pytest

from lantern.datasets import get_adapter, list_adapters
from lantern.datasets.demeter2 import Demeter2Adapter
from lantern.datasets.demeter2 import adapter as demeter2_module
from lantern.datasets.manifest import (
    ChecksumMismatchError,
    ManifestFile,
    md5_file,
    read_retrieved_at,
)
from lantern.datasets.msilabels import MsiLabelsAdapter
from lantern.provenance import ProvenanceChain

ALL_ADAPTERS = [
    "demeter2",
    "depmap",
    "depmap-26q1-unpinned",
    "gdc",
    "literature",
    "msilabels",
    "prism",
    "pubchem",
    "synthetic",
]

LINES = [
    "LINE1_LARGE_INTESTINE",
    "LINE2_LUNG",
    "LINE3_OVARY",
    "LINE4_STOMACH",
    "LINE5_ENDOMETRIUM",
]


# --- fixture builders (tiny, schema-mimicking) ------------------------------


def _write_demeter2_raw(raw_dir: Path) -> None:
    """Write tiny CSVs mimicking the verified DEMETER2 DRIVE file schemas."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / "D2_DRIVE_gene_dep_scores.csv").write_text(
        '"","LINE1_LARGE_INTESTINE","LINE2_LUNG","LINE3_OVARY"\n'
        '"WRN (7486)",-1.2,-0.1,-0.5\n'
        '"BLM (641)",0.1,0.2,-0.2\n',
        encoding="utf-8",
    )
    (raw_dir / "D2_DRIVE_CL_data.csv").write_text(
        '"","gene_slope","CL_slope"\n'
        '"LINE1_LARGE_INTESTINE",0.7,1.5\n'
        '"LINE2_LUNG",0.8,1.3\n'
        '"LINE3_OVARY",0.9,1.1\n',
        encoding="utf-8",
    )
    (raw_dir / "sample_info.csv").write_text(
        '"CCLE_ID","disease","in_DRIVE"\n'
        '"LINE1_LARGE_INTESTINE","colorectal",TRUE\n'
        '"LINE2_LUNG","lung",TRUE\n'
        '"LINE3_OVARY","ovary",FALSE\n',
        encoding="utf-8",
    )


def _write_chan_fixture(path: Path) -> None:
    """5 lines covering MSI/MSS/indeterminate/NA with literal 'NA' in numeric columns."""
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Supplementary Table 1"
    header = ["CCLE_ID", "Lineage", "GDSC_MSI", "CCLE_MSI"]
    header += ["DRIVE_WRN_D2", "CRISPR_WRN_CERES", "avg_WRN_dep", "is_WRN_dep"]
    sheet.append(header)
    # The real sheet uses 'NA' as its missing marker in most numeric columns
    # and 'NaN' in avg_WRN_dep; both appear here on purpose.
    sheet.append([LINES[0], "colorectal", "MSI-H", "MSI", -1.5, -1.2, -1.35, True])
    sheet.append([LINES[1], "lung", "MSS/MSI-L", "MSS", "NA", 0.1, "NaN", False])
    sheet.append([LINES[2], "ovary", "NA", "indeterminate", 0.0, "NA", 0.05, False])
    sheet.append([LINES[3], "gastric", "NA", "NA", "NA", "NA", "NA", "NA"])
    sheet.append([LINES[4], "endometrium", "MSI-H", "MSI", -0.9, -1.0, -0.95, True])
    workbook.save(path)


def _write_ghandi_fixture(path: Path) -> None:
    """5 lines mimicking the Ghandi 'MSI calls' sheet, dotted column names included."""
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "MSI calls"
    sheet.append(["CCLE_ID", "depMapID", "CCLE.hc.msi_del", "GDSC.msi.call", "CCLE.MSI.call"])
    sheet.append([LINES[0], "ACH-000001", 258, "MSI-H", "inferred-MSI"])
    sheet.append([LINES[1], "ACH-000002", "NA", "MSS/MSI-L", "inferred-MSS"])
    sheet.append([LINES[2], "ACH-000003", 12, "NA", "undetermined"])
    sheet.append([LINES[3], "ACH-000004", 44, "NA", "inferred-MSS"])
    sheet.append([LINES[4], "ACH-000005", 431, "MSI-H", "inferred-MSI"])
    workbook.save(path)


def _write_msilabels_raw(raw_root: Path) -> tuple[Path, Path]:
    chan_dir = raw_root / "chan2019-supplements"
    ghandi_dir = raw_root / "ccle2019-supplements"
    chan_dir.mkdir(parents=True, exist_ok=True)
    ghandi_dir.mkdir(parents=True, exist_ok=True)
    chan_path = chan_dir / "Chan2019_Supp_Table_1.xlsx"
    ghandi_path = ghandi_dir / "Ghandi2019_Suppl_Table_7.xlsx"
    _write_chan_fixture(chan_path)
    _write_ghandi_fixture(ghandi_path)
    return chan_path, ghandi_path


# --- registry ---------------------------------------------------------------


def test_registry_lists_all_adapters(tmp_path: Path) -> None:
    assert list_adapters() == ALL_ADAPTERS
    assert isinstance(get_adapter("demeter2", tmp_path), Demeter2Adapter)
    assert isinstance(get_adapter("msilabels", tmp_path), MsiLabelsAdapter)


# --- demeter2 ---------------------------------------------------------------


def test_demeter2_metadata_version_and_dirs(tmp_path: Path) -> None:
    adapter = Demeter2Adapter(tmp_path)
    assert adapter.version() == "v6"
    assert adapter.raw_dir == tmp_path / "raw" / "demeter2-v6"
    assert adapter.processed_dir == tmp_path / "processed" / "demeter2-v6"
    meta = adapter.metadata()
    assert meta.citation_hint is not None
    assert "10.1038/s41467-018-06916-5" in meta.citation_hint
    assert "figshare" in meta.homepage_url
    infos = adapter.available_datasets()
    assert [info.dataset_id for info in infos] == ["d2-drive"]
    assert infos[0].release == "v6"
    # No RETRIEVAL.txt on disk -> retrieval time honestly unknown.
    assert adapter.provenance().retrieved_at is None


def test_demeter2_source_provenance_and_retrieved_at(tmp_path: Path) -> None:
    adapter = Demeter2Adapter(tmp_path / "data", verify_checksums=False)
    adapter.raw_dir.mkdir(parents=True)
    (adapter.raw_dir / "RETRIEVAL.txt").write_text(
        "retrieved_at_utc=2026-08-17T06:13:46Z\nrelease=DEMETER2 v6\n", encoding="utf-8"
    )
    record = adapter.provenance()
    assert record.kind == "source_dataset"
    assert record.dataset_release == "v6"
    assert record.retrieved_at == datetime(2026, 8, 17, 6, 13, 46, tzinfo=UTC)
    assert record.parameters["doi"] == "10.6084/m9.figshare.6025238.v6"
    assert record.parameters["doi_cited_by_chan"] == "10.6084/m9.figshare.6025238.v4"
    assert record.parameters["license"] == "CC BY 4.0"
    assert "10.1038/s41467-018-06916-5" in record.parameters["citation"]
    filenames = [entry["filename"] for entry in record.parameters["files"]]
    assert filenames == ["D2_DRIVE_gene_dep_scores.csv", "D2_DRIVE_CL_data.csv", "sample_info.csv"]
    assert adapter.provenance().id == record.id  # cached


def test_demeter2_import_transposes_to_lines_by_genes(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    adapter = Demeter2Adapter(data_root, verify_checksums=False)
    _write_demeter2_raw(adapter.raw_dir)
    result = adapter.import_data("d2-drive")

    out_dir = data_root / "processed" / "demeter2-v6"
    scores_path = out_dir / "drive_gene_dep_scores.parquet"
    assert result.output_paths == [
        scores_path,
        out_dir / "drive_cl_data.parquet",
        out_dir / "sample_info.parquet",
    ]

    scores = pd.read_parquet(scores_path)
    assert list(scores.columns) == ["CCLE_ID", "WRN (7486)", "BLM (641)"]
    assert list(scores["CCLE_ID"]) == ["LINE1_LARGE_INTESTINE", "LINE2_LUNG", "LINE3_OVARY"]
    assert scores.loc[0, "WRN (7486)"] == pytest.approx(-1.2)
    assert scores.loc[1, "WRN (7486)"] == pytest.approx(-0.1)
    assert scores.loc[2, "BLM (641)"] == pytest.approx(-0.2)

    cl_data = pd.read_parquet(out_dir / "drive_cl_data.parquet")
    assert list(cl_data.columns) == ["CCLE_ID", "gene_slope", "CL_slope"]
    sample_info = pd.read_parquet(out_dir / "sample_info.parquet")
    assert sample_info["in_DRIVE"].dtype == bool

    assert result.details["n_cell_lines"] == 3
    assert result.details["n_genes"] == 2

    # Provenance chain: source_dataset -> imported_artifact.
    record = result.provenance
    assert record.kind == "imported_artifact"
    assert record.input_ids == [adapter.provenance().id]
    assert record.parameters["checksum_verified"] is False
    assert "transpose" in record.parameters["transformation"]
    chain = ProvenanceChain()
    chain.append(adapter.provenance())
    chain.append(record)
    lineage = chain.lineage(record.id)
    assert [entry.id for entry in lineage] == [record.id, adapter.provenance().id]


def test_demeter2_import_md5_gate_rejects_unpinned_bytes(tmp_path: Path) -> None:
    adapter = Demeter2Adapter(tmp_path / "data")  # verification on by default
    _write_demeter2_raw(adapter.raw_dir)
    with pytest.raises(ChecksumMismatchError, match="md5 mismatch"):
        adapter.import_data("d2-drive")


def test_demeter2_import_missing_file_and_unknown_id(tmp_path: Path) -> None:
    adapter = Demeter2Adapter(tmp_path / "data", verify_checksums=False)
    adapter.raw_dir.mkdir(parents=True)
    with pytest.raises(FileNotFoundError, match="D2_DRIVE_gene_dep_scores"):
        adapter.import_data("d2-drive")
    with pytest.raises(ValueError, match="d2-drive"):
        adapter.import_data("nope")


def test_demeter2_download_skips_valid_and_fetches_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = Demeter2Adapter(tmp_path / "data")
    raw = adapter.raw_dir
    raw.mkdir(parents=True)
    cl_path = raw / "D2_DRIVE_CL_data.csv"
    cl_path.write_text("cl-data-fixture\n", encoding="utf-8")
    sample_path = raw / "sample_info.csv"
    sample_path.write_text("sample-info-fixture\n", encoding="utf-8")
    missing_content = b"gene-dep-fixture\n"

    manifest = (
        ManifestFile(
            filename="D2_DRIVE_gene_dep_scores.csv",
            url="https://example.invalid/gene-dep",
            md5=hashlib.md5(missing_content).hexdigest(),
            size_bytes=len(missing_content),
        ),
        ManifestFile(
            filename="D2_DRIVE_CL_data.csv",
            url="https://example.invalid/cl-data",
            md5=md5_file(cl_path),
            size_bytes=cl_path.stat().st_size,
        ),
        ManifestFile(
            filename="sample_info.csv",
            url="https://example.invalid/sample-info",
            md5=md5_file(sample_path),
            size_bytes=sample_path.stat().st_size,
        ),
    )
    monkeypatch.setattr(demeter2_module, "_FILES", manifest)
    fetched: list[str] = []

    def fake_fetch(url: str, dest: Path) -> None:
        fetched.append(url)
        dest.write_bytes(missing_content)

    monkeypatch.setattr(demeter2_module, "_fetch", fake_fetch)

    returned = adapter.download("d2-drive")
    assert returned == raw
    assert fetched == ["https://example.invalid/gene-dep"]  # only the missing file
    assert (raw / "D2_DRIVE_gene_dep_scores.csv").read_bytes() == missing_content
    assert not (raw / "D2_DRIVE_gene_dep_scores.csv.part").exists()

    # Idempotent: second call verifies everything in place and fetches nothing.
    adapter.download("d2-drive")
    assert fetched == ["https://example.invalid/gene-dep"]


def test_demeter2_download_rejects_corrupt_existing_before_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = Demeter2Adapter(tmp_path / "data")
    raw = adapter.raw_dir
    raw.mkdir(parents=True)
    (raw / "D2_DRIVE_gene_dep_scores.csv").write_text("corrupted\n", encoding="utf-8")

    def explode(url: str, dest: Path) -> None:
        raise AssertionError("network fetch attempted despite corrupt existing file")

    monkeypatch.setattr(demeter2_module, "_fetch", explode)
    with pytest.raises(ChecksumMismatchError, match="D2_DRIVE_gene_dep_scores"):
        adapter.download("d2-drive")


# --- msilabels --------------------------------------------------------------


def test_msilabels_version_metadata_and_download_raises(tmp_path: Path) -> None:
    adapter = MsiLabelsAdapter(tmp_path / "data")
    # md5-anchored identifier, never an invented release string.
    assert adapter.version() == "chan-1adc34ee-ghandi-bddcc7a1"
    assert adapter.processed_dir == tmp_path / "data" / "processed" / "msi-labels"
    meta = adapter.metadata()
    assert meta.citation_hint is not None
    assert "10.1038/s41586-019-1102-x" in meta.citation_hint
    assert "not redistributable" in meta.description
    infos = adapter.available_datasets()
    assert [info.dataset_id for info in infos] == ["msi-labels"]
    assert infos[0].release == adapter.version()
    with pytest.raises(NotImplementedError, match="vendored"):
        adapter.download("msi-labels")


def test_msilabels_import_parses_defensively(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_msilabels_raw(data_root / "raw")
    adapter = MsiLabelsAdapter(data_root, verify_checksums=False)
    result = adapter.import_data("msi-labels")

    out_dir = data_root / "processed" / "msi-labels"
    assert result.output_paths == [
        out_dir / "chan2019_supp_t1.parquet",
        out_dir / "ghandi2019_msi_calls.parquet",
    ]

    chan = pd.read_parquet(out_dir / "chan2019_supp_t1.parquet")
    assert list(chan["CCLE_ID"]) == LINES
    # CCLE_MSI is categorical and keeps 'NA' as a real category, never dropped.
    assert isinstance(chan["CCLE_MSI"].dtype, pd.CategoricalDtype)
    assert set(chan["CCLE_MSI"].cat.categories) == {"MSI", "MSS", "indeterminate", "NA"}
    # Literal 'NA' strings in numeric columns become missing values.
    assert chan["DRIVE_WRN_D2"].dtype == "float64"
    assert chan["DRIVE_WRN_D2"].isna().tolist() == [False, True, False, True, False]
    assert chan.loc[0, "DRIVE_WRN_D2"] == pytest.approx(-1.5)
    assert chan["CRISPR_WRN_CERES"].isna().tolist() == [False, False, True, True, False]
    # Literal 'NaN' strings (used by the real avg_WRN_dep column) also become missing.
    assert chan["avg_WRN_dep"].dtype == "float64"
    assert chan["avg_WRN_dep"].isna().tolist() == [False, True, False, True, False]
    # Boolean column with 'NA' becomes nullable boolean.
    assert chan["is_WRN_dep"].dtype == "boolean"
    assert bool(chan.loc[0, "is_WRN_dep"]) is True
    assert bool(pd.isna(chan.loc[3, "is_WRN_dep"]))
    # Text columns keep the literal 'NA' string verbatim.
    assert chan["GDSC_MSI"].tolist() == ["MSI-H", "MSS/MSI-L", "NA", "NA", "MSI-H"]

    ghandi = pd.read_parquet(out_dir / "ghandi2019_msi_calls.parquet")
    # Dotted names normalized to identifier-safe columns; all columns preserved.
    assert list(ghandi.columns) == [
        "CCLE_ID",
        "depMapID",
        "CCLE_hc_msi_del",
        "GDSC_msi_call",
        "CCLE_MSI_call",
    ]
    assert ghandi["CCLE_hc_msi_del"].dtype == "float64"
    assert ghandi["CCLE_hc_msi_del"].isna().tolist() == [False, True, False, False, False]
    assert isinstance(ghandi["CCLE_MSI_call"].dtype, pd.CategoricalDtype)
    assert set(ghandi["CCLE_MSI_call"].cat.categories) == {
        "inferred-MSI",
        "inferred-MSS",
        "undetermined",
    }
    assert ghandi["GDSC_msi_call"].tolist() == ["MSI-H", "MSS/MSI-L", "NA", "NA", "MSI-H"]
    assert ghandi["depMapID"].tolist() == [f"ACH-00000{i}" for i in range(1, 6)]

    assert result.details["chan_ccle_msi_counts"] == {
        "MSI": 2,
        "MSS": 1,
        "indeterminate": 1,
        "NA": 1,
    }
    assert result.provenance.parameters["column_renames"]["ghandi2019_msi_calls"] == {
        "CCLE.hc.msi_del": "CCLE_hc_msi_del",
        "GDSC.msi.call": "GDSC_msi_call",
        "CCLE.MSI.call": "CCLE_MSI_call",
    }


def test_msilabels_provenance_two_sources_linked(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    chan_path, _ = _write_msilabels_raw(data_root / "raw")
    (chan_path.parent / "RETRIEVAL.txt").write_text(
        "retrieved_at_utc=2026-08-16T23:05Z (Playwright browser session)\n", encoding="utf-8"
    )
    adapter = MsiLabelsAdapter(data_root, verify_checksums=False)
    result = adapter.import_data("msi-labels")

    chan_record, ghandi_record = adapter.source_records()
    assert chan_record.kind == "source_dataset"
    assert ghandi_record.kind == "source_dataset"
    assert adapter.provenance() is chan_record  # primary instrument record

    assert "10.1038/s41586-019-1102-x" in chan_record.parameters["citation"]
    assert "PMC6580861" in chan_record.parameters["citation"]
    assert "PMC6697103" in ghandi_record.parameters["citation"]
    assert chan_record.source_url is not None
    assert chan_record.source_url.endswith("Supp_Table_1.xlsx")
    assert ghandi_record.source_url is not None
    assert ghandi_record.source_url.endswith("Suppl_Table_7.xlsx")
    assert chan_record.dataset_release == "md5:1adc34ee627e038e7c54f6cbe1f375dd"
    assert ghandi_record.dataset_release == "md5:bddcc7a1dbbf59f1e374eafeadadcfb0"
    for record in (chan_record, ghandi_record):
        assert "do not redistribute" in record.parameters["license"]
    # RETRIEVAL.txt sidecar parsed (note text after the timestamp is ignored).
    assert chan_record.retrieved_at == datetime(2026, 8, 16, 23, 5, tzinfo=UTC)
    assert ghandi_record.retrieved_at is None  # no sidecar -> honestly unknown

    imported = result.provenance
    assert imported.kind == "imported_artifact"
    assert imported.input_ids == [chan_record.id, ghandi_record.id]
    chain = ProvenanceChain()
    chain.append(chan_record)
    chain.append(ghandi_record)
    chain.append(imported)
    lineage = chain.lineage(imported.id)
    assert {entry.id for entry in lineage} == {chan_record.id, ghandi_record.id, imported.id}


def test_msilabels_import_md5_gate_rejects_unpinned_bytes(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_msilabels_raw(data_root / "raw")
    adapter = MsiLabelsAdapter(data_root)  # verification on by default
    with pytest.raises(ChecksumMismatchError, match="Chan2019_Supp_Table_1"):
        adapter.import_data("msi-labels")


def test_msilabels_import_missing_file_and_unknown_id(tmp_path: Path) -> None:
    adapter = MsiLabelsAdapter(tmp_path / "data", verify_checksums=False)
    with pytest.raises(FileNotFoundError, match="Chan2019_Supp_Table_1"):
        adapter.import_data("msi-labels")
    with pytest.raises(ValueError, match="msi-labels"):
        adapter.import_data("nope")


# --- manifest helpers -------------------------------------------------------


def test_read_retrieved_at_handles_missing_and_malformed(tmp_path: Path) -> None:
    assert read_retrieved_at(tmp_path) is None  # no sidecar
    sidecar = tmp_path / "RETRIEVAL.txt"
    sidecar.write_text("release=v6\n", encoding="utf-8")
    assert read_retrieved_at(tmp_path) is None  # key absent
    sidecar.write_text("retrieved_at_utc=not-a-timestamp\n", encoding="utf-8")
    assert read_retrieved_at(tmp_path) is None  # malformed -> unknown, never invented
    sidecar.write_text("retrieved_at_utc=2026-08-17T06:13:46Z\n", encoding="utf-8")
    assert read_retrieved_at(tmp_path) == datetime(2026, 8, 17, 6, 13, 46, tzinfo=UTC)
