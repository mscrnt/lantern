"""End-to-end Discovery Mode pipeline: study YAML -> immutable run -> cards.

Wires the pinned dataset adapters (importing to Parquet only when the processed
artifact is missing), builds cohorts with study 0001's full exclusion ledger,
runs the lineage-adjusted moderated scan alongside the naive unadjusted scan on
one frozen gene family per arm, calibrates both against seeded permutation
nulls, scans PRISM AUC for biomarker-selective drug sensitivity, maps candidate
genes to PRISM compounds by exact target annotation, and assembles hypothesis
cards showing every evidence layer present AND absent.

The output is a candidate list. It is never a verdict, never a finding, and
never a treatment claim — see :mod:`lantern.discover.cards`.
"""

from __future__ import annotations

import json
import math
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from lantern.datasets.demeter2 import Demeter2Adapter
from lantern.datasets.depmap import DepMapAdapter
from lantern.datasets.msilabels import MsiLabelsAdapter
from lantern.datasets.prism import PrismAdapter
from lantern.discover.cards import (
    ADAPTER_LAYER,
    COUNTED_LAYERS,
    LAYER_CRISPR,
    LAYER_DRUG,
    LAYER_LINEAGE,
    EvidenceLayerResult,
    HypothesisCard,
    LayerStatus,
    build_card,
    rank_cards,
)
from lantern.discover.config import (
    DiscoveryConfig,
    discovery_config_dict,
    load_discovery_study,
)
from lantern.discover.stages import (
    SUPPORT_NOT_MEASURED,
    SUPPORT_SUPPORTED,
    ArmDiscoveryScan,
    build_prism_auc_matrix,
    evaluate_regression_gate,
    map_compound_targets,
    moderated_naive_delta,
    permutation_calibration,
    scan_arm_moderated,
    select_candidates,
)
from lantern.logging_setup import get_logger, setup_logging, teardown_run_logging
from lantern.provenance import (
    ProvenanceChain,
    ProvenanceRecord,
    collect_software_versions,
    sha256_file,
)
from lantern.reports import render_discovery_report
from lantern.reproduce.cohort import (
    ArmCohort,
    build_label_table,
    build_matrix_cohort,
    map_labels_to_model_ids,
    matrix_unlabeled_models_step,
)
from lantern.reproduce.config import LabelInstrument
from lantern.reproduce.pipeline import ensure_imported
from lantern.runs import Run, RunManager
from lantern.storage import read_parquet, write_parquet

if TYPE_CHECKING:
    from lantern.reproduce.cohort import LabelTable

_SCHEMA_VERSION = 1
_SOFTWARE_PACKAGES = ("numpy", "pandas", "scipy", "pyarrow", "inmoose", "openpyxl")
_PRISM_ARM_ID = "prism"
_TOP_ROWS_REPORT = 20
_GIT_TIMEOUT_SECONDS = 10
#: How often the permutation calibration logs progress, in iterations.
_CALIBRATION_LOG_EVERY = 50

#: The mandatory banner. Rendered at the top of every Discovery Mode surface.
DISCOVERY_BANNER = "DISCOVERY MODE — COMPUTATIONALLY SUPPORTED CANDIDATES, NOT VALIDATED FINDINGS"

_DEPMAP_FILES = {"crispr-gene-effect": "crispr_gene_effect.parquet", "model": "model.parquet"}
_DEMETER2_FILE = "drive_gene_dep_scores.parquet"
_MSILABELS_FILES = ("chan2019_supp_t1.parquet", "ghandi2019_msi_calls.parquet")
_PRISM_FILES = (
    "dose_response.parquet",
    "dose_response_full.parquet",
    "treatment_info.parquet",
    "cell_line_info.parquet",
    "pooling_info.parquet",
    "confounders.parquet",
)

logger = get_logger("discover.pipeline")


class DiscoveryError(RuntimeError):
    """The discovery pipeline could not run to completion."""


@dataclass(frozen=True)
class DiscoverySummary:
    """Outcome of one discovery run: identifiers, candidate counts, and paths."""

    run_id: str
    run_root: Path
    study_id: str
    seed: int
    cards: list[HypothesisCard]
    report_path: Path
    json_path: Path
    arm_cohorts: dict[str, tuple[int, int]]
    group_labels: tuple[str, str]

    @property
    def n_candidates(self) -> int:
        """Number of hypothesis cards produced."""
        return len(self.cards)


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


def _git(repo_root: Path, *args: str) -> str | None:
    """Run a read-only git command in ``repo_root``; ``None`` on any failure."""
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):  # pragma: no cover - environment dependent
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def _pre_registration(study_path: Path) -> dict[str, Any]:
    """Record HOW the frozen study contract was stored when the run consumed it.

    The study YAML is the pre-registration: guardrails, effect floors, candidate
    criteria and the novelty baseline are fixed in it before execution. Its
    sha256 proves the run and the file agree, but only version control proves
    the file existed in that form BEFORE the run — so the tracking state is
    recorded here as data, on every run, rather than asserted in prose.
    """
    repo_root = Path(__file__).resolve().parents[3]
    tracked = _git(repo_root, "ls-files", "--error-unmatch", str(study_path)) is not None
    last_commit = _git(repo_root, "log", "-1", "--format=%H", "--", str(study_path)) or None
    dirty = bool(_git(repo_root, "status", "--porcelain", "--", str(study_path)))
    if not tracked or not last_commit:
        status = "UNCOMMITTED"
        declaration = (
            "PRE-REGISTRATION UNVERIFIABLE FROM VERSION CONTROL: this study "
            "contract was NOT committed when the run consumed it, so the only "
            "freezing evidence is the sha256 recorded by the run itself. That "
            "proves the run used this exact file; it does not prove the file "
            "predates the results. Commit the study YAML before citing this run."
        )
    elif dirty:
        status = "COMMITTED-MODIFIED"
        declaration = (
            "PRE-REGISTRATION PARTIALLY VERIFIABLE: the study contract is "
            f"tracked (last commit {last_commit}) but had uncommitted local "
            "modifications when the run consumed it, so the executed contract "
            "is not the committed one."
        )
    else:
        status = "COMMITTED-CLEAN"
        declaration = (
            "PRE-REGISTRATION VERIFIABLE: the study contract was committed and "
            f"unmodified when the run consumed it (commit {last_commit})."
        )
    return {
        "study_file": str(study_path),
        "study_sha256": sha256_file(study_path),
        "tracked_in_git": tracked,
        "study_commit": last_commit,
        "uncommitted_changes": dirty,
        "repo_head": _git(repo_root, "rev-parse", "HEAD"),
        "status": status,
        "declaration": declaration,
        "run_id_sequence_note": (
            "Run ids carry a per-CALENDAR-DAY sequence shared by every study, "
            "not a per-study counter, so gaps in a study's numbering are other "
            "studies' runs (or discarded run directories), never missing runs "
            "of this study."
        ),
    }


def _label_instrument(study: DiscoveryConfig) -> LabelInstrument:
    """Adapt the discovery biomarker block to the reproduction cohort machinery.

    INTERNAL ADAPTER OBJECT ONLY — it exists so Discovery Mode reuses study
    0001's audited label/cohort ledger instead of growing a second one, and it
    is never a report surface. The report renders the study's own biomarker
    block, including its substitution declaration.
    """
    biomarker = study.biomarker
    return LabelInstrument(
        name=biomarker.instrument_name,
        substitution="none",
        key_column=biomarker.key_column,
        label_column=biomarker.label_column,
        msi_value=biomarker.positive_value,
        mss_value=biomarker.negative_value,
        excluded_values=list(biomarker.excluded_values),
        upstream_validation=biomarker.substitution_declaration,
        cross_check=None,
    )


def _observed_lineage_counts(model: pd.DataFrame, column: str) -> dict[str, int]:
    if column not in model.columns:
        raise DiscoveryError(
            f"scan.lineage_column {column!r} is not a column of the model metadata table"
        )
    counts = model[column].value_counts(dropna=True)
    return {str(value): int(count) for value, count in counts.items()}


def _cohort_for_matrix(
    arm_id: str,
    mapped: pd.DataFrame,
    labels: LabelTable,
    matrix: pd.DataFrame,
    *,
    key_column: str,
    line_id_column: str,
    model: pd.DataFrame,
    lineage_column: str,
) -> ArmCohort:
    """Intersect labelled lines with one score matrix, keeping the full ledger."""
    matrix_line_ids = [str(value) for value in matrix.index]
    cohort = build_matrix_cohort(
        arm_id,
        mapped,
        key_column=key_column,
        line_id_column=line_id_column,
        matrix_line_ids=matrix_line_ids,
        model=model,
        lineage_column=lineage_column,
    )
    labelled = (
        {str(value) for value in mapped["model_id"].dropna()}
        if line_id_column == "model_id"
        else {str(value) for value in labels.frame[key_column]}
    )
    return ArmCohort(
        arm_id=arm_id,
        frame=cohort.frame,
        steps=[matrix_unlabeled_models_step(arm_id, matrix_line_ids, labelled), *cohort.steps],
    )


def _parquet_safe(frame: pd.DataFrame) -> pd.DataFrame:
    """Copy of ``frame`` with list-valued annotation columns stringified."""
    out = frame.copy()
    for column in ("targets", "all_names"):
        if column in out.columns:  # pragma: no cover - defensive
            out[column] = out[column].astype(str)
    return out


def _checkpoint_scan(run: Run, scan: ArmDiscoveryScan) -> None:
    """Persist one arm's scan tables to ``intermediate/`` as soon as they exist.

    CLAUDE.md requires each stage to save intermediate results so a failure in a
    later stage (the permutation calibration is hours long) does not discard the
    work already done. These are checkpoints, not deliverables: the reportable
    copies are written to ``results/`` at the end of the run.
    """
    write_parquet(
        _parquet_safe(scan.results), run.intermediate_dir / f"arm_{scan.arm_id}_moderated.parquet"
    )
    write_parquet(
        _parquet_safe(scan.naive.results),
        run.intermediate_dir / f"arm_{scan.arm_id}_naive_full.parquet",
    )


def _scan_rows(scan: ArmDiscoveryScan, n: int) -> list[dict[str, Any]]:
    """Top rows of one arm's moderated scan by absolute effect among hits."""
    hits = scan.results.loc[scan.results["moderated_hit"].to_numpy(dtype=bool)]
    ordered = hits.reindex(
        hits["coefficient"].abs().sort_values(ascending=False, kind="mergesort").index
    )
    return [{str(k): v for k, v in row.items()} for row in ordered.head(n).to_dict("records")]


def _drug_layer(
    symbol: str,
    compounds: list[dict[str, Any]],
    prism_scan: ArmDiscoveryScan | None,
    direction: str,
) -> tuple[EvidenceLayerResult, dict[str, Any] | None]:
    """Evidence layer and score block for the PRISM drug-sensitivity link.

    PRESENT requires BOTH an exact target annotation AND selective activity in
    the biomarker-positive cohort under the frozen PRISM criteria. Compounds
    that are annotated but not selective make the layer ABSENT with that reason
    recorded — first-class negative evidence, never a silent omission. No
    compound annotation at all makes the layer NOT-MEASURED.
    """
    if prism_scan is None:
        return (
            EvidenceLayerResult(
                layer=LAYER_DRUG,
                status="NOT-MEASURED",
                detail="the PRISM drug-sensitivity stage is disabled for this study",
            ),
            None,
        )
    if not compounds:
        return (
            EvidenceLayerResult(
                layer=LAYER_DRUG,
                status="NOT-MEASURED",
                detail=(
                    f"no compound in the pinned PRISM library annotates {symbol} as a "
                    "target under the frozen exact-symbol mapping rule — the library "
                    "never tested this gene's pharmacology, which is an absent layer, "
                    "not a negative result"
                ),
            ),
            None,
        )
    enriched: list[dict[str, Any]] = []
    selective: list[dict[str, Any]] = []
    for compound in compounds:
        row = prism_scan.row(compound["compound_id"])
        entry = dict(compound)
        if row is None or not bool(row["tested"]):
            entry["sensitivity"] = None
            entry["status"] = "NOT-MEASURED"
            entry["detail"] = "compound absent from the PRISM tested family (coverage guardrails)"
        else:
            coefficient = float(row["coefficient"])
            is_hit = bool(row["moderated_hit"]) and (
                coefficient < 0.0 if direction == "negative" else coefficient > 0.0
            )
            entry["sensitivity"] = {
                "auc_coefficient": coefficient,
                "ci_low": float(row["ci_low"]),
                "ci_high": float(row["ci_high"]),
                "p_value": float(row["p_value"]),
                "q_bh": float(row["q_bh"]),
                "q_by": float(row["q_by"]),
                "n_positive": int(row["n_biomarker"]),
                "n_negative": int(row["n_reference"]),
            }
            entry["status"] = "SELECTIVE" if is_hit else "NOT-SELECTIVE"
            entry["detail"] = (
                "meets the frozen PRISM q threshold and AUC effect floor in the "
                "biomarker-positive direction"
                if is_hit
                else "tested but does not meet the frozen PRISM q threshold and AUC floor"
            )
            if is_hit:
                selective.append(entry)
        enriched.append(entry)
    score = {
        "endpoint": "auc",
        "endpoint_note": (
            "AUC on DMSO-normalized viability: lower AUC in the "
            "biomarker-positive cohort means greater in vitro sensitivity. This "
            "is a cell-line viability measurement, not evidence of clinical "
            "activity."
        ),
        "n_compounds_annotated": len(enriched),
        "n_compounds_selective": len(selective),
        "compounds": enriched,
    }
    if selective:
        names = ", ".join(sorted({str(entry["name"]) for entry in selective}))
        return (
            EvidenceLayerResult(
                layer=LAYER_DRUG,
                status="PRESENT",
                detail=(
                    f"{len(selective)} of {len(enriched)} PRISM compound(s) annotated "
                    f"against {symbol} are selectively active in the biomarker-positive "
                    f"cohort under the frozen criteria: {names}"
                ),
            ),
            score,
        )
    return (
        EvidenceLayerResult(
            layer=LAYER_DRUG,
            status="ABSENT",
            detail=(
                f"{len(enriched)} PRISM compound(s) annotate {symbol} as a target but "
                "NONE is selectively active in the biomarker-positive cohort under the "
                "frozen criteria — measured and negative, reported as such"
            ),
        ),
        score,
    )


def run_discovery(
    study_path: Path,
    *,
    data_root: Path,
    runs_root: Path,
    seed: int | None = None,
    log_level: str = "INFO",
) -> DiscoverySummary:
    """Execute a Discovery Mode study end-to-end under a new managed run.

    ``seed`` overrides the study's pre-registered seed (recorded as an override
    in the frozen config). Guardrails, effect floors, candidate criteria and the
    novelty baseline come from the study YAML and are never modified here.
    """
    study = load_discovery_study(study_path)
    effective_seed = study.seed if seed is None else seed

    depmap = DepMapAdapter(data_root)
    demeter2 = Demeter2Adapter(data_root)
    msilabels = MsiLabelsAdapter(data_root)
    prism = PrismAdapter(data_root, screen_ids=tuple(study.prism.screen_ids))

    needs_drive = any(arm.adapter == "demeter2" for arm in study.arms.values())
    for arm_id, arm in study.arms.items():
        if arm.adapter not in ADAPTER_LAYER:
            raise DiscoveryError(
                f"arm {arm_id!r} uses unsupported adapter {arm.adapter!r} "
                f"(supported: {sorted(ADAPTER_LAYER)})"
            )

    sources: list[ProvenanceRecord] = []
    import_records: dict[str, ProvenanceRecord] = {}

    depmap_source = depmap.provenance()
    sources.append(depmap_source)
    depmap_paths: dict[str, Path] = {}
    for dataset_id, filename in _DEPMAP_FILES.items():
        paths, record = ensure_imported(depmap, dataset_id, [filename], [depmap_source.id])
        depmap_paths[dataset_id] = paths[0]
        import_records[f"depmap:{dataset_id}"] = record

    drive_path: Path | None = None
    if needs_drive:
        demeter2_source = demeter2.provenance()
        sources.append(demeter2_source)
        paths, record = ensure_imported(
            demeter2, "d2-drive", [_DEMETER2_FILE], [demeter2_source.id]
        )
        drive_path = paths[0]
        import_records["demeter2:d2-drive"] = record

    chan_source, ghandi_source = msilabels.source_records()
    sources.extend([chan_source, ghandi_source])
    msi_paths, msi_record = ensure_imported(
        msilabels, "msi-labels", list(_MSILABELS_FILES), [chan_source.id, ghandi_source.id]
    )
    import_records["msilabels:msi-labels"] = msi_record

    prism_paths: list[Path] = []
    if study.prism.enabled:
        prism_secondary, prism_confounders = prism.source_records()
        sources.extend([prism_secondary, prism_confounders])
        prism_paths, prism_record = ensure_imported(
            prism,
            study.prism.dataset_id,
            list(_PRISM_FILES),
            [prism_secondary.id, prism_confounders.id],
        )
        import_records["prism:secondary-screen"] = prism_record

    model = read_parquet(depmap_paths["model"])
    ghandi = read_parquet(msi_paths[1])
    matrices: dict[str, pd.DataFrame] = {}
    for arm_id, arm in study.arms.items():
        if arm.adapter == "depmap":
            matrices[arm_id] = read_parquet(depmap_paths["crispr-gene-effect"]).set_index("ModelID")
        else:
            if drive_path is None:  # pragma: no cover - guarded by needs_drive
                raise DiscoveryError(f"arm {arm_id!r} needs the DEMETER2 import")
            matrices[arm_id] = read_parquet(drive_path).set_index("CCLE_ID")

    observed_lineages = _observed_lineage_counts(model, study.scan.lineage_column)

    dataset_releases: dict[str, str | None] = {
        "depmap": depmap.version(),
        "msilabels": msilabels.version(),
    }
    used_adapters = [depmap, msilabels]
    if needs_drive:
        dataset_releases["demeter2"] = demeter2.version()
        used_adapters.append(demeter2)
    if study.prism.enabled:
        dataset_releases["prism"] = prism.version()
        used_adapters.append(prism)

    resolved_config: dict[str, Any] = dict(discovery_config_dict(study))
    resolved_config["resolved"] = {
        "mode": "discovery",
        "banner": DISCOVERY_BANNER,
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
            "discovery run %s started: study %s (seed=%d)",
            run.run_id,
            study.study_id,
            effective_seed,
        )
        summary = _execute(
            run,
            study,
            study_path,
            effective_seed,
            ghandi=ghandi,
            model=model,
            matrices=matrices,
            prism_paths=prism_paths,
            sources=sources,
            import_records=import_records,
        )
        run.finalize("completed")
        logger.info("discovery run %s completed", run.run_id)
        return summary
    except Exception:
        logger.exception("discovery run %s failed", run.run_id)
        run.finalize("failed")
        raise
    finally:
        teardown_run_logging()


def _execute(
    run: Run,
    study: DiscoveryConfig,
    study_path: Path,
    seed: int,
    *,
    ghandi: pd.DataFrame,
    model: pd.DataFrame,
    matrices: dict[str, pd.DataFrame],
    prism_paths: list[Path],
    sources: list[ProvenanceRecord],
    import_records: dict[str, ProvenanceRecord],
) -> DiscoverySummary:
    biomarker = study.biomarker
    positive_label, negative_label = biomarker.group_labels
    instrument = _label_instrument(study)
    dependency_rails = study.guardrails.dependency
    criteria = study.candidate_criteria

    # --- Stage 1: labels + cohorts (study 0001's ledger, reused verbatim) ----
    labels = build_label_table(ghandi, instrument)
    mapped, mapping_steps = map_labels_to_model_ids(labels, ghandi, model)
    cohorts: dict[str, ArmCohort] = {}
    for arm_id, arm in study.arms.items():
        line_id_column = "model_id" if arm.adapter == "depmap" else instrument.key_column
        cohort = _cohort_for_matrix(
            arm_id,
            mapped,
            labels,
            matrices[arm_id],
            key_column=instrument.key_column,
            line_id_column=line_id_column,
            model=model,
            lineage_column=study.scan.lineage_column,
        )
        cohorts[arm_id] = ArmCohort(
            arm_id=arm_id, frame=cohort.frame, steps=mapping_steps + cohort.steps
        )
        logger.info(
            "%s cohort: %d %s vs %d %s",
            arm_id,
            cohort.n_msi,
            positive_label,
            cohort.n_mss,
            negative_label,
        )

    # --- Stage 2: per-arm moderated + naive scans on one frozen family -------
    scans: dict[str, ArmDiscoveryScan] = {}
    for arm_id, arm in study.arms.items():
        scans[arm_id] = scan_arm_moderated(
            arm_id,
            matrices[arm_id],
            cohorts[arm_id],
            dependency_rails,
            study.scan,
            display_name=arm.display_name,
            score_units=arm.score_units,
            role=arm.role,
            layer=ADAPTER_LAYER[arm.adapter],
            ranking_note=study.ranking.keys,
        )
        _checkpoint_scan(run, scans[arm_id])
        logger.info(
            "%s scan: family %d, moderated tested %d (BH denominator), excluded %d %s, "
            "re-levelled %d, moderated hits %d, naive hits %d",
            arm_id,
            len(scans[arm_id].family),
            scans[arm_id].n_moderated_tested,
            scans[arm_id].n_moderated_excluded,
            scans[arm_id].moderated_exclusion_counts,
            scans[arm_id].n_relevelled,
            scans[arm_id].n_moderated_hits,
            scans[arm_id].n_naive_hits,
        )

    deltas = {arm_id: moderated_naive_delta(scan) for arm_id, scan in scans.items()}

    # --- Stage 2b: the pre-candidate regression gate (dossier §2.1) ----------
    gate = evaluate_regression_gate(study.regression_gate, scans)
    logger.info(
        "regression gate %s: %s must rank <= %d in %s",
        "PASSED" if gate["passed"] else "FAILED",
        gate["gene"],
        gate["max_rank"],
        gate["arms_required"],
    )
    if not gate["passed"] and study.regression_gate.halt_on_failure:
        raise DiscoveryError(
            f"regression gate FAILED and halt_on_failure is set: {gate['gene']} is no "
            f"longer the top biomarker dependency under the lineage-adjusted model "
            f"({ {arm: entry['detail'] for arm, entry in gate['per_arm'].items()} }). "
            "No candidate is reported behind a broken anchor."
        )

    # --- Stage 3: PRISM drug-sensitivity scan + target mapping ---------------
    prism_scan: ArmDiscoveryScan | None = None
    prism_payload: dict[str, Any] | None = None
    compound_meta = pd.DataFrame()
    if study.prism.enabled:
        if not prism_paths:  # pragma: no cover - guarded by the import stage
            raise DiscoveryError("PRISM is enabled but no processed PRISM artifact was imported")
        dose_response = read_parquet(prism_paths[0])
        auc_matrix, compound_meta, prism_ledger = build_prism_auc_matrix(dose_response, study.prism)
        prism_cohort = _cohort_for_matrix(
            _PRISM_ARM_ID,
            mapped,
            labels,
            auc_matrix,
            key_column=instrument.key_column,
            line_id_column="model_id",
            model=model,
            lineage_column=study.scan.lineage_column,
        )
        cohorts[_PRISM_ARM_ID] = ArmCohort(
            arm_id=_PRISM_ARM_ID,
            frame=prism_cohort.frame,
            steps=mapping_steps + prism_cohort.steps,
        )
        prism_scan = scan_arm_moderated(
            _PRISM_ARM_ID,
            auc_matrix,
            cohorts[_PRISM_ARM_ID],
            study.guardrails.prism,
            study.scan,
            display_name="PRISM Repurposing 19Q4 secondary screen (AUC)",
            score_units="AUC (DMSO-normalized viability; ~1.0 = no effect)",
            role="support",
            layer=LAYER_DRUG,
            ranking_note=study.ranking.keys,
        )
        _checkpoint_scan(run, prism_scan)
        selective = prism_scan.results.loc[prism_scan.results["moderated_hit"].to_numpy(dtype=bool)]
        meta_by_id = compound_meta.set_index(study.prism.compound_key)
        selective_rows: list[dict[str, Any]] = []
        for hit_row in _scan_rows(prism_scan, _TOP_ROWS_REPORT):
            compound_id = str(hit_row["symbol"])
            meta = meta_by_id.loc[compound_id].to_dict() if compound_id in meta_by_id.index else {}
            selective_rows.append(
                {
                    "compound_id": compound_id,
                    "name": str(meta.get("name", "")),
                    "moa": str(meta.get("moa", "")),
                    "targets": list(meta.get("targets", []) or []),
                    "phase": str(meta.get("phase", "")),
                    "auc_coefficient": float(hit_row["coefficient"]),
                    "ci_low": float(hit_row["ci_low"]),
                    "ci_high": float(hit_row["ci_high"]),
                    "q_bh": float(hit_row["q_bh"]),
                    "q_by": float(hit_row["q_by"]),
                    "n_positive": int(hit_row["n_biomarker"]),
                    "n_negative": int(hit_row["n_reference"]),
                    "delta_class": str(hit_row["delta_class"]),
                }
            )
        prism_payload = {
            "screen_ids": list(study.prism.screen_ids),
            "screen_rationale": study.prism.screen_rationale,
            "endpoint": study.prism.endpoint,
            "compound_identity_note": study.prism.compound_identity_note,
            "target_mapping_rule": study.prism.target_mapping_rule,
            "moa_note": study.prism.moa_note,
            "statistic_declaration": study.prism.statistic_declaration,
            "matrix_ledger": prism_ledger,
            "n_positive": prism_scan.n_positive,
            "n_negative": prism_scan.n_negative,
            "n_compounds_tested": len(prism_scan.family),
            "n_selective_compounds": len(selective),
            "delta": deltas.setdefault(_PRISM_ARM_ID, moderated_naive_delta(prism_scan)),
            "top_selective_compounds": selective_rows,
            "top_rows_capped_at": _TOP_ROWS_REPORT,
        }
        logger.info(
            "prism scan: %d compounds tested, %d selective",
            len(prism_scan.family),
            len(selective),
        )

    # --- Stage 3b: permutation calibration (EVERY scanned arm) ---------------
    # Calibrated after PRISM so the drug arm gets the same treatment as the
    # dependency arms: an arm that is scanned is an arm that is calibrated.
    calibrations: dict[str, Any] = {}
    for arm_id, scan in {
        **scans,
        **({_PRISM_ARM_ID: prism_scan} if prism_scan is not None else {}),
    }.items():
        is_prism = arm_id == _PRISM_ARM_ID
        rails = study.guardrails.prism if is_prism else dependency_rails
        logger.info(
            "%s permutation calibration starting: %d iterations over a %d-gene "
            "moderated subsample (each iteration is a full lmFit/eBayes refit)",
            arm_id,
            study.permutation.n_iterations,
            study.permutation.moderated_calibration_family_size,
        )

        def _log_progress(done: int, total: int, _arm: str = arm_id) -> None:
            if done % _CALIBRATION_LOG_EVERY == 0 or done == total:
                logger.info("%s moderated permutation null: %d/%d", _arm, done, total)

        calibrations[arm_id] = permutation_calibration(
            scan,
            rails,
            n_iterations=study.permutation.n_iterations,
            lineage_preserving=study.permutation.lineage_preserving,
            calibration_family_size=study.permutation.moderated_calibration_family_size,
            seed=seed,
            min_per_group=rails.min_per_cohort_arm,
            min_abs_effect=rails.min_abs_effect_floor,
            progress=_log_progress,
        )
        (run.intermediate_dir / f"calibration_{arm_id}.json").write_text(
            json.dumps(_jsonable(calibrations[arm_id]), indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        logger.info("%s permutation calibration complete (checkpointed)", arm_id)

    # --- Stage 4: frozen cross-arm candidate rule ----------------------------
    primary = scans[criteria.primary_arm]
    supports = {arm_id: scans[arm_id] for arm_id in criteria.support_arms}
    selection = select_candidates(primary, supports, criteria)
    candidates, disqualified = selection.candidates, selection.disqualified
    logger.info(
        "candidate funnel: %d moderated hits -> %d direction-discordant -> "
        "%d concordant -> %d disqualified by the frozen support rule -> %d candidates",
        selection.funnel["n_moderated_hits"],
        selection.funnel["n_direction_discordant"],
        selection.funnel["n_direction_concordant"],
        selection.funnel["n_disqualified_by_support_rule"],
        selection.funnel["n_candidates"],
    )

    # Compounds are mapped for the disqualified rows too: a primary-arm hit the
    # drug screen DID measure and found non-selective is a measured negative
    # result, and dropping it with the candidate would hide it.
    symbols = [candidate.symbol for candidate in candidates] + [
        str(row["gene"]) for row in disqualified
    ]
    target_map: dict[str, list[dict[str, Any]]] = (
        map_compound_targets(compound_meta, symbols, compound_key=study.prism.compound_key)
        if study.prism.enabled and not compound_meta.empty
        else {symbol: [] for symbol in symbols}
    )
    for row in disqualified:
        layer, score = _drug_layer(
            str(row["gene"]), target_map.get(str(row["gene"]), []), prism_scan, criteria.direction
        )
        row["drug_layer"] = layer.as_dict()
        row["drug_sensitivity_score"] = score

    # --- Stage 5: hypothesis cards (layers present AND absent) ---------------
    analysis_placeholder: list[str] = []
    cards: list[HypothesisCard] = []
    for candidate in candidates:
        layers = [
            EvidenceLayerResult(
                layer=LAYER_CRISPR,
                status="PRESENT",
                detail=(
                    f"lineage-adjusted moderated hit in {primary.arm_id}: coefficient "
                    f"{candidate.primary['coefficient']:+.4f} "
                    f"[{candidate.primary['ci_low']:+.4f}, {candidate.primary['ci_high']:+.4f}] "
                    f"{primary.score_units}, q_bh {candidate.primary['q_bh']:.3g} "
                    f"(q_by {candidate.primary['q_by']:.3g}), "
                    f"n {candidate.primary['n_positive']}/{candidate.primary['n_negative']}"
                ),
            )
        ]
        for arm_id in criteria.support_arms:
            entry = candidate.support[arm_id]
            status: LayerStatus = (
                "PRESENT"
                if entry["status"] == SUPPORT_SUPPORTED
                else "NOT-MEASURED"
                if entry["status"] == SUPPORT_NOT_MEASURED
                else "ABSENT"
            )
            layers.append(
                EvidenceLayerResult(
                    layer=scans[arm_id].layer,
                    status=status,
                    detail=f"{scans[arm_id].display_name}: {entry['detail']}",
                )
            )
        by_threshold = dependency_rails.q_threshold
        by_value = float(candidate.primary["q_by"])
        by_passes = by_value < by_threshold
        if not by_passes:
            layers[0] = EvidenceLayerResult(
                layer=LAYER_CRISPR,
                status=layers[0].status,
                detail=(
                    f"{layers[0].detail} — DOES NOT MEET the pre-registered "
                    f"Benjamini-Yekutieli sensitivity at q_by < {by_threshold}"
                ),
            )
        drug_layer, drug_score = _drug_layer(
            candidate.symbol, target_map.get(candidate.symbol, []), prism_scan, criteria.direction
        )
        layers.append(drug_layer)
        robust = candidate.primary["delta_class"] == "both"
        layers.append(
            EvidenceLayerResult(
                layer=LAYER_LINEAGE,
                status="PRESENT" if robust else "ABSENT",
                detail=(
                    "hit under BOTH the lineage-adjusted moderated model and the naive "
                    "unadjusted model, so the association does not depend on the "
                    "lineage-model choice"
                    if robust
                    else (
                        "hit only under the lineage-adjusted model (naive mean difference "
                        f"{candidate.primary['naive_mean_difference']:+.4f}, naive q "
                        f"{candidate.primary['naive_q_value']:.3g}): revealed by "
                        "adjustment rather than robust to the model choice"
                    )
                ),
            )
        )
        cards.append(
            build_card(
                study=study,
                gene=candidate.symbol,
                layers=layers,
                dependency_effect={
                    "primary_arm": primary.arm_id,
                    "direction": criteria.direction,
                    "arms": {
                        primary.arm_id: candidate.primary,
                        **{arm_id: candidate.support[arm_id] for arm_id in criteria.support_arms},
                    },
                },
                drug_sensitivity_score=drug_score,
                baseline=study.novelty_baseline.match(candidate.symbol),
                provenance=analysis_placeholder,
                fdr_sensitivity={
                    "procedure": "benjamini_yekutieli",
                    "arm": primary.arm_id,
                    "threshold": by_threshold,
                    "q_by": by_value,
                    "q_bh": float(candidate.primary["q_bh"]),
                    "passes": by_passes,
                    "note": (
                        "BH is the pre-registered primary FDR and BY the pre-registered "
                        "dependence-robust sensitivity (ADR-0013). A candidate that meets "
                        "BH but not BY still meets the frozen candidate rule; the "
                        "sensitivity result is reported here rather than left for a "
                        "reader to compute."
                    ),
                },
            )
        )
    cards = rank_cards(cards, primary.arm_id)[: study.ranking.max_cards]
    n_known = sum(1 for card in cards if card.novelty_flag == "KNOWN")
    by_failures = [
        {
            "gene": card.candidate_gene,
            "q_by": (card.fdr_sensitivity or {}).get("q_by"),
            "q_bh": (card.fdr_sensitivity or {}).get("q_bh"),
        }
        for card in cards
        if card.fdr_sensitivity is not None and not card.fdr_sensitivity["passes"]
    ]
    logger.info(
        "BY sensitivity: %d of %d candidates do not meet q_by < %s",
        len(by_failures),
        len(cards),
        dependency_rails.q_threshold,
    )

    # --- Stage 6: artifacts ---------------------------------------------------
    software = collect_software_versions(*_SOFTWARE_PACKAGES)
    results_paths: dict[str, Path] = {}
    naive_paths: dict[str, Path] = {}
    for arm_id, scan in {**scans, **({_PRISM_ARM_ID: prism_scan} if prism_scan else {})}.items():
        metadata = {
            "lantern.mode": "discovery",
            "lantern.study_id": study.study_id,
            "lantern.run_id": run.run_id,
            "lantern.arm": arm_id,
            "lantern.banner": DISCOVERY_BANNER,
        }
        path = run.results_dir / f"arm_{arm_id}_scan.parquet"
        write_parquet(_parquet_safe(scan.results), path, metadata=metadata)
        results_paths[arm_id] = path
        # The family-only table above cannot account for matrix columns the
        # coverage guardrails removed before either statistic ran. The full
        # naive scan does, one row per matrix column with its exclusion reason.
        naive_path = run.results_dir / f"arm_{arm_id}_naive_full.parquet"
        write_parquet(_parquet_safe(scan.naive.results), naive_path, metadata=metadata)
        naive_paths[arm_id] = naive_path

    run_metadata = json.loads(run.metadata_path.read_text(encoding="utf-8"))
    command = shlex.join(str(part) for part in run_metadata["argv"])
    payload: dict[str, Any] = {
        "schema_version": _SCHEMA_VERSION,
        "mode": "discovery",
        "banner": DISCOVERY_BANNER,
        "study_id": study.study_id,
        "title": study.title,
        "question": study.question,
        "run_id": run.run_id,
        "seed": seed,
        "group_labels": {"positive": positive_label, "negative": negative_label},
        "biomarker": {
            **study.biomarker.model_dump(mode="json"),
            "citation": study.citations[study.biomarker.citation_key].model_dump(mode="json"),
        },
        "citations": {
            key: citation.model_dump(mode="json") for key, citation in study.citations.items()
        },
        "scan": study.scan.model_dump(mode="json"),
        "guardrails": study.guardrails.model_dump(mode="json"),
        "permutation_config": study.permutation.model_dump(mode="json"),
        "candidate_criteria": study.candidate_criteria.model_dump(mode="json"),
        "ranking": study.ranking.model_dump(mode="json"),
        "novelty_baseline": study.novelty_baseline.model_dump(mode="json"),
        "label_steps": [step.as_dict() for step in labels.steps],
        "cohorts": {
            arm_id: {
                "display_name": (
                    study.arms[arm_id].display_name
                    if arm_id in study.arms
                    else "PRISM Repurposing 19Q4 secondary screen (AUC)"
                ),
                "steps": [step.as_dict() for step in cohort.steps],
                "n_positive": cohort.n_msi,
                "n_negative": cohort.n_mss,
                "lineage_composition": _lineage_composition(cohort),
            }
            for arm_id, cohort in cohorts.items()
        },
        "arms": {
            arm_id: {
                "display_name": scan.display_name,
                "role": scan.role,
                "evidence_layer": scan.layer,
                "score_units": scan.score_units,
                "n_positive": scan.n_positive,
                "n_negative": scan.n_negative,
                "n_matrix_genes": scan.n_matrix_genes,
                "n_family": len(scan.family),
                "n_moderated_tested": scan.n_moderated_tested,
                "n_moderated_excluded": scan.n_moderated_excluded,
                "n_moderated_excluded_by_reason": scan.moderated_exclusion_counts,
                "n_relevelled": scan.n_relevelled,
                "fdr_denominator": scan.n_moderated_tested,
                "fdr_denominator_note": (
                    "q_bh and q_by for this arm are computed over the "
                    f"{scan.n_moderated_tested} columns the moderated model actually "
                    f"fit, not over the {len(scan.family)}-column family: a column the "
                    "model could not estimate is not part of the FDR family."
                ),
                "n_moderated_hits": scan.n_moderated_hits,
                "n_naive_hits": scan.n_naive_hits,
                "design_columns": scan.design_columns,
                "reference_lineage": scan.reference_lineage,
                "df_prior": scan.df_prior,
                "s2_prior": scan.s2_prior,
                "top_moderated_hits": _scan_rows(scan, _TOP_ROWS_REPORT),
                "results_file": f"results/{results_paths[arm_id].name}",
                "naive_full_results_file": f"results/{naive_paths[arm_id].name}",
            }
            for arm_id, scan in {
                **scans,
                **({_PRISM_ARM_ID: prism_scan} if prism_scan else {}),
            }.items()
        },
        "moderated_vs_naive": deltas,
        "permutation_calibration": calibrations,
        "regression_gate": gate,
        "prism": prism_payload,
        "candidate_funnel": selection.funnel,
        "candidates": [card.as_dict() for card in cards],
        "n_candidates": len(cards),
        "n_candidates_known": n_known,
        "n_candidates_unchecked_novel": len(cards) - n_known,
        "fdr_sensitivity_summary": {
            "procedure": "benjamini_yekutieli",
            "arm": primary.arm_id,
            "threshold": dependency_rails.q_threshold,
            "n_candidates_failing_by": len(by_failures),
            "candidates_failing_by": by_failures,
            "note": (
                "Candidates meeting the pre-registered BH primary FDR but NOT the "
                "pre-registered BY dependence-robust sensitivity. They remain "
                "candidates under the frozen rule; the sensitivity result is stated "
                "rather than left implicit."
            ),
        },
        "negative_evidence": {
            "disqualified_candidates": disqualified,
            "direction_discordant_hits": selection.discordant,
            "pre_declared_absent": list(study.pre_declared_absent_evidence),
            "records": {
                key: record.model_dump(mode="json")
                for key, record in study.negative_evidence.items()
            },
            "literature_conflicts": {
                key: conflict.model_dump(mode="json")
                for key, conflict in study.literature_conflicts.items()
            },
        },
        "limitations": list(study.limitations),
        "pre_registration": _pre_registration(study_path),
        "reproduction": {
            "command": command,
            "run_id": run.run_id,
            "seed": seed,
            "study_file": str(study_path),
            "study_sha256": sha256_file(study_path),
            "software": software,
        },
    }

    # --- Stage 7: provenance chain -------------------------------------------
    chain = ProvenanceChain()
    for record in sources:
        chain.append(record)
    for record in import_records.values():
        chain.append(record)
    analysis_ids: dict[str, str] = {}
    result_ids: list[str] = []
    for arm_id, scan in {**scans, **({_PRISM_ARM_ID: prism_scan} if prism_scan else {})}.items():
        inputs = [import_records["msilabels:msi-labels"].id, import_records["depmap:model"].id]
        if arm_id == _PRISM_ARM_ID:
            inputs.append(import_records["prism:secondary-screen"].id)
        elif study.arms[arm_id].adapter == "depmap":
            inputs.append(import_records["depmap:crispr-gene-effect"].id)
        else:
            inputs.append(import_records["demeter2:d2-drive"].id)
        analysis = ProvenanceRecord(
            kind="analysis",
            name=f"{study.study_id}-{arm_id}-moderated-scan",
            description=(
                f"Lineage-adjusted moderated t scan (ADR-0013) of the {arm_id} arm "
                "with the naive unadjusted Welch scan run side by side on the same "
                "pre-registered family; frozen guardrails applied."
            ),
            input_ids=inputs,
            parameters={
                "arm": arm_id,
                "n_positive": scan.n_positive,
                "n_negative": scan.n_negative,
                "n_family": len(scan.family),
                "n_moderated_tested": scan.n_moderated_tested,
                "n_moderated_excluded_by_reason": scan.moderated_exclusion_counts,
                "n_relevelled": scan.n_relevelled,
                "n_moderated_hits": scan.n_moderated_hits,
                "n_naive_hits": scan.n_naive_hits,
                "design_columns": scan.design_columns,
                "reference_lineage": scan.reference_lineage,
                "guardrails": (
                    study.guardrails.prism.model_dump(mode="json")
                    if arm_id == _PRISM_ARM_ID
                    else study.guardrails.dependency.model_dump(mode="json")
                ),
                "seed": seed,
            },
            software=software,
        )
        chain.append(analysis)
        analysis_ids[arm_id] = analysis.id
        result_record = ProvenanceRecord(
            kind="result",
            name=f"{study.study_id}-{arm_id}-scan-results",
            description=(
                f"Per-gene moderated and naive results for the {arm_id} arm over the "
                "pre-registered family, plus the full naive scan over EVERY matrix "
                "column with its exclusion reason."
            ),
            checksum_sha256=sha256_file(results_paths[arm_id]),
            input_ids=[analysis.id],
            parameters={
                "results_file": results_paths[arm_id].name,
                "naive_full_results_file": naive_paths[arm_id].name,
                "naive_full_results_sha256": sha256_file(naive_paths[arm_id]),
            },
            software=software,
        )
        chain.append(result_record)
        result_ids.append(result_record.id)

    calibration_record = ProvenanceRecord(
        kind="analysis",
        name=f"{study.study_id}-permutation-calibration",
        description=(
            "Seeded permutation calibration: uniform and within-lineage label "
            "shuffles under the naive statistic over each arm's full family, plus "
            "both statistics over the seeded calibration subsample."
        ),
        input_ids=list(analysis_ids.values()),
        parameters={
            "seed": seed,
            **study.permutation.model_dump(mode="json"),
        },
        software=software,
    )
    chain.append(calibration_record)

    hypothesis_ids: list[str] = []
    for card in cards:
        record = ProvenanceRecord(
            kind="hypothesis",
            name=f"{study.study_id}-candidate-{card.candidate_gene}",
            description=(
                f"Discovery Mode candidate {card.candidate_gene}: "
                f"{card.evidence_layer_count} of {len(COUNTED_LAYERS)} independent evidence layers "
                f"present; novelty {card.novelty_flag} under scope "
                f"{card.novelty_check_scope}. A candidate for investigation, not a "
                "finding and not a treatment claim."
            ),
            input_ids=[*result_ids, calibration_record.id],
            parameters={
                "gene": card.candidate_gene,
                "evidence_layers_present": card.layers_present,
                "evidence_layers_present_counted": card.counted_layers_present,
                "evidence_layers_absent": card.layers_absent,
                "novelty_flag": card.novelty_flag,
                "novelty_check_scope": card.novelty_check_scope,
            },
            software=software,
        )
        chain.append(record)
        hypothesis_ids.append(record.id)
    for card, record_id in zip(cards, hypothesis_ids, strict=True):
        card.provenance.append(record_id)

    payload["candidates"] = [card.as_dict() for card in cards]
    payload = _jsonable(payload)
    json_path = run.results_dir / "discovery.json"
    json_path.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    render_discovery_report(payload, run.report_path)

    final_record = ProvenanceRecord(
        kind="result",
        name=f"{study.study_id}-discovery-report",
        description=(
            "Structured discovery result (discovery.json) with per-candidate "
            "hypothesis cards; report.md renders the same payload. Candidates, "
            "never verdicts."
        ),
        checksum_sha256=sha256_file(json_path),
        input_ids=[*result_ids, calibration_record.id, *hypothesis_ids],
        parameters={
            "schema_version": _SCHEMA_VERSION,
            "n_candidates": len(cards),
            "n_candidates_known": n_known,
            "n_candidates_unchecked_novel": len(cards) - n_known,
        },
        software=software,
    )
    chain.append(final_record)
    run.save_provenance(chain)

    return DiscoverySummary(
        run_id=run.run_id,
        run_root=run.root,
        study_id=study.study_id,
        seed=seed,
        cards=cards,
        report_path=run.report_path,
        json_path=json_path,
        arm_cohorts={arm_id: (c.n_msi, c.n_mss) for arm_id, c in cohorts.items()},
        group_labels=(positive_label, negative_label),
    )


def _lineage_composition(cohort: ArmCohort) -> list[dict[str, Any]]:
    """Per-lineage positive/negative counts — the mandatory confounder ledger."""
    grouped = (
        cohort.frame.groupby("lineage", observed=True)["is_msi"]
        .agg(n_positive="sum", n_total="count")
        .reset_index()
    )
    grouped["n_positive"] = grouped["n_positive"].astype(int)
    grouped["n_negative"] = grouped["n_total"] - grouped["n_positive"]
    grouped = grouped.sort_values(["n_total", "lineage"], ascending=[False, True])
    return [
        {
            "lineage": str(row["lineage"]),
            "n_positive": int(row["n_positive"]),
            "n_negative": int(row["n_negative"]),
        }
        for row in grouped.to_dict("records")
    ]
