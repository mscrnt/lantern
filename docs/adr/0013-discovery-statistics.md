# ADR-0013: Discovery Mode biomarker–dependency association statistics

- **Status:** Accepted
- **Date:** 2026-08-17
- **Source protocol:** [Groundwork 0003](../research/0003-discovery-mode-groundwork.md) §2
  (the verified Discovery Mode design dossier). The dossier's findings text
  referred to this decision as a future "ADR-0011"/"ADR-0012"; numbering is
  reconciled here — ADR-0012 was taken by the internal-control outcome
  vocabulary, so the Discovery statistics protocol is ADR-0013.
- **Implementation:** `src/lantern/analysis/statistics/moderated.py`
  (+ `benjamini_yekutieli` in `cohort.py`), tests in
  `tests/test_statistics_moderated.py`.

## Context

Study 0001 (run `2026-08-17-wrn-msi-chan2019-002`) measured the cost of
ignoring lineage: its lineage-preserving permutation null was materially
hotter than the naive null — mean permutation hits 0.01 → 0.10 (CRISPR,
~10x) and 0.02 → 0.23 (DRIVE, ~11.5x), p95 0 → 1 in both arms. That gap is
unmodelled lineage confounding. The dossier's PRISM/MSI slice shows the same
entanglement from the other side (uterus is MSI-majority while gastric is
MSS-majority), so a pooled unadjusted test will report lineage effects as
biomarker effects. Discovery Mode cannot run on a statistic that ignores
lineage.

Both reference frameworks adjust for it as standard practice (verified in the
dossier's findings):

- **GDSC / Sanger ANOVA** (GDSCTools documentation; same consortium as
  Iorio 2016; software citation Cokelaer 2018): default OLS
  `Y ~ C(tissue) + C(media) + C(MSI) + Feature`, the tested feature always
  LAST, Type I sequential sums of squares — the feature effect is assessed
  only after tissue is absorbed.
- **Broad `cdsr_models`** (`R/linear_association.R`): `limma::lmFit` +
  `eBayes` with optional covariates appended to the design, plus a projected
  confounder OLS path; BH q-values; `ashr` for effect-size ranking.
  `UNVERIFIED`: whether the current DepMap portal build still executes that
  code (staff statement dates to 2020).

MSI-relevant lineages have cohorts in the tens (dossier §2.4), which is where
empirical-Bayes variance moderation earns its keep.

## Decision

Adopt the dossier §2 protocol as follows. All thresholds and guardrails for a
given scan are frozen in the study YAML before execution and never tuned
after seeing results.

1. **Model form.** Per arm, per gene:
   `score ~ intercept + C(OncotreeLineage) + biomarker`, the biomarker term
   LAST (the GDSC convention above), fitted by OLS. Lineage is always a
   covariate; dummies use the lexicographically first level as reference. A
   single-lineage scan (the within-lineage tier-two pattern) legitimately
   reduces to `score ~ biomarker`. Arms (CRISPR, DRIVE, PRISM) are never
   pooled.

2. **Moderated t as the primary test statistic** via the pinned
   `inmoose==0.9.1` port of limma — `lmFit` + `eBayes` + `topTable`
   (Smyth 2004; Ritchie 2015; Colange 2025). Only the residual variances are
   moderated (`sigma^2` shrunk toward `s2_prior` giving `s2_post`, residual
   df augmented by `df_prior`); the coefficient is untouched.

3. **Effects are UNSHRUNK and in native units.** Every scan reports the
   plain OLS biomarker coefficient with a moderated confidence interval. The
   hit rule is the study-0001 convention: BH q below the frozen threshold
   **AND** absolute effect at or above the frozen floor. Significance alone
   ranks nothing.

4. **Cross-check gate.** A vectorized, dependency-free OLS path
   (`ols_scan`: one shared-design pseudoinverse plus matrix products)
   validates the inmoose fit: coefficients must agree to ~1e-10 and the SEs
   must satisfy the documented relationship
   `se_moderated / se_ols == sqrt(s2_post) / sigma` (only variances are
   shrunk). Both identities are enforced by unit tests. The dossier's
   stricter fidelity gate — reproducing a known **R** `limma::eBayes` output
   from a vendored fixture — remains **OPEN / UNVERIFIED**: no R toolchain is
   available here, and fabricating "R reference values" is forbidden. Until
   that fixture exists, inmoose's moderated columns are accepted on the
   strength of (a) the exact OLS identities, (b) exact agreement of
   `s2_post` with the Smyth 2004 closed-form posterior given the estimated
   hyperparameters, (c) the CI formula check, and (d) shrinkage-direction
   tests — with the unshrunk coefficient and OLS cross-check always computed
   alongside.

5. **Multiple testing: BH primary, BY sensitivity.** Within each pre-
   registered (arm x biomarker) family: Benjamini-Hochberg (1995) is the
   primary FDR; Benjamini-Yekutieli (2001) is reported alongside on every
   scan as the dependence-robust sensitivity — gene–gene dependence in
   dependency screens is not proven PRDS, so BY is pre-registered, not a
   footnote. Implementation: `scipy.stats.false_discovery_control`
   (`"bh"`/`"by"`), unit-tested against hand-computed values and
   `statsmodels.stats.multitest.multipletests` reference output.

6. **Permutation calibration retained.** The seeded lineage-preserving
   permutation machinery of run `2026-08-17-wrn-msi-chan2019-002`
   (`grouped_permutation_masks`) remains the empirical check that adjustment
   removed what the permutations detected: `moderated_permutation_hit_counts`
   reruns the full moderated scan per within-lineage label shuffle and
   reports hit counts under the frozen q-threshold + effect-floor rule.
   Within-lineage shuffles preserve per-lineage label counts, so design
   estimability is invariant across permutations.

7. **Missing values, re-levelling, and exclusions.** Genes are fitted on their
   observed samples (limma's own gene-wise reduced-design behavior, with
   per-gene residual df feeding `eBayes`). When a gene's observed rows cannot
   support the FULL design, the design is **re-levelled** for that gene before
   any exclusion is considered: the columns its observed rows cannot identify
   (typically the dummy of a lineage level that gene never sees, or — when the
   unobserved level is the reference — one redundant dummy) are dropped, and
   the SAME model is fitted on the estimable remainder with the biomarker term
   still last. Re-levelling is recorded per gene (`relevelled`,
   `n_design_columns`) and per arm (`n_relevelled`). Only genes that still
   cannot support the model are excluded, with a recorded reason
   (`insufficient_n`, `constant_score`, `insufficient_df`,
   `design_rank_deficient` — the last now meaning the biomarker term is
   genuinely collinear with the observed lineage structure, not merely that a
   covariate level is missing). Excluded genes carry NaN statistics — never
   fabricated numbers — and are **not part of the FDR family**: the BH/BY
   denominator is the count of genes actually fitted (`n_tested`), which every
   report prints beside the q-values rather than leaving a reader to assume the
   family size.

   Because per-gene designs can now differ in their lineage columns, the
   empirical-Bayes step is run once over a fit reduced to its single biomarker
   coefficient column (`lmFit` per design group, then one `eBayes` over the
   assembled per-gene coefficient, unscaled SD, `sigma` and residual df).
   `eBayes` moderates residual variances across genes with differing residual
   df by construction (Smyth 2004), and limma's per-coefficient statistics
   depend on no other coefficient column, so this is value-identical to the
   previous single-design path for genes whose design did not change — asserted
   by the unchanged hand-computed and cross-check tests.

7b. **Standardized effect size.** The scan emits `adjusted_std_effect` — the
    lineage-adjusted coefficient divided by the moderated residual SD
    (`sqrt(s2_post)`) — as its own column. It is NOT Hedges' g, and the Hedges'
    g reported by the naive Welch scan is UNADJUSTED: pairing that g with an
    adjusted coefficient describes two different models as though they were
    one, so the two are named apart in every artifact. The dossier's
    coefficient + CI + Hedges' g triple is therefore only partly delivered, and
    that is recorded in the study limitations rather than papered over.

8. **ash — deferred.** No maintained Python port of `ashr` was located
   (bounded search: WebSearch + PyPI; **not exhaustive**). Rejected-for-now,
   not unconsidered; revisit if a maintained port appears or an R dependency
   is ever accepted (Stephens 2017 is the method).

9. **MixedLM — diagnostic-only.** Random-effect lineage models are feasible
   but slower, and neither reference framework uses them. Escalation
   criterion: if the retained permutation calibration stays materially hot
   after fixed-effect adjustment (adjusted-scan null hit rates comparable to
   the unadjusted ~10–11.5x inflation rather than collapsing toward the
   naive null), a MixedLM diagnostic pass is warranted before trusting the
   scan; adoption as primary would require a new ADR.

10. **Regression gate before any novel scan.** WRN must remain the top MSI
    dependency in both arms under this lineage-adjusted model before
    Discovery Mode runs any novel biomarker scan (Chan 2019 + study 0001).
    The gate is declared in the study YAML (`regression_gate`: gene, arms,
    direction, `max_rank`, `halt_on_failure`, rationale), evaluated by
    `lantern.discover.stages.evaluate_regression_gate` **before** candidates are
    assembled, and recorded in `discovery.json` and `report.md` with the anchor
    gene's rank per arm by both q and effect. A gate that leaves no artifact
    cannot fail a future run, so pass/fail is written on every run, and with
    `halt_on_failure` a failed gate stops the run instead of publishing
    candidates behind a broken anchor.

11. **Pinned-library compatibility shims** (implementation detail, recorded
    because it touches the statistics path). Two defects in inmoose 0.9.1's
    `eBayes` are neutralized at its call boundary, both restoring the
    behavior of the R original and neither changing any correctly computed
    number:
    - `fitFDist` returns `df_prior` as a Python `float`; when it is `inf`
      (legitimate total-shrinkage case) `eBayes` evaluates `~True == -2` and
      crashes (`KeyError: -2`). The shim re-types the value as `np.float64`
      (value unchanged) so eBayes takes its intended infinite-df branch.
    - `tmixture_vector` mutates its `df` argument in place while `_ebayes`
      passes it the very `df_total` array it returns, silently clobbering
      per-gene `df_total` (and the CIs of reduced-df genes) to the maximum
      df. A defensive copy restores R's copy-on-modify semantics. Moderated
      p-values were computed before the mutation and were never affected.

    Both shims are idempotent, unit-tested, and become inert if upstream
    fixes land. If a future inmoose upgrade changes eBayes behavior, the
    cross-check gate (4) is the tripwire.

## Alternatives Considered

- **Plain OLS t as primary (no moderation).** Rejected: MSI-relevant
  lineages have n in the tens, exactly where per-gene variance estimates are
  noisy and moderation is the established remedy (Smyth 2004). The OLS path
  is retained as the cross-check and fallback.
- **statsmodels OLS as the cross-check implementation.** The dossier named
  `statsmodels` 0.14.6 as the fallback fitter. Implemented instead as the
  closed-form pseudoinverse OLS in numpy — the identical estimator (verified
  per gene against `np.linalg.lstsq` and scipy t distributions in tests)
  without adding a direct dependency; statsmodels remains available
  transitively and is used in tests as a reference for BH/BY values
  (Seabold & Perktold 2010).
- **ashr-style effect-size shrinkage now.** Deferred (Decision 8): reference
  implementation is R; no maintained Python port located.
- **Pooling arms or genes x biomarkers into one FDR family.** Rejected:
  families are pre-registered per (arm x biomarker); pooling would let a
  strong arm buy discoveries in a weak one and blur provenance of the
  q-value. BY-per-family covers the dependence worry instead.
- **BY as primary.** Rejected: needlessly conservative when BH's PRDS
  condition may well hold; the honest posture is both, pre-registered, per
  scan.
- **MixedLM (random lineage effects) as primary.** Rejected for now
  (Decision 9): slower, unprecedented in both reference frameworks, and the
  fixed-effect + permutation-calibration pair already measures what random
  effects would model.
- **Vendoring a patched inmoose or forking it.** Rejected: a fork weakens
  the pin (ADR-0008 logic — stay on the publisher's bytes). Boundary shims
  keep the pinned package authoritative and are testably value-preserving.
- **Requiring complete-case matrices to dodge the varying-df code paths.**
  Rejected: DRIVE/DEMETER2 has substantial per-gene missingness; silently
  dropping samples or genes would be a hidden transformation.

## Consequences

- Discovery scans report, per gene: unshrunk coefficient + moderated CI,
  moderated t/p, `q_bh` (primary) and `q_by` (sensitivity), per-group n,
  per-gene residual and total df, `sigma`/`s2_post`, and an exclusion reason
  when untested — everything a hypothesis card needs to show its statistical
  evidence layer honestly.
- Compute is a non-issue, as the dossier estimated: a full 800 x 18k
  complete-case fit runs in well under a second on this workstation;
  moderated permutation calibration costs roughly one fit per permutation
  (minutes per thousand), which is accepted and documented in the function
  docstring.
- `df_prior = inf` (total shrinkage) is a legitimate outcome, not an error:
  all genes then share `s2_post = s2_prior` and `df_total` equals the pooled
  residual df — limma's documented limiting behavior, covered by tests.
- The R-limma fixture gate (Decision 4) is carried as an open `UNVERIFIED`
  item: closing it requires generating a reference output with R
  `limma::eBayes` on a vendored fixture and committing both. Until then, any
  report leaning on moderated q-values should note the gate's status.
- The two upstream defects should be reported to inmoose; if fixed, the
  shims become no-ops and can be retired without behavior change.

## References

All citations below are reproduced from the verified-citations register of
[Groundwork 0003](../research/0003-discovery-mode-groundwork.md) §7; nothing
is cited from memory.

| Citation | IDs |
|---|---|
| Smyth GK, "Linear models and empirical Bayes methods for assessing differential expression in microarray experiments," *Stat Appl Genet Mol Biol*, 2004 | DOI `10.2202/1544-6115.1027`; PMID 16646809 |
| Ritchie ME, "limma powers differential expression analyses for RNA-sequencing and microarray studies," *Nucleic Acids Research*, 2015 | DOI `10.1093/nar/gkv007`; PMID 25605792 |
| Colange M, "Differential expression analysis with inmoose, the integrated multi-omic open-source environment in Python," *BMC Bioinformatics*, 2025 | DOI `10.1186/s12859-025-06180-7`; PMID 40551108 |
| Iorio F, "A Landscape of Pharmacogenomic Interactions in Cancer," *Cell*, 2016 | DOI `10.1016/j.cell.2016.06.017`; PMID 27397505 |
| Cokelaer T, "GDSCTools for mining pharmacogenomic interactions in cancer," *Bioinformatics*, 2018 | DOI `10.1093/bioinformatics/btx744`; PMID 29186349 |
| Benjamini Y & Hochberg Y, "Controlling the False Discovery Rate: A Practical and Powerful Approach to Multiple Testing," *JRSS B*, 1995 | DOI `10.1111/j.2517-6161.1995.tb02031.x` |
| Benjamini Y & Yekutieli D, "The control of the false discovery rate in multiple testing under dependency," *Annals of Statistics*, 2001 | DOI `10.1214/aos/1013699998` |
| Stephens M, "False discovery rates: a new deal," *Biostatistics*, 2017 | DOI `10.1093/biostatistics/kxw041`; PMID 27756721 |
| Seabold S & Perktold J, "statsmodels: Econometric and statistical modeling with python," *Proc. 9th Python in Science Conf.*, 2010 | — |
| Chan EM, "WRN helicase is a synthetic lethal target in microsatellite unstable cancers," *Nature*, 2019 | DOI `10.1038/s41586-019-1102-x`; PMID 30971823 |
