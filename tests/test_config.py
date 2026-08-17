"""Tests for lantern.config: settings precedence, YAML round-trip, env overrides, secrets."""

import os
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from lantern.config import LanternSettings, get_secret, load_dotenv, load_settings

LANTERN_ENV_VARS = (
    "LANTERN_CONFIG",
    "LANTERN_PROJECT_ROOT",
    "LANTERN_DATA_DIR",
    "LANTERN_RUNS_DIR",
)


@pytest.fixture(autouse=True)
def clean_lantern_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests hermetic: no ambient LANTERN_* variables."""
    for name in LANTERN_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def repo_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A fake repo root (pyproject.toml marker) that is also the cwd."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "fake"\n', encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return tmp_path.resolve()


def test_defaults(repo_root: Path) -> None:
    settings = load_settings()
    assert settings.project_root == repo_root
    assert settings.data_dir == repo_root / "data"
    assert settings.raw_dir == repo_root / "data" / "raw"
    assert settings.processed_dir == repo_root / "data" / "processed"
    assert settings.cache_dir == repo_root / "data" / "cache"
    assert settings.results_dir == repo_root / "data" / "results"
    assert settings.runs_dir == repo_root / "runs"
    assert settings.duckdb_path == repo_root / "data" / "lantern.duckdb"
    assert settings.default_seed == 42
    assert settings.log_level == "INFO"


def test_all_paths_absolute(repo_root: Path) -> None:
    settings = load_settings()
    for field_name in LanternSettings.model_fields:
        value = getattr(settings, field_name)
        if isinstance(value, Path):
            assert value.is_absolute(), field_name


def test_settings_frozen(repo_root: Path) -> None:
    settings = load_settings()
    with pytest.raises(ValidationError):
        settings.log_level = "DEBUG"  # type: ignore[misc]


def test_default_yaml_file_overrides_defaults(repo_root: Path) -> None:
    data_dir = repo_root / "elsewhere"
    (repo_root / "lantern.yaml").write_text(
        yaml.safe_dump({"data_dir": str(data_dir), "default_seed": 7, "log_level": "DEBUG"}),
        encoding="utf-8",
    )
    settings = load_settings()
    assert settings.data_dir == data_dir
    # Derived directories recompute from the overridden parent.
    assert settings.raw_dir == data_dir / "raw"
    assert settings.duckdb_path == data_dir / "lantern.duckdb"
    # Non-path fields come from YAML too.
    assert settings.default_seed == 7
    assert settings.log_level == "DEBUG"
    # runs_dir still derives from project_root, not data_dir.
    assert settings.runs_dir == repo_root / "runs"


def test_explicit_config_file_argument(repo_root: Path) -> None:
    cfg = repo_root / "custom.yaml"
    cfg.write_text(yaml.safe_dump({"default_seed": 9}), encoding="utf-8")
    settings = load_settings(config_file=cfg)
    assert settings.default_seed == 9


def test_lantern_config_env_var(repo_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = repo_root / "custom.yaml"
    cfg.write_text(yaml.safe_dump({"log_level": "WARNING"}), encoding="utf-8")
    monkeypatch.setenv("LANTERN_CONFIG", str(cfg))
    settings = load_settings()
    assert settings.log_level == "WARNING"


def test_env_path_override_beats_yaml(repo_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    yaml_dir = repo_root / "from-yaml"
    env_dir = repo_root / "from-env"
    (repo_root / "lantern.yaml").write_text(
        yaml.safe_dump({"data_dir": str(yaml_dir)}), encoding="utf-8"
    )
    monkeypatch.setenv("LANTERN_DATA_DIR", str(env_dir))
    settings = load_settings()
    assert settings.data_dir == env_dir
    assert settings.processed_dir == env_dir / "processed"


def test_env_project_root_and_runs_dir(repo_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    other_root = repo_root / "other-root"
    runs_dir = repo_root / "runs-elsewhere"
    monkeypatch.setenv("LANTERN_PROJECT_ROOT", str(other_root))
    monkeypatch.setenv("LANTERN_RUNS_DIR", str(runs_dir))
    settings = load_settings()
    assert settings.project_root == other_root
    # data_dir derives from the overridden project root.
    assert settings.data_dir == other_root / "data"
    # Explicit runs_dir override wins over derivation.
    assert settings.runs_dir == runs_dir


def test_unknown_yaml_key_rejected(repo_root: Path) -> None:
    (repo_root / "lantern.yaml").write_text(yaml.safe_dump({"bogus_key": 1}), encoding="utf-8")
    with pytest.raises(ValueError, match="bogus_key"):
        load_settings()


def test_non_mapping_yaml_rejected(repo_root: Path) -> None:
    cfg = repo_root / "custom.yaml"
    cfg.write_text("- just\n- a\n- list\n", encoding="utf-8")
    with pytest.raises(ValueError, match="mapping"):
        load_settings(config_file=cfg)


def test_missing_explicit_config_raises(repo_root: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_settings(config_file=repo_root / "does-not-exist.yaml")


def test_yaml_round_trip(repo_root: Path) -> None:
    original = load_settings()
    dumped = {
        name: str(value) if isinstance(value, Path) else value
        for name, value in original.model_dump().items()
    }
    cfg = repo_root / "roundtrip.yaml"
    cfg.write_text(yaml.safe_dump(dumped), encoding="utf-8")
    assert load_settings(config_file=cfg) == original


def test_load_dotenv_parses_and_never_overwrites(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# a comment line\n"
        "\n"
        "LANTERN_TEST_A=plain\n"
        'LANTERN_TEST_B="double quoted"\n'
        "LANTERN_TEST_C='single quoted'\n"
        "LANTERN_TEST_EXISTING=new-value\n"
        "this line has no equals sign\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("LANTERN_TEST_EXISTING", "original")
    try:
        load_dotenv(env_file)
        assert os.environ["LANTERN_TEST_A"] == "plain"
        assert os.environ["LANTERN_TEST_B"] == "double quoted"
        assert os.environ["LANTERN_TEST_C"] == "single quoted"
        assert os.environ["LANTERN_TEST_EXISTING"] == "original"
    finally:
        for name in ("LANTERN_TEST_A", "LANTERN_TEST_B", "LANTERN_TEST_C"):
            os.environ.pop(name, None)


def test_load_dotenv_missing_file_is_noop(tmp_path: Path) -> None:
    load_dotenv(tmp_path / "absent.env")  # must not raise


def test_get_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANTERN_TEST_SECRET", "value-123")
    assert get_secret("LANTERN_TEST_SECRET") == "value-123"
    monkeypatch.delenv("LANTERN_TEST_SECRET")
    assert get_secret("LANTERN_TEST_SECRET") is None
    with pytest.raises(LookupError):
        get_secret("LANTERN_TEST_SECRET", required=True)
