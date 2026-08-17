"""Tests for lantern.analysis.statistics against hand-computed and scipy values.

All fixture arrays are SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from lantern.analysis.statistics import (
    WelchTTestResult,
    benjamini_hochberg,
    benjamini_hochberg_subset,
    bh_matrix,
    binary_confusion_matrix,
    cohens_d,
    compare_cohorts,
    grouped_permutation_masks,
    hedges_correction,
    hedges_g,
    mean_difference,
    permutation_hit_counts,
    permutation_masks,
    pooled_cohens_d,
    welch_confidence_interval,
    welch_scan,
    welch_t_test,
)

GROUP_A = [1.0, 2.0, 3.0]
GROUP_B = [4.0, 5.0, 6.0]


# --- Welch's t-test ---------------------------------------------------------


def test_welch_hand_computed_small_arrays() -> None:
    # a=[1,2,3], b=[4,5,6]: s_a^2 = s_b^2 = 1, n=3 each.
    # t = (2-5)/sqrt(1/3+1/3) = -3/sqrt(2/3); Welch df = 4.
    result = welch_t_test(GROUP_A, GROUP_B)
    expected_t = -3.0 / np.sqrt(2.0 / 3.0)
    assert result.t_statistic == pytest.approx(expected_t)
    expected_p = 2.0 * stats.t.sf(abs(expected_t), df=4.0)
    assert result.p_value == pytest.approx(expected_p)
    assert result.n_a == 3
    assert result.n_b == 3
    assert result.mean_a == pytest.approx(2.0)
    assert result.mean_b == pytest.approx(5.0)
    assert result.mean_difference == pytest.approx(-3.0)


def test_welch_matches_scipy_cross_check() -> None:
    rng = np.random.default_rng(7)
    a = rng.normal(0.0, 1.0, size=20)
    b = rng.normal(0.5, 2.0, size=15)
    result = welch_t_test(a, b)
    scipy_result = stats.ttest_ind(a, b, equal_var=False)
    assert result.t_statistic == pytest.approx(float(scipy_result.statistic))
    assert result.p_value == pytest.approx(float(scipy_result.pvalue))
    interval = scipy_result.confidence_interval(confidence_level=0.95)
    assert result.ci_low == pytest.approx(float(interval.low))
    assert result.ci_high == pytest.approx(float(interval.high))
    assert result.confidence_level == 0.95


def test_welch_ci_brackets_mean_difference() -> None:
    result = welch_t_test(GROUP_A, GROUP_B)
    assert result.ci_low < result.mean_difference < result.ci_high


def test_welch_result_is_frozen_dataclass() -> None:
    result = welch_t_test(GROUP_A, GROUP_B)
    assert isinstance(result, WelchTTestResult)
    with pytest.raises(AttributeError):
        result.p_value = 0.0  # type: ignore[misc]


@pytest.mark.parametrize("bad_level", [0.0, 1.0, -0.5, 2.0])
def test_welch_rejects_bad_confidence_level(bad_level: float) -> None:
    with pytest.raises(ValueError, match="confidence_level"):
        welch_t_test(GROUP_A, GROUP_B, confidence_level=bad_level)


def test_group_validation_rejects_small_nan_and_2d() -> None:
    with pytest.raises(ValueError, match="at least 2"):
        welch_t_test([1.0], GROUP_B)
    with pytest.raises(ValueError, match="non-finite"):
        welch_t_test([1.0, np.nan, 3.0], GROUP_B)
    with pytest.raises(ValueError, match="one-dimensional"):
        welch_t_test([[1.0, 2.0], [3.0, 4.0]], GROUP_B)


# --- effect sizes -----------------------------------------------------------


def test_mean_difference_hand_computed() -> None:
    assert mean_difference(GROUP_A, GROUP_B) == pytest.approx(-3.0)
    assert mean_difference(GROUP_B, GROUP_A) == pytest.approx(3.0)


def test_cohens_d_hand_computed() -> None:
    # Sample variances are both 1 -> pooled SD 1 -> d = mean difference = -3.
    assert cohens_d(GROUP_A, GROUP_B) == pytest.approx(-3.0)
    # Direction flips with argument order.
    assert cohens_d(GROUP_B, GROUP_A) == pytest.approx(3.0)


def test_cohens_d_pooled_sd_hand_computed_unequal_groups() -> None:
    a = [0.0, 0.0, 2.0, 2.0]  # mean 1, var (ddof=1) = 4/3
    b = [3.0, 5.0]  # mean 4, var (ddof=1) = 2
    pooled_sd = np.sqrt((3 * (4.0 / 3.0) + 1 * 2.0) / 4)  # sqrt(6/4)
    assert cohens_d(a, b) == pytest.approx((1.0 - 4.0) / pooled_sd)


def test_cohens_d_zero_pooled_sd_rejected() -> None:
    with pytest.raises(ValueError, match="pooled standard deviation"):
        cohens_d([1.0, 1.0, 1.0], [2.0, 2.0])


# --- Benjamini-Hochberg -----------------------------------------------------


def test_benjamini_hochberg_hand_computed() -> None:
    # Classic hand-computable case (m=4, sorted):
    # raw p * m / rank = [0.02, 0.018, 0.0667, 0.5]; monotone from the largest
    # down gives [0.018, 0.018, 0.0667, 0.5].
    p_values = [0.005, 0.009, 0.05, 0.5]
    expected = [0.018, 0.018, 0.05 * 4 / 3, 0.5]
    assert benjamini_hochberg(p_values) == pytest.approx(expected)


def test_benjamini_hochberg_equal_adjusted_values() -> None:
    # p*4/rank is 0.04 for every entry.
    assert benjamini_hochberg([0.01, 0.02, 0.03, 0.04]) == pytest.approx([0.04] * 4)


def test_benjamini_hochberg_preserves_input_order_and_matches_scipy() -> None:
    rng = np.random.default_rng(11)
    p_values = rng.uniform(0.0, 1.0, size=25)
    ours = benjamini_hochberg(p_values)
    scipy_adjusted = stats.false_discovery_control(p_values, method="bh")
    assert ours == pytest.approx(np.asarray(scipy_adjusted))
    # The smallest raw p carries the smallest adjusted value (ties allowed).
    assert ours[int(np.argmin(p_values))] == pytest.approx(float(ours.min()))


def test_benjamini_hochberg_rejects_bad_input() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        benjamini_hochberg([])
    with pytest.raises(ValueError, match=r"\[0, 1\]"):
        benjamini_hochberg([0.5, 1.5])
    with pytest.raises(ValueError, match=r"\[0, 1\]"):
        benjamini_hochberg([0.5, np.nan])


# --- compare_cohorts --------------------------------------------------------


def _tiny_cohort_frame() -> tuple[pd.DataFrame, np.ndarray]:
    """SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE: tiny planted-effect matrix."""
    rng = np.random.default_rng(3)
    n_samples, planted_shift = 20, -2.0
    scores = pd.DataFrame(
        {
            "GENE_NULL_1": rng.normal(0.0, 1.0, n_samples),
            "GENE_PLANTED": rng.normal(0.0, 0.2, n_samples),
            "GENE_NULL_2": rng.normal(0.0, 1.0, n_samples),
        }
    )
    mask = np.zeros(n_samples, dtype=bool)
    mask[:8] = True
    scores.loc[mask, "GENE_PLANTED"] += planted_shift
    return scores, mask


def test_compare_cohorts_shapes_columns_and_planted_gene() -> None:
    scores, mask = _tiny_cohort_frame()
    result = compare_cohorts(scores, mask)
    assert list(result.columns) == [
        "gene",
        "n_a",
        "n_b",
        "mean_a",
        "mean_b",
        "mean_difference",
        "cohens_d",
        "t_statistic",
        "p_value",
        "q_value",
        "ci_low",
        "ci_high",
    ]
    assert len(result) == 3
    assert list(result["gene"]) == list(scores.columns)  # input column order kept
    assert (result["n_a"] == 8).all()
    assert (result["n_b"] == 12).all()
    assert result["p_value"].between(0.0, 1.0).all()
    assert result["q_value"].between(0.0, 1.0).all()
    # BH never lowers a p-value.
    assert (result["q_value"] >= result["p_value"] - 1e-12).all()

    by_q = result.sort_values("q_value")
    assert by_q.iloc[0]["gene"] == "GENE_PLANTED"
    assert by_q.iloc[0]["mean_difference"] == pytest.approx(-2.0, abs=0.3)
    assert by_q.iloc[0]["q_value"] < 0.05


def test_compare_cohorts_matches_direct_functions_per_gene() -> None:
    scores, mask = _tiny_cohort_frame()
    result = compare_cohorts(scores, mask).set_index("gene")
    for gene in scores.columns:
        a = scores.loc[mask, gene].to_numpy()
        b = scores.loc[~mask, gene].to_numpy()
        welch = welch_t_test(a, b)
        row = result.loc[gene]
        assert row["t_statistic"] == pytest.approx(welch.t_statistic)
        assert row["p_value"] == pytest.approx(welch.p_value)
        assert row["cohens_d"] == pytest.approx(cohens_d(a, b))
        assert row["mean_difference"] == pytest.approx(mean_difference(a, b))
    expected_q = benjamini_hochberg(result["p_value"].to_numpy())
    assert result["q_value"].to_numpy() == pytest.approx(expected_q)


def test_compare_cohorts_rejects_bad_masks() -> None:
    scores, _ = _tiny_cohort_frame()
    with pytest.raises(ValueError, match="one entry per row"):
        compare_cohorts(scores, np.zeros(5, dtype=bool))
    with pytest.raises(ValueError, match="non-empty"):
        compare_cohorts(scores, np.zeros(len(scores), dtype=bool))
    with pytest.raises(ValueError, match="non-empty"):
        compare_cohorts(scores, np.ones(len(scores), dtype=bool))


def test_compare_cohorts_rejects_empty_frame() -> None:
    empty = pd.DataFrame(index=range(10))
    mask = np.zeros(10, dtype=bool)
    mask[:4] = True
    with pytest.raises(ValueError, match="at least one gene"):
        compare_cohorts(empty, mask)


# --- Hedges' g --------------------------------------------------------------


def test_hedges_g_hand_computed() -> None:
    # a=[1,2,3], b=[4,5,6]: d = -3 / 1 = -3; df = 4; J = 1 - 3/15 = 0.8.
    assert hedges_g(GROUP_A, GROUP_B) == pytest.approx(-2.4)


def test_hedges_g_is_corrected_cohens_d() -> None:
    rng = np.random.default_rng(11)
    a = rng.normal(0.0, 1.0, size=12)
    b = rng.normal(0.4, 1.5, size=9)
    df = a.size + b.size - 2
    expected = cohens_d(a, b) * (1.0 - 3.0 / (4.0 * df - 1.0))
    assert hedges_g(a, b) == pytest.approx(expected)
    assert abs(hedges_g(a, b)) < abs(cohens_d(a, b))


def test_hedges_correction_hand_computed() -> None:
    assert hedges_correction(3, 3) == pytest.approx(0.8)
    assert hedges_correction(np.array([3.0, 16.0]), np.array([3.0, 16.0])) == pytest.approx(
        [0.8, 1.0 - 3.0 / 119.0]
    )


# --- BH within an arbitrary family ------------------------------------------


def test_benjamini_hochberg_subset_hand_computed() -> None:
    p = np.array([0.01, 0.5, 0.02, np.nan, 0.03])
    family = np.array([True, False, True, True, True])
    q = benjamini_hochberg_subset(p, family)
    # Family = the three finite in-family p-values; BH([0.01, 0.02, 0.03]).
    expected = benjamini_hochberg(np.array([0.01, 0.02, 0.03]))
    assert q[[0, 2, 4]] == pytest.approx(expected)
    assert np.isnan(q[1])  # out of family
    assert np.isnan(q[3])  # NaN p inside family stays untested


def test_benjamini_hochberg_subset_rejects_empty_family() -> None:
    with pytest.raises(ValueError, match="no finite p-values"):
        benjamini_hochberg_subset(np.array([0.1, 0.2]), np.array([False, False]))
    with pytest.raises(ValueError, match="no finite p-values"):
        benjamini_hochberg_subset(np.array([np.nan, 0.2]), np.array([True, False]))


# --- confusion matrix -------------------------------------------------------


def test_binary_confusion_matrix_hand_computed() -> None:
    actual = np.array([True, True, False, False, True])
    predicted = np.array([True, False, True, False, True])
    cm = binary_confusion_matrix(actual, predicted)
    assert (cm.true_positive, cm.false_positive) == (2, 1)
    assert (cm.false_negative, cm.true_negative) == (1, 1)
    assert cm.n == 5
    assert cm.sensitivity == pytest.approx(2 / 3)
    assert cm.specificity == pytest.approx(1 / 2)
    assert cm.accuracy == pytest.approx(3 / 5)


def test_binary_confusion_matrix_undefined_rates_are_nan() -> None:
    cm = binary_confusion_matrix([True, True], [True, False])
    assert np.isnan(cm.specificity)  # no actual negatives
    with pytest.raises(ValueError, match="non-empty"):
        binary_confusion_matrix([], [])
    with pytest.raises(ValueError, match="shape"):
        binary_confusion_matrix([True, False], [True])


# --- vectorized Welch scan --------------------------------------------------


def test_welch_scan_matches_scalar_welch_without_missing() -> None:
    rng = np.random.default_rng(21)
    matrix = rng.normal(0.0, 1.0, size=(30, 6))
    matrix[:12, 0] -= 1.5  # give one gene structure
    mask = np.zeros(30, dtype=bool)
    mask[:12] = True
    scan = welch_scan(matrix, mask)
    ci_low, ci_high = welch_confidence_interval(scan, confidence_level=0.95)
    d = pooled_cohens_d(scan)
    for gene in range(matrix.shape[1]):
        expected = welch_t_test(matrix[mask, gene], matrix[~mask, gene])
        assert scan.t_statistic[0, gene] == pytest.approx(expected.t_statistic)
        assert scan.p_value[0, gene] == pytest.approx(expected.p_value)
        assert scan.mean_difference[0, gene] == pytest.approx(expected.mean_difference)
        assert ci_low[0, gene] == pytest.approx(expected.ci_low)
        assert ci_high[0, gene] == pytest.approx(expected.ci_high)
        assert d[0, gene] == pytest.approx(cohens_d(matrix[mask, gene], matrix[~mask, gene]))


def test_welch_scan_handles_missing_per_gene_pairwise() -> None:
    rng = np.random.default_rng(22)
    matrix = rng.normal(0.0, 1.0, size=(20, 3))
    matrix[[0, 3, 17], 1] = np.nan
    mask = np.zeros(20, dtype=bool)
    mask[:8] = True
    scan = welch_scan(matrix, mask)
    keep = np.isfinite(matrix[:, 1])
    expected = welch_t_test(matrix[mask & keep, 1], matrix[~mask & keep, 1])
    assert scan.n_a[0, 1] == pytest.approx((mask & keep).sum())
    assert scan.t_statistic[0, 1] == pytest.approx(expected.t_statistic)
    assert scan.p_value[0, 1] == pytest.approx(expected.p_value)


def test_welch_scan_min_per_group_yields_nan_not_numbers() -> None:
    matrix = np.array([[1.0, 1.0], [2.0, np.nan], [3.0, np.nan], [4.0, 4.0], [5.0, np.nan]])
    mask = np.array([True, True, True, False, False])
    scan = welch_scan(matrix, mask, min_per_group=2)
    assert np.isfinite(scan.p_value[0, 0])
    assert np.isnan(scan.p_value[0, 1])  # 1 valid MSI value, 1 valid MSS value
    with pytest.raises(ValueError, match="min_per_group"):
        welch_scan(matrix, mask, min_per_group=1)


def test_bh_matrix_rowwise_matches_scipy_and_passes_nan_through() -> None:
    rng = np.random.default_rng(23)
    p = rng.uniform(0.0, 1.0, size=(4, 9))
    p[1, 3] = np.nan
    p[2, :] = np.nan
    q = bh_matrix(p)
    for row in range(p.shape[0]):
        finite = np.isfinite(p[row])
        if not finite.any():
            assert np.isnan(q[row]).all()
            continue
        expected = stats.false_discovery_control(p[row][finite], method="bh")
        assert q[row][finite] == pytest.approx(np.asarray(expected))
        assert np.isnan(q[row][~finite]).all()


def test_bh_matrix_rejects_out_of_range() -> None:
    with pytest.raises(ValueError, match=r"\[0, 1\]"):
        bh_matrix(np.array([[0.1, 1.5]]))
    with pytest.raises(ValueError, match="2-D"):
        bh_matrix(np.array([0.1, 0.5]))


# --- permutation helpers ----------------------------------------------------


def test_permutation_masks_preserve_counts_and_are_seeded() -> None:
    mask = np.array([True] * 4 + [False] * 9)
    masks_a = permutation_masks(mask, 50, np.random.default_rng(7))
    masks_b = permutation_masks(mask, 50, np.random.default_rng(7))
    assert masks_a.shape == (50, 13)
    assert (masks_a.sum(axis=1) == 4).all()
    assert np.array_equal(masks_a, masks_b)  # deterministic in the seed
    assert not np.array_equal(masks_a[0], masks_a[1]) or not np.array_equal(masks_a[1], masks_a[2])


def test_grouped_permutation_masks_preserve_per_group_counts() -> None:
    mask = np.array([True, True, False, False, True, False, False, False])
    groups = np.array(["gi", "gi", "gi", "gi", "lung", "lung", "lung", "skin"])
    masks = grouped_permutation_masks(mask, groups, 100, np.random.default_rng(9))
    for row in masks:
        assert row[:4].sum() == 2  # gi keeps 2 positives
        assert row[4:7].sum() == 1  # lung keeps 1
        assert row[7:].sum() == 0  # skin keeps 0
    with pytest.raises(ValueError, match="same shape"):
        grouped_permutation_masks(mask, groups[:-1], 5, np.random.default_rng(0))


def test_permutation_hit_counts_planted_effect_beats_null() -> None:
    rng = np.random.default_rng(31)
    matrix = rng.normal(0.0, 0.2, size=(24, 8))
    mask = np.zeros(24, dtype=bool)
    mask[:10] = True
    matrix[mask, 0] -= 1.0  # plant one strong hit
    observed = permutation_hit_counts(
        matrix,
        mask[np.newaxis, :],
        q_threshold=0.05,
        min_abs_mean_difference=0.2,
        min_per_group=5,
    )
    assert list(observed.columns) == ["n_tested", "n_significant", "n_hits"]
    assert observed.loc[0, "n_tested"] == 8
    assert observed.loc[0, "n_hits"] == 1
    null_masks = permutation_masks(mask, 60, rng)
    null = permutation_hit_counts(
        matrix,
        null_masks,
        q_threshold=0.05,
        min_abs_mean_difference=0.2,
        min_per_group=5,
        chunk_size=16,
    )
    assert len(null) == 60
    assert null["n_hits"].mean() < 1.0  # the planted hit dominates the null
