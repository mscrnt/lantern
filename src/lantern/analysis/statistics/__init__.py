"""Pure statistical functions for cohort comparison.

Established methods only — Welch's t-test, Benjamini-Hochberg and
Benjamini-Yekutieli FDR — plus standard effect sizes (Cohen's d, Hedges' g,
difference in means). No I/O, no plotting, no global state. Both statistical
significance and effect size are always reported together; neither
substitutes for the other.

:mod:`~lantern.analysis.statistics.scan` adds vectorized NaN-aware variants
of the same formulas (genome-wide Welch scans, row-wise BH, label-permutation
helpers) for matrices too large for per-gene Python loops.

:mod:`~lantern.analysis.statistics.moderated` adds the Discovery Mode
covariate-adjusted scan (ADR-0013): per-gene
``score ~ intercept + C(lineage) + biomarker`` with empirical-Bayes moderated
t via the pinned inmoose port of limma, unshrunk effects, BH-primary /
BY-sensitivity q-values, a vectorized OLS cross-check, and the
lineage-preserving permutation calibration.
"""

from lantern.analysis.statistics.cohort import (
    ConfusionMatrix,
    WelchTTestResult,
    benjamini_hochberg,
    benjamini_hochberg_subset,
    benjamini_yekutieli,
    binary_confusion_matrix,
    cohens_d,
    compare_cohorts,
    hedges_g,
    mean_difference,
    welch_t_test,
)
from lantern.analysis.statistics.moderated import (
    EXCLUSION_CONSTANT_SCORE,
    EXCLUSION_INSUFFICIENT_DF,
    EXCLUSION_INSUFFICIENT_N,
    EXCLUSION_RANK_DEFICIENT,
    ModeratedScanResult,
    estimable_columns,
    lineage_design_matrix,
    moderated_permutation_hit_counts,
    moderated_scan,
    ols_scan,
)
from lantern.analysis.statistics.scan import (
    WelchScanArrays,
    bh_matrix,
    grouped_permutation_masks,
    hedges_correction,
    permutation_hit_counts,
    permutation_masks,
    pooled_cohens_d,
    welch_confidence_interval,
    welch_scan,
)

__all__ = [
    "EXCLUSION_CONSTANT_SCORE",
    "EXCLUSION_INSUFFICIENT_DF",
    "EXCLUSION_INSUFFICIENT_N",
    "EXCLUSION_RANK_DEFICIENT",
    "ConfusionMatrix",
    "ModeratedScanResult",
    "WelchScanArrays",
    "WelchTTestResult",
    "benjamini_hochberg",
    "benjamini_hochberg_subset",
    "benjamini_yekutieli",
    "bh_matrix",
    "binary_confusion_matrix",
    "cohens_d",
    "compare_cohorts",
    "estimable_columns",
    "grouped_permutation_masks",
    "hedges_correction",
    "hedges_g",
    "lineage_design_matrix",
    "mean_difference",
    "moderated_permutation_hit_counts",
    "moderated_scan",
    "ols_scan",
    "permutation_hit_counts",
    "permutation_masks",
    "pooled_cohens_d",
    "welch_confidence_interval",
    "welch_scan",
    "welch_t_test",
]
