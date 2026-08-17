"""Tests for Discovery Mode (config, cards, stages, pipeline).

All fixtures are tiny SYNTHETIC constructions mimicking the verified real
schemas — SYNTHETIC TEST DATA, NOT BIOLOGICAL EVIDENCE. No network, no GPU, no
real data files. The end-to-end test runs the whole pipeline on planted
synthetic data through a synthetic discovery study YAML, and asserts the
integrity rules that make Discovery Mode safe:

* a planted biomarker-selective gene is recovered as a candidate;
* a gene on the frozen baseline is flagged KNOWN with its citation attached;
* a gene off the baseline is flagged UNCHECKED-NOVEL and never called novel;
* every card shows its absent layers, including NOT-MEASURED ones;
* the run is VERDICT-FREE — Discovery Mode has no verdict vocabulary.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
import yaml

from lantern.discover import (
    DISCOVERY_BANNER,
    NOVELTY_SCOPE,
    DiscoveryConfigError,
    EvidenceLayerResult,
    build_card,
    load_discovery_study,
    rank_cards,
    run_discovery,
)
from lantern.discover.cards import (
    LAYER_CRISPR,
    LAYER_DRUG,
    LAYER_LINEAGE,
    LAYER_RNAI,
)
from lantern.discover.config import DiscoveryConfig
from lantern.discover.stages import (
    DiscoveryStageError,
    build_prism_auc_matrix,
    map_compound_targets,
    moderated_naive_delta,
    scan_arm_moderated,
    select_candidates,
)
from lantern.provenance import ProvenanceChain
from lantern.reproduce.cohort import build_label_table, build_matrix_cohort
from lantern.reproduce.config import LabelInstrument

REPO_ROOT = Path(__file__).resolve().parents[1]
REAL_STUDY = REPO_ROOT / "studies" / "msi-high-discovery-001.yaml"

#: Words that must never appear in a Discovery Mode artifact: Discovery Mode
#: emits candidates, not verdicts, and never asserts a treatment.
FORBIDDEN_TOKENS = (
    "REPRODUCED-DIRECTION",
    "REPRODUCED-MAGNITUDE",
    "ATTENUATED",
    "DISCORDANT",
    "DIRECTION-HOLDS",
    "DIRECTION-WEAK",
    "DIRECTION-FAILS",
    "verdict",
    "Verdict",
)

# --- synthetic panel ---------------------------------------------------------

MSI_LINES = [f"SYN{i:02d}_TISSUE" for i in range(1, 11)]  # 10 biomarker-positive
MSS_LINES = [f"SYN{i:02d}_TISSUE" for i in range(11, 27)]  # 16 biomarker-negative
OTHER_LINES = ["SYN27_TISSUE", "SYN28_TISSUE"]  # undetermined -> excluded
ALL_LINES = MSI_LINES + MSS_LINES + OTHER_LINES

# MSI is spread across lineages (so the design is estimable) but ENRICHED in
# lineage "Bowel", which is what makes the lineage-only gene a naive-only hit.
LINEAGES = (
    ["Bowel"] * 7
    + ["Uterus"] * 2
    + ["Lung"] * 1  # positives
    + ["Bowel"] * 2
    + ["Uterus"] * 4
    + ["Lung"] * 10  # negatives
    + ["Lung"] * 2  # excluded
)

KNOWN_GENE = "WRN (7486)"  # on the frozen baseline -> KNOWN
NOVEL_GENE = "SYNNOVEL1 (900001)"  # off the baseline -> UNCHECKED-NOVEL
LINEAGE_GENE = "SYNLINEAGE (900003)"  # driven by lineage only -> naive-only hit
FAIL_GENE = "SYNFAIL (900004)"  # measured in DRIVE and failing support
CRISPR_ONLY_GENE = "SYNONLYCRISPR (900005)"  # absent from DRIVE -> NOT-MEASURED
FLAT_GENE = "SYNFLAT (900006)"  # no effect anywhere
SPARSE_GENE = "SYNSPARSE (900007)"  # excluded by the coverage guardrails


def _model_id(line: str) -> str:
    return f"ACH-{ALL_LINES.index(line) + 1:06d}"


def _column(
    rng: np.random.Generator, positive: float, negative: float, other: float = 0.0
) -> np.ndarray[Any, Any]:
    return np.concatenate(
        [
            rng.normal(positive, 0.05, len(MSI_LINES)),
            rng.normal(negative, 0.05, len(MSS_LINES)),
            rng.normal(other, 0.05, len(OTHER_LINES)),
        ]
    )


def _lineage_column(rng: np.random.Generator) -> np.ndarray[Any, Any]:
    """A gene whose value depends ONLY on lineage, never on the biomarker."""
    base = {"Bowel": -1.2, "Uterus": -0.1, "Lung": 0.0}
    return np.array([base[lineage] + rng.normal(0.0, 0.03) for lineage in LINEAGES])


def _write_fixture_data(data_root: Path, rng: np.random.Generator) -> None:
    """Write processed Parquet fixtures mimicking the verified adapter outputs."""
    model = pd.DataFrame(
        {
            "ModelID": [_model_id(line) for line in ALL_LINES],
            "CCLEName": ALL_LINES,
            "OncotreeLineage": LINEAGES,
        }
    )
    depmap_dir = data_root / "processed" / "depmap" / "24q4"
    depmap_dir.mkdir(parents=True)
    model.to_parquet(depmap_dir / "model.parquet", index=False)

    known = _column(rng, -1.4, -0.1)
    novel = _column(rng, -1.1, -0.05)
    fail = _column(rng, -0.9, -0.05)
    crispr_only = _column(rng, -1.0, -0.05)
    flat = _column(rng, 0.0, 0.0)
    sparse = _column(rng, -1.0, 0.0)
    sparse[:6] = np.nan  # 6/10 positives missing -> excess_missing

    crispr = pd.DataFrame(
        {
            "ModelID": [_model_id(line) for line in ALL_LINES],
            KNOWN_GENE: known,
            NOVEL_GENE: novel,
            LINEAGE_GENE: _lineage_column(rng),
            FAIL_GENE: fail,
            CRISPR_ONLY_GENE: crispr_only,
            FLAT_GENE: flat,
            SPARSE_GENE: sparse,
        }
    )
    crispr.to_parquet(depmap_dir / "crispr_gene_effect.parquet", index=False)

    drive_dir = data_root / "processed" / "demeter2-v6"
    drive_dir.mkdir(parents=True)
    drive = pd.DataFrame(
        {
            "CCLE_ID": ALL_LINES,
            KNOWN_GENE: _column(rng, -1.0, -0.05),
            NOVEL_GENE: _column(rng, -0.8, -0.05),
            LINEAGE_GENE: _lineage_column(rng),
            FAIL_GENE: _column(rng, 0.0, 0.0),  # measured but flat -> FAILED
            FLAT_GENE: _column(rng, 0.0, 0.0),
        }
    )
    drive.to_parquet(drive_dir / "drive_gene_dep_scores.parquet", index=False)

    msi_dir = data_root / "processed" / "msi-labels"
    msi_dir.mkdir(parents=True)
    calls = (
        ["inferred-MSI"] * len(MSI_LINES)
        + ["inferred-MSS"] * len(MSS_LINES)
        + ["undetermined"] * len(OTHER_LINES)
    )
    pd.DataFrame(
        {
            "CCLE_ID": ALL_LINES,
            "depMapID": [_model_id(line) for line in ALL_LINES],
            "CCLE_MSI_call": calls,
        }
    ).to_parquet(msi_dir / "ghandi2019_msi_calls.parquet", index=False)
    pd.DataFrame({"CCLE_ID": ALL_LINES, "CCLE_MSI": calls}).to_parquet(
        msi_dir / "chan2019_supp_t1.parquet", index=False
    )

    _write_prism_fixture(data_root, rng)


def _write_prism_fixture(data_root: Path, rng: np.random.Generator) -> None:
    """Write a tiny PRISM processed tree with three annotated compounds."""
    prism_dir = data_root / "processed" / "prism-19q4"
    prism_dir.mkdir(parents=True)
    # BRD-SEL targets the UNCHECKED-NOVEL gene and is selectively active;
    # BRD-INERT targets the CRISPR-only gene but is NOT selective;
    # BRD-OTHER targets an unrelated gene entirely. Nothing targets WRN, which
    # is what the real 19Q4 library also shows.
    compounds = {
        "BRD-SEL": ("selectocaine", "synthetic-selective agent", "SYNNOVEL1", (0.45, 0.95)),
        "BRD-INERT": ("inertazole", "synthetic inert agent", "SYNONLYCRISPR", (0.92, 0.94)),
        "BRD-OTHER": ("othermycin", "synthetic other agent", "SYNOTHER, SYNMORE", (0.90, 0.91)),
    }
    rows: list[dict[str, Any]] = []
    for compound_id, (name, moa, target, (positive, negative)) in compounds.items():
        for index, line in enumerate(ALL_LINES):
            is_positive = line in MSI_LINES
            rows.append(
                {
                    "broad_core_id": compound_id,
                    "broad_id": f"{compound_id}-001-01-1",
                    "depmap_id": _model_id(line),
                    "screen_id": "HTS002",
                    "auc": float((positive if is_positive else negative) + rng.normal(0.0, 0.01)),
                    "ic50": np.nan if index % 3 == 0 else 1.0,  # legitimately missing
                    "name": name,
                    "moa": moa,
                    "target": target,
                    "phase": "Preclinical",
                }
            )
    pd.DataFrame(rows).to_parquet(prism_dir / "dose_response.parquet", index=False)
    for filename in (
        "dose_response_full.parquet",
        "treatment_info.parquet",
        "cell_line_info.parquet",
        "pooling_info.parquet",
        "confounders.parquet",
    ):
        pd.DataFrame({"placeholder": [0]}).to_parquet(prism_dir / filename, index=False)


def _study_dict() -> dict[str, Any]:
    """A synthetic discovery study contract mirroring the real one's shape."""
    real = yaml.safe_load(REAL_STUDY.read_text(encoding="utf-8"))
    study: dict[str, Any] = dict(real)
    study["study_id"] = "synthetic-discovery"
    study["slug"] = "synthetic-discovery"
    study["title"] = "SYNTHETIC TEST STUDY - NOT BIOLOGICAL EVIDENCE"
    study["seed"] = 12345
    study["guardrails"] = {
        "dependency": {
            "min_models_per_arm": 4,
            "max_missing_fraction_per_arm": 0.2,
            "q_threshold": 0.05,
            "min_abs_effect": 0.2,
            "effect_floor_rationale": "synthetic fixture floor",
        },
        "prism": {
            "min_lines_per_arm": 4,
            "max_missing_fraction_per_arm": 0.2,
            "q_threshold": 0.05,
            "min_abs_auc_difference": 0.1,
            "effect_floor_rationale": "synthetic fixture floor on the documented AUC scale",
        },
    }
    study["permutation"] = {
        "n_iterations": 5,
        "lineage_preserving": True,
        "moderated_calibration_family_size": 10,
        "moderated_calibration_note": "synthetic fixture calibration",
    }
    return study


def _write_study(tmp_path: Path, **overrides: Any) -> Path:
    study = _study_dict()
    study.update(overrides)
    path = tmp_path / "synthetic-discovery.yaml"
    path.write_text(yaml.safe_dump(study, sort_keys=False), encoding="utf-8")
    return path


# --- the real, frozen study contract -----------------------------------------


def test_real_discovery_study_loads_and_encodes_the_frozen_contract() -> None:
    study = load_discovery_study(REAL_STUDY)
    assert study.study_id == "msi-high-discovery-001"
    assert sorted(study.arms) == ["crispr", "drive"]
    assert study.primary_arm == "crispr"
    # Study 0001's floors, reused unchanged, with a recorded rationale.
    dependency = study.guardrails.dependency
    assert (dependency.min_models_per_arm, dependency.max_missing_fraction_per_arm) == (10, 0.2)
    assert (dependency.q_threshold, dependency.min_abs_effect) == (0.05, 0.2)
    assert "study 0001" in dependency.effect_floor_rationale
    # PRISM floor is derived from the DOCUMENTED AUC scale, not from results.
    prism = study.guardrails.prism
    assert prism.min_abs_auc_difference == 0.1
    assert "viability" in prism.effect_floor_rationale
    assert "no MSI-vs-MSS AUC difference was computed" in prism.effect_floor_rationale.replace(
        "\n", " "
    )
    # Seeded calibration, frozen at 1000 iterations.
    assert study.permutation.n_iterations == 1000
    assert study.permutation.lineage_preserving is True
    # Lineage is a mandatory covariate.
    assert study.scan.lineage_covariate is True
    assert study.scan.lineage_column == "OncotreeLineage"
    # The screen choice is explicit and logged, not defaulted.
    assert study.prism.screen_ids == ["HTS002"]
    assert "MTS010" in study.prism.screen_rationale


def test_real_study_novelty_baseline_carries_the_dossier_axis_with_citations() -> None:
    study = load_discovery_study(REAL_STUDY)
    baseline = study.novelty_baseline
    assert baseline.scope == NOVELTY_SCOPE
    symbols = {entry.gene for entry in baseline.entries}
    # The dossier-verified baseline axis (§5.6 plus the WRN axis).
    assert {"WRN", "RPL22L1", "RPL22", "PELO", "DHX9"} <= symbols
    # Modifiers the dossier says must not be nominated as novel.
    modifiers = {e.gene for e in baseline.entries if e.entry_class == "published_modifier"}
    assert {"SMARCAL1", "MRE11", "RAD50", "MUS81"} <= modifiers
    # Aliases resolve to their canonical entry.
    assert baseline.match("SKIC3") is not None
    assert baseline.match("SKIC3").gene == "TTC37"
    assert baseline.match("WIP1").gene == "PPM1D"
    # Every entry cites something verified, and every citation carries a tier.
    for entry in baseline.entries:
        assert entry.citation_keys
        for key in entry.citation_keys:
            citation = study.citations[key]
            assert citation.verified_at_url
            assert citation.evidence_tier
    # A registry record is never tiered as a clinical result.
    trials = study.negative_evidence["wrn-no-clinical-results"]
    assert trials.evidence_tier == "trial_registry_record"
    assert "NCT05838768" in trials.registry_ids


def test_real_study_declares_absent_evidence_before_execution() -> None:
    study = load_discovery_study(REAL_STUDY)
    declared = " ".join(study.pre_declared_absent_evidence)
    assert "Human tumour validation is ABSENT" in declared
    assert "Gastric MSI is pre-declared ABSENT EVIDENCE" in declared
    assert "No novelty search is performed" in declared
    assert study.biomarker.mechanistic_determinant != study.biomarker.nominal_biomarker
    assert "COMPUTATIONAL MSI INFERENCES" in study.biomarker.substitution_declaration


# --- config validation -------------------------------------------------------


def test_novelty_scope_string_is_binding(tmp_path: Path) -> None:
    study = _study_dict()
    study["novelty_baseline"] = {**study["novelty_baseline"], "scope": "full literature search"}
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump(study), encoding="utf-8")
    with pytest.raises(DiscoveryConfigError, match=r"novelty_baseline\.scope must be exactly"):
        load_discovery_study(path)


def test_baseline_entry_must_cite_a_known_citation(tmp_path: Path) -> None:
    study = _study_dict()
    entries = list(study["novelty_baseline"]["entries"])
    entries.append(
        {
            "gene": "SYNGHOST",
            "entry_class": "published_dependency",
            "note": "fabricated",
            "citation_keys": ["not-a-real-key"],
        }
    )
    study["novelty_baseline"] = {**study["novelty_baseline"], "entries": entries}
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump(study), encoding="utf-8")
    with pytest.raises(DiscoveryConfigError, match="references unknown citations"):
        load_discovery_study(path)


def test_duplicate_baseline_symbol_is_rejected(tmp_path: Path) -> None:
    study = _study_dict()
    entries = list(study["novelty_baseline"]["entries"])
    entries.append(
        {
            "gene": "SYNDUP",
            "aliases": ["WRN"],
            "entry_class": "published_dependency",
            "note": "collides with the WRN entry",
            "citation_keys": ["chan2019"],
        }
    )
    study["novelty_baseline"] = {**study["novelty_baseline"], "entries": entries}
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump(study), encoding="utf-8")
    with pytest.raises(DiscoveryConfigError, match="appears twice"):
        load_discovery_study(path)


def test_lineage_covariate_cannot_be_switched_off(tmp_path: Path) -> None:
    study = _study_dict()
    study["scan"] = {**study["scan"], "lineage_covariate": False}
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump(study), encoding="utf-8")
    with pytest.raises(DiscoveryConfigError, match="lineage_covariate must be true"):
        load_discovery_study(path)


def test_primary_arm_must_match_the_declared_role(tmp_path: Path) -> None:
    study = _study_dict()
    study["candidate_criteria"] = {**study["candidate_criteria"], "primary_arm": "drive"}
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump(study), encoding="utf-8")
    with pytest.raises(DiscoveryConfigError, match="is not the arm declared role 'primary'"):
        load_discovery_study(path)


def test_registry_record_cannot_be_tiered_as_a_clinical_result(tmp_path: Path) -> None:
    study = _study_dict()
    negative = dict(study["negative_evidence"])
    negative["wrn-no-clinical-results"] = {
        **negative["wrn-no-clinical-results"],
        "evidence_tier": "clinical_trial_result",
    }
    study["negative_evidence"] = negative
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump(study), encoding="utf-8")
    with pytest.raises(DiscoveryConfigError, match="a registry record is not a clinical result"):
        load_discovery_study(path)


# --- cards -------------------------------------------------------------------


def _layers(*statuses: str) -> list[EvidenceLayerResult]:
    names = (LAYER_CRISPR, LAYER_RNAI, LAYER_DRUG, LAYER_LINEAGE)
    return [
        EvidenceLayerResult(layer=name, status=status, detail="fixture")  # type: ignore[arg-type]
        for name, status in zip(names, statuses, strict=True)
    ]


def _card(study: DiscoveryConfig, gene: str, *statuses: str) -> Any:
    return build_card(
        study=study,
        gene=gene,
        layers=_layers(*statuses),
        dependency_effect={
            "primary_arm": "crispr",
            "arms": {"crispr": {"coefficient": -1.0, "q_bh": 0.001}},
        },
        drug_sensitivity_score=None,
        baseline=study.novelty_baseline.match(gene),
        provenance=["prov-fixture"],
    )


def test_card_follows_the_claude_md_research_result_model() -> None:
    study = load_discovery_study(REAL_STUDY)
    card = _card(study, "WRN", "PRESENT", "PRESENT", "NOT-MEASURED", "PRESENT")
    payload = card.as_dict()
    for key in (
        "cancer_type",
        "biomarker",
        "candidate_gene",
        "candidate_compound",
        "dependency_effect",
        "selectivity_score",
        "drug_sensitivity_score",
        "tumor_evidence",
        "literature_support",
        "literature_conflicts",
        "confidence",
        "status",
        "provenance",
    ):
        assert key in payload
    assert payload["status"] == "hypothesis"
    # No LLM confidence percentage: confidence is a mechanical count of the
    # INDEPENDENT layers only. lineage_robustness is PRESENT here and is still
    # not counted, because it compares two statistics on the same data.
    assert payload["confidence"] == "evidence-layers-2-of-3"
    assert payload["evidence_layer_count"] == 2
    assert payload["evidence_layers_counted"] == [LAYER_CRISPR, LAYER_RNAI, LAYER_DRUG]
    assert payload["evidence_layers_present_counted"] == [LAYER_CRISPR, LAYER_RNAI]
    assert [entry["layer"] for entry in payload["evidence_layer_annotations"]] == [LAYER_LINEAGE]
    assert "%" not in payload["confidence"]
    assert payload["selectivity_score"] is None
    # Layers present AND absent are both displayed.
    assert payload["evidence_layers_present"] == [LAYER_CRISPR, LAYER_RNAI, LAYER_LINEAGE]
    assert payload["evidence_layers_absent"] == [LAYER_DRUG]
    assert len(payload["evidence_layers"]) == 4
    # The dossier's nominal/mechanistic split is card DATA, not prose.
    assert "TA-dinucleotide" in payload["mechanistic_determinant"]
    assert payload["nominal_biomarker"] != payload["mechanistic_determinant"]
    # Tumour evidence is empty by construction in v1.
    assert payload["tumor_evidence"] == []


def test_baseline_gene_is_flagged_known_with_its_citations() -> None:
    study = load_discovery_study(REAL_STUDY)
    card = _card(study, "WRN", "PRESENT", "PRESENT", "ABSENT", "PRESENT")
    payload = card.as_dict()
    assert payload["novelty_flag"] == "KNOWN"
    assert payload["novelty_check_scope"] == NOVELTY_SCOPE
    keys = {record["key"] for record in payload["literature_support"]}
    assert "chan2019" in keys
    assert all(record["evidence_tier"] for record in payload["literature_support"])
    # The recorded, unresolved MUS81-vs-MRN conflict rides along.
    assert any("MUS81" in record["description"] for record in payload["literature_conflicts"])
    # First-class negative evidence: no clinical result exists for WRN.
    assert any(
        record["evidence_tier"] == "trial_registry_record"
        for record in payload["negative_evidence"]
    )


def test_alias_match_flags_known_and_names_the_canonical_entry() -> None:
    study = load_discovery_study(REAL_STUDY)
    payload = _card(study, "SKIC3", "PRESENT", "ABSENT", "ABSENT", "ABSENT").as_dict()
    assert payload["novelty_flag"] == "KNOWN"
    assert "TTC37" in payload["novelty_note"]
    assert "alias" in payload["novelty_note"]


def test_unmatched_gene_is_unchecked_novel_and_never_called_novel() -> None:
    study = load_discovery_study(REAL_STUDY)
    payload = _card(study, "SYNNOVEL1", "PRESENT", "ABSENT", "ABSENT", "ABSENT").as_dict()
    assert payload["novelty_flag"] == "UNCHECKED-NOVEL"
    assert payload["novelty_check_scope"] == NOVELTY_SCOPE
    assert "means NOT CHECKED, not novel" in payload["novelty_note"]
    assert "No novelty claim is made" in payload["novelty_note"]
    assert payload["literature_support"] == []


def test_cards_rank_by_layer_count_then_effect() -> None:
    study = load_discovery_study(REAL_STUDY)
    weak = _card(study, "WRN", "PRESENT", "ABSENT", "ABSENT", "ABSENT")
    strong = _card(study, "PELO", "PRESENT", "PRESENT", "ABSENT", "PRESENT")
    ranked = rank_cards([weak, strong], "crispr")
    assert [card.candidate_gene for card in ranked] == ["PELO", "WRN"]


def test_lineage_robustness_never_outranks_independent_corroboration() -> None:
    """An annotation cannot buy rank: agreement with the naive statistic on the
    SAME data must not tie with corroboration from an independent screen."""
    study = load_discovery_study(REAL_STUDY)
    # Only the lineage annotation is PRESENT beyond the primary hit.
    annotated = _card(study, "PELO", "PRESENT", "ABSENT", "ABSENT", "PRESENT")
    # Independent RNAi corroboration, no lineage robustness.
    corroborated = _card(study, "DHX9", "PRESENT", "PRESENT", "ABSENT", "ABSENT")
    assert annotated.evidence_layer_count == 1
    assert corroborated.evidence_layer_count == 2
    ranked = rank_cards([annotated, corroborated], "crispr")
    assert [card.candidate_gene for card in ranked] == ["DHX9", "PELO"]


# --- stages ------------------------------------------------------------------


def _fixture_cohort(matrix: pd.DataFrame, *, line_id_column: str) -> Any:
    instrument = LabelInstrument(
        name="synthetic",
        substitution="none",
        key_column="CCLE_ID",
        label_column="CCLE_MSI_call",
        msi_value="inferred-MSI",
        mss_value="inferred-MSS",
        excluded_values=["undetermined"],
        upstream_validation="synthetic",
        cross_check=None,
    )
    calls = (
        ["inferred-MSI"] * len(MSI_LINES)
        + ["inferred-MSS"] * len(MSS_LINES)
        + ["undetermined"] * len(OTHER_LINES)
    )
    labels = build_label_table(
        pd.DataFrame({"CCLE_ID": ALL_LINES, "CCLE_MSI_call": calls}), instrument
    )
    mapped = labels.frame.copy()
    mapped["model_id"] = [_model_id(line) for line in mapped["CCLE_ID"]]
    model = pd.DataFrame(
        {
            "ModelID": [_model_id(line) for line in ALL_LINES],
            "CCLEName": ALL_LINES,
            "OncotreeLineage": LINEAGES,
        }
    )
    return build_matrix_cohort(
        "crispr",
        mapped,
        key_column="CCLE_ID",
        line_id_column=line_id_column,
        matrix_line_ids=[str(value) for value in matrix.index],
        model=model,
        lineage_column="OncotreeLineage",
    )


def test_moderated_scan_recovers_the_planted_gene_and_drops_the_lineage_artifact(
    tmp_path: Path,
) -> None:
    rng = np.random.default_rng(11)
    _write_fixture_data(tmp_path, rng)
    matrix = pd.read_parquet(
        tmp_path / "processed" / "depmap" / "24q4" / "crispr_gene_effect.parquet"
    ).set_index("ModelID")
    cohort = _fixture_cohort(matrix, line_id_column="model_id")
    study = load_discovery_study(_write_study(tmp_path))
    scan = scan_arm_moderated(
        "crispr",
        matrix,
        cohort,
        study.guardrails.dependency,
        study.scan,
        display_name="fixture",
        score_units="fixture units",
        role="primary",
        layer=LAYER_CRISPR,
        ranking_note="fixture",
    )
    # The sparse gene fails the frozen coverage guardrails, so it never enters
    # the family — and it is still present in the stage's full naive table with
    # its exclusion reason, never silently dropped. That this table also reaches
    # DISK is a separate claim, asserted against the persisted artifact in
    # test_full_naive_scan_is_persisted_beside_the_family_table.
    assert SPARSE_GENE not in scan.family
    assert SPARSE_GENE in set(scan.naive.results["gene"])

    planted = scan.row("SYNNOVEL1")
    assert planted is not None
    assert bool(planted["moderated_hit"])
    assert planted["coefficient"] < 0
    assert planted["delta_class"] == "both"

    # The lineage-only gene is a naive hit that lineage adjustment removes.
    artifact = scan.row("SYNLINEAGE")
    assert artifact is not None
    assert bool(artifact["naive_hit"])
    assert not bool(artifact["moderated_hit"])
    assert artifact["delta_class"] == "naive_only"

    delta = moderated_naive_delta(scan)
    assert delta["n_hits_naive_only"] >= 1
    naive_only = {entry["symbol"]: entry for entry in delta["naive_only"]}
    assert "SYNLINEAGE" in naive_only
    assert "SYNNOVEL1" not in naive_only
    # Each delta entry carries its signed effect, so a reader of the list can
    # see the direction without opening the Parquet.
    assert naive_only["SYNLINEAGE"]["direction"] in {"negative", "positive"}
    assert naive_only["SYNLINEAGE"]["effect_source"] == "moderated coefficient"
    # The FDR denominator is the moderated tested count, not the family size.
    assert delta["n_moderated_tested"] == scan.n_moderated_tested
    assert (
        delta["n_moderated_tested"] + delta["n_untested_by_moderated_model"] == delta["family_size"]
    )


def test_support_rule_distinguishes_not_measured_from_failed(tmp_path: Path) -> None:
    rng = np.random.default_rng(12)
    _write_fixture_data(tmp_path, rng)
    study = load_discovery_study(_write_study(tmp_path))
    crispr_matrix = pd.read_parquet(
        tmp_path / "processed" / "depmap" / "24q4" / "crispr_gene_effect.parquet"
    ).set_index("ModelID")
    drive_matrix = pd.read_parquet(
        tmp_path / "processed" / "demeter2-v6" / "drive_gene_dep_scores.parquet"
    ).set_index("CCLE_ID")
    primary = scan_arm_moderated(
        "crispr",
        crispr_matrix,
        _fixture_cohort(crispr_matrix, line_id_column="model_id"),
        study.guardrails.dependency,
        study.scan,
        display_name="crispr",
        score_units="units",
        role="primary",
        layer=LAYER_CRISPR,
        ranking_note="fixture",
    )
    support = scan_arm_moderated(
        "drive",
        drive_matrix,
        _fixture_cohort(drive_matrix, line_id_column="CCLE_ID"),
        study.guardrails.dependency,
        study.scan,
        display_name="drive",
        score_units="units",
        role="support",
        layer=LAYER_RNAI,
        ranking_note="fixture",
    )
    selection = select_candidates(primary, {"drive": support}, study.candidate_criteria)
    candidates, disqualified = selection.candidates, selection.disqualified
    by_gene = {candidate.symbol: candidate for candidate in candidates}
    # Corroborated in DRIVE.
    assert by_gene["SYNNOVEL1"].support["drive"]["status"] == "SUPPORTED"
    # Never measured in DRIVE -> NOT-MEASURED, still a candidate.
    assert "SYNONLYCRISPR" in by_gene
    not_measured = by_gene["SYNONLYCRISPR"].support["drive"]
    assert not_measured["status"] == "NOT-MEASURED"
    assert "never a negative result" in not_measured["detail"]
    # Measured in DRIVE and failing -> disqualified, reported as negative evidence.
    assert "SYNFAIL" not in by_gene
    assert [row["gene"] for row in disqualified] == ["SYNFAIL"]
    assert disqualified[0]["failed_arms"] == ["drive"]
    # The funnel accounts for every primary-arm hit exactly once.
    funnel = selection.funnel
    assert (
        funnel["n_direction_discordant"]
        + funnel["n_disqualified_by_support_rule"]
        + funnel["n_candidates"]
        == funnel["n_moderated_hits"]
    )
    assert funnel["n_direction_discordant"] == len(selection.discordant)
    assert funnel["disqualified_genes"] == ["SYNFAIL"]


def test_prism_matrix_build_and_exact_target_mapping(tmp_path: Path) -> None:
    rng = np.random.default_rng(13)
    _write_fixture_data(tmp_path, rng)
    study = load_discovery_study(_write_study(tmp_path))
    dose_response = pd.read_parquet(tmp_path / "processed" / "prism-19q4" / "dose_response.parquet")
    matrix, meta, ledger = build_prism_auc_matrix(dose_response, study.prism)
    assert matrix.shape == (len(ALL_LINES), 3)
    assert ledger["screen_ids"] == ["HTS002"]
    assert ledger["n_compounds_with_target_annotation"] == 3
    assert "never imputed" in ledger["endpoint_note"]

    mapped = map_compound_targets(
        meta, ["SYNNOVEL1", "SYNONLYCRISPR", "WRN", "SYNOTHE"], compound_key="broad_core_id"
    )
    assert [entry["compound_id"] for entry in mapped["SYNNOVEL1"]] == ["BRD-SEL"]
    assert [entry["compound_id"] for entry in mapped["SYNONLYCRISPR"]] == ["BRD-INERT"]
    # Nothing in the fixture library targets WRN (as in the real 19Q4 library).
    assert mapped["WRN"] == []
    # Exact match only: 'SYNOTHE' must not match the target 'SYNOTHER'.
    assert mapped["SYNOTHE"] == []


def test_prism_rejects_an_unknown_screen_and_duplicate_curve_rows(tmp_path: Path) -> None:
    rng = np.random.default_rng(14)
    _write_fixture_data(tmp_path, rng)
    dose_response = pd.read_parquet(tmp_path / "processed" / "prism-19q4" / "dose_response.parquet")
    study = load_discovery_study(_write_study(tmp_path))
    bad_screen = load_discovery_study(
        _write_study(
            tmp_path,
            prism={**study.prism.model_dump(mode="json"), "screen_ids": ["MTS999"]},
        )
    )
    with pytest.raises(DiscoveryStageError, match="absent from this release"):
        build_prism_auc_matrix(dose_response, bad_screen.prism)
    duplicated = pd.concat([dose_response, dose_response.head(1)], ignore_index=True)
    with pytest.raises(DiscoveryStageError, match="never averaged across batches"):
        build_prism_auc_matrix(duplicated, study.prism)


# --- end-to-end pipeline -----------------------------------------------------


@pytest.fixture(scope="module")
def discovery_run(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Run the whole pipeline once on synthetic fixtures; reused by many tests."""
    tmp_path = tmp_path_factory.mktemp("discovery")
    data_root = tmp_path / "data"
    data_root.mkdir()
    _write_fixture_data(data_root, np.random.default_rng(20260817))
    study_path = _write_study(tmp_path)
    summary = run_discovery(study_path, data_root=data_root, runs_root=tmp_path / "runs", seed=99)
    payload = json.loads(summary.json_path.read_text(encoding="utf-8"))
    return {
        "summary": summary,
        "payload": payload,
        "report": summary.report_path.read_text(encoding="utf-8"),
    }


def test_pipeline_produces_a_run_with_the_standard_artifacts(
    discovery_run: dict[str, Any],
) -> None:
    summary = discovery_run["summary"]
    assert summary.run_id.endswith("-synthetic-discovery-001")
    assert summary.seed == 99
    for name in ("config.yaml", "metadata.json", "provenance.json", "report.md"):
        assert (summary.run_root / name).is_file()
    assert (summary.run_root / "results" / "discovery.json").is_file()
    for arm in ("crispr", "drive", "prism"):
        assert (summary.run_root / "results" / f"arm_{arm}_scan.parquet").is_file()
    # The frozen config records the seed override honestly.
    config = yaml.safe_load((summary.run_root / "config.yaml").read_text(encoding="utf-8"))
    assert config["resolved"]["seed_source"] == "cli-override"
    assert config["resolved"]["mode"] == "discovery"


def test_report_leads_with_the_discovery_banner_and_the_not_a_finding_statement(
    discovery_run: dict[str, Any],
) -> None:
    report = discovery_run["report"]
    assert DISCOVERY_BANNER in report.splitlines()[2]
    assert "What this report is not" in report
    assert "not a novelty claim" in report
    assert "not a treatment" in report
    assert "is not evidence of clinical activity" in report
    # The mandatory sections.
    for heading in (
        "## Methods",
        "## Cohort construction",
        "## Moderated vs naive scan",
        "## Permutation calibration",
        "## PRISM drug-sensitivity stage",
        "## Candidate hypothesis cards",
        "## Negative and absent evidence",
        "## Limitations",
        "## Reproduction",
    ):
        assert heading in report


def test_discovery_output_is_verdict_free(discovery_run: dict[str, Any]) -> None:
    report = discovery_run["report"]
    payload_text = json.dumps(discovery_run["payload"])
    for token in FORBIDDEN_TOKENS:
        assert token not in report, f"verdict vocabulary leaked into report.md: {token}"
        assert token not in payload_text, f"verdict vocabulary leaked into discovery.json: {token}"


def test_planted_gene_is_recovered_and_flagged_unchecked_novel(
    discovery_run: dict[str, Any],
) -> None:
    cards = {card["candidate_gene"]: card for card in discovery_run["payload"]["candidates"]}
    assert "SYNNOVEL1" in cards
    card = cards["SYNNOVEL1"]
    assert card["novelty_flag"] == "UNCHECKED-NOVEL"
    assert card["novelty_check_scope"] == NOVELTY_SCOPE
    assert card["status"] == "hypothesis"
    assert card["dependency_effect"]["arms"]["crispr"]["coefficient"] < 0
    # CRISPR + RNAi + drug link + lineage robustness all present here.
    assert card["evidence_layers_present"] == [
        LAYER_CRISPR,
        LAYER_RNAI,
        LAYER_DRUG,
        LAYER_LINEAGE,
    ]
    assert card["confidence"] == "evidence-layers-3-of-3"
    assert card["drug_sensitivity_score"]["n_compounds_selective"] == 1
    # The BY sensitivity result is stated per card, never left implicit.
    assert card["fdr_sensitivity"]["procedure"] == "benjamini_yekutieli"
    assert isinstance(card["fdr_sensitivity"]["passes"], bool)


def test_baseline_gene_is_recovered_and_flagged_known(discovery_run: dict[str, Any]) -> None:
    cards = {card["candidate_gene"]: card for card in discovery_run["payload"]["candidates"]}
    assert "WRN" in cards
    card = cards["WRN"]
    assert card["novelty_flag"] == "KNOWN"
    assert "must not be reported as a discovery" in card["novelty_note"]
    assert {record["key"] for record in card["literature_support"]} >= {"chan2019"}
    # Nothing in the fixture PRISM library targets WRN -> NOT-MEASURED, and
    # that is explicitly not a negative result.
    drug = next(layer for layer in card["evidence_layers"] if layer["layer"] == LAYER_DRUG)
    assert drug["status"] == "NOT-MEASURED"
    assert "not a negative result" in drug["detail"]


def test_every_card_displays_absent_layers_and_empty_tumor_evidence(
    discovery_run: dict[str, Any],
) -> None:
    for card in discovery_run["payload"]["candidates"]:
        assert len(card["evidence_layers"]) == 4
        assert card["tumor_evidence"] == []
        assert card["selectivity_score"] is None
        assert card["novelty_check_scope"] == NOVELTY_SCOPE
        statuses = {layer["status"] for layer in card["evidence_layers"]}
        assert statuses <= {"PRESENT", "ABSENT", "NOT-MEASURED"}
    # A candidate whose drug link was measured and negative must say so.
    cards = {card["candidate_gene"]: card for card in discovery_run["payload"]["candidates"]}
    drug = next(
        layer for layer in cards["SYNONLYCRISPR"]["evidence_layers"] if layer["layer"] == LAYER_DRUG
    )
    assert drug["status"] == "ABSENT"
    assert "NONE is selectively active" in drug["detail"]


def test_disqualified_hit_is_reported_as_negative_evidence(
    discovery_run: dict[str, Any],
) -> None:
    payload = discovery_run["payload"]
    genes = {card["candidate_gene"] for card in payload["candidates"]}
    assert "SYNFAIL" not in genes
    disqualified = payload["negative_evidence"]["disqualified_candidates"]
    assert [row["gene"] for row in disqualified] == ["SYNFAIL"]
    assert "SYNFAIL" in discovery_run["report"]
    assert payload["negative_evidence"]["pre_declared_absent"]


def test_moderated_vs_naive_delta_is_reported_per_arm(discovery_run: dict[str, Any]) -> None:
    delta = discovery_run["payload"]["moderated_vs_naive"]["crispr"]
    report = discovery_run["report"]
    assert delta["n_hits_naive_only"] >= 1
    assert "SYNLINEAGE" in {entry["symbol"] for entry in delta["naive_only"]}
    assert "| moderated only | naive only |" in report
    # The BH/BY denominator is printed beside the family size, not implied by it.
    assert "moderated tested (BH/BY denominator)" in report
    # Untested columns are their own bucket, never folded into naive_only.
    assert "Never estimable under the moderated model" in report
    # The lineage artifact never becomes a candidate.
    genes = {card["candidate_gene"] for card in discovery_run["payload"]["candidates"]}
    assert "SYNLINEAGE" not in genes


def test_permutation_calibration_is_seeded_and_reports_both_statistics(
    discovery_run: dict[str, Any],
) -> None:
    calibration = discovery_run["payload"]["permutation_calibration"]["crispr"]
    assert calibration["seed"] == 99
    assert calibration["n_iterations"] == 5
    assert "naive_shuffle" in calibration["full_family"]
    assert "lineage_preserving_shuffle" in calibration["full_family"]
    subsample = calibration["calibration_subsample"]
    assert subsample["naive_statistic"]["mean_n_hits"] >= 0.0
    assert subsample["moderated_statistic"]["mean_n_hits"] >= 0.0


def test_full_naive_scan_is_persisted_beside_the_family_table(
    discovery_run: dict[str, Any],
) -> None:
    """The family table cannot account for guardrail-excluded matrix columns.

    The second per-arm artifact can, and the report points at it — so the
    "nothing is dropped silently" claim is checked against a PERSISTED file,
    not against an in-memory object no reader can open.
    """
    summary = discovery_run["summary"]
    payload = discovery_run["payload"]
    for arm in payload["arms"].values():
        family_path = summary.run_root / arm["results_file"]
        naive_path = summary.run_root / arm["naive_full_results_file"]
        assert family_path.is_file()
        assert naive_path.is_file()
        naive = pd.read_parquet(naive_path)
        assert len(naive) == arm["n_matrix_genes"]
        assert "exclusion_reason" in naive.columns
        assert len(pd.read_parquet(family_path)) == arm["n_family"]
    # The guardrail-excluded gene is absent from the family table and PRESENT,
    # with its reason, in the persisted full naive table.
    crispr_family = pd.read_parquet(summary.run_root / payload["arms"]["crispr"]["results_file"])
    crispr_naive = pd.read_parquet(
        summary.run_root / payload["arms"]["crispr"]["naive_full_results_file"]
    )
    assert SPARSE_GENE not in set(crispr_family["gene"])
    sparse_row = crispr_naive.loc[crispr_naive["gene"] == SPARSE_GENE].iloc[0]
    assert not bool(sparse_row["tested"])
    assert sparse_row["exclusion_reason"]
    assert payload["arms"]["crispr"]["naive_full_results_file"] in discovery_run["report"]


def test_stages_checkpoint_into_intermediate(discovery_run: dict[str, Any]) -> None:
    """A late failure must not discard hours of completed work."""
    intermediate = discovery_run["summary"].run_root / "intermediate"
    for arm in ("crispr", "drive", "prism"):
        assert (intermediate / f"arm_{arm}_moderated.parquet").is_file()
        assert (intermediate / f"arm_{arm}_naive_full.parquet").is_file()
        assert (intermediate / f"calibration_{arm}.json").is_file()
    calibration = json.loads((intermediate / "calibration_crispr.json").read_text(encoding="utf-8"))
    assert calibration["arm"] == "crispr"


def test_regression_gate_is_recorded_before_the_candidates(
    discovery_run: dict[str, Any],
) -> None:
    """A gate that leaves no artifact cannot fail a future run."""
    gate = discovery_run["payload"]["regression_gate"]
    report = discovery_run["report"]
    assert gate["gene"] == "WRN"
    assert gate["passed"] is True
    for arm in ("crispr", "drive"):
        assert gate["per_arm"][arm]["rank_by_q_bh"] == 1
        assert gate["per_arm"][arm]["rank_by_abs_effect"] == 1
    assert "## Regression gate" in report
    assert report.index("## Regression gate") < report.index("## Candidate hypothesis cards")


def test_candidate_funnel_and_by_sensitivity_are_stated(
    discovery_run: dict[str, Any],
) -> None:
    payload = discovery_run["payload"]
    funnel = payload["candidate_funnel"]
    assert (
        funnel["n_direction_discordant"]
        + funnel["n_disqualified_by_support_rule"]
        + funnel["n_candidates"]
        == funnel["n_moderated_hits"]
    )
    assert "Funnel from primary-arm hits to cards" in discovery_run["report"]
    summary = payload["fdr_sensitivity_summary"]
    assert summary["n_candidates_failing_by"] == len(summary["candidates_failing_by"])
    assert "Pre-registered BY sensitivity result" in discovery_run["report"]


def test_lineage_robustness_is_shown_but_never_counted(
    discovery_run: dict[str, Any],
) -> None:
    for card in discovery_run["payload"]["candidates"]:
        assert LAYER_LINEAGE not in card["evidence_layers_counted"]
        assert LAYER_LINEAGE not in card["evidence_layers_present_counted"]
        assert LAYER_LINEAGE in {entry["layer"] for entry in card["evidence_layer_annotations"]}
        assert card["evidence_layer_count"] == len(card["evidence_layers_present_counted"])
        assert card["evidence_layer_count"] <= 3
    assert "ANNOTATION, not counted" in discovery_run["report"]


def test_pre_registration_status_is_recorded_honestly(
    discovery_run: dict[str, Any],
) -> None:
    pre_registration = discovery_run["payload"]["pre_registration"]
    # The synthetic study is written to a temp dir, so it is necessarily
    # untracked — and the report must say so rather than imply a frozen file.
    assert pre_registration["status"] == "UNCOMMITTED"
    assert "PRE-REGISTRATION UNVERIFIABLE" in pre_registration["declaration"]
    assert pre_registration["study_sha256"]
    assert "## Pre-registration status" in discovery_run["report"]
    assert "per-CALENDAR-DAY sequence" in discovery_run["report"]


def test_provenance_chain_ends_in_hypotheses_not_verdicts(
    discovery_run: dict[str, Any],
) -> None:
    summary = discovery_run["summary"]
    chain = ProvenanceChain.from_json(summary.run_root / "provenance.json")
    chain.validate()
    kinds = [record.kind for record in chain.records()]
    assert "source_dataset" in kinds
    assert "imported_artifact" in kinds
    assert "analysis" in kinds
    assert "hypothesis" in kinds
    hypotheses = [record for record in chain.records() if record.kind == "hypothesis"]
    assert len(hypotheses) == len(summary.cards)
    assert all("not a finding" in record.description for record in hypotheses)
    # Every card points back at its own provenance record.
    for card in summary.cards:
        assert card.provenance
        assert card.provenance[0] in {record.id for record in hypotheses}


def test_run_is_deterministic_for_a_fixed_seed(tmp_path: Path) -> None:
    """Two runs of the same study on the same data give identical science.

    Only the run identity varies: the run id, the reproduction block (which
    records the invocation) and the per-record provenance UUIDs, which are
    fresh per run by design. Every statistic, layer, flag and count must match.
    """
    payloads = []
    for index in range(2):
        root = tmp_path / f"run{index}"
        data_root = root / "data"
        data_root.mkdir(parents=True)
        _write_fixture_data(data_root, np.random.default_rng(7))
        summary = run_discovery(
            _write_study(root), data_root=data_root, runs_root=root / "runs", seed=5
        )
        payload = json.loads(summary.json_path.read_text(encoding="utf-8"))
        for key in ("run_id", "reproduction"):
            payload.pop(key, None)
        # The pre-registration block records WHERE the study file lived, which
        # is per-invocation by construction; its scientific content is not.
        payload["pre_registration"]["study_file"] = "<path>"
        for card in payload["candidates"]:
            card["provenance"] = []
        payloads.append(json.dumps(payload, sort_keys=True))
    assert payloads[0] == payloads[1]
