"""Tests for lantern.analysis.statistics.moderated against hand-computed values.

All fixture arrays are SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE.

The fixture geometry is the ADR-0013 hand-computable case: two lineages by
two biomarker groups, small enough that the lineage-adjusted OLS coefficient
can be verified by hand and against ``np.linalg.lstsq``, and the moderated
statistics against the Smyth 2004 closed-form relationships.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from scipy import stats
from statsmodels.stats.multitest import multipletests

from lantern.analysis.statistics import (
    EXCLUSION_CONSTANT_SCORE,
    EXCLUSION_INSUFFICIENT_DF,
    EXCLUSION_INSUFFICIENT_N,
    EXCLUSION_RANK_DEFICIENT,
    ModeratedScanResult,
    benjamini_hochberg,
    benjamini_yekutieli,
    estimable_columns,
    grouped_permutation_masks,
    lineage_design_matrix,
    moderated_permutation_hit_counts,
    moderated_scan,
    ols_scan,
    welch_scan,
)

# 16 samples: two lineages x two biomarker groups, 4 per cell (balanced).
LINEAGE = np.array(["gi"] * 8 + ["lung"] * 8)
BIOMARKER = np.array([True] * 4 + [False] * 4 + [True] * 4 + [False] * 4)

# Hand-computable gene: cell means gi/B1=1, gi/B0=4, lung/B1=6, lung/B0=8.
# Balanced design => biomarker coefficient = mean of within-lineage
# differences = ((1-4) + (6-8)) / 2 = -2.5.
HAND_GENE = [0.0, 2.0, 1.0, 1.0, 3.0, 5.0, 4.0, 4.0, 5.0, 7.0, 6.0, 6.0, 7.0, 9.0, 8.0, 8.0]
HAND_COEFFICIENT = -2.5


def _heterogeneous_frame(planted: bool = True) -> pd.DataFrame:
    """SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE: spread-variance genes.

    Gene scales are spread widely so fitFDist estimates a finite prior; one
    optional planted biomarker effect on G0 within both lineages.
    """
    rng = np.random.default_rng(17)
    scales = np.linspace(0.2, 2.5, 12)
    frame = pd.DataFrame(
        rng.normal(0.0, 1.0, size=(16, 12)) * scales,
        columns=[f"G{i}" for i in range(12)],
    )
    if planted:
        frame.loc[BIOMARKER, "G0"] -= 2.0
    return frame


# --- design matrix ----------------------------------------------------------


def test_lineage_design_matrix_structure_reference_and_biomarker_last() -> None:
    design, columns, reference = lineage_design_matrix(BIOMARKER, LINEAGE)
    assert columns == ["intercept", "lineage[lung]", "biomarker"]
    assert reference == "gi"
    assert design.shape == (16, 3)
    assert np.array_equal(design[:, 0], np.ones(16))
    assert np.array_equal(design[:, 1], (LINEAGE == "lung").astype(float))
    assert np.array_equal(design[:, 2], BIOMARKER.astype(float))  # tested term LAST


def test_lineage_design_matrix_single_lineage_reduces_to_biomarker_only() -> None:
    design, columns, reference = lineage_design_matrix(BIOMARKER, np.array(["gi"] * 16))
    assert columns == ["intercept", "biomarker"]
    assert reference == "gi"
    assert design.shape == (16, 2)


def test_lineage_design_matrix_rejects_degenerate_inputs() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        lineage_design_matrix(np.ones(16, dtype=bool), LINEAGE)
    with pytest.raises(ValueError, match="non-empty"):
        lineage_design_matrix(np.zeros(16, dtype=bool), LINEAGE)
    with pytest.raises(ValueError, match="same shape"):
        lineage_design_matrix(BIOMARKER, LINEAGE[:-1])
    # Biomarker == lineage indicator: adjusted effect not estimable.
    confounded = LINEAGE == "lung"
    with pytest.raises(ValueError, match="rank deficient"):
        lineage_design_matrix(confounded, LINEAGE)


# --- hand-computed coefficient ----------------------------------------------


def test_moderated_coefficient_hand_computed_balanced_two_by_two() -> None:
    rng = np.random.default_rng(2)
    scores = _heterogeneous_frame(planted=False)
    scores["G_HAND"] = HAND_GENE
    scores["G_NOISE"] = rng.normal(0.0, 1.0, 16)
    result = moderated_scan(scores, BIOMARKER, LINEAGE)
    row = result.table.set_index("gene").loc["G_HAND"]
    assert row["coefficient"] == pytest.approx(HAND_COEFFICIENT, abs=1e-10)
    # Cross-check the hand value against an independent lstsq fit.
    design, _, _ = lineage_design_matrix(BIOMARKER, LINEAGE)
    beta = np.linalg.lstsq(design, np.asarray(HAND_GENE), rcond=None)[0]
    assert beta[-1] == pytest.approx(HAND_COEFFICIENT, abs=1e-10)
    assert row["n_biomarker"] == 8
    assert row["n_reference"] == 8
    assert row["df_residual"] == pytest.approx(13.0)  # 16 samples - 3 coefficients


def test_moderated_scan_removes_lineage_confounding() -> None:
    """A gene driven purely by lineage must not surface as a biomarker effect.

    Biomarker prevalence differs by lineage (6/8 in gi vs 1/8 in lung), so the
    unadjusted Welch scan reports a large spurious difference; the
    lineage-adjusted coefficient stays at noise scale.
    """
    rng = np.random.default_rng(11)
    mask = np.array([True] * 6 + [False] * 2 + [True] * 1 + [False] * 7)
    lineage_gene = np.where(LINEAGE == "lung", 5.0, 0.0) + rng.normal(0.0, 0.1, 16)
    scores = _heterogeneous_frame(planted=False)
    scores["G_LINEAGE"] = lineage_gene
    naive = welch_scan(scores.to_numpy(), mask)
    column = list(scores.columns).index("G_LINEAGE")
    assert abs(naive.mean_difference[0, column]) > 2.0  # unadjusted: large spurious effect
    result = moderated_scan(scores, mask, LINEAGE)
    row = result.table.set_index("gene").loc["G_LINEAGE"]
    assert abs(row["coefficient"]) < 0.5  # adjusted: noise scale
    assert row["q_bh"] > 0.2


# --- inmoose vs vectorized OLS cross-check ----------------------------------


def test_inmoose_coefficients_match_ols_cross_check_exactly() -> None:
    scores = _heterogeneous_frame()
    moderated = moderated_scan(scores, BIOMARKER, LINEAGE).table.set_index("gene")
    ols = ols_scan(scores, BIOMARKER, LINEAGE).set_index("gene")
    assert np.abs(moderated["coefficient"] - ols["coefficient"]).max() < 1e-10
    assert np.abs(moderated["sigma"] - ols["sigma"]).max() < 1e-10
    assert np.abs(moderated["df_residual"] - ols["df_residual"]).max() == 0.0


def test_moderation_touches_only_variances_not_coefficients() -> None:
    """The documented SE relationship: se_mod / se_ols == sqrt(s2_post) / sigma.

    Equivalently both scans share the same unscaled coefficient SD from the
    design; moderation rescales it by the posterior instead of the sample
    residual SD. Coefficients and CIs stay in native score units.
    """
    scores = _heterogeneous_frame()
    moderated = moderated_scan(scores, BIOMARKER, LINEAGE).table.set_index("gene")
    ols = ols_scan(scores, BIOMARKER, LINEAGE).set_index("gene")
    expected_ratio = np.sqrt(moderated["s2_post"]) / moderated["sigma"]
    observed_ratio = moderated["standard_error"] / ols["standard_error"]
    assert np.abs(observed_ratio - expected_ratio).max() < 1e-10
    # Same unscaled SD recovered from either scan.
    unscaled_moderated = moderated["standard_error"] / np.sqrt(moderated["s2_post"])
    unscaled_ols = ols["standard_error"] / ols["sigma"]
    assert np.abs(unscaled_moderated - unscaled_ols).max() < 1e-10
    # Moderated t differs from classical t by exactly the inverse ratio.
    expected_t = ols["t_statistic"] * ols["standard_error"] / moderated["standard_error"]
    assert np.abs(moderated["t_statistic"] - expected_t).max() < 1e-8


def test_ols_scan_matches_per_gene_lstsq_and_scipy() -> None:
    scores = _heterogeneous_frame()
    ols = ols_scan(scores, BIOMARKER, LINEAGE).set_index("gene")
    design, _, _ = lineage_design_matrix(BIOMARKER, LINEAGE)
    df = 16 - 3
    xtx_inv = np.linalg.inv(design.T @ design)
    for gene in scores.columns:
        y = scores[gene].to_numpy()
        beta = np.linalg.lstsq(design, y, rcond=None)[0]
        residual = y - design @ beta
        sigma2 = float(residual @ residual) / df
        se = math.sqrt(sigma2 * xtx_inv[-1, -1])
        t = beta[-1] / se
        row = ols.loc[gene]
        assert row["coefficient"] == pytest.approx(beta[-1], abs=1e-10)
        assert row["standard_error"] == pytest.approx(se, abs=1e-10)
        assert row["t_statistic"] == pytest.approx(t, abs=1e-8)
        assert row["p_value"] == pytest.approx(2.0 * stats.t.sf(abs(t), df))
        half = stats.t.ppf(0.975, df) * se
        assert row["ci_low"] == pytest.approx(beta[-1] - half)
        assert row["ci_high"] == pytest.approx(beta[-1] + half)


def test_ols_scan_rejects_missing_values() -> None:
    scores = _heterogeneous_frame()
    scores.iloc[3, 1] = np.nan
    with pytest.raises(ValueError, match="complete-case"):
        ols_scan(scores, BIOMARKER, LINEAGE)


# --- moderation: Smyth 2004 relationships -----------------------------------


def test_moderation_shrinks_variances_toward_prior_by_smyth_formula() -> None:
    scores = _heterogeneous_frame()
    scores.iloc[[0, 5, 9], 7] = np.nan  # one gene with fewer residual df
    result = moderated_scan(scores, BIOMARKER, LINEAGE)
    assert math.isfinite(result.df_prior)  # heterogeneous variances => finite prior
    table = result.table[result.table["tested"]].set_index("gene")
    d0, s0 = result.df_prior, result.s2_prior
    df = table["df_residual"].to_numpy()
    sample_var = table["sigma"].to_numpy() ** 2
    # Smyth 2004 eq. for the posterior variance, exactly.
    expected = (d0 * s0 + df * sample_var) / (d0 + df)
    assert table["s2_post"].to_numpy() == pytest.approx(expected, rel=1e-12)
    # Direction: s2_post lies strictly between the sample variance and prior.
    above = sample_var > s0
    assert np.all(table["s2_post"].to_numpy()[above] < sample_var[above])
    assert np.all(table["s2_post"].to_numpy()[~above] > sample_var[~above])
    # df_total = df_residual + df_prior (below the pooled cap here) — per
    # gene, i.e. the reduced-df gene keeps its own smaller df_total. This is
    # exactly what the tmixture aliasing shim protects (see module docstring).
    assert table["df_total"].to_numpy() == pytest.approx(df + d0)
    # And the moderated p-values are consistent with t at those df.
    expected_p = 2.0 * stats.t.sf(np.abs(table["t_statistic"]), table["df_total"])
    assert table["p_value"].to_numpy() == pytest.approx(expected_p, rel=1e-10)


def test_smaller_df_gene_is_shrunk_harder_toward_prior() -> None:
    scores = _heterogeneous_frame()
    scores.iloc[[0, 5, 9], 7] = np.nan
    result = moderated_scan(scores, BIOMARKER, LINEAGE)
    table = result.table[result.table["tested"]].set_index("gene")
    # Shrink weight on the sample variance is df / (df + d0): strictly smaller
    # for the missing-data gene (df 10) than for complete genes (df 13).
    weight = table["df_residual"] / (table["df_residual"] + result.df_prior)
    assert weight.loc["G7"] < weight.loc["G0"]
    d = table["df_residual"]
    s2, s2_post = table["sigma"] ** 2, table["s2_post"]
    retained = (s2_post - result.s2_prior) / (s2 - result.s2_prior)
    assert retained.loc["G7"] == pytest.approx(weight.loc["G7"], rel=1e-9)
    assert retained.loc["G0"] == pytest.approx(d.loc["G0"] / (d.loc["G0"] + result.df_prior))


def test_moderated_ci_matches_documented_formula() -> None:
    scores = _heterogeneous_frame()
    result = moderated_scan(scores, BIOMARKER, LINEAGE, confidence_level=0.90)
    table = result.table[result.table["tested"]]
    half = stats.t.ppf(0.95, table["df_total"]) * table["standard_error"]
    assert table["ci_low"].to_numpy() == pytest.approx(
        (table["coefficient"] - half).to_numpy(), rel=1e-10
    )
    assert table["ci_high"].to_numpy() == pytest.approx(
        (table["coefficient"] + half).to_numpy(), rel=1e-10
    )


def test_infinite_df_prior_total_shrinkage_completes() -> None:
    """Homogeneous variances => fitFDist estimates df_prior = inf.

    This is the exact input class that crashes unshimmed inmoose 0.9.1
    (KeyError: -2 in the eBayes B-statistic block). With the documented
    df_prior type shim the scan completes and reports limma's limiting
    behavior: s2_post == s2_prior and df_total == pooled residual df.
    """
    rng = np.random.default_rng(23)
    base = rng.normal(0.0, 1.0, 16)
    scores = pd.DataFrame(
        {f"G{i}": base + float(i) for i in range(6)}  # identical variances
    )
    result = moderated_scan(scores, BIOMARKER, LINEAGE)
    assert math.isinf(result.df_prior)
    table = result.table
    assert table["tested"].all()
    assert table["s2_post"].to_numpy() == pytest.approx(result.s2_prior, rel=1e-12)
    pooled_df = table["df_residual"].sum()
    assert table["df_total"].to_numpy() == pytest.approx(pooled_df)
    assert np.all(np.isfinite(table["p_value"].to_numpy()))


# --- missing values and exclusions ------------------------------------------


def test_missing_values_match_reduced_design_ols_per_gene() -> None:
    scores = _heterogeneous_frame()
    scores.iloc[[1, 6, 12], 4] = np.nan
    result = moderated_scan(scores, BIOMARKER, LINEAGE)
    row = result.table.set_index("gene").loc["G4"]
    observed = scores["G4"].notna().to_numpy()
    design, _, _ = lineage_design_matrix(BIOMARKER, LINEAGE)
    beta = np.linalg.lstsq(design[observed], scores["G4"].to_numpy()[observed], rcond=None)[0]
    assert row["coefficient"] == pytest.approx(beta[-1], abs=1e-10)
    assert row["n_biomarker"] == int((BIOMARKER & observed).sum())
    assert row["n_reference"] == int((~BIOMARKER & observed).sum())
    assert row["df_residual"] == pytest.approx(observed.sum() - 3.0)


def test_exclusions_are_reasoned_and_carry_nan_statistics() -> None:
    scores = _heterogeneous_frame()
    scores["G_CONST"] = 1.0
    # Only one finite biomarker value.
    few = scores["G1"].copy()
    few[BIOMARKER] = np.nan
    few.iloc[0] = 0.5
    scores["G_FEW"] = few
    # Observed only where biomarker status IS the lineage: the adjusted effect
    # is genuinely not estimable, and no re-levelling can rescue it.
    confounded = scores["G2"].copy()
    confounded[~((LINEAGE == "gi") & BIOMARKER) & ~((LINEAGE == "lung") & ~BIOMARKER)] = np.nan
    scores["G_CONFOUNDED"] = confounded
    result = moderated_scan(scores, BIOMARKER, LINEAGE)
    table = result.table.set_index("gene")
    assert not table.loc["G_CONST", "tested"]
    assert table.loc["G_CONST", "exclusion"] == EXCLUSION_CONSTANT_SCORE
    assert not table.loc["G_FEW", "tested"]
    assert table.loc["G_FEW", "exclusion"] == EXCLUSION_INSUFFICIENT_N
    assert not table.loc["G_CONFOUNDED", "tested"]
    assert table.loc["G_CONFOUNDED", "exclusion"] == EXCLUSION_RANK_DEFICIENT
    statistic_columns = [
        "coefficient",
        "ci_low",
        "ci_high",
        "standard_error",
        "t_statistic",
        "p_value",
        "q_bh",
        "q_by",
        "sigma",
        "s2_post",
        "adjusted_std_effect",
        "df_residual",
        "df_total",
    ]
    excluded = table.loc[["G_CONST", "G_FEW", "G_CONFOUNDED"], statistic_columns]
    assert excluded.isna().all().all()  # never fabricated numbers
    tested = table[table["tested"]]
    assert (tested["exclusion"] == "").all()
    assert result.n_tested == len(tested)
    # The exclusion ledger accounts for every untested gene by reason.
    assert result.exclusion_counts == {
        EXCLUSION_CONSTANT_SCORE: 1,
        EXCLUSION_INSUFFICIENT_N: 1,
        EXCLUSION_RANK_DEFICIENT: 1,
    }
    assert sum(result.exclusion_counts.values()) == result.n_genes - result.n_tested


def test_unobserved_lineage_level_is_relevelled_not_abandoned() -> None:
    """A gene observed in only one lineage is re-levelled, not dropped.

    Its dummy column is unobservable, but the biomarker effect is perfectly
    estimable on the reduced design — and must equal the reduced-design OLS
    fit exactly.
    """
    scores = _heterogeneous_frame()
    one_lineage = scores["G2"].copy()
    one_lineage[LINEAGE == "lung"] = np.nan
    scores["G_ONE_LINEAGE"] = one_lineage
    result = moderated_scan(scores, BIOMARKER, LINEAGE)
    row = result.table.set_index("gene").loc["G_ONE_LINEAGE"]
    assert bool(row["tested"])
    assert row["exclusion"] == ""
    assert bool(row["relevelled"])
    assert row["n_design_columns"] == 2.0  # intercept + biomarker; lung dummy dropped
    assert result.n_relevelled == 1
    observed = one_lineage.notna().to_numpy()
    reduced = np.column_stack([np.ones(int(observed.sum())), BIOMARKER[observed].astype(float)])
    beta = np.linalg.lstsq(reduced, one_lineage.to_numpy()[observed], rcond=None)[0]
    assert row["coefficient"] == pytest.approx(beta[-1], abs=1e-10)
    assert row["df_residual"] == pytest.approx(observed.sum() - 2.0)
    # Genes fit on the full design are untouched by another gene's re-levelling.
    assert not bool(result.table.set_index("gene").loc["G0", "relevelled"])
    assert result.table.set_index("gene").loc["G0", "n_design_columns"] == 3.0


def test_insufficient_df_exclusion_after_relevelling() -> None:
    # Three lineages => 4 design columns. A gene observed once per biomarker
    # group across three lineages keeps all four columns as estimable, leaving
    # zero residual df — an exclusion re-levelling cannot rescue.
    lineage = np.array(["a"] * 6 + ["b"] * 6 + ["c"] * 6)
    mask = np.array(([True] * 3 + [False] * 3) * 3)
    rng = np.random.default_rng(31)
    scores = pd.DataFrame(
        rng.normal(0.0, 1.0, size=(18, 5)) * np.linspace(0.3, 2.0, 5),
        columns=[f"G{i}" for i in range(5)],
    )
    sparse = np.full(18, np.nan)
    sparse[[0, 3, 6, 15]] = [1.0, 2.0, 3.0, 4.0]  # a+, a-, b+, c-
    scores["G_SPARSE"] = sparse
    result = moderated_scan(scores, mask, lineage)
    row = result.table.set_index("gene").loc["G_SPARSE"]
    assert not row["tested"]
    assert row["exclusion"] == EXCLUSION_INSUFFICIENT_DF


def test_estimable_columns_keeps_the_tested_term_or_reports_none() -> None:
    design, columns, _ = lineage_design_matrix(BIOMARKER, LINEAGE)
    assert columns[-1] == "biomarker"
    # Full design: every column is estimable.
    assert estimable_columns(design) == [0, 1, 2]
    # Lung unobserved: its dummy goes, the tested term stays.
    gi_only = LINEAGE == "gi"
    assert estimable_columns(design[gi_only]) == [0, 2]
    # Biomarker collinear with lineage on the observed rows: not estimable.
    confounded = ((LINEAGE == "gi") & BIOMARKER) | ((LINEAGE == "lung") & ~BIOMARKER)
    assert estimable_columns(design[confounded]) is None


# --- BH / BY q-values -------------------------------------------------------


def test_benjamini_yekutieli_hand_computed() -> None:
    # m=4, harmonic penalty c(4) = 1 + 1/2 + 1/3 + 1/4 = 25/12.
    # BY = monotone(p * m * c / rank): [0.0375, 0.0375, 25/180, 1.0].
    p_values = [0.005, 0.009, 0.05, 0.5]
    expected = [0.0375, 0.0375, 0.05 * 4 / 3 * 25 / 12, 1.0]
    assert benjamini_yekutieli(p_values) == pytest.approx(expected)
    # BY is never smaller than BH.
    assert np.all(benjamini_yekutieli(p_values) >= benjamini_hochberg(p_values) - 1e-12)


def test_benjamini_yekutieli_rejects_bad_input() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        benjamini_yekutieli([])
    with pytest.raises(ValueError, match=r"\[0, 1\]"):
        benjamini_yekutieli([0.5, np.nan])


def test_scan_q_values_match_scipy_and_statsmodels_references() -> None:
    scores = _heterogeneous_frame()
    scores.iloc[[2, 8], 5] = np.nan
    table = moderated_scan(scores, BIOMARKER, LINEAGE).table
    tested = table[table["tested"]]
    p = tested["p_value"].to_numpy()
    scipy_bh = stats.false_discovery_control(p, method="bh")
    scipy_by = stats.false_discovery_control(p, method="by")
    sm_bh = multipletests(p, method="fdr_bh")[1]
    sm_by = multipletests(p, method="fdr_by")[1]
    assert tested["q_bh"].to_numpy() == pytest.approx(np.asarray(scipy_bh))
    assert tested["q_by"].to_numpy() == pytest.approx(np.asarray(scipy_by))
    assert tested["q_bh"].to_numpy() == pytest.approx(sm_bh)
    assert tested["q_by"].to_numpy() == pytest.approx(sm_by)
    # BY (dependence-robust sensitivity) is uniformly the more conservative.
    assert np.all(tested["q_by"].to_numpy() >= tested["q_bh"].to_numpy() - 1e-12)


# --- permutation calibration ------------------------------------------------


def test_moderated_permutation_hit_counts_planted_effect_beats_null() -> None:
    scores = _heterogeneous_frame(planted=False)
    rng = np.random.default_rng(41)
    scores["G_HIT"] = rng.normal(0.0, 0.2, 16)
    scores.loc[BIOMARKER, "G_HIT"] -= 1.5  # planted within both lineages
    observed = moderated_permutation_hit_counts(
        scores,
        BIOMARKER[np.newaxis, :],
        LINEAGE,
        q_threshold=0.05,
        min_abs_coefficient=0.5,
    )
    assert list(observed.columns) == ["n_tested", "n_significant", "n_hits"]
    assert observed.loc[0, "n_tested"] == 13
    assert observed.loc[0, "n_hits"] >= 1
    null_masks = grouped_permutation_masks(BIOMARKER, LINEAGE, 30, np.random.default_rng(7))
    null = moderated_permutation_hit_counts(
        scores,
        null_masks,
        LINEAGE,
        q_threshold=0.05,
        min_abs_coefficient=0.5,
    )
    assert len(null) == 30
    assert null["n_hits"].mean() < observed.loc[0, "n_hits"]


def test_moderated_permutation_hit_counts_is_deterministic() -> None:
    scores = _heterogeneous_frame()
    masks_a = grouped_permutation_masks(BIOMARKER, LINEAGE, 8, np.random.default_rng(13))
    masks_b = grouped_permutation_masks(BIOMARKER, LINEAGE, 8, np.random.default_rng(13))
    counts_a = moderated_permutation_hit_counts(
        scores, masks_a, LINEAGE, q_threshold=0.1, min_abs_coefficient=0.25
    )
    counts_b = moderated_permutation_hit_counts(
        scores, masks_b, LINEAGE, q_threshold=0.1, min_abs_coefficient=0.25
    )
    pd.testing.assert_frame_equal(counts_a, counts_b)


def test_moderated_permutation_hit_counts_rejects_bad_parameters() -> None:
    scores = _heterogeneous_frame()
    with pytest.raises(ValueError, match="q_threshold"):
        moderated_permutation_hit_counts(
            scores, BIOMARKER, LINEAGE, q_threshold=1.5, min_abs_coefficient=0.1
        )
    with pytest.raises(ValueError, match="min_abs_coefficient"):
        moderated_permutation_hit_counts(
            scores, BIOMARKER, LINEAGE, q_threshold=0.05, min_abs_coefficient=-1.0
        )
    with pytest.raises(ValueError, match="masks"):
        moderated_permutation_hit_counts(
            scores, BIOMARKER[:-1], LINEAGE, q_threshold=0.05, min_abs_coefficient=0.1
        )


# --- scan interface and validation ------------------------------------------


def test_moderated_scan_result_metadata_and_immutability() -> None:
    scores = _heterogeneous_frame()
    result = moderated_scan(scores, BIOMARKER, LINEAGE)
    assert isinstance(result, ModeratedScanResult)
    assert result.design_columns == ["intercept", "lineage[lung]", "biomarker"]
    assert result.reference_lineage == "gi"
    assert result.n_samples == 16
    assert result.n_genes == 12
    assert result.n_tested == 12
    assert result.confidence_level == 0.95
    assert result.min_per_group == 2
    with pytest.raises(AttributeError):
        result.df_prior = 0.0  # type: ignore[misc]
    assert list(result.table["gene"]) == list(scores.columns)  # input order kept


def test_moderated_scan_single_lineage_within_lineage_tier() -> None:
    scores = _heterogeneous_frame()
    result = moderated_scan(scores, BIOMARKER, np.array(["gi"] * 16))
    assert result.design_columns == ["intercept", "biomarker"]
    table = result.table
    assert table["tested"].all()
    assert table["df_residual"].to_numpy() == pytest.approx(np.full(12, 14.0))


def test_moderated_scan_rejects_bad_inputs() -> None:
    scores = _heterogeneous_frame()
    with pytest.raises(ValueError, match="min_per_group"):
        moderated_scan(scores, BIOMARKER, LINEAGE, min_per_group=1)
    with pytest.raises(ValueError, match="confidence_level"):
        moderated_scan(scores, BIOMARKER, LINEAGE, confidence_level=1.0)
    with pytest.raises(ValueError, match="non-empty"):
        moderated_scan(pd.DataFrame(index=range(16)), BIOMARKER, LINEAGE)
    duplicated = pd.concat([scores["G0"], scores["G0"]], axis=1)
    with pytest.raises(ValueError, match="unique"):
        moderated_scan(duplicated, BIOMARKER, LINEAGE)
    all_constant = pd.DataFrame({"G0": np.ones(16), "G1": np.zeros(16)})
    with pytest.raises(ValueError, match="no testable genes"):
        moderated_scan(all_constant, BIOMARKER, LINEAGE)
    tiny = pd.DataFrame({"G0": np.arange(3.0)})  # full-rank design, zero residual df
    with pytest.raises(ValueError, match="residual degrees of freedom"):
        moderated_scan(tiny, np.array([True, False, False]), np.array(["a", "a", "b"]))
