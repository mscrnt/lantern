"""LANTERN CLI: info, doctor, datasets, runs, and the synthetic demo.

Thin command layer only — all real work lives in the library packages.
Environment facts reported by ``doctor`` are read from the actual machine and
never fabricated; a missing GPU is a WARN, never a FAIL (GPU is optional).
"""

from __future__ import annotations

import importlib
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from lantern import get_version
from lantern.config import load_settings
from lantern.datasets import StubDatasetAdapter, get_adapter, list_adapters
from lantern.datasets.synthetic import DEFAULT_SEED, SYNTHETIC_LABEL
from lantern.runs import RunError, RunManager

_TAGLINE = (
    "Learning-Assisted Network for Tumor Evidence, Research, and Nomination - "
    "local-first computational cancer research platform"
)
_MIN_PYTHON = (3, 12)
_NVIDIA_SMI_TIMEOUT_SECONDS = 10.0

app = typer.Typer(
    name="lantern",
    help=_TAGLINE,
    no_args_is_help=True,
    add_completion=False,
)
datasets_app = typer.Typer(help="Dataset adapter operations.", no_args_is_help=True)
runs_app = typer.Typer(help="Inspect recorded analysis runs.", no_args_is_help=True)
literature_app = typer.Typer(
    help="Literature evidence subsystem: seed card set and novelty checking.",
    no_args_is_help=True,
)
app.add_typer(datasets_app, name="datasets")
app.add_typer(runs_app, name="runs")
app.add_typer(literature_app, name="literature")

console = Console()

_STATUS_STYLES = {"PASS": "green", "WARN": "yellow", "FAIL": "red"}


@dataclass(frozen=True)
class DoctorCheck:
    """One environment check: name, PASS/WARN/FAIL status, and observed detail."""

    name: str
    status: str
    detail: str


@app.command()
def info() -> None:
    """Show name, version, tagline, project root, and documentation pointers."""
    settings = load_settings()
    console.print("[bold]LANTERN[/bold] " + get_version())
    console.print(_TAGLINE)
    console.print(f"Project root: {settings.project_root}")
    console.print(f"Data dir:     {settings.data_dir}")
    console.print(f"Runs dir:     {settings.runs_dir}")
    console.print("Docs: CLAUDE.md, docs/architecture/overview.md, docs/adr/")


def _detect_wsl() -> bool:
    proc_version = Path("/proc/version")
    try:
        return "microsoft" in proc_version.read_text(encoding="utf-8").lower()
    except OSError:
        return False


def _mem_total_gib() -> float | None:
    meminfo = Path("/proc/meminfo")
    try:
        for line in meminfo.read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) / (1024**2)
    except (OSError, ValueError, IndexError):
        return None
    return None


def _check_gpu() -> DoctorCheck:
    executable = shutil.which("nvidia-smi")
    if executable is None:
        return DoctorCheck("GPU", "WARN", "nvidia-smi not found; GPU is optional for LANTERN")
    try:
        proc = subprocess.run(
            [executable, "--query-gpu=name,memory.total", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=_NVIDIA_SMI_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return DoctorCheck("GPU", "WARN", "nvidia-smi present but failed to run; GPU is optional")
    output = proc.stdout.strip()
    if proc.returncode != 0 or not output:
        return DoctorCheck("GPU", "WARN", "nvidia-smi reported no GPU; GPU is optional")
    return DoctorCheck("GPU", "PASS", output.splitlines()[0].strip())


def _check_import(module_name: str) -> DoctorCheck:
    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:
        return DoctorCheck(f"{module_name} importable", "FAIL", str(exc))
    version = getattr(module, "__version__", "unknown version")
    return DoctorCheck(f"{module_name} importable", "PASS", f"version {version}")


def _check_dir(path: Path, label: str) -> DoctorCheck:
    if not path.is_dir():
        return DoctorCheck(label, "WARN", f"{path} missing (created on demand)")
    if not os.access(path, os.W_OK):
        return DoctorCheck(label, "FAIL", f"{path} exists but is not writable")
    return DoctorCheck(label, "PASS", f"{path} exists and is writable")


def _doctor_checks() -> list[DoctorCheck]:
    settings = load_settings()
    python_ok = sys.version_info[:2] >= _MIN_PYTHON
    wsl = " (WSL detected)" if _detect_wsl() else ""
    cpu_count = os.cpu_count()
    mem_gib = _mem_total_gib()

    checks = [
        DoctorCheck(
            f"Python >= {'.'.join(map(str, _MIN_PYTHON))}",
            "PASS" if python_ok else "FAIL",
            platform.python_version(),
        ),
        DoctorCheck("Operating system", "PASS", platform.platform() + wsl),
        DoctorCheck(
            "CPU",
            "PASS" if cpu_count else "WARN",
            f"{cpu_count} logical CPUs" if cpu_count else "could not determine CPU count",
        ),
        DoctorCheck(
            "RAM",
            "PASS" if mem_gib is not None else "WARN",
            f"{mem_gib:.1f} GiB total" if mem_gib is not None else "could not read /proc/meminfo",
        ),
        _check_gpu(),
        _check_import("duckdb"),
        _check_import("pyarrow"),
        _check_dir(settings.data_dir, "data/ directory"),
        _check_dir(settings.runs_dir, "runs/ directory"),
        DoctorCheck(
            "virtualenv (.venv)",
            "PASS" if (settings.project_root / ".venv").is_dir() else "WARN",
            str(settings.project_root / ".venv"),
        ),
    ]
    return checks


@app.command()
def doctor() -> None:
    """Report the local environment as a PASS/WARN/FAIL table.

    Exit code is 0 unless at least one check FAILs. A missing GPU is only a
    WARN: LANTERN's core pipeline never requires one.
    """
    checks = _doctor_checks()
    table = Table(title="lantern doctor", show_lines=False)
    table.add_column("Check", style="bold")
    table.add_column("Status")
    table.add_column("Detail", overflow="fold")
    for check in checks:
        style = _STATUS_STYLES.get(check.status, "white")
        table.add_row(check.name, f"[{style}]{check.status}[/{style}]", check.detail)
    console.print(table)
    failures = [check for check in checks if check.status == "FAIL"]
    if failures:
        console.print(f"[red]{len(failures)} check(s) failed.[/red]")
        raise typer.Exit(code=1)
    console.print("Environment OK (WARNs are acceptable).")


@datasets_app.command("list")
def datasets_list() -> None:
    """List registered dataset adapters with source, release, and status."""
    settings = load_settings()
    table = Table(title="Registered dataset adapters")
    table.add_column("Name", style="bold")
    table.add_column("Source")
    table.add_column("Release")
    table.add_column("Status")
    for name in list_adapters():
        adapter = get_adapter(name, settings.data_dir)
        meta = adapter.metadata()
        release = adapter.version() or "not pinned"
        status = "stub (planned)" if isinstance(adapter, StubDatasetAdapter) else "implemented"
        table.add_row(name, meta.source_name, release, status)
    console.print(table)


@runs_app.command("list")
def runs_list() -> None:
    """List recorded runs (id, status, seed, created/finished timestamps)."""
    settings = load_settings()
    manager = RunManager(settings.runs_dir)
    run_ids = manager.list_runs()
    if not run_ids:
        console.print(f"No runs recorded yet under {settings.runs_dir}.")
        console.print("Create one with: lantern demo")
        return
    table = Table(title=f"Runs in {settings.runs_dir}")
    table.add_column("Run ID", style="bold", no_wrap=True)
    table.add_column("Status")
    table.add_column("Seed")
    table.add_column("Created (UTC)")
    for run_id in run_ids:
        try:
            metadata = manager.load_run(run_id).read_metadata()
        except (RunError, FileNotFoundError, ValueError) as exc:
            table.add_row(run_id, "[red]unreadable[/red]", "-", str(exc))
            continue
        table.add_row(
            run_id,
            metadata.status,
            str(metadata.seed),
            metadata.created_at.strftime("%Y-%m-%d %H:%M"),
        )
    console.print(table)


@runs_app.command("show")
def runs_show(run_id: str) -> None:
    """Show one run's metadata, artifacts, and provenance summary."""
    settings = load_settings()
    manager = RunManager(settings.runs_dir)
    try:
        run = manager.load_run(run_id)
    except (ValueError, FileNotFoundError, RunError) as exc:
        console.print(f"[red]error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    metadata = run.read_metadata()

    table = Table(title=f"Run {run_id}", show_header=False)
    table.add_column("Field", style="bold")
    table.add_column("Value", overflow="fold")
    table.add_row("Status", metadata.status)
    table.add_row("Created (UTC)", metadata.created_at.isoformat())
    finished = metadata.finished_at.isoformat() if metadata.finished_at else "-"
    table.add_row("Finished (UTC)", finished)
    table.add_row("Seed", str(metadata.seed))
    table.add_row("App version", metadata.app_version)
    table.add_row("Python", metadata.python_version)
    table.add_row("Git commit", metadata.git_commit or "unavailable")
    table.add_row("Config sha256", metadata.config_sha256)
    table.add_row(
        "Dataset versions",
        ", ".join(f"{k}={v}" for k, v in sorted(metadata.dataset_versions.items())) or "-",
    )
    table.add_row("Directory", str(run.root))
    console.print(table)

    chain = run.load_provenance()
    kinds: dict[str, int] = {}
    for record in chain.records():
        kinds[record.kind] = kinds.get(record.kind, 0) + 1
    kind_summary = ", ".join(f"{kind} x{count}" for kind, count in sorted(kinds.items())) or "empty"
    console.print(f"Provenance: {len(chain)} record(s) ({kind_summary})")

    artifacts = Table(title="Artifacts", show_header=False)
    artifacts.add_column("Artifact", style="bold")
    artifacts.add_column("Present")
    for label, path in (
        ("config.yaml", run.config_path),
        ("metadata.json", run.metadata_path),
        ("provenance.json", run.provenance_path),
        ("report.md", run.report_path),
    ):
        artifacts.add_row(label, "yes" if path.is_file() else "no")
    for label, directory in (
        ("intermediate/", run.intermediate_dir),
        ("results/", run.results_dir),
        ("figures/", run.figures_dir),
        ("logs/", run.logs_dir),
    ):
        count = len(list(directory.iterdir())) if directory.is_dir() else 0
        artifacts.add_row(label, f"{count} file(s)")
    console.print(artifacts)


@app.command()
def reproduce(
    study: Path | None = typer.Argument(
        None, help="Path to a study YAML (e.g. studies/wrn-msi-chan2019.yaml)."
    ),
    seed: int | None = typer.Option(
        None, "--seed", help="Override the study's pre-registered seed (recorded as override)."
    ),
    list_studies: bool = typer.Option(
        False, "--list", help="List study configs under <project_root>/studies/."
    ),
) -> None:
    """Run a reproduction study end-to-end into a new managed run.

    Loads the study contract, wires the pinned dataset adapters (importing to
    Parquet only when missing), runs the cohort build, per-arm scans,
    concordance validation, and falsification battery, and writes the report
    with mechanical per-claim verdicts.
    """
    from lantern.reproduce import (  # local import: keeps CLI startup light
        StudyConfigError,
        load_study,
        run_reproduction,
    )

    settings = load_settings()
    studies_dir = settings.project_root / "studies"
    if list_studies:
        table = Table(title=f"Studies in {studies_dir}")
        table.add_column("File", style="bold")
        table.add_column("Study ID")
        table.add_column("Title", overflow="fold")
        yaml_files = sorted(studies_dir.glob("*.yaml")) if studies_dir.is_dir() else []
        if not yaml_files:
            console.print(f"No study configs found under {studies_dir}.")
            return
        from lantern.discover import DiscoveryConfigError, load_discovery_study

        for path in yaml_files:
            try:
                loaded = load_study(path)
            except StudyConfigError as exc:
                try:
                    load_discovery_study(path)
                except DiscoveryConfigError:
                    table.add_row(path.name, "[red]invalid[/red]", str(exc))
                continue  # a valid discovery study belongs to `lantern discover --list`
            table.add_row(path.name, loaded.study_id, loaded.title)
        console.print(table)
        return
    if study is None:
        console.print("[red]error:[/red] provide a study YAML path or use --list")
        raise typer.Exit(code=2)
    try:
        summary = run_reproduction(
            study.expanduser().resolve(),
            data_root=settings.data_dir,
            runs_root=settings.runs_dir,
            seed=seed,
            log_level=settings.log_level,
        )
    except Exception as exc:
        console.print(f"[red]error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(f"[bold]Run completed:[/bold] {summary.run_id}")
    positive_label, negative_label = summary.group_labels
    for arm_id, (n_positive, n_negative) in summary.arm_cohorts.items():
        console.print(
            f"Cohort ({arm_id}): {n_positive} {positive_label} vs {n_negative} {negative_label}"
        )
    verdict_table = Table(title="Per-claim verdicts (mechanical, pre-declared criteria)")
    verdict_table.add_column("Claim", style="bold", overflow="fold")
    verdict_table.add_column("Verdict")
    for verdict in summary.verdicts:
        verdict_table.add_row(verdict.target_id, verdict.verdict)
    console.print(verdict_table)
    console.print(f"Report:  {summary.report_path}")
    console.print(f"Results: {summary.json_path}")
    console.print(f"Inspect with: lantern runs show {summary.run_id}")


@app.command()
def discover(
    study: Path | None = typer.Argument(
        None, help="Path to a discovery study YAML (e.g. studies/msi-high-discovery-001.yaml)."
    ),
    seed: int | None = typer.Option(
        None, "--seed", help="Override the study's pre-registered seed (recorded as override)."
    ),
    list_studies: bool = typer.Option(
        False, "--list", help="List discovery study configs under <project_root>/studies/."
    ),
) -> None:
    """Run a Discovery Mode study end-to-end into a new managed run.

    Emits hypothesis cards - computationally supported candidates that may
    warrant experimental investigation - never verdicts, findings, or treatment
    claims. Guardrails, effect floors, candidate criteria and the novelty
    baseline are frozen in the study YAML before execution.
    """
    from lantern.discover import (  # local import: keeps CLI startup light
        COUNTED_LAYERS,
        DISCOVERY_BANNER,
        DiscoveryConfigError,
        load_discovery_study,
        run_discovery,
    )

    settings = load_settings()
    studies_dir = settings.project_root / "studies"
    if list_studies:
        table = Table(title=f"Discovery studies in {studies_dir}")
        table.add_column("File", style="bold")
        table.add_column("Study ID")
        table.add_column("Title", overflow="fold")
        rows = 0
        for path in sorted(studies_dir.glob("*.yaml")) if studies_dir.is_dir() else []:
            try:
                loaded = load_discovery_study(path)
            except DiscoveryConfigError:
                continue  # not a discovery study (reproduction studies live here too)
            table.add_row(path.name, loaded.study_id, loaded.title)
            rows += 1
        if not rows:
            console.print(f"No discovery study configs found under {studies_dir}.")
            return
        console.print(table)
        return
    if study is None:
        console.print("[red]error:[/red] provide a discovery study YAML path or use --list")
        raise typer.Exit(code=2)
    console.print(Panel.fit(f"[bold yellow]{DISCOVERY_BANNER}[/bold yellow]"))
    try:
        summary = run_discovery(
            study.expanduser().resolve(),
            data_root=settings.data_dir,
            runs_root=settings.runs_dir,
            seed=seed,
            log_level=settings.log_level,
        )
    except Exception as exc:
        console.print(f"[red]error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(f"[bold]Run completed:[/bold] {summary.run_id}")
    positive_label, negative_label = summary.group_labels
    for arm_id, (n_positive, n_negative) in summary.arm_cohorts.items():
        console.print(
            f"Cohort ({arm_id}): {n_positive} {positive_label} vs {n_negative} {negative_label}"
        )
    card_table = Table(title="Candidate hypothesis cards (NOT findings, NOT treatments)")
    card_table.add_column("Rank", style="bold")
    card_table.add_column("Gene")
    card_table.add_column("Evidence layers")
    card_table.add_column("Novelty")
    for rank, card in enumerate(summary.cards, start=1):
        card_table.add_row(
            str(rank),
            card.candidate_gene,
            f"{card.evidence_layer_count}/{len(COUNTED_LAYERS)} independent: "
            f"{', '.join(card.counted_layers_present) or 'none'}",
            card.novelty_flag,
        )
    console.print(card_table)
    console.print(f"Report:  {summary.report_path}")
    console.print(f"Results: {summary.json_path}")
    console.print(f"Inspect with: lantern runs show {summary.run_id}")
    console.print(Panel.fit(f"[bold yellow]{DISCOVERY_BANNER}[/bold yellow]"))


@literature_app.command("seed")
def literature_seed(
    corpus_release: str = typer.Option(
        ..., "--corpus-release", help="Corpus release to seed against, e.g. 2026-08-17-1."
    ),
    write: bool = typer.Option(
        True, "--write/--dry-run", help="Write the cards to the literature store."
    ),
) -> None:
    """Build the M-L3 seeded WRN card set from the stored corpus.

    Every claim quote is validated verbatim against the stored source text as
    the cards are built; a source the corpus does not hold produces NO card and
    is reported as missing rather than invented.
    """
    from lantern.literature.check import (  # local import: keeps CLI startup light
        LiteratureCheckError,
        seed_corpus_cards,
    )

    settings = load_settings()
    try:
        seed = seed_corpus_cards(
            data_root=settings.data_dir, corpus_release=corpus_release, write=write
        )
    except (LiteratureCheckError, ValueError, OSError) as exc:
        console.print(f"[red]error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    table = Table(title=f"Seeded evidence cards ({corpus_release})")
    table.add_column("Seed key", style="bold")
    table.add_column("Source")
    table.add_column("Tier")
    table.add_column("Tier method")
    table.add_column("Claims")
    for card, spec in zip(seed.cards, seed.specs, strict=True):
        table.add_row(
            spec.key,
            card.source.source_id,
            card.tier_display,
            card.tier_method or "-",
            str(len(card.claims)),
        )
    console.print(table)
    if seed.missing_source_ids:
        console.print(
            "[yellow]Sources named by the seed spec but ABSENT from the corpus "
            f"(no card invented):[/yellow] {', '.join(seed.missing_source_ids)}"
        )
    console.print(
        f"{len(seed.registry_records)} WRN trial registry record(s) and "
        f"{len(seed.cautionary_registry_records)} cautionary precedent(s): every one "
        "hasResults=false, tier trial_registry_record, never evidence."
    )
    console.print(f"{len(seed.negative_evidence)} negative-evidence record(s) carried.")
    if not write:
        console.print("[yellow]Dry run: nothing written to the store.[/yellow]")


def _open_semantic_channel(data_root: Path, config_path: Path) -> tuple[Any, Any]:
    """Load the pinned embedder and open the dense channel for a check run.

    Returns the channel and the DuckDB handle the caller must close. Kept out of
    the command body so the GPU imports stay local to the ``--semantic`` path.
    """
    from lantern.literature.embeddings import (
        QWEN3_EMBEDDING_8B,
        SentenceTransformerEmbedder,
    )
    from lantern.literature.novelty import load_novelty_config
    from lantern.literature.semantic import SemanticChannel, SemanticChannelConfig
    from lantern.literature.store import LiteratureStore
    from lantern.storage import DuckDBStore

    config = load_novelty_config(config_path)
    if config.semantic is None:
        raise ValueError(
            f"--semantic was requested but {config_path} carries no `semantic:` block. "
            "The channel's parameters are a frozen part of the contract, never a "
            "command-line default."
        )
    store = LiteratureStore(data_root, corpus_release=config.corpus_release)
    embedder = SentenceTransformerEmbedder(QWEN3_EMBEDDING_8B, device="cuda", batch_size=8)
    duck = DuckDBStore(data_root / "lantern.duckdb")
    channel = SemanticChannel(
        store=store,
        duck=duck,
        embedder=embedder,
        sources=store.read_sources(),
        config=SemanticChannelConfig.from_spec(config.semantic),
    )
    return channel, duck


@literature_app.command("embed")
def literature_embed(
    corpus_release: str = typer.Option(
        ..., "--corpus-release", help="Corpus release to embed, e.g. 2026-08-17-2."
    ),
    batch_size: int = typer.Option(16, "--batch-size", help="GPU batch size."),
    max_seq_length: int = typer.Option(
        2048, "--max-seq-length", help="Token cap per chunk; the truncation policy is recorded."
    ),
    device: str = typer.Option("cuda", "--device", help="Torch device for the embedder."),
) -> None:
    """Build the OPTIONAL dense retrieval index for one corpus release (M-L6).

    Needs the GPU extra (`uv sync --extra gpu`). Everything else in LANTERN —
    including the complete lexical novelty check — runs without it, and a
    missing extra is reported as such rather than silently degraded.
    """
    from lantern.literature.embeddings import (  # local import: keeps CLI startup light
        QWEN3_EMBEDDING_8B,
        EmbeddingBackendUnavailableError,
        SentenceTransformerEmbedder,
        build_corpus_index,
    )
    from lantern.literature.store import LiteratureStore

    settings = load_settings()
    store = LiteratureStore(settings.data_dir, corpus_release=corpus_release)
    try:
        embedder = SentenceTransformerEmbedder(
            QWEN3_EMBEDDING_8B, device=device, batch_size=batch_size
        )
        embedder._model.max_seq_length = max_seq_length
        report = build_corpus_index(store, embedder)
    except (EmbeddingBackendUnavailableError, ValueError, OSError) as exc:
        console.print(f"[red]error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    payload = report.as_dict()
    table = Table(title=f"Dense index built ({corpus_release})")
    table.add_column("Field", style="bold")
    table.add_column("Value")
    for key in (
        "model_id",
        "model_revision",
        "dim",
        "normalized",
        "device",
        "dtype",
        "n_chunks",
        "n_skipped",
        "wall_clock_seconds",
        "chunks_per_second",
        "peak_vram_allocated_gib",
    ):
        table.add_row(key, str(payload[key]))
    console.print(table)
    console.print(
        "An index may only be queried by the model that built it: model id, "
        "revision and dimension are recorded in the Parquet file metadata, and a "
        "cross-model query raises rather than joining incomparable vectors."
    )


@literature_app.command("check")
def literature_check(
    run_id: str = typer.Argument(..., help="Discovery run id to check, e.g. 2026-08-17-...-012."),
    config: Path | None = typer.Option(
        None, "--config", help="Frozen novelty-check contract YAML (default: studies/)."
    ),
    live: bool = typer.Option(
        True,
        "--live/--offline",
        help="Query Europe PMC live in addition to the local corpus snapshot.",
    ),
    semantic: bool = typer.Option(
        False,
        "--semantic/--no-semantic",
        help=(
            "Enable the OPTIONAL dense recall channel (M-L6). Off by default: it "
            "needs the GPU extra and a built index, and the lexical check is "
            "complete without it."
        ),
    ),
) -> None:
    """Check a discovery run's candidates against the literature, mutating nothing.

    Writes a NEW run recording, per candidate, every query executed, the hit
    counts, the scope and the outcome from the six-outcome vocabulary. The
    checked run is opened read-only; its cards keep the flags its own scan
    produced. No language model is involved at any point.
    """
    from lantern.literature.check import (  # local import: keeps CLI startup light
        CHECK_BANNER,
        DEFAULT_CONFIG_RELPATH,
        LiteratureCheckError,
        run_literature_check,
    )
    from lantern.literature.embeddings import EmbeddingBackendUnavailableError

    settings = load_settings()
    config_path = (
        config.expanduser().resolve()
        if config is not None
        else settings.project_root / DEFAULT_CONFIG_RELPATH
    )
    client = None
    if live:
        from lantern.datasets.literature.client import EuropePmcClient

        client = EuropePmcClient()
    console.print(Panel.fit(f"[bold yellow]{CHECK_BANNER}[/bold yellow]"))
    channel = None
    duck = None
    try:
        if semantic:
            channel, duck = _open_semantic_channel(settings.data_dir, config_path)
        summary = run_literature_check(
            run_id,
            data_root=settings.data_dir,
            runs_root=settings.runs_dir,
            config_path=config_path,
            client=client,
            semantic=channel,
        )
    except (
        LiteratureCheckError,
        EmbeddingBackendUnavailableError,
        RunError,
        ValueError,
        FileNotFoundError,
        OSError,
    ) as exc:
        # A missing GPU extra is a degradation to REPORT, not a traceback: the
        # lexical check is complete without it (CLAUDE.md "Local Models").
        console.print(f"[red]error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    finally:
        if duck is not None:
            duck.close()
    console.print(f"[bold]Run completed:[/bold] {summary.run_id}")
    console.print(
        f"Checked {summary.n_candidates} candidate(s) of {summary.source_run_id} "
        f"against corpus release {summary.corpus_release} "
        f"(live arm {'enabled' if summary.live_arm else 'disabled'})."
    )
    table = Table(title="Upgraded novelty flags (a recorded scope, never a novelty claim)")
    table.add_column("Candidate", style="bold")
    table.add_column("Before")
    table.add_column("After")
    table.add_column("Local hits")
    table.add_column("Live hits")
    table.add_column("Citations")
    for result in summary.results:
        table.add_row(
            result.symbol,
            result.previous_flag or "-",
            result.outcome,
            str(result.local_hits),
            str(result.live_hits),
            str(len(result.cards)),
        )
    console.print(table)
    console.print(
        "Semantic recall channel: "
        + (
            "[bold]ENABLED[/bold] — its model, revision, dimension, depth, "
            "threshold and admission rule are recorded on every search record, and "
            "every card names the arm that retrieved it."
            if summary.semantic_arm
            else "disabled (recorded as disabled on every search record)."
        )
    )
    console.print(f"Report:  {summary.report_path}")
    console.print(f"Results: {summary.json_path}")
    console.print(f"Checked run {summary.source_run_id} was NOT modified.")
    console.print(Panel.fit(f"[bold yellow]{CHECK_BANNER}[/bold yellow]"))


@app.command()
def demo(
    seed: int = typer.Option(
        DEFAULT_SEED, "--seed", help="Seed for the deterministic synthetic generator."
    ),
    slug: str = typer.Option(
        "synthetic-demo", "--slug", help="Run slug (lowercase words joined by hyphens)."
    ),
) -> None:
    """Run the end-to-end synthetic demo pipeline under a new managed run.

    SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE: the recovered effect is
    planted by construction and demonstrates infrastructure only.
    """
    from lantern.analysis.dependency import run_demo  # local import: keeps CLI startup light

    settings = load_settings()
    console.print(Panel.fit(f"[bold yellow]{SYNTHETIC_LABEL}[/bold yellow]"))
    try:
        summary = run_demo(settings.runs_dir, seed=seed, slug=slug, log_level=settings.log_level)
    except ValueError as exc:
        console.print(f"[red]error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print()
    console.print(f"[bold]Run completed:[/bold] {summary.run_id}")
    console.print(
        f"Cohorts: {summary.n_mutant} mutant vs {summary.n_wildtype} wildtype synthetic lines"
    )
    console.print(
        f"Top gene by q-value: [bold]{summary.top_gene}[/bold] "
        f"(q={summary.top_q_value:.2e}; planted by construction)"
    )
    console.print(f"Genes significant at q<0.05: {summary.n_significant}")
    console.print(f"Report:  {summary.report_path}")
    console.print(f"Figure:  {summary.figure_path}")
    console.print(f"Results: {summary.results_path}")
    console.print(f"Inspect with: lantern runs show {summary.run_id}")
    console.print(Panel.fit(f"[bold yellow]{SYNTHETIC_LABEL}[/bold yellow]"))
