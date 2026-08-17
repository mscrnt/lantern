"""Vectorized NaN-aware Welch scans, BH matrices, and permutation helpers.

Pure numpy/scipy functions over score matrices — no I/O, no plotting, no
global state. These exist so that genome-wide scans (~18k genes) and label
permutations (>=1000 iterations) run as BLAS matrix products in seconds
instead of per-gene Python loops. The formulas are the established ones:
Welch's t with the Welch-Satterthwaite degrees of freedom, Benjamini-Hochberg
step-up adjustment, pooled-SD Cohen's d, and the Hedges-Olkin small-sample
correction. Correctness is unit-tested against ``scipy.stats.ttest_ind`` and
hand-computed values.

Missing values (NaN) are handled per gene: each group's moments are computed
over that gene's non-missing entries only, exactly as a per-gene pairwise
deletion would.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import pandas as pd
from scipy import stats

FloatArray = npt.NDArray[np.float64]
BoolArray = npt.NDArray[np.bool_]

_MIN_PER_GROUP_FLOOR = 2
_DEFAULT_PERMUTATION_CHUNK = 128


@dataclass(frozen=True)
class WelchScanArrays:
    """Welch statistics for every (mask row, gene column) pair.

    Every array has shape ``(n_masks, n_genes)``. Group A is the masked
    (``True``) rows, group B the complement; ``mean_difference`` is
    ``mean_a - mean_b``. Entries where a gene has fewer than ``min_per_group``
    non-missing values in either group (or zero variance in both) carry NaN in
    ``t_statistic``, ``df``, ``standard_error``, and ``p_value``.
    """

    n_a: FloatArray
    n_b: FloatArray
    mean_a: FloatArray
    mean_b: FloatArray
    var_a: FloatArray
    var_b: FloatArray
    mean_difference: FloatArray
    standard_error: FloatArray
    df: FloatArray
    t_statistic: FloatArray
    p_value: FloatArray


def _as_matrix(matrix: npt.ArrayLike) -> FloatArray:
    arr = np.asarray(matrix, dtype=np.float64)
    if arr.ndim != 2:
        raise ValueError(f"matrix must be 2-D (samples x genes), got shape {arr.shape}")
    if arr.shape[0] == 0 or arr.shape[1] == 0:
        raise ValueError(f"matrix must be non-empty, got shape {arr.shape}")
    return arr


def _as_masks(masks: npt.ArrayLike, n_samples: int) -> BoolArray:
    arr = np.asarray(masks, dtype=bool)
    if arr.ndim == 1:
        arr = arr[np.newaxis, :]
    if arr.ndim != 2 or arr.shape[1] != n_samples:
        raise ValueError(
            f"masks must have shape (n_masks, {n_samples}) or ({n_samples},), got {arr.shape}"
        )
    return arr


def welch_scan(
    matrix: npt.ArrayLike,
    masks: npt.ArrayLike,
    *,
    min_per_group: int = _MIN_PER_GROUP_FLOOR,
) -> WelchScanArrays:
    """Welch's two-sided t-test for every gene under every mask, vectorized.

    ``matrix`` is samples x genes (NaN = missing); ``masks`` is one boolean
    mask per row over samples (a 1-D mask is treated as a single row). All
    group moments are matrix products, so 1000 masks x ~18k genes runs in
    seconds. Cells with fewer than ``min_per_group`` non-missing values in
    either group get NaN statistics — never a fabricated number.
    """
    if min_per_group < _MIN_PER_GROUP_FLOOR:
        raise ValueError(f"min_per_group must be >= {_MIN_PER_GROUP_FLOOR}, got {min_per_group}")
    x = _as_matrix(matrix)
    mask_rows = _as_masks(masks, x.shape[0])

    valid = np.isfinite(x)
    v = valid.astype(np.float64)
    xz = np.where(valid, x, 0.0)
    xz2 = xz * xz

    m_a = mask_rows.astype(np.float64)
    m_b = 1.0 - m_a

    n_a = m_a @ v
    n_b = m_b @ v
    with np.errstate(invalid="ignore", divide="ignore"):
        sum_a, sum_b = m_a @ xz, m_b @ xz
        ss_a, ss_b = m_a @ xz2, m_b @ xz2
        mean_a = sum_a / n_a
        mean_b = sum_b / n_b
        # Sample variance via sum of squares; tiny negative rounding clipped to 0.
        var_a = np.maximum((ss_a - sum_a * mean_a) / (n_a - 1.0), 0.0)
        var_b = np.maximum((ss_b - sum_b * mean_b) / (n_b - 1.0), 0.0)
        se_sq = var_a / n_a + var_b / n_b
        invalid = (n_a < min_per_group) | (n_b < min_per_group) | ~(se_sq > 0.0)
        se_sq_safe = np.where(invalid, 1.0, se_sq)
        t_stat = (mean_a - mean_b) / np.sqrt(se_sq_safe)
        df = se_sq_safe**2 / (
            (var_a / n_a) ** 2 / np.maximum(n_a - 1.0, 1.0)
            + (var_b / n_b) ** 2 / np.maximum(n_b - 1.0, 1.0)
        )
    df_safe = np.where(invalid | ~np.isfinite(df), 1.0, df)
    p_value = 2.0 * np.asarray(stats.t.sf(np.abs(t_stat), df_safe), dtype=np.float64)

    nan = np.float64(np.nan)
    return WelchScanArrays(
        n_a=n_a,
        n_b=n_b,
        mean_a=mean_a,
        mean_b=mean_b,
        var_a=var_a,
        var_b=var_b,
        mean_difference=mean_a - mean_b,
        standard_error=np.where(invalid, nan, np.sqrt(se_sq_safe)),
        df=np.where(invalid, nan, df),
        t_statistic=np.where(invalid, nan, t_stat),
        p_value=np.where(invalid, nan, p_value),
    )


def welch_confidence_interval(
    scan: WelchScanArrays, *, confidence_level: float = 0.95
) -> tuple[FloatArray, FloatArray]:
    """Welch-Satterthwaite confidence interval on ``mean_difference``.

    Returns ``(low, high)`` arrays shaped like the scan arrays; NaN wherever
    the scan statistics are NaN. Matches
    ``scipy.stats.ttest_ind(...).confidence_interval`` (unit-tested).
    """
    if not 0.0 < confidence_level < 1.0:
        raise ValueError(f"confidence_level must be in (0, 1), got {confidence_level}")
    df_safe = np.where(np.isfinite(scan.df), scan.df, 1.0)
    t_crit = np.asarray(stats.t.ppf(0.5 + confidence_level / 2.0, df_safe), dtype=np.float64)
    half_width = np.where(np.isfinite(scan.df), t_crit * scan.standard_error, np.nan)
    return scan.mean_difference - half_width, scan.mean_difference + half_width


def pooled_cohens_d(scan: WelchScanArrays) -> FloatArray:
    """Vectorized pooled-SD Cohen's d from scan group moments.

    ``d = mean_difference / s_pooled`` with the df-weighted pooled sample
    variance — identical to :func:`~lantern.analysis.statistics.cohens_d`.
    NaN where either group has fewer than 2 values or the pooled SD is zero.
    """
    with np.errstate(invalid="ignore", divide="ignore"):
        pooled_var = ((scan.n_a - 1.0) * scan.var_a + (scan.n_b - 1.0) * scan.var_b) / (
            scan.n_a + scan.n_b - 2.0
        )
        pooled_sd = np.sqrt(pooled_var)
        d = scan.mean_difference / pooled_sd
    usable = (scan.n_a >= 2) & (scan.n_b >= 2) & (pooled_sd > 0.0)
    return np.where(usable, d, np.nan)


def hedges_correction(n_a: npt.ArrayLike, n_b: npt.ArrayLike) -> FloatArray:
    """Hedges-Olkin small-sample correction factor ``J = 1 - 3/(4*df - 1)``.

    ``df = n_a + n_b - 2``; multiplying Cohen's d by J gives Hedges' g. This is
    the standard approximation to the exact gamma-function correction.
    """
    df = np.asarray(n_a, dtype=np.float64) + np.asarray(n_b, dtype=np.float64) - 2.0
    with np.errstate(invalid="ignore", divide="ignore"):
        j = 1.0 - 3.0 / (4.0 * df - 1.0)
    return np.where(df >= 1.0, j, np.nan)


def bh_matrix(p_values: npt.ArrayLike) -> FloatArray:
    """Row-wise Benjamini-Hochberg adjustment with NaN passthrough.

    Each row of ``p_values`` (shape ``(n_families, n_tests)``) is one family;
    NaN entries are excluded from that row's family (its size is the count of
    finite entries) and stay NaN in the output. Finite entries must lie in
    ``[0, 1]``. Row-wise output matches
    ``scipy.stats.false_discovery_control`` on the finite entries (unit-tested).
    """
    arr = np.asarray(p_values, dtype=np.float64)
    if arr.ndim != 2 or arr.size == 0:
        raise ValueError(f"p_values must be a non-empty 2-D array, got shape {arr.shape}")
    missing = ~np.isfinite(arr)
    finite = arr[~missing]
    if finite.size and (np.any(finite < 0.0) or np.any(finite > 1.0)):
        raise ValueError("finite p_values must be within [0, 1]")

    n_tests = arr.shape[1]
    key = np.where(missing, np.inf, arr)
    order = np.argsort(key, axis=1, kind="stable")
    sorted_p = np.take_along_axis(key, order, axis=1)
    family_size = (~missing).sum(axis=1, keepdims=True).astype(np.float64)
    ranks = np.arange(1, n_tests + 1, dtype=np.float64)[np.newaxis, :]
    with np.errstate(invalid="ignore"):
        q_sorted = sorted_p * family_size / ranks
    q_sorted = np.minimum.accumulate(q_sorted[:, ::-1], axis=1)[:, ::-1]
    q_sorted = np.clip(q_sorted, 0.0, 1.0)
    q = np.empty_like(arr)
    np.put_along_axis(q, order, q_sorted, axis=1)
    q[missing] = np.nan
    return q


def permutation_masks(
    mask: npt.ArrayLike, n_permutations: int, rng: np.random.Generator
) -> BoolArray:
    """Uniformly shuffled copies of ``mask``: shape ``(n_permutations, n)``.

    Each row is an independent permutation of the full label vector, so every
    row preserves the original group sizes. Deterministic given ``rng`` state.
    """
    base = np.asarray(mask, dtype=bool)
    if base.ndim != 1 or base.size == 0:
        raise ValueError(f"mask must be a non-empty 1-D boolean array, got shape {base.shape}")
    if n_permutations < 1:
        raise ValueError(f"n_permutations must be >= 1, got {n_permutations}")
    out = np.empty((n_permutations, base.size), dtype=bool)
    for i in range(n_permutations):
        out[i] = rng.permutation(base)
    return out


def grouped_permutation_masks(
    mask: npt.ArrayLike,
    groups: npt.ArrayLike,
    n_permutations: int,
    rng: np.random.Generator,
) -> BoolArray:
    """Group-preserving label shuffles: labels permute only within each group.

    ``groups`` assigns each sample a group key (e.g. lineage); every permuted
    row preserves the per-group label counts exactly, so group-correlated
    structure (e.g. lineage confounding) is retained while individual labels
    are exchanged. Deterministic given ``rng`` state.
    """
    base = np.asarray(mask, dtype=bool)
    if base.ndim != 1 or base.size == 0:
        raise ValueError(f"mask must be a non-empty 1-D boolean array, got shape {base.shape}")
    group_arr = np.asarray(groups)
    if group_arr.shape != base.shape:
        raise ValueError(
            f"groups must have the same shape as mask: {base.shape} vs {group_arr.shape}"
        )
    if n_permutations < 1:
        raise ValueError(f"n_permutations must be >= 1, got {n_permutations}")
    group_indices = [np.flatnonzero(group_arr == value) for value in np.unique(group_arr)]
    out = np.empty((n_permutations, base.size), dtype=bool)
    for i in range(n_permutations):
        row = base.copy()
        for indices in group_indices:
            row[indices] = rng.permutation(row[indices])
        out[i] = row
    return out


def permutation_hit_counts(
    matrix: npt.ArrayLike,
    masks: npt.ArrayLike,
    *,
    q_threshold: float,
    min_abs_mean_difference: float,
    min_per_group: int,
    chunk_size: int = _DEFAULT_PERMUTATION_CHUNK,
) -> pd.DataFrame:
    """Per-permutation counts of BH-significant genes and full hits.

    For every mask row: Welch scan across all genes, BH within that row's
    tested family, then ``n_significant`` (q < ``q_threshold``) and ``n_hits``
    (additionally ``|mean_difference| >= min_abs_mean_difference``). Runs in
    chunks of ``chunk_size`` masks to bound memory. Returns a DataFrame with
    columns ``n_tested``, ``n_significant``, ``n_hits`` (one row per mask, in
    order).
    """
    if chunk_size < 1:
        raise ValueError(f"chunk_size must be >= 1, got {chunk_size}")
    x = _as_matrix(matrix)
    mask_rows = _as_masks(masks, x.shape[0])
    rows: list[dict[str, int]] = []
    for start in range(0, mask_rows.shape[0], chunk_size):
        chunk = mask_rows[start : start + chunk_size]
        scan = welch_scan(x, chunk, min_per_group=min_per_group)
        q = bh_matrix(scan.p_value)
        tested = np.isfinite(scan.p_value)
        with np.errstate(invalid="ignore"):
            significant = tested & (q < q_threshold)
            hits = significant & (np.abs(scan.mean_difference) >= min_abs_mean_difference)
        for i in range(chunk.shape[0]):
            rows.append(
                {
                    "n_tested": int(tested[i].sum()),
                    "n_significant": int(significant[i].sum()),
                    "n_hits": int(hits[i].sum()),
                }
            )
    return pd.DataFrame(rows, columns=["n_tested", "n_significant", "n_hits"])
