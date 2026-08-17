<!-- Generated from run 2026-08-17-wrn-msi-26q1-crosscheck-009 by `lantern reproduce studies/wrn-msi-26q1-crosscheck.yaml`; the full artifact tree (config, provenance, results parquet/json, figures, logs) lives under runs/2026-08-17-wrn-msi-26q1-crosscheck-009/ (runs/ is gitignored local history). -->

# Robustness check (UNPINNED 26Q1 cross-check): does the pinned WRN/MSI dependency result hold on DepMap Public 26Q1?

**Run:** `2026-08-17-wrn-msi-26q1-crosscheck-009` — study `wrn-msi-26q1-crosscheck`, seed `20260317`.

> **UNPINNED CROSS-CHECK (ADR-0008 Track 2). This study is anchored to an UNPINNABLE source: DepMap Public 26Q1 is portal-only, with no version DOI, no stable auth-free URLs, and no publisher-published checksums; the recorded md5s are server-supplied GCS values captured at retrieval (data/raw/depmap/depmap-public-26q1-unpinned/RETRIEVAL.txt). Its results carry a weaker provenance class than anchored results. It CORROBORATES but never replaces the pinned anchor (study 0001, DepMap Public 24Q4, run 2026-08-17-wrn-msi-chan2019-002, commit 74b61db), and its outputs are stability findings about existing claims — no new biological claims.**

## Claim under reproduction

> Projects Achilles CRISPR/Cas9 and DRIVE each independently identified WRN, encoding a RecQ DNA helicase, as the top preferential dependency in MSI compared to MSS cell lines (Q values = 4.8x10-24 and 1.5x10-45, respectively, Fig. 1c).

— Chan EM et al. WRN helicase is a synthetic lethal target in microsatellite unstable cancers. Nature 568(7753):551-556, 2019. (Fig. 1c). DOI 10.1038/s41586-019-1102-x, PMID 30971823, PMCID PMC6580861. Verified verbatim at: https://pmc.ncbi.nlm.nih.gov/articles/PMC6580861/

Published cohorts (Fig. 1c): crispr: 32 MSI / 412 MSS.

## Declared deltas

| delta class | arm | description |
| --- | --- | --- |
| data_version | crispr | The paper's Achilles arm used DepMap 18Q4 Avana CERES gene-effect scores; this study uses DepMap Public 26Q1 CRISPRGeneEffect (Chronos), an UNPINNED portal-only release (ADR-0008 Track 2) with 1,208 models x 18,531 genes verified at acquisition. Expect ranking to reproduce, exact Q values NOT to. The per-line concordance check vs the paper's published CERES column quantifies this delta. |
| data_version | crispr | Relative to the PINNED anchor (study 0001, DepMap Public 24Q4): Chronos re-fit on more screened lines. Quantified internally by the cross-release per-line WRN concordance stage against the anchor's processed 24Q4 Parquet (expected high but NOT 1.0; no halt gate). |
| statistic | crispr | The paper used limma empirical-Bayes moderated t-statistics with Benjamini-Hochberg correction; this study uses per-gene Welch two-sided t-tests with Benjamini-Hochberg across the full tested family — identical frozen machinery to studies 0001/0002. Expect ranking to reproduce, exact Q values NOT to. |
| statistic | crispr | The paper tested the full screened gene family; this study applies its pre-registered coverage guardrails (minimum models per arm, maximum missing fraction per arm) before Benjamini-Hochberg, so the BH family differs and LANTERN's FDR values are not comparable in principle to any published FDR value. Per-arm tested-family sizes are reported with the results. |
| scope | study | Single-arm cross-check: the DRIVE RNAi side of Chan's two-screen claim is NOT re-run here — Project DRIVE has no 26Q1 counterpart, and study 0001's pinned Arm B result (zero data delta vs the archive Chan cited) stands as the reproduction of record for that side. |
| scope | crispr | Label coverage shrinks relative to the 26Q1 matrix: the label instrument is the paper's 2019 supplement, so cell lines screened after 2019 carry no CCLE_MSI label and are EXCLUDED-UNLABELED, with the count reported prominently in cohort construction. |

## Label instrument

- Instrument: Chan et al. 2019 Supplementary Table 1, column CCLE_MSI (substitution: **none** — the original instrument of the paper).
- Upstream validation: Ghandi et al. 2019 CCLE Supplementary Table 7 (CCLE.MSI.call in {inferred-MSI, inferred-MSS, undetermined}) is the upstream same-instrument record; 1330/1330 concordant with Chan CCLE_MSI at retrieval, and carries depMapID for the direct ModelID join (validated against the 26Q1 Model.csv with CCLEName cross-join and stale-ID exclusion, all counts reported).
- Excluded label values (with counts, below): ['indeterminate', 'NA'].
- Cross-check instrument (never cohort-defining): MSIsensor2-class MSIScore (DepMap 26Q1 OmicsGlobalSignatures.csv, IsDefaultEntryForModel == Yes — one row per model, 1,968 default-entry ModelIDs verified at acquisition).

## Citations

- **chan2019**: Chan EM et al. WRN helicase is a synthetic lethal target in microsatellite unstable cancers. Nature 568(7753):551-556, 2019.. DOI 10.1038/s41586-019-1102-x. PMID 30971823. PMCID PMC6580861. Verified at: https://pmc.ncbi.nlm.nih.gov/articles/PMC6580861/
- **ghandi2019**: Ghandi et al. Next-generation characterization of the Cancer Cell Line Encyclopedia. Nature 569:503-508, 2019.. PMCID PMC6697103. Verified at: https://pmc.ncbi.nlm.nih.gov/articles/PMC6697103/
- **depmap-24q4**: DepMap Public 24Q4 release, Figshare article 27993248 (CC BY 4.0). The PINNED ANCHOR of study 0001; this study's cross-release reference.. DOI 10.25452/figshare.plus.27993248.v1. Verified at: https://doi.org/10.25452/figshare.plus.27993248.v1
- **depmap-26q1**: DepMap Public 26Q1 release, DepMap portal (portal-only; isLatest at retrieval, 2026-08-17).. Verified at: https://depmap.org/portal/data_page/?tab=allData — *UNPINNED (ADR-0008 Track 2): no version DOI, no stable auth-free URLs, no publisher-published checksums. Integrity evidence is the server-supplied GCS md5s (etag == x-goog-hash) captured at retrieval and matched against local bytes, recorded with canonical object paths and generations in data/raw/depmap/depmap-public-26q1-unpinned/RETRIEVAL.txt.*

## Cohort construction

Label instrument accounting (all counts, exclusions never hidden):

| step | detail | counts |
| --- | --- | --- |
| label-instrument-rows | rows in Chan et al. 2019 Supplementary Table 1, column CCLE_MSI | total=1415, MSS=1218, MSI=99, NA=85, indeterminate=13 |
| label-exclusions | rows excluded because CCLE_MSI is in ['indeterminate', 'NA'] (excluded with counts, never hidden) | indeterminate=13, NA=85, total_excluded=98 |
| labeled-lines | lines labeled MSI or MSS | n_msi=99, n_mss=1218 |

**Arm A' - CRISPR (DepMap Public 26Q1 Chronos, UNPINNED cross-check):**

| step | detail | counts |
| --- | --- | --- |
| modelid-join | primary join Ghandi depMapID -> ModelID, validated against CCLE_ID -> Model.CCLEName -> ModelID; CCLEName join used as fallback for lines absent from Ghandi; resolved ModelIDs validated against Model.csv ModelID (ids absent from the study release excluded as stale, never folded into unscreened-line exclusions) | agree_both_paths=1301, ghandi_only=15, ccle_name_fallback=0, conflicts_excluded=1, unmapped_excluded=0, stale_model_id_excluded=8, duplicate_model_ids_excluded=0, mapped=1308 |
| modelid-join-conflicts | lines whose two join paths disagree (excluded): ['NCIH748_LUNG'] | n=1 |
| modelid-join-stale | lines whose resolved ModelID is absent from the study release's Model.csv (excluded as stale ids): ['ACCS_URINARY_TRACT', 'KOSC2_UPPER_AERODIGESTIVE_TRACT', 'KP1NL_PANCREAS', 'NCIH513_PLEURA', 'PL18_PANCREAS', 'RH1_SOFT_TISSUE', 'SCC90_UPPER_AERODIGESTIVE_TRACT', 'SF8657_SKIN'] | n=8 |
| crispr-matrix-models-unlabeled | models present in the crispr score matrix but carrying no usable label from the instrument (absent from it, label excluded, or unmappable) — EXCLUDED-UNLABELED with counts, never folded into either cohort | matrix_models=1208, excluded_unlabeled=415 |
| crispr-matrix-intersection | labeled, mapped lines present in the crispr score matrix | candidates=1308, no_screen_excluded_msi=35, no_screen_excluded_mss=480, n_msi=64, n_mss=729 |

Final crispr cohort: **64 MSI vs 729 MSS** (published Fig. 1c cohort: 32 MSI / 412 MSS — differences are the declared data-version delta: DepMap 26Q1 carries more screened, labeled lines (64/729 here) than the paper's 18Q4 screen set (32/412); label coverage nevertheless shrinks relative to the 26Q1 matrix itself, because post-2019 lines carry no CCLE_MSI label (EXCLUDED-UNLABELED counts in cohort construction)).

## Per-arm results

### Arm A' - CRISPR (DepMap Public 26Q1 Chronos, UNPINNED cross-check)

Cohort: **64 MSI vs 729 MSS** lines. Genes in matrix: 18531; tested under the frozen guardrails: 17630; excluded: 901 (per-gene exclusion reasons in `results/arm_crispr_scan.parquet`). Hits (q < threshold AND |mean diff| >= floor): **49**.

Top genes by the PRIMARY ranking (mean difference ascending among hits; pre-registered):

| rank | gene | n MSI/MSS | mean diff | 95% CI | Cohen's d | Hedges' g | p | q | hit |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `WRN (7486)` | 64/729 | -0.770 | [-1.014, -0.526] | -2.341 | -2.339 | 3.08e-08 | 3.88e-05 | yes |
| 2 | `PELO (53918)` | 64/729 | -0.565 | [-0.756, -0.374] | -1.054 | -1.053 | 1.22e-07 | 8.24e-05 | yes |
| 3 | `YRDC (79693)` | 64/729 | -0.403 | [-0.611, -0.196] | -0.417 | -0.417 | 2.14e-04 | 1.61e-02 | yes |
| 4 | `ADSL (158)` | 64/729 | -0.392 | [-0.569, -0.215] | -0.602 | -0.601 | 3.51e-05 | 4.92e-03 | yes |
| 5 | `RNPC3 (55599)` | 64/729 | -0.346 | [-0.455, -0.236] | -0.891 | -0.890 | 2.04e-08 | 2.77e-05 | yes |
| 6 | `RPL22L1 (200916)` | 64/729 | -0.339 | [-0.452, -0.226] | -1.387 | -1.385 | 9.94e-08 | 7.62e-05 | yes |
| 7 | `SDHC (6391)` | 64/729 | -0.292 | [-0.396, -0.188] | -0.715 | -0.715 | 3.29e-07 | 1.76e-04 | yes |
| 8 | `PRPF39 (55015)` | 64/729 | -0.275 | [-0.352, -0.199] | -1.030 | -1.029 | 4.66e-10 | 1.37e-06 | yes |
| 9 | `BRD2 (6046)` | 64/729 | -0.272 | [-0.394, -0.151] | -0.712 | -0.711 | 3.01e-05 | 4.46e-03 | yes |
| 10 | `TSC2 (7249)` | 64/729 | -0.268 | [-0.391, -0.145] | -0.557 | -0.557 | 4.53e-05 | 5.83e-03 | yes |

Top genes by q (the paper ranked by Q value; reported for comparability):

| rank | gene | n MSI/MSS | mean diff | 95% CI | Cohen's d | Hedges' g | p | q | hit |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `IGF1R (3480)` | 64/729 | +0.221 | [+0.167, +0.276] | +0.663 | +0.662 | 1.18e-12 | 2.07e-08 | yes |
| 2 | `VPS4A (27183)` | 64/729 | +0.184 | [+0.134, +0.235] | +0.511 | +0.510 | 5.02e-11 | 4.41e-07 | no |
| 3 | `LAIR2 (3904)` | 64/729 | +0.115 | [+0.085, +0.146] | +0.908 | +0.907 | 8.30e-11 | 4.41e-07 | no |
| 4 | `GYPA (2993)` | 64/729 | +0.138 | [+0.102, +0.175] | +1.183 | +1.182 | 1.00e-10 | 4.41e-07 | no |
| 5 | `HCAR3 (8843)` | 64/729 | +0.110 | [+0.080, +0.141] | +0.852 | +0.851 | 2.33e-10 | 8.22e-07 | no |
| 6 | `PRPF39 (55015)` | 64/729 | -0.275 | [-0.352, -0.199] | -1.030 | -1.029 | 4.66e-10 | 1.37e-06 | yes |
| 7 | `CST1 (1469)` | 64/729 | +0.113 | [+0.081, +0.145] | +1.026 | +1.025 | 8.73e-10 | 2.20e-06 | no |
| 8 | `FURIN (5045)` | 64/729 | +0.194 | [+0.136, +0.251] | +0.530 | +0.529 | 1.23e-09 | 2.71e-06 | no |
| 9 | `VPS4B (9525)` | 64/729 | +0.149 | [+0.103, +0.196] | +0.410 | +0.410 | 3.11e-09 | 6.10e-06 | no |
| 10 | `IRS2 (8660)` | 64/729 | +0.230 | [+0.158, +0.301] | +0.592 | +0.592 | 8.13e-09 | 1.43e-05 | yes |

Focus genes (claim gene, verified second hit, negative controls):

| gene | status | rank (primary) | rank (q) | n MSI/MSS | mean diff | Hedges' g | q |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `WRN (7486)` | hit | 1 | 14 | 64/729 | -0.770 | -2.339 | 3.88e-05 |
| `RPL22L1 (200916)` | hit | 6 | 23 | 64/729 | -0.339 | -1.385 | 7.62e-05 |
| `BLM (641)` | tested, not a hit | n/a | 4201 | 64/729 | -0.046 | -0.215 | 3.81e-01 |
| `RECQL (5965)` | tested, not a hit | n/a | 5636 | 64/729 | -0.023 | -0.191 | 4.84e-01 |
| `RECQL4 (9401)` | present, not tested (insufficient_n; measured in 74/1208 matrix models) | n/a | n/a | 3/31 | +0.123 | +0.342 | n/a |
| `RECQL5 (9400)` | tested, not a hit | n/a | 5602 | 64/729 | +0.024 | +0.151 | 4.83e-01 |

![Volcano (crispr)](figures/volcano_crispr.png)

![WRN by cohort (crispr)](figures/wrn_by_cohort_crispr.png)

Full per-gene table (EVERY gene, including untested ones with their exclusion reasons): `results/arm_crispr_scan.parquet`.

## Per-line concordance

- **crispr / WRN** vs `CRISPR_WRN_CERES`: n=511, Pearson r=0.8332, Spearman rho=0.8234, mean |diff|=0.0958, max |diff|=2.2637. Quantifies the declared data-version delta; no halt threshold. Population: all label-instrument rows with a line id mapped into the crispr matrix and a non-missing published CRISPR_WRN_CERES value — a MSI/MSS cohort label is NOT required, so n may exceed (and is not derivable from) the labeled cohort tables.

![Concordance crispr/WRN](figures/concordance_crispr_wrn.png)

## Cross-release per-line concordance (internal robustness)

Reference: LANTERN's own processed import of DepMap Public 24Q4 (pinned anchor of study 0001; run 2026-08-17-wrn-msi-chan2019-002) — `processed/depmap/24q4/crispr_gene_effect.parquet` (sha256 `e39665aaefea733bf43bb8ce901788fd1e910d3c2615899b24ec4ed082b16be0`). The reference is LANTERN's own md5-verified 24Q4 processed import — the same artifact the pinned run analyzed. Expected high but NOT 1.0: Chronos is re-fit on more lines in 26Q1. Shared ModelIDs only; r and n reported.

- **crispr / WRN** vs DepMap Public 24Q4 (pinned anchor of study 0001; run 2026-08-17-wrn-msi-chan2019-002): n=1177, Pearson r=0.9923, Spearman rho=0.9615, mean |diff|=0.0740, max |diff|=0.5171. Internal robustness metric (both sides are LANTERN imports); no halt gate.

![Cross-release crispr/WRN](figures/cross_release_crispr_wrn.png)

## Falsification battery

Run and reported in full even where everything passes; all thresholds were pre-registered.

### Expected top gene

| arm | expected | top by primary ranking | top by q | status |
| --- | --- | --- | --- | --- |
| crispr | WRN | WRN (7486) | IGF1R (3480) | PASS |

### Negative controls (expected NON-selective)

**crispr:**

| gene | status | detail |
| --- | --- | --- |
| BLM | non-selective (expected) | q=0.381, mean_diff=-0.046, hedges_g=-0.215, n=64/729 |
| RECQL | non-selective (expected) | q=0.484, mean_diff=-0.023, hedges_g=-0.191, n=64/729 |
| RECQL4 | UNTESTABLE | present but not tested (insufficient_n); measured in 74/1208 matrix models — 'present' is not 'measured' |
| RECQL5 | non-selective (expected) | q=0.483, mean_diff=+0.024, hedges_g=+0.151, n=64/729 |

### Label permutations (seeded)

**crispr** — 1000 iterations, seed 20260317, family = 17630 tested genes. Observed hits: **49** (significant at q: 552).

| null | mean hits | p95 hits | max hits | empirical p (>= observed) |
| --- | --- | --- | --- | --- |
| naive | 0.01 | 0.0 | 2 | 9.99e-04 |
| lineage-preserving | 0.20 | 1.0 | 5 | 9.99e-04 |

*labels shuffled within OncotreeLineage groups; the difference in null hit counts vs the naive permutation quantifies lineage confounding*

### Cross-check instrument threshold sensitivity (never cohort-defining)

MSIsensor2-class MSIScore (DepMap 26Q1 OmicsGlobalSignatures.csv, IsDefaultEntryForModel == Yes — one row per model, 1,968 default-entry ModelIDs verified at acquisition) (cross-check-only); cohort lines with a score: 793/793.

| cutoff | TP | FP | FN | TN | sensitivity | specificity | accuracy |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | 64 | 1 | 0 | 728 | 1.000 | 0.999 | 0.999 |
| 20 | 63 | 0 | 1 | 729 | 0.984 | 1.000 | 0.999 |
| 30 | 59 | 0 | 5 | 729 | 0.922 | 1.000 | 0.994 |

### Lineage-restricted confirmation (pre-specified family)

**crispr** — lineages: colorectal -> Bowel, endometrial -> Uterus, gastric -> Esophagus/Stomach, ovarian -> Ovary/Fallopian Tube. Restricted cohort: 38 MSI vs 145 MSS. Family: pan-cancer top-10 by the primary ranking UNION ['WRN', 'RPL22L1', 'BLM', 'RECQL', 'RECQL4', 'RECQL5'] (pre-specified).

| gene | n MSI/MSS | tested | mean diff | Hedges' g | p | q (family) |
| --- | --- | --- | --- | --- | --- | --- |
| `ADSL (158)` | 38/145 | yes | -0.295 | -0.454 | 2.23e-02 | 3.22e-02 |
| `BRD2 (6046)` | 38/145 | yes | -0.448 | -1.037 | 1.41e-05 | 3.04e-05 |
| `PELO (53918)` | 38/145 | yes | -0.895 | -1.640 | 3.24e-09 | 2.10e-08 |
| `PRPF39 (55015)` | 38/145 | yes | -0.347 | -1.243 | 1.39e-08 | 6.04e-08 |
| `RNPC3 (55599)` | 38/145 | yes | -0.418 | -1.102 | 4.17e-07 | 1.36e-06 |
| `RPL22L1 (200916)` | 38/145 | yes | -0.454 | -1.631 | 8.46e-07 | 2.20e-06 |
| `SDHC (6391)` | 38/145 | yes | -0.309 | -0.802 | 9.58e-05 | 1.78e-04 |
| `TSC2 (7249)` | 38/145 | yes | -0.235 | -0.492 | 2.55e-03 | 4.15e-03 |
| `WRN (7486)` | 38/145 | yes | -1.253 | -2.611 | 2.39e-09 | 2.10e-08 |
| `YRDC (79693)` | 38/145 | yes | -0.355 | -0.372 | 2.56e-02 | 3.33e-02 |
| `BLM (641)` | 38/145 | yes | -0.016 | -0.070 | 6.84e-01 | 7.41e-01 |
| `RECQL (5965)` | 38/145 | yes | -0.002 | -0.019 | 9.20e-01 | 9.20e-01 |
| `RECQL4 (9401)` | 1/3 | no | +0.544 | n/a | n/a | n/a |
| `RECQL5 (9400)` | 38/145 | yes | +0.032 | +0.202 | 2.26e-01 | 2.67e-01 |

## Confounder table

**Lineage composition — crispr:**

| lineage | n MSI | n MSS |
| --- | --- | --- |
| Lung | 2 | 109 |
| Lymphoid | 11 | 55 |
| Esophagus/Stomach | 4 | 59 |
| CNS/Brain | 0 | 55 |
| Head and Neck | 0 | 52 |
| Ovary/Fallopian Tube | 7 | 40 |
| Bowel | 12 | 33 |
| Breast | 2 | 36 |
| Skin | 1 | 37 |
| Pancreas | 0 | 37 |
| Myeloid | 3 | 30 |
| Uterus | 15 | 13 |
| Peripheral Nervous System | 0 | 27 |
| Bone | 0 | 26 |
| Bladder/Urinary Tract | 1 | 22 |
| Liver | 0 | 23 |
| Kidney | 2 | 19 |
| Cervix | 1 | 9 |
| Pleura | 0 | 10 |
| Soft Tissue | 0 | 10 |
| Thyroid | 0 | 8 |
| Biliary Tract | 0 | 7 |
| Prostate | 3 | 3 |
| Ampulla of Vater | 0 | 2 |
| Testis | 0 | 2 |
| Vulva/Vagina | 0 | 2 |
| Adrenal Gland | 0 | 1 |
| Fibroblast | 0 | 1 |
| Other | 0 | 1 |

**Per-gene arm sizes (tested genes):**

| arm | tested genes | n MSI min/median/max | n MSS min/median/max |
| --- | --- | --- | --- |
| crispr | 17630 | 52/64.0/64 | 625/729.0/729 |

Excluded/missing counts at every join step are in the cohort-construction tables above.

> MSI status correlates with gastrointestinal/endometrial lineage; LANTERN applies no covariate adjustment. Controls are design-based only: the lineage-restricted stage and the lineage-preserving label permutation.

## Comparison to published (per-claim verdicts)

| claim | published | observed | verdict |
| --- | --- | --- | --- |
| Chan's claim tested on 26Q1: WRN is the top MSI-preferential dependency (CRISPR, unpinned cross-check). | Top preferential dependency in MSI vs MSS, Project Achilles CRISPR (Chan et al. 2019 Fig. 1c; published Q = 4.8e-24 is a declared method/data delta, not a target). Tested here on UNPINNED 26Q1 data; the pinned verdict of study 0001 remains the anchor. | gene_column=WRN (7486); rank_by_effect=1; rank_by_q=14; mean_difference=-0.770272; hedges_g=-2.3388; q_value=3.87828e-05; is_hit=1; n_msi=64; n_mss=729 | **REPRODUCED-DIRECTION** |
| RECQL4 negative control, NEWLY TESTABLE on 26Q1 (absent from the pinned 24Q4 matrix). | Chan et al. 2019 (verified statement): none of the other four RecQ helicases were preferentially essential with MSI. RECQL4 was UNTESTABLE in study 0001's CRISPR arm (absent from the 24Q4 matrix); 26Q1 carries 'RECQL4 (9401)', so the fourth RecQ negative control becomes testable. | reason=RECQL4 not tested (insufficient_n); n_msi=3; n_mss=31; full_matrix_coverage=measured in 74/1208 matrix models | **UNTESTABLE** |
| BLM negative control re-checked on 26Q1 under the same criterion. | Chan et al. 2019 (verified statement): none of the other four RecQ helicases were preferentially essential with MSI — re-checked as a family (BLM/RECQL/RECQL5) under the same criterion as RECQL4. | gene_column=BLM (641); is_hit=0; mean_difference=-0.046484; hedges_g=-0.215411; q_value=0.380548; rank_by_effect=None; rank_by_q=4201; n_msi=64; n_mss=729 | **REPRODUCED-DIRECTION** |
| RECQL negative control re-checked on 26Q1 under the same criterion. | Chan et al. 2019 (verified statement): none of the other four RecQ helicases were preferentially essential with MSI — re-checked as a family (BLM/RECQL/RECQL5) under the same criterion as RECQL4. | gene_column=RECQL (5965); is_hit=0; mean_difference=-0.0227794; hedges_g=-0.190775; q_value=0.483932; rank_by_effect=None; rank_by_q=5636; n_msi=64; n_mss=729 | **REPRODUCED-DIRECTION** |
| RECQL5 negative control re-checked on 26Q1 under the same criterion. | Chan et al. 2019 (verified statement): none of the other four RecQ helicases were preferentially essential with MSI — re-checked as a family (BLM/RECQL/RECQL5) under the same criterion as RECQL4. | gene_column=RECQL5 (9400); is_hit=0; mean_difference=0.0242933; hedges_g=0.151331; q_value=0.482758; rank_by_effect=None; rank_by_q=5602; n_msi=64; n_mss=729 | **REPRODUCED-DIRECTION** |
| Stability of the pinned WRN result on 26Q1 (internal control; not a published claim). | No published statement: LANTERN's own pre-registered stability control against the pinned 24Q4 run (WRN mean difference -0.702, primary rank 1; run 2026-08-17-wrn-msi-chan2019-002, commit 74b61db). | gene_column=WRN (7486); mean_difference=-0.770272; reference_mean_difference=-0.702; tolerance_abs=0.351; within_tolerance=1; rank_by_effect=1; rank_by_q=14; hedges_g=-2.3388; q_value=3.87828e-05; is_hit=1; n_msi=64; n_mss=729 | **DIRECTION-HOLDS** (internal control) |
| Per-line WRN concordance across releases, 24Q4 vs 26Q1 (internal robustness metric). | No published statement: internal robustness metric across LANTERN's own imports of two DepMap releases on shared ModelIDs (r and n reported). Expected high but NOT 1.0 — Chronos is re-fit on more lines in 26Q1. No halt gate. | arm=crispr; gene=WRN; reference_release=DepMap Public 24Q4 (pinned anchor of study 0001; run 2026-08-17-wrn-msi-chan2019-002); n=1177; pearson=0.992317; spearman=0.96146; mean_abs_diff=0.0740324; max_abs_diff=0.51708 | **DIRECTION-HOLDS** (internal control) |

Verdict criteria (mechanical, pre-declared in the study config):

- `chan-wrn-top-26q1`: UNTESTABLE if WRN absent/untested; REPRODUCED-DIRECTION if primary rank (effect size among hits) == 1 with negative mean difference; ATTENUATED if direction matches and q < 0.05; else DISCORDANT.
- `recql4-negative-control-26q1`: UNTESTABLE if RECQL4 absent/untested; REPRODUCED-DIRECTION if RECQL4 is NOT a hit under the frozen criteria (q >= 0.05 OR |mean difference| < 0.2); DISCORDANT if it IS a hit. Binary by design — no weak branch.
- `blm-negative-control-26q1`: UNTESTABLE if BLM absent/untested; REPRODUCED-DIRECTION if BLM is NOT a hit under the frozen criteria (q >= 0.05 OR |mean difference| < 0.2); DISCORDANT if it IS a hit. Binary by design — no weak branch.
- `recql-negative-control-26q1`: UNTESTABLE if RECQL absent/untested; REPRODUCED-DIRECTION if RECQL is NOT a hit under the frozen criteria (q >= 0.05 OR |mean difference| < 0.2); DISCORDANT if it IS a hit. Binary by design — no weak branch.
- `recql5-negative-control-26q1`: UNTESTABLE if RECQL5 absent/untested; REPRODUCED-DIRECTION if RECQL5 is NOT a hit under the frozen criteria (q >= 0.05 OR |mean difference| < 0.2); DISCORDANT if it IS a hit. Binary by design — no weak branch.
- `pinned-result-stability`: UNTESTABLE if WRN absent/untested; DIRECTION-HOLDS if the mean difference is within +/-0.5 x |reference| of the reference value -0.702 (i.e. within 0.351 absolute) AND primary rank == 1; DIRECTION-WEAK if primary rank <= 5 with negative mean difference; else DIRECTION-FAILS. Internal-control target (ADR-0012): LANTERN's own pre-registered control, not a published claim, so the outcome vocabulary is DIRECTION-*, never REPRODUCED-*.
- `per-line-wrn-concordance-24q4-26q1`: UNTESTABLE if n < 100 shared lines; DIRECTION-HOLDS if Pearson r >= 0.9; DIRECTION-WEAK if Pearson r >= 0.7; else DIRECTION-FAILS. No halt gate — an internal robustness metric, reported whatever it is. Internal-control target (ADR-0012): LANTERN's own pre-registered control, not a published claim, so the outcome vocabulary is DIRECTION-*, never REPRODUCED-*.

## Limitations

- UNPINNED data (ADR-0008 Track 2): results carry a weaker provenance class than anchored results. A reader cannot re-obtain the 26Q1 bytes from the provenance record alone (signed URLs expire); the server-supplied GCS md5s and RETRIEVAL.txt are the integrity record.
- Single-arm cross-check: the DRIVE RNAi side of Chan's two-screen claim is not re-run (no 26Q1 counterpart exists); study 0001's pinned Arm B result stands.
- Cancer cell lines only: no human tumor validation and no experimental drug-response validation are part of this run.
- Statistic delta: Welch's t-test + BH here vs limma empirical-Bayes moderated t + BH in the paper; exact Q values are not expected to match.
- Data-version delta: 26Q1 Chronos vs the paper's 18Q4 Avana CERES, and vs the pinned anchor's 24Q4 Chronos (Chronos re-fit on more lines).
- The label instrument is the paper's own 2019 supplement: 26Q1 lines screened after 2019 have no CCLE_MSI label and are EXCLUDED-UNLABELED from cohorts (counts reported prominently), shrinking label coverage relative to the matrix.
- The stability tolerance (+/-50% of the pinned mean difference, rank <= 5 weak branch) and the cross-release concordance floors (r >= 0.90 holds, r >= 0.70 weak, min 100 shared lines) are LANTERN-chosen pre-registered values, not published criteria.
- No published effect-size value exists for the claim (Fig-1c axis only), so the rank claim can never earn REPRODUCED-MAGNITUDE and magnitudes are never inferred from figures.

## Negative and untested evidence

- THE PINNED ANCHOR IS NOT SUPERSEDED: whatever this run reports, study 0001's pinned 24Q4 result (run 2026-08-17-wrn-msi-chan2019-002) remains the reproduction of record. A DISCORDANT outcome here would be a scientifically important stability finding to investigate — never a silent replacement of the anchor (ADR-0008).
- The DRIVE arm of Chan's two-screen claim is untested in this study (no 26Q1 counterpart of Project DRIVE exists).
- Fig 1c cohort-count anomaly (published MSS n=412 vs 413 label-bearing rows in the paper's supplement): investigated and reported by study 0001; same instrument here, not re-litigated.
- Microsatellite-deletion correlation layer (published rho = -0.74) and Behan et al. 2019 corroboration remain untested, exactly as in study 0001 (out of pre-registered scope; not open access respectively).
- Drug-sensitivity and human-tumor evidence layers are untested in this study.
- Battery outcome — crispr/BLM: non-selective (expected).
- Battery outcome — crispr/RECQL: non-selective (expected).
- Battery outcome — crispr/RECQL4: UNTESTABLE — present but not tested (insufficient_n); measured in 74/1208 matrix models — 'present' is not 'measured'.
- Battery outcome — crispr/RECQL5: non-selective (expected).

## Reproduction

- Command: `.venv/bin/lantern reproduce studies/wrn-msi-26q1-crosscheck.yaml`
- Run ID: `2026-08-17-wrn-msi-26q1-crosscheck-009`
- Seed: `20260317`
- Study config: `/mnt/projects/project-lantern/lantern/studies/wrn-msi-26q1-crosscheck.yaml` (sha256 `002050cc6efb2bbb4933d8f167eb95f81c4057f42833a56e362df1c3da7bde2a`)
- Frozen resolved configuration: `config.yaml` (immutable, sha256-recorded in `metadata.json`)
- Provenance chain: `provenance.json` (source_dataset -> imported_artifact -> analysis -> result per arm)
- Machine-readable results: `results/reproduction.json` (schema_version 1)
- Software: lantern 0.1.0, matplotlib 3.11.1, numpy 2.5.2, openpyxl 3.1.5, pandas 3.0.5, pyarrow 25.0.1, python 3.12.3, scipy 1.18.0
