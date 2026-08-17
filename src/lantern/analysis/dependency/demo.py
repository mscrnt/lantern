"""End-to-end synthetic demo differential-dependency pipeline.

SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE. This pipeline exercises the
whole LANTERN foundation on labeled synthetic data: run creation with a frozen
config, synthetic import to Parquet in the run's ``intermediate/``, a DuckDB
cohort split, per-gene Welch tests with BH FDR and effect sizes, results as
Parquet + JSON, one matplotlib figure, a full provenance chain, and a rendered
``report.md``. The recovered effect is planted by construction; the pipeline
proves infrastructure, never biology.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import pandas as pd
from pydantic import BaseModel, ConfigDict

from lantern.analysis.statistics import compare_cohorts
from lantern.datasets.synthetic import (
    DEFAULT_SEED,
    DESIGNED_POSITIVE_GENE,
    SYNTHETIC_LABEL,
    SyntheticAdapter,
)
from lantern.logging_setup import get_logger, setup_logging, teardown_run_logging
from lantern.provenance import (
    ProvenanceChain,
    ProvenanceRecord,
    collect_software_versions,
    sha256_file,
)
from lantern.reports import plot_effect_vs_significance, render_demo_report
from lantern.runs import Run, RunManager
from lantern.storage import DuckDBStore, read_parquet, write_parquet

if TYPE_CHECKING:
    from pathlib import Path

_RESULTS_PARQUET = "differential_dependency.parquet"
_RESULTS_SUMMARY = "summary.json"
_FIGURE_NAME = "effect_vs_qvalue.png"
_COLUMN_RENAMES = {
    "n_a": "n_mutant",
    "n_b": "n_wildtype",
    "mean_a": "mean_mutant",
    "mean_b": "mean_wildtype",
}

logger = get_logger("analysis.dependency.demo")


class DemoConfig(BaseModel):
    """Frozen research parameters for the synthetic demo run.

    Serialized verbatim into the run's immutable ``config.yaml``. These are
    analysis parameters, not machine settings (ADR-0006).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    analysis: str = "synthetic-demo-differential-dependency"
    dataset: str = "synthetic"
    dataset_id: str = "demo-dependency"
    seed: int = DEFAULT_SEED
    biomarker: str = "SYNMUT_A"
    confidence_level: float = 0.95
    fdr_alpha: float = 0.05
    top_n: int = 10
    label: str = SYNTHETIC_LABEL


@dataclass(frozen=True)
class DemoRunSummary:
    """Outcome of one synthetic demo run: identifiers, key numbers, and paths."""

    run_id: str
    run_root: Path
    seed: int
    slug: str
    n_mutant: int
    n_wildtype: int
    top_gene: str
    top_q_value: float
    n_significant: int
    results: pd.DataFrame
    results_path: Path
    summary_path: Path
    figure_path: Path
    report_path: Path


def run_demo(
    runs_root: Path,
    *,
    seed: int = DEFAULT_SEED,
    slug: str = "synthetic-demo",
    log_level: str = "INFO",
) -> DemoRunSummary:
    """Execute the synthetic demo pipeline under a new managed run.

    Creates ``runs_root/<run-id>/`` with a frozen config, wires per-run JSON
    logging, runs the analysis, and finalizes the run as ``completed`` (or
    ``failed`` on error, re-raising). Deterministic in ``seed`` up to
    timestamps and environment metadata.
    """
    config = DemoConfig(seed=seed)
    manager = RunManager(runs_root)
    run = manager.create_run(slug, config.model_dump(mode="json"), seed)
    setup_logging(log_level, json_log_path=run.logs_dir / "run.log.jsonl")
    try:
        run.write_metadata(status="running")
        logger.info("run %s started: %s (seed=%d)", run.run_id, config.analysis, seed)
        logger.info("%s", SYNTHETIC_LABEL)
        summary = _execute(run, config, slug)
        run.finalize("completed")
        logger.info("run %s completed: top gene %s", run.run_id, summary.top_gene)
        return summary
    except Exception:
        logger.exception("run %s failed", run.run_id)
        run.finalize("failed")
        raise
    finally:
        teardown_run_logging()


def _execute(run: Run, config: DemoConfig, slug: str) -> DemoRunSummary:
    """Run the pipeline stages against an already-created run directory."""
    # Stage 1: generate + import synthetic data into the run's intermediate/.
    adapter = SyntheticAdapter(run.intermediate_dir, seed=config.seed)
    import_result = adapter.import_data(config.dataset_id, dest_dir=run.intermediate_dir)
    cell_lines_path, dependency_path = import_result.output_paths
    release = adapter.version()
    if release is not None:
        run.set_dataset_version(adapter.name, release)
    logger.info("imported synthetic tables into %s", run.intermediate_dir)

    # Stage 2: DuckDB cohort split (mutant vs wildtype).
    with DuckDBStore() as store:
        store.register_parquet("cell_lines", cell_lines_path)
        store.register_parquet("dependency_scores", dependency_path)
        merged = store.query(
            """
            SELECT d.cell_line_id, d.gene, d.dependency_score, c.synmut_a
            FROM dependency_scores AS d
            JOIN cell_lines AS c USING (cell_line_id)
            ORDER BY d.cell_line_id, d.gene
            """
        )
        cohort_counts = store.query(
            "SELECT synmut_a, count(*) AS n FROM cell_lines GROUP BY synmut_a"
        )
    counts = dict(zip(cohort_counts["synmut_a"], cohort_counts["n"], strict=True))
    n_mutant, n_wildtype = int(counts[True]), int(counts[False])
    logger.info("cohort split: %d mutant vs %d wildtype lines", n_mutant, n_wildtype)

    # Stage 3: per-gene Welch t-test + BH FDR + effect sizes.
    wide = merged.pivot(index="cell_line_id", columns="gene", values="dependency_score")
    cell_lines = read_parquet(cell_lines_path)
    mutant_ids = set(cell_lines.loc[cell_lines["synmut_a"], "cell_line_id"])
    is_mutant = wide.index.to_series().isin(mutant_ids).to_numpy()
    results = compare_cohorts(wide, is_mutant, confidence_level=config.confidence_level)
    results = results.rename(columns=_COLUMN_RENAMES)
    results = results.sort_values(
        ["q_value", "mean_difference"], ascending=[True, True], kind="mergesort"
    ).reset_index(drop=True)

    top_gene = str(results.iloc[0]["gene"])
    top_q_value = float(results.iloc[0]["q_value"])
    n_significant = int((results["q_value"] < config.fdr_alpha).sum())
    logger.info(
        "statistics done: top gene %s (q=%.3e), %d significant at q<%g",
        top_gene,
        top_q_value,
        n_significant,
        config.fdr_alpha,
    )

    # Stage 4: results to Parquet + JSON in results/.
    results_path = run.results_dir / _RESULTS_PARQUET
    write_parquet(
        results,
        results_path,
        metadata={"label": SYNTHETIC_LABEL, "run_id": run.run_id, "seed": str(config.seed)},
    )
    summary_path = run.results_dir / _RESULTS_SUMMARY
    summary_payload: dict[str, Any] = {
        "label": SYNTHETIC_LABEL,
        "run_id": run.run_id,
        "analysis": config.analysis,
        "seed": config.seed,
        "biomarker": config.biomarker,
        "cohort": {"n_mutant": n_mutant, "n_wildtype": n_wildtype},
        "methods": {
            "test": "Welch's t-test (scipy.stats.ttest_ind, equal_var=False, two-sided)",
            "fdr": "Benjamini-Hochberg (scipy.stats.false_discovery_control, method='bh')",
            "effect_sizes": ["cohens_d (pooled SD)", "mean_difference (mutant - wildtype)"],
            "confidence_level": config.confidence_level,
        },
        "designed_gene": DESIGNED_POSITIVE_GENE,
        "top_gene": top_gene,
        "n_significant": n_significant,
        "fdr_alpha": config.fdr_alpha,
        "top_hits": [
            {
                "gene": str(row["gene"]),
                "mean_difference": float(row["mean_difference"]),
                "cohens_d": float(row["cohens_d"]),
                "p_value": float(row["p_value"]),
                "q_value": float(row["q_value"]),
            }
            for row in results.head(config.top_n).to_dict("records")
        ],
    }
    summary_path.write_text(json.dumps(summary_payload, indent=2) + "\n", encoding="utf-8")

    # Stage 5: figure.
    figure_path = plot_effect_vs_significance(
        results,
        run.figures_dir / _FIGURE_NAME,
        significance_threshold=config.fdr_alpha,
        highlight_gene=top_gene,
        title=(
            f"{SYNTHETIC_LABEL}\n"
            f"Synthetic demo differential dependency (mutant - wildtype, seed={config.seed})"
        ),
    )

    # Stage 6: provenance chain source -> imported artifact -> analysis -> result.
    software = collect_software_versions("numpy", "pandas", "scipy", "pyarrow", "duckdb")
    chain = ProvenanceChain()
    source_record = adapter.provenance()
    chain.append(source_record)
    chain.append(import_result.provenance)
    analysis_record = ProvenanceRecord(
        kind="analysis",
        name="welch-cohort-comparison",
        description=(
            f"{SYNTHETIC_LABEL}. Per-gene Welch t-test (mutant vs wildtype) with "
            "Benjamini-Hochberg FDR and effect sizes on the synthetic demo matrix."
        ),
        input_ids=[import_result.provenance.id],
        parameters={
            "test": "scipy.stats.ttest_ind(equal_var=False)",
            "fdr": "scipy.stats.false_discovery_control(method='bh')",
            "effect_sizes": ["cohens_d", "mean_difference"],
            "confidence_level": config.confidence_level,
            "fdr_alpha": config.fdr_alpha,
            "seed": config.seed,
            "biomarker": config.biomarker,
            "n_mutant": n_mutant,
            "n_wildtype": n_wildtype,
            "label": SYNTHETIC_LABEL,
        },
        software=software,
    )
    chain.append(analysis_record)
    result_record = ProvenanceRecord(
        kind="result",
        name="synthetic-demo-differential-dependency",
        description=(
            f"{SYNTHETIC_LABEL}. Ranked per-gene differential dependency table "
            "for the synthetic demo cohort comparison."
        ),
        checksum_sha256=sha256_file(results_path),
        input_ids=[analysis_record.id],
        parameters={
            "top_gene": top_gene,
            "top_gene_q_value": top_q_value,
            "n_significant": n_significant,
            "results_file": results_path.name,
            "label": SYNTHETIC_LABEL,
        },
        software=software,
    )
    chain.append(result_record)
    run.save_provenance(chain)

    # Stage 7: report.
    render_demo_report(
        run.report_path,
        run_id=run.run_id,
        slug=slug,
        seed=config.seed,
        biomarker=config.biomarker,
        n_mutant=n_mutant,
        n_wildtype=n_wildtype,
        results=results,
        fdr_alpha=config.fdr_alpha,
        confidence_level=config.confidence_level,
        top_n=config.top_n,
        n_significant=n_significant,
        designed_gene=DESIGNED_POSITIVE_GENE,
        figure_relpath=f"figures/{_FIGURE_NAME}",
        software=software,
    )

    return DemoRunSummary(
        run_id=run.run_id,
        run_root=run.root,
        seed=config.seed,
        slug=slug,
        n_mutant=n_mutant,
        n_wildtype=n_wildtype,
        top_gene=top_gene,
        top_q_value=top_q_value,
        n_significant=n_significant,
        results=results,
        results_path=results_path,
        summary_path=summary_path,
        figure_path=figure_path,
        report_path=run.report_path,
    )
