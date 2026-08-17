"""Tests for the real DepMap adapter (pinned DepMap Public 24Q4).

All fixture CSVs here are SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE: tiny
files (5 models x 6 genes incl the real column label 'WRN (7486)') that mimic
the verified real schemas. The pinned manifest is monkeypatched to the fixture
checksums so the real md5-verification code paths run without network access
and without the multi-hundred-MB release files.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest

from lantern.datasets import StubDatasetAdapter, get_adapter
from lantern.datasets.depmap import (
    DOI,
    FIGSHARE_ARTICLE,
    LICENSE,
    PINNED_FILES,
    RELEASE,
    ChecksumMismatchError,
    DepMapAdapter,
    PinnedFile,
)
from lantern.datasets.depmap import adapter as depmap_module
from lantern.provenance import ProvenanceChain, sha256_file
from lantern.storage.parquet import read_parquet, read_parquet_metadata

MODEL_IDS = ["ACH-000001", "ACH-000002", "ACH-000003", "ACH-000004", "ACH-000005"]
# 'WRN (7486)' is the real, contract-verified column label; the rest are synthetic.
GENE_COLUMNS = [
    "WRN (7486)",
    "SYNGENEA (101)",
    "SYNGENEB (102)",
    "SYNGENEC (103)",
    "SYNGENED (104)",
    "SYNGENEE (105)",
]

EXPECTED_DATASET_IDS = ["crispr-gene-effect", "model", "omics-signatures", "hotspot-mutations"]
EXPECTED_PARQUET_NAMES = {
    "crispr-gene-effect": "crispr_gene_effect.parquet",
    "model": "model.parquet",
    "omics-signatures": "omics_signatures.parquet",
    "hotspot-mutations": "hotspot_mutations.parquet",
}

# Real pinned values, verbatim from the release contract / Figshare-published md5s.
CONTRACT_MANIFEST = {
    "CRISPRGeneEffect.csv": ("6edf7ade09b9b34199210b559d4745d3", 428678699),
    "Model.csv": ("675210d17675f3517b0ce39a3c274f16", 645696),
    "OmicsSomaticMutationsMatrixHotspot.csv": ("a5aeb1deef897ead3c955c372148d840", 4210723),
    "OmicsSignatures.csv": ("14bdb13656a584dab52e2959a1e11c5a", 131912),
    "README.txt": ("54628c15a10b9ff6536db245cfed5231", 43103),
}


def _crispr_frame() -> pd.DataFrame:
    """Deterministic synthetic gene-effect matrix (models x genes)."""
    values = [
        [round(-1.0 + 0.1 * row + 0.01 * col, 4) for col in range(len(GENE_COLUMNS))]
        for row in range(len(MODEL_IDS))
    ]
    return pd.DataFrame(values, index=MODEL_IDS, columns=GENE_COLUMNS)


def _write_fixture_release(raw_dir: Path) -> None:
    """Write the five release files as tiny synthetic CSVs with real headers' shape."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    # CRISPRGeneEffect.csv: unnamed first header cell, rows=ModelID, wide gene columns.
    _crispr_frame().to_csv(raw_dir / "CRISPRGeneEffect.csv")
    # Model.csv: ModelID is a named column; subset of the real columns.
    pd.DataFrame(
        {
            "ModelID": MODEL_IDS,
            "CellLineName": [f"SYNLINE-{i}" for i in range(1, 6)],
            "OncotreeLineage": ["Bowel", "Bowel", "Uterus", "Lung", "Skin"],
            "CCLEName": [f"SYNLINE{i}_TISSUE" for i in range(1, 6)],
        }
    ).to_csv(raw_dir / "Model.csv", index=False)
    # OmicsSignatures.csv: unnamed ModelID index, MSIScore column.
    pd.DataFrame(
        {"MSIScore": [3.68, 25.0, 40.1, 1.02, 19.9], "Ploidy": [2.0, 2.1, 3.3, 2.0, 2.5]},
        index=MODEL_IDS,
    ).to_csv(raw_dir / "OmicsSignatures.csv")
    # Hotspot matrix: unnamed ModelID index, 'SYMBOL (entrez)' columns, 0/1 values.
    pd.DataFrame(
        {"KRAS (3845)": [0.0, 1.0, 0.0, 1.0, 0.0], "SYNGENEA (101)": [0.0] * 5},
        index=MODEL_IDS,
    ).to_csv(raw_dir / "OmicsSomaticMutationsMatrixHotspot.csv")
    (raw_dir / "README.txt").write_text(
        "SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE\n", encoding="utf-8"
    )


def _pin_fixtures(monkeypatch: pytest.MonkeyPatch, raw_dir: Path) -> tuple[PinnedFile, ...]:
    """Point the module's pinned manifest at the fixture files' real md5s/sizes."""
    manifest = tuple(
        PinnedFile(
            filename=pinned.filename,
            url=f"https://example.invalid/fixture/{pinned.filename}",
            md5=hashlib.md5((raw_dir / pinned.filename).read_bytes()).hexdigest(),
            size_bytes=(raw_dir / pinned.filename).stat().st_size,
        )
        for pinned in PINNED_FILES
    )
    monkeypatch.setattr(depmap_module, "PINNED_FILES", manifest)
    return manifest


@pytest.fixture
def fixture_adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[DepMapAdapter, Path]:
    """Adapter over a tmp data root with fixture raw files and a matching manifest."""
    data_root = tmp_path / "data"
    adapter = DepMapAdapter(data_root)
    _write_fixture_release(adapter.raw_dir)
    _pin_fixtures(monkeypatch, adapter.raw_dir)
    return adapter, adapter.raw_dir


def _no_fetch(self: DepMapAdapter, pinned: PinnedFile, dest_path: Path) -> None:
    raise AssertionError(f"unexpected network fetch attempted for {pinned.filename}")


# --- identity, manifest, and layout ----------------------------------------


def test_registry_returns_real_adapter(tmp_path: Path) -> None:
    adapter = get_adapter("depmap", tmp_path)
    assert isinstance(adapter, DepMapAdapter)
    assert not isinstance(adapter, StubDatasetAdapter)


def test_version_and_metadata_are_pinned_and_honest(tmp_path: Path) -> None:
    adapter = DepMapAdapter(tmp_path)
    assert adapter.version() == "DepMap Public 24Q4"
    meta = adapter.metadata()
    assert meta.source_name == "DepMap"
    assert meta.homepage_url == "https://depmap.org"
    assert meta.citation_hint is not None
    assert DOI in meta.citation_hint
    assert LICENSE in meta.citation_hint
    assert str(FIGSHARE_ARTICLE) in meta.citation_hint


def test_pinned_manifest_matches_contract_values() -> None:
    assert RELEASE == "DepMap Public 24Q4"
    assert FIGSHARE_ARTICLE == 27993248
    assert DOI == "10.25452/figshare.plus.27993248.v1"
    assert LICENSE == "CC BY 4.0"
    by_name = {pinned.filename: pinned for pinned in PINNED_FILES}
    assert set(by_name) == set(CONTRACT_MANIFEST)
    for filename, (md5, size_bytes) in CONTRACT_MANIFEST.items():
        pinned = by_name[filename]
        assert pinned.md5 == md5
        assert pinned.size_bytes == size_bytes
        assert pinned.url.startswith("https://ndownloader.figshare.com/files/")


def test_available_datasets_enumerates_four(tmp_path: Path) -> None:
    adapter = DepMapAdapter(tmp_path)
    infos = adapter.available_datasets()
    assert [info.dataset_id for info in infos] == EXPECTED_DATASET_IDS
    for info in infos:
        assert info.release == RELEASE
        assert info.formats == ["csv", "parquet"]


def test_dirs_use_pinned_release_layout(tmp_path: Path) -> None:
    adapter = DepMapAdapter(tmp_path)
    assert adapter.raw_dir == tmp_path / "raw" / "depmap" / "depmap-public-24q4"
    assert adapter.processed_dir == tmp_path / "processed" / "depmap" / "24q4"


def test_md5_file_matches_hashlib(tmp_path: Path) -> None:
    payload = b"SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE\n" * 100
    path = tmp_path / "sample.bin"
    path.write_bytes(payload)
    assert depmap_module._md5_file(path) == hashlib.md5(payload).hexdigest()


# --- download: verify, skip, fetch-missing, never overwrite ------------------


def test_download_skips_existing_verified_files(
    fixture_adapter: tuple[DepMapAdapter, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter, raw_dir = fixture_adapter
    monkeypatch.setattr(DepMapAdapter, "_fetch", _no_fetch)
    result = adapter.download("crispr-gene-effect")
    assert result == raw_dir
    # Idempotent: a second call still fetches nothing.
    assert adapter.download("model") == raw_dir


def test_download_fetches_only_missing_files(
    fixture_adapter: tuple[DepMapAdapter, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter, raw_dir = fixture_adapter
    original = (raw_dir / "Model.csv").read_bytes()
    (raw_dir / "Model.csv").unlink()
    fetched: list[str] = []

    def fake_fetch(self: DepMapAdapter, pinned: PinnedFile, dest_path: Path) -> None:
        fetched.append(pinned.filename)
        dest_path.write_bytes(original)

    monkeypatch.setattr(DepMapAdapter, "_fetch", fake_fetch)
    adapter.download("model")
    assert fetched == ["Model.csv"]
    assert (raw_dir / "Model.csv").read_bytes() == original
    # A retrieval record is written when something was fetched and none existed.
    retrieval_text = (raw_dir / "RETRIEVAL.txt").read_text(encoding="utf-8")
    assert "retrieved_at_utc=" in retrieval_text
    assert f"release={RELEASE}" in retrieval_text


def test_download_existing_checksum_mismatch_raises_and_preserves(
    fixture_adapter: tuple[DepMapAdapter, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter, raw_dir = fixture_adapter
    corrupted = b"corrupted-bytes-not-matching-manifest\n"
    (raw_dir / "OmicsSignatures.csv").write_bytes(corrupted)
    monkeypatch.setattr(DepMapAdapter, "_fetch", _no_fetch)
    with pytest.raises(ChecksumMismatchError, match=r"OmicsSignatures\.csv"):
        adapter.download("omics-signatures")
    # Never silently overwritten or re-fetched.
    assert (raw_dir / "OmicsSignatures.csv").read_bytes() == corrupted


def test_download_rejects_unknown_dataset_id(tmp_path: Path) -> None:
    adapter = DepMapAdapter(tmp_path)
    with pytest.raises(ValueError, match="crispr-gene-effect"):
        adapter.download("nope")


# --- import: round-trip, provenance, verification ----------------------------


def test_import_crispr_round_trip_preserves_modelid_and_gene_columns(
    fixture_adapter: tuple[DepMapAdapter, Path],
) -> None:
    adapter, _ = fixture_adapter
    result = adapter.import_data("crispr-gene-effect")
    out_path = adapter.processed_dir / "crispr_gene_effect.parquet"
    assert result.output_paths == [out_path]
    assert out_path.is_file()

    frame = read_parquet(out_path)
    # ModelID index preserved as an explicit column; gene labels byte-exact.
    assert list(frame.columns) == ["ModelID", *GENE_COLUMNS]
    assert list(frame["ModelID"]) == MODEL_IDS
    expected = _crispr_frame()
    for gene in GENE_COLUMNS:
        assert list(frame[gene]) == pytest.approx(list(expected[gene]))

    stored_meta = read_parquet_metadata(out_path)
    assert stored_meta["lantern.dataset_release"] == RELEASE
    assert stored_meta["lantern.dataset_id"] == "crispr-gene-effect"
    assert stored_meta["lantern.source_file"] == "CRISPRGeneEffect.csv"
    assert stored_meta["lantern.doi"] == DOI


def test_import_provenance_chain_links_source_to_artifact(
    fixture_adapter: tuple[DepMapAdapter, Path],
) -> None:
    adapter, _ = fixture_adapter
    result = adapter.import_data("omics-signatures")
    source = adapter.provenance()

    assert source.kind == "source_dataset"
    assert source.source_name == "DepMap"
    assert source.source_url == f"https://doi.org/{DOI}"
    assert source.dataset_release == RELEASE
    assert source.parameters["doi"] == DOI
    assert source.parameters["license"] == LICENSE
    assert source.parameters["figshare_article"] == FIGSHARE_ARTICLE
    assert {entry["filename"] for entry in source.parameters["files"]} == set(CONTRACT_MANIFEST)
    # Cached: stable id across calls, so all imports chain to one source record.
    assert adapter.provenance().id == source.id

    record = result.provenance
    assert record.kind == "imported_artifact"
    assert record.input_ids == [source.id]
    assert record.checksum_sha256 == sha256_file(result.output_paths[0])
    assert record.parameters["dataset_id"] == "omics-signatures"
    assert record.parameters["source_file"] == "OmicsSignatures.csv"
    assert record.parameters["n_rows"] == len(MODEL_IDS)
    assert record.parameters["transformations"]
    assert "pandas" in record.software

    chain = ProvenanceChain()
    chain.append(source)
    chain.append(record)
    lineage = chain.lineage(record.id)
    assert [entry.id for entry in lineage] == [record.id, source.id]


def test_import_all_four_datasets_emit_modelid_column(
    fixture_adapter: tuple[DepMapAdapter, Path],
) -> None:
    adapter, _ = fixture_adapter
    for dataset_id in EXPECTED_DATASET_IDS:
        result = adapter.import_data(dataset_id)
        out_path = adapter.processed_dir / EXPECTED_PARQUET_NAMES[dataset_id]
        assert result.output_paths == [out_path]
        frame = read_parquet(out_path)
        assert frame.columns[0] == "ModelID"
        assert list(frame["ModelID"]) == MODEL_IDS
        assert result.details["source_provenance_id"] == adapter.provenance().id


def test_import_verifies_source_md5(
    fixture_adapter: tuple[DepMapAdapter, Path],
) -> None:
    adapter, raw_dir = fixture_adapter
    (raw_dir / "CRISPRGeneEffect.csv").write_text("tampered\n", encoding="utf-8")
    with pytest.raises(ChecksumMismatchError, match="refusing to import"):
        adapter.import_data("crispr-gene-effect")


def test_import_missing_raw_file_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_root = tmp_path / "data"
    adapter = DepMapAdapter(data_root)
    _write_fixture_release(adapter.raw_dir)
    _pin_fixtures(monkeypatch, adapter.raw_dir)
    (adapter.raw_dir / "Model.csv").unlink()
    with pytest.raises(FileNotFoundError, match="run download first"):
        adapter.import_data("model")


def test_import_unknown_dataset_id_lists_available(tmp_path: Path) -> None:
    adapter = DepMapAdapter(tmp_path)
    with pytest.raises(ValueError, match="crispr-gene-effect"):
        adapter.import_data("nope")


def test_import_honors_explicit_source_path_and_dest_dir(
    fixture_adapter: tuple[DepMapAdapter, Path], tmp_path: Path
) -> None:
    adapter, raw_dir = fixture_adapter
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    moved = elsewhere / "Model.csv"
    moved.write_bytes((raw_dir / "Model.csv").read_bytes())
    dest = tmp_path / "custom-out"
    result = adapter.import_data("model", source_path=moved, dest_dir=dest)
    assert result.output_paths == [dest / "model.parquet"]
    assert (dest / "model.parquet").is_file()


# --- retrieval record --------------------------------------------------------


def test_provenance_reads_retrieval_txt_when_present(
    fixture_adapter: tuple[DepMapAdapter, Path],
) -> None:
    adapter, raw_dir = fixture_adapter
    (raw_dir / "RETRIEVAL.txt").write_text(
        "retrieved_at_utc=2026-08-17T06:02:22Z\n"
        f"release={RELEASE}\n"
        f"doi={DOI}\n"
        "url[Model.csv]=https://example.invalid/fixture/Model.csv\n",
        encoding="utf-8",
    )
    source = adapter.provenance()
    assert source.retrieved_at == datetime(2026, 8, 17, 6, 2, 22, tzinfo=UTC)
    retrieval = source.parameters["retrieval"]
    assert retrieval["release"] == RELEASE
    assert retrieval["doi"] == DOI


def test_provenance_without_retrieval_txt_leaves_retrieved_at_none(tmp_path: Path) -> None:
    adapter = DepMapAdapter(tmp_path)
    source = adapter.provenance()
    assert source.retrieved_at is None
    assert source.parameters["retrieval"] is None


# --- the UNPINNED 26Q1 cross-check release entry (ADR-0008 Track 2) ----------
#
# All fixture CSVs are SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE. The
# acquisition-record manifest is monkeypatched to the fixture checksums so the
# real md5-verification and default-entry-filter code paths run without the
# multi-hundred-MB release files. download() is exercised for real: it must
# ALWAYS raise.

from lantern.datasets.depmap import (  # noqa: E402  (grouped with the section they test)
    RELEASE_26Q1,
    RELEASE_26Q1_LABEL,
    UNPINNED_26Q1_FILES,
    DepMap26Q1UnpinnedAdapter,
    UnpinnedDownloadError,
    UnpinnedFile,
)
from lantern.datasets.depmap import unpinned as unpinned_module  # noqa: E402

UNPINNED_DATASET_IDS = ["crispr-gene-effect", "model", "global-signatures"]

# Real acquisition-record values, verbatim from
# data/raw/depmap/depmap-public-26q1-unpinned/RETRIEVAL.txt (server-supplied
# GCS md5s; NOT publisher-published — none exist for this portal-only release).
UNPINNED_CONTRACT_MANIFEST = {
    "CRISPRGeneEffect.csv": (
        "e4f75f92348388459c91401d20a9724e",
        440646050,
        "downloads-by-canonical-id/26q1-public-3b44.1/CRISPRGeneEffect.csv",
    ),
    "Model.csv": (
        "a15d75dffcc5219111ca39598948df9a",
        697455,
        "downloads-by-canonical-id/public-26q1-5bbf.37/Model.csv",
    ),
    "OmicsGlobalSignatures.csv": (
        "70795931333b44e188773c9097fb5c0d",
        328507,
        "downloads-by-canonical-id/public-26q1-5bbf.21/OmicsGlobalSignatures.csv",
    ),
    "OmicsProfiles.csv": (
        "5943032f3359af5894c30523ca32f2a8",
        671558,
        "downloads-by-canonical-id/public-26q1-5bbf.14/OmicsProfiles.csv",
    ),
    "README.txt": (
        "21469e5912e9deb841d0356c65a491da",
        47292,
        "downloads-by-canonical-id/public-26q1-5bbf.44/README.txt.txt",
    ),
}


def _global_signatures_frame() -> pd.DataFrame:
    """Per-SequencingID fixture: one non-default extra row per first two models."""
    rows = []
    for i, model_id in enumerate(MODEL_IDS, start=1):
        rows.append(
            {
                "SequencingID": f"CDS-SYN{i:03d}",
                "ModelID": model_id,
                "ModelConditionID": f"MC-SYN{i:03d}",
                "IsDefaultEntryForModel": "Yes",
                "IsDefaultEntryForMC": "Yes",
                "MSIScore": 3.0 + i,
                "Ploidy": 2.0,
            }
        )
    for i, model_id in enumerate(MODEL_IDS[:2], start=1):
        rows.append(
            {
                "SequencingID": f"CDS-SYNX{i:03d}",
                "ModelID": model_id,
                "ModelConditionID": f"MC-SYNX{i:03d}",
                "IsDefaultEntryForModel": "No",
                "IsDefaultEntryForMC": "No",
                "MSIScore": 99.0,
                "Ploidy": 2.0,
            }
        )
    return pd.DataFrame(rows)


def _write_unpinned_fixture_release(raw_dir: Path) -> None:
    """Write the five 26Q1 release files as tiny synthetic CSVs (real shapes)."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    # CRISPRGeneEffect.csv: unnamed first header cell, rows=ModelID.
    _crispr_frame().to_csv(raw_dir / "CRISPRGeneEffect.csv")
    pd.DataFrame(
        {
            "ModelID": MODEL_IDS,
            "CellLineName": [f"SYNLINE-{i}" for i in range(1, 6)],
            "OncotreeLineage": ["Bowel", "Bowel", "Uterus", "Lung", "Skin"],
            "CCLEName": [f"SYNLINE{i}_TISSUE" for i in range(1, 6)],
        }
    ).to_csv(raw_dir / "Model.csv", index=False)
    # OmicsGlobalSignatures.csv: unnamed positional index, per-SequencingID rows.
    _global_signatures_frame().to_csv(raw_dir / "OmicsGlobalSignatures.csv")
    pd.DataFrame({"ProfileID": ["PR-1"], "ModelID": [MODEL_IDS[0]]}).to_csv(
        raw_dir / "OmicsProfiles.csv", index=False
    )
    (raw_dir / "README.txt").write_text(
        "# DepMap Public 26Q1\nSYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE\n",
        encoding="utf-8",
    )


def _pin_unpinned_fixtures(monkeypatch: pytest.MonkeyPatch, raw_dir: Path) -> None:
    """Point the unpinned manifest at the fixture files' real md5s/sizes."""
    manifest = tuple(
        UnpinnedFile(
            filename=entry.filename,
            canonical_object_path=entry.canonical_object_path,
            md5=hashlib.md5((raw_dir / entry.filename).read_bytes()).hexdigest(),
            sha256=sha256_file(raw_dir / entry.filename),
            size_bytes=(raw_dir / entry.filename).stat().st_size,
            x_goog_generation=entry.x_goog_generation,
            last_modified=entry.last_modified,
        )
        for entry in UNPINNED_26Q1_FILES
    )
    monkeypatch.setattr(unpinned_module, "UNPINNED_26Q1_FILES", manifest)


@pytest.fixture
def unpinned_adapter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[DepMap26Q1UnpinnedAdapter, Path]:
    """Unpinned adapter over a tmp data root with fixture raw files."""
    data_root = tmp_path / "data"
    adapter = DepMap26Q1UnpinnedAdapter(data_root)
    _write_unpinned_fixture_release(adapter.raw_dir)
    _pin_unpinned_fixtures(monkeypatch, adapter.raw_dir)
    return adapter, adapter.raw_dir


def test_unpinned_registry_and_identity(tmp_path: Path) -> None:
    adapter = get_adapter("depmap-26q1-unpinned", tmp_path)
    assert isinstance(adapter, DepMap26Q1UnpinnedAdapter)
    assert not isinstance(adapter, DepMapAdapter)
    assert not isinstance(adapter, StubDatasetAdapter)
    # The version string itself carries the UNPINNED marker (ADR-0008 wording).
    assert adapter.version() == RELEASE_26Q1_LABEL
    assert "UNPINNED" in RELEASE_26Q1_LABEL
    meta = adapter.metadata()
    assert meta.source_name == "DepMap"
    assert "UNPINNED" in meta.description
    assert "ADR-0008" in meta.description
    assert meta.citation_hint is not None
    assert "no version DOI" in meta.citation_hint


def test_unpinned_dirs_are_separate_from_the_pinned_release(tmp_path: Path) -> None:
    adapter = DepMap26Q1UnpinnedAdapter(tmp_path)
    pinned = DepMapAdapter(tmp_path)
    assert adapter.raw_dir == tmp_path / "raw" / "depmap" / "depmap-public-26q1-unpinned"
    assert adapter.processed_dir == tmp_path / "processed" / "depmap" / "26q1-unpinned"
    assert adapter.raw_dir != pinned.raw_dir
    assert adapter.processed_dir != pinned.processed_dir


def test_unpinned_manifest_matches_acquisition_record() -> None:
    assert RELEASE_26Q1 == "DepMap Public 26Q1"
    by_name = {entry.filename: entry for entry in UNPINNED_26Q1_FILES}
    assert set(by_name) == set(UNPINNED_CONTRACT_MANIFEST)
    for filename, (md5, size_bytes, canonical) in UNPINNED_CONTRACT_MANIFEST.items():
        entry = by_name[filename]
        assert entry.md5 == md5
        assert entry.size_bytes == size_bytes
        assert entry.canonical_object_path == canonical
        # Canonical object paths, never expiring signed URLs (ADR-0008).
        assert entry.canonical_object_path.startswith("downloads-by-canonical-id/")
        assert "X-Goog" not in entry.canonical_object_path


def test_unpinned_available_datasets_enumerates_three(tmp_path: Path) -> None:
    adapter = DepMap26Q1UnpinnedAdapter(tmp_path)
    infos = adapter.available_datasets()
    assert [info.dataset_id for info in infos] == UNPINNED_DATASET_IDS
    for info in infos:
        assert info.release == RELEASE_26Q1_LABEL


def test_unpinned_download_always_raises_with_adr_pointer(tmp_path: Path) -> None:
    adapter = DepMap26Q1UnpinnedAdapter(tmp_path / "data")
    for dataset_id in UNPINNED_DATASET_IDS:
        with pytest.raises(UnpinnedDownloadError, match="0008-data-release-pinning"):
            adapter.download(dataset_id)
    with pytest.raises(UnpinnedDownloadError, match="signed and expire"):
        adapter.download("crispr-gene-effect")
    with pytest.raises(UnpinnedDownloadError, match=r"RETRIEVAL\.txt"):
        adapter.download("model")
    # Nothing is written anywhere.
    assert not (tmp_path / "data").exists()
    # An unknown dataset id fails id validation first.
    with pytest.raises(ValueError, match="crispr-gene-effect"):
        adapter.download("nope")


def test_unpinned_import_crispr_round_trip(
    unpinned_adapter: tuple[DepMap26Q1UnpinnedAdapter, Path],
) -> None:
    adapter, _ = unpinned_adapter
    result = adapter.import_data("crispr-gene-effect")
    out_path = adapter.processed_dir / "crispr_gene_effect.parquet"
    assert result.output_paths == [out_path]
    frame = read_parquet(out_path)
    assert list(frame.columns) == ["ModelID", *GENE_COLUMNS]
    assert list(frame["ModelID"]) == MODEL_IDS
    stored_meta = read_parquet_metadata(out_path)
    assert stored_meta["lantern.dataset_release"] == RELEASE_26Q1_LABEL
    assert "server-etag-verified" in stored_meta["lantern.source_md5_provenance"]
    assert stored_meta["lantern.provenance_class"] == "unpinned-cross-check (ADR-0008 Track 2)"


def test_unpinned_import_global_signatures_filters_and_preserves(
    unpinned_adapter: tuple[DepMap26Q1UnpinnedAdapter, Path],
) -> None:
    adapter, _ = unpinned_adapter
    result = adapter.import_data("global-signatures")
    filtered_path = adapter.processed_dir / "global_signatures.parquet"
    unfiltered_path = adapter.processed_dir / "global_signatures_unfiltered.parquet"
    # The default-entry filter is applied AND the unfiltered table preserved.
    assert result.output_paths == [filtered_path, unfiltered_path]
    filtered = read_parquet(filtered_path)
    unfiltered = read_parquet(unfiltered_path)
    assert len(unfiltered) == len(MODEL_IDS) + 2  # two non-default extra rows
    assert len(filtered) == len(MODEL_IDS)
    assert set(filtered["IsDefaultEntryForModel"]) == {"Yes"}
    assert sorted(filtered["ModelID"]) == MODEL_IDS
    assert filtered["ModelID"].is_unique
    assert 99.0 not in set(filtered["MSIScore"])  # non-default rows filtered out
    assert 99.0 in set(unfiltered["MSIScore"])  # ... but preserved unfiltered
    record = result.provenance
    assert record.parameters["n_rows_unfiltered"] == len(MODEL_IDS) + 2
    assert record.parameters["n_rows_default_entry"] == len(MODEL_IDS)
    assert record.parameters["n_unique_model_ids"] == len(MODEL_IDS)
    assert any("IsDefaultEntryForModel" in step for step in record.parameters["transformations"])


def test_unpinned_import_refuses_duplicate_default_entries(
    unpinned_adapter: tuple[DepMap26Q1UnpinnedAdapter, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter, raw_dir = unpinned_adapter
    frame = _global_signatures_frame()
    frame.loc[frame.index[-1], "IsDefaultEntryForModel"] = "Yes"  # duplicate model default
    frame.to_csv(raw_dir / "OmicsGlobalSignatures.csv")
    _pin_unpinned_fixtures(monkeypatch, raw_dir)
    with pytest.raises(ChecksumMismatchError, match="one row per model"):
        adapter.import_data("global-signatures")


def test_unpinned_import_verifies_md5_against_acquisition_values(
    unpinned_adapter: tuple[DepMap26Q1UnpinnedAdapter, Path],
) -> None:
    adapter, raw_dir = unpinned_adapter
    (raw_dir / "Model.csv").write_text("tampered\n", encoding="utf-8")
    with pytest.raises(ChecksumMismatchError, match="server-etag"):
        adapter.import_data("model")


def test_unpinned_import_missing_file_points_at_adr(tmp_path: Path) -> None:
    adapter = DepMap26Q1UnpinnedAdapter(tmp_path / "data")
    with pytest.raises(FileNotFoundError, match="0008-data-release-pinning"):
        adapter.import_data("model")


def test_unpinned_provenance_record_is_track_two(
    unpinned_adapter: tuple[DepMap26Q1UnpinnedAdapter, Path],
) -> None:
    adapter, _ = unpinned_adapter
    source = adapter.provenance()
    assert source.kind == "source_dataset"
    assert source.name == "depmap-public-26q1-unpinned"
    assert source.dataset_release == RELEASE_26Q1_LABEL
    assert source.source_url == "https://depmap.org/portal/data_page/?tab=allData"
    assert "UNPINNED" in source.description
    params = source.parameters
    assert params["provenance_class"] == "unpinned-cross-check (ADR-0008 Track 2)"
    assert params["pinned"] is False
    assert params["version_doi"] is None
    assert params["publisher_checksums"] is None
    assert "server-etag-verified" in params["checksum_provenance"]
    assert {entry["filename"] for entry in params["files"]} == set(UNPINNED_CONTRACT_MANIFEST)
    assert source.retrieved_at is not None
    # Cached: all imports chain to one stable source id.
    assert adapter.provenance().id == source.id
    result = adapter.import_data("model")
    assert result.provenance.input_ids == [source.id]
    assert result.provenance.parameters["provenance_class"] == (
        "unpinned-cross-check (ADR-0008 Track 2)"
    )
