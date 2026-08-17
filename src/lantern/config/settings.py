"""Typed machine/environment settings (ADR-0006).

``LanternSettings`` describes the machine only: project root, data and runs
directories, default seed, log level. Research parameters NEVER live here —
they belong in separate version-controlled YAML files validated by pydantic
models owned by the analysis packages and frozen into ``runs/<run-id>/config.yaml``.
"""

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict

_ENV_CONFIG = "LANTERN_CONFIG"
_ENV_PATH_OVERRIDES: dict[str, str] = {
    "LANTERN_PROJECT_ROOT": "project_root",
    "LANTERN_DATA_DIR": "data_dir",
    "LANTERN_RUNS_DIR": "runs_dir",
}


class LanternSettings(BaseModel):
    """Frozen machine/environment settings. Contains no research parameters."""

    model_config = ConfigDict(frozen=True)

    project_root: Path
    data_dir: Path
    raw_dir: Path
    processed_dir: Path
    cache_dir: Path
    results_dir: Path
    runs_dir: Path
    duckdb_path: Path
    default_seed: int = 42
    log_level: str = "INFO"


def _find_project_root(start: Path | None = None) -> Path:
    """Walk upward from *start* (default: cwd) to the first dir containing pyproject.toml."""
    current = (start or Path.cwd()).resolve()
    for candidate in (current, *current.parents):
        if (candidate / "pyproject.toml").is_file():
            return candidate
    return current


def _read_yaml_overrides(config_file: Path) -> dict[str, Any]:
    """Parse a YAML settings file whose keys mirror ``LanternSettings`` field names."""
    loaded = yaml.safe_load(config_file.read_text(encoding="utf-8"))
    if loaded is None:
        return {}
    if not isinstance(loaded, dict):
        raise ValueError(f"Settings file {config_file} must contain a mapping")
    unknown = set(loaded) - set(LanternSettings.model_fields)
    if unknown:
        raise ValueError(f"Unknown settings keys in {config_file}: {sorted(unknown)}")
    return loaded


def load_settings(config_file: Path | None = None) -> LanternSettings:
    """Load settings with precedence: defaults, then YAML file, then path env overrides.

    The YAML file is *config_file* if given, else ``$LANTERN_CONFIG``, else
    ``<project_root>/lantern.yaml`` when present. Environment variables may
    override paths only (``LANTERN_PROJECT_ROOT``, ``LANTERN_DATA_DIR``,
    ``LANTERN_RUNS_DIR``); derived directories recompute from overridden
    parents unless set explicitly. All paths are resolved absolute.
    """
    overrides: dict[str, Any] = {}

    chosen = config_file
    if chosen is None:
        env_config = os.environ.get(_ENV_CONFIG)
        if env_config:
            chosen = Path(env_config)
    if chosen is not None:
        chosen = chosen.expanduser().resolve()
        if not chosen.is_file():
            raise FileNotFoundError(f"Settings file not found: {chosen}")
        overrides.update(_read_yaml_overrides(chosen))
    else:
        env_root = os.environ.get("LANTERN_PROJECT_ROOT")
        search_root = Path(env_root).expanduser().resolve() if env_root else _find_project_root()
        default_file = search_root / "lantern.yaml"
        if default_file.is_file():
            overrides.update(_read_yaml_overrides(default_file))

    for env_name, field_name in _ENV_PATH_OVERRIDES.items():
        env_value = os.environ.get(env_name)
        if env_value:
            overrides[field_name] = env_value

    def resolved(field_name: str, default: Path) -> Path:
        raw = overrides.get(field_name)
        path = Path(str(raw)) if raw is not None else default
        return path.expanduser().resolve()

    project_root = resolved("project_root", _find_project_root())
    data_dir = resolved("data_dir", project_root / "data")
    return LanternSettings(
        project_root=project_root,
        data_dir=data_dir,
        raw_dir=resolved("raw_dir", data_dir / "raw"),
        processed_dir=resolved("processed_dir", data_dir / "processed"),
        cache_dir=resolved("cache_dir", data_dir / "cache"),
        results_dir=resolved("results_dir", data_dir / "results"),
        runs_dir=resolved("runs_dir", project_root / "runs"),
        duckdb_path=resolved("duckdb_path", data_dir / "lantern.duckdb"),
        default_seed=overrides.get("default_seed", 42),
        log_level=overrides.get("log_level", "INFO"),
    )
