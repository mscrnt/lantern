"""Run creation, loading, and lifecycle management.

A run is a single analysis execution recorded under ``runs/<run-id>/`` with an
immutable ``config.yaml``, captured environment metadata, a provenance chain,
and standard output directories. Run ids are formatted ``YYYY-MM-DD-<slug>-NNN``
using the LOCAL date (``date.today()``); the ``NNN`` sequence is per-day and
shared across all slugs. Environment facts (git commit, versions) are captured
from the real environment and are ``None`` when unavailable — never fabricated.
"""

from __future__ import annotations

import json
import platform
import re
import socket
import subprocess
import sys
from datetime import UTC, date, datetime
from importlib import metadata as importlib_metadata
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from lantern.provenance import ProvenanceChain, sha256_file

RunStatus = Literal["created", "running", "completed", "failed"]

_SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_RUN_ID_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z0-9]+(-[a-z0-9]+)*-\d{3}$")
_MAX_SLUG_LENGTH = 40
_MAX_SEQUENCE = 999
_FROZEN_METADATA_FIELDS = frozenset({"run_id", "created_at", "config_sha256"})
_GIT_TIMEOUT_SECONDS = 10.0


class RunError(Exception):
    """Base error for the run system."""


class RunConfigImmutableError(RunError):
    """Raised on any attempt to rewrite an existing run ``config.yaml``."""


class RunIntegrityError(RunError):
    """Raised when a run directory is malformed or its config hash mismatches."""


class RunMetadata(BaseModel):
    """Environment and lifecycle metadata for one run.

    ``run_id``, ``created_at``, and ``config_sha256`` are frozen after
    creation. ``git_commit`` comes from the real repository state and is
    ``None`` whenever it cannot be determined — never fabricated.
    """

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(frozen=True)
    created_at: datetime = Field(frozen=True)
    app_version: str
    python_version: str
    git_commit: str | None
    hostname: str
    platform: str
    seed: int
    argv: list[str]
    config_sha256: str = Field(frozen=True)
    status: RunStatus = "created"
    dataset_versions: dict[str, str] = Field(default_factory=dict)
    finished_at: datetime | None = None


def _lantern_version() -> str:
    """Installed lantern version, with ``"0.0.0"`` fallback."""
    try:
        return importlib_metadata.version("lantern")
    except importlib_metadata.PackageNotFoundError:
        return "0.0.0"


def _repo_root() -> Path:
    """Repository root inferred from this file's location in the src layout."""
    return Path(__file__).resolve().parents[3]


def _git_commit(repo_root: Path) -> str | None:
    """Return ``git rev-parse HEAD`` for ``repo_root``, or ``None`` on any failure."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    commit = result.stdout.strip()
    if result.returncode != 0 or not commit:
        return None
    return commit


def _validate_slug(slug: str) -> None:
    """Raise ``ValueError`` unless ``slug`` is 1-40 chars of ``[a-z0-9]`` hyphen-words."""
    if not 1 <= len(slug) <= _MAX_SLUG_LENGTH or not _SLUG_RE.fullmatch(slug):
        raise ValueError(
            f"invalid run slug {slug!r}: must match ^[a-z0-9]+(-[a-z0-9]+)*$"
            f" and be 1-{_MAX_SLUG_LENGTH} characters"
        )


def _next_sequence(runs_root: Path, today: str) -> int:
    """Next per-day sequence number: max NNN across all of today's runs, plus one."""
    pattern = re.compile(rf"^{re.escape(today)}-.+-(\d{{3}})$")
    highest = 0
    for entry in runs_root.iterdir():
        if not entry.is_dir():
            continue
        match = pattern.fullmatch(entry.name)
        if match:
            highest = max(highest, int(match.group(1)))
    return highest + 1


def _write_config(config_path: Path, config: dict[str, Any]) -> None:
    """Write ``config.yaml`` exactly once (sorted keys, UTF-8); rewrites raise.

    Used only during run creation; the frozen config is the reproducibility
    anchor for the whole run and must never change afterwards.
    """
    if config_path.exists():
        raise RunConfigImmutableError(f"run config is immutable once written: {config_path}")
    config_path.write_text(yaml.safe_dump(config, sort_keys=True), encoding="utf-8")


def _write_metadata_file(metadata_path: Path, metadata: RunMetadata) -> None:
    """Serialize metadata to ``metadata.json`` (indent 2, UTF-8, ISO 8601 datetimes)."""
    text = json.dumps(metadata.model_dump(mode="json"), indent=2) + "\n"
    metadata_path.write_text(text, encoding="utf-8")


class Run:
    """Handle to one run directory. Constructed only by :class:`RunManager`.

    Exposes no config-writing API: ``config.yaml`` is written exactly once at
    creation time and is immutable afterwards.
    """

    def __init__(self, run_id: str, root: Path) -> None:
        self.run_id = run_id
        self.root = root

    @property
    def config_path(self) -> Path:
        """Immutable frozen configuration: ``config.yaml``."""
        return self.root / "config.yaml"

    @property
    def metadata_path(self) -> Path:
        """Run metadata: ``metadata.json``."""
        return self.root / "metadata.json"

    @property
    def provenance_path(self) -> Path:
        """Provenance chain: ``provenance.json``."""
        return self.root / "provenance.json"

    @property
    def logs_dir(self) -> Path:
        """Log output directory: ``logs/``."""
        return self.root / "logs"

    @property
    def intermediate_dir(self) -> Path:
        """Intermediate artifacts directory: ``intermediate/``."""
        return self.root / "intermediate"

    @property
    def results_dir(self) -> Path:
        """Final results directory: ``results/``."""
        return self.root / "results"

    @property
    def figures_dir(self) -> Path:
        """Figure output directory: ``figures/``."""
        return self.root / "figures"

    @property
    def report_path(self) -> Path:
        """Rendered report: ``report.md``."""
        return self.root / "report.md"

    def read_config(self) -> dict[str, Any]:
        """Load the frozen run configuration via ``yaml.safe_load``."""
        data = yaml.safe_load(self.config_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise RunError(f"run config is not a mapping: {self.config_path}")
        return data

    def read_metadata(self) -> RunMetadata:
        """Load and validate ``metadata.json``."""
        raw = json.loads(self.metadata_path.read_text(encoding="utf-8"))
        return RunMetadata.model_validate(raw)

    def write_metadata(self, **updates: Any) -> RunMetadata:
        """Apply ``updates`` to the stored metadata and persist it.

        ``run_id``, ``created_at``, and ``config_sha256`` are frozen; passing
        any of them raises :class:`RunError`. Unknown fields are rejected by
        :class:`RunMetadata` validation. Returns the updated metadata.
        """
        frozen = _FROZEN_METADATA_FIELDS.intersection(updates)
        if frozen:
            raise RunError(f"cannot modify frozen metadata field(s): {sorted(frozen)}")
        current = self.read_metadata()
        merged = current.model_dump()
        merged.update(updates)
        updated = RunMetadata.model_validate(merged)
        _write_metadata_file(self.metadata_path, updated)
        return updated

    def set_dataset_version(self, adapter_name: str, release: str) -> None:
        """Record the dataset release used by ``adapter_name`` in the metadata."""
        versions = dict(self.read_metadata().dataset_versions)
        versions[adapter_name] = release
        self.write_metadata(dataset_versions=versions)

    def load_provenance(self) -> ProvenanceChain:
        """Load the run's provenance chain from ``provenance.json``."""
        return ProvenanceChain.from_json(self.provenance_path)

    def save_provenance(self, chain: ProvenanceChain) -> None:
        """Write ``chain`` to ``provenance.json``."""
        chain.to_json(self.provenance_path)

    def finalize(self, status: Literal["completed", "failed"]) -> RunMetadata:
        """Set the terminal ``status`` and stamp ``finished_at`` (UTC now)."""
        return self.write_metadata(status=status, finished_at=datetime.now(UTC))


class RunManager:
    """Creates, loads, and lists runs under a caller-supplied ``runs_root``.

    The root is supplied by the configuration subsystem (tests pass
    ``tmp_path``); there is no cwd-dependent default.
    """

    def __init__(self, runs_root: Path) -> None:
        self.runs_root = runs_root
        self.runs_root.mkdir(parents=True, exist_ok=True)

    def create_run(self, slug: str, config: dict[str, Any], seed: int) -> Run:
        """Allocate ``<today>-<slug>-NNN``, build the run layout, freeze the config.

        Writes ``config.yaml`` (then ``chmod 0o444``), ``metadata.json`` with
        captured environment facts, and an empty ``provenance.json``.
        """
        _validate_slug(slug)
        today = date.today().strftime("%Y-%m-%d")
        sequence = _next_sequence(self.runs_root, today)
        if sequence > _MAX_SEQUENCE:
            raise RunError(f"per-day run sequence exhausted for {today} (max {_MAX_SEQUENCE})")
        run_id = f"{today}-{slug}-{sequence:03d}"
        root = self.runs_root / run_id
        try:
            root.mkdir(parents=True, exist_ok=False)
        except FileExistsError as exc:
            raise RunError(f"run directory already exists: {root}") from exc
        run = Run(run_id, root)
        for directory in (run.logs_dir, run.intermediate_dir, run.results_dir, run.figures_dir):
            directory.mkdir()
        _write_config(run.config_path, config)
        run.config_path.chmod(0o444)
        metadata = RunMetadata(
            run_id=run_id,
            created_at=datetime.now(UTC),
            app_version=_lantern_version(),
            python_version=platform.python_version(),
            git_commit=_git_commit(_repo_root()),
            hostname=socket.gethostname(),
            platform=platform.platform(),
            seed=seed,
            argv=list(sys.argv),
            config_sha256=sha256_file(run.config_path),
            status="created",
        )
        _write_metadata_file(run.metadata_path, metadata)
        ProvenanceChain().to_json(run.provenance_path)
        return run

    def load_run(self, run_id: str) -> Run:
        """Load an existing run, verifying id format and config integrity.

        Raises ``ValueError`` on a malformed id, ``FileNotFoundError`` when the
        run directory is missing, and :class:`RunIntegrityError` when required
        files are absent or the config sha256 no longer matches the metadata.
        """
        if not _RUN_ID_RE.fullmatch(run_id):
            raise ValueError(f"invalid run id {run_id!r}: expected YYYY-MM-DD-<slug>-NNN")
        root = self.runs_root / run_id
        if not root.is_dir():
            raise FileNotFoundError(f"run directory not found: {root}")
        run = Run(run_id, root)
        if not run.config_path.is_file() or not run.metadata_path.is_file():
            raise RunIntegrityError(f"malformed run directory (missing config or metadata): {root}")
        metadata = run.read_metadata()
        actual = sha256_file(run.config_path)
        if actual != metadata.config_sha256:
            raise RunIntegrityError(
                f"config.yaml sha256 mismatch for {run_id}:"
                f" recorded {metadata.config_sha256}, actual {actual}"
            )
        return run

    def list_runs(self) -> list[str]:
        """Sorted run ids under ``runs_root``; entries not matching the format are ignored."""
        return sorted(
            entry.name
            for entry in self.runs_root.iterdir()
            if entry.is_dir() and _RUN_ID_RE.fullmatch(entry.name)
        )
