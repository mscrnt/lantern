"""Tests for the PRISM Repurposing 19Q4 adapter.

Every fixture here is a tiny in-test CSV carrying the REAL verified headers of
the pinned files — SYNTHETIC TEST DATA, NOT BIOLOGICAL EVIDENCE. No network
access and no real data files are required.

The three dossier correctness requirements each have dedicated coverage:
STR-profiling failures excluded from the analysis table but preserved in full,
the explicit ``broad_id`` -> drug dedup rule, and ``ic50`` treated as
legitimately missing (never imputed, never a reason to drop a row).
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest

from lantern.datasets import get_adapter, list_adapters
from lantern.datasets.manifest import ChecksumMismatchError, ManifestFile, md5_file
from lantern.datasets.prism import PrismAdapter, split_annotation_list
from lantern.datasets.prism import adapter as prism_module
from lantern.provenance import ProvenanceChain
from lantern.storage.parquet import read_parquet_metadata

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

DOSE_RESPONSE_HEADER = (
    "broad_id,depmap_id,ccle_name,screen_id,upper_limit,lower_limit,slope,r2,auc,ec50,ic50,"
    "name,moa,target,disease.area,indication,smiles,phase,passed_str_profiling,row_name"
)

# Seven rows exercising: a plain row, a null-ic50 row, a duplicate broad_id
# batch pair sharing one compound core, an STR-failure row (identity retracted
# to 'NA', original assignment surviving only in row_name), a second-screen
# row, and a broad_id that does not match the compound-core pattern.
_ANNOTATION_A = (
    'cytarabine,ribonucleotide reductase inhibitor,"POLA1, POLB",hematologic malignancy,'
    '"acute lymphoblastic leukemia (ALL), acute myeloid leukemia (AML)","Nc1ccn, Nc1ccn",Launched'
)
_ANNOTATION_B = "8-bromo-cGMP,NA,NA,NA,NA,OCC1CC1,Preclinical"
_ANNOTATION_C = "control-compound,NA,NA,NA,NA,CCO,Preclinical"

DOSE_RESPONSE_ROWS = (
    # 1: plain STR-passing row, ic50 present
    f"BRD-K71847383-001-12-5,ACH-000001,LINE1_LARGE_INTESTINE,HTS002,1,0.2,-0.5,0.91,0.42,0.8,"
    f"0.55,{_ANNOTATION_A},TRUE,ACH-000001",
    # 2: STR-passing row whose ic50 is legitimately missing (non-responder)
    f"BRD-K71847383-001-12-5,ACH-000002,LINE2_UTERUS,HTS002,1,0.95,-0.05,0.30,1.05,5.0,NA,"
    f"{_ANNOTATION_A},TRUE,ACH-000002",
    # 3 + 4: two batches of ONE compound core on the same line and screen
    f"BRD-A00077618-236-07-6,ACH-000001,LINE1_LARGE_INTESTINE,HTS002,1,0.99,-0.02,0.10,1.03,9.1,"
    f"NA,{_ANNOTATION_B},TRUE,ACH-000001",
    f"BRD-A00077618-999-01-1,ACH-000001,LINE1_LARGE_INTESTINE,HTS002,1,0.31,-0.44,0.80,0.61,1.2,"
    f"2.5,{_ANNOTATION_B},TRUE,ACH-000001",
    # 5: STR failure — identity retracted, original assignment only in row_name
    f"BRD-K71847383-001-12-5,NA,NA,HTS002,1,1.02,-0.01,0.05,1.11,7.7,NA,{_ANNOTATION_A},FALSE,"
    f"ACH-000003_FAILED_STR",
    # 6: same compound and line as row 1 but the other screen (not a duplicate)
    f"BRD-K71847383-001-12-5,ACH-000001,LINE1_LARGE_INTESTINE,MTS010,1,0.4,-0.3,0.77,0.66,1.4,NA,"
    f"{_ANNOTATION_A},TRUE,ACH-000001",
    # 7: broad_id without the BRD compound-core pattern -> documented fallback
    f"CTRL-00001-001,ACH-000002,LINE2_UTERUS,HTS002,1,0.5,-0.2,0.55,0.88,2.2,3.3,{_ANNOTATION_C},"
    f"TRUE,ACH-000002",
)

TREATMENT_CSV = (
    "column_name,broad_id,dose,screen_id,compound_plate,name,moa,target,disease.area,indication,"
    "smiles,phase\n"
    "BRD-K71847383-001-12-5::0.00061::HTS002::PLATE1,BRD-K71847383-001-12-5,0.00061,HTS002,"
    'PLATE1,cytarabine,ribonucleotide reductase inhibitor,"POLA1, POLB",hematologic malignancy,'
    '"acute lymphoblastic leukemia (ALL)","Nc1ccn, Nc1ccn",Launched\n'
    "BRD-A00077618-236-07-6::0.00244::HTS002::PLATE1,BRD-A00077618-236-07-6,0.00244,HTS002,"
    "PLATE1,8-bromo-cGMP,NA,NA,NA,NA,OCC1CC1,Preclinical\n"
)

CELL_LINE_CSV = (
    "row_name,depmap_id,ccle_name,primary_tissue,secondary_tissue,tertiary_tissue,"
    "passed_str_profiling\n"
    "ACH-000001,ACH-000001,LINE1_LARGE_INTESTINE,large_intestine,colorectal,,TRUE\n"
    "ACH-000002,ACH-000002,LINE2_UTERUS,uterus,uterus_endometrium,,TRUE\n"
    "ACH-000003,NA,NA,lung,lung_NSC,lung_squamous,FALSE\n"
    "CTLBC-001,NA,NA,NA,NA,NA,NA\n"
)

POOLING_CSV = (
    "row_name,depmap_id,passed_str_profiling,ccle_name,screen_id,analyte_id,detection_pool,"
    "minipool_id,pool_id\n"
    "ACH-000001,ACH-000001,TRUE,LINE1_LARGE_INTESTINE,HTS002,Analyte 401,PR500.CS5.2,NA,P901\n"
    "ACH-000002,ACH-000002,TRUE,LINE2_UTERUS,HTS002,Analyte 410,PR500.CS5.2,NA,P904\n"
    "ACH-000003,NA,FALSE,NA,HTS002,Analyte 411,PR500.CS5.2,NA,P904\n"
)

CONFOUNDERS_CSV = (
    ",cell_culture_Adherent,pool_id_P901,pool_id_P904,doubling_time,mean_ssmd\n"
    "LINE1_LARGE_INTESTINE,1.0,1.0,0.0,45.32,7.91\n"
    "LINE2_UTERUS,1.0,0.0,1.0,38.17,7.06\n"
)

README_TEXT = "prism_repurposing_secondary\n\nSynthetic fixture stand-in for the vendored README.\n"


def _dose_response_csv(rows: tuple[str, ...] = DOSE_RESPONSE_ROWS) -> str:
    return DOSE_RESPONSE_HEADER + "\n" + "\n".join(rows) + "\n"


def _write_prism_raw(raw_dir: Path, *, dose_response: str | None = None) -> Path:
    """Write tiny CSVs carrying the real PRISM headers into ``raw_dir``."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "secondary-screen-dose-response-curve-parameters.csv": (
            dose_response if dose_response is not None else _dose_response_csv()
        ),
        "secondary-screen-replicate-collapsed-treatment-info.csv": TREATMENT_CSV,
        "secondary-screen-cell-line-info.csv": CELL_LINE_CSV,
        "secondary-screen-pooling-info.csv": POOLING_CSV,
        "secondary-screen-readme.txt": README_TEXT,
        "Confounders.csv": CONFOUNDERS_CSV,
    }
    for filename, content in files.items():
        (raw_dir / filename).write_text(content, encoding="utf-8")
    return raw_dir


def _import_fixture(tmp_path: Path, **kwargs: object) -> tuple[PrismAdapter, Path]:
    """Build an adapter over fixture bytes (checksum gate off) and run the import."""
    data_root = tmp_path / "data"
    adapter = PrismAdapter(data_root, verify_checksums=False, **kwargs)  # type: ignore[arg-type]
    _write_prism_raw(adapter.raw_dir)
    return adapter, data_root


# --- registry ---------------------------------------------------------------


def test_registry_includes_prism(tmp_path: Path) -> None:
    assert list_adapters() == ALL_ADAPTERS
    assert len(ALL_ADAPTERS) == 9
    assert isinstance(get_adapter("prism", tmp_path), PrismAdapter)


# --- pins, metadata, directories -------------------------------------------


def test_prism_pins_metadata_and_dirs(tmp_path: Path) -> None:
    adapter = PrismAdapter(tmp_path / "data")
    # The immutable article version DOI is the release identifier, not "19Q4".
    assert adapter.version() == "10.6084/m9.figshare.9393293.v4"
    assert adapter.raw_dir == tmp_path / "data" / "raw" / "prism-repurposing-19q4"
    assert adapter.processed_dir == tmp_path / "data" / "processed" / "prism-19q4"

    meta = adapter.metadata()
    assert meta.citation_hint is not None
    # Hyphenation is load-bearing: "anticancer" returns 0 Europe PMC hits.
    assert "anti-cancer" in meta.citation_hint
    assert "10.1038/s43018-019-0018-6" in meta.citation_hint
    assert "PMID 32613204" in meta.citation_hint
    assert "single-dose" in meta.description  # why 19Q4 and not 23Q2/24Q2

    infos = adapter.available_datasets()
    assert [info.dataset_id for info in infos] == ["secondary-screen"]
    assert infos[0].release == "10.6084/m9.figshare.9393293.v4"
    assert adapter.provenance().retrieved_at is None  # no sidecar -> honestly unknown


def test_prism_manifest_pins_six_files() -> None:
    pins = {entry.file.filename: entry for entry in prism_module.FILES}
    assert set(pins) == {
        "secondary-screen-dose-response-curve-parameters.csv",
        "secondary-screen-replicate-collapsed-treatment-info.csv",
        "secondary-screen-cell-line-info.csv",
        "secondary-screen-pooling-info.csv",
        "secondary-screen-readme.txt",
        "Confounders.csv",
    }
    dose = pins["secondary-screen-dose-response-curve-parameters.csv"]
    assert dose.file.md5 == "e629b9d505ad3d6bf65fde96f1c54bee"
    assert dose.file.size_bytes == 264340589
    assert dose.file.url == "https://ndownloader.figshare.com/files/20237739"
    assert dose.doi == "10.6084/m9.figshare.9393293.v4"
    # The confounder matrix is published as a separate Figshare article.
    confounders = pins["Confounders.csv"]
    assert confounders.figshare_article == "10277810"
    assert confounders.doi == "10.6084/m9.figshare.10277810.v1"
    assert confounders.file.md5 == "98e6513e334be180a4d55dd7abd48ded"
    assert all(
        entry.file.url.startswith("https://ndownloader.figshare.com/files/")
        for entry in prism_module.FILES
    )


def test_prism_source_records_cover_both_articles(tmp_path: Path) -> None:
    adapter = PrismAdapter(tmp_path / "data")
    adapter.raw_dir.mkdir(parents=True)
    (adapter.raw_dir / "RETRIEVAL.txt").write_text(
        "retrieved_at_utc=2026-08-17T08:59:08Z\nrelease=PRISM Repurposing 19Q4 secondary screen\n",
        encoding="utf-8",
    )
    secondary, confounders = adapter.source_records()
    assert adapter.provenance() is secondary  # primary pin
    assert adapter.source_records()[0].id == secondary.id  # cached

    for record in (secondary, confounders):
        assert record.kind == "source_dataset"
        assert record.retrieved_at == datetime(2026, 8, 17, 8, 59, 8, tzinfo=UTC)
        assert record.parameters["license"] == "CC BY 4.0"
        assert "anti-cancer" in record.parameters["citation"]

    assert secondary.dataset_release == "10.6084/m9.figshare.9393293.v4"
    assert secondary.parameters["figshare_article"] == "9393293"
    assert "anticancer" in secondary.parameters["citation_query_note"]
    secondary_files = secondary.parameters["files"]
    assert len(secondary_files) == 5
    assert {entry["md5"] for entry in secondary_files} == {
        "e629b9d505ad3d6bf65fde96f1c54bee",
        "54765b3639f91cede751378d694e3583",
        "6737b4aa9fd85404fd2f0cf825b037e4",
        "74d2e9b1d9c8a574f2a9db3bc206f397",
        "421d0bbadec381adc0d7981ee7e16bd7",
    }
    assert confounders.dataset_release == "10.6084/m9.figshare.10277810.v1"
    assert [entry["filename"] for entry in confounders.parameters["files"]] == ["Confounders.csv"]


# --- requirement (a): STR profiling ----------------------------------------


def test_str_failures_excluded_from_analysis_but_preserved_in_full(tmp_path: Path) -> None:
    adapter, data_root = _import_fixture(tmp_path)
    result = adapter.import_data("secondary-screen")

    out_dir = data_root / "processed" / "prism-19q4"
    assert result.output_paths == [
        out_dir / "dose_response.parquet",
        out_dir / "dose_response_full.parquet",
        out_dir / "treatment_info.parquet",
        out_dir / "cell_line_info.parquet",
        out_dir / "pooling_info.parquet",
        out_dir / "confounders.parquet",
    ]

    full = pd.read_parquet(out_dir / "dose_response_full.parquet")
    analysis = pd.read_parquet(out_dir / "dose_response.parquet")
    assert len(full) == 7  # every parsed row preserved
    assert len(analysis) == 5

    # The failing row survives in full, with its identity retracted to missing
    # and the original assignment preserved verbatim in row_name only.
    failing = full[full["passed_str_profiling"] == False]  # noqa: E712
    assert len(failing) == 1
    assert bool(failing["depmap_id"].isna().all())
    assert bool(failing["ccle_name"].isna().all())
    assert failing["row_name"].tolist() == ["ACH-000003_FAILED_STR"]
    # ... and never leaks into the analysis table under any identity.
    assert bool(analysis["passed_str_profiling"].all())
    assert "ACH-000003" not in set(analysis["depmap_id"])
    assert "ACH-000003_FAILED_STR" not in set(analysis["row_name"])

    # Identical schema: the analysis table is a strict row-subset of the full one.
    assert list(analysis.columns) == list(full.columns)

    ledger = result.provenance.parameters["analysis_row_filters"]
    assert ledger["n_rows_input"] == 7
    assert ledger["n_dropped_str_profiling_not_passed"] == 1
    assert ledger["n_dropped_missing_depmap_id"] == 0
    assert ledger["n_rows_output"] == 5
    stats = result.provenance.parameters["dose_response_stats"]
    assert stats["n_rows_str_pass"] == 6
    assert stats["n_rows_str_fail"] == 1
    assert stats["n_str_fail_row_names"] == 1
    assert "never used as an identity" in result.provenance.parameters["str_policy"]
    assert result.details["row_counts"]["dose_response"] == 5
    assert result.details["row_counts"]["dose_response_full"] == 7


# --- requirement (b): broad_id -> drug dedup -------------------------------


def test_dedup_rule_collapses_batches_and_is_recorded(tmp_path: Path) -> None:
    adapter, data_root = _import_fixture(tmp_path)
    result = adapter.import_data("secondary-screen")
    out_dir = data_root / "processed" / "prism-19q4"
    full = pd.read_parquet(out_dir / "dose_response_full.parquet")
    analysis = pd.read_parquet(out_dir / "dose_response.parquet")

    # Both batches of the shared compound core are present in the full table...
    batches = full[full["broad_core_id"] == "BRD-A00077618"]
    assert sorted(batches["broad_id"]) == [
        "BRD-A00077618-236-07-6",
        "BRD-A00077618-999-01-1",
    ]
    assert batches["dedup_group_size"].tolist() == [2, 2]
    assert sorted(batches["is_dedup_representative"].tolist()) == [False, True]
    # ... and exactly the higher-r2 batch represents the drug in the analysis table.
    kept = analysis[analysis["broad_core_id"] == "BRD-A00077618"]
    assert kept["broad_id"].tolist() == ["BRD-A00077618-999-01-1"]
    assert kept["r2"].tolist() == [0.80]
    # Curve parameters are never averaged: the surviving AUC is a real fitted value.
    assert kept["auc"].tolist() == [0.61]

    # Same compound + line on a different screen is a different measurement, not
    # a duplicate: both screens survive.
    same_compound = analysis[analysis["broad_core_id"] == "BRD-K71847383"]
    assert sorted(same_compound["screen_id"]) == ["HTS002", "HTS002", "MTS010"]

    # A broad_id that does not match the compound-core pattern falls back to the
    # full id and is counted, never silently reshaped.
    fallback = full[full["broad_id"] == "CTRL-00001-001"]
    assert fallback["broad_core_id"].tolist() == ["CTRL-00001-001"]

    params = result.provenance.parameters
    assert params["dedup_key_columns"] == ["broad_core_id", "depmap_id", "screen_id"]
    assert "drug-BATCH" in params["dedup_rule"]
    assert "NEVER averaged" in params["dedup_rule"]
    stats = params["dose_response_stats"]
    assert stats["n_dedup_groups"] == 5
    assert stats["n_dedup_groups_collapsed"] == 1
    assert stats["n_rows_dropped_by_dedup"] == 1
    assert stats["n_broad_id_without_core_match"] == 1
    assert stats["n_broad_core_ids_with_multiple_batches"] == 1
    assert params["analysis_row_filters"]["n_dropped_dedup_non_representative"] == 1


# --- requirement (c): ic50 is legitimately missing --------------------------


def test_missing_ic50_is_never_imputed_and_never_drops_a_row(tmp_path: Path) -> None:
    adapter, data_root = _import_fixture(tmp_path)
    result = adapter.import_data("secondary-screen")
    out_dir = data_root / "processed" / "prism-19q4"
    analysis = pd.read_parquet(out_dir / "dose_response.parquet")

    # The non-responder row (ic50 = 'NA') is present with a real AUC.
    non_responder = analysis[analysis["depmap_id"] == "ACH-000002"]
    non_responder = non_responder[non_responder["broad_core_id"] == "BRD-K71847383"]
    assert len(non_responder) == 1
    assert bool(non_responder["ic50"].isna().all())
    assert non_responder["auc"].tolist() == [1.05]

    # Missing means missing: never 0, never an imputed value.
    assert analysis["ic50"].dtype == "float64"
    assert int(analysis["ic50"].isna().sum()) == 2
    assert (analysis["ic50"].dropna() > 0).all()

    params = result.provenance.parameters
    assert "no imputation, ever" in params["ic50_policy"]
    assert params["analysis_row_filters"]["ic50_rows_kept_with_missing_ic50"] == 2
    assert params["dose_response_stats"]["n_rows_missing_ic50"] == 4
    assert params["analysis_table_stats"]["n_rows_missing_ic50"] == 2
    assert params["analysis_table_stats"]["n_rows_missing_auc"] == 0


# --- parsing, typing, and the annotation traps ------------------------------


def test_import_types_and_missing_marker_policy(tmp_path: Path) -> None:
    adapter, data_root = _import_fixture(tmp_path)
    adapter.import_data("secondary-screen")
    out_dir = data_root / "processed" / "prism-19q4"

    analysis = pd.read_parquet(out_dir / "dose_response.parquet")
    assert "disease_area" in analysis.columns  # dotted source name normalized
    assert "disease.area" not in analysis.columns
    assert analysis["auc"].dtype == "float64"
    assert analysis["passed_str_profiling"].dtype == "boolean"
    # 'NA' annotations become missing, not a fake MOA class.
    unannotated = analysis[analysis["broad_core_id"] == "BRD-A00077618"]
    assert bool(unannotated["moa"].isna().all())

    cell_lines = pd.read_parquet(out_dir / "cell_line_info.parquet")
    assert cell_lines["passed_str_profiling"].dtype == "boolean"
    assert cell_lines["passed_str_profiling"].tolist()[:2] == [True, True]
    assert cell_lines["passed_str_profiling"].isna().tolist() == [False, False, False, True]
    assert bool(cell_lines.loc[2, "depmap_id"] is None or pd.isna(cell_lines.loc[2, "depmap_id"]))

    pooling = pd.read_parquet(out_dir / "pooling_info.parquet")
    assert bool(pooling["minipool_id"].isna().all())  # 'NA' marker -> missing
    assert pooling["pool_id"].tolist() == ["P901", "P904", "P904"]

    treatment = pd.read_parquet(out_dir / "treatment_info.parquet")
    assert treatment["dose"].dtype == "float64"
    assert treatment["broad_core_id"].tolist() == ["BRD-K71847383", "BRD-A00077618"]

    confounders = pd.read_parquet(out_dir / "confounders.parquet")
    assert next(iter(confounders.columns)) == "ccle_name"  # unnamed index column named
    assert confounders["doubling_time"].dtype == "float64"
    assert confounders["ccle_name"].tolist() == ["LINE1_LARGE_INTESTINE", "LINE2_UTERUS"]

    metadata = read_parquet_metadata(out_dir / "dose_response.parquet")
    assert metadata["lantern.dataset_release"] == "10.6084/m9.figshare.9393293.v4"
    assert metadata["lantern.table_role"] == "analysis"
    assert read_parquet_metadata(out_dir / "dose_response_full.parquet")["lantern.table_role"] == (
        "full"
    )


def test_split_annotation_list_handles_the_source_traps() -> None:
    # comma-joined gene list
    assert split_annotation_list("POLA1, POLB, POLD1") == ["POLA1", "POLB", "POLD1"]
    # smiles repeated comma-joined: the repeats collapse to one structure
    assert split_annotation_list("Nc1ccn, Nc1ccn, Nc1ccn") == ["Nc1ccn"]
    # genuinely different structures are both returned, never silently reduced
    assert split_annotation_list("CCO, OCC1CC1") == ["CCO", "OCC1CC1"]
    # missing markers carry no annotation
    assert split_annotation_list("NA") == []
    assert split_annotation_list("") == []
    assert split_annotation_list(None) == []
    assert split_annotation_list(float("nan")) == []


def test_schema_guard_rejects_unexpected_header(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    adapter = PrismAdapter(data_root, verify_checksums=False)
    bad_header = DOSE_RESPONSE_HEADER.replace(",ic50,", ",ic_50,")
    _write_prism_raw(
        adapter.raw_dir,
        dose_response=bad_header + "\n" + "\n".join(DOSE_RESPONSE_ROWS) + "\n",
    )
    with pytest.raises(ValueError, match="unexpected schema"):
        adapter.import_data("secondary-screen")


def test_unexpected_str_token_rejected(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    adapter = PrismAdapter(data_root, verify_checksums=False)
    rows = list(DOSE_RESPONSE_ROWS)
    rows[0] = rows[0].replace(",TRUE,ACH-000001", ",yes,ACH-000001")
    _write_prism_raw(adapter.raw_dir, dose_response=_dose_response_csv(tuple(rows)))
    with pytest.raises(ValueError, match="unexpected boolean tokens"):
        adapter.import_data("secondary-screen")


# --- screen selection -------------------------------------------------------


def test_screen_selection_is_explicit_and_logged(tmp_path: Path) -> None:
    adapter, data_root = _import_fixture(tmp_path, screen_ids=["MTS010"])
    result = adapter.import_data("secondary-screen")
    analysis = pd.read_parquet(data_root / "processed" / "prism-19q4" / "dose_response.parquet")
    assert analysis["screen_id"].tolist() == ["MTS010"]
    assert result.provenance.parameters["screen_selection"] == ["MTS010"]
    assert result.provenance.parameters["analysis_row_filters"]["n_dropped_screen_selection"] == 4


def test_screen_selection_default_keeps_all_screens_and_says_so(tmp_path: Path) -> None:
    adapter, _ = _import_fixture(tmp_path)
    result = adapter.import_data("secondary-screen")
    selection = result.provenance.parameters["screen_selection"]
    assert isinstance(selection, str)
    assert "all screens retained" in selection
    assert result.provenance.parameters["analysis_table_stats"]["screen_id_counts"] == {
        "HTS002": 4,
        "MTS010": 1,
    }


def test_unknown_screen_id_rejected_rather_than_silently_empty(tmp_path: Path) -> None:
    adapter, _ = _import_fixture(tmp_path, screen_ids=["MTS999"])
    with pytest.raises(ValueError, match="MTS999"):
        adapter.import_data("secondary-screen")


# --- provenance chain -------------------------------------------------------


def test_provenance_chain_links_both_source_records(tmp_path: Path) -> None:
    adapter, data_root = _import_fixture(tmp_path)
    result = adapter.import_data("secondary-screen")
    secondary, confounders = adapter.source_records()

    imported = result.provenance
    assert imported.kind == "imported_artifact"
    assert imported.input_ids == [secondary.id, confounders.id]
    assert imported.dataset_release == "10.6084/m9.figshare.9393293.v4"
    assert imported.parameters["checksum_verified"] is False
    assert imported.parameters["readme_file"] == "secondary-screen-readme.txt"
    assert imported.parameters["readme_md5"] == "421d0bbadec381adc0d7981ee7e16bd7"
    discrepancies = imported.parameters["observed_source_discrepancies"]
    assert any("convergence" in entry for entry in discrepancies)
    assert any("originally_assigned" in entry for entry in discrepancies)

    analysis_path = data_root / "processed" / "prism-19q4" / "dose_response.parquet"
    assert imported.checksum_sha256 == imported.parameters["output_sha256"]["dose_response.parquet"]
    assert analysis_path.is_file()

    chain = ProvenanceChain()
    chain.append(secondary)
    chain.append(confounders)
    chain.append(imported)
    chain.validate()
    lineage = chain.lineage(imported.id)
    assert {entry.id for entry in lineage} == {secondary.id, confounders.id, imported.id}


# --- integrity gates --------------------------------------------------------


def test_import_md5_gate_rejects_unpinned_bytes(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    adapter = PrismAdapter(data_root)  # verification on by default
    _write_prism_raw(adapter.raw_dir)
    with pytest.raises(ChecksumMismatchError, match="md5 mismatch"):
        adapter.import_data("secondary-screen")


def test_import_missing_file_and_unknown_dataset_id(tmp_path: Path) -> None:
    adapter = PrismAdapter(tmp_path / "data", verify_checksums=False)
    adapter.raw_dir.mkdir(parents=True)
    with pytest.raises(FileNotFoundError, match="dose-response-curve-parameters"):
        adapter.import_data("secondary-screen")
    with pytest.raises(ValueError, match="secondary-screen"):
        adapter.import_data("nope")
    with pytest.raises(ValueError, match="secondary-screen"):
        adapter.download("nope")


# --- download ---------------------------------------------------------------


def _fixture_manifest(raw: Path, missing_content: bytes) -> tuple[prism_module.PrismFile, ...]:
    """Manifest over fixture bytes: one file absent, the rest present and valid."""
    entries: list[prism_module.PrismFile] = []
    for entry in prism_module.FILES:
        filename = entry.file.filename
        path = raw / filename
        if path.is_file():
            md5 = md5_file(path)
            size = path.stat().st_size
        else:
            md5 = hashlib.md5(missing_content).hexdigest()
            size = len(missing_content)
        entries.append(
            prism_module.PrismFile(
                file=ManifestFile(
                    filename=filename,
                    url=f"https://example.invalid/{filename}",
                    md5=md5,
                    size_bytes=size,
                ),
                figshare_article=entry.figshare_article,
                doi=entry.doi,
                role=entry.role,
            )
        )
    return tuple(entries)


def test_download_verifies_existing_and_fetches_only_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = PrismAdapter(tmp_path / "data")
    raw = _write_prism_raw(adapter.raw_dir)
    (raw / "Confounders.csv").unlink()  # the one file to fetch
    missing_content = CONFOUNDERS_CSV.encode("utf-8")
    monkeypatch.setattr(prism_module, "FILES", _fixture_manifest(raw, missing_content))

    fetched: list[str] = []

    def fake_fetch(url: str, dest: Path) -> None:
        fetched.append(url)
        dest.write_bytes(missing_content)

    monkeypatch.setattr(prism_module, "_fetch", fake_fetch)

    returned = adapter.download("secondary-screen")
    assert returned == raw
    assert fetched == ["https://example.invalid/Confounders.csv"]
    assert (raw / "Confounders.csv").read_bytes() == missing_content
    assert not (raw / "Confounders.csv.part").exists()

    # Idempotent: everything verifies, nothing is re-fetched.
    adapter.download("secondary-screen")
    assert len(fetched) == 1


def test_download_rejects_corrupt_existing_before_any_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = PrismAdapter(tmp_path / "data")
    _write_prism_raw(adapter.raw_dir)  # fixture bytes, real pinned md5s

    def explode(url: str, dest: Path) -> None:
        raise AssertionError("network fetch attempted despite a corrupt existing file")

    monkeypatch.setattr(prism_module, "_fetch", explode)
    with pytest.raises(ChecksumMismatchError, match="prism raw file"):
        adapter.download("secondary-screen")


def test_download_discards_a_bad_transfer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = PrismAdapter(tmp_path / "data")
    raw = _write_prism_raw(adapter.raw_dir)
    (raw / "Confounders.csv").unlink()
    monkeypatch.setattr(
        prism_module, "FILES", _fixture_manifest(raw, CONFOUNDERS_CSV.encode("utf-8"))
    )

    def bad_fetch(url: str, dest: Path) -> None:
        dest.write_bytes(b"truncated transfer")

    monkeypatch.setattr(prism_module, "_fetch", bad_fetch)
    with pytest.raises(ChecksumMismatchError, match=r"prism download Confounders\.csv"):
        adapter.download("secondary-screen")
    assert not (raw / "Confounders.csv").exists()
    assert not (raw / "Confounders.csv.part").exists()
