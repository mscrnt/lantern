"""Covariate-adjusted moderated dependency scan for Discovery Mode (ADR-0013).

Per arm, per gene, the model is ``score ~ intercept + C(lineage) + biomarker``
with the biomarker term LAST — the GDSC/GDSCTools convention in which the
tested feature is assessed only after the tissue covariates are absorbed
(Iorio 2016; Cokelaer 2018). Fitting and empirical-Bayes moderation use the
pinned ``inmoose`` port of limma (``lmFit`` + ``eBayes`` + ``topTable``;
Smyth 2004; Ritchie 2015; Colange 2025). The reported per-gene effect is the
UNSHRUNK ordinary-least-squares coefficient in the native units of the score
matrix: empirical-Bayes moderation shrinks only the residual variances
(``sigma^2`` toward ``s2_prior``, giving ``s2_post``) and augments the
degrees of freedom — it never touches the coefficient itself. Multiple
testing within one scan (one arm x one biomarker = one pre-registered
family): Benjamini-Hochberg is primary (``q_bh``), Benjamini-Yekutieli is the
dependence-robust sensitivity reported alongside (``q_by``); families are
never pooled across arms.

:func:`ols_scan` is the vectorized, dependency-free cross-check path — one
shared-design pseudoinverse plus matrix products — whose coefficients must
match the inmoose fit exactly (unit-tested); its classical SEs differ from
the moderated ones by exactly ``sqrt(s2_post) / sigma``, which is the
documented "only variances are shrunk" relationship.
:func:`moderated_permutation_hit_counts` retains the lineage-preserving
permutation calibration of the reproduction pipeline (pair it with
:func:`~lantern.analysis.statistics.scan.grouped_permutation_masks`).

Missing values are handled the way limma handles them: genes observed on all
samples share one design decomposition; genes with missing entries are fit on
their observed rows with correspondingly fewer residual degrees of freedom.
When a gene's observed rows make the FULL design rank deficient only because
some lineage level is unobserved there, the design is RE-LEVELLED for that
gene — the unobservable columns are dropped and the biomarker effect is
estimated on the reduced design (recorded per gene in ``relevelled`` and
``n_design_columns``) — rather than abandoning a column whose only deficiency
is an absent covariate level. Genes that still cannot support the model (too
few per group, constant scores, no residual df, biomarker genuinely collinear
with the lineage structure) are excluded with a recorded reason — never
silently dropped, never given fabricated numbers.

Compatibility note: two defects in the pinned inmoose 0.9.1 ``eBayes`` are
neutralized at its call boundary by :func:`_install_inmoose_compat_shims`
(both recorded in ADR-0013, both restoring the behavior of the R original):

1. ``eBayes`` crashes (``KeyError: -2``) whenever ``fitFDist`` estimates an
   infinite ``df_prior`` — the legitimate "no detectable variance
   heterogeneity, total shrinkage" case — because the Python-``float``
   infinity makes ``df_prior > 1e6`` a Python ``bool`` and ``~True == -2``
   poisons a DataFrame lookup in the B-statistic block. Re-typing that one
   value as ``np.float64`` (value unchanged, every computed number
   identical) routes eBayes through its intended infinite-df branch.
2. ``tmixture_vector`` mutates its ``df`` argument in place
   (``df[i] = MaxDF``); ``_ebayes`` passes it the very ``df_total`` array it
   returns, so the reported per-gene ``df_total`` — and the topTable
   confidence intervals of reduced-df genes — get silently clobbered to the
   maximum df. (Moderated p-values are computed before the mutation and are
   unaffected.) R's copy-on-modify semantics make the original limma immune;
   a defensive copy of the ``df`` argument restores exactly that.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import inmoose.limma.ebayes as _inmoose_ebayes  # type: ignore[import-untyped]
import numpy as np
import numpy.typing as npt
import pandas as pd
from inmoose.limma import eBayes, lmFit, topTable
from inmoose.limma.marraylm import MArrayLM  # type: ignore[import-untyped]
from scipy import stats

from lantern.analysis.statistics.cohort import benjamini_hochberg, benjamini_yekutieli

FloatArray = npt.NDArray[np.float64]
BoolArray = npt.NDArray[np.bool_]

_MIN_PER_GROUP_FLOOR = 2

#: Name of the single coefficient column the moderated fit is reduced to. Every
#: per-gene design — full or re-levelled — carries the biomarker term LAST, so
#: one column carries the tested effect for every gene regardless of which
#: lineage dummies its observed rows could support.
_BIOMARKER_COEFFICIENT = "biomarker"

EXCLUSION_INSUFFICIENT_N = "insufficient_n"
EXCLUSION_CONSTANT_SCORE = "constant_score"
EXCLUSION_INSUFFICIENT_DF = "insufficient_df"
EXCLUSION_RANK_DEFICIENT = "design_rank_deficient"

_inmoose_compat_shims_installed = False


def _install_inmoose_compat_shims() -> None:
    """Neutralize the two inmoose 0.9.1 ``eBayes`` defects at its call boundary.

    Both wrappers restore the behavior of the R limma original (see the
    module docstring and ADR-0013); neither changes any correctly computed
    number. Idempotent.

    1. ``squeezeVar`` wrapper: re-type ``df_prior`` as ``np.float64`` (value
       unchanged) so an infinite estimate no longer crashes the B-statistic
       block — eBayes then takes its intended infinite-df branch, the
       limiting normal kernel of limma. When ``df_prior`` is finite the cast
       is inert.
    2. ``tmixture_matrix`` wrapper: pass a defensive copy of the ``df``
       argument so ``tmixture_vector``'s in-place ``df[i] = MaxDF`` can no
       longer clobber the per-gene ``df_total`` array that ``eBayes``
       returns — the aliasing R's copy-on-modify semantics prevent.
    """
    global _inmoose_compat_shims_installed
    if _inmoose_compat_shims_installed:
        return
    original_squeeze_var = _inmoose_ebayes.squeezeVar
    original_tmixture_matrix = _inmoose_ebayes.tmixture_matrix

    def _squeeze_var_numpy_df_prior(*args: Any, **kwargs: Any) -> Any:
        out = original_squeeze_var(*args, **kwargs)
        out["df_prior"] = np.asarray(out["df_prior"], dtype=np.float64)[()]
        return out

    def _tmixture_matrix_df_copy(
        tstat: Any, stdev_unscaled: Any, df: Any, *args: Any, **kwargs: Any
    ) -> Any:
        df_copy = np.array(df, dtype=np.float64, copy=True)
        return original_tmixture_matrix(tstat, stdev_unscaled, df_copy, *args, **kwargs)

    _inmoose_ebayes.squeezeVar = _squeeze_var_numpy_df_prior
    _inmoose_ebayes.tmixture_matrix = _tmixture_matrix_df_copy
    _inmoose_compat_shims_installed = True


def lineage_design_matrix(
    is_biomarker: npt.ArrayLike, lineage: npt.ArrayLike
) -> tuple[FloatArray, list[str], str]:
    """Design matrix for ``score ~ intercept + C(lineage) + biomarker``.

    Returns ``(design, column_names, reference_lineage)``. Columns are, in
    order: ``intercept``, one 0/1 dummy per non-reference lineage level
    (levels sorted lexicographically; the first level is the reference and
    gets no column), and ``biomarker`` LAST — the tested term per ADR-0013.
    A single lineage level yields no dummies (the model reduces to
    ``score ~ biomarker``, the within-lineage case). Raises ``ValueError``
    when either biomarker group is empty or the design is rank deficient
    (e.g. biomarker status constant within every lineage), because the
    lineage-adjusted biomarker effect is then not estimable.
    """
    mask = np.asarray(is_biomarker, dtype=bool)
    if mask.ndim != 1 or mask.size == 0:
        raise ValueError(f"is_biomarker must be a non-empty 1-D boolean array, got {mask.shape}")
    if not mask.any() or mask.all():
        raise ValueError("both biomarker groups must be non-empty")
    lineage_arr = np.asarray(lineage).astype(str)
    if lineage_arr.shape != mask.shape:
        raise ValueError(
            f"lineage must have the same shape as is_biomarker: {mask.shape} vs {lineage_arr.shape}"
        )
    levels: list[str] = sorted(set(lineage_arr.tolist()))
    reference = levels[0]
    columns = ["intercept"] + [f"lineage[{level}]" for level in levels[1:]] + ["biomarker"]
    design = np.ones((mask.size, len(columns)), dtype=np.float64)
    for offset, level in enumerate(levels[1:]):
        design[:, 1 + offset] = lineage_arr == level
    design[:, -1] = mask
    if int(np.linalg.matrix_rank(design)) < design.shape[1]:
        raise ValueError(
            "design matrix is rank deficient: biomarker status is collinear with "
            "the lineage structure (e.g. constant within every lineage), so the "
            "lineage-adjusted biomarker effect is not estimable"
        )
    return design, columns, reference


def estimable_columns(design: FloatArray) -> list[int] | None:
    """Largest estimable column subset of ``design`` that KEEPS the tested term.

    Used to re-level the lineage design for a gene whose observed rows do not
    support the full one — typically because a lineage level is unobserved for
    that gene, which makes its dummy column all-zero (or, when the reference
    level is the unobserved one, makes the remaining dummies collinear with the
    intercept). Columns are offered in their design order (intercept, lineage
    dummies, biomarker LAST) and kept when they raise the rank, so the retained
    covariate structure is the estimable part of the SAME model rather than a
    different one. Returns the kept column indices, or ``None`` when the
    biomarker term itself is not estimable (biomarker status collinear with the
    lineage structure on the observed rows) — the one case that is a genuine
    exclusion rather than a re-levelling.
    """
    n_rows, n_columns = design.shape
    if n_rows == 0 or n_columns == 0:
        return None
    basis: list[FloatArray] = []
    keep: list[int] = []
    tolerance = float(max(n_rows, n_columns)) * float(np.finfo(np.float64).eps)

    def _accept(index: int) -> bool:
        column = design[:, index].astype(np.float64)
        norm = float(np.linalg.norm(column))
        if norm == 0.0:
            return False
        residual = column.copy()
        for vector in basis:
            residual -= float(residual @ vector) * vector
        residual_norm = float(np.linalg.norm(residual))
        if residual_norm <= tolerance * norm * float(max(1, len(basis) + 1)):
            return False
        basis.append(residual / residual_norm)
        keep.append(index)
        return True

    for index in range(n_columns - 1):
        _accept(index)
    if not _accept(n_columns - 1):
        return None
    if int(np.linalg.matrix_rank(design[:, keep])) < len(keep):  # pragma: no cover - defensive
        return None
    return keep


def _fit_biomarker_effect(
    values: FloatArray, genes: list[str], design: FloatArray
) -> tuple[FloatArray, FloatArray, FloatArray, FloatArray]:
    """Fit one design group and return its per-gene biomarker-term statistics.

    ``values`` is samples x genes (NaN = missing) and ``design`` carries the
    biomarker term in its LAST column. Returns
    ``(coefficient, stdev_unscaled, sigma, df_residual)``, all in ``genes``
    order; per-gene missingness is handled by inmoose exactly as limma does.
    """
    expression = pd.DataFrame(values.T, index=genes)
    fit = lmFit(expression, design=design)
    coefficients = pd.DataFrame(fit.coefficients).reindex(genes)
    stdev_unscaled = pd.DataFrame(fit.stdev_unscaled).reindex(genes)
    return (
        coefficients.to_numpy(dtype=np.float64)[:, -1],
        stdev_unscaled.to_numpy(dtype=np.float64)[:, -1],
        np.asarray(fit.sigma, dtype=np.float64),
        np.asarray(fit.df_residual, dtype=np.float64),
    )


@dataclass(frozen=True)
class ModeratedScanResult:
    """Moderated scan output: per-gene table plus scan-level metadata.

    ``table`` has one row per input gene column, in input order, with columns:
    ``gene``, ``tested``, ``exclusion`` (empty string when tested),
    ``n_biomarker``/``n_reference`` (non-missing counts per group),
    ``coefficient`` (UNSHRUNK lineage-adjusted biomarker effect, native
    units), ``ci_low``/``ci_high`` (moderated CI at ``confidence_level``),
    ``standard_error`` (moderated: ``sqrt(s2_post) * stdev_unscaled``),
    ``t_statistic``/``p_value`` (moderated), ``q_bh`` (primary FDR) and
    ``q_by`` (dependence-robust sensitivity) over the tested family,
    ``sigma`` (unshrunk residual SD), ``s2_post`` (posterior variance),
    ``adjusted_std_effect`` (the lineage-ADJUSTED coefficient standardized by
    the moderated residual SD, ``coefficient / sqrt(s2_post)`` — the only
    standardized effect in this module that belongs beside the adjusted
    coefficient), ``df_residual`` and ``df_total`` (residual + prior df,
    capped at the pooled df), plus ``relevelled`` and ``n_design_columns``
    recording whether the gene was fit on the full design or a re-levelled
    reduced one. Excluded genes carry NaN statistics and a reason — they are
    not part of the FDR family. ``df_prior`` may be ``inf`` (total shrinkage
    when no variance heterogeneity is detectable).

    ``n_tested`` is the FDR family size: the BH/BY denominator of this scan.
    ``exclusion_counts`` breaks the untested remainder down by reason.
    """

    table: pd.DataFrame
    design_columns: list[str]
    reference_lineage: str
    n_samples: int
    n_genes: int
    n_tested: int
    df_prior: float
    s2_prior: float
    confidence_level: float
    min_per_group: int
    n_relevelled: int = 0
    exclusion_counts: dict[str, int] | None = None


def _validate_scores(scores: pd.DataFrame) -> tuple[FloatArray, list[str]]:
    """Coerce a samples x genes frame to float64 values and unique gene names."""
    if len(scores) == 0 or scores.shape[1] == 0:
        raise ValueError(f"scores must be a non-empty samples x genes frame, got {scores.shape}")
    genes = [str(column) for column in scores.columns]
    if len(set(genes)) != len(genes):
        raise ValueError("scores columns (gene names) must be unique")
    return scores.to_numpy(dtype=np.float64), genes


def moderated_scan(
    scores: pd.DataFrame,
    is_biomarker: npt.ArrayLike,
    lineage: npt.ArrayLike,
    *,
    min_per_group: int = _MIN_PER_GROUP_FLOOR,
    confidence_level: float = 0.95,
) -> ModeratedScanResult:
    """Lineage-adjusted moderated t scan of every gene against a biomarker.

    ``scores`` is samples x genes (NaN = missing); ``is_biomarker`` is a
    boolean mask over samples; ``lineage`` assigns each sample its lineage
    label. Fits ``score ~ intercept + C(lineage) + biomarker`` per gene via
    inmoose ``lmFit``/``eBayes``/``topTable`` and reports, per gene, the
    unshrunk biomarker coefficient with a moderated confidence interval,
    the moderated t and p-value, BH (primary) and BY (sensitivity) q-values
    over the tested family, group sizes, and degrees of freedom. See
    :class:`ModeratedScanResult` for the exact table schema and ADR-0013 for
    the protocol this implements.
    """
    if min_per_group < _MIN_PER_GROUP_FLOOR:
        raise ValueError(f"min_per_group must be >= {_MIN_PER_GROUP_FLOOR}, got {min_per_group}")
    if not 0.0 < confidence_level < 1.0:
        raise ValueError(f"confidence_level must be in (0, 1), got {confidence_level}")
    values, genes = _validate_scores(scores)
    mask = np.asarray(is_biomarker, dtype=bool)
    design, design_columns, reference = lineage_design_matrix(mask, lineage)
    n_samples, n_coefficients = design.shape
    if n_samples - n_coefficients < 1:
        raise ValueError(
            f"no residual degrees of freedom: {n_samples} samples cannot support "
            f"{n_coefficients} design columns"
        )

    finite = np.isfinite(values)
    n_obs = finite.sum(axis=0)
    n_biomarker = finite[mask].sum(axis=0)
    n_reference = finite[~mask].sum(axis=0)
    observed_max = np.where(finite, values, -np.inf).max(axis=0)
    observed_min = np.where(finite, values, np.inf).min(axis=0)

    n_genes = len(genes)
    exclusion = np.full(n_genes, "", dtype=object)
    insufficient = (n_biomarker < min_per_group) | (n_reference < min_per_group)
    exclusion[insufficient] = EXCLUSION_INSUFFICIENT_N
    constant = (exclusion == "") & ~(observed_max > observed_min)
    exclusion[constant] = EXCLUSION_CONSTANT_SCORE
    # Genes with missing entries are fit on a reduced design; group them by
    # missingness pattern. A pattern that cannot support the FULL design is
    # RE-LEVELLED to the estimable subset of the same model (dropping lineage
    # levels its observed rows never see) rather than abandoned; only a
    # biomarker term that is genuinely collinear with the observed lineage
    # structure, or a pattern with no residual df left even after re-levelling,
    # is excluded. Complete genes inherit the global checks performed above.
    full_columns = list(range(n_coefficients))
    design_groups: dict[tuple[int, ...], list[int]] = {}
    patterns: dict[bytes, list[int]] = {}
    for gene_index in np.flatnonzero((exclusion == "") & (n_obs < n_samples)):
        patterns.setdefault(finite[:, gene_index].tobytes(), []).append(int(gene_index))
    for pattern, gene_indices in patterns.items():
        observed = np.frombuffer(pattern, dtype=np.bool_)
        n_observed = int(observed.sum())
        if n_observed - n_coefficients >= 1 and (
            int(np.linalg.matrix_rank(design[observed])) == n_coefficients
        ):
            continue  # full design; fitted with the complete-case group
        keep = estimable_columns(design[observed])
        if keep is None:
            exclusion[gene_indices] = EXCLUSION_RANK_DEFICIENT
        elif n_observed - len(keep) < 1:
            exclusion[gene_indices] = EXCLUSION_INSUFFICIENT_DF
        else:
            design_groups.setdefault(tuple(keep), []).extend(gene_indices)

    tested = np.asarray(exclusion == "", dtype=bool)
    if not tested.any():
        raise ValueError("no testable genes after per-gene validation")
    tested_indices = [int(index) for index in np.flatnonzero(tested)]
    tested_genes = [genes[index] for index in tested_indices]

    relevelled_indices = {index for members in design_groups.values() for index in members}
    n_design_columns = np.full(n_genes, np.nan, dtype=np.float64)
    n_design_columns[tested_indices] = float(n_coefficients)
    groups: dict[tuple[int, ...], list[int]] = {
        tuple(full_columns): [index for index in tested_indices if index not in relevelled_indices]
    }
    for columns, members in design_groups.items():
        kept = [index for index in members if tested[index]]
        if kept:
            groups.setdefault(columns, []).extend(kept)
            n_design_columns[kept] = float(len(columns))

    _install_inmoose_compat_shims()
    order = {gene_index: position for position, gene_index in enumerate(tested_indices)}
    coefficient = np.full(len(tested_indices), np.nan, dtype=np.float64)
    stdev_unscaled_all = np.full(len(tested_indices), np.nan, dtype=np.float64)
    sigma_all = np.full(len(tested_indices), np.nan, dtype=np.float64)
    df_residual_all = np.full(len(tested_indices), np.nan, dtype=np.float64)
    for columns, members in groups.items():
        if not members:
            continue
        positions = [order[index] for index in members]
        group_coef, group_stdev, group_sigma, group_df = _fit_biomarker_effect(
            values[:, members], [genes[index] for index in members], design[:, list(columns)]
        )
        coefficient[positions] = group_coef
        stdev_unscaled_all[positions] = group_stdev
        sigma_all[positions] = group_sigma
        df_residual_all[positions] = group_df

    # One empirical-Bayes fit over the whole family: the per-gene designs may
    # differ in their lineage columns, but every one of them carries the SAME
    # biomarker term last, and eBayes moderates residual variances across genes
    # with differing residual df by construction (Smyth 2004).
    coefficient_frame = pd.DataFrame({_BIOMARKER_COEFFICIENT: coefficient}, index=tested_genes)
    fit = eBayes(
        MArrayLM(
            coefficient_frame,
            pd.DataFrame({_BIOMARKER_COEFFICIENT: stdev_unscaled_all}, index=tested_genes),
            sigma_all,
            df_residual_all,
            None,
        )
    )
    top = topTable(
        fit,
        coef=_BIOMARKER_COEFFICIENT,
        number=len(tested_genes),
        sort_by="P",
        confint=confidence_level,
    ).reindex(tested_genes)

    p_tested = top["pvalue"].to_numpy(dtype=np.float64)
    if not np.all(np.isfinite(p_tested)):
        raise RuntimeError("moderated scan produced non-finite p-values for tested genes")
    q_bh_tested = benjamini_hochberg(p_tested)
    q_by_tested = benjamini_yekutieli(p_tested)

    s2_post = np.asarray(fit.s2_post, dtype=np.float64)
    standard_error = stdev_unscaled_all * np.sqrt(s2_post)

    def _spread(tested_values: npt.ArrayLike) -> FloatArray:
        full = np.full(n_genes, np.nan, dtype=np.float64)
        full[tested_indices] = np.asarray(tested_values, dtype=np.float64)
        return full

    relevelled = np.zeros(n_genes, dtype=bool)
    relevelled[sorted(relevelled_indices)] = True
    table = pd.DataFrame(
        {
            "gene": genes,
            "tested": tested,
            "exclusion": [str(reason) for reason in exclusion],
            "n_biomarker": n_biomarker.astype(np.int64),
            "n_reference": n_reference.astype(np.int64),
            "coefficient": _spread(top["log2FoldChange"].to_numpy(dtype=np.float64)),
            "ci_low": _spread(top["CI_L"].to_numpy(dtype=np.float64)),
            "ci_high": _spread(top["CI_R"].to_numpy(dtype=np.float64)),
            "standard_error": _spread(standard_error),
            "t_statistic": _spread(top["stat"].to_numpy(dtype=np.float64)),
            "p_value": _spread(p_tested),
            "q_bh": _spread(q_bh_tested),
            "q_by": _spread(q_by_tested),
            "sigma": _spread(sigma_all),
            "s2_post": _spread(s2_post),
            "adjusted_std_effect": _spread(coefficient / np.sqrt(s2_post)),
            "df_residual": _spread(df_residual_all),
            "df_total": _spread(np.asarray(fit.df_total, dtype=np.float64)),
            "relevelled": relevelled & tested,
            "n_design_columns": n_design_columns,
        }
    )
    exclusion_counts = {
        str(reason): int(count)
        for reason, count in pd.Series(exclusion[~tested]).value_counts().items()
    }
    return ModeratedScanResult(
        table=table,
        design_columns=design_columns,
        reference_lineage=reference,
        n_samples=n_samples,
        n_genes=n_genes,
        n_tested=int(tested.sum()),
        df_prior=float(fit.df_prior),
        s2_prior=float(fit.s2_prior),
        n_relevelled=int((relevelled & tested).sum()),
        exclusion_counts=exclusion_counts,
        confidence_level=confidence_level,
        min_per_group=min_per_group,
    )


def ols_scan(
    scores: pd.DataFrame,
    is_biomarker: npt.ArrayLike,
    lineage: npt.ArrayLike,
    *,
    confidence_level: float = 0.95,
) -> pd.DataFrame:
    """Vectorized shared-design OLS cross-check of the moderated scan.

    The dossier's dependency-free path: one pseudoinverse of the shared
    design plus matrix products fits every gene at once. Complete-case only —
    raises on any non-finite score (per-gene missingness is
    :func:`moderated_scan`'s job). Returns one row per gene with the same
    biomarker-term-last design: ``gene``, ``coefficient`` (identical to the
    inmoose coefficient by construction; unit-tested), classical
    ``standard_error`` (``sigma * sqrt(diag((X'X)^-1)[-1])``), ``sigma``,
    ``df_residual``, ``t_statistic``, ``p_value`` and the classical
    ``ci_low``/``ci_high`` at ``confidence_level``. Zero-residual genes get
    NaN inferential statistics, never fabricated numbers.
    """
    if not 0.0 < confidence_level < 1.0:
        raise ValueError(f"confidence_level must be in (0, 1), got {confidence_level}")
    values, genes = _validate_scores(scores)
    if not np.all(np.isfinite(values)):
        raise ValueError(
            "scores must be finite (complete-case) for the OLS cross-check; "
            "moderated_scan handles per-gene missingness"
        )
    design, _, _ = lineage_design_matrix(is_biomarker, lineage)
    n_samples, n_coefficients = design.shape
    df_residual = n_samples - n_coefficients
    if df_residual < 1:
        raise ValueError(
            f"no residual degrees of freedom: {n_samples} samples cannot support "
            f"{n_coefficients} design columns"
        )

    pseudoinverse = np.linalg.pinv(design)
    beta = pseudoinverse @ values
    residual = values - design @ beta
    sigma_squared = (residual**2).sum(axis=0) / df_residual
    unscaled_variance = float((pseudoinverse @ pseudoinverse.T)[-1, -1])
    with np.errstate(invalid="ignore", divide="ignore"):
        standard_error = np.sqrt(sigma_squared * unscaled_variance)
        t_statistic = beta[-1] / standard_error
    usable = standard_error > 0.0
    t_safe = np.where(usable, t_statistic, 0.0)
    p_value = 2.0 * np.asarray(stats.t.sf(np.abs(t_safe), df_residual), dtype=np.float64)
    t_critical = float(stats.t.ppf(0.5 + confidence_level / 2.0, df_residual))
    half_width = t_critical * standard_error
    nan = np.float64(np.nan)
    return pd.DataFrame(
        {
            "gene": genes,
            "coefficient": beta[-1],
            "standard_error": np.where(usable, standard_error, nan),
            "sigma": np.sqrt(sigma_squared),
            "df_residual": np.full(len(genes), float(df_residual)),
            "t_statistic": np.where(usable, t_statistic, nan),
            "p_value": np.where(usable, p_value, nan),
            "ci_low": np.where(usable, beta[-1] - half_width, nan),
            "ci_high": np.where(usable, beta[-1] + half_width, nan),
        }
    )


def moderated_permutation_hit_counts(
    scores: pd.DataFrame,
    masks: npt.ArrayLike,
    lineage: npt.ArrayLike,
    *,
    q_threshold: float,
    min_abs_coefficient: float,
    min_per_group: int = _MIN_PER_GROUP_FLOOR,
    progress: Callable[[int, int], None] | None = None,
) -> pd.DataFrame:
    """Per-mask hit counts under the moderated scan, for permutation calibration.

    The moderated-scan counterpart of
    :func:`~lantern.analysis.statistics.scan.permutation_hit_counts`: for
    every mask row (one biomarker labelling, e.g. the observed labels or one
    within-lineage shuffle from
    :func:`~lantern.analysis.statistics.scan.grouped_permutation_masks`) it
    runs the full lineage-adjusted moderated scan and counts
    ``n_significant`` (``q_bh < q_threshold``) and ``n_hits`` (additionally
    ``|coefficient| >= min_abs_coefficient`` — the frozen hit rule of
    q-threshold AND effect floor). Returns one row per mask with columns
    ``n_tested``, ``n_significant``, ``n_hits``, in order. Deterministic
    given the masks; within-lineage shuffles preserve per-lineage label
    counts, so the full design stays estimable whenever the observed one is.
    Each row is a complete lmFit/eBayes fit — budget roughly a second per
    row at 800 samples x 18k genes.
    """
    if not 0.0 < q_threshold < 1.0:
        raise ValueError(f"q_threshold must be in (0, 1), got {q_threshold}")
    if min_abs_coefficient < 0.0:
        raise ValueError(f"min_abs_coefficient must be >= 0, got {min_abs_coefficient}")
    mask_rows = np.asarray(masks, dtype=bool)
    if mask_rows.ndim == 1:
        mask_rows = mask_rows[np.newaxis, :]
    if mask_rows.ndim != 2 or mask_rows.shape[1] != len(scores):
        raise ValueError(
            f"masks must have shape (n_masks, {len(scores)}) or ({len(scores)},), "
            f"got {mask_rows.shape}"
        )
    rows: list[dict[str, int]] = []
    total = len(mask_rows)
    for index, mask_row in enumerate(mask_rows, start=1):
        result = moderated_scan(scores, mask_row, lineage, min_per_group=min_per_group)
        table = result.table
        tested = table["tested"].to_numpy(dtype=bool)
        q_bh = table["q_bh"].to_numpy(dtype=np.float64)
        coefficient = table["coefficient"].to_numpy(dtype=np.float64)
        with np.errstate(invalid="ignore"):
            significant = tested & (q_bh < q_threshold)
            hits = significant & (np.abs(coefficient) >= min_abs_coefficient)
        rows.append(
            {
                "n_tested": int(tested.sum()),
                "n_significant": int(significant.sum()),
                "n_hits": int(hits.sum()),
            }
        )
        if progress is not None:
            progress(index, total)
    return pd.DataFrame(rows, columns=["n_tested", "n_significant", "n_hits"])
