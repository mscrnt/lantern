"""End-to-end CLI tests via typer's CliRunner.

The demo pipeline runs once (module-scoped fixture) into a temporary runs
root; everything it produces is SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE.
No network, no GPU.
"""

from __future__ import annotations

import json
import stat
from pathlib import Path

import pandas as pd
import pytest
from typer.testing import CliRunner, Result

from lantern import get_version
from lantern.cli.main import app
from lantern.datasets.synthetic import DESIGNED_POSITIVE_GENE, SYNTHETIC_LABEL
from lantern.provenance import ProvenanceChain

runner = CliRunner()

DEMO_SEED = 123
DEMO_SLUG = "demo-test"


@pytest.fixture(scope="module")
def demo_env(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    """Isolated project root + runs root passed to the CLI via env overrides."""
    root = tmp_path_factory.mktemp("cli-demo")
    return {
        "LANTERN_PROJECT_ROOT": str(root),
        "LANTERN_RUNS_DIR": str(root / "runs"),
        "LANTERN_DATA_DIR": str(root / "data"),
    }


@pytest.fixture(scope="module")
def demo_invocation(demo_env: dict[str, str]) -> tuple[Result, Path]:
    """Run `lantern demo` once; return the CLI result and the run directory."""
    result = runner.invoke(
        app, ["demo", "--seed", str(DEMO_SEED), "--slug", DEMO_SLUG], env=demo_env
    )
    assert result.exit_code == 0, result.output
    runs_root = Path(demo_env["LANTERN_RUNS_DIR"])
    run_dirs = [entry for entry in runs_root.iterdir() if entry.is_dir()]
    assert len(run_dirs) == 1
    return result, run_dirs[0]


# --- basic commands ---------------------------------------------------------


def test_help_lists_commands() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for command in ("info", "doctor", "datasets", "runs", "demo"):
        assert command in result.output


def test_info_shows_name_and_version() -> None:
    result = runner.invoke(app, ["info"])
    assert result.exit_code == 0
    assert "LANTERN" in result.output
    assert get_version() in result.output


def test_doctor_passes_with_warns_allowed() -> None:
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "PASS" in result.output
    assert "FAIL" not in result.output
    assert "GPU" in result.output
    assert "Python" in result.output


def test_datasets_list_shows_all_adapters() -> None:
    result = runner.invoke(app, ["datasets", "list"])
    assert result.exit_code == 0
    for name in ("depmap", "gdc", "literature", "pubchem", "synthetic"):
        assert name in result.output
    assert "not pinned" in result.output  # stub adapters never invent releases
    assert "stub" in result.output
    assert "implemented" in result.output
    assert "v1" in result.output  # synthetic generator spec version


def test_runs_list_empty_state(tmp_path: Path) -> None:
    env = {
        "LANTERN_PROJECT_ROOT": str(tmp_path),
        "LANTERN_RUNS_DIR": str(tmp_path / "runs"),
    }
    result = runner.invoke(app, ["runs", "list"], env=env)
    assert result.exit_code == 0
    assert "No runs recorded yet" in result.output


def test_runs_show_unknown_run_fails(tmp_path: Path) -> None:
    env = {
        "LANTERN_PROJECT_ROOT": str(tmp_path),
        "LANTERN_RUNS_DIR": str(tmp_path / "runs"),
    }
    result = runner.invoke(app, ["runs", "show", "2026-01-01-nope-001"], env=env)
    assert result.exit_code == 1
    assert "error" in result.output


def test_demo_rejects_invalid_slug(tmp_path: Path) -> None:
    env = {
        "LANTERN_PROJECT_ROOT": str(tmp_path),
        "LANTERN_RUNS_DIR": str(tmp_path / "runs"),
    }
    result = runner.invoke(app, ["demo", "--slug", "Not Valid!"], env=env)
    assert result.exit_code == 1
    assert "error" in result.output


# --- demo end-to-end --------------------------------------------------------


def test_demo_cli_output_carries_label_and_top_gene(
    demo_invocation: tuple[Result, Path],
) -> None:
    result, _ = demo_invocation
    assert SYNTHETIC_LABEL in result.output
    assert DESIGNED_POSITIVE_GENE in result.output
    assert "Run completed" in result.output


def test_demo_run_directory_layout(demo_invocation: tuple[Result, Path]) -> None:
    _, run_dir = demo_invocation
    assert (run_dir / "config.yaml").is_file()
    assert (run_dir / "metadata.json").is_file()
    assert (run_dir / "provenance.json").is_file()
    assert (run_dir / "report.md").is_file()
    assert (run_dir / "logs" / "run.log.jsonl").is_file()
    assert (run_dir / "intermediate" / "cell_lines.parquet").is_file()
    assert (run_dir / "intermediate" / "cell_lines.meta.json").is_file()
    assert (run_dir / "intermediate" / "dependency_scores.parquet").is_file()
    assert (run_dir / "intermediate" / "dependency_scores.meta.json").is_file()
    assert (run_dir / "results" / "differential_dependency.parquet").is_file()
    assert (run_dir / "results" / "summary.json").is_file()

    # Frozen config is read-only.
    mode = stat.S_IMODE((run_dir / "config.yaml").stat().st_mode)
    assert mode == 0o444

    # Figure is a real non-empty PNG.
    figure = run_dir / "figures" / "effect_vs_qvalue.png"
    assert figure.is_file()
    assert figure.read_bytes()[:4] == b"\x89PNG"

    # JSON-lines run log parses line by line.
    log_lines = (run_dir / "logs" / "run.log.jsonl").read_text(encoding="utf-8").splitlines()
    assert log_lines
    for line in log_lines:
        payload = json.loads(line)
        assert {"ts", "level", "logger", "message"} <= set(payload)


def test_demo_metadata_recorded(demo_invocation: tuple[Result, Path]) -> None:
    _, run_dir = demo_invocation
    metadata = json.loads((run_dir / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["status"] == "completed"
    assert metadata["seed"] == DEMO_SEED
    assert metadata["dataset_versions"] == {"synthetic": "v1"}
    assert metadata["finished_at"] is not None
    config = (run_dir / "config.yaml").read_text(encoding="utf-8")
    assert str(DEMO_SEED) in config
    assert "SYNTHETIC TEST DATA" in config


def test_demo_report_banner_and_planted_gene(demo_invocation: tuple[Result, Path]) -> None:
    _, run_dir = demo_invocation
    report = (run_dir / "report.md").read_text(encoding="utf-8")
    # Banner opens the report, right after the title and run id lines.
    assert SYNTHETIC_LABEL in report[:600]
    assert DESIGNED_POSITIVE_GENE in report
    assert "by construction" in report.lower()
    assert "Evidence layers" in report
    assert "absent" in report  # negative evidence is shown, never hidden
    assert run_dir.name in report  # run id
    assert f"--seed {DEMO_SEED}" in report  # reproduction command
    assert "figures/effect_vs_qvalue.png" in report


def test_demo_results_rank_planted_gene_first(demo_invocation: tuple[Result, Path]) -> None:
    _, run_dir = demo_invocation
    results = pd.read_parquet(run_dir / "results" / "differential_dependency.parquet")
    assert len(results) == 25
    top_row = results.iloc[0]
    assert top_row["gene"] == DESIGNED_POSITIVE_GENE
    assert top_row["q_value"] == results["q_value"].min()
    assert top_row["mean_difference"] == pytest.approx(-0.5, abs=0.15)
    assert top_row["n_mutant"] == 24
    assert top_row["n_wildtype"] == 36

    summary = json.loads((run_dir / "results" / "summary.json").read_text(encoding="utf-8"))
    assert summary["label"] == SYNTHETIC_LABEL
    assert summary["top_gene"] == DESIGNED_POSITIVE_GENE
    assert summary["designed_gene"] == DESIGNED_POSITIVE_GENE
    assert summary["cohort"] == {"n_mutant": 24, "n_wildtype": 36}
    assert summary["seed"] == DEMO_SEED


def test_demo_provenance_chain_well_formed(demo_invocation: tuple[Result, Path]) -> None:
    _, run_dir = demo_invocation
    chain = ProvenanceChain.from_json(run_dir / "provenance.json")  # validates on load
    records = chain.records()
    assert [record.kind for record in records] == [
        "source_dataset",
        "imported_artifact",
        "analysis",
        "result",
    ]
    # Full lineage from the result reaches the synthetic source.
    lineage = chain.lineage(records[-1].id)
    assert [record.kind for record in lineage] == [
        "result",
        "analysis",
        "imported_artifact",
        "source_dataset",
    ]
    for record in records:
        assert record.parameters["label"] == SYNTHETIC_LABEL
    assert records[0].parameters["seed"] == DEMO_SEED
    assert records[-1].checksum_sha256 is not None


def test_runs_list_and_show_after_demo(
    demo_env: dict[str, str], demo_invocation: tuple[Result, Path]
) -> None:
    _, run_dir = demo_invocation
    run_id = run_dir.name

    listed = runner.invoke(app, ["runs", "list"], env=demo_env)
    assert listed.exit_code == 0
    assert run_id in listed.output
    assert "completed" in listed.output

    shown = runner.invoke(app, ["runs", "show", run_id], env=demo_env)
    assert shown.exit_code == 0, shown.output
    assert run_id in shown.output
    assert "completed" in shown.output
    assert "synthetic=v1" in shown.output
    assert "source_dataset" in shown.output
    assert "result" in shown.output


# --- reproduce ---------------------------------------------------------------


def test_reproduce_list_shows_the_real_study() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    result = runner.invoke(
        app, ["reproduce", "--list"], env={"LANTERN_PROJECT_ROOT": str(repo_root)}
    )
    assert result.exit_code == 0, result.output
    assert "wrn-msi-chan2019" in result.output


def test_reproduce_without_study_or_list_exits_with_usage_error(
    demo_env: dict[str, str],
) -> None:
    result = runner.invoke(app, ["reproduce"], env=demo_env)
    assert result.exit_code == 2
    assert "provide a study YAML path" in result.output
