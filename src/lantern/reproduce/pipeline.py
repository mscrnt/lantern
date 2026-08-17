"""End-to-end reproduction pipeline: study YAML -> immutable run -> report.

Wires the dataset adapters (importing to Parquet only when the processed
artifact is missing), builds cohorts with a full exclusion ledger, runs the
per-arm genome-wide scans, the per-line concordance validation, and the
falsification battery, assigns MECHANICAL verdicts from the pre-declared
criteria, and writes the standard LANTERN run artifacts: immutable resolved
config, per-arm results Parquet, ``results/reproduction.json``
(schema_version 1), figures, ``report.md``, and a full provenance chain
``source_dataset -> imported_artifact -> analysis -> result`` per arm.
"""

from __future__ import annotations

import json
import math
import re
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from lantern.datasets.base import DatasetAdapter
from lantern.datasets.demeter2 import Demeter2Adapter
from lantern.datasets.depmap import DepMap26Q1UnpinnedAdapter, DepMapAdapter
from lantern.datasets.msilabels import MsiLabelsAdapter
from lantern.logging_setup import get_logger, setup_logging, teardown_run_logging
from lantern.provenance import (
    ProvenanceChain,
    ProvenanceRecord,
    collect_software_versions,
    sha256_file,
)
from lantern.reports import (
    plot_concordance_scatter,
    plot_group_comparison,
    plot_volcano,
    render_reproduction_report,
)
from lantern.reproduce.cohort import (
    ArmCohort,
    CohortStep,
    LabelTable,
    anomaly_counts,
    build_hotspot_label_table,
    build_label_table,
    build_matrix_cohort,
    map_labels_to_model_ids,
    matrix_missing_label_step,
    matrix_unlabeled_models_step,
)
from lantern.reproduce.config import (
    HotspotLabelInstrument,
    PublishedCohort,
    StudyConfig,
    load_study,
    study_config_dict,
)
from lantern.reproduce.stages import (
    ArmScan,
    ConcordanceResult,
    CrossReleaseResult,
    StageError,
    confounder_tables,
    context_gene_check,
    cross_release_concordance,
    matrix_coverage_phrase,
    msi_score_cross_check,
    negative_control_check,
    per_line_concordance,
    permutation_battery,
    resolve_gene_column,
    restricted_stage,
    scan_arm,
)
from lantern.reproduce.verdicts import VerdictResult, evaluate_targets
from lantern.runs import Run, RunManager
from lantern.storage import read_parquet, write_parquet

_SCHEMA_VERSION = 1
_TOP_N_REPORT = 10
_SOFTWARE_PACKAGES = ("numpy", "pandas", "scipy", "pyarrow", "matplotlib", "openpyxl")

#: Processed-Parquet layout per depmap-family release entry (ADR-0008). The
#: unpinned 26Q1 entry keys MSIScore per SequencingID, so its signatures
#: dataset carries TWO artifacts: the default-entry filtered table (primary)
#: and the preserved unfiltered table.
_DEPMAP_FAMILY_FILES: dict[str, dict[str, list[str]]] = {
    "depmap": {
        "crispr-gene-effect": ["crispr_gene_effect.parquet"],
        "model": ["model.parquet"],
        "omics-signatures": ["omics_signatures.parquet"],
        "hotspot-mutations": ["hotspot_mutations.parquet"],
    },
    "depmap-26q1-unpinned": {
        "crispr-gene-effect": ["crispr_gene_effect.parquet"],
        "model": ["model.parquet"],
        "global-signatures": [
            "global_signatures.parquet",
            "global_signatures_unfiltered.parquet",
        ],
    },
}
#: Cross-check score-carrier dataset id per depmap-family release entry.
_DEPMAP_SIGNATURES_DATASET: dict[str, str] = {
    "depmap": "omics-signatures",
    "depmap-26q1-unpinned": "global-signatures",
}
_DEMETER2_FILES = {"d2-drive": "drive_gene_dep_scores.parquet"}
_MSILABELS_FILES = {"msi-labels": "chan2019_supp_t1.parquet"}
_MSILABELS_GHANDI = "ghandi2019_msi_calls.parquet"

logger = get_logger("reproduce.pipeline")


class ReproductionError(RuntimeError):
    """The reproduction pipeline could not run to completion."""


@dataclass(frozen=True)
class ReproductionSummary:
    """Outcome of one reproduction run: identifiers, verdicts, and paths."""

    run_id: str
    run_root: Path
    study_id: str
    seed: int
    verdicts: list[VerdictResult]
    report_path: Path
    json_path: Path
    arm_cohorts: dict[str, tuple[int, int]]  # arm -> (n_positive, n_negative)
    group_labels: tuple[str, str]  # display labels for the (positive, negative) cohorts


def _label_slug(label: str) -> str:
    """Machine-key slug of a cohort display label (``KRAS-mutant`` -> ``kras_mutant``)."""
    slug = re.sub(r"[^0-9a-zA-Z]+", "_", label).strip("_").lower()
    return slug or "group"


def _relabel_counts_key(key: str, pos_slug: str, neg_slug: str) -> str:
    """Replace the schema-stable ``msi``/``mss`` key tokens with label slugs.

    Study 0001's internal machine keys (``n_msi``, ``no_screen_excluded_mss``,
    ...) are schema-stable, but rendering them verbatim for a study whose
    cohorts are NOT MSI/MSS invites misreading — on a platform whose flagship
    biomarker IS MSI. Reader-facing count keys are therefore rewritten with
    slugs of the study's own group labels. For study 0001 itself the labels
    are literally MSI/MSS, so the rewrite is the identity and its committed
    artifacts stay byte-identical.
    """
    parts = key.split("_")
    return "_".join(
        pos_slug if part == "msi" else neg_slug if part == "mss" else part for part in parts
    )


def _relabel_step_dicts(
    steps: list[dict[str, Any]], pos_slug: str, neg_slug: str
) -> list[dict[str, Any]]:
    """Apply :func:`_relabel_counts_key` to every step's counts mapping."""
    return [
        {
            **step,
            "counts": {
                _relabel_counts_key(str(key), pos_slug, neg_slug): value
                for key, value in step["counts"].items()
            },
        }
        for step in steps
    ]


def _jsonable(value: Any) -> Any:
    """Recursively convert a payload to strict-JSON-compatible values.

    NaN/inf floats become ``None`` (never fake numbers), numpy scalars become
    Python scalars, paths become strings.
    """
    if value is pd.NA:
        return None
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, np.generic):
        return _jsonable(value.item())
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Path):
        return str(value)
    return value


def ensure_imported(
    adapter: DatasetAdapter,
    dataset_id: str,
    expected_files: list[str],
    source_ids: list[str],
) -> tuple[list[Path], ProvenanceRecord]:
    """Import a dataset unless its processed Parquet already exists.

    On reuse, an ``imported_artifact`` record is still emitted with the REAL
    sha256 of the artifact on disk, honestly marked as reused, chained to the
    adapter's source record(s).
    """
    paths = [adapter.processed_dir / name for name in expected_files]
    if all(path.is_file() for path in paths):
        record = ProvenanceRecord(
            kind="imported_artifact",
            name=f"{adapter.name}-{dataset_id}-import-reused",
            description=(
                f"Reused existing processed artifact(s) for {adapter.name}/{dataset_id}; "
                "checksums computed from the bytes on disk at run time."
            ),
            source_name=adapter.metadata().source_name,
            dataset_release=adapter.version(),
            checksum_sha256=sha256_file(paths[0]),
            input_ids=list(source_ids),
            parameters={
                "dataset_id": dataset_id,
                "reused": True,
                "files": {path.name: sha256_file(path) for path in paths},
            },
            software=collect_software_versions("pandas", "pyarrow"),
        )
        return paths, record
    result = adapter.import_data(dataset_id)
    return list(result.output_paths), result.provenance


def _resolve_symbols(columns: list[str], symbols: list[str]) -> dict[str, str]:
    """Map each resolvable symbol to its matrix column (absent symbols omitted)."""
    resolved: dict[str, str] = {}
    for symbol in symbols:
        column = resolve_gene_column(columns, symbol)
        if column is not None:
            resolved[symbol] = column
    return resolved


def _top_rows(results: pd.DataFrame, rank_column: str, n: int) -> list[dict[str, Any]]:
    ranked = results.loc[results[rank_column].notna()].sort_values(rank_column, kind="mergesort")
    return [{str(k): v for k, v in row.items()} for row in ranked.head(n).to_dict("records")]


def _focus_gene_rows(scan: ArmScan, symbols: list[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for symbol in symbols:
        row = scan.gene_row(symbol)
        if row is None:
            rows.append(
                {
                    "symbol": symbol,
                    "present": False,
                    "status": f"ABSENT from the {scan.arm_id} matrix (UNTESTABLE)",
                }
            )
            continue
        if not bool(row["tested"]):
            coverage = matrix_coverage_phrase(row)
            qualifier = f"; {coverage}" if coverage is not None else ""
            status = f"present, not tested ({row['exclusion_reason']}{qualifier})"
        elif bool(row["is_hit"]):
            status = "hit"
        else:
            status = "tested, not a hit"
        rows.append({"symbol": symbol, "present": True, "status": status, **row})
    return rows


def _format_published_cohort_note(
    template: str | None,
    *,
    arm_id: str,
    cohort: ArmCohort,
    published: PublishedCohort | None,
    claim_gene: str,
    scan: ArmScan,
) -> str | None:
    """Fill an arm's ``published_cohort_note`` template with run-derived counts.

    Placeholders (see :class:`~lantern.reproduce.config.ArmConfig`):
    ``{n_msi}``/``{n_mss}``, ``{published_n_msi}``/``{published_n_mss}``,
    ``{claim_gene}``, and ``{claim_n_msi}``/``{claim_n_mss}`` — the claim
    gene's per-gene cohort after per-line missingness, ``n/a`` when the gene
    is absent or untested in this arm (reported, never faked).
    """
    if template is None:
        return None
    row = scan.gene_row(claim_gene)

    def per_gene_count(name: str) -> str:
        value = None if row is None else row.get(name)
        try:
            number = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return "n/a"
        return str(int(number)) if math.isfinite(number) else "n/a"

    values: dict[str, Any] = {
        "n_msi": cohort.n_msi,
        "n_mss": cohort.n_mss,
        "published_n_msi": published.n_msi if published is not None else "n/a",
        "published_n_mss": published.n_mss if published is not None else "n/a",
        "claim_gene": claim_gene,
        "claim_n_msi": per_gene_count("n_msi"),
        "claim_n_mss": per_gene_count("n_mss"),
    }
    try:
        return template.format(**values)
    except (KeyError, IndexError) as exc:
        raise ReproductionError(
            f"published_cohort_note for arm {arm_id!r} uses an unknown placeholder: {exc}"
        ) from exc


def _observed_lineage_counts(model: pd.DataFrame, column: str) -> dict[str, int]:
    if column not in model.columns:
        raise ReproductionError(
            f"lineage_mapping.source_column {column!r} is not a column of the model table"
        )
    counts = model[column].value_counts(dropna=True)
    return {str(value): int(count) for value, count in counts.items()}


def run_reproduction(
    study_path: Path,
    *,
    data_root: Path,
    runs_root: Path,
    seed: int | None = None,
    log_level: str = "INFO",
) -> ReproductionSummary:
    """Execute a reproduction study end-to-end under a new managed run.

    ``seed`` overrides the study's pre-registered seed (recorded as an
    override in the frozen config). Raises on any halt condition — e.g. the
    same-data-version concordance falling below its pre-registered threshold.
    """
    study = load_study(study_path)
    effective_seed = study.seed if seed is None else seed
    is_hotspot = isinstance(study.label_instrument, HotspotLabelInstrument)

    # One depmap-family release entry per study (ADR-0008: never mix tracks
    # inside one analysis); the pinned anchor stays the default for model
    # metadata when no arm binds a depmap-family matrix.
    depmap_family_used = sorted(
        {arm.adapter for arm in study.arms.values() if arm.adapter in _DEPMAP_FAMILY_FILES}
    )
    if len(depmap_family_used) > 1:
        raise ReproductionError(
            "a study cannot mix depmap release entries across arms — pinned "
            f"anchors and unpinned cross-checks are separate tracks (ADR-0008); "
            f"got {depmap_family_used}"
        )
    depmap_name = depmap_family_used[0] if depmap_family_used else "depmap"
    depmap: DepMapAdapter | DepMap26Q1UnpinnedAdapter = (
        DepMap26Q1UnpinnedAdapter(data_root)
        if depmap_name == "depmap-26q1-unpinned"
        else DepMapAdapter(data_root)
    )
    demeter2 = Demeter2Adapter(data_root)
    msilabels = MsiLabelsAdapter(data_root)
    adapters: dict[str, DatasetAdapter] = {
        depmap_name: depmap,
        "demeter2": demeter2,
    }
    for arm_id, arm in study.arms.items():
        if arm.adapter not in adapters:
            raise ReproductionError(
                f"arm {arm_id!r} uses unsupported adapter {arm.adapter!r} "
                f"(supported: {sorted(adapters)})"
            )
    needs_crispr = bool(depmap_family_used)
    needs_drive = any(arm.adapter == "demeter2" for arm in study.arms.values())
    needs_msilabels = not is_hotspot  # the hotspot instrument replaces the xlsx labels
    needs_signatures = study.label_instrument.cross_check is not None
    signatures_dataset_id = _DEPMAP_SIGNATURES_DATASET[depmap_name]
    depmap_files = _DEPMAP_FAMILY_FILES[depmap_name]

    # --- imports (global processed artifacts; reused when already present) ---
    # Only the adapters this study actually uses are imported and recorded.
    depmap_source = depmap.provenance()
    sources: list[ProvenanceRecord] = [depmap_source]
    import_records: dict[str, ProvenanceRecord] = {}
    depmap_dataset_ids = (["crispr-gene-effect"] if needs_crispr else []) + ["model"]
    if needs_signatures:
        depmap_dataset_ids.append(signatures_dataset_id)
    if is_hotspot:
        depmap_dataset_ids.append("hotspot-mutations")
    depmap_paths: dict[str, Path] = {}
    for dataset_id in depmap_dataset_ids:
        paths, record = ensure_imported(
            depmap, dataset_id, depmap_files[dataset_id], [depmap_source.id]
        )
        depmap_paths[dataset_id] = paths[0]
        import_records[f"{depmap_name}:{dataset_id}"] = record
    drive_paths: list[Path] | None = None
    if needs_drive:
        demeter2_source = demeter2.provenance()
        sources.append(demeter2_source)
        drive_paths, drive_record = ensure_imported(
            demeter2,
            "d2-drive",
            [_DEMETER2_FILES["d2-drive"]],
            [demeter2_source.id],
        )
        import_records["demeter2:d2-drive"] = drive_record
    chan: pd.DataFrame | None = None
    ghandi: pd.DataFrame | None = None
    if needs_msilabels:
        chan_source, ghandi_source = msilabels.source_records()
        sources.extend([chan_source, ghandi_source])
        msi_paths, msi_record = ensure_imported(
            msilabels,
            "msi-labels",
            [_MSILABELS_FILES["msi-labels"], _MSILABELS_GHANDI],
            [chan_source.id, ghandi_source.id],
        )
        import_records["msilabels:msi-labels"] = msi_record
        chan = read_parquet(msi_paths[0])
        ghandi = read_parquet(msi_paths[1])

    # --- load tables ---------------------------------------------------------
    model = read_parquet(depmap_paths["model"])
    signatures = read_parquet(depmap_paths[signatures_dataset_id]) if needs_signatures else None
    hotspot = read_parquet(depmap_paths["hotspot-mutations"]) if is_hotspot else None
    matrices: dict[str, pd.DataFrame] = {}
    for arm_id, arm in study.arms.items():
        if arm.adapter in _DEPMAP_FAMILY_FILES:
            frame = read_parquet(depmap_paths["crispr-gene-effect"]).set_index("ModelID")
        else:
            assert drive_paths is not None  # needs_drive guarantees the import above
            frame = read_parquet(drive_paths[0]).set_index("CCLE_ID")
        matrices[arm_id] = frame

    # --- cross-release reference (LANTERN's OWN pinned processed artifact) ---
    cross_release_matrix: pd.DataFrame | None = None
    cross_release_reference: dict[str, Any] | None = None
    if study.cross_release is not None:
        reference_path = data_root / study.cross_release.reference_parquet
        if not reference_path.is_file():
            raise ReproductionError(
                f"cross-release reference parquet not found: {reference_path} "
                f"(expected the processed import of {study.cross_release.reference_release})"
            )
        reference_frame = read_parquet(reference_path)
        key_column = study.cross_release.key_column
        if key_column not in reference_frame.columns:
            raise ReproductionError(
                f"cross-release reference parquet {reference_path} has no {key_column!r} column"
            )
        cross_release_matrix = reference_frame.set_index(key_column)
        cross_release_reference = {
            "reference_release": study.cross_release.reference_release,
            "reference_parquet": study.cross_release.reference_parquet,
            "reference_sha256": sha256_file(reference_path),
            "note": study.cross_release.note,
        }

    # --- lineage mapping: validate against the ACTUAL metadata values --------
    observed_lineages = _observed_lineage_counts(model, study.lineage_mapping.source_column)
    missing_values = [
        value for value in study.lineage_mapping.values.values() if value not in observed_lineages
    ]
    if missing_values:
        raise ReproductionError(
            f"lineage_mapping values not present in {study.lineage_mapping.source_column}: "
            f"{missing_values}; observed values: {sorted(observed_lineages)}"
        )

    dataset_releases: dict[str, str | None] = {depmap_name: depmap.version()}
    used_adapters: list[DatasetAdapter] = [depmap]
    if needs_drive:
        dataset_releases["demeter2"] = demeter2.version()
        used_adapters.append(demeter2)
    if needs_msilabels:
        dataset_releases["msilabels"] = msilabels.version()
        used_adapters.append(msilabels)
    resolved_config: dict[str, Any] = dict(study_config_dict(study))
    resolved_config["resolved"] = {
        "seed": effective_seed,
        "seed_source": "study" if seed is None else "cli-override",
        "study_file": str(study_path),
        "study_sha256": sha256_file(study_path),
        "lineage_values_observed": observed_lineages,
        "dataset_releases": dataset_releases,
    }

    manager = RunManager(runs_root)
    run = manager.create_run(study.slug, resolved_config, effective_seed)
    setup_logging(log_level, json_log_path=run.logs_dir / "run.log.jsonl")
    try:
        run.write_metadata(status="running")
        for adapter in used_adapters:
            release = adapter.version()
            if release is not None:
                run.set_dataset_version(adapter.name, release)
        logger.info(
            "run %s started: study %s (seed=%d)", run.run_id, study.study_id, effective_seed
        )
        summary = _execute(
            run,
            study,
            study_path,
            effective_seed,
            chan=chan,
            ghandi=ghandi,
            hotspot=hotspot,
            model=model,
            signatures=signatures,
            matrices=matrices,
            sources=sources,
            import_records=import_records,
            depmap_name=depmap_name,
            cross_release_matrix=cross_release_matrix,
            cross_release_reference=cross_release_reference,
        )
        run.finalize("completed")
        logger.info("run %s completed", run.run_id)
        return summary
    except Exception:
        logger.exception("run %s failed", run.run_id)
        run.finalize("failed")
        raise
    finally:
        teardown_run_logging()


def _execute(
    run: Run,
    study: StudyConfig,
    study_path: Path,
    seed: int,
    *,
    chan: pd.DataFrame | None,
    ghandi: pd.DataFrame | None,
    hotspot: pd.DataFrame | None,
    model: pd.DataFrame,
    signatures: pd.DataFrame | None,
    matrices: dict[str, pd.DataFrame],
    sources: list[ProvenanceRecord],
    import_records: dict[str, ProvenanceRecord],
    depmap_name: str = "depmap",
    cross_release_matrix: pd.DataFrame | None = None,
    cross_release_reference: dict[str, Any] | None = None,
) -> ReproductionSummary:
    guardrails = study.guardrails
    instrument = study.label_instrument
    lineage_column = study.lineage_mapping.source_column
    positive_label, negative_label = instrument.group_labels
    # Reader-facing count keys are rewritten with slugs of the study's own
    # group labels (identity for study 0001, whose labels ARE MSI/MSS). When
    # the rewrite is not the identity, the machine artifacts that keep the
    # schema-stable *_msi/*_mss names (per-gene parquet columns, arm/cohort
    # payload fields) get an explicit key-to-label mapping note instead.
    pos_slug, neg_slug = _label_slug(positive_label), _label_slug(negative_label)
    internal_key_mapping: dict[str, str] | None = None
    if (pos_slug, neg_slug) != ("msi", "mss"):
        internal_key_mapping = {
            "msi": positive_label,
            "mss": negative_label,
            "note": (
                "Schema-stable machine keys and Parquet columns named with "
                "msi/mss tokens (n_msi, n_mss, frac_missing_msi, mean_mss, ...) "
                "are inherited from study 0001 and denote the positive "
                f"({positive_label}) and negative ({negative_label}) cohorts of "
                "THIS study respectively; they do not refer to microsatellite "
                "instability status, which plays no role in this analysis."
            ),
        }

    # --- Stage 1: labels + cohorts (full exclusion ledger) -------------------
    labels: LabelTable
    if isinstance(instrument, HotspotLabelInstrument):
        assert hotspot is not None  # run_reproduction imports it for this instrument
        labels = build_hotspot_label_table(hotspot, instrument)
        # Hotspot labels are keyed by ModelID — the score-matrix key itself.
        mapped = labels.frame.copy()
        mapped["model_id"] = mapped[instrument.key_column]
        mapping_steps: list[CohortStep] = []
    else:
        assert chan is not None and ghandi is not None
        labels = build_label_table(chan, instrument)
        mapped, mapping_steps = map_labels_to_model_ids(labels, ghandi, model)
    cohorts: dict[str, ArmCohort] = {}
    for arm_id, arm in study.arms.items():
        matrix = matrices[arm_id]
        matrix_line_ids = [str(value) for value in matrix.index]
        if arm.adapter in _DEPMAP_FAMILY_FILES:
            cohort = build_matrix_cohort(
                arm_id,
                mapped,
                key_column=instrument.key_column,
                line_id_column="model_id",
                matrix_line_ids=matrix_line_ids,
                model=model,
                lineage_column=lineage_column,
            )
            # Screened models without a usable label are counted per arm and
            # never folded into either cohort: EXCLUDED-MISSING for the
            # hotspot instrument, EXCLUDED-UNLABELED for a published label
            # table (newer releases shrink label coverage — e.g. post-2019
            # lines carry no 2019-supplement label — so the count is reported
            # prominently).
            if isinstance(instrument, HotspotLabelInstrument):
                missing_steps = [matrix_missing_label_step(arm_id, matrix_line_ids, labels)]
            else:
                mapped_ids = {str(value) for value in mapped["model_id"].dropna()}
                missing_steps = [matrix_unlabeled_models_step(arm_id, matrix_line_ids, mapped_ids)]
            cohort = ArmCohort(
                arm_id=arm_id,
                frame=cohort.frame,
                steps=mapping_steps + missing_steps + cohort.steps,
            )
        else:
            drive_frame = labels.frame.merge(
                mapped[[instrument.key_column, "model_id"]],
                on=instrument.key_column,
                how="left",
            )
            cohort = build_matrix_cohort(
                arm_id,
                drive_frame,
                key_column=instrument.key_column,
                line_id_column=instrument.key_column,
                matrix_line_ids=matrix_line_ids,
                model=model,
                lineage_column=lineage_column,
            )
            labeled_keys = {str(value) for value in labels.frame[instrument.key_column]}
            cohort = ArmCohort(
                arm_id=arm_id,
                frame=cohort.frame,
                steps=[
                    matrix_unlabeled_models_step(arm_id, matrix_line_ids, labeled_keys),
                    *cohort.steps,
                ],
            )
        cohorts[arm_id] = cohort
        logger.info(
            "%s cohort: %d %s vs %d %s",
            arm_id,
            cohort.n_msi,
            positive_label,
            cohort.n_mss,
            negative_label,
        )

    # --- Stage 2: per-arm genome-wide scans ----------------------------------
    scans: dict[str, ArmScan] = {}
    for arm_id in study.arms:
        scans[arm_id] = scan_arm(arm_id, matrices[arm_id], cohorts[arm_id], guardrails)
        logger.info(
            "%s scan: %d/%d genes tested, %d hits",
            arm_id,
            scans[arm_id].n_tested,
            scans[arm_id].n_genes,
            scans[arm_id].n_hits,
        )

    # --- Stage 3: per-line concordance (halts on same-version mismatch) ------
    # Only defined for the xlsx instrument (published per-line columns); a
    # study with no published per-line values declares the stage's absence.
    concordances: dict[tuple[str, str], ConcordanceResult] = {}
    if study.concordance:
        assert chan is not None and ghandi is not None  # config forbids hotspot here
        ghandi_map = ghandi.set_index(instrument.key_column)["depMapID"]
        ccle_map = model.dropna(subset=["CCLEName"]).set_index("CCLEName")["ModelID"]
        for check in study.concordance:
            matrix = matrices[check.arm]
            column = resolve_gene_column([str(c) for c in matrix.columns], check.gene)
            if column is None:
                raise StageError(
                    f"concordance gene {check.gene!r} absent from the {check.arm} matrix"
                )
            our_scores = matrix[column]
            frame = chan.copy()
            if study.arms[check.arm].adapter in _DEPMAP_FAMILY_FILES:
                primary = frame[instrument.key_column].map(ghandi_map)
                fallback = frame[instrument.key_column].map(ccle_map)
                frame["_line_key"] = primary.where(primary.notna(), fallback)
            else:
                frame["_line_key"] = frame[instrument.key_column]
            concordances[(check.arm, check.gene)] = per_line_concordance(
                check.arm,
                check.gene,
                our_scores,
                frame,
                key_column=instrument.key_column,
                line_key="_line_key",
                chan_column=check.chan_column,
                halt_below_pearson=check.halt_below_pearson,
            )

    # --- Stage 3b: cross-release concordance (internal robustness, no halt) --
    cross_release_results: dict[tuple[str, str], CrossReleaseResult] = {}
    if study.cross_release is not None:
        assert cross_release_matrix is not None  # run_reproduction loads it
        for gene in study.cross_release.genes:
            cross_release_results[(study.cross_release.arm, gene)] = cross_release_concordance(
                study.cross_release.arm,
                gene,
                matrices[study.cross_release.arm],
                cross_release_matrix,
                reference_release=study.cross_release.reference_release,
            )

    # --- Stage 4: falsification battery --------------------------------------
    falsification = study.falsification
    top_gene_check: dict[str, dict[str, Any]] = {}
    negative_controls: dict[str, list[dict[str, Any]]] = {}
    permutations: dict[str, dict[str, Any]] = {}
    restricted: dict[str, dict[str, Any]] = {}
    context_genes: dict[str, list[dict[str, Any]]] = {}
    for arm_id, scan in scans.items():
        primary_top = scan.results.loc[scan.results["rank_by_effect"] == 1, "gene"]
        q_top = scan.results.loc[scan.results["rank_by_q"] == 1, "gene"]
        observed_primary = str(primary_top.iloc[0]) if len(primary_top) else None
        observed_q = str(q_top.iloc[0]) if len(q_top) else None
        top_gene_check[arm_id] = {
            "expected": falsification.expected_top_gene,
            # With expect_rank1 false the paper makes no rank claim: the top
            # genes are REPORTED with no pass/fail (passed stays None).
            "rank1_expected": falsification.expect_rank1,
            "observed_primary_top": observed_primary,
            "observed_q_top": observed_q,
            "passed": (
                observed_primary is not None
                and observed_primary.split(" ", 1)[0] == falsification.expected_top_gene
                if falsification.expect_rank1
                else None
            ),
        }
        negative_controls[arm_id] = negative_control_check(scan, falsification.negative_controls)
        if falsification.context_genes:
            context_genes[arm_id] = context_gene_check(scan, falsification.context_genes)
        permutations[arm_id] = permutation_battery(
            scan,
            guardrails,
            n_iterations=falsification.permutations.n_iterations,
            seed=seed,
            lineage_preserving=falsification.permutations.lineage_preserving,
        )
        restricted[arm_id] = restricted_stage(
            scan,
            cohorts[arm_id],
            matrices[arm_id],
            falsification.restricted,
            study.lineage_mapping.values,
            guardrails,
        )

    cross_check_payload: dict[str, Any] | None = None
    if instrument.cross_check is not None and signatures is not None:
        depmap_arms = [a for a, cfg in study.arms.items() if cfg.adapter in _DEPMAP_FAMILY_FILES]
        if depmap_arms:
            cross_check_payload = msi_score_cross_check(
                cohorts[depmap_arms[0]], signatures, instrument.cross_check
            )

    anomaly_payload: list[dict[str, Any]] = []
    for anomaly in study.anomaly_checks:
        observed = anomaly_counts(labels, anomaly.chan_column)
        anomaly_payload.append(
            {
                "check_id": anomaly.check_id,
                "chan_column": anomaly.chan_column,
                "published_n_msi": anomaly.published_n_msi,
                "published_n_mss": anomaly.published_n_mss,
                "observed_n_msi": observed["n_msi"],
                "observed_n_mss": observed["n_mss"],
                "match": (
                    observed["n_msi"] == anomaly.published_n_msi
                    and observed["n_mss"] == anomaly.published_n_mss
                ),
                "note": anomaly.note,
            }
        )

    confounders = confounder_tables(scans, cohorts, covariate_note=study.covariate_note)

    # --- Stage 5: mechanical verdicts ----------------------------------------
    verdicts = evaluate_targets(
        study.verdict_targets,
        guardrails,
        scans=scans,
        concordances=concordances,
        restricted=restricted,
        cross_release=cross_release_results,
    )
    for verdict in verdicts:
        logger.info("verdict %s: %s", verdict.target_id, verdict.verdict)

    # --- Stage 6: artifacts (results, figures, report, provenance) -----------
    software = collect_software_versions(*_SOFTWARE_PACKAGES)
    highlight_symbols = sorted(
        {falsification.expected_top_gene}
        | set(falsification.negative_controls)
        | set(falsification.context_genes)
        | set(falsification.restricted.family.always_include)
    )
    arm_payload: dict[str, Any] = {}
    results_paths: dict[str, Path] = {}
    for arm_id, scan in scans.items():
        arm = study.arms[arm_id]
        results_path = run.results_dir / f"arm_{arm_id}_scan.parquet"
        parquet_metadata = {
            "lantern.study_id": study.study_id,
            "lantern.run_id": run.run_id,
            "lantern.arm": arm_id,
        }
        if internal_key_mapping is not None:
            parquet_metadata["lantern.key_naming"] = (
                "Columns with msi/mss name tokens are schema-stable keys: "
                f"msi = the positive cohort ({positive_label}), mss = the "
                f"negative cohort ({negative_label}); NOT microsatellite status."
            )
        write_parquet(scan.results, results_path, metadata=parquet_metadata)
        results_paths[arm_id] = results_path
        highlight = _resolve_symbols([str(c) for c in scan.results["gene"]], highlight_symbols)
        volcano_name = f"volcano_{arm_id}.png"
        plot_volcano(
            scan.results,
            run.figures_dir / volcano_name,
            significance_threshold=guardrails.hit_q_threshold,
            highlight_genes=highlight,
            title=(
                f"{arm.display_name}\n{positive_label} - {negative_label} mean difference vs BH q"
            ),
            x_label=f"Mean difference, {positive_label} - {negative_label} ({arm.score_units})",
        )
        claim_column = resolve_gene_column(
            [str(c) for c in matrices[arm_id].columns], falsification.expected_top_gene
        )
        cohort_frame = cohorts[arm_id].frame
        strip_name: str | None = None
        if claim_column is not None:
            strip_file = f"{falsification.expected_top_gene.lower()}_by_cohort_{arm_id}.png"
            aligned = matrices[arm_id].loc[list(cohort_frame["line_id"]), claim_column]
            plot_group_comparison(
                aligned[cohort_frame["is_msi"].to_numpy(dtype=bool)],
                aligned[~cohort_frame["is_msi"].to_numpy(dtype=bool)],
                run.figures_dir / strip_file,
                labels=(positive_label, negative_label),
                y_label=arm.score_units,
                title=f"{falsification.expected_top_gene} by cohort — {arm.display_name}",
            )
            strip_name = strip_file
        # else: claim gene absent from this arm; reported, not faked
        focus_symbols = [falsification.expected_top_gene]
        for symbol in (
            *falsification.restricted.family.always_include,
            *falsification.context_genes,
            *falsification.negative_controls,
        ):
            if symbol not in focus_symbols:
                focus_symbols.append(symbol)
        # Name the focus table for what the study ACTUALLY declared: a study
        # with no published negative control must not imply it has one.
        if falsification.negative_controls:
            focus_label = "Focus genes (claim gene, verified second hit, negative controls)"
        elif falsification.context_genes:
            focus_label = (
                "Focus genes (claim gene, plus context genes reported with NO "
                "published expectation)"
            )
        else:
            focus_label = "Focus genes (claim gene and pre-specified family)"
        # Caption the secondary (by-q) table for what the paper ACTUALLY did:
        # attributing a Q-ranking to a paper that never published one would be
        # inventing a published claim. Mechanical rule: an arm with a declared
        # published Q value keeps the comparability caption; an arm without one
        # states the absence.
        if arm.published_q_note is not None:
            top_by_q_label = (
                "Top genes by q (the paper ranked by Q value; reported for comparability):"
            )
        else:
            top_by_q_label = (
                "Top genes by q (secondary ranking; the paper publishes no "
                "ranking or Q value for this claim — reported for completeness):"
            )
        arm_payload[arm_id] = {
            "display_name": arm.display_name,
            "score_units": arm.score_units,
            "claim_gene": falsification.expected_top_gene,
            "n_msi": scan.n_msi,
            "n_mss": scan.n_mss,
            "n_genes": scan.n_genes,
            "n_tested": scan.n_tested,
            "n_hits": scan.n_hits,
            "top_by_primary": _top_rows(scan.results, "rank_by_effect", _TOP_N_REPORT),
            "top_by_q": _top_rows(scan.results, "rank_by_q", _TOP_N_REPORT),
            "focus_genes": _focus_gene_rows(scan, focus_symbols),
            "focus_genes_label": focus_label,
            "top_by_q_label": top_by_q_label,
            "results_file": f"results/{results_path.name}",
            "figures": {
                "volcano": f"figures/{volcano_name}",
                "strip": f"figures/{strip_name}" if strip_name is not None else None,
            },
            "published_q_note": arm.published_q_note,
        }

    concordance_payload: list[dict[str, Any]] = []
    for check in study.concordance:
        result = concordances[(check.arm, check.gene)]
        figure_name = f"concordance_{check.arm}_{check.gene.lower()}.png"
        annotation = (
            f"n={result.n}\npearson r={result.pearson:.4f}\nspearman rho={result.spearman:.4f}"
        )
        plot_concordance_scatter(
            pd.Series(result.ours),
            pd.Series(result.published),
            run.figures_dir / figure_name,
            x_label=f"LANTERN {check.arm} score ({study.arms[check.arm].score_units})",
            y_label=f"Published {check.chan_column} (Chan et al. 2019 Supp Table 1)",
            title=f"Per-line concordance — {check.arm}/{check.gene}",
            annotation=annotation,
        )
        concordance_payload.append(
            {
                **result.as_dict(),
                "halt_below_pearson": check.halt_below_pearson,
                "figure": f"figures/{figure_name}",
                # The entering population, stated so n is reconstructible: the
                # stage joins on the label INSTRUMENT (every row, including
                # excluded-label rows), not on the cohorts.
                "population": (
                    f"all label-instrument rows with a line id mapped into the "
                    f"{check.arm} matrix and a non-missing published "
                    f"{check.chan_column} value — a {positive_label}/{negative_label} "
                    f"cohort label is NOT required, so n may exceed (and is not "
                    f"derivable from) the labeled cohort tables"
                ),
            }
        )

    cross_release_payload: dict[str, Any] | None = None
    if study.cross_release is not None:
        assert cross_release_reference is not None  # run_reproduction builds it
        cross_release_rows: list[dict[str, Any]] = []
        # Axis label uses the short release name only; the full reference
        # string (with run id and anchor note) stays in the payload/report.
        reference_release_short = study.cross_release.reference_release.split(" (")[0]
        for gene in study.cross_release.genes:
            cross_result = cross_release_results[(study.cross_release.arm, gene)]
            figure_name = f"cross_release_{cross_result.arm_id}_{gene.lower()}.png"
            annotation = (
                f"n={cross_result.n}\npearson r={cross_result.pearson:.4f}\n"
                f"spearman rho={cross_result.spearman:.4f}"
            )
            plot_concordance_scatter(
                pd.Series(cross_result.ours),
                pd.Series(cross_result.reference),
                run.figures_dir / figure_name,
                x_label=(
                    f"LANTERN {cross_result.arm_id} score, this run "
                    f"({study.arms[cross_result.arm_id].score_units})"
                ),
                y_label=f"LANTERN score, {reference_release_short} (reference release)",
                title=f"Cross-release per-line concordance — {cross_result.arm_id}/{gene}",
                annotation=annotation,
            )
            cross_release_rows.append(
                {**cross_result.as_dict(), "figure": f"figures/{figure_name}"}
            )
        cross_release_payload = {**cross_release_reference, "results": cross_release_rows}

    negative_untested = list(study.negative_untested)
    for anomaly_row in anomaly_payload:
        outcome = "MATCH" if anomaly_row["match"] else "NO MATCH"
        negative_untested.append(
            f"Anomaly check {anomaly_row['check_id']}: observed "
            f"{anomaly_row['observed_n_msi']}/{anomaly_row['observed_n_mss']} (MSI/MSS) "
            f"vs published "
            f"{anomaly_row['published_n_msi']}/{anomaly_row['published_n_mss']} — {outcome}."
        )
    for arm_id, controls in negative_controls.items():
        for row in controls:
            # UNTESTABLE outcomes carry their reason (e.g. sparse full-matrix
            # coverage) so the negative-evidence list says WHY, not just that.
            untested_detail = (
                f" — {row['detail']}" if row["status"] == "UNTESTABLE" and row.get("detail") else ""
            )
            negative_untested.append(
                f"Battery outcome — {arm_id}/{row['gene']}: {row['status']}{untested_detail}."
            )
    for arm_id, rows in context_genes.items():
        for row in rows:
            negative_untested.append(
                f"Context gene (reported factually, no published expectation) — "
                f"{arm_id}/{row['gene']}: {row['status']}."
            )

    if isinstance(instrument, HotspotLabelInstrument):
        label_instrument_payload: dict[str, Any] = {
            "type": instrument.instrument_type,
            "name": instrument.name,
            "cohort_rule": instrument.cohort_rule,
            "declaration": instrument.declaration,
            "gene_column": instrument.gene_column,
            "hotspot_definition": instrument.hotspot_definition,
            "label_counts": labels.label_counts,
            "cross_check_instrument": (
                instrument.cross_check.instrument if instrument.cross_check else None
            ),
        }
    else:
        label_instrument_payload = {
            "type": instrument.instrument_type,
            "name": instrument.name,
            "substitution": instrument.substitution,
            "excluded_values": list(instrument.excluded_values),
            "upstream_validation": instrument.upstream_validation,
            "label_counts": labels.label_counts,
            "cross_check_instrument": (
                instrument.cross_check.instrument if instrument.cross_check else None
            ),
        }
    # The ACTUAL invocation, verbatim from the run's recorded metadata argv —
    # never a synthesized "equivalent" command. The seed and study file render
    # on their own report lines, so the command line stays a faithful record.
    run_metadata = json.loads(run.metadata_path.read_text(encoding="utf-8"))
    command = shlex.join(str(part) for part in run_metadata["argv"])
    payload: dict[str, Any] = {
        "schema_version": _SCHEMA_VERSION,
        "study_id": study.study_id,
        "title": study.title,
        "run_id": run.run_id,
        "seed": seed,
        "group_labels": {"positive": positive_label, "negative": negative_label},
        # Present only for studies declaring an ADR-0008 data track (e.g. an
        # UNPINNED cross-check); the banner renders near the top of the report.
        **(
            {"data_track": study.data_track.model_dump(mode="json")}
            if study.data_track is not None
            else {}
        ),
        # Present only when the group labels are not literally MSI/MSS: maps
        # the schema-stable msi/mss machine keys to this study's labels.
        **(
            {"internal_key_mapping": internal_key_mapping}
            if internal_key_mapping is not None
            else {}
        ),
        "claim": {
            "verbatim": study.claim.verbatim,
            "citation": study.citations[study.claim.citation_key].model_dump(mode="json"),
            "figure": study.claim.figure,
            "published_cohorts": {
                arm: cohort.model_dump(mode="json")
                for arm, cohort in study.claim.published_cohorts.items()
            },
        },
        "citations": {
            key: citation.model_dump(mode="json") for key, citation in study.citations.items()
        },
        "declared_deltas": [delta.model_dump(mode="json") for delta in study.declared_deltas],
        "label_instrument": label_instrument_payload,
        "label_steps": _relabel_step_dicts(
            [step.as_dict() for step in labels.steps], pos_slug, neg_slug
        ),
        "cohorts": {
            arm_id: {
                "display_name": study.arms[arm_id].display_name,
                "steps": _relabel_step_dicts(
                    [step.as_dict() for step in cohort.steps], pos_slug, neg_slug
                ),
                "n_msi": cohort.n_msi,
                "n_mss": cohort.n_mss,
                "published": (
                    study.claim.published_cohorts[arm_id].model_dump(mode="json")
                    if arm_id in study.claim.published_cohorts
                    else None
                ),
                # Per-arm attribution of the observed-vs-published cohort
                # difference (e.g. crispr: data-version delta; drive:
                # matrix-level vs per-gene counts — Arm B has NO data delta).
                "published_note": _format_published_cohort_note(
                    study.arms[arm_id].published_cohort_note,
                    arm_id=arm_id,
                    cohort=cohort,
                    published=study.claim.published_cohorts.get(arm_id),
                    claim_gene=falsification.expected_top_gene,
                    scan=scans[arm_id],
                ),
            }
            for arm_id, cohort in cohorts.items()
        },
        "arms": arm_payload,
        "concordance": concordance_payload,
        # Present only for studies with a cross-release stage: per-line
        # agreement against LANTERN's OWN pinned processed import (internal
        # robustness metric, no halt gate).
        **({"cross_release": cross_release_payload} if cross_release_payload is not None else {}),
        "battery": {
            "expected_top_gene": falsification.expected_top_gene,
            "rank1_expected": falsification.expect_rank1,
            "top_gene_check": top_gene_check,
            "negative_controls": negative_controls,
            "context_genes": (
                {"note": falsification.context_note, "per_arm": context_genes}
                if falsification.context_genes
                else None
            ),
            "permutations": permutations,
            "msi_score_cross_check": cross_check_payload,
            "restricted": restricted,
            "anomaly_checks": anomaly_payload,
        },
        "confounders": confounders,
        # Verdict observed dicts are reader-facing (rendered verbatim in the
        # comparison table), so their count keys get the same label rewrite.
        "verdicts": [
            {
                **verdict.as_dict(),
                "observed": {
                    _relabel_counts_key(str(key), pos_slug, neg_slug): value
                    for key, value in verdict.observed.items()
                },
            }
            for verdict in verdicts
        ],
        "limitations": list(study.limitations),
        "negative_untested": negative_untested,
        "reproduction": {
            "command": command,
            "run_id": run.run_id,
            "seed": seed,
            "study_file": str(study_path),
            "study_sha256": sha256_file(study_path),
            "software": software,
        },
    }
    payload = _jsonable(payload)
    json_path = run.results_dir / "reproduction.json"
    json_path.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    render_reproduction_report(payload, run.report_path)

    # --- Stage 7: provenance chain -------------------------------------------
    chain = ProvenanceChain()
    for record in sources:
        chain.append(record)
    for record in import_records.values():
        chain.append(record)
    analysis_ids: dict[str, str] = {}
    result_ids: list[str] = []
    label_import_key = (
        f"{depmap_name}:hotspot-mutations"
        if isinstance(instrument, HotspotLabelInstrument)
        else "msilabels:msi-labels"
    )
    signatures_import_key = f"{depmap_name}:{_DEPMAP_SIGNATURES_DATASET[depmap_name]}"
    for arm_id, arm in study.arms.items():
        inputs = [import_records[label_import_key].id, import_records[f"{depmap_name}:model"].id]
        if arm.adapter in _DEPMAP_FAMILY_FILES:
            inputs.append(import_records[f"{depmap_name}:crispr-gene-effect"].id)
        else:
            inputs.append(import_records["demeter2:d2-drive"].id)
        if arm.adapter in _DEPMAP_FAMILY_FILES and signatures_import_key in import_records:
            inputs.append(import_records[signatures_import_key].id)
        scan = scans[arm_id]
        analysis = ProvenanceRecord(
            kind="analysis",
            name=f"{study.study_id}-{arm_id}-welch-bh-scan",
            description=(
                f"Per-gene Welch two-sided t-test (MSI vs MSS) with BH across the "
                f"full tested family for the {arm_id} arm; frozen pre-registered "
                f"guardrails applied."
            ),
            input_ids=inputs,
            parameters={
                "arm": arm_id,
                "n_msi": scan.n_msi,
                "n_mss": scan.n_mss,
                "n_genes": scan.n_genes,
                "n_tested": scan.n_tested,
                "n_hits": scan.n_hits,
                "guardrails": study.guardrails.model_dump(mode="json"),
                "seed": seed,
            },
            software=software,
        )
        chain.append(analysis)
        analysis_ids[arm_id] = analysis.id
        result_record = ProvenanceRecord(
            kind="result",
            name=f"{study.study_id}-{arm_id}-scan-results",
            description=f"Full per-gene results table for the {arm_id} arm.",
            checksum_sha256=sha256_file(results_paths[arm_id]),
            input_ids=[analysis.id],
            parameters={"results_file": results_paths[arm_id].name},
            software=software,
        )
        chain.append(result_record)
        result_ids.append(result_record.id)
    battery_record = ProvenanceRecord(
        kind="analysis",
        name=f"{study.study_id}-falsification-battery",
        description=(
            "Falsification battery: expected ranks, negative controls, seeded "
            "label permutations (naive + lineage-preserving), cross-check "
            "instrument sensitivity, lineage-restricted pre-specified family, "
            "anomaly checks."
        ),
        input_ids=list(analysis_ids.values()),
        parameters={
            "seed": seed,
            "n_permutations": falsification.permutations.n_iterations,
            "lineage_preserving": falsification.permutations.lineage_preserving,
            "negative_controls": list(falsification.negative_controls),
        },
        software=software,
    )
    chain.append(battery_record)
    cross_release_analysis_id: str | None = None
    if study.cross_release is not None and cross_release_payload is not None:
        cross_release_record = ProvenanceRecord(
            kind="analysis",
            name=f"{study.study_id}-cross-release-concordance",
            description=(
                "Cross-release per-line concordance of gene scores against "
                "LANTERN's own processed import of "
                f"{study.cross_release.reference_release} (internal robustness "
                "metric; no halt gate)."
            ),
            input_ids=[analysis_ids[study.cross_release.arm]],
            parameters={
                "reference_release": cross_release_payload["reference_release"],
                "reference_parquet": cross_release_payload["reference_parquet"],
                "reference_sha256": cross_release_payload["reference_sha256"],
                "results": {
                    str(row["gene"]): {"n": row["n"], "pearson": row["pearson"]}
                    for row in cross_release_payload["results"]
                },
            },
            software=software,
        )
        chain.append(cross_release_record)
        cross_release_analysis_id = cross_release_record.id
    final_record = ProvenanceRecord(
        kind="result",
        name=f"{study.study_id}-reproduction-report",
        description=(
            "Structured reproduction result (reproduction.json) with mechanical "
            "per-claim verdicts; report.md renders the same payload."
        ),
        checksum_sha256=sha256_file(json_path),
        input_ids=[
            *result_ids,
            battery_record.id,
            *([cross_release_analysis_id] if cross_release_analysis_id is not None else []),
        ],
        parameters={
            "verdicts": {v.target_id: v.verdict for v in verdicts},
            "schema_version": _SCHEMA_VERSION,
        },
        software=software,
    )
    chain.append(final_record)
    run.save_provenance(chain)

    return ReproductionSummary(
        run_id=run.run_id,
        run_root=run.root,
        study_id=study.study_id,
        seed=seed,
        verdicts=verdicts,
        report_path=run.report_path,
        json_path=json_path,
        arm_cohorts={arm_id: (c.n_msi, c.n_mss) for arm_id, c in cohorts.items()},
        group_labels=(positive_label, negative_label),
    )
