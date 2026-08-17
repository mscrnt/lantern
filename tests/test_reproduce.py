"""Tests for the reproduction-study system (config, cohorts, verdicts, pipeline).

All fixtures are tiny SYNTHETIC constructions mimicking the verified real
schemas — SYNTHETIC TEST DATA, NOT BIOLOGICAL EVIDENCE. No network, no GPU,
no real data files. The end-to-end test runs the full pipeline on planted
synthetic data through a synthetic study YAML.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
import yaml

from lantern.provenance import ProvenanceChain, sha256_file
from lantern.reproduce import (
    ConcordanceHaltError,
    ReproductionError,
    StudyConfigError,
    evaluate_targets,
    load_study,
    run_reproduction,
)
from lantern.reproduce.cohort import (
    CohortError,
    anomaly_counts,
    build_hotspot_label_table,
    build_label_table,
    map_labels_to_model_ids,
    matrix_missing_label_step,
)
from lantern.reproduce.config import (
    Guardrails,
    HotspotLabelInstrument,
    LabelInstrument,
    VerdictTarget,
)
from lantern.reproduce.stages import (
    ArmScan,
    ConcordanceResult,
    CrossReleaseResult,
    StageError,
    cross_release_concordance,
    resolve_gene_column,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
REAL_STUDY = REPO_ROOT / "studies" / "wrn-msi-chan2019.yaml"
REAL_KRAS_STUDY = REPO_ROOT / "studies" / "kras-oncogene-addiction-meyers2017.yaml"
REAL_26Q1_STUDY = REPO_ROOT / "studies" / "wrn-msi-26q1-crosscheck.yaml"

GENE1 = "SYNGENE1 (101)"
GENE2 = "SYNGENE2 (102)"
CTRL1 = "SYNCTRL1 (103)"
CTRL2 = "SYNCTRL2 (104)"
SPARSE = "SYNSPARSE (105)"
FEW = "SYNFEW (106)"
ABSENT = "SYNABSENT (107)"

MSI_LINES = [f"SYN{i:02d}_GI" for i in range(1, 9)]  # 8 MSI
MSS_LINES = [f"SYN{i:02d}_GI" for i in range(9, 18)]  # 9 MSS
OTHER_LINES = ["SYN18_GI", "SYN19_GI", "SYN20_GI"]  # indeterminate x2, NA x1
ALL_LINES = MSI_LINES + MSS_LINES + OTHER_LINES
CONFLICT_LINE = "SYN16_GI"  # Ghandi and CCLEName joins disagree
FALLBACK_LINE = "SYN17_GI"  # absent from Ghandi; CCLEName fallback


def _instrument() -> LabelInstrument:
    return LabelInstrument(
        name="synthetic labels",
        substitution="none",
        key_column="CCLE_ID",
        label_column="CCLE_MSI",
        msi_value="MSI",
        mss_value="MSS",
        excluded_values=["indeterminate", "NA"],
        upstream_validation="synthetic upstream table",
        cross_check=None,
    )


def _guardrails(**overrides: Any) -> Guardrails:
    params: dict[str, Any] = {
        "min_models_per_arm": 3,
        "max_missing_fraction_per_arm": 0.2,
        "hit_q_threshold": 0.05,
        "hit_min_abs_mean_difference": 0.2,
        "confidence_level": 0.95,
        "ranking_note": "effect primary, q secondary",
    }
    params.update(overrides)
    return Guardrails.model_validate(params)


def _label_frame() -> pd.DataFrame:
    labels = ["MSI"] * 8 + ["MSS"] * 9 + ["indeterminate", "indeterminate", "NA"]
    return pd.DataFrame(
        {
            "CCLE_ID": ALL_LINES,
            "CCLE_MSI": labels,
            "SCORE": [-1.0] * 8 + [0.0] * 8 + [np.nan] + [0.1, 0.2, np.nan],
        }
    )


# --- real study config -------------------------------------------------------


def test_real_study_yaml_loads_and_encodes_the_contract() -> None:
    study = load_study(REAL_STUDY)
    assert study.study_id == "wrn-msi-chan2019"
    assert sorted(study.arms) == ["crispr", "drive"]
    # Verbatim claim and citation.
    assert "top preferential dependency in MSI" in study.claim.verbatim
    chan = study.citations[study.claim.citation_key]
    assert chan.doi == "10.1038/s41586-019-1102-x"
    assert chan.pmid == "30971823"
    assert study.claim.published_cohorts["crispr"].n_msi == 32
    assert study.claim.published_cohorts["crispr"].n_mss == 412
    assert study.claim.published_cohorts["drive"].n_msi == 34
    assert study.claim.published_cohorts["drive"].n_mss == 327
    # Frozen guardrails.
    g = study.guardrails
    assert (g.min_models_per_arm, g.max_missing_fraction_per_arm) == (10, 0.2)
    assert (g.hit_q_threshold, g.hit_min_abs_mean_difference) == (0.05, 0.2)
    # Battery.
    assert study.falsification.permutations.n_iterations == 1000
    assert study.falsification.permutations.lineage_preserving is True
    assert study.falsification.expected_top_gene == "WRN"
    assert set(study.falsification.negative_controls) == {"BLM", "RECQL", "RECQL4", "RECQL5"}
    assert study.falsification.restricted.family.always_include == [
        "WRN",
        "RPL22L1",
        "BLM",
        "RECQL",
        "RECQL5",
    ]
    # Lineage mapping read from the real Model.csv values.
    assert study.lineage_mapping.values == {
        "colorectal": "Bowel",
        "endometrial": "Uterus",
        "gastric": "Esophagus/Stomach",
        "ovarian": "Ovary/Fallopian Tube",
    }
    # Declared deltas cover data version, statistic, and scope — including the
    # two pre-registered rows from the proposal's section-2 delta table.
    assert {d.delta_class for d in study.declared_deltas} == {
        "data_version",
        "statistic",
        "scope",
    }
    assert any(
        d.delta_class == "statistic" and "not comparable in principle" in d.description
        for d in study.declared_deltas
    )
    assert any(
        d.delta_class == "scope" and d.arm == "crispr" and "RECQL4" in d.description
        for d in study.declared_deltas
    )
    # The data_version delta is scoped to the crispr arm ONLY; Arm B has none,
    # so its cohort note must attribute differences to per-gene missingness.
    assert all(d.arm == "crispr" for d in study.declared_deltas if d.delta_class == "data_version")
    assert study.arms["crispr"].published_cohort_note is not None
    drive_note = study.arms["drive"].published_cohort_note
    assert drive_note is not None
    assert "not a data delta" in drive_note
    # Verified Figshare article title (not "DEMETER2 Data v6").
    assert study.citations["demeter2-v6"].text.startswith("DEMETER2 data (v6)")
    # Verdict targets: the contract's fixed set.
    ids = [t.target_id for t in study.verdict_targets]
    assert "wrn-top-crispr" in ids and "wrn-top-drive" in ids
    assert "rpl22l1-second-crispr" in ids
    assert "drive-per-line-concordance" in ids
    assert "ms-deletion-correlation" in ids and "behan2019-corroboration" in ids
    # The DRIVE concordance halts below 0.99 (same data version).
    drive_check = next(c for c in study.concordance if c.arm == "drive")
    assert drive_check.halt_below_pearson == 0.99
    crispr_check = next(c for c in study.concordance if c.arm == "crispr")
    assert crispr_check.halt_below_pearson is None
    assert len(study.limitations) >= 3
    assert len(study.negative_untested) >= 3


def test_study_config_cross_validation_rejects_bad_references(tmp_path: Path) -> None:
    raw = yaml.safe_load(REAL_STUDY.read_text(encoding="utf-8"))
    raw["declared_deltas"][0]["arm"] = "nonexistent-arm"
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(StudyConfigError, match="unknown arm"):
        load_study(bad)

    raw = yaml.safe_load(REAL_STUDY.read_text(encoding="utf-8"))
    raw["falsification"]["restricted"]["lineages"].append("unmapped-lineage")
    bad.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(StudyConfigError, match="missing from lineage_mapping"):
        load_study(bad)

    raw = yaml.safe_load(REAL_STUDY.read_text(encoding="utf-8"))
    raw["verdict_targets"][0].pop("expected_rank")
    bad.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(StudyConfigError, match="requires fields"):
        load_study(bad)


def test_verdict_target_kind_validation() -> None:
    with pytest.raises(ValueError, match="requires fields"):
        VerdictTarget(
            target_id="x",
            kind="untestable",
            description="d",
            published="p",
        )


# --- cohort construction -----------------------------------------------------


def test_build_label_table_counts_and_excludes() -> None:
    labels = build_label_table(_label_frame(), _instrument())
    assert labels.label_counts == {"MSI": 8, "MSS": 9, "indeterminate": 2, "NA": 1}
    assert len(labels.frame) == 17
    assert int(labels.frame["is_msi"].sum()) == 8
    exclusion_step = next(s for s in labels.steps if s.step == "label-exclusions")
    assert exclusion_step.counts == {"indeterminate": 2, "NA": 1, "total_excluded": 3}


def test_build_label_table_rejects_unexpected_label_values() -> None:
    frame = _label_frame()
    frame.loc[0, "CCLE_MSI"] = "MYSTERY"
    with pytest.raises(CohortError, match="MYSTERY"):
        build_label_table(frame, _instrument())


def test_map_labels_accounts_conflict_fallback_and_unmapped() -> None:
    labels = build_label_table(_label_frame(), _instrument())
    ghandi = pd.DataFrame(
        {
            "CCLE_ID": [line for line in ALL_LINES if line != FALLBACK_LINE],
            "depMapID": [
                f"ACH-{i:06d}" for i, line in enumerate(ALL_LINES, start=1) if line != FALLBACK_LINE
            ],
        }
    )
    model_rows = []
    for i, line in enumerate(ALL_LINES, start=1):
        if line == CONFLICT_LINE:
            model_rows.append({"ModelID": "ACH-000116", "CCLEName": line})
        else:
            model_rows.append({"ModelID": f"ACH-{i:06d}", "CCLEName": line})
    model = pd.DataFrame(model_rows)

    mapped, steps = map_labels_to_model_ids(labels, ghandi, model)
    counts = next(s for s in steps if s.step == "modelid-join").counts
    assert counts["conflicts_excluded"] == 1
    assert counts["ccle_name_fallback"] == 1  # FALLBACK_LINE via CCLEName
    assert counts["unmapped_excluded"] == 0
    assert counts["stale_model_id_excluded"] == 0
    assert counts["mapped"] == 16
    assert CONFLICT_LINE not in set(mapped["CCLE_ID"])
    assert mapped.loc[mapped["CCLE_ID"] == FALLBACK_LINE, "model_id"].iloc[0] == "ACH-000017"
    conflict_step = next(s for s in steps if s.step == "modelid-join-conflicts")
    assert CONFLICT_LINE in conflict_step.detail


def test_map_labels_excludes_stale_model_ids_separately() -> None:
    """A Ghandi depMapID absent from Model.csv is a STALE id, not an unscreened line."""
    labels = build_label_table(_label_frame(), _instrument())
    stale_line = MSS_LINES[0]
    ghandi = pd.DataFrame(
        {
            "CCLE_ID": [line for line in ALL_LINES if line != FALLBACK_LINE],
            "depMapID": [
                "ACH-999999" if line == stale_line else f"ACH-{i:06d}"
                for i, line in enumerate(ALL_LINES, start=1)
                if line != FALLBACK_LINE
            ],
        }
    )
    model_rows = []
    for i, line in enumerate(ALL_LINES, start=1):
        if line == stale_line:
            continue  # its stale id and CCLEName are both absent from the release
        model_id = "ACH-000116" if line == CONFLICT_LINE else f"ACH-{i:06d}"
        model_rows.append({"ModelID": model_id, "CCLEName": line})
    model = pd.DataFrame(model_rows)

    mapped, steps = map_labels_to_model_ids(labels, ghandi, model)
    counts = next(s for s in steps if s.step == "modelid-join").counts
    assert counts["stale_model_id_excluded"] == 1
    assert counts["ghandi_only"] == 1  # the stale line resolved via Ghandi only
    assert counts["conflicts_excluded"] == 1
    assert counts["mapped"] == 15
    assert stale_line not in set(mapped["CCLE_ID"])
    stale_step = next(s for s in steps if s.step == "modelid-join-stale")
    assert stale_line in stale_step.detail


def test_anomaly_counts_split_by_label() -> None:
    labels = build_label_table(_label_frame(), _instrument())
    assert anomaly_counts(labels, "SCORE") == {"n_msi": 8, "n_mss": 8}


# --- mechanical verdicts -----------------------------------------------------


def _fake_scan(rows: list[dict[str, Any]], arm_id: str = "crispr") -> ArmScan:
    columns = [
        "gene",
        "n_msi",
        "n_mss",
        "tested",
        "exclusion_reason",
        "mean_difference",
        "hedges_g",
        "q_value",
        "is_hit",
        "rank_by_effect",
        "rank_by_q",
    ]
    frame = pd.DataFrame(rows, columns=columns)
    return ArmScan(
        arm_id=arm_id,
        results=frame,
        n_msi=10,
        n_mss=20,
        n_genes=len(frame),
        n_tested=int(frame["tested"].sum()),
        n_hits=int(frame["is_hit"].sum()),
        tested_columns=list(frame.loc[frame["tested"], "gene"]),
        matrix_values=np.zeros((30, len(frame))),
        is_msi=np.zeros(30, dtype=bool),
        lineages=["x"] * 30,
    )


def _gene(
    gene: str,
    *,
    tested: bool = True,
    reason: str | None = None,
    diff: float = -1.0,
    g: float = -2.0,
    q: float = 1e-6,
    hit: bool = True,
    rank_effect: int | None = 1,
    rank_q: int | None = 1,
) -> dict[str, Any]:
    return {
        "gene": gene,
        "n_msi": 10,
        "n_mss": 20,
        "tested": tested,
        "exclusion_reason": reason,
        "mean_difference": diff,
        "hedges_g": g,
        "q_value": q,
        "is_hit": hit,
        "rank_by_effect": rank_effect,
        "rank_by_q": rank_q,
    }


def _target(kind: str, **overrides: Any) -> VerdictTarget:
    base: dict[str, Any] = {
        "target_id": overrides.pop("target_id", "t1"),
        "kind": kind,
        "description": "d",
        "published": "p",
    }
    if kind in ("rank_primary", "rank_by_q"):
        base.update(arm="crispr", gene="SYNGENE1", expected_rank=1, expected_direction="negative")
    elif kind == "direction_hit":
        base.update(arm="crispr", gene="SYNGENE1", expected_direction="negative")
    elif kind == "negative_control":
        base.update(arm="crispr", gene="SYNGENE1")
    elif kind == "per_line_concordance":
        base.update(
            arm="crispr", gene="SYNGENE1", min_pearson=0.99, max_mean_abs_diff=0.05, min_n=10
        )
    elif kind == "cross_release_concordance":
        base.update(
            arm="crispr",
            gene="SYNGENE1",
            target_class="internal-control",
            min_pearson=0.9,
            weak_min_pearson=0.7,
            min_n=10,
        )
    elif kind == "effect_stability":
        base.update(
            arm="crispr",
            gene="SYNGENE1",
            target_class="internal-control",
            reference_mean_difference=-1.0,
            tolerance_fraction=0.5,
            expected_rank=1,
            weak_max_rank=5,
            expected_direction="negative",
        )
    elif kind == "restricted_direction":
        base.update(arm="crispr", gene="SYNGENE1", expected_direction="negative")
    elif kind == "untestable":
        base.update(reason="pre-declared untestable")
    base.update(overrides)
    return VerdictTarget.model_validate(base)


def _evaluate_one(
    target: VerdictTarget,
    *,
    scan: ArmScan | None = None,
    concordance: ConcordanceResult | None = None,
    restricted: dict[str, Any] | None = None,
    cross_release: CrossReleaseResult | None = None,
) -> str:
    results = evaluate_targets(
        [target],
        _guardrails(),
        scans={"crispr": scan} if scan is not None else {},
        concordances=({("crispr", "SYNGENE1"): concordance} if concordance is not None else {}),
        restricted={"crispr": restricted} if restricted is not None else {},
        cross_release=(
            {("crispr", "SYNGENE1"): cross_release} if cross_release is not None else {}
        ),
    )
    return results[0].verdict


def test_verdict_rank_primary_reproduced_direction() -> None:
    scan = _fake_scan([_gene(GENE1)])
    assert _evaluate_one(_target("rank_primary"), scan=scan) == "REPRODUCED-DIRECTION"


def test_verdict_rank_primary_attenuated_when_hit_but_wrong_rank() -> None:
    scan = _fake_scan(
        [_gene(GENE2, rank_effect=1, rank_q=2), _gene(GENE1, rank_effect=2, rank_q=1)]
    )
    assert _evaluate_one(_target("rank_primary"), scan=scan) == "ATTENUATED"


def test_verdict_rank_primary_attenuated_when_significant_but_below_effect_floor() -> None:
    scan = _fake_scan([_gene(GENE1, diff=-0.1, q=0.01, hit=False, rank_effect=None)])
    assert _evaluate_one(_target("rank_primary"), scan=scan) == "ATTENUATED"


def test_verdict_rank_primary_discordant_on_wrong_direction() -> None:
    scan = _fake_scan([_gene(GENE1, diff=+1.0, g=2.0)])
    assert _evaluate_one(_target("rank_primary"), scan=scan) == "DISCORDANT"


def test_verdict_rank_primary_untestable_when_absent_or_untested() -> None:
    scan_absent = _fake_scan([_gene(GENE2)])
    assert _evaluate_one(_target("rank_primary"), scan=scan_absent) == "UNTESTABLE"
    scan_untested = _fake_scan(
        [
            _gene(
                GENE1,
                tested=False,
                reason="insufficient_n",
                q=float("nan"),
                hit=False,
                rank_effect=None,
                rank_q=None,
            )
        ]
    )
    assert _evaluate_one(_target("rank_primary"), scan=scan_untested) == "UNTESTABLE"


def test_verdict_rank_by_q_uses_q_ranking() -> None:
    scan = _fake_scan(
        [_gene(GENE1, rank_effect=2, rank_q=1), _gene(GENE2, rank_effect=1, rank_q=2)]
    )
    assert _evaluate_one(_target("rank_by_q"), scan=scan) == "REPRODUCED-DIRECTION"
    assert (
        _evaluate_one(_target("rank_by_q", gene="SYNGENE2", expected_rank=1), scan=scan)
        == "ATTENUATED"
    )


def _concordance(n: int = 300, pearson: float = 0.999, mad: float = 0.001) -> ConcordanceResult:
    return ConcordanceResult(
        arm_id="crispr",
        gene="SYNGENE1",
        chan_column="COL",
        n=n,
        pearson=pearson,
        spearman=pearson,
        mean_abs_diff=mad,
        max_abs_diff=mad * 2,
        ours=np.zeros(1),
        published=np.zeros(1),
    )


def test_verdict_concordance_all_branches() -> None:
    target = _target("per_line_concordance")
    assert _evaluate_one(target, concordance=_concordance()) == "REPRODUCED-MAGNITUDE"
    assert _evaluate_one(target, concordance=_concordance(mad=0.3)) == "ATTENUATED"
    assert _evaluate_one(target, concordance=_concordance(pearson=0.5)) == "DISCORDANT"
    assert _evaluate_one(target, concordance=_concordance(n=5)) == "UNTESTABLE"


def test_verdict_restricted_all_branches() -> None:
    target = _target("restricted_direction")

    def payload(diff: float, q: float, tested: bool = True) -> dict[str, Any]:
        return {
            "results": [
                {
                    "gene": GENE1,
                    "n_msi": 6,
                    "n_mss": 5,
                    "tested": tested,
                    "mean_difference": diff,
                    "hedges_g": -1.0,
                    "p_value": q / 2,
                    "q_value_family": q,
                }
            ]
        }

    assert _evaluate_one(target, restricted=payload(-1.0, 0.001)) == "REPRODUCED-DIRECTION"
    assert _evaluate_one(target, restricted=payload(-1.0, 0.5)) == "ATTENUATED"
    assert _evaluate_one(target, restricted=payload(+1.0, 0.001)) == "DISCORDANT"
    assert _evaluate_one(target, restricted={"results": [], "untestable_reason": "tiny"}) == (
        "UNTESTABLE"
    )


def test_internal_control_targets_use_direction_vocabulary() -> None:
    """ADR-0012: same branch logic, DIRECTION-* labels, never REPRODUCED-*."""

    def payload(diff: float, q: float) -> dict[str, Any]:
        return {
            "results": [
                {
                    "gene": GENE1,
                    "n_msi": 6,
                    "n_mss": 5,
                    "tested": True,
                    "mean_difference": diff,
                    "hedges_g": -1.0,
                    "p_value": q / 2,
                    "q_value_family": q,
                }
            ]
        }

    target = _target("restricted_direction", target_class="internal-control")
    assert _evaluate_one(target, restricted=payload(-1.0, 0.001)) == "DIRECTION-HOLDS"
    assert _evaluate_one(target, restricted=payload(-1.0, 0.5)) == "DIRECTION-WEAK"
    assert _evaluate_one(target, restricted=payload(+1.0, 0.001)) == "DIRECTION-FAILS"
    assert (
        _evaluate_one(target, restricted={"results": [], "untestable_reason": "tiny"})
        == "UNTESTABLE"
    )
    # direction_hit and rank kinds honor the class too.
    scan = _fake_scan([_gene(GENE1)])
    assert (
        _evaluate_one(_target("direction_hit", target_class="internal-control"), scan=scan)
        == "DIRECTION-HOLDS"
    )
    assert (
        _evaluate_one(_target("rank_primary", target_class="internal-control"), scan=scan)
        == "DIRECTION-HOLDS"
    )
    # The criterion is stated in the internal vocabulary and cites ADR-0012.
    result = evaluate_targets(
        [target],
        _guardrails(),
        scans={},
        concordances={},
        restricted={"crispr": payload(-1.0, 0.001)},
    )[0]
    assert result.target_class == "internal-control"
    # No REPRODUCED-* outcome is offered; the vocabulary note may NAME it only
    # to say it is reserved.
    assert "REPRODUCED-DIRECTION if" not in result.criterion
    assert "DIRECTION-HOLDS if" in result.criterion
    assert "ADR-0012" in result.criterion
    assert result.as_dict()["target_class"] == "internal-control"
    # Published-claim targets are untouched (vocabulary and criterion).
    published = evaluate_targets(
        [_target("direction_hit")],
        _guardrails(),
        scans={"crispr": scan},
        concordances={},
        restricted={},
    )[0]
    assert published.verdict == "REPRODUCED-DIRECTION"
    assert published.target_class == "published-claim"
    assert "ADR-0012" not in published.criterion


def test_internal_control_forbidden_for_per_line_concordance() -> None:
    with pytest.raises(ValueError, match="internal-control"):
        _target("per_line_concordance", target_class="internal-control")


def test_verdict_untestable_kind_is_always_untestable() -> None:
    result = evaluate_targets(
        [_target("untestable")], _guardrails(), scans={}, concordances={}, restricted={}
    )[0]
    assert result.verdict == "UNTESTABLE"
    assert result.observed["reason"] == "pre-declared untestable"


def test_resolve_gene_column_exact_symbol_prefix() -> None:
    columns = [GENE1, GENE2, "SYNGENE1B (999)"]
    assert resolve_gene_column(columns, "SYNGENE1") == GENE1
    assert resolve_gene_column(columns, "SYNGENE1B") == "SYNGENE1B (999)"
    assert resolve_gene_column(columns, "NOPE") is None


# --- end-to-end pipeline on synthetic fixtures -------------------------------


def _write_fixture_data(data_root: Path, rng: np.random.Generator) -> None:
    """Write processed Parquet fixtures mimicking the verified adapter outputs."""
    n_msi, n_mss = len(MSI_LINES), len(MSS_LINES)

    def col(msi_mean: float, mss_mean: float, other_mean: float = 0.0) -> np.ndarray:  # type: ignore[type-arg]
        return np.concatenate(
            [
                rng.normal(msi_mean, 0.05, n_msi),
                rng.normal(mss_mean, 0.05, n_mss),
                rng.normal(other_mean, 0.05, len(OTHER_LINES)),
            ]
        )

    gene1 = col(-1.5, -0.05, -0.3)
    gene2 = col(-0.65, -0.05)
    ctrl1 = col(0.0, 0.0)
    ctrl2 = col(0.0, 0.0)
    sparse = col(0.0, 0.0)
    sparse[[0, 1, 2]] = np.nan  # 3/8 MSI missing -> excess_missing
    few = col(0.0, 0.0)
    few[[0, 1, 2, 3, 4, 5]] = np.nan  # only 2 MSI values -> insufficient_n

    # Model metadata: SYN16 maps to a DIFFERENT ModelID than Ghandi claims.
    model_rows = []
    lineages = (
        ["Bowel"] * 4
        + ["Uterus"] * 2
        + ["Lung"] * 2  # MSI
        + ["Bowel"] * 3
        + ["Uterus"] * 2
        + ["Lung"] * 4  # MSS
        + ["Lung"] * 3  # other
    )
    for i, line in enumerate(ALL_LINES, start=1):
        model_id = "ACH-000116" if line == CONFLICT_LINE else f"ACH-{i:06d}"
        model_rows.append(
            {"ModelID": model_id, "CCLEName": line, "OncotreeLineage": lineages[i - 1]}
        )
    model = pd.DataFrame(model_rows)
    depmap_dir = data_root / "processed" / "depmap" / "24q4"
    depmap_dir.mkdir(parents=True)
    model.to_parquet(depmap_dir / "model.parquet", index=False)

    # CRISPR matrix: model ids for SYN01..15 and SYN17 (no conflict line).
    crispr_lines = [line for line in MSI_LINES + MSS_LINES if line != CONFLICT_LINE]
    crispr_ids = [f"ACH-{ALL_LINES.index(line) + 1:06d}" for line in crispr_lines]
    keep = [ALL_LINES.index(line) for line in crispr_lines]
    crispr = pd.DataFrame(
        {
            "ModelID": crispr_ids,
            GENE1: gene1[keep],
            GENE2: gene2[keep],
            CTRL1: ctrl1[keep],
            CTRL2: ctrl2[keep],
            SPARSE: sparse[keep],
            FEW: few[keep],
        }
    )
    crispr.to_parquet(depmap_dir / "crispr_gene_effect.parquet", index=False)

    signatures = pd.DataFrame(
        {
            "ModelID": crispr_ids,
            "MSIScore": [40.0 + i for i in range(n_msi)] + [3.0] * (len(crispr_ids) - n_msi),
        }
    )
    signatures.to_parquet(depmap_dir / "omics_signatures.parquet", index=False)

    # DRIVE matrix: keyed by CCLE_ID, all 20 lines, includes the absent-gene analog.
    drive_dir = data_root / "processed" / "demeter2-v6"
    drive_dir.mkdir(parents=True)
    drive = pd.DataFrame(
        {
            "CCLE_ID": ALL_LINES,
            GENE1: gene1,
            GENE2: gene2,
            CTRL1: ctrl1,
            CTRL2: ctrl2,
            ABSENT: ctrl2 + 0.01,
        }
    )
    drive.to_parquet(drive_dir / "drive_gene_dep_scores.parquet", index=False)

    # Label instrument: published per-line scores for concordance.
    msi_dir = data_root / "processed" / "msi-labels"
    msi_dir.mkdir(parents=True)
    ceres = np.full(len(ALL_LINES), np.nan)
    for line in crispr_lines:
        idx = ALL_LINES.index(line)
        ceres[idx] = gene1[idx] + float(rng.normal(0.0, 0.02))
    chan = pd.DataFrame(
        {
            "CCLE_ID": ALL_LINES,
            "CCLE_MSI": ["MSI"] * n_msi + ["MSS"] * n_mss + ["indeterminate"] * 2 + ["NA"],
            "CRISPR_WRN_CERES": ceres,
            "DRIVE_WRN_D2": gene1,  # byte-identical to our drive scores
        }
    )
    chan.to_parquet(msi_dir / "chan2019_supp_t1.parquet", index=False)

    ghandi = pd.DataFrame(
        {
            "CCLE_ID": [line for line in ALL_LINES if line != FALLBACK_LINE],
            "depMapID": [
                f"ACH-{i:06d}" for i, line in enumerate(ALL_LINES, start=1) if line != FALLBACK_LINE
            ],
        }
    )
    ghandi.to_parquet(msi_dir / "ghandi2019_msi_calls.parquet", index=False)


def _synthetic_study_dict() -> dict[str, Any]:
    citation = {
        "text": "Synthetic fixture claim (SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE).",
        "verified_at_url": "fixture://synthetic",
    }
    return {
        "schema_version": 1,
        "study_id": "wrn-msi-synthetic-e2e",
        "slug": "wrn-msi-synthetic-e2e",
        "title": "Synthetic end-to-end reproduction exercise",
        "seed": 4242,
        "claim": {
            "verbatim": "SYNGENE1 is the top planted dependency in synthetic MSI lines.",
            "citation_key": "fixture",
            "figure": "Fig. 0",
            "published_cohorts": {
                "crispr": {"n_msi": 8, "n_mss": 8},
                "drive": {"n_msi": 8, "n_mss": 9},
            },
        },
        "citations": {"fixture": citation},
        "declared_deltas": [
            {
                "delta_class": "statistic",
                "arm": "both",
                "description": "Synthetic fixture; no published statistic exists.",
            }
        ],
        "label_instrument": {
            "name": "synthetic Chan-style labels",
            "substitution": "none",
            "key_column": "CCLE_ID",
            "label_column": "CCLE_MSI",
            "msi_value": "MSI",
            "mss_value": "MSS",
            "excluded_values": ["indeterminate", "NA"],
            "upstream_validation": "synthetic Ghandi-style depMapID table",
            "cross_check": {
                "instrument": "synthetic MSIScore",
                "role": "cross-check-only",
                "score_column": "MSIScore",
                "thresholds": [10, 20, 30],
            },
        },
        "arms": {
            "crispr": {
                "display_name": "Synthetic Arm A (CRISPR-style)",
                "adapter": "depmap",
                "dataset_id": "crispr-gene-effect",
                "score_units": "synthetic gene-effect units",
                "join": {
                    "primary": "ghandi depMapID -> ModelID",
                    "validation": "CCLE_ID -> CCLEName -> ModelID",
                    "fallback": "CCLEName join when absent from ghandi",
                },
                "published_cohort_note": (
                    "synthetic note: cohort {n_msi}/{n_mss} vs published "
                    "{published_n_msi}/{published_n_mss}; {claim_gene} per-gene "
                    "n={claim_n_msi}/{claim_n_mss}"
                ),
            },
            "drive": {
                "display_name": "Synthetic Arm B (DRIVE-style)",
                "adapter": "demeter2",
                "dataset_id": "d2-drive",
                "score_units": "synthetic dependency units",
                "join": {"primary": "CCLE_ID direct"},
            },
        },
        "guardrails": {
            "min_models_per_arm": 3,
            "max_missing_fraction_per_arm": 0.2,
            "hit_q_threshold": 0.05,
            "hit_min_abs_mean_difference": 0.2,
            "confidence_level": 0.95,
            "ranking_note": "effect primary among hits; q secondary; symbol tie-break",
        },
        "falsification": {
            "expected_top_gene": "SYNGENE1",
            "negative_controls": ["SYNCTRL1", "SYNCTRL2", "SYNABSENT"],
            "permutations": {"n_iterations": 25, "lineage_preserving": True},
            "restricted": {
                "lineages": ["colorectal", "endometrial"],
                "family": {
                    "pan_cancer_top_n": 2,
                    "always_include": ["SYNGENE1", "SYNGENE2", "SYNCTRL1", "SYNABSENT"],
                },
            },
        },
        "lineage_mapping": {
            "source_column": "OncotreeLineage",
            "read_from": "synthetic model fixture",
            "values": {"colorectal": "Bowel", "endometrial": "Uterus"},
            "note": "synthetic mapping",
        },
        "concordance": [
            {
                "arm": "drive",
                "gene": "SYNGENE1",
                "chan_column": "DRIVE_WRN_D2",
                "halt_below_pearson": 0.99,
            },
            {
                "arm": "crispr",
                "gene": "SYNGENE1",
                "chan_column": "CRISPR_WRN_CERES",
                "halt_below_pearson": None,
            },
        ],
        "anomaly_checks": [
            {
                "check_id": "syn-ceres-counts",
                "chan_column": "CRISPR_WRN_CERES",
                "published_n_msi": 8,
                "published_n_mss": 8,
                "note": "expected to match",
            },
            {
                "check_id": "syn-d2-counts",
                "chan_column": "DRIVE_WRN_D2",
                "published_n_msi": 8,
                "published_n_mss": 8,
                "note": "deliberately off by one to exercise NO MATCH reporting",
            },
        ],
        "verdict_targets": [
            {
                "target_id": "syn-top-crispr",
                "kind": "rank_primary",
                "arm": "crispr",
                "gene": "SYNGENE1",
                "expected_rank": 1,
                "expected_direction": "negative",
                "description": "planted top gene, crispr",
                "published": "planted rank 1",
            },
            {
                "target_id": "syn-top-drive",
                "kind": "rank_primary",
                "arm": "drive",
                "gene": "SYNGENE1",
                "expected_rank": 1,
                "expected_direction": "negative",
                "description": "planted top gene, drive",
                "published": "planted rank 1",
            },
            {
                "target_id": "syn-attenuated-crispr",
                "kind": "rank_primary",
                "arm": "crispr",
                "gene": "SYNGENE2",
                "expected_rank": 1,
                "expected_direction": "negative",
                "description": "expects rank 1 for the weaker planted gene",
                "published": "planted rank 2 (deliberate ATTENUATED case)",
            },
            {
                "target_id": "syn-second-q-crispr",
                "kind": "rank_by_q",
                "arm": "crispr",
                "gene": "SYNGENE2",
                "expected_rank": 2,
                "expected_direction": "negative",
                "description": "second most significant planted gene",
                "published": "planted rank 2 by q",
            },
            {
                "target_id": "syn-absent-crispr",
                "kind": "rank_primary",
                "arm": "crispr",
                "gene": "SYNABSENT",
                "expected_rank": 1,
                "expected_direction": "negative",
                "description": "gene absent from the crispr matrix",
                "published": "UNTESTABLE case",
            },
            {
                "target_id": "syn-concordance-drive",
                "kind": "per_line_concordance",
                "arm": "drive",
                "gene": "SYNGENE1",
                "min_pearson": 0.99,
                "max_mean_abs_diff": 0.05,
                "min_n": 10,
                "description": "per-line agreement with the fixture published column",
                "published": "identical synthetic per-line values",
            },
            {
                "target_id": "syn-restricted-crispr",
                "kind": "restricted_direction",
                "arm": "crispr",
                "gene": "SYNGENE1",
                "expected_direction": "negative",
                "description": "restricted-lineage direction",
                "published": "planted effect holds in restricted lineages",
            },
            {
                "target_id": "syn-out-of-scope",
                "kind": "untestable",
                "description": "an out-of-scope synthetic layer",
                "published": "no fixture data",
                "reason": "required synthetic data deliberately not generated",
            },
        ],
        "limitations": ["Synthetic fixture: every effect was planted by construction."],
        "negative_untested": [
            "SYNABSENT is absent from the crispr fixture matrix (planted absence)."
        ],
    }


@pytest.fixture(scope="module")
def e2e_run(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Run the full pipeline once on planted synthetic fixtures."""
    root = tmp_path_factory.mktemp("reproduce-e2e")
    data_root = root / "data"
    runs_root = root / "runs"
    _write_fixture_data(data_root, np.random.default_rng(12345))
    study_path = root / "studies" / "wrn-msi-synthetic-e2e.yaml"
    study_path.parent.mkdir()
    study_path.write_text(yaml.safe_dump(_synthetic_study_dict()), encoding="utf-8")
    summary = run_reproduction(
        study_path, data_root=data_root, runs_root=runs_root, log_level="WARNING"
    )
    return {
        "summary": summary,
        "root": root,
        "report": summary.report_path.read_text(encoding="utf-8"),
        "payload": json.loads(summary.json_path.read_text(encoding="utf-8")),
    }


def test_e2e_cohort_counts(e2e_run: dict[str, Any]) -> None:
    summary = e2e_run["summary"]
    # crispr: 8 MSI + 9 MSS labeled, minus 1 join conflict (MSS) = 8/8.
    # drive: direct CCLE_ID join keeps all 17 labeled lines = 8/9.
    assert summary.arm_cohorts == {"crispr": (8, 8), "drive": (8, 9)}
    assert summary.seed == 4242


def test_e2e_verdict_mechanics(e2e_run: dict[str, Any]) -> None:
    verdicts = {v.target_id: v.verdict for v in e2e_run["summary"].verdicts}
    assert verdicts == {
        "syn-top-crispr": "REPRODUCED-DIRECTION",
        "syn-top-drive": "REPRODUCED-DIRECTION",
        "syn-attenuated-crispr": "ATTENUATED",
        "syn-second-q-crispr": "REPRODUCED-DIRECTION",
        "syn-absent-crispr": "UNTESTABLE",
        "syn-concordance-drive": "REPRODUCED-MAGNITUDE",
        "syn-restricted-crispr": "REPRODUCED-DIRECTION",
        "syn-out-of-scope": "UNTESTABLE",
    }


def test_e2e_full_gene_table_reports_exclusions(e2e_run: dict[str, Any]) -> None:
    summary = e2e_run["summary"]
    results = pd.read_parquet(summary.run_root / "results" / "arm_crispr_scan.parquet").set_index(
        "gene"
    )
    assert set(results.index) == {GENE1, GENE2, CTRL1, CTRL2, SPARSE, FEW}
    assert not bool(results.loc[SPARSE, "tested"])
    assert results.loc[SPARSE, "exclusion_reason"] == "excess_missing"
    assert pd.isna(results.loc[SPARSE, "q_value"])
    assert not bool(results.loc[FEW, "tested"])
    assert results.loc[FEW, "exclusion_reason"] == "insufficient_n"
    assert bool(results.loc[GENE1, "is_hit"])
    assert int(results.loc[GENE1, "rank_by_effect"]) == 1
    assert int(results.loc[GENE2, "rank_by_effect"]) == 2
    assert int(results.loc[GENE2, "rank_by_q"]) == 2
    # Hedges' g is the corrected (smaller magnitude) effect size.
    assert abs(results.loc[GENE1, "hedges_g"]) < abs(results.loc[GENE1, "cohens_d"])


def test_e2e_report_sections_present_and_ordered(e2e_run: dict[str, Any]) -> None:
    report = e2e_run["report"]
    sections = [
        "## Claim under reproduction",
        "## Declared deltas",
        "## Label instrument",
        "## Cohort construction",
        "## Per-arm results",
        "## Per-line concordance",
        "## Falsification battery",
        "## Confounder table",
        "## Comparison to published (per-claim verdicts)",
        "## Limitations",
        "## Negative and untested evidence",
        "## Reproduction",
    ]
    positions = [report.find(section) for section in sections]
    assert all(pos >= 0 for pos in positions), [
        s for s, p in zip(sections, positions, strict=True) if p < 0
    ]
    assert positions == sorted(positions)  # contract-mandated order
    # Verbatim claim appears, and deltas come immediately after the claim block.
    assert "SYNGENE1 is the top planted dependency" in report
    assert "REPRODUCED-MAGNITUDE" in report
    assert "excluded with counts" in report
    # Per-arm published-cohort attribution: the configured note is rendered
    # with run-derived counts; the blanket "declared data delta" wording is gone.
    assert "synthetic note: cohort 8/8 vs published 8/8; SYNGENE1 per-gene n=8/8" in report
    assert "differences are the declared data delta" not in report
    # An arm without a note still reports the published cohort, unattributed.
    assert "(published Fig. 0 cohort: 8 MSI / 9 MSS)" in report


def test_e2e_payload_structure_and_battery(e2e_run: dict[str, Any]) -> None:
    payload = e2e_run["payload"]
    assert payload["schema_version"] == 1
    assert payload["label_instrument"]["label_counts"] == {
        "MSI": 8,
        "MSS": 9,
        "indeterminate": 2,
        "NA": 1,
    }
    battery = payload["battery"]
    assert battery["top_gene_check"]["crispr"]["passed"] is True
    assert battery["top_gene_check"]["drive"]["passed"] is True
    # Negative controls: absent gene reported UNTESTABLE, present ones non-selective.
    crispr_controls = {row["gene"]: row for row in battery["negative_controls"]["crispr"]}
    assert crispr_controls["SYNABSENT"]["status"] == "UNTESTABLE"
    assert crispr_controls["SYNCTRL1"]["status"] == "non-selective (expected)"
    drive_controls = {row["gene"]: row for row in battery["negative_controls"]["drive"]}
    assert drive_controls["SYNABSENT"]["status"] == "non-selective (expected)"
    # Permutations: seeded, both nulls present, observed hits beat the null.
    perm = battery["permutations"]["crispr"]
    assert perm["n_iterations"] == 25
    assert perm["seed"] == 4242
    assert perm["observed_n_hits"] == 2
    assert perm["naive"]["mean_n_hits"] < perm["observed_n_hits"]
    assert "lineage_preserving" in perm
    # Cross-check confusion matrices at all three thresholds; planted separation
    # is perfect.
    cross = battery["msi_score_cross_check"]
    assert [cm["threshold"] for cm in cross["confusion_matrices"]] == [10, 20, 30]
    assert cross["confusion_matrices"][1]["accuracy"] == pytest.approx(1.0)
    # Restricted stage: family absences reported, cohort counted.
    restricted = battery["restricted"]["crispr"]
    assert restricted["family_symbols_absent_from_matrix"] == ["SYNABSENT"]
    assert (restricted["n_msi"], restricted["n_mss"]) == (6, 5)
    # Anomaly checks: one MATCH, one deliberate NO MATCH.
    outcomes = {c["check_id"]: c["match"] for c in battery["anomaly_checks"]}
    assert outcomes == {"syn-ceres-counts": True, "syn-d2-counts": False}
    assert any("NO MATCH" in item for item in payload["negative_untested"])
    assert any("SYNABSENT" in item for item in payload["negative_untested"])
    # Concordance: the same-version arm agrees perfectly.
    drive_concordance = next(c for c in payload["concordance"] if c["arm"] == "drive")
    assert drive_concordance["n"] == 20
    assert drive_concordance["pearson"] == pytest.approx(1.0)
    # Confounders present with lineage composition and the covariate note.
    assert "Bowel" in {
        row["lineage"] for row in payload["confounders"]["lineage_composition"]["crispr"]
    }
    assert "no covariate adjustment" in payload["confounders"]["covariate_note"]
    # MSI/MSS-labeled studies keep the historical keys VERBATIM (the label
    # slugs ARE msi/mss): no mapping field, no key-naming note — study 0001's
    # committed artifacts must stay byte-identical.
    assert "internal_key_mapping" not in payload
    steps = {step["step"]: step for step in payload["cohorts"]["crispr"]["steps"]}
    assert "n_msi" in steps["crispr-matrix-intersection"]["counts"]
    assert "n_mss" in steps["crispr-matrix-intersection"]["counts"]
    assert "Machine-key naming" not in e2e_run["report"]
    assert "(internal control)" not in e2e_run["report"]


def test_e2e_run_artifacts_and_provenance(e2e_run: dict[str, Any]) -> None:
    summary = e2e_run["summary"]
    run_root = summary.run_root
    # Immutable resolved config records the seed and observed lineage values.
    config = yaml.safe_load((run_root / "config.yaml").read_text(encoding="utf-8"))
    assert config["resolved"]["seed"] == 4242
    assert config["resolved"]["seed_source"] == "study"
    assert config["resolved"]["lineage_values_observed"]["Bowel"] == 7
    assert config["guardrails"]["min_models_per_arm"] == 3
    # Figures: 2 volcanoes + 2 strips + 2 concordance scatters.
    figures = sorted(path.name for path in (run_root / "figures").iterdir())
    assert figures == [
        "concordance_crispr_syngene1.png",
        "concordance_drive_syngene1.png",
        "syngene1_by_cohort_crispr.png",
        "syngene1_by_cohort_drive.png",
        "volcano_crispr.png",
        "volcano_drive.png",
    ]
    # Provenance chain: valid, with the full per-arm lineage.
    chain = ProvenanceChain.from_json(run_root / "provenance.json")
    chain.validate()
    kinds: dict[str, int] = {}
    for record in chain.records():
        kinds[record.kind] = kinds.get(record.kind, 0) + 1
    assert kinds == {
        "source_dataset": 4,  # depmap, demeter2, chan, ghandi
        "imported_artifact": 5,  # crispr, model, signatures, drive, msi-labels
        "analysis": 3,  # two arm scans + battery
        "result": 3,  # two arm results + final report
    }
    final = next(r for r in chain.records() if r.name.endswith("reproduction-report"))
    lineage = chain.lineage(final.id)
    assert any(r.kind == "source_dataset" for r in lineage)
    # Metadata: completed, dataset versions recorded.
    metadata = json.loads((run_root / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["status"] == "completed"
    assert metadata["dataset_versions"]["depmap"] == "DepMap Public 24Q4"
    assert metadata["dataset_versions"]["demeter2"] == "v6"


def test_e2e_reused_imports_still_emit_provenance(e2e_run: dict[str, Any]) -> None:
    chain = ProvenanceChain.from_json(e2e_run["summary"].run_root / "provenance.json")
    reused = [r for r in chain.records() if r.name.endswith("-import-reused")]
    assert len(reused) == 5
    for record in reused:
        assert record.kind == "imported_artifact"
        assert record.checksum_sha256 is not None
        assert record.parameters["reused"] is True
        assert record.input_ids  # chained to source_dataset record(s)


def test_concordance_halt_marks_run_failed(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    runs_root = tmp_path / "runs"
    _write_fixture_data(data_root, np.random.default_rng(999))
    # Corrupt the published per-line column: same-version concordance must HALT.
    chan_path = data_root / "processed" / "msi-labels" / "chan2019_supp_t1.parquet"
    chan = pd.read_parquet(chan_path)
    chan["DRIVE_WRN_D2"] = -chan["DRIVE_WRN_D2"]
    chan.to_parquet(chan_path, index=False)
    study_path = tmp_path / "study.yaml"
    study_path.write_text(yaml.safe_dump(_synthetic_study_dict()), encoding="utf-8")
    with pytest.raises(ConcordanceHaltError, match="pipeline bug"):
        run_reproduction(study_path, data_root=data_root, runs_root=runs_root)
    run_dirs = list(runs_root.iterdir())
    assert len(run_dirs) == 1
    metadata = json.loads((run_dirs[0] / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["status"] == "failed"


def test_lineage_mapping_must_match_actual_metadata(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_fixture_data(data_root, np.random.default_rng(7))
    study = _synthetic_study_dict()
    study["lineage_mapping"]["values"]["colorectal"] = "Nonexistent Lineage"
    study_path = tmp_path / "study.yaml"
    study_path.write_text(yaml.safe_dump(study), encoding="utf-8")
    with pytest.raises(ReproductionError, match="Nonexistent Lineage"):
        run_reproduction(study_path, data_root=data_root, runs_root=tmp_path / "runs")


# --- hotspot-matrix label instrument -----------------------------------------

HS_KRAS = "SYNKRAS (201)"
HS_GENE2 = "SYNGENE2 (202)"
HS_CTX = "SYNCTX1 (203)"
HS_ABSENT_SYMBOL = "SYNNOSUCH"

# 6 mutant / 6 WT Bowel, 5 / 5 Lung, 6 / 1 Pancreas (Pancreas WT arm is below
# the frozen min-per-arm floor by construction -> UNTESTABLE lineage).
HS_LINEAGE_PLAN: list[tuple[str, int, int]] = [
    ("Bowel", 6, 6),
    ("Lung", 5, 5),
    ("Pancreas", 6, 1),
]
HS_NAN_MODEL = "ACH-000900"  # in the hotspot matrix with a MISSING entry
HS_UNLISTED_MODEL = "ACH-000901"  # screened, absent from the hotspot matrix


def _hotspot_instrument(**overrides: Any) -> HotspotLabelInstrument:
    params: dict[str, Any] = {
        "instrument_type": "hotspot-matrix",
        "name": "synthetic hotspot matrix",
        "cohort_rule": "lantern-defined",
        "declaration": "SYNTHETIC: LANTERN-defined rule, no published filter exists.",
        "key_column": "ModelID",
        "gene_column": HS_KRAS,
        "hotspot_definition": "synthetic 0/1/2 encoding",
        "mutant_label": "SYN-mutant",
        "wildtype_label": "SYN-WT",
        "cross_check": None,
    }
    params.update(overrides)
    return HotspotLabelInstrument.model_validate(params)


def _hotspot_frame() -> pd.DataFrame:
    """Hotspot matrix fixture: 1s and 2s mutant, 0s wild-type, one NaN entry."""
    return pd.DataFrame(
        {
            "ModelID": [
                "ACH-000001",
                "ACH-000002",
                "ACH-000003",
                "ACH-000004",
                "ACH-000005",
                HS_NAN_MODEL,
            ],
            HS_KRAS: [1.0, 2.0, 0.0, 0.0, 0.0, np.nan],
            HS_GENE2: [0.0, 0.0, 1.0, 0.0, 0.0, 0.0],
        }
    )


def test_hotspot_labels_nonzero_zero_and_missing_counts() -> None:
    labels = build_hotspot_label_table(_hotspot_frame(), _hotspot_instrument())
    # 1 and 2 both mean mutant; 0 means wild-type; NaN is EXCLUDED with counts.
    assert labels.label_counts == {
        "SYN-mutant": 2,
        "SYN-WT": 3,
        "missing_entry_excluded": 1,
    }
    assert labels.key_column == "ModelID"
    assert len(labels.frame) == 5
    assert HS_NAN_MODEL not in set(labels.frame["ModelID"])
    assert list(labels.frame["is_msi"]) == [True, True, False, False, False]
    raw = next(s for s in labels.steps if s.step == "hotspot-matrix-rows")
    assert raw.counts == {
        "total": 6,
        "value_0": 3,
        "value_1": 1,
        "value_2": 1,
        "missing_entry": 1,
    }
    rule = next(s for s in labels.steps if s.step == "hotspot-label-rule")
    assert rule.counts == {"n_mutant": 2, "n_wildtype": 3, "missing_entry_excluded": 1}
    assert "LANTERN-DEFINED" in rule.detail
    assert "never folded into" in rule.detail


def test_hotspot_labels_require_the_named_gene_column() -> None:
    with pytest.raises(CohortError, match="required column"):
        build_hotspot_label_table(_hotspot_frame(), _hotspot_instrument(gene_column="NOPE (999)"))


def test_matrix_missing_label_step_counts_unlabeled_screened_models() -> None:
    labels = build_hotspot_label_table(_hotspot_frame(), _hotspot_instrument())
    matrix_ids = ["ACH-000001", "ACH-000003", HS_NAN_MODEL, HS_UNLISTED_MODEL]
    step = matrix_missing_label_step("crispr", matrix_ids, labels)
    # The NaN-entry model AND the model absent from the matrix are both
    # EXCLUDED-MISSING; neither is folded into wild-type.
    assert step.counts == {"matrix_models": 4, "excluded_missing": 2}
    assert step.step == "crispr-matrix-models-without-label"
    assert "EXCLUDED-MISSING" in step.detail


def test_verdict_direction_hit_all_branches() -> None:
    hit = _fake_scan([_gene(GENE1, diff=-1.0, q=1e-6, hit=True, rank_effect=7, rank_q=9)])
    assert _evaluate_one(_target("direction_hit"), scan=hit) == "REPRODUCED-DIRECTION"
    # Direction right but below the frozen hit criteria -> ATTENUATED.
    weak = _fake_scan([_gene(GENE1, diff=-0.1, q=0.01, hit=False, rank_effect=None)])
    assert _evaluate_one(_target("direction_hit"), scan=weak) == "ATTENUATED"
    wrong = _fake_scan([_gene(GENE1, diff=+1.0, g=2.0)])
    assert _evaluate_one(_target("direction_hit"), scan=wrong) == "DISCORDANT"
    absent = _fake_scan([_gene(GENE2)])
    assert _evaluate_one(_target("direction_hit"), scan=absent) == "UNTESTABLE"


def test_verdict_direction_hit_ignores_rank() -> None:
    """Rank is an observation, never a criterion, for a claim with no rank."""
    results = evaluate_targets(
        [_target("direction_hit")],
        _guardrails(),
        scans={"crispr": _fake_scan([_gene(GENE1, rank_effect=42, rank_q=99)])},
        concordances={},
        restricted={},
    )
    assert results[0].verdict == "REPRODUCED-DIRECTION"
    assert results[0].observed["rank_by_effect"] == 42
    assert "never a criterion" in results[0].criterion


def test_verdict_restricted_per_lineage_selects_its_lineage() -> None:
    target = _target("restricted_direction", lineage="lung")
    payload = {
        "mode": "per-lineage",
        "by_lineage": {
            "lung": {
                "results": [
                    {
                        "gene": GENE1,
                        "n_msi": 5,
                        "n_mss": 5,
                        "tested": True,
                        "mean_difference": -1.0,
                        "hedges_g": -1.5,
                        "p_value": 0.0001,
                        "q_value_family": 0.001,
                    }
                ]
            },
            "pancreatic": {
                "results": [],
                "untestable_reason": "pancreatic cohort below the frozen min-10-per-arm floor",
            },
        },
    }
    assert _evaluate_one(target, restricted=payload) == "REPRODUCED-DIRECTION"
    untestable = _target("restricted_direction", target_id="t2", lineage="pancreatic")
    results = evaluate_targets(
        [untestable],
        _guardrails(),
        scans={},
        concordances={},
        restricted={"crispr": payload},
    )
    assert results[0].verdict == "UNTESTABLE"
    assert "min-10-per-arm floor" in results[0].observed["reason"]


# --- the real KRAS study contract --------------------------------------------


def test_real_kras_study_yaml_loads_and_encodes_the_contract() -> None:
    study = load_study(REAL_KRAS_STUDY)
    assert study.study_id == "kras-oncogene-addiction-meyers2017"
    assert list(study.arms) == ["crispr"]
    # Verbatim claim and verified citation.
    assert "remained substantially enriched over" in study.claim.verbatim
    meyers = study.citations[study.claim.citation_key]
    assert meyers.doi == "10.1038/ng.3984"
    assert meyers.pmid == "29083409"
    assert meyers.pmcid == "PMC5709193"
    # NO published cohort sizes exist for this claim — the block stays empty.
    assert study.claim.published_cohorts == {}
    # Guardrails IDENTICAL to study 0001.
    wrn = load_study(REAL_STUDY)
    assert study.guardrails.model_dump(exclude={"ranking_note"}) == wrn.guardrails.model_dump(
        exclude={"ranking_note"}
    )
    # LANTERN-defined cohort rule, declared as such in the instrument AND as a
    # cohort_rule delta.
    instrument = study.label_instrument
    assert isinstance(instrument, HotspotLabelInstrument)
    assert instrument.gene_column == "KRAS (3845)"
    assert instrument.cohort_rule == "lantern-defined"
    assert instrument.group_labels == ("KRAS-mutant", "KRAS-WT")
    assert "LANTERN-DEFINED" in instrument.declaration
    cohort_deltas = [d for d in study.declared_deltas if d.delta_class == "cohort_rule"]
    assert len(cohort_deltas) == 1
    assert "not a published one" in cohort_deltas[0].description.lower()
    # Battery: no rank claim, no published negative control, context genes only.
    assert study.falsification.expected_top_gene == "KRAS"
    assert study.falsification.expect_rank1 is False
    assert study.falsification.negative_controls == []
    assert study.falsification.context_genes == ["NRAS", "HRAS", "BRAF"]
    assert study.falsification.context_note is not None
    assert "no published expectation" in study.falsification.context_note.lower()
    assert study.falsification.permutations.n_iterations == 1000
    assert study.falsification.permutations.lineage_preserving is True
    # Pre-specified per-lineage confirmation over the three contract lineages.
    restricted = study.falsification.restricted
    assert restricted.per_lineage is True
    assert restricted.lineages == ["colorectal", "lung", "pancreatic"]
    assert study.lineage_mapping.values == {
        "colorectal": "Bowel",
        "lung": "Lung",
        "pancreatic": "Pancreas",
    }
    # No concordance and no anomaly checks: nothing published per line.
    assert study.concordance == []
    assert study.anomaly_checks == []
    # Verdict targets: one direction claim, three lineage confirmations, two
    # pre-declared untestable layers. No rank target anywhere.
    targets = {t.target_id: t for t in study.verdict_targets}
    assert set(targets) == {
        "kras-self-dependency",
        "kras-restricted-colorectal",
        "kras-restricted-lung",
        "kras-restricted-pancreatic",
        "other-oncogenes-supplementary-fig6",
        "fig3d-copy-number-panel",
    }
    assert targets["kras-self-dependency"].kind == "direction_hit"
    assert targets["kras-self-dependency"].expected_direction == "negative"
    assert not any(t.kind in ("rank_primary", "rank_by_q") for t in study.verdict_targets)
    assert targets["kras-restricted-pancreatic"].lineage == "pancreatic"
    # Target classes (ADR-0012): only the published claim may earn
    # REPRODUCED-*; the lineage-restricted targets are internal controls.
    assert targets["kras-self-dependency"].target_class == "published-claim"
    for lineage_target in ("colorectal", "lung", "pancreatic"):
        assert targets[f"kras-restricted-{lineage_target}"].target_class == "internal-control"
    # Tsherniak 2017 is quoted in the cohort_rule delta and the context note,
    # so it must be citable from the study itself (dossier-verified entry).
    tsherniak = study.citations["tsherniak2017"]
    assert tsherniak.doi == "10.1016/j.cell.2017.06.010"
    assert tsherniak.pmid == "28753430"
    assert tsherniak.verified_at_url == "https://pmc.ncbi.nlm.nih.gov/articles/PMC5667678/"
    assert tsherniak.note is not None and "hotspot mutations" in tsherniak.note
    # The magnitude ceiling is stated in the study, not left to the reader.
    assert any(
        "REPRODUCED-MAGNITUDE is structurally unavailable" in item for item in study.limitations
    )
    assert study.covariate_note is not None
    assert "no covariate adjustment" in study.covariate_note
    assert len(study.negative_untested) >= 5


def test_hotspot_study_config_guards(tmp_path: Path) -> None:
    raw = yaml.safe_load(REAL_KRAS_STUDY.read_text(encoding="utf-8"))
    bad = tmp_path / "bad.yaml"

    # A hotspot instrument cannot label a non-ModelID (demeter2) arm.
    broken = dict(raw)
    broken["arms"] = dict(raw["arms"])
    broken["arms"]["crispr"] = {**raw["arms"]["crispr"], "adapter": "demeter2"}
    bad.write_text(yaml.safe_dump(broken), encoding="utf-8")
    with pytest.raises(StudyConfigError, match="requires every arm to use the depmap adapter"):
        load_study(bad)

    # Per-line concordance needs published per-line values; hotspot has none.
    broken = dict(raw)
    broken["concordance"] = [
        {"arm": "crispr", "gene": "KRAS", "chan_column": "X", "halt_below_pearson": None}
    ]
    bad.write_text(yaml.safe_dump(broken), encoding="utf-8")
    with pytest.raises(StudyConfigError, match="no per-line concordance"):
        load_study(bad)

    # per_lineage restricted targets must name their lineage.
    broken = yaml.safe_load(REAL_KRAS_STUDY.read_text(encoding="utf-8"))
    for target in broken["verdict_targets"]:
        target.pop("lineage", None)
    bad.write_text(yaml.safe_dump(broken), encoding="utf-8")
    with pytest.raises(StudyConfigError, match="must name its lineage"):
        load_study(bad)

    # A lineage outside the pre-specified restricted set is rejected.
    broken = yaml.safe_load(REAL_KRAS_STUDY.read_text(encoding="utf-8"))
    for target in broken["verdict_targets"]:
        if target.get("lineage") == "lung":
            target["lineage"] = "gastric"
    bad.write_text(yaml.safe_dump(broken), encoding="utf-8")
    with pytest.raises(StudyConfigError, match=r"is not in falsification\.restricted\.lineages"):
        load_study(bad)


# --- end-to-end pipeline on a hotspot-labeled synthetic study -----------------


def _write_hotspot_fixture_data(data_root: Path, rng: np.random.Generator) -> None:
    """Processed Parquet fixtures for a hotspot-labeled DepMap-only study."""
    model_ids: list[str] = []
    lineages: list[str] = []
    is_mutant: list[bool] = []
    counter = 1
    for lineage, n_mutant, n_wildtype in HS_LINEAGE_PLAN:
        for _ in range(n_mutant):
            model_ids.append(f"ACH-{counter:06d}")
            lineages.append(lineage)
            is_mutant.append(True)
            counter += 1
        for _ in range(n_wildtype):
            model_ids.append(f"ACH-{counter:06d}")
            lineages.append(lineage)
            is_mutant.append(False)
            counter += 1
    mutant_mask = np.array(is_mutant, dtype=bool)

    def col(mutant_mean: float, wildtype_mean: float) -> np.ndarray:  # type: ignore[type-arg]
        values = rng.normal(wildtype_mean, 0.05, len(model_ids))
        values[mutant_mask] = rng.normal(mutant_mean, 0.05, int(mutant_mask.sum()))
        return values

    # Screened models: the labeled ones, plus one with a missing hotspot entry
    # and one absent from the hotspot matrix (both EXCLUDED-MISSING).
    screened = [*model_ids, HS_NAN_MODEL, HS_UNLISTED_MODEL]
    extra = 2

    def padded(values: np.ndarray) -> np.ndarray:  # type: ignore[type-arg]
        return np.concatenate([values, rng.normal(0.0, 0.05, extra)])

    crispr = pd.DataFrame(
        {
            "ModelID": screened,
            HS_KRAS: padded(col(-1.4, -0.05)),
            HS_GENE2: padded(col(-0.6, -0.05)),
            HS_CTX: padded(col(-0.02, 0.0)),
        }
    )
    depmap_dir = data_root / "processed" / "depmap" / "24q4"
    depmap_dir.mkdir(parents=True)
    crispr.to_parquet(depmap_dir / "crispr_gene_effect.parquet", index=False)

    model = pd.DataFrame(
        {
            "ModelID": screened,
            "CCLEName": [f"{mid}_SYN" for mid in screened],
            "OncotreeLineage": [*lineages, "Bowel", "Lung"],
        }
    )
    model.to_parquet(depmap_dir / "model.parquet", index=False)

    # Hotspot matrix: 1/2 for mutants (both encodings present), 0 for
    # wild-type, NaN for HS_NAN_MODEL. HS_UNLISTED_MODEL has no row at all.
    hotspot_values = [(2.0 if i % 2 else 1.0) if m else 0.0 for i, m in enumerate(is_mutant)]
    hotspot = pd.DataFrame(
        {
            "ModelID": [*model_ids, HS_NAN_MODEL],
            HS_KRAS: [*hotspot_values, np.nan],
            HS_GENE2: [0.0] * (len(model_ids) + 1),
        }
    )
    hotspot.to_parquet(depmap_dir / "hotspot_mutations.parquet", index=False)


def _hotspot_study_dict() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "study_id": "kras-synthetic-e2e",
        "slug": "kras-synthetic-e2e",
        "title": "Synthetic hotspot-labeled end-to-end reproduction exercise",
        "seed": 777,
        "claim": {
            "verbatim": "SYN-mutant lines are more dependent on SYNKRAS than SYN-WT lines.",
            "citation_key": "fixture",
            "figure": "Fig. 0d",
            "published_cohorts": {},
        },
        "citations": {
            "fixture": {
                "text": "Synthetic fixture claim (SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE).",
                "verified_at_url": "fixture://synthetic",
            }
        },
        "declared_deltas": [
            {
                "delta_class": "cohort_rule",
                "arm": "study",
                "description": "SYNTHETIC LANTERN-defined cohort rule; no published filter exists.",
            }
        ],
        "label_instrument": {
            "instrument_type": "hotspot-matrix",
            "name": "synthetic hotspot matrix",
            "cohort_rule": "lantern-defined",
            "declaration": "SYNTHETIC: LANTERN-defined rule, declared not inherited.",
            "key_column": "ModelID",
            "gene_column": HS_KRAS,
            "hotspot_definition": "synthetic 0/1/2 encoding",
            "mutant_label": "SYN-mutant",
            "wildtype_label": "SYN-WT",
            "cross_check": None,
        },
        "arms": {
            "crispr": {
                "display_name": "Synthetic Arm A (hotspot-labeled CRISPR-style)",
                "adapter": "depmap",
                "dataset_id": "crispr-gene-effect",
                "score_units": "synthetic gene-effect units",
                "join": {"primary": "hotspot ModelID -> matrix ModelID"},
            }
        },
        "guardrails": {
            "min_models_per_arm": 3,
            "max_missing_fraction_per_arm": 0.2,
            "hit_q_threshold": 0.05,
            "hit_min_abs_mean_difference": 0.2,
            "confidence_level": 0.95,
            "ranking_note": "effect primary among hits; q secondary; rank reported not verdicted",
        },
        "falsification": {
            "expected_top_gene": "SYNKRAS",
            "expect_rank1": False,
            "negative_controls": [],
            "context_genes": ["SYNCTX1"],
            "context_note": "SYNTHETIC: reported with no published expectation attached.",
            "permutations": {"n_iterations": 25, "lineage_preserving": True},
            "restricted": {
                "lineages": ["colorectal", "lung", "pancreatic"],
                "per_lineage": True,
                "family": {
                    "pan_cancer_top_n": 2,
                    "always_include": ["SYNKRAS", "SYNCTX1", HS_ABSENT_SYMBOL],
                },
            },
        },
        "lineage_mapping": {
            "source_column": "OncotreeLineage",
            "read_from": "synthetic model fixture",
            "values": {"colorectal": "Bowel", "lung": "Lung", "pancreatic": "Pancreas"},
            "note": "synthetic mapping",
        },
        "concordance": [],
        "anomaly_checks": [],
        "verdict_targets": [
            {
                "target_id": "syn-kras-direction",
                "kind": "direction_hit",
                "arm": "crispr",
                "gene": "SYNKRAS",
                "expected_direction": "negative",
                "description": "planted mutant-selective dependency",
                "published": "qualitative planted claim; no published number",
            },
            {
                "target_id": "syn-restricted-colorectal",
                "kind": "restricted_direction",
                "target_class": "internal-control",
                "arm": "crispr",
                "gene": "SYNKRAS",
                "lineage": "colorectal",
                "expected_direction": "negative",
                "description": "direction holds within Bowel",
                "published": "LANTERN confounder control, not a published contrast",
            },
            {
                "target_id": "syn-restricted-lung",
                "kind": "restricted_direction",
                "target_class": "internal-control",
                "arm": "crispr",
                "gene": "SYNKRAS",
                "lineage": "lung",
                "expected_direction": "negative",
                "description": "direction holds within Lung",
                "published": "LANTERN confounder control, not a published contrast",
            },
            {
                "target_id": "syn-restricted-pancreatic",
                "kind": "restricted_direction",
                "target_class": "internal-control",
                "arm": "crispr",
                "gene": "SYNKRAS",
                "lineage": "pancreatic",
                "expected_direction": "negative",
                "description": "Pancreas WT arm is below the frozen floor by construction",
                "published": "LANTERN confounder control; UNTESTABLE is a power limit",
            },
            {
                "target_id": "syn-out-of-scope",
                "kind": "untestable",
                "description": "an out-of-scope synthetic layer",
                "published": "no fixture data",
                "reason": "required synthetic data deliberately not generated",
            },
        ],
        "covariate_note": (
            "SYNTHETIC: labels are lineage-balanced by construction; LANTERN applies "
            "no covariate adjustment."
        ),
        "limitations": [
            "Synthetic fixture: every effect was planted by construction.",
            "No published effect size exists, so REPRODUCED-MAGNITUDE is unavailable.",
        ],
        "negative_untested": [
            "No published negative control exists for this synthetic claim.",
        ],
    }


@pytest.fixture(scope="module")
def hotspot_run(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Run the full pipeline once on a hotspot-labeled synthetic study."""
    root = tmp_path_factory.mktemp("reproduce-hotspot-e2e")
    data_root = root / "data"
    runs_root = root / "runs"
    _write_hotspot_fixture_data(data_root, np.random.default_rng(2024))
    study_path = root / "studies" / "kras-synthetic-e2e.yaml"
    study_path.parent.mkdir()
    study_path.write_text(yaml.safe_dump(_hotspot_study_dict()), encoding="utf-8")
    summary = run_reproduction(
        study_path, data_root=data_root, runs_root=runs_root, log_level="WARNING"
    )
    return {
        "summary": summary,
        "report": summary.report_path.read_text(encoding="utf-8"),
        "payload": json.loads(summary.json_path.read_text(encoding="utf-8")),
    }


def test_hotspot_e2e_cohort_excludes_missing_models(hotspot_run: dict[str, Any]) -> None:
    summary = hotspot_run["summary"]
    n_mutant = sum(plan[1] for plan in HS_LINEAGE_PLAN)
    n_wildtype = sum(plan[2] for plan in HS_LINEAGE_PLAN)
    assert summary.arm_cohorts == {"crispr": (n_mutant, n_wildtype)}
    assert summary.group_labels == ("SYN-mutant", "SYN-WT")
    payload = hotspot_run["payload"]
    assert payload["group_labels"] == {"positive": "SYN-mutant", "negative": "SYN-WT"}
    assert payload["label_instrument"]["type"] == "hotspot-matrix"
    assert payload["label_instrument"]["cohort_rule"] == "lantern-defined"
    assert payload["label_instrument"]["label_counts"] == {
        "SYN-mutant": n_mutant,
        "SYN-WT": n_wildtype,
        "missing_entry_excluded": 1,
    }
    # Both unlabeled screened models are counted, neither folded into SYN-WT.
    steps = {step["step"]: step for step in payload["cohorts"]["crispr"]["steps"]}
    missing = steps["crispr-matrix-models-without-label"]
    assert missing["counts"] == {
        "matrix_models": n_mutant + n_wildtype + 2,
        "excluded_missing": 2,
    }
    assert payload["cohorts"]["crispr"]["published"] is None
    # Reader-facing count keys use the study's own label slugs, never the
    # internal msi/mss tokens; the mapping for the remaining machine keys is
    # recorded explicitly.
    intersection = steps["crispr-matrix-intersection"]
    assert intersection["counts"]["n_syn_mutant"] == n_mutant
    assert intersection["counts"]["n_syn_wt"] == n_wildtype
    assert intersection["counts"]["no_screen_excluded_syn_mutant"] == 0
    assert not any("msi" in key or "mss" in key for key in intersection["counts"])
    mapping = payload["internal_key_mapping"]
    assert mapping["msi"] == "SYN-mutant"
    assert mapping["mss"] == "SYN-WT"
    assert "microsatellite" in mapping["note"]
    lung = next(v for v in payload["verdicts"] if v["target_id"] == "syn-restricted-lung")
    assert "n_syn_mutant" in lung["observed"] and "n_syn_wt" in lung["observed"]
    assert "n_msi" not in lung["observed"]


def test_hotspot_e2e_verdicts_include_untestable_lineage(hotspot_run: dict[str, Any]) -> None:
    verdicts = {v.target_id: v.verdict for v in hotspot_run["summary"].verdicts}
    assert verdicts == {
        # The only published claim in the study — the only REPRODUCED-*.
        "syn-kras-direction": "REPRODUCED-DIRECTION",
        # Internal controls (ADR-0012): DIRECTION-* vocabulary, same branch logic.
        "syn-restricted-colorectal": "DIRECTION-HOLDS",
        "syn-restricted-lung": "DIRECTION-HOLDS",
        # Pancreas has 1 wild-type line against a frozen floor of 3.
        "syn-restricted-pancreatic": "UNTESTABLE",
        "syn-out-of-scope": "UNTESTABLE",
    }
    assert "REPRODUCED-MAGNITUDE" not in set(verdicts.values())
    classes = {v.target_id: v.target_class for v in hotspot_run["summary"].verdicts}
    assert classes["syn-kras-direction"] == "published-claim"
    assert classes["syn-restricted-lung"] == "internal-control"
    pancreas = next(
        v for v in hotspot_run["summary"].verdicts if v.target_id == "syn-restricted-pancreatic"
    )
    assert "floor" in pancreas.observed["reason"]
    assert "relaxing" in pancreas.observed["reason"]


def test_hotspot_e2e_battery_reports_rank_and_context(hotspot_run: dict[str, Any]) -> None:
    battery = hotspot_run["payload"]["battery"]
    assert battery["rank1_expected"] is False
    # No rank claim -> reported, never pass/fail.
    assert battery["top_gene_check"]["crispr"]["passed"] is None
    assert battery["top_gene_check"]["crispr"]["observed_primary_top"] == HS_KRAS
    # No published negative control exists for this study.
    assert battery["negative_controls"]["crispr"] == []
    context = battery["context_genes"]
    assert "no published expectation" in context["note"]
    ctx_row = next(row for row in context["per_arm"]["crispr"] if row["gene"] == "SYNCTX1")
    assert ctx_row["status"] == "not a hit"
    assert "q=" in ctx_row["detail"]
    # Per-lineage restricted stage: one entry per configured lineage.
    restricted = battery["restricted"]["crispr"]
    assert restricted["mode"] == "per-lineage"
    assert restricted["min_models_per_arm"] == 3
    assert set(restricted["by_lineage"]) == {"colorectal", "lung", "pancreatic"}
    assert restricted["by_lineage"]["pancreatic"]["results"] == []
    assert "UNTESTABLE" not in restricted["by_lineage"]["lung"]
    assert restricted["family_symbols_absent_from_matrix"] == [HS_ABSENT_SYMBOL]
    # Seeded permutations still run on the hotspot path.
    perm = battery["permutations"]["crispr"]
    assert perm["seed"] == 777
    assert perm["n_iterations"] == 25
    assert "lineage_preserving" in perm
    # No cross-check instrument and no anomaly checks in this study.
    assert battery["msi_score_cross_check"] is None
    assert battery["anomaly_checks"] == []


def test_hotspot_e2e_report_declares_the_lantern_rule(hotspot_run: dict[str, Any]) -> None:
    report = hotspot_run["report"]
    sections = [
        "## Claim under reproduction",
        "## Declared deltas",
        "## Label instrument",
        "## Cohort construction",
        "## Per-arm results",
        "## Per-line concordance",
        "## Falsification battery",
        "## Confounder table",
        "## Comparison to published (per-claim verdicts)",
        "## Limitations",
        "## Negative and untested evidence",
        "## Reproduction",
    ]
    positions = [report.find(section) for section in sections]
    assert all(pos >= 0 for pos in positions), [
        s for s, p in zip(sections, positions, strict=True) if p < 0
    ]
    assert positions == sorted(positions)
    # The absence of published cohort sizes is stated, not silently skipped.
    assert "Published cohorts: NONE STATED" in report
    # The LANTERN-defined rule is declared in the label-instrument section.
    assert "**LANTERN-DEFINED**" in report
    assert "EXCLUDED-MISSING with counts" in report
    # No published per-line values -> the missing stage is declared.
    assert "no published per-line values exist" in report
    # Rank is reported, never scored.
    assert "the paper makes no rank claim" in report
    assert "reported (no published rank claim)" in report
    # The by-q table caption must not attribute a Q-ranking to a paper that
    # never published one (no published_q_note on the arm).
    assert "the paper publishes no ranking or Q value for this claim" in report
    assert "the paper ranked by Q value" not in report
    # Context genes are reported with no expectation attached.
    assert "Context genes (reported factually — NO published expectation)" in report
    # Per-lineage restricted stage with the untestable lineage spelled out.
    assert "PER-LINEAGE confirmation" in report
    assert "**pancreatic** (`Pancreas`)" in report
    assert "UNTESTABLE:" in report
    # Cohort labels use the study's own vocabulary, not MSI/MSS.
    assert "SYN-mutant vs" in report
    assert "MSI vs" not in report
    # No internal msi/mss key leaks into the rendered tables; the machine-key
    # naming note accompanies the artifact pointers.
    assert "n_msi" not in report and "n_mss" not in report
    assert "n_syn_mutant=" in report
    assert "Machine-key naming" in report
    assert "internal_key_mapping" in report
    # Internal-control rows carry the DIRECTION-* vocabulary and are annotated;
    # REPRODUCED-* appears only for the published claim.
    assert "**DIRECTION-HOLDS** (internal control)" in report
    assert "ADR-0012" in report


def test_hotspot_e2e_provenance_uses_only_the_datasets_it_needs(
    hotspot_run: dict[str, Any],
) -> None:
    run_root = hotspot_run["summary"].run_root
    chain = ProvenanceChain.from_json(run_root / "provenance.json")
    chain.validate()
    kinds: dict[str, int] = {}
    for record in chain.records():
        kinds[record.kind] = kinds.get(record.kind, 0) + 1
    assert kinds == {
        "source_dataset": 1,  # depmap only: no DEMETER2, no xlsx MSI labels
        "imported_artifact": 3,  # crispr gene effect, model, hotspot matrix
        "analysis": 2,  # one arm scan + battery
        "result": 2,  # one arm result + final report
    }
    # The arm analysis chains back to the hotspot matrix (the label source).
    analysis = next(r for r in chain.records() if r.name.endswith("welch-bh-scan"))
    lineage_names = {r.name for r in chain.lineage(analysis.id)}
    assert any("hotspot-mutations" in name for name in lineage_names)
    metadata = json.loads((run_root / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["status"] == "completed"
    assert metadata["dataset_versions"] == {"depmap": "DepMap Public 24Q4"}
    figures = sorted(path.name for path in (run_root / "figures").iterdir())
    assert figures == ["synkras_by_cohort_crispr.png", "volcano_crispr.png"]


# --- new verdict kinds: negative_control, effect_stability, cross-release ----


def test_verdict_negative_control_all_branches() -> None:
    # NOT a hit -> the published non-selectivity statement holds.
    non_hit = _fake_scan([_gene(GENE1, diff=-0.05, q=0.8, hit=False, rank_effect=None)])
    assert _evaluate_one(_target("negative_control"), scan=non_hit) == "REPRODUCED-DIRECTION"
    # A hit (either direction; the frozen |mean diff| hit rule) -> DISCORDANT.
    hit = _fake_scan([_gene(GENE1, diff=-1.0, q=1e-6, hit=True)])
    assert _evaluate_one(_target("negative_control"), scan=hit) == "DISCORDANT"
    # Absent or untested -> UNTESTABLE.
    absent = _fake_scan([_gene(GENE2)])
    assert _evaluate_one(_target("negative_control"), scan=absent) == "UNTESTABLE"
    untested = _fake_scan(
        [
            _gene(
                GENE1,
                tested=False,
                reason="insufficient_n",
                q=float("nan"),
                hit=False,
                rank_effect=None,
                rank_q=None,
            )
        ]
    )
    assert _evaluate_one(_target("negative_control"), scan=untested) == "UNTESTABLE"
    # There is no weak branch, and ATTENUATED never appears.
    result = evaluate_targets(
        [_target("negative_control")],
        _guardrails(),
        scans={"crispr": non_hit},
        concordances={},
        restricted={},
    )[0]
    assert "ATTENUATED" not in result.criterion
    assert "no weak branch" in result.criterion
    # Internal-control class maps to the DIRECTION-* vocabulary (ADR-0012).
    internal = _target("negative_control", target_class="internal-control")
    assert _evaluate_one(internal, scan=non_hit) == "DIRECTION-HOLDS"
    assert _evaluate_one(internal, scan=hit) == "DIRECTION-FAILS"


def test_verdict_effect_stability_all_branches() -> None:
    # Within +/-50% of the reference (-1.0) AND rank 1 -> DIRECTION-HOLDS.
    holds = _fake_scan([_gene(GENE1, diff=-1.2)])
    assert _evaluate_one(_target("effect_stability"), scan=holds) == "DIRECTION-HOLDS"
    # Outside tolerance but rank <= weak_max_rank with the right direction.
    drifted = _fake_scan([_gene(GENE1, diff=-2.0)])
    assert _evaluate_one(_target("effect_stability"), scan=drifted) == "DIRECTION-WEAK"
    ranked_low = _fake_scan([_gene(GENE1, diff=-1.0, rank_effect=4)])
    assert _evaluate_one(_target("effect_stability"), scan=ranked_low) == "DIRECTION-WEAK"
    # Rank beyond the weak branch, or no rank at all (not a hit) -> FAILS.
    ranked_out = _fake_scan([_gene(GENE1, diff=-1.0, rank_effect=9)])
    assert _evaluate_one(_target("effect_stability"), scan=ranked_out) == "DIRECTION-FAILS"
    no_rank = _fake_scan([_gene(GENE1, diff=-0.1, q=0.5, hit=False, rank_effect=None)])
    assert _evaluate_one(_target("effect_stability"), scan=no_rank) == "DIRECTION-FAILS"
    # Wrong direction fails even at rank 1.
    positive = _fake_scan([_gene(GENE1, diff=+1.0)])
    assert _evaluate_one(_target("effect_stability"), scan=positive) == "DIRECTION-FAILS"
    # Absent -> UNTESTABLE; observed carries the reference and tolerance.
    absent = _fake_scan([_gene(GENE2)])
    assert _evaluate_one(_target("effect_stability"), scan=absent) == "UNTESTABLE"
    result = evaluate_targets(
        [_target("effect_stability")],
        _guardrails(),
        scans={"crispr": holds},
        concordances={},
        restricted={},
    )[0]
    assert result.observed["reference_mean_difference"] == -1.0
    assert result.observed["tolerance_abs"] == pytest.approx(0.5)
    assert result.observed["within_tolerance"] is True
    assert "ADR-0012" in result.criterion


def _cross_release_result(n: int = 300, pearson: float = 0.97) -> CrossReleaseResult:
    return CrossReleaseResult(
        arm_id="crispr",
        gene="SYNGENE1",
        reference_release="SYN reference release",
        n=n,
        pearson=pearson,
        spearman=pearson,
        mean_abs_diff=0.05,
        max_abs_diff=0.2,
        ours=np.zeros(1),
        reference=np.zeros(1),
    )


def test_verdict_cross_release_concordance_all_branches() -> None:
    target = _target("cross_release_concordance")
    assert _evaluate_one(target, cross_release=_cross_release_result()) == "DIRECTION-HOLDS"
    assert (
        _evaluate_one(target, cross_release=_cross_release_result(pearson=0.8)) == "DIRECTION-WEAK"
    )
    assert (
        _evaluate_one(target, cross_release=_cross_release_result(pearson=0.5)) == "DIRECTION-FAILS"
    )
    assert _evaluate_one(target, cross_release=_cross_release_result(n=5)) == "UNTESTABLE"
    result = evaluate_targets(
        [target],
        _guardrails(),
        scans={},
        concordances={},
        restricted={},
        cross_release={("crispr", "SYNGENE1"): _cross_release_result()},
    )[0]
    assert result.target_class == "internal-control"
    assert "No halt gate" in result.criterion
    assert "REPRODUCED" not in result.verdict


def test_cross_release_stage_joins_on_shared_lines_and_symbols() -> None:
    ours = pd.DataFrame(
        {
            # Entrez id drift between releases: symbol-based resolution.
            "SYNGENE1 (999)": [-1.0, -0.9, -0.5, 0.0, np.nan],
            "OTHER (5)": [0.0] * 5,
        },
        index=["ACH-01", "ACH-02", "ACH-03", "ACH-04", "ACH-05"],
    )
    reference = pd.DataFrame(
        {
            "SYNGENE1 (101)": [-1.02, -0.88, -0.51, 0.02],
            "OTHER (5)": [0.0] * 4,
        },
        index=["ACH-01", "ACH-02", "ACH-04", "ACH-99"],
    )
    result = cross_release_concordance(
        "crispr", "SYNGENE1", ours, reference, reference_release="SYN ref"
    )
    # Shared lines ACH-01/02/04 (ACH-03/05/99 unshared or NaN-free mismatch).
    assert result.n == 3
    assert result.pearson == pytest.approx(1.0, abs=0.05)
    assert result.reference_release == "SYN ref"
    with pytest.raises(StageError, match="absent from the reference"):
        cross_release_concordance(
            "crispr",
            "OTHERX",
            ours.rename(columns={"OTHER (5)": "OTHERX (5)"}),
            reference,
            reference_release="SYN ref",
        )
    with pytest.raises(StageError, match="absent from the crispr matrix"):
        cross_release_concordance("crispr", "NOPE", ours, reference, reference_release="SYN ref")


def test_new_kind_config_guards() -> None:
    # Internal-only kinds reject the published-claim class (ADR-0012).
    with pytest.raises(ValueError, match="internal-control"):
        _target("cross_release_concordance", target_class="published-claim")
    with pytest.raises(ValueError, match="internal-control"):
        _target("effect_stability", target_class="published-claim")
    # Field requirements are enforced per kind.
    with pytest.raises(ValueError, match="requires fields"):
        _target("negative_control", gene=None)
    with pytest.raises(ValueError, match="requires fields"):
        _target("effect_stability", reference_mean_difference=None)
    with pytest.raises(ValueError, match="nonzero"):
        _target("effect_stability", reference_mean_difference=0.0)
    with pytest.raises(ValueError, match="weak_min_pearson"):
        _target("cross_release_concordance", min_pearson=0.7, weak_min_pearson=0.9)


def test_cross_release_target_requires_cross_release_block(tmp_path: Path) -> None:
    raw = yaml.safe_load(REAL_26Q1_STUDY.read_text(encoding="utf-8"))
    raw.pop("cross_release")
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(StudyConfigError, match="no matching cross_release entry"):
        load_study(bad)

    raw = yaml.safe_load(REAL_26Q1_STUDY.read_text(encoding="utf-8"))
    raw["cross_release"]["arm"] = "nonexistent-arm"
    bad.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(StudyConfigError, match="unknown arm"):
        load_study(bad)


def test_unpinned_banner_is_enforced_at_load_time(tmp_path: Path) -> None:
    raw = yaml.safe_load(REAL_26Q1_STUDY.read_text(encoding="utf-8"))
    raw["data_track"]["banner"] = "a banner that forgot the required label"
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(StudyConfigError, match="UNPINNED CROSS-CHECK"):
        load_study(bad)


# --- the real 26Q1 cross-check study contract ---------------------------------


def test_real_26q1_study_yaml_loads_and_encodes_the_contract() -> None:
    study = load_study(REAL_26Q1_STUDY)
    assert study.study_id == "wrn-msi-26q1-crosscheck"
    assert study.seed == 20260317
    assert list(study.arms) == ["crispr"]
    assert study.arms["crispr"].adapter == "depmap-26q1-unpinned"
    # ADR-0008 Track 2 declaration with the mandatory banner wording.
    assert study.data_track is not None
    assert study.data_track.track == "unpinned-cross-check"
    assert "UNPINNED CROSS-CHECK" in study.data_track.banner
    assert "2026-08-17-wrn-msi-chan2019-002" in study.data_track.banner
    assert "never replaces the pinned anchor" in study.data_track.banner
    # Same claim, same instrument, same frozen guardrails as study 0001.
    wrn = load_study(REAL_STUDY)
    assert study.claim.verbatim == wrn.claim.verbatim
    assert study.claim.published_cohorts == {"crispr": wrn.claim.published_cohorts["crispr"]}
    assert study.guardrails.model_dump() == wrn.guardrails.model_dump()
    assert not isinstance(study.label_instrument, HotspotLabelInstrument)
    assert study.label_instrument.substitution == "none"
    assert study.label_instrument.key_column == "CCLE_ID"
    cross_check = study.label_instrument.cross_check
    assert cross_check is not None
    assert "OmicsGlobalSignatures" in cross_check.instrument
    assert "IsDefaultEntryForModel" in cross_check.instrument
    assert cross_check.thresholds == [10, 20, 30]
    assert study.lineage_mapping.values == wrn.lineage_mapping.values
    # RECQL4 is testable on 26Q1: in the negative controls AND the family.
    assert set(study.falsification.negative_controls) == {"BLM", "RECQL", "RECQL4", "RECQL5"}
    assert "RECQL4" in study.falsification.restricted.family.always_include
    assert study.falsification.permutations.n_iterations == 1000
    # The 18Q4-CERES concordance is report-only (no same-version pairing here).
    assert len(study.concordance) == 1
    assert study.concordance[0].chan_column == "CRISPR_WRN_CERES"
    assert study.concordance[0].halt_below_pearson is None
    # Cross-release reference: the pinned anchor's processed parquet.
    assert study.cross_release is not None
    assert study.cross_release.reference_parquet == (
        "processed/depmap/24q4/crispr_gene_effect.parquet"
    )
    assert study.cross_release.genes == ["WRN"]
    assert "24Q4" in study.cross_release.reference_release
    # Verdict targets: exactly the contracted set, with the two vocabularies.
    targets = {t.target_id: t for t in study.verdict_targets}
    assert set(targets) == {
        "chan-wrn-top-26q1",
        "recql4-negative-control-26q1",
        "blm-negative-control-26q1",
        "recql-negative-control-26q1",
        "recql5-negative-control-26q1",
        "pinned-result-stability",
        "per-line-wrn-concordance-24q4-26q1",
    }
    top = targets["chan-wrn-top-26q1"]
    assert (top.kind, top.target_class) == ("rank_primary", "published-claim")
    assert (top.gene, top.expected_rank, top.expected_direction) == ("WRN", 1, "negative")
    recql4 = targets["recql4-negative-control-26q1"]
    assert (recql4.kind, recql4.target_class) == ("negative_control", "published-claim")
    assert recql4.gene == "RECQL4"
    for gene in ("BLM", "RECQL", "RECQL5"):
        family = targets[f"{gene.lower()}-negative-control-26q1"]
        assert (family.kind, family.gene) == ("negative_control", gene)
    stability = targets["pinned-result-stability"]
    assert (stability.kind, stability.target_class) == ("effect_stability", "internal-control")
    assert stability.reference_mean_difference == -0.702
    assert stability.tolerance_fraction == 0.5
    assert (stability.expected_rank, stability.weak_max_rank) == (1, 5)
    concordance_target = targets["per-line-wrn-concordance-24q4-26q1"]
    assert concordance_target.kind == "cross_release_concordance"
    assert concordance_target.target_class == "internal-control"
    assert (concordance_target.min_pearson, concordance_target.weak_min_pearson) == (0.90, 0.70)
    assert concordance_target.min_n == 100
    # Honest framing: the anchor is never superseded; thresholds are declared
    # LANTERN-chosen; the label-coverage shrink is a declared delta.
    assert any("NOT SUPERSEDED" in item for item in study.negative_untested)
    assert any("LANTERN-chosen" in item for item in study.limitations)
    assert any(
        d.delta_class == "scope" and "EXCLUDED-UNLABELED" in d.description
        for d in study.declared_deltas
    )
    assert any(
        d.delta_class == "data_version" and "26Q1" in d.description for d in study.declared_deltas
    )


# --- end-to-end pipeline on an unpinned-cross-check synthetic study -----------

X_UNLABELED_MODELS = ["ACH-000801", "ACH-000802"]  # screened, no label -> EXCLUDED-UNLABELED


def _write_26q1_fixture_data(data_root: Path, rng: np.random.Generator) -> None:
    """Processed fixtures for an unpinned-cross-check style study.

    26q1-unpinned processed tree + the pinned 24q4 reference parquet the
    cross-release stage reads. SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE.
    """
    n_msi, n_mss = len(MSI_LINES), len(MSS_LINES)

    def col(msi_mean: float, mss_mean: float) -> np.ndarray:  # type: ignore[type-arg]
        return np.concatenate(
            [rng.normal(msi_mean, 0.05, n_msi), rng.normal(mss_mean, 0.05, n_mss)]
        )

    gene1 = col(-1.5, -0.05)  # planted top dependency
    gene2 = col(-0.65, -0.05)  # planted second hit — a DELIBERATE negative-control failure
    ctrl1 = col(0.0, 0.0)  # well-behaved negative control
    ctrl2 = col(0.0, 0.0)

    model_rows = []
    lineages = (
        ["Bowel"] * 4
        + ["Uterus"] * 2
        + ["Lung"] * 2
        + ["Bowel"] * 3
        + ["Uterus"] * 2
        + ["Lung"] * 4
    )
    labeled_lines = MSI_LINES + MSS_LINES
    for i, line in enumerate(ALL_LINES, start=1):
        model_id = "ACH-000116" if line == CONFLICT_LINE else f"ACH-{i:06d}"
        lineage = lineages[i - 1] if i <= len(lineages) else "Lung"
        model_rows.append({"ModelID": model_id, "CCLEName": line, "OncotreeLineage": lineage})
    for extra in X_UNLABELED_MODELS:
        model_rows.append({"ModelID": extra, "CCLEName": f"{extra}_SYN", "OncotreeLineage": "Lung"})
    model = pd.DataFrame(model_rows)

    depmap_dir = data_root / "processed" / "depmap" / "26q1-unpinned"
    depmap_dir.mkdir(parents=True)
    model.to_parquet(depmap_dir / "model.parquet", index=False)

    # 26q1 matrix: labeled lines minus the join-conflict line, PLUS two
    # screened-but-unlabeled models (planted EXCLUDED-UNLABELED cases).
    matrix_lines = [line for line in labeled_lines if line != CONFLICT_LINE]
    matrix_ids = [f"ACH-{ALL_LINES.index(line) + 1:06d}" for line in matrix_lines]
    keep = [ALL_LINES.index(line) for line in matrix_lines]
    extra_scores = rng.normal(0.0, 0.05, len(X_UNLABELED_MODELS))
    crispr = pd.DataFrame(
        {
            "ModelID": matrix_ids + X_UNLABELED_MODELS,
            GENE1: np.concatenate([gene1[keep], extra_scores]),
            GENE2: np.concatenate([gene2[keep], extra_scores]),
            CTRL1: np.concatenate([ctrl1[keep], extra_scores]),
            CTRL2: np.concatenate([ctrl2[keep], extra_scores]),
        }
    )
    crispr.to_parquet(depmap_dir / "crispr_gene_effect.parquet", index=False)

    # Global signatures: default-entry filtered (primary) + unfiltered table.
    signatures_default = pd.DataFrame(
        {
            "SequencingID": [f"CDS-{i:04d}" for i in range(len(crispr))],
            "ModelID": list(crispr["ModelID"]),
            "IsDefaultEntryForModel": "Yes",
            "MSIScore": [40.0] * n_msi + [3.0] * (len(crispr) - n_msi),
        }
    )
    signatures_default.to_parquet(depmap_dir / "global_signatures.parquet", index=False)
    signatures_full = pd.concat(
        [
            signatures_default,
            pd.DataFrame(
                {
                    "SequencingID": ["CDS-X001"],
                    "ModelID": [str(crispr["ModelID"].iloc[0])],
                    "IsDefaultEntryForModel": "No",
                    "MSIScore": [99.0],
                }
            ),
        ],
        ignore_index=True,
    )
    signatures_full.to_parquet(depmap_dir / "global_signatures_unfiltered.parquet", index=False)

    # Pinned 24q4 reference matrix: a SUBSET of models, small noise vs 26q1
    # (Chronos re-fit analog) — the cross-release stage reads this parquet.
    reference_dir = data_root / "processed" / "depmap" / "24q4"
    reference_dir.mkdir(parents=True)
    shared = matrix_ids[:12]
    shared_keep = keep[:12]
    reference = pd.DataFrame(
        {
            "ModelID": shared,
            GENE1: gene1[shared_keep] + rng.normal(0.0, 0.02, len(shared)),
            GENE2: gene2[shared_keep] + rng.normal(0.0, 0.02, len(shared)),
        }
    )
    reference.to_parquet(reference_dir / "crispr_gene_effect.parquet", index=False)

    # Label instrument fixtures (Chan-style + Ghandi-style).
    msi_dir = data_root / "processed" / "msi-labels"
    msi_dir.mkdir(parents=True)
    ceres = np.full(len(ALL_LINES), np.nan)
    for line in matrix_lines:
        idx = ALL_LINES.index(line)
        ceres[idx] = gene1[idx] + float(rng.normal(0.0, 0.02))
    chan = pd.DataFrame(
        {
            "CCLE_ID": ALL_LINES,
            "CCLE_MSI": ["MSI"] * n_msi + ["MSS"] * n_mss + ["indeterminate"] * 2 + ["NA"],
            "CRISPR_WRN_CERES": ceres,
        }
    )
    chan.to_parquet(msi_dir / "chan2019_supp_t1.parquet", index=False)
    ghandi = pd.DataFrame(
        {
            "CCLE_ID": [line for line in ALL_LINES if line != FALLBACK_LINE],
            "depMapID": [
                f"ACH-{i:06d}" for i, line in enumerate(ALL_LINES, start=1) if line != FALLBACK_LINE
            ],
        }
    )
    ghandi.to_parquet(msi_dir / "ghandi2019_msi_calls.parquet", index=False)


def _26q1_study_dict() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "study_id": "syn-26q1-crosscheck-e2e",
        "slug": "syn-26q1-crosscheck-e2e",
        "title": "Synthetic unpinned cross-check end-to-end exercise",
        "seed": 2026,
        "data_track": {
            "track": "unpinned-cross-check",
            "banner": (
                "UNPINNED CROSS-CHECK (ADR-0008 Track 2). SYNTHETIC fixture "
                "release; corroborates but never replaces the synthetic anchor."
            ),
        },
        "claim": {
            "verbatim": "SYNGENE1 is the top planted dependency in synthetic MSI lines.",
            "citation_key": "fixture",
            "figure": "Fig. 0",
            "published_cohorts": {"crispr": {"n_msi": 8, "n_mss": 8}},
        },
        "citations": {
            "fixture": {
                "text": "Synthetic fixture claim (SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE).",
                "verified_at_url": "fixture://synthetic",
            }
        },
        "declared_deltas": [
            {
                "delta_class": "data_version",
                "arm": "crispr",
                "description": "Synthetic unpinned release vs the synthetic pinned anchor.",
            }
        ],
        "label_instrument": {
            "name": "synthetic Chan-style labels",
            "substitution": "none",
            "key_column": "CCLE_ID",
            "label_column": "CCLE_MSI",
            "msi_value": "MSI",
            "mss_value": "MSS",
            "excluded_values": ["indeterminate", "NA"],
            "upstream_validation": "synthetic Ghandi-style depMapID table",
            "cross_check": {
                "instrument": "synthetic MSIScore (default-entry filtered)",
                "role": "cross-check-only",
                "score_column": "MSIScore",
                "thresholds": [10, 20, 30],
            },
        },
        "arms": {
            "crispr": {
                "display_name": "Synthetic Arm A' (unpinned CRISPR-style)",
                "adapter": "depmap-26q1-unpinned",
                "dataset_id": "crispr-gene-effect",
                "score_units": "synthetic gene-effect units",
                "join": {
                    "primary": "ghandi depMapID -> ModelID",
                    "validation": "CCLE_ID -> CCLEName -> ModelID",
                    "fallback": "CCLEName join when absent from ghandi",
                },
            }
        },
        "guardrails": {
            "min_models_per_arm": 3,
            "max_missing_fraction_per_arm": 0.2,
            "hit_q_threshold": 0.05,
            "hit_min_abs_mean_difference": 0.2,
            "confidence_level": 0.95,
            "ranking_note": "effect primary among hits; q secondary; symbol tie-break",
        },
        "falsification": {
            "expected_top_gene": "SYNGENE1",
            "negative_controls": ["SYNCTRL1", "SYNGENE2", "SYNABSENT"],
            "permutations": {"n_iterations": 25, "lineage_preserving": True},
            "restricted": {
                "lineages": ["colorectal", "endometrial"],
                "family": {
                    "pan_cancer_top_n": 2,
                    "always_include": ["SYNGENE1", "SYNGENE2", "SYNCTRL1"],
                },
            },
        },
        "lineage_mapping": {
            "source_column": "OncotreeLineage",
            "read_from": "synthetic model fixture",
            "values": {"colorectal": "Bowel", "endometrial": "Uterus"},
            "note": "synthetic mapping",
        },
        "concordance": [
            {
                "arm": "crispr",
                "gene": "SYNGENE1",
                "chan_column": "CRISPR_WRN_CERES",
                "halt_below_pearson": None,
            }
        ],
        "cross_release": {
            "reference_release": "SYN pinned anchor release",
            "reference_parquet": "processed/depmap/24q4/crispr_gene_effect.parquet",
            "key_column": "ModelID",
            "arm": "crispr",
            "genes": ["SYNGENE1"],
            "note": "Reference is the synthetic pinned processed parquet.",
        },
        "anomaly_checks": [],
        "verdict_targets": [
            {
                "target_id": "x-top-26q1",
                "kind": "rank_primary",
                "arm": "crispr",
                "gene": "SYNGENE1",
                "expected_rank": 1,
                "expected_direction": "negative",
                "description": "planted top gene on the unpinned release",
                "published": "planted rank 1",
            },
            {
                "target_id": "x-negctrl-pass",
                "kind": "negative_control",
                "arm": "crispr",
                "gene": "SYNCTRL1",
                "description": "well-behaved negative control",
                "published": "planted non-selective",
            },
            {
                "target_id": "x-negctrl-fail",
                "kind": "negative_control",
                "arm": "crispr",
                "gene": "SYNGENE2",
                "description": "DELIBERATE negative-control failure (planted hit)",
                "published": "planted as a hit to exercise DISCORDANT",
            },
            {
                "target_id": "x-negctrl-absent",
                "kind": "negative_control",
                "arm": "crispr",
                "gene": "SYNABSENT",
                "description": "negative control absent from the matrix",
                "published": "UNTESTABLE case",
            },
            {
                "target_id": "x-stability",
                "kind": "effect_stability",
                "target_class": "internal-control",
                "arm": "crispr",
                "gene": "SYNGENE1",
                "reference_mean_difference": -1.4,
                "tolerance_fraction": 0.5,
                "expected_rank": 1,
                "weak_max_rank": 5,
                "expected_direction": "negative",
                "description": "stability vs the synthetic pinned value",
                "published": "internal control; no published statement",
            },
            {
                "target_id": "x-cross-release",
                "kind": "cross_release_concordance",
                "target_class": "internal-control",
                "arm": "crispr",
                "gene": "SYNGENE1",
                "min_pearson": 0.9,
                "weak_min_pearson": 0.7,
                "min_n": 10,
                "description": "per-line concordance across the two synthetic releases",
                "published": "internal robustness metric; no published statement",
            },
        ],
        "limitations": ["Synthetic fixture: every effect was planted by construction."],
        "negative_untested": ["The synthetic anchor is not superseded by this cross-check."],
    }


@pytest.fixture(scope="module")
def crosscheck_run(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Run the full pipeline once on the unpinned-cross-check synthetic study."""
    root = tmp_path_factory.mktemp("reproduce-26q1-e2e")
    data_root = root / "data"
    runs_root = root / "runs"
    _write_26q1_fixture_data(data_root, np.random.default_rng(20260317))
    study_path = root / "studies" / "syn-26q1-crosscheck-e2e.yaml"
    study_path.parent.mkdir()
    study_path.write_text(yaml.safe_dump(_26q1_study_dict()), encoding="utf-8")
    summary = run_reproduction(
        study_path, data_root=data_root, runs_root=runs_root, log_level="WARNING"
    )
    return {
        "summary": summary,
        "root": root,
        "report": summary.report_path.read_text(encoding="utf-8"),
        "payload": json.loads(summary.json_path.read_text(encoding="utf-8")),
    }


def test_26q1_e2e_verdicts_cover_both_vocabularies(crosscheck_run: dict[str, Any]) -> None:
    verdicts = {v.target_id: v.verdict for v in crosscheck_run["summary"].verdicts}
    assert verdicts == {
        "x-top-26q1": "REPRODUCED-DIRECTION",
        "x-negctrl-pass": "REPRODUCED-DIRECTION",
        # The planted hit among the negative controls is reported DISCORDANT —
        # never softened, never hidden.
        "x-negctrl-fail": "DISCORDANT",
        "x-negctrl-absent": "UNTESTABLE",
        "x-stability": "DIRECTION-HOLDS",
        "x-cross-release": "DIRECTION-HOLDS",
    }
    classes = {v.target_id: v.target_class for v in crosscheck_run["summary"].verdicts}
    assert classes["x-stability"] == "internal-control"
    assert classes["x-cross-release"] == "internal-control"
    assert classes["x-negctrl-fail"] == "published-claim"


def test_26q1_e2e_cohort_reports_unlabeled_models_prominently(
    crosscheck_run: dict[str, Any],
) -> None:
    summary = crosscheck_run["summary"]
    # 8 MSI + 9 MSS labeled, minus 1 join conflict (MSS) = 8/8.
    assert summary.arm_cohorts == {"crispr": (8, 8)}
    payload = crosscheck_run["payload"]
    steps = {step["step"]: step for step in payload["cohorts"]["crispr"]["steps"]}
    unlabeled = steps["crispr-matrix-models-unlabeled"]
    # 16 labeled matrix models + the 2 planted unlabeled screened models.
    assert unlabeled["counts"] == {"matrix_models": 18, "excluded_unlabeled": 2}
    assert "EXCLUDED-UNLABELED" in unlabeled["detail"]
    assert "never folded into either cohort" in unlabeled["detail"]
    assert "excluded_unlabeled=2" in crosscheck_run["report"]


def test_26q1_e2e_cross_release_stage_and_payload(crosscheck_run: dict[str, Any]) -> None:
    payload = crosscheck_run["payload"]
    cross = payload["cross_release"]
    assert cross["reference_release"] == "SYN pinned anchor release"
    assert cross["reference_parquet"] == "processed/depmap/24q4/crispr_gene_effect.parquet"
    reference_path = (
        crosscheck_run["root"]
        / "data"
        / "processed"
        / "depmap"
        / "24q4"
        / "crispr_gene_effect.parquet"
    )
    assert cross["reference_sha256"] == sha256_file(reference_path)
    (row,) = cross["results"]
    assert row["gene"] == "SYNGENE1"
    assert row["n"] == 12  # the planted shared-model subset
    assert row["pearson"] > 0.99
    assert row["figure"] == "figures/cross_release_crispr_syngene1.png"
    figures = sorted(
        path.name for path in (crosscheck_run["summary"].run_root / "figures").iterdir()
    )
    assert figures == [
        "concordance_crispr_syngene1.png",
        "cross_release_crispr_syngene1.png",
        "syngene1_by_cohort_crispr.png",
        "volcano_crispr.png",
    ]


def test_26q1_e2e_report_carries_the_unpinned_banner_near_the_top(
    crosscheck_run: dict[str, Any],
) -> None:
    report = crosscheck_run["report"]
    banner_pos = report.find("UNPINNED CROSS-CHECK")
    claim_pos = report.find("## Claim under reproduction")
    assert 0 <= banner_pos < claim_pos  # near the top, before any content section
    assert "## Cross-release per-line concordance (internal robustness)" in report
    concordance_pos = report.find("## Per-line concordance")
    cross_pos = report.find("## Cross-release per-line concordance")
    battery_pos = report.find("## Falsification battery")
    assert concordance_pos < cross_pos < battery_pos
    assert "**DIRECTION-HOLDS** (internal control)" in report
    assert "**DISCORDANT**" in report  # the planted control failure is visible
    assert "No halt gate" in report or "no halt gate" in report
    # The payload carries the track declaration verbatim.
    assert crosscheck_run["payload"]["data_track"]["track"] == "unpinned-cross-check"


def test_26q1_e2e_provenance_and_metadata_carry_the_unpinned_label(
    crosscheck_run: dict[str, Any],
) -> None:
    run_root = crosscheck_run["summary"].run_root
    chain = ProvenanceChain.from_json(run_root / "provenance.json")
    chain.validate()
    kinds: dict[str, int] = {}
    for record in chain.records():
        kinds[record.kind] = kinds.get(record.kind, 0) + 1
    assert kinds == {
        "source_dataset": 3,  # depmap-26q1-unpinned, chan, ghandi
        "imported_artifact": 4,  # crispr, model, global-signatures, msi-labels
        "analysis": 3,  # arm scan + battery + cross-release concordance
        "result": 2,  # arm results + final report
    }
    cross_analysis = next(
        r for r in chain.records() if r.name.endswith("cross-release-concordance")
    )
    assert cross_analysis.parameters["reference_release"] == "SYN pinned anchor release"
    assert "SYNGENE1" in cross_analysis.parameters["results"]
    # The final result chains through the cross-release analysis too.
    final = next(r for r in chain.records() if r.name.endswith("reproduction-report"))
    assert cross_analysis.id in final.input_ids
    metadata = json.loads((run_root / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["status"] == "completed"
    assert "depmap-26q1-unpinned" in metadata["dataset_versions"]
    # The signatures cross-check ran off the default-entry filtered table.
    cross_check = crosscheck_run["payload"]["battery"]["msi_score_cross_check"]
    assert cross_check is not None
    assert cross_check["confusion_matrices"][1]["accuracy"] == pytest.approx(1.0)


def test_mixing_depmap_release_entries_across_arms_is_rejected(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_26q1_fixture_data(data_root, np.random.default_rng(7))
    study = _26q1_study_dict()
    study["arms"]["crispr24"] = {
        **study["arms"]["crispr"],
        "adapter": "depmap",
    }
    study_path = tmp_path / "study.yaml"
    study_path.write_text(yaml.safe_dump(study), encoding="utf-8")
    with pytest.raises(ReproductionError, match="cannot mix depmap release entries"):
        run_reproduction(study_path, data_root=data_root, runs_root=tmp_path / "runs")


def test_missing_cross_release_reference_parquet_fails_before_any_scan(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_26q1_fixture_data(data_root, np.random.default_rng(7))
    reference = data_root / "processed" / "depmap" / "24q4" / "crispr_gene_effect.parquet"
    reference.unlink()
    study_path = tmp_path / "study.yaml"
    study_path.write_text(yaml.safe_dump(_26q1_study_dict()), encoding="utf-8")
    with pytest.raises(ReproductionError, match="cross-release reference parquet not found"):
        run_reproduction(study_path, data_root=data_root, runs_root=tmp_path / "runs")
    assert not (tmp_path / "runs").exists()  # fails before a run directory is created
