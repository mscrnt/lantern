"""Tests for the run system: ids, layout, config immutability, metadata, provenance.

All fixture data here is synthetic and carries the literal label
"SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE".
"""

from __future__ import annotations

import json
import platform
import re
import socket
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from lantern.provenance import ProvenanceRecord, sha256_file
from lantern.runs import (
    Run,
    RunConfigImmutableError,
    RunError,
    RunIntegrityError,
    RunManager,
)
from lantern.runs.manager import _write_config

SYNTHETIC_LABEL = "SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE"

SAMPLE_CONFIG: dict[str, object] = {
    "label": SYNTHETIC_LABEL,
    "analysis": {"genes": ["SYNGENE01", "SYNGENE07"], "alpha": 0.05},
    "seed": 20260816,
}


@pytest.fixture
def manager(tmp_path: Path) -> RunManager:
    return RunManager(tmp_path / "runs")


def make_run(manager: RunManager, slug: str = "demo", seed: int = 42) -> Run:
    return manager.create_run(slug, dict(SAMPLE_CONFIG), seed=seed)


def today_str() -> str:
    return date.today().strftime("%Y-%m-%d")


# --- creation and layout -----------------------------------------------------


def test_create_run_produces_full_layout(manager: RunManager) -> None:
    run = make_run(manager)
    assert run.root.is_dir()
    assert run.logs_dir.is_dir()
    assert run.intermediate_dir.is_dir()
    assert run.results_dir.is_dir()
    assert run.figures_dir.is_dir()
    assert run.config_path.is_file()
    assert run.metadata_path.is_file()
    assert run.provenance_path.is_file()
    assert run.report_path == run.root / "report.md"
    assert not run.report_path.exists()


def test_run_id_format_uses_local_date(manager: RunManager) -> None:
    run = make_run(manager)
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}-demo-\d{3}", run.run_id)
    assert run.run_id == f"{today_str()}-demo-001"
    assert run.root == manager.runs_root / run.run_id


def test_sequence_increments_per_day_across_slugs(manager: RunManager) -> None:
    first = make_run(manager, "alpha")
    second = make_run(manager, "beta")
    third = make_run(manager, "alpha")
    assert first.run_id.endswith("-alpha-001")
    assert second.run_id.endswith("-beta-002")
    assert third.run_id.endswith("-alpha-003")


def test_sequence_past_999_raises(manager: RunManager) -> None:
    (manager.runs_root / f"{today_str()}-full-999").mkdir()
    with pytest.raises(RunError, match="sequence exhausted"):
        make_run(manager, "overflow")


@pytest.mark.parametrize(
    "slug",
    ["", "UPPER", "has_underscore", "-leading", "trailing-", "double--dash", "a" * 41, "a b"],
)
def test_invalid_slug_raises_value_error(manager: RunManager, slug: str) -> None:
    with pytest.raises(ValueError, match="slug"):
        make_run(manager, slug)


@pytest.mark.parametrize("slug", ["a", "a-1", "kras-g12d", "a" * 40])
def test_valid_slugs_accepted(manager: RunManager, slug: str) -> None:
    run = make_run(manager, slug)
    assert f"-{slug}-" in run.run_id


# --- config immutability -----------------------------------------------------


def test_config_file_is_read_only(manager: RunManager) -> None:
    run = make_run(manager)
    assert run.config_path.stat().st_mode & 0o777 == 0o444


def test_write_config_second_call_raises(manager: RunManager) -> None:
    run = make_run(manager)
    with pytest.raises(RunConfigImmutableError):
        _write_config(run.config_path, {"label": SYNTHETIC_LABEL})


def test_config_round_trip_and_sorted_keys(manager: RunManager) -> None:
    run = make_run(manager)
    assert run.read_config() == SAMPLE_CONFIG
    top_level_keys = [
        line.split(":")[0]
        for line in run.config_path.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith((" ", "-"))
    ]
    assert top_level_keys == sorted(top_level_keys)


def test_tampered_config_detected_on_load(manager: RunManager) -> None:
    run = make_run(manager)
    run.config_path.chmod(0o644)
    run.config_path.write_text("tampered: true\n", encoding="utf-8")
    with pytest.raises(RunIntegrityError, match="sha256 mismatch"):
        manager.load_run(run.run_id)


# --- metadata ----------------------------------------------------------------


def test_metadata_fields_captured(manager: RunManager) -> None:
    run = make_run(manager, seed=1234)
    meta = run.read_metadata()
    assert meta.run_id == run.run_id
    assert meta.created_at.utcoffset() is not None  # timezone-aware
    assert meta.app_version
    assert meta.python_version == platform.python_version()
    # Repo may legitimately have no commits yet; never fabricated.
    assert meta.git_commit is None or re.fullmatch(r"[0-9a-f]{40}", meta.git_commit)
    assert meta.hostname == socket.gethostname()
    assert meta.platform == platform.platform()
    assert meta.seed == 1234
    assert isinstance(meta.argv, list) and meta.argv
    assert meta.config_sha256 == sha256_file(run.config_path)
    assert meta.status == "created"
    assert meta.dataset_versions == {}
    assert meta.finished_at is None


def test_metadata_json_is_valid_indented_json(manager: RunManager) -> None:
    run = make_run(manager)
    text = run.metadata_path.read_text(encoding="utf-8")
    raw = json.loads(text)
    assert raw["run_id"] == run.run_id
    assert text.endswith("\n")


@pytest.mark.parametrize("field", ["run_id", "created_at", "config_sha256"])
def test_write_metadata_rejects_frozen_fields(manager: RunManager, field: str) -> None:
    run = make_run(manager)
    with pytest.raises(RunError, match="frozen"):
        run.write_metadata(**{field: "anything"})


def test_write_metadata_rejects_unknown_fields(manager: RunManager) -> None:
    run = make_run(manager)
    with pytest.raises(ValidationError):
        run.write_metadata(not_a_field=1)


def test_write_metadata_updates_persist(manager: RunManager) -> None:
    run = make_run(manager)
    updated = run.write_metadata(status="running")
    assert updated.status == "running"
    assert run.read_metadata().status == "running"


def test_set_dataset_version(manager: RunManager) -> None:
    run = make_run(manager)
    run.set_dataset_version("synthetic", "v1")
    run.set_dataset_version("other", "r2")
    assert run.read_metadata().dataset_versions == {"synthetic": "v1", "other": "r2"}


def test_finalize_sets_status_and_finished_at(manager: RunManager) -> None:
    run = make_run(manager)
    before = datetime.now(UTC)
    meta = run.finalize("completed")
    assert meta.status == "completed"
    assert meta.finished_at is not None and meta.finished_at >= before
    reloaded = run.read_metadata()
    assert reloaded.status == "completed"
    assert reloaded.finished_at == meta.finished_at


def test_finalize_failed_status(manager: RunManager) -> None:
    run = make_run(manager)
    assert run.finalize("failed").status == "failed"


# --- load and list -----------------------------------------------------------


def test_load_run_round_trip(manager: RunManager) -> None:
    run = make_run(manager)
    loaded = manager.load_run(run.run_id)
    assert loaded.run_id == run.run_id
    assert loaded.root == run.root
    assert loaded.read_config() == SAMPLE_CONFIG
    assert loaded.read_metadata() == run.read_metadata()


@pytest.mark.parametrize(
    "bad_id",
    ["not-a-run-id", "2026-08-16-Bad-001", "2026-08-16-demo-1", "2026-8-16-demo-001", ""],
)
def test_load_run_invalid_id_raises_value_error(manager: RunManager, bad_id: str) -> None:
    with pytest.raises(ValueError, match="invalid run id"):
        manager.load_run(bad_id)


def test_load_run_missing_directory_raises(manager: RunManager) -> None:
    with pytest.raises(FileNotFoundError):
        manager.load_run("2020-01-01-ghost-001")


def test_load_run_malformed_directory_raises(manager: RunManager) -> None:
    (manager.runs_root / "2020-01-01-empty-001").mkdir()
    with pytest.raises(RunIntegrityError, match="malformed"):
        manager.load_run("2020-01-01-empty-001")


def test_list_runs_returns_sorted_ids_ignoring_junk(manager: RunManager) -> None:
    second = make_run(manager, "zeta")
    first = make_run(manager, "alpha")
    (manager.runs_root / "not-a-run").mkdir()
    (manager.runs_root / "stray-file.txt").write_text("junk", encoding="utf-8")
    assert manager.list_runs() == sorted([first.run_id, second.run_id])


def test_list_runs_empty_root(tmp_path: Path) -> None:
    assert RunManager(tmp_path / "fresh").list_runs() == []


# --- provenance integration --------------------------------------------------


def test_provenance_starts_empty(manager: RunManager) -> None:
    run = make_run(manager)
    assert len(run.load_provenance()) == 0


def test_provenance_save_load_round_trip(manager: RunManager) -> None:
    run = make_run(manager)
    record = ProvenanceRecord(
        kind="source_dataset",
        name="synthetic-fixture",
        description=SYNTHETIC_LABEL,
        parameters={"label": SYNTHETIC_LABEL, "seed": 42},
    )
    chain = run.load_provenance()
    chain.append(record)
    run.save_provenance(chain)
    reloaded = run.load_provenance()
    assert len(reloaded) == 1
    assert record.id in reloaded
    assert reloaded.get(record.id).parameters["label"] == SYNTHETIC_LABEL
