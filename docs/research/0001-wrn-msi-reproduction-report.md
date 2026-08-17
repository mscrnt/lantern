<!-- Generated from run 2026-08-17-wrn-msi-chan2019-002 by `lantern reproduce studies/wrn-msi-chan2019.yaml`; the full artifact tree (config, provenance, results parquet/json, figures, logs) lives under runs/2026-08-17-wrn-msi-chan2019-002/ (runs/ is gitignored local history). -->

# Reproduction: WRN is the top preferential dependency in MSI vs MSS cancer cell lines (Chan et al. 2019)

**Run:** `2026-08-17-wrn-msi-chan2019-002` — study `wrn-msi-chan2019`, seed `20190411`.

## Claim under reproduction

> Projects Achilles CRISPR/Cas9 and DRIVE each independently identified WRN, encoding a RecQ DNA helicase, as the top preferential dependency in MSI compared to MSS cell lines (Q values = 4.8x10-24 and 1.5x10-45, respectively, Fig. 1c).

— Chan EM et al. WRN helicase is a synthetic lethal target in microsatellite unstable cancers. Nature 568(7753):551-556, 2019. (Fig. 1c). DOI 10.1038/s41586-019-1102-x, PMID 30971823, PMCID PMC6580861. Verified verbatim at: https://pmc.ncbi.nlm.nih.gov/articles/PMC6580861/

Published cohorts (Fig. 1c): crispr: 32 MSI / 412 MSS; drive: 34 MSI / 327 MSS.

## Declared deltas

| delta class | arm | description |
| --- | --- | --- |
| data_version | crispr | The paper's Achilles arm used DepMap 18Q4 Avana CERES gene-effect scores; this study uses DepMap Public 24Q4 CRISPRGeneEffect (Chronos). Cohort sizes, exact Q values, and per-line scores will differ; the per-line concordance check quantifies this delta. Expect ranking to reproduce, exact Q values NOT to. |
| statistic | both | The paper used limma empirical-Bayes moderated t-statistics with Benjamini-Hochberg correction (verbatim from its methods); this study uses per-gene Welch two-sided t-tests with Benjamini-Hochberg across the full tested family per arm. Expect ranking to reproduce, exact Q values NOT to. |
| statistic | both | The paper's lineage-restricted confirmation used a Wilcoxon rank-sum test (P = 4.2e-13, MSI n=37 vs MSS n=91); this study uses Welch's t-test for the same contrast. |
| statistic | both | The paper tested the full screened gene family; this study applies its pre-registered coverage guardrails (minimum models per arm, maximum missing fraction per arm) before Benjamini-Hochberg, so the BH family differs and LANTERN's FDR values are not comparable in principle to any published FDR value. Per-arm tested-family sizes are reported with the results. |
| scope | crispr | RECQL4 is absent from the pinned 24Q4 CRISPRGeneEffect matrix (verified before the run), so one of the four published RecQ-helicase negative controls is UNTESTABLE in the CRISPR arm. It is reported explicitly, never silently dropped; its presence in the DRIVE arm is checked and reported either way. |
| scope | study | Two evidence layers of the paper are out of the pre-registered scope and reported as untested: the microsatellite-deletion correlation (rho = -0.74; the deletion-burden instrument behind it was not validated or pinned as an analysis input of this study) and the Behan et al. 2019 corroboration (not open access; title/abstract-level mention only, UNVERIFIED-FULLTEXT). |

## Label instrument

- Instrument: Chan et al. 2019 Supplementary Table 1, column CCLE_MSI (substitution: **none** — the original instrument of the paper).
- Upstream validation: Ghandi et al. 2019 CCLE Supplementary Table 7 (CCLE.MSI.call in {inferred-MSI, inferred-MSS, undetermined}) is the upstream same-instrument record; 1330/1330 concordant with Chan CCLE_MSI at retrieval, and carries depMapID for the direct ModelID join.
- Excluded label values (with counts, below): ['indeterminate', 'NA'].
- Cross-check instrument (never cohort-defining): MSIsensor2 MSIScore (DepMap 24Q4 OmicsSignatures.csv).

## Citations

- **chan2019**: Chan EM et al. WRN helicase is a synthetic lethal target in microsatellite unstable cancers. Nature 568(7753):551-556, 2019.. DOI 10.1038/s41586-019-1102-x. PMID 30971823. PMCID PMC6580861. Verified at: https://pmc.ncbi.nlm.nih.gov/articles/PMC6580861/
- **mcfarland2018**: McFarland et al. Improved estimation of cancer dependencies from large-scale RNAi screens using model-based normalization and data integration. Nat Commun 9:4610, 2018.. DOI 10.1038/s41467-018-06916-5. PMID 30389920. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=TITLE%3A%22Improved%20estimation%20of%20cancer%20dependencies%20from%20large-scale%20RNAi%20screens%22&format=json&resultType=lite
- **ghandi2019**: Ghandi et al. Next-generation characterization of the Cancer Cell Line Encyclopedia. Nature 569:503-508, 2019.. PMCID PMC6697103. Verified at: https://pmc.ncbi.nlm.nih.gov/articles/PMC6697103/
- **depmap-24q4**: DepMap Public 24Q4 release, Figshare article 27993248 (CC BY 4.0).. DOI 10.25452/figshare.plus.27993248.v1. Verified at: https://doi.org/10.25452/figshare.plus.27993248.v1
- **demeter2-v6**: DEMETER2 data (v6), Figshare article 6025238 (CC BY 4.0). The pinned DRIVE files are byte-identical (same Figshare file ids and md5s) to the v4 archive cited by Chan et al. 2019 (DOI 10.6084/m9.figshare.6025238.v4).. DOI 10.6084/m9.figshare.6025238.v6. Verified at: https://doi.org/10.6084/m9.figshare.6025238.v6
- **behan2019**: Behan et al. Prioritization of cancer therapeutic targets using CRISPR-Cas9 screens. Nature, 2019.. DOI 10.1038/s41586-019-1103-9. PMID 30971826. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A30971826&format=json&resultType=core&pageSize=1 — *UNVERIFIED-FULLTEXT: not open access; only the title/abstract-level record was verifiable.*

## Cohort construction

Label instrument accounting (all counts, exclusions never hidden):

| step | detail | counts |
| --- | --- | --- |
| label-instrument-rows | rows in Chan et al. 2019 Supplementary Table 1, column CCLE_MSI | total=1415, MSS=1218, MSI=99, NA=85, indeterminate=13 |
| label-exclusions | rows excluded because CCLE_MSI is in ['indeterminate', 'NA'] (excluded with counts, never hidden) | indeterminate=13, NA=85, total_excluded=98 |
| labeled-lines | lines labeled MSI or MSS | n_msi=99, n_mss=1218 |

**Arm A - CRISPR (Project Achilles, DepMap Public 24Q4 Chronos):**

| step | detail | counts |
| --- | --- | --- |
| modelid-join | primary join Ghandi depMapID -> ModelID, validated against CCLE_ID -> Model.CCLEName -> ModelID; CCLEName join used as fallback for lines absent from Ghandi; resolved ModelIDs validated against Model.csv ModelID (ids absent from the pinned release excluded as stale, never folded into unscreened-line exclusions) | agree_both_paths=1301, ghandi_only=15, ccle_name_fallback=0, conflicts_excluded=1, unmapped_excluded=0, stale_model_id_excluded=8, duplicate_model_ids_excluded=0, mapped=1308 |
| modelid-join-conflicts | lines whose two join paths disagree (excluded): ['NCIH748_LUNG'] | n=1 |
| modelid-join-stale | lines whose resolved ModelID is absent from the pinned Model.csv release (excluded as stale ids): ['ACCS_URINARY_TRACT', 'KOSC2_UPPER_AERODIGESTIVE_TRACT', 'KP1NL_PANCREAS', 'NCIH513_PLEURA', 'PL18_PANCREAS', 'RH1_SOFT_TISSUE', 'SCC90_UPPER_AERODIGESTIVE_TRACT', 'SF8657_SKIN'] | n=8 |
| crispr-matrix-intersection | labeled, mapped lines present in the crispr score matrix | candidates=1308, no_screen_excluded_msi=36, no_screen_excluded_mss=482, n_msi=63, n_mss=727 |

Final crispr cohort: **63 MSI vs 727 MSS** (published Fig. 1c cohort: 32 MSI / 412 MSS — differences are the declared data-version delta: DepMap 24Q4 carries more screened, labeled lines (63/727 here) than the paper's 18Q4 screen set (32/412)).

**Arm B - RNAi (Project DRIVE, DEMETER2 v6 D2 scores):**

| step | detail | counts |
| --- | --- | --- |
| drive-matrix-intersection | labeled, mapped lines present in the drive score matrix | candidates=1317, no_screen_excluded_msi=61, no_screen_excluded_mss=881, n_msi=38, n_mss=337 |

Final drive cohort: **38 MSI vs 337 MSS** (published Fig. 1c cohort: 34 MSI / 327 MSS — differences reflect matrix-level vs per-gene counts, not a data delta (Arm B has none): 38/337 counts labeled lines present anywhere in the DRIVE matrix, while Fig. 1c's 34/327 is the per-gene WRN cohort after per-line missingness, which this run matches exactly (WRN n=34/327; see per-arm results)).

## Per-arm results

### Arm A - CRISPR (Project Achilles, DepMap Public 24Q4 Chronos)

Cohort: **63 MSI vs 727 MSS** lines. Genes in matrix: 17916; tested under the frozen guardrails: 17630; excluded: 286 (per-gene exclusion reasons in `results/arm_crispr_scan.parquet`). Hits (q < threshold AND |mean diff| >= floor): **33**.

Top genes by the PRIMARY ranking (mean difference ascending among hits; pre-registered):

| rank | gene | n MSI/MSS | mean diff | 95% CI | Cohen's d | Hedges' g | p | q | hit |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `WRN (7486)` | 63/727 | -0.702 | [-0.923, -0.480] | -2.391 | -2.389 | 3.00e-08 | 3.77e-05 | yes |
| 2 | `PELO (53918)` | 63/727 | -0.472 | [-0.629, -0.316] | -1.058 | -1.057 | 8.14e-08 | 6.16e-05 | yes |
| 3 | `YRDC (79693)` | 63/727 | -0.367 | [-0.548, -0.186] | -0.441 | -0.440 | 1.24e-04 | 1.01e-02 | yes |
| 4 | `ADSL (158)` | 63/727 | -0.343 | [-0.495, -0.191] | -0.605 | -0.604 | 2.59e-05 | 3.68e-03 | yes |
| 5 | `RPL22L1 (200916)` | 63/727 | -0.327 | [-0.434, -0.220] | -1.502 | -1.500 | 6.35e-08 | 5.73e-05 | yes |
| 6 | `RNPC3 (55599)` | 63/727 | -0.310 | [-0.400, -0.219] | -0.926 | -0.925 | 2.31e-09 | 4.52e-06 | yes |
| 7 | `SDHC (6391)` | 63/727 | -0.258 | [-0.345, -0.172] | -0.745 | -0.745 | 8.39e-08 | 6.16e-05 | yes |
| 8 | `ESPL1 (9700)` | 63/727 | -0.257 | [-0.393, -0.120] | -0.574 | -0.574 | 3.53e-04 | 2.01e-02 | yes |
| 9 | `PRPF39 (55015)` | 63/727 | -0.255 | [-0.324, -0.186] | -1.076 | -1.075 | 2.67e-10 | 9.41e-07 | yes |
| 10 | `BRD2 (6046)` | 63/727 | -0.243 | [-0.349, -0.137] | -0.719 | -0.718 | 2.01e-05 | 3.09e-03 | yes |

Top genes by q (the paper ranked by Q value; reported for comparability):

| rank | gene | n MSI/MSS | mean diff | 95% CI | Cohen's d | Hedges' g | p | q | hit |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `IGF1R (3480)` | 63/727 | +0.205 | [+0.155, +0.256] | +0.689 | +0.689 | 1.42e-12 | 2.50e-08 | yes |
| 2 | `VPS4A (27183)` | 63/727 | +0.158 | [+0.115, +0.201] | +0.512 | +0.512 | 4.78e-11 | 4.21e-07 | no |
| 3 | `LAIR2 (3904)` | 63/727 | +0.103 | [+0.076, +0.130] | +0.942 | +0.941 | 8.29e-11 | 4.87e-07 | no |
| 4 | `GYPA (2993)` | 63/727 | +0.118 | [+0.087, +0.150] | +1.168 | +1.167 | 1.94e-10 | 8.55e-07 | no |
| 5 | `PRPF39 (55015)` | 63/727 | -0.255 | [-0.324, -0.186] | -1.076 | -1.075 | 2.67e-10 | 9.41e-07 | yes |
| 6 | `FURIN (5045)` | 63/727 | +0.179 | [+0.126, +0.231] | +0.541 | +0.540 | 8.44e-10 | 2.48e-06 | no |
| 7 | `HCAR3 (8843)` | 63/727 | +0.095 | [+0.068, +0.122] | +0.839 | +0.838 | 1.10e-09 | 2.76e-06 | no |
| 8 | `VPS4B (9525)` | 63/727 | +0.133 | [+0.092, +0.174] | +0.423 | +0.422 | 1.53e-09 | 3.37e-06 | no |
| 9 | `RNPC3 (55599)` | 63/727 | -0.310 | [-0.400, -0.219] | -0.926 | -0.925 | 2.31e-09 | 4.52e-06 | yes |
| 10 | `CHMP7 (91782)` | 63/727 | +0.218 | [+0.152, +0.284] | +0.622 | +0.621 | 4.01e-09 | 7.07e-06 | yes |

Focus genes (claim gene, verified second hit, negative controls):

| gene | status | rank (primary) | rank (q) | n MSI/MSS | mean diff | Hedges' g | q |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `WRN (7486)` | hit | 1 | 14 | 63/727 | -0.702 | -2.389 | 3.77e-05 |
| `RPL22L1 (200916)` | hit | 5 | 19 | 63/727 | -0.327 | -1.500 | 5.73e-05 |
| `BLM (641)` | tested, not a hit | n/a | 4809 | 63/727 | -0.037 | -0.206 | 4.18e-01 |
| `RECQL (5965)` | tested, not a hit | n/a | 3486 | 63/727 | -0.028 | -0.268 | 3.04e-01 |
| `RECQL5 (9400)` | tested, not a hit | n/a | 3197 | 63/727 | +0.029 | +0.219 | 2.81e-01 |
| RECQL4 | ABSENT from the crispr matrix (UNTESTABLE) | n/a | n/a | n/a | n/a | n/a | n/a |

![Volcano (crispr)](figures/volcano_crispr.png)

![WRN by cohort (crispr)](figures/wrn_by_cohort_crispr.png)

Full per-gene table (EVERY gene, including untested ones with their exclusion reasons): `results/arm_crispr_scan.parquet`.

### Arm B - RNAi (Project DRIVE, DEMETER2 v6 D2 scores)

Cohort: **38 MSI vs 337 MSS** lines. Genes in matrix: 7975; tested under the frozen guardrails: 7973; excluded: 2 (per-gene exclusion reasons in `results/arm_drive_scan.parquet`). Hits (q < threshold AND |mean diff| >= floor): **44**.

Top genes by the PRIMARY ranking (mean difference ascending among hits; pre-registered):

| rank | gene | n MSI/MSS | mean diff | 95% CI | Cohen's d | Hedges' g | p | q | hit |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `WRN (7486)` | 34/327 | -0.905 | [-1.201, -0.609] | -3.094 | -3.088 | 4.94e-07 | 7.87e-04 | yes |
| 2 | `CTNNB1 (1499)` | 38/337 | -0.739 | [-1.128, -0.349] | -1.194 | -1.192 | 4.49e-04 | 3.10e-02 | yes |
| 3 | `RPL22L1 (200916)` | 37/327 | -0.721 | [-0.965, -0.477] | -2.157 | -2.153 | 6.60e-07 | 8.76e-04 | yes |
| 4 | `DHX9 (1660)` | 37/327 | -0.550 | [-0.742, -0.357] | -1.249 | -1.246 | 9.86e-07 | 8.97e-04 | yes |
| 5 | `DDX27 (55661)` | 37/327 | -0.485 | [-0.634, -0.337] | -1.459 | -1.456 | 6.54e-08 | 5.22e-04 | yes |
| 6 | `UBA2 (10054)` | 37/327 | -0.441 | [-0.588, -0.293] | -1.313 | -1.311 | 3.88e-07 | 7.87e-04 | yes |
| 7 | `SF3B4 (10262)` | 35/326 | -0.384 | [-0.563, -0.205] | -1.046 | -1.044 | 1.01e-04 | 1.49e-02 | yes |
| 8 | `RNPC3 (55599)` | 35/326 | -0.361 | [-0.477, -0.244] | -1.423 | -1.420 | 2.33e-07 | 7.87e-04 | yes |
| 9 | `MDM4 (4194)` | 38/337 | -0.358 | [-0.545, -0.171] | -1.018 | -1.016 | 3.93e-04 | 3.07e-02 | yes |
| 10 | `PABPC3 (5042)` | 35/326 | -0.288 | [-0.440, -0.136] | -0.680 | -0.679 | 4.27e-04 | 3.08e-02 | yes |

Top genes by q (the paper ranked by Q value; reported for comparability):

| rank | gene | n MSI/MSS | mean diff | 95% CI | Cohen's d | Hedges' g | p | q | hit |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `DDX27 (55661)` | 37/327 | -0.485 | [-0.634, -0.337] | -1.459 | -1.456 | 6.54e-08 | 5.22e-04 | yes |
| 2 | `RNPC3 (55599)` | 35/326 | -0.361 | [-0.477, -0.244] | -1.423 | -1.420 | 2.33e-07 | 7.87e-04 | yes |
| 3 | `UBA2 (10054)` | 37/327 | -0.441 | [-0.588, -0.293] | -1.313 | -1.311 | 3.88e-07 | 7.87e-04 | yes |
| 4 | `CCNA2 (890)` | 34/327 | +0.234 | [+0.152, +0.315] | +0.697 | +0.696 | 4.49e-07 | 7.87e-04 | yes |
| 5 | `WRN (7486)` | 34/327 | -0.905 | [-1.201, -0.609] | -3.094 | -3.088 | 4.94e-07 | 7.87e-04 | yes |
| 6 | `RPL22L1 (200916)` | 37/327 | -0.721 | [-0.965, -0.477] | -2.157 | -2.153 | 6.60e-07 | 8.76e-04 | yes |
| 7 | `TTC37 (9652)` | 34/327 | -0.166 | [-0.224, -0.109] | -1.243 | -1.241 | 9.39e-07 | 8.97e-04 | no |
| 8 | `DHX9 (1660)` | 37/327 | -0.550 | [-0.742, -0.357] | -1.249 | -1.246 | 9.86e-07 | 8.97e-04 | yes |
| 9 | `UBC (7316)` | 38/334 | +0.587 | [+0.371, +0.802] | +0.657 | +0.656 | 1.01e-06 | 8.97e-04 | yes |
| 10 | `VPS28 (51160)` | 37/327 | +0.228 | [+0.141, +0.315] | +0.506 | +0.505 | 1.17e-06 | 9.35e-04 | yes |

Focus genes (claim gene, verified second hit, negative controls):

| gene | status | rank (primary) | rank (q) | n MSI/MSS | mean diff | Hedges' g | q |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `WRN (7486)` | hit | 1 | 5 | 34/327 | -0.905 | -3.088 | 7.87e-04 |
| `RPL22L1 (200916)` | hit | 3 | 6 | 37/327 | -0.721 | -2.153 | 8.76e-04 |
| `BLM (641)` | tested, not a hit | n/a | 7195 | 34/327 | +0.006 | +0.024 | 9.47e-01 |
| `RECQL (5965)` | tested, not a hit | n/a | 2253 | 38/337 | -0.061 | -0.303 | 3.71e-01 |
| `RECQL5 (9400)` | tested, not a hit | n/a | 5508 | 35/326 | +0.021 | +0.108 | 7.72e-01 |
| `RECQL4 (9401)` | tested, not a hit | n/a | 1201 | 35/326 | -0.050 | -0.388 | 2.14e-01 |

![Volcano (drive)](figures/volcano_drive.png)

![WRN by cohort (drive)](figures/wrn_by_cohort_drive.png)

Full per-gene table (EVERY gene, including untested ones with their exclusion reasons): `results/arm_drive_scan.parquet`.

## Per-line concordance

- **drive / WRN** vs `DRIVE_WRN_D2`: n=383, Pearson r=1.0000, Spearman rho=1.0000, mean |diff|=0.0000, max |diff|=0.0000. Same-data-version validation: the run HALTS below Pearson 0.99.

![Concordance drive/WRN](figures/concordance_drive_wrn.png)

- **crispr / WRN** vs `CRISPR_WRN_CERES`: n=511, Pearson r=0.8351, Spearman rho=0.8248, mean |diff|=0.0991, max |diff|=1.8926. Quantifies the declared data-version delta; no halt threshold.

![Concordance crispr/WRN](figures/concordance_crispr_wrn.png)

## Falsification battery

Run and reported in full even where everything passes; all thresholds were pre-registered.

### Expected top gene

| arm | expected | top by primary ranking | top by q | status |
| --- | --- | --- | --- | --- |
| crispr | WRN | WRN (7486) | IGF1R (3480) | PASS |
| drive | WRN | WRN (7486) | DDX27 (55661) | PASS |

### Negative controls (expected NON-selective)

**crispr:**

| gene | status | detail |
| --- | --- | --- |
| BLM | non-selective (expected) | q=0.418, mean_diff=-0.037, hedges_g=-0.206, n=63/727 |
| RECQL | non-selective (expected) | q=0.304, mean_diff=-0.028, hedges_g=-0.268, n=63/727 |
| RECQL4 | UNTESTABLE | absent from the crispr matrix |
| RECQL5 | non-selective (expected) | q=0.281, mean_diff=+0.029, hedges_g=+0.219, n=63/727 |

**drive:**

| gene | status | detail |
| --- | --- | --- |
| BLM | non-selective (expected) | q=0.947, mean_diff=+0.006, hedges_g=+0.024, n=34/327 |
| RECQL | non-selective (expected) | q=0.371, mean_diff=-0.061, hedges_g=-0.303, n=38/337 |
| RECQL4 | non-selective (expected) | q=0.214, mean_diff=-0.050, hedges_g=-0.388, n=35/326 |
| RECQL5 | non-selective (expected) | q=0.772, mean_diff=+0.021, hedges_g=+0.108, n=35/326 |

### Label permutations (seeded)

**crispr** — 1000 iterations, seed 20190411, family = 17630 tested genes. Observed hits: **33** (significant at q: 618).

| null | mean hits | p95 hits | max hits | empirical p (>= observed) |
| --- | --- | --- | --- | --- |
| naive | 0.01 | 0.0 | 1 | 9.99e-04 |
| lineage-preserving | 0.10 | 1.0 | 3 | 9.99e-04 |

*labels shuffled within OncotreeLineage groups; the difference in null hit counts vs the naive permutation quantifies lineage confounding*

**drive** — 1000 iterations, seed 20190411, family = 7973 tested genes. Observed hits: **44** (significant at q: 226).

| null | mean hits | p95 hits | max hits | empirical p (>= observed) |
| --- | --- | --- | --- | --- |
| naive | 0.02 | 0.0 | 2 | 9.99e-04 |
| lineage-preserving | 0.23 | 1.0 | 7 | 9.99e-04 |

*labels shuffled within OncotreeLineage groups; the difference in null hit counts vs the naive permutation quantifies lineage confounding*

### Cross-check instrument threshold sensitivity (never cohort-defining)

MSIsensor2 MSIScore (DepMap 24Q4 OmicsSignatures.csv) (cross-check-only); cohort lines with a score: 790/790.

| cutoff | TP | FP | FN | TN | sensitivity | specificity | accuracy |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | 63 | 1 | 0 | 726 | 1.000 | 0.999 | 0.999 |
| 20 | 62 | 0 | 1 | 727 | 0.984 | 1.000 | 0.999 |
| 30 | 58 | 0 | 5 | 727 | 0.921 | 1.000 | 0.994 |

### Lineage-restricted confirmation (pre-specified family)

**crispr** — lineages: colorectal -> Bowel, endometrial -> Uterus, gastric -> Esophagus/Stomach, ovarian -> Ovary/Fallopian Tube. Restricted cohort: 38 MSI vs 145 MSS. Family: pan-cancer top-10 by the primary ranking UNION ['WRN', 'RPL22L1', 'BLM', 'RECQL', 'RECQL5'] (pre-specified).

| gene | n MSI/MSS | tested | mean diff | Hedges' g | p | q (family) |
| --- | --- | --- | --- | --- | --- | --- |
| `ADSL (158)` | 38/145 | yes | -0.266 | -0.474 | 1.53e-02 | 2.21e-02 |
| `BRD2 (6046)` | 38/145 | yes | -0.400 | -1.070 | 7.40e-06 | 1.60e-05 |
| `ESPL1 (9700)` | 38/145 | yes | -0.283 | -0.629 | 3.34e-03 | 5.42e-03 |
| `PELO (53918)` | 38/145 | yes | -0.741 | -1.636 | 3.01e-09 | 1.30e-08 |
| `PRPF39 (55015)` | 38/145 | yes | -0.323 | -1.304 | 2.43e-09 | 1.30e-08 |
| `RNPC3 (55599)` | 38/145 | yes | -0.369 | -1.146 | 3.95e-08 | 1.28e-07 |
| `RPL22L1 (200916)` | 38/145 | yes | -0.428 | -1.720 | 4.68e-07 | 1.22e-06 |
| `SDHC (6391)` | 38/145 | yes | -0.269 | -0.842 | 3.35e-05 | 6.22e-05 |
| `WRN (7486)` | 38/145 | yes | -1.131 | -2.639 | 1.88e-09 | 1.30e-08 |
| `YRDC (79693)` | 38/145 | yes | -0.302 | -0.372 | 2.50e-02 | 3.26e-02 |
| `BLM (641)` | 38/145 | yes | -0.011 | -0.058 | 7.29e-01 | 7.29e-01 |
| `RECQL (5965)` | 38/145 | yes | -0.011 | -0.099 | 6.17e-01 | 6.68e-01 |
| `RECQL5 (9400)` | 38/145 | yes | +0.035 | +0.260 | 1.26e-01 | 1.49e-01 |

**drive** — lineages: colorectal -> Bowel, endometrial -> Uterus, gastric -> Esophagus/Stomach, ovarian -> Ovary/Fallopian Tube. Restricted cohort: 30 MSI vs 66 MSS. Family: pan-cancer top-10 by the primary ranking UNION ['WRN', 'RPL22L1', 'BLM', 'RECQL', 'RECQL5'] (pre-specified).

| gene | n MSI/MSS | tested | mean diff | Hedges' g | p | q (family) |
| --- | --- | --- | --- | --- | --- | --- |
| `UBA2 (10054)` | 29/61 | yes | -0.532 | -1.534 | 4.79e-08 | 3.11e-07 |
| `SF3B4 (10262)` | 27/65 | yes | -0.455 | -1.127 | 1.54e-04 | 2.51e-04 |
| `CTNNB1 (1499)` | 30/66 | yes | -0.628 | -0.647 | 1.34e-02 | 1.74e-02 |
| `DHX9 (1660)` | 29/61 | yes | -0.677 | -1.562 | 3.31e-07 | 1.07e-06 |
| `RPL22L1 (200916)` | 29/61 | yes | -0.748 | -1.701 | 6.29e-06 | 1.36e-05 |
| `MDM4 (4194)` | 30/66 | yes | -0.463 | -1.314 | 1.31e-04 | 2.44e-04 |
| `PABPC3 (5042)` | 27/65 | yes | -0.296 | -0.719 | 3.38e-03 | 4.88e-03 |
| `RNPC3 (55599)` | 27/65 | yes | -0.416 | -1.482 | 2.38e-06 | 6.20e-06 |
| `DDX27 (55661)` | 29/61 | yes | -0.636 | -1.926 | 3.81e-09 | 4.95e-08 |
| `WRN (7486)` | 27/61 | yes | -1.111 | -2.419 | 1.30e-07 | 5.63e-07 |
| `BLM (641)` | 27/61 | yes | +0.080 | +0.384 | 7.20e-02 | 8.50e-02 |
| `RECQL (5965)` | 30/66 | yes | -0.052 | -0.344 | 1.83e-01 | 1.98e-01 |
| `RECQL5 (9400)` | 27/65 | yes | -0.008 | -0.046 | 8.48e-01 | 8.48e-01 |

### Cohort-count consistency checks (published vs label instrument)

| check | column | published MSI/MSS | observed MSI/MSS | match |
| --- | --- | --- | --- | --- |
| fig1c-achilles-cohort-counts | `CRISPR_WRN_CERES` | 32/412 | 32/413 | NO |
| fig1c-drive-cohort-counts | `DRIVE_WRN_D2` | 34/327 | 34/327 | yes |

- *fig1c-achilles-cohort-counts*: Known upstream anomaly to investigate and report: Chan Supp Table 1 rows with non-NA CRISPR_WRN_CERES give MSS n=413 vs Fig 1c's 412 (MSI 32 matches). The outcome goes in Negative/untested evidence.
- *fig1c-drive-cohort-counts*: Expected to match Fig 1c exactly (34/327): same instrument and same pinned data version.

## Confounder table

**Lineage composition — crispr:**

| lineage | n MSI | n MSS |
| --- | --- | --- |
| Lung | 2 | 109 |
| Lymphoid | 10 | 54 |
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
| Liver | 0 | 22 |
| Kidney | 2 | 18 |
| Soft Tissue | 0 | 11 |
| Cervix | 1 | 9 |
| Pleura | 0 | 10 |
| Thyroid | 0 | 8 |
| Biliary Tract | 0 | 7 |
| Prostate | 3 | 3 |
| Ampulla of Vater | 0 | 2 |
| Testis | 0 | 2 |
| Vulva/Vagina | 0 | 2 |
| Adrenal Gland | 0 | 1 |
| Fibroblast | 0 | 1 |
| Other | 0 | 1 |

**Lineage composition — drive:**

| lineage | n MSI | n MSS |
| --- | --- | --- |
| Lung | 1 | 61 |
| Bowel | 16 | 23 |
| Skin | 1 | 34 |
| Esophagus/Stomach | 4 | 25 |
| Breast | 1 | 22 |
| Pancreas | 0 | 23 |
| CNS/Brain | 0 | 20 |
| Kidney | 1 | 17 |
| Liver | 0 | 15 |
| Ovary/Fallopian Tube | 1 | 14 |
| Lymphoid | 2 | 11 |
| Uterus | 9 | 4 |
| Head and Neck | 0 | 12 |
| Bladder/Urinary Tract | 0 | 11 |
| Myeloid | 0 | 10 |
| Peripheral Nervous System | 0 | 9 |
| Bone | 0 | 8 |
| Soft Tissue | 0 | 6 |
| Pleura | 0 | 5 |
| Thyroid | 0 | 4 |
| Prostate | 2 | 0 |
| Biliary Tract | 0 | 1 |
| Cervix | 0 | 1 |
| Fibroblast | 0 | 1 |

**Per-gene arm sizes (tested genes):**

| arm | tested genes | n MSI min/median/max | n MSS min/median/max |
| --- | --- | --- | --- |
| crispr | 17630 | 51/63.0/63 | 623/727.0/727 |
| drive | 7973 | 33/35.0/38 | 312/327.0/337 |

Excluded/missing counts at every join step are in the cohort-construction tables above.

> MSI status correlates with gastrointestinal/endometrial lineage; LANTERN applies no covariate adjustment. Controls are design-based only: the lineage-restricted stage and the lineage-preserving label permutation.

## Comparison to published (per-claim verdicts)

| claim | published | observed | verdict |
| --- | --- | --- | --- |
| WRN is the top MSI-preferential dependency in the CRISPR arm. | Top preferential dependency in MSI vs MSS, Project Achilles CRISPR (Chan et al. 2019 Fig. 1c; published Q = 4.8e-24 is a declared method/data delta, not a target). | gene_column=WRN (7486); rank_by_effect=1; rank_by_q=14; mean_difference=-0.701502; hedges_g=-2.38873; q_value=3.77191e-05; is_hit=1; n_msi=63; n_mss=727 | **REPRODUCED-DIRECTION** |
| WRN is the top MSI-preferential dependency in the DRIVE arm. | Top preferential dependency in MSI vs MSS, Project DRIVE RNAi (Chan et al. 2019 Fig. 1c; published Q = 1.5e-45 is a declared method delta, not a target). | gene_column=WRN (7486); rank_by_effect=1; rank_by_q=5; mean_difference=-0.90534; hedges_g=-3.0877; q_value=0.000787325; is_hit=1; n_msi=34; n_mss=327 | **REPRODUCED-DIRECTION** |
| RPL22L1 is the second most significant MSI-preferential dependency (CRISPR arm). | Second most significant preferential dependency in the CRISPR arm (Chan et al. 2019, verified claim). | gene_column=RPL22L1 (200916); rank_by_effect=5; rank_by_q=19; mean_difference=-0.32736; hedges_g=-1.50016; q_value=5.72842e-05; is_hit=1; n_msi=63; n_mss=727 | **ATTENUATED** |
| Our per-line DRIVE WRN scores match the per-line values published in Chan Supp Table 1. | Per-line DRIVE_WRN_D2 scores in Chan et al. 2019 Supplementary Table 1 (same pinned DEMETER2 data version, so a quantitative per-line match is testable). | arm=drive; gene=WRN; chan_column=DRIVE_WRN_D2; n=383; pearson=1; spearman=1; mean_abs_diff=9.89874e-10; max_abs_diff=1.55284e-07 | **REPRODUCED-MAGNITUDE** |
| WRN MSI-preferential dependency holds within MSI-predominant lineages (CRISPR arm). | Within colorectal + endometrial + gastric + ovarian lines, Chan et al. 2019 report MSI n=37 vs MSS n=91, P = 4.2e-13 (Wilcoxon rank-sum; we use Welch's t — declared delta). | gene_column=WRN (7486); n_msi=38; n_mss=145; mean_difference=-1.13096; hedges_g=-2.63866; p_value=1.87987e-09; q_value_family=1.30336e-08 | **REPRODUCED-DIRECTION** |
| WRN MSI-preferential dependency holds within MSI-predominant lineages (DRIVE arm). | Same lineage-restricted contrast in the DRIVE arm; the paper's lineage-restricted P value is not arm-resolved, so only direction and family-BH significance are targeted. | gene_column=WRN (7486); n_msi=27; n_mss=61; mean_difference=-1.11126; hedges_g=-2.41885; p_value=1.29822e-07; q_value_family=5.62562e-07 | **REPRODUCED-DIRECTION** |
| Correlation between WRN dependency and microsatellite deletion burden. | Published rho = -0.74 (Chan et al. 2019). | reason=Out of the pre-registered study scope: no verdict criteria were declared for this claim before analysis, and the microsatellite-deletion-burden instrument behind the published rho was not validated or pinned as an analysis input. Reported as an untested evidence layer. | **UNTESTABLE** |
| Independent corroboration of the WRN/MSI dependency by Behan et al. 2019. | Behan et al. 2019 (Nature, DOI 10.1038/s41586-019-1103-9) is cited as corroborating; only a title/abstract-level mention was verifiable. | reason=Not open access: full text, figures, and supplements unavailable (UNVERIFIED-FULLTEXT). No quantitative claim available to test against pinned data. | **UNTESTABLE** |

Verdict criteria (mechanical, pre-declared in the study config):

- `wrn-top-crispr`: UNTESTABLE if WRN absent/untested; REPRODUCED-DIRECTION if primary rank (effect size among hits) == 1 with negative mean difference; ATTENUATED if direction matches and q < 0.05; else DISCORDANT.
- `wrn-top-drive`: UNTESTABLE if WRN absent/untested; REPRODUCED-DIRECTION if primary rank (effect size among hits) == 1 with negative mean difference; ATTENUATED if direction matches and q < 0.05; else DISCORDANT.
- `rpl22l1-second-crispr`: UNTESTABLE if RPL22L1 absent/untested; REPRODUCED-DIRECTION if rank by q == 2 with negative mean difference; ATTENUATED if direction matches and q < 0.05; else DISCORDANT.
- `drive-per-line-concordance`: UNTESTABLE if n < 100; REPRODUCED-MAGNITUDE if pearson >= 0.99 and mean |diff| <= 0.05; ATTENUATED if only the pearson criterion holds; else DISCORDANT.
- `wrn-restricted-crispr`: UNTESTABLE if WRN untested in the restricted cohort; REPRODUCED-DIRECTION if the negative direction holds with family-BH q < 0.05; ATTENUATED if only the direction holds; else DISCORDANT.
- `wrn-restricted-drive`: UNTESTABLE if WRN untested in the restricted cohort; REPRODUCED-DIRECTION if the negative direction holds with family-BH q < 0.05; ATTENUATED if only the direction holds; else DISCORDANT.
- `ms-deletion-correlation`: Pre-declared untestable with the pinned data (say why).
- `behan2019-corroboration`: Pre-declared untestable with the pinned data (say why).

## Limitations

- Cancer cell lines only: no human tumor validation and no experimental drug-response validation are part of this run.
- Statistic delta: Welch's t-test + BH here vs limma empirical-Bayes moderated t + BH in the paper; exact Q values are not expected to match.
- Data-version delta in the CRISPR arm: DepMap 24Q4 Chronos vs the paper's 18Q4 Avana CERES (different cell-line set, screen processing, and scoring algorithm).
- MSI status correlates strongly with gastrointestinal/endometrial lineage and LANTERN has no covariate adjustment; only design-based controls are used (lineage-restricted stage and lineage-preserving permutation).
- The label instrument is the paper's own 2019 supplement: cell lines screened after 2019 have no CCLE_MSI label and are excluded from cohorts, which shrinks the usable 24Q4 cohort.
- No published effect-size value exists for the claim (Fig-1c axis only), so the rank claims can never earn REPRODUCED-MAGNITUDE and magnitudes are never inferred from figures.

## Negative and untested evidence

- RECQL4 negative control is UNTESTABLE in the CRISPR arm: the gene is absent from the pinned 24Q4 CRISPRGeneEffect matrix (verified before the run; the battery reports its presence in the DRIVE arm either way).
- Microsatellite-deletion correlation layer (published rho = -0.74) untested: out of the pre-registered scope; the deletion-burden instrument was not validated or pinned as an analysis input of this study.
- Behan et al. 2019 corroboration untested: not open access; title/abstract-level mention only (UNVERIFIED-FULLTEXT).
- Fig 1c cohort-count anomaly (published MSS n=412 vs 413 label-bearing rows with CRISPR scores in the paper's own supplement): the anomaly check in this run reports the observed counts; the identity of the one discrepant line is not determinable from the pinned data.
- Drug-sensitivity and human-tumor evidence layers are untested in this study.
- Anomaly check fig1c-achilles-cohort-counts: observed 32/413 (MSI/MSS) vs published 32/412 — NO MATCH.
- Anomaly check fig1c-drive-cohort-counts: observed 34/327 (MSI/MSS) vs published 34/327 — MATCH.
- Battery outcome — crispr/BLM: non-selective (expected).
- Battery outcome — crispr/RECQL: non-selective (expected).
- Battery outcome — crispr/RECQL4: UNTESTABLE.
- Battery outcome — crispr/RECQL5: non-selective (expected).
- Battery outcome — drive/BLM: non-selective (expected).
- Battery outcome — drive/RECQL: non-selective (expected).
- Battery outcome — drive/RECQL4: non-selective (expected).
- Battery outcome — drive/RECQL5: non-selective (expected).

## Reproduction

- Command: `lantern reproduce /mnt/projects/project-lantern/lantern/studies/wrn-msi-chan2019.yaml --seed 20190411`
- Run ID: `2026-08-17-wrn-msi-chan2019-002`
- Seed: `20190411`
- Study config: `/mnt/projects/project-lantern/lantern/studies/wrn-msi-chan2019.yaml` (sha256 `9e2cc41439ff479f09993aa3850aac447ce2411abb1cab7108c34645eb0afa92`)
- Frozen resolved configuration: `config.yaml` (immutable, sha256-recorded in `metadata.json`)
- Provenance chain: `provenance.json` (source_dataset -> imported_artifact -> analysis -> result per arm)
- Machine-readable results: `results/reproduction.json` (schema_version 1)
- Software: lantern 0.1.0, matplotlib 3.11.1, numpy 2.5.2, openpyxl 3.1.5, pandas 3.0.5, pyarrow 25.0.1, python 3.12.3, scipy 1.18.0
