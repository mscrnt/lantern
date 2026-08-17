"""Cohort-comparison statistics: Welch's t-test, BH/BY FDR, and effect sizes.

Pure functions over numeric arrays and DataFrames — no I/O. Only established
scipy methods are used (``scipy.stats.ttest_ind`` with ``equal_var=False`` and
``scipy.stats.false_discovery_control``); effect sizes are the standard
pooled-SD Cohen's d and the plain difference in means. Every comparison
reports significance AND effect size — a small p-value alone ranks nothing.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import pandas as pd
from scipy import stats

_MIN_GROUP_SIZE = 2


@dataclass(frozen=True)
class WelchTTestResult:
    """Welch's two-sample t-test outcome plus the group summary statistics.

    ``mean_difference`` and the confidence interval are on ``mean_a - mean_b``.
    """

    n_a: int
    n_b: int
    mean_a: float
    mean_b: float
    mean_difference: float
    t_statistic: float
    p_value: float
    ci_low: float
    ci_high: float
    confidence_level: float


def _validate_group(values: npt.ArrayLike, name: str) -> npt.NDArray[np.float64]:
    """Coerce one group to a finite 1-D float64 array of length >= 2."""
    arr = np.asarray(values, dtype=np.float64)
    if arr.ndim != 1:
        raise ValueError(f"{name} must be one-dimensional, got shape {arr.shape}")
    if arr.size < _MIN_GROUP_SIZE:
        raise ValueError(f"{name} needs at least {_MIN_GROUP_SIZE} observations, got {arr.size}")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{name} contains non-finite values (NaN/inf)")
    return arr


def welch_t_test(
    group_a: npt.ArrayLike,
    group_b: npt.ArrayLike,
    *,
    confidence_level: float = 0.95,
) -> WelchTTestResult:
    """Welch's two-sample t-test via ``scipy.stats.ttest_ind(equal_var=False)``.

    Returns the t statistic, two-sided p-value, and the confidence interval on
    ``mean_a - mean_b`` at ``confidence_level``. Groups must be finite 1-D
    arrays with at least 2 observations each.
    """
    a = _validate_group(group_a, "group_a")
    b = _validate_group(group_b, "group_b")
    if not 0.0 < confidence_level < 1.0:
        raise ValueError(f"confidence_level must be in (0, 1), got {confidence_level}")
    result = stats.ttest_ind(a, b, equal_var=False)
    interval = result.confidence_interval(confidence_level=confidence_level)
    return WelchTTestResult(
        n_a=int(a.size),
        n_b=int(b.size),
        mean_a=float(a.mean()),
        mean_b=float(b.mean()),
        mean_difference=float(a.mean() - b.mean()),
        t_statistic=float(result.statistic),
        p_value=float(result.pvalue),
        ci_low=float(interval.low),
        ci_high=float(interval.high),
        confidence_level=confidence_level,
    )


def mean_difference(group_a: npt.ArrayLike, group_b: npt.ArrayLike) -> float:
    """Difference in group means, ``mean(group_a) - mean(group_b)``."""
    a = _validate_group(group_a, "group_a")
    b = _validate_group(group_b, "group_b")
    return float(a.mean() - b.mean())


def cohens_d(group_a: npt.ArrayLike, group_b: npt.ArrayLike) -> float:
    """Cohen's d with the pooled (sample, ddof=1) standard deviation.

    ``d = (mean_a - mean_b) / s_pooled`` where ``s_pooled`` pools the two
    sample variances weighted by their degrees of freedom. Raises
    ``ValueError`` when the pooled standard deviation is zero.
    """
    a = _validate_group(group_a, "group_a")
    b = _validate_group(group_b, "group_b")
    n_a, n_b = a.size, b.size
    pooled_var = ((n_a - 1) * a.var(ddof=1) + (n_b - 1) * b.var(ddof=1)) / (n_a + n_b - 2)
    pooled_sd = float(np.sqrt(pooled_var))
    if pooled_sd == 0.0:
        raise ValueError("pooled standard deviation is zero; Cohen's d is undefined")
    return float((a.mean() - b.mean()) / pooled_sd)


def hedges_g(group_a: npt.ArrayLike, group_b: npt.ArrayLike) -> float:
    """Hedges' g: Cohen's d with the Hedges-Olkin small-sample correction.

    ``g = d * J`` where ``J = 1 - 3 / (4*df - 1)`` and ``df = n_a + n_b - 2``
    (the standard approximation to the exact gamma-function correction).
    Preferred over d when group sizes are small (n ~ 30 or below).
    """
    a = _validate_group(group_a, "group_a")
    b = _validate_group(group_b, "group_b")
    d = cohens_d(a, b)
    df = a.size + b.size - 2
    return float(d * (1.0 - 3.0 / (4.0 * df - 1.0)))


@dataclass(frozen=True)
class ConfusionMatrix:
    """2x2 confusion matrix counts for a binary classifier vs binary truth.

    Undefined rates (zero denominator) are ``nan``, never invented.
    """

    true_positive: int
    false_positive: int
    false_negative: int
    true_negative: int

    @property
    def n(self) -> int:
        """Total number of observations."""
        return self.true_positive + self.false_positive + self.false_negative + self.true_negative

    @property
    def sensitivity(self) -> float:
        """TP / (TP + FN); ``nan`` when there are no actual positives."""
        denominator = self.true_positive + self.false_negative
        return self.true_positive / denominator if denominator else float("nan")

    @property
    def specificity(self) -> float:
        """TN / (TN + FP); ``nan`` when there are no actual negatives."""
        denominator = self.true_negative + self.false_positive
        return self.true_negative / denominator if denominator else float("nan")

    @property
    def accuracy(self) -> float:
        """(TP + TN) / n; ``nan`` on an empty matrix."""
        return (self.true_positive + self.true_negative) / self.n if self.n else float("nan")


def binary_confusion_matrix(actual: npt.ArrayLike, predicted: npt.ArrayLike) -> ConfusionMatrix:
    """Count TP/FP/FN/TN for boolean ``predicted`` against boolean ``actual``.

    Both inputs must be non-empty 1-D boolean arrays of equal length.
    """
    actual_arr = np.asarray(actual, dtype=bool)
    predicted_arr = np.asarray(predicted, dtype=bool)
    if actual_arr.ndim != 1 or actual_arr.size == 0:
        raise ValueError(f"actual must be a non-empty 1-D array, got shape {actual_arr.shape}")
    if predicted_arr.shape != actual_arr.shape:
        raise ValueError(
            f"predicted must match actual's shape {actual_arr.shape}, got {predicted_arr.shape}"
        )
    return ConfusionMatrix(
        true_positive=int(np.sum(actual_arr & predicted_arr)),
        false_positive=int(np.sum(~actual_arr & predicted_arr)),
        false_negative=int(np.sum(actual_arr & ~predicted_arr)),
        true_negative=int(np.sum(~actual_arr & ~predicted_arr)),
    )


def _validated_p_values(p_values: npt.ArrayLike) -> npt.NDArray[np.float64]:
    """Coerce one family of p-values to a finite 1-D float64 array in [0, 1]."""
    arr = np.asarray(p_values, dtype=np.float64)
    if arr.ndim != 1 or arr.size == 0:
        raise ValueError(f"p_values must be a non-empty 1-D array, got shape {arr.shape}")
    if not np.all(np.isfinite(arr)) or np.any(arr < 0.0) or np.any(arr > 1.0):
        raise ValueError("p_values must be finite and within [0, 1]")
    return arr


def benjamini_hochberg(p_values: npt.ArrayLike) -> npt.NDArray[np.float64]:
    """Benjamini-Hochberg adjusted p-values (q-values) for one family of tests.

    Thin wrapper over ``scipy.stats.false_discovery_control(method="bh")``.
    Input must be a non-empty 1-D array of finite p-values in ``[0, 1]``;
    output preserves input order.
    """
    arr = _validated_p_values(p_values)
    adjusted = stats.false_discovery_control(arr, method="bh")
    return np.asarray(adjusted, dtype=np.float64)


def benjamini_yekutieli(p_values: npt.ArrayLike) -> npt.NDArray[np.float64]:
    """Benjamini-Yekutieli adjusted p-values for one family of tests.

    The dependence-robust FDR adjustment (Benjamini & Yekutieli 2001, DOI
    ``10.1214/aos/1013699998``): the BH adjustment inflated by the harmonic
    number of the family size, valid under arbitrary dependence among tests.
    Thin wrapper over ``scipy.stats.false_discovery_control(method="by")``.
    Discovery Mode reports it alongside BH as the pre-registered sensitivity
    adjustment (ADR-0013). Input rules match :func:`benjamini_hochberg`.
    """
    arr = _validated_p_values(p_values)
    adjusted = stats.false_discovery_control(arr, method="by")
    return np.asarray(adjusted, dtype=np.float64)


def benjamini_hochberg_subset(
    p_values: npt.ArrayLike, in_family: npt.ArrayLike
) -> npt.NDArray[np.float64]:
    """Benjamini-Hochberg restricted to a pre-specified family of tests.

    Positions where ``in_family`` is ``True`` and the p-value is finite form
    the family (its size is their count); everything else — out-of-family
    positions and NaN p-values (untested genes) — stays NaN in the output.
    Raises ``ValueError`` when the family contains no finite p-values.
    """
    arr = np.asarray(p_values, dtype=np.float64)
    family = np.asarray(in_family, dtype=bool)
    if arr.ndim != 1 or family.shape != arr.shape:
        raise ValueError(
            f"p_values and in_family must be 1-D arrays of equal length, "
            f"got shapes {arr.shape} and {family.shape}"
        )
    eligible = family & np.isfinite(arr)
    if not eligible.any():
        raise ValueError("family contains no finite p-values")
    out = np.full(arr.shape, np.nan, dtype=np.float64)
    out[eligible] = benjamini_hochberg(arr[eligible])
    return out


def compare_cohorts(
    scores: pd.DataFrame,
    is_group_a: npt.ArrayLike,
    *,
    confidence_level: float = 0.95,
) -> pd.DataFrame:
    """Per-gene two-cohort comparison over a wide score matrix.

    ``scores`` is samples x genes (rows are samples, columns are genes);
    ``is_group_a`` is a boolean mask over rows selecting cohort A (e.g. the
    mutant lines). For each gene column this runs Welch's t-test, computes the
    difference in means and Cohen's d (all as A minus B), then applies
    Benjamini-Hochberg FDR across all genes as one family.

    Returns one row per gene with columns: ``gene``, ``n_a``, ``n_b``,
    ``mean_a``, ``mean_b``, ``mean_difference``, ``cohens_d``,
    ``t_statistic``, ``p_value``, ``q_value``, ``ci_low``, ``ci_high``
    (rows in the input column order).
    """
    mask = np.asarray(is_group_a, dtype=bool)
    if mask.shape != (len(scores),):
        raise ValueError(
            f"is_group_a must have one entry per row: expected shape ({len(scores)},),"
            f" got {mask.shape}"
        )
    if not mask.any() or mask.all():
        raise ValueError("both cohorts must be non-empty")
    if scores.shape[1] == 0:
        raise ValueError("scores must have at least one gene column")

    rows: list[dict[str, float | int | str]] = []
    for column in scores.columns:
        values = scores[column].to_numpy(dtype=np.float64)
        a, b = values[mask], values[~mask]
        welch = welch_t_test(a, b, confidence_level=confidence_level)
        rows.append(
            {
                "gene": str(column),
                "n_a": welch.n_a,
                "n_b": welch.n_b,
                "mean_a": welch.mean_a,
                "mean_b": welch.mean_b,
                "mean_difference": welch.mean_difference,
                "cohens_d": cohens_d(a, b),
                "t_statistic": welch.t_statistic,
                "p_value": welch.p_value,
                "ci_low": welch.ci_low,
                "ci_high": welch.ci_high,
            }
        )
    frame = pd.DataFrame(rows)
    frame["q_value"] = benjamini_hochberg(frame["p_value"].to_numpy(dtype=np.float64))
    return frame[
        [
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
    ]
