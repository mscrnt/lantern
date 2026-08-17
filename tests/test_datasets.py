"""Tests for the dataset adapter base, registry, stub adapters, and synthetic adapter.

All generated fixtures here are SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from lantern.datasets import (
    AdapterMetadata,
    DatasetAdapter,
    StubDatasetAdapter,
    get_adapter,
    list_adapters,
    register_adapter,
)
from lantern.datasets import registry as registry_module
from lantern.datasets.depmap import DepMapAdapter
from lantern.datasets.gdc import GdcAdapter
from lantern.datasets.literature import LiteratureAdapter
from lantern.datasets.pubchem import PubChemAdapter
from lantern.datasets.synthetic import (
    DEFAULT_SEED,
    DESIGNED_POSITIVE_GENE,
    N_CELL_LINES,
    N_GENES,
    N_MUTANT,
    NOISE_SHIFTS,
    SYNTHETIC_LABEL,
    SyntheticAdapter,
    generate_demo_dependency,
)
from lantern.provenance import ProvenanceChain, sha256_file

STUB_CASES = [
    (GdcAdapter, "gdc", "https://gdc.cancer.gov"),
    (PubChemAdapter, "pubchem", "https://pubchem.ncbi.nlm.nih.gov"),
]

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


# --- registry ---------------------------------------------------------------


def test_list_adapters_contains_all_registered() -> None:
    assert list_adapters() == ALL_ADAPTERS


def test_get_adapter_instantiates_with_data_root(tmp_path: Path) -> None:
    adapter = get_adapter("synthetic", tmp_path)
    assert isinstance(adapter, SyntheticAdapter)
    assert adapter.data_root == tmp_path


def test_get_adapter_unknown_name_lists_available(tmp_path: Path) -> None:
    with pytest.raises(KeyError) as excinfo:
        get_adapter("does-not-exist", tmp_path)
    message = str(excinfo.value)
    for name in ALL_ADAPTERS:
        assert name in message


def test_register_duplicate_name_rejected() -> None:
    class Duplicate(StubDatasetAdapter):
        name = "synthetic"
        planned_milestone = "never"

        def metadata(self) -> AdapterMetadata:
            return AdapterMetadata(source_name="x", homepage_url="x", description="x")

    with pytest.raises(ValueError, match="already registered"):
        register_adapter(Duplicate)
    assert list_adapters() == ALL_ADAPTERS


def test_register_missing_or_invalid_name_rejected() -> None:
    class NoName(DatasetAdapter):  # type: ignore[abstract]
        pass

    class BadName(StubDatasetAdapter):
        name = "Not A Valid Name"
        planned_milestone = "never"

        def metadata(self) -> AdapterMetadata:
            return AdapterMetadata(source_name="x", homepage_url="x", description="x")

    with pytest.raises(ValueError, match="name"):
        register_adapter(NoName)
    with pytest.raises(ValueError, match="name"):
        register_adapter(BadName)


def test_register_and_get_new_adapter(tmp_path: Path) -> None:
    class TestOnlyAdapter(StubDatasetAdapter):
        name = "testonly"
        planned_milestone = "test fixture only"

        def metadata(self) -> AdapterMetadata:
            return AdapterMetadata(
                source_name="test-only", homepage_url="none", description=SYNTHETIC_LABEL
            )

    try:
        returned = register_adapter(TestOnlyAdapter)
        assert returned is TestOnlyAdapter  # usable as a decorator
        assert "testonly" in list_adapters()
        adapter = get_adapter("testonly", tmp_path)
        assert isinstance(adapter, TestOnlyAdapter)
    finally:
        registry_module._ADAPTERS.pop("testonly", None)
    assert "testonly" not in list_adapters()


# --- stub adapters ----------------------------------------------------------


@pytest.mark.parametrize(("adapter_cls", "name", "homepage"), STUB_CASES)
def test_stub_metadata_is_honest(
    adapter_cls: type[StubDatasetAdapter], name: str, homepage: str, tmp_path: Path
) -> None:
    adapter = adapter_cls(tmp_path)
    assert adapter.name == name
    meta = adapter.metadata()
    assert isinstance(meta, AdapterMetadata)
    assert meta.homepage_url == homepage
    assert meta.citation_hint is None  # never fabricated
    assert adapter.version() is None  # no release pinned, never invented
    assert adapter.provenance() is None
    assert adapter.available_datasets() == []


@pytest.mark.parametrize(("adapter_cls", "name", "homepage"), STUB_CASES)
def test_stub_download_and_import_raise_documented_error(
    adapter_cls: type[StubDatasetAdapter], name: str, homepage: str, tmp_path: Path
) -> None:
    adapter = adapter_cls(tmp_path)
    for call in (
        lambda: adapter.download("anything"),
        lambda: adapter.import_data("anything"),
    ):
        with pytest.raises(NotImplementedError) as excinfo:
            call()
        message = str(excinfo.value)
        assert name in message
        assert "stub" in message
        assert "0003-dataset-adapter-architecture" in message  # points at the ADR


def test_stub_default_dirs_use_unversioned(tmp_path: Path) -> None:
    adapter = GdcAdapter(tmp_path)
    assert adapter.raw_dir == tmp_path / "raw" / "gdc" / "unversioned"
    assert adapter.processed_dir == tmp_path / "processed" / "gdc" / "unversioned"


def test_depmap_is_no_longer_a_stub(tmp_path: Path) -> None:
    # Full coverage of the real DepMap adapter lives in tests/test_depmap_adapter.py.
    adapter = get_adapter("depmap", tmp_path)
    assert isinstance(adapter, DepMapAdapter)
    assert not isinstance(adapter, StubDatasetAdapter)


def test_literature_is_no_longer_a_stub(tmp_path: Path) -> None:
    # Full coverage of the real adapter lives in tests/test_literature_adapter.py.
    adapter = get_adapter("literature", tmp_path)
    assert isinstance(adapter, LiteratureAdapter)
    assert not isinstance(adapter, StubDatasetAdapter)
    assert adapter.version() is None  # moving source: the pin is the corpus release
    dataset_ids = [info.dataset_id for info in adapter.available_datasets()]
    assert dataset_ids == [
        "europepmc-core",
        "europepmc-drug-baseline",
        "europepmc-seed-supplement",
    ]


# --- synthetic generator ----------------------------------------------------


def test_synthetic_generation_is_deterministic() -> None:
    cell_a, dep_a = generate_demo_dependency(DEFAULT_SEED)
    cell_b, dep_b = generate_demo_dependency(DEFAULT_SEED)
    pd.testing.assert_frame_equal(cell_a, cell_b)
    pd.testing.assert_frame_equal(dep_a, dep_b)


def test_synthetic_generation_differs_across_seeds() -> None:
    _, dep_a = generate_demo_dependency(DEFAULT_SEED)
    _, dep_b = generate_demo_dependency(DEFAULT_SEED + 1)
    assert not dep_a["dependency_score"].equals(dep_b["dependency_score"])


def test_synthetic_shapes_and_ids() -> None:
    cell_lines, dependency = generate_demo_dependency()
    assert cell_lines.shape == (N_CELL_LINES, 3)
    assert int(cell_lines["synmut_a"].sum()) == N_MUTANT
    assert cell_lines["cell_line_id"].iloc[0] == "SYNLINE-001"
    assert cell_lines["cell_line_id"].iloc[-1] == "SYNLINE-060"
    assert cell_lines["cell_line_id"].is_unique

    assert len(dependency) == N_CELL_LINES * N_GENES
    assert dependency["dependency_score"].dtype == "float64"
    genes = sorted(dependency["gene"].unique())
    assert len(genes) == N_GENES
    assert genes[0] == "SYNGENE01"
    assert genes[-1] == "SYNGENE25"
    assert dependency["cell_line_id"].nunique() == N_CELL_LINES


def _mean_shift_per_gene(cell_lines: pd.DataFrame, dependency: pd.DataFrame) -> pd.Series:
    """Per-gene mutant-minus-wildtype mean dependency score."""
    wide = dependency.pivot(index="cell_line_id", columns="gene", values="dependency_score")
    mutant_ids = set(cell_lines.loc[cell_lines["synmut_a"], "cell_line_id"])
    is_mutant = wide.index.isin(list(mutant_ids))
    return wide.loc[is_mutant].mean() - wide.loc[~is_mutant].mean()


def test_designed_effect_present_and_exceeds_noise_genes() -> None:
    cell_lines, dependency = generate_demo_dependency()
    shift = _mean_shift_per_gene(cell_lines, dependency)
    designed = shift[DESIGNED_POSITIVE_GENE]
    # Planted -0.5 shift, noise sigma 0.15 -> the observed shift sits near -0.5.
    assert -0.65 < designed < -0.35
    others = shift.drop(DESIGNED_POSITIVE_GENE)
    assert abs(designed) > others.abs().max()
    # Noise-shifted genes stay small relative to the designed effect.
    for gene in NOISE_SHIFTS:
        assert abs(shift[gene]) < abs(designed) / 2


def test_synthetic_label_on_frames_and_rows() -> None:
    cell_lines, dependency = generate_demo_dependency()
    assert cell_lines.attrs["label"] == SYNTHETIC_LABEL
    assert dependency.attrs["label"] == SYNTHETIC_LABEL
    assert (cell_lines["label"] == SYNTHETIC_LABEL).all()
    assert (dependency["label"] == SYNTHETIC_LABEL).all()
    assert SYNTHETIC_LABEL == "SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE"


# --- synthetic adapter ------------------------------------------------------


def test_synthetic_adapter_datasets_and_version(tmp_path: Path) -> None:
    adapter = SyntheticAdapter(tmp_path)
    assert adapter.version() == "v1"
    infos = adapter.available_datasets()
    assert len(infos) == 1
    info = infos[0]
    assert info.dataset_id == "demo-dependency"
    assert info.release == "v1"
    assert SYNTHETIC_LABEL in info.description


def test_synthetic_download_raises(tmp_path: Path) -> None:
    adapter = SyntheticAdapter(tmp_path)
    with pytest.raises(NotImplementedError, match="nothing to download"):
        adapter.download("demo-dependency")


def test_synthetic_source_provenance(tmp_path: Path) -> None:
    adapter = SyntheticAdapter(tmp_path)
    record = adapter.provenance()
    assert record.kind == "source_dataset"
    assert record.dataset_release == "v1"
    assert record.source_name == "lantern.datasets.synthetic"
    params = record.parameters
    assert params["seed"] == DEFAULT_SEED
    assert params["n_cell_lines"] == N_CELL_LINES
    assert params["n_genes"] == N_GENES
    assert params["n_mutant"] == N_MUTANT
    assert params["designed_positive_gene"] == DESIGNED_POSITIVE_GENE
    assert params["designed_shift"] == -0.5
    assert params["noise_genes"] == NOISE_SHIFTS
    assert params["label"] == SYNTHETIC_LABEL
    assert SYNTHETIC_LABEL in record.description
    # Cached: import provenance can reference a stable record id.
    assert adapter.provenance().id == record.id


def test_import_data_writes_parquet_with_provenance(tmp_path: Path) -> None:
    adapter = SyntheticAdapter(tmp_path / "data")
    result = adapter.import_data("demo-dependency")

    expected_dir = tmp_path / "data" / "processed" / "synthetic" / "v1"
    cell_lines_path = expected_dir / "cell_lines.parquet"
    dependency_path = expected_dir / "dependency_scores.parquet"
    assert result.output_paths == [cell_lines_path, dependency_path]
    assert cell_lines_path.is_file()
    assert dependency_path.is_file()

    # Round-trip matches the deterministic generator output.
    expected_cells, expected_dep = generate_demo_dependency(DEFAULT_SEED)
    pd.testing.assert_frame_equal(pd.read_parquet(cell_lines_path), expected_cells)
    pd.testing.assert_frame_equal(pd.read_parquet(dependency_path), expected_dep)

    # Sidecar meta JSON carries the label (attrs do not survive Parquet).
    for parquet_path in (cell_lines_path, dependency_path):
        meta_path = parquet_path.with_suffix(".meta.json")
        assert meta_path.is_file()
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        assert meta["label"] == SYNTHETIC_LABEL
        assert meta["generator"] == "lantern.datasets.synthetic"
        assert meta["seed"] == DEFAULT_SEED
        assert "generated_at" in meta

    # Provenance: imported_artifact chained to the source record, real checksum.
    record = result.provenance
    assert record.kind == "imported_artifact"
    assert record.checksum_sha256 == sha256_file(dependency_path)
    assert record.input_ids == [adapter.provenance().id]
    assert record.parameters["label"] == SYNTHETIC_LABEL
    assert result.details["n_dependency_rows"] == N_CELL_LINES * N_GENES

    # Composes into a valid chain with correct lineage.
    chain = ProvenanceChain()
    chain.append(adapter.provenance())
    chain.append(record)
    lineage = chain.lineage(record.id)
    assert [entry.id for entry in lineage] == [record.id, adapter.provenance().id]


def test_import_data_honors_explicit_dest_dir(tmp_path: Path) -> None:
    adapter = SyntheticAdapter(tmp_path / "data")
    dest = tmp_path / "elsewhere"
    result = adapter.import_data("demo-dependency", dest_dir=dest)
    assert all(path.parent == dest for path in result.output_paths)
    assert (dest / "cell_lines.parquet").is_file()
    assert (dest / "dependency_scores.parquet").is_file()


def test_import_data_unknown_dataset_id(tmp_path: Path) -> None:
    adapter = SyntheticAdapter(tmp_path)
    with pytest.raises(ValueError, match="demo-dependency"):
        adapter.import_data("nope")


def test_import_data_custom_seed_recorded_and_deterministic(tmp_path: Path) -> None:
    seed = 7
    adapter = SyntheticAdapter(tmp_path / "data", seed=seed)
    result = adapter.import_data("demo-dependency")
    assert result.provenance.parameters["seed"] == seed
    assert adapter.provenance().parameters["seed"] == seed
    _, expected_dep = generate_demo_dependency(seed)
    read_back = pd.read_parquet(result.output_paths[1])
    pd.testing.assert_frame_equal(read_back, expected_dep)
