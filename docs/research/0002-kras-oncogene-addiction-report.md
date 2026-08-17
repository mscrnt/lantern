<!-- Generated from run 2026-08-17-kras-oncogene-addiction-meyers2017-005 by `lantern reproduce studies/kras-oncogene-addiction-meyers2017.yaml`; the full artifact tree (config, provenance, results parquet/json, figures, logs) lives under runs/2026-08-17-kras-oncogene-addiction-meyers2017-005/ (runs/ is gitignored local history). -->

# Reproduction (direction only): KRAS-mutant cell lines are enriched over wild-type for KRAS gene dependency (Meyers et al. 2017)

**Run:** `2026-08-17-kras-oncogene-addiction-meyers2017-005` — study `kras-oncogene-addiction-meyers2017`, seed `29083409`.

## Claim under reproduction

> Additionally, KRAS-mutant cell lines remained substantially enriched over wild-type for KRAS gene dependency (Fig. 3d), which generalized to other known oncogenes (Supplementary Fig. 6).

— Meyers RM et al. Computational correction of copy number effect improves specificity of CRISPR-Cas9 essentiality screens in cancer cells. Nat Genet 49(12):1779-1784, 2017. Open access. (Fig. 3d). DOI 10.1038/ng.3984, PMID 29083409, PMCID PMC5709193. Verified verbatim at: https://www.ebi.ac.uk/europepmc/webservices/rest/PMC5709193/fullTextXML

Published cohorts: NONE STATED — the claim is qualitative and figure-based; the paper publishes no cohort sizes, effect size, or significance value for it.

## Declared deltas

| delta class | arm | description |
| --- | --- | --- |
| cohort_rule | study | LANTERN-DEFINED COHORT RULE — NOT A PUBLISHED ONE. No verified flagship paper specifies a KRAS-mutant cohort filter: Meyers et al. cite a CCLE MAF and state no filter at all, and Tsherniak et al. 2017 say only "any hotspot mutations, missense mutations, and the copy number of the gene". LANTERN therefore DEFINES the rule: KRAS-mutant = nonzero 'KRAS (3845)' entry in the 24Q4 OmicsSomaticMutationsMatrixHotspot matrix; wild-type = zero entry; models absent from the matrix (or carrying a missing entry) are EXCLUDED-MISSING with counts reported. This is a LANTERN decision documented in ADR-0011, never a reproduction of a published choice, and the comparison to the paper is therefore weaker than a cohort-matched reproduction would be. |
| data_version | crispr | The paper used its own 342-cell-line Avana CERES dataset; this study uses DepMap Public 24Q4 CRISPRGeneEffect (Chronos, 1178 models). Different cell-line set, screen processing and scoring algorithm. Since the paper publishes no number for this claim, the delta cannot be quantified by a value comparison; it is declared, not measured. |
| statistic | crispr | The paper states no statistical test for this claim (it is a sentence pointing at a figure). This study applies its own pre-registered genome-wide Welch two-sided t-test with Benjamini-Hochberg across the full tested family — identical machinery to study 0001. There is no published p-value or q-value to compare against, and none is inferred. |
| statistic | crispr | This study applies its pre-registered coverage guardrails (minimum models per arm, maximum missing fraction per arm) before Benjamini-Hochberg, so the BH family is LANTERN's own. Published biomarker analyses in this field pre-filter the gene universe differently (e.g. by NormLRT), so LANTERN's FDR values are not comparable in principle to any published FDR value. The tested-family size is reported with the results. |
| scope | study | Published Fig. 3d plots KRAS gene dependency AND copy number together; this study analyses gene dependency only and performs no copy-number analysis. The copy-number half of the figure is out of scope and reported as an untested layer. |
| scope | study | The claim's second half — "which generalized to other known oncogenes (Supplementary Fig. 6)" — is UNVERIFIED: the supplement was not fetched, so its content is unknown. It is out of scope and reported as untested, never assumed to hold or to fail. |
| scope | study | No per-line published values exist for this claim, so there is NO per-line concordance stage in this study (study 0001 had one because Chan's supplement published per-line scores). The absence is declared, not silently omitted. |

## Label instrument

- Instrument: DepMap Public 24Q4 OmicsSomaticMutationsMatrixHotspot.csv, column 'KRAS (3845)'.
- Cohort rule: **LANTERN-DEFINED** (lantern-defined) — LANTERN-DEFINED COHORT RULE. No verified flagship paper specifies a KRAS cohort filter — Meyers et al. 2017 cite a CCLE MAF with no filter stated. This rule is LANTERN's own decision (ADR-0011): it is what LANTERN chose to mean by "KRAS-mutant", not what the paper meant, and the reproduction is correspondingly weaker than a cohort-matched one.
- Rule (mechanical): nonzero `KRAS (3845)` -> KRAS-mutant; zero -> KRAS-WT; missing entries and models absent from the matrix are EXCLUDED-MISSING with counts (below), never folded into KRAS-WT.
- Hotspot definition (pinned-release README): Per the md5-verified DepMap Public 24Q4 README: a variant is a hotspot if it is present in Hess et al. 2019, is an OncoKB hotspot, or is COSMIC mutation significance tier 1. Matrix values are 0 (no hotspot mutation) or 1/2 (at least one; 2 when the summed allele frequency exceeds 0.95). This study treats 1 and 2 alike as mutant and does NOT restrict to specific codons — no verified flagship enumerates codons for its cohort.

## Citations

- **meyers2017**: Meyers RM et al. Computational correction of copy number effect improves specificity of CRISPR-Cas9 essentiality screens in cancer cells. Nat Genet 49(12):1779-1784, 2017. Open access.. DOI 10.1038/ng.3984. PMID 29083409. PMCID PMC5709193. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/PMC5709193/fullTextXML — *Claim quote read from the fullTextXML body. The paper's own screen set is 342 cell lines with Avana/CERES; it states no KRAS cohort filter beyond citing the CCLE MAF at data.broadinstitute.org/ccle/ccle2maf_081117.txt. Supplementary Fig. 6 ("other known oncogenes") was NOT fetched and is UNVERIFIED — it is out of this study's scope.*
- **prior2020**: Prior IA et al. The Frequency of Ras Mutations in Cancer. Cancer Res, 2020. Classified in Europe PMC as both review and research-article; treated here as a REVIEW (secondary source) per CLAUDE.md.. DOI 10.1158/0008-5472.can-19-3682. PMID 32209560. Verified at: https://pmc.ncbi.nlm.nih.gov/articles/PMC7367715/ — *Source of the tumour-level KRAS prevalences (PAAD 88%, COAD/READ 50%, LUAD 32%) motivating the lineage-collinearity concern. These are TUMOUR frequencies, not DepMap cell-line frequencies; the actual cell-line composition is measured by this run's lineage table, never assumed.*
- **singh2009**: Singh A et al. A gene expression signature associated with 'K-Ras addiction' reveals regulators of EMT and tumor cell survival. Cancer Cell 15:489-500, 2009. Abstract verified; full text NOT read.. DOI 10.1016/j.ccr.2009.03.022. PMID 19477428. Verified at: https://pmc.ncbi.nlm.nih.gov/articles/PMC2743093/ — *UNVERIFIED-FULLTEXT: abstract only. Verbatim from the abstract — "Using shRNAs to deplete K-Ras in lung and pancreatic cancer cell lines harboring K-Ras mutations, two classes were identified - lines that do or do not require K-Ras to maintain viability." Cited only as the published basis for expecting mutant-arm heterogeneity and an attenuated mean-based effect; no number is attributed to it.*
- **tsherniak2017**: Tsherniak A et al. Defining a Cancer Dependency Map. Cell 170(3):564-576.e16, 2017. Not open access in Europe PMC; read via the PMC author manuscript.. DOI 10.1016/j.cell.2017.06.010. PMID 28753430. PMCID PMC5667678. Verified at: https://pmc.ncbi.nlm.nih.gov/articles/PMC5667678/ — *Cited ONLY for its cohort-rule wording — verbatim, "any hotspot mutations, missense mutations, and the copy number of the gene" — and for its RNAi-based list of 47 mutation-driven marker-dependency pairs (RNAi/DEMETER, 501 lines: a different assay and a different contrast). No expectation for this study derives from it.*
- **depmap-24q4**: DepMap Public 24Q4 release, Figshare article 27993248 (CC BY 4.0).. DOI 10.25452/figshare.plus.27993248.v1. Verified at: https://doi.org/10.25452/figshare.plus.27993248.v1
- **depmap-24q4-readme**: DepMap Public 24Q4 README.txt (Figshare file 51065795, md5 54628c15a10b9ff6536db245cfed5231), section OmicsSomaticMutationsMatrixHotspot.csv — the hotspot definition and 0/1/2 encoding used by this study's cohort rule.. Verified at: https://doi.org/10.25452/figshare.plus.27993248.v1 — *Read from the md5-verified local copy at data/raw/depmap/depmap-public-24q4/README.txt. Publisher documentation, not a peer-reviewed source; weighted accordingly.*

## Cohort construction

Label instrument accounting (all counts, exclusions never hidden):

| step | detail | counts |
| --- | --- | --- |
| hotspot-matrix-rows | models with a row in DepMap Public 24Q4 OmicsSomaticMutationsMatrixHotspot.csv, column 'KRAS (3845)'; raw KRAS (3845) value counts (0 = no hotspot mutation, 1/2 = hotspot mutation) | total=1929, value_0=1697, value_1=167, value_2=65, missing_entry=0 |
| hotspot-label-rule | LANTERN-DEFINED cohort rule (no published filter exists; declared in the study config): nonzero KRAS (3845) -> KRAS-mutant, zero -> KRAS-WT; rows with a missing entry EXCLUDED WITH COUNTS, never folded into wild-type | n_mutant=232, n_wildtype=1697, missing_entry_excluded=0 |

**Arm A - CRISPR (DepMap Public 24Q4 Chronos gene effect):**

| step | detail | counts |
| --- | --- | --- |
| crispr-matrix-models-without-label | models present in the crispr score matrix but carrying no usable label (absent from the label instrument, or a missing entry) — EXCLUDED-MISSING with counts, never folded into either cohort | matrix_models=1178, excluded_missing=0 |
| crispr-matrix-intersection | labeled, mapped lines present in the crispr score matrix | candidates=1929, no_screen_excluded_kras_mutant=56, no_screen_excluded_kras_wt=695, n_kras_mutant=176, n_kras_wt=1002 |

Final crispr cohort: **176 KRAS-mutant vs 1002 KRAS-WT**.

## Per-arm results

### Arm A - CRISPR (DepMap Public 24Q4 Chronos gene effect)

Cohort: **176 KRAS-mutant vs 1002 KRAS-WT** lines. Genes in matrix: 17916; tested under the frozen guardrails: 17787; excluded: 129 (per-gene exclusion reasons in `results/arm_crispr_scan.parquet`). Hits (q < threshold AND |mean diff| >= floor): **19**.

Top genes by the PRIMARY ranking (mean difference ascending among hits; pre-registered):

| rank | gene | n KRAS-mutant/KRAS-WT | mean diff | 95% CI | Cohen's d | Hedges' g | p | q | hit |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `KRAS (3845)` | 176/1002 | -1.225 | [-1.331, -1.119] | -3.371 | -3.369 | 1.47e-55 | 2.61e-51 | yes |
| 2 | `CFLAR (8837)` | 176/1002 | -0.305 | [-0.395, -0.215] | -0.556 | -0.556 | 1.70e-10 | 1.31e-07 | yes |
| 3 | `YRDC (79693)` | 176/1002 | -0.300 | [-0.420, -0.180] | -0.364 | -0.364 | 1.52e-06 | 2.03e-04 | yes |
| 4 | `MYC (4609)` | 176/1002 | -0.257 | [-0.349, -0.164] | -0.393 | -0.393 | 1.01e-07 | 2.50e-05 | yes |
| 5 | `CTNNB1 (1499)` | 176/1002 | -0.244 | [-0.323, -0.165] | -0.686 | -0.685 | 6.65e-09 | 2.96e-06 | yes |
| 6 | `UROD (7389)` | 176/1002 | -0.226 | [-0.318, -0.134] | -0.479 | -0.479 | 2.35e-06 | 2.95e-04 | yes |
| 7 | `DOCK5 (80005)` | 176/1002 | -0.214 | [-0.265, -0.163] | -1.077 | -1.076 | 2.96e-14 | 5.26e-11 | yes |
| 8 | `KLF5 (688)` | 176/1002 | -0.213 | [-0.295, -0.132] | -0.542 | -0.542 | 6.05e-07 | 1.01e-04 | yes |
| 9 | `GMPS (8833)` | 176/1002 | -0.211 | [-0.288, -0.135] | -0.423 | -0.423 | 1.08e-07 | 2.59e-05 | yes |
| 10 | `DBF4 (10926)` | 176/1002 | -0.211 | [-0.275, -0.148] | -0.618 | -0.618 | 3.80e-10 | 2.70e-07 | yes |

Top genes by q (secondary ranking; the paper publishes no ranking or Q value for this claim — reported for completeness):

| rank | gene | n KRAS-mutant/KRAS-WT | mean diff | 95% CI | Cohen's d | Hedges' g | p | q | hit |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `KRAS (3845)` | 176/1002 | -1.225 | [-1.331, -1.119] | -3.371 | -3.369 | 1.47e-55 | 2.61e-51 | yes |
| 2 | `TXNRD1 (7296)` | 176/1002 | +0.277 | [+0.219, +0.334] | +0.682 | +0.682 | 2.08e-18 | 1.85e-14 | yes |
| 3 | `ZEB2 (9839)` | 176/1002 | +0.127 | [+0.098, +0.157] | +0.450 | +0.450 | 2.53e-16 | 1.16e-12 | no |
| 4 | `RRAS2 (22800)` | 176/1002 | +0.087 | [+0.067, +0.107] | +0.624 | +0.623 | 2.60e-16 | 1.16e-12 | no |
| 5 | `FGFR1 (2260)` | 176/1002 | +0.125 | [+0.095, +0.154] | +0.400 | +0.400 | 3.93e-16 | 1.40e-12 | no |
| 6 | `EXT2 (2132)` | 176/1002 | +0.105 | [+0.081, +0.129] | +0.503 | +0.502 | 7.06e-16 | 2.09e-12 | no |
| 7 | `FRS2 (10818)` | 176/1002 | +0.085 | [+0.065, +0.105] | +0.516 | +0.516 | 3.00e-15 | 7.63e-12 | no |
| 8 | `EXTL3 (2137)` | 176/1002 | +0.094 | [+0.071, +0.117] | +0.505 | +0.505 | 1.21e-14 | 2.70e-11 | no |
| 9 | `SAR1A (56681)` | 176/1002 | +0.075 | [+0.057, +0.094] | +0.431 | +0.430 | 2.33e-14 | 4.60e-11 | no |
| 10 | `DOCK5 (80005)` | 176/1002 | -0.214 | [-0.265, -0.163] | -1.077 | -1.076 | 2.96e-14 | 5.26e-11 | yes |

Focus genes (claim gene, plus context genes reported with NO published expectation):

| gene | status | rank (primary) | rank (q) | n KRAS-mutant/KRAS-WT | mean diff | Hedges' g | q |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `KRAS (3845)` | hit | 1 | 1 | 176/1002 | -1.225 | -3.369 | 2.61e-51 |
| `NRAS (4893)` | tested, not a hit | n/a | 18 | 176/1002 | +0.124 | +0.366 | 1.06e-08 |
| `HRAS (3265)` | tested, not a hit | n/a | 3162 | 176/1002 | +0.028 | +0.166 | 1.37e-01 |
| `BRAF (673)` | tested, not a hit | n/a | 6456 | 176/1002 | +0.027 | +0.082 | 3.60e-01 |

![Volcano (crispr)](figures/volcano_crispr.png)

![KRAS by cohort (crispr)](figures/kras_by_cohort_crispr.png)

Full per-gene table (EVERY gene, including untested ones with their exclusion reasons): `results/arm_crispr_scan.parquet`.

Machine-key naming in this artifact: column-name tokens `msi`/`mss` are schema-stable keys from study 0001 and mean the KRAS-mutant and KRAS-WT cohorts of this study — NOT microsatellite status, which plays no role in this analysis (mapping recorded as `internal_key_mapping` in `results/reproduction.json`).

## Per-line concordance

None possible: no published per-line values exist for this study's claim, so there is no concordance stage (declared scope note, not an omission).

## Falsification battery

Run and reported in full even where everything passes; all thresholds were pre-registered.

### Claim-gene rank (REPORTED — the paper makes no rank claim)

| arm | claim gene | top by primary ranking | top by q | status |
| --- | --- | --- | --- | --- |
| crispr | KRAS | KRAS (3845) | KRAS (3845) | reported (no published rank claim) |

### Context genes (reported factually — NO published expectation)

*NRAS (4893), HRAS (3265) and BRAF (673) are reported factually with NO published expectation attached. No verified flagship statement exists about their behaviour under a KRAS-mutant vs KRAS-WT split: Tsherniak et al. 2017 list them among 47 mutation-driven marker-dependency pairs, but that is RNAi/DEMETER data, a different contrast and a different assay, and the Meyers "other known oncogenes" supplement was not fetched (UNVERIFIED). Whatever these genes do in this run is an observation about LANTERN's data, not a reproduction or a contradiction of anything published.*

**crispr:**

| gene | status | detail |
| --- | --- | --- |
| NRAS | not a hit | q=1.06e-08, mean_diff=+0.124, hedges_g=+0.366, n=176/1002 |
| HRAS | not a hit | q=0.137, mean_diff=+0.028, hedges_g=+0.166, n=176/1002 |
| BRAF | not a hit | q=0.36, mean_diff=+0.027, hedges_g=+0.082, n=176/1002 |

### Label permutations (seeded)

**crispr** — 1000 iterations, seed 29083409, family = 17787 tested genes. Observed hits: **19** (significant at q: 1664).

| null | mean hits | p95 hits | max hits | empirical p (>= observed) |
| --- | --- | --- | --- | --- |
| naive | 0.00 | 0.0 | 0 | 9.99e-04 |
| lineage-preserving | 11.28 | 15.0 | 21 | 4.00e-03 |

*labels shuffled within OncotreeLineage groups; the difference in null hit counts vs the naive permutation quantifies lineage confounding*

### Lineage-restricted confirmation (pre-specified family)

**crispr** — PER-LINEAGE confirmation within: colorectal -> Bowel, lung -> Lung, pancreatic -> Pancreas. Frozen floor: min 10 models per arm per lineage (a lineage below it is UNTESTABLE; the floor is never relaxed). Family: pan-cancer top-10 by the primary ranking UNION ['KRAS', 'NRAS', 'HRAS', 'BRAF'] (pre-specified) — Benjamini-Hochberg is applied within this family SEPARATELY per lineage, and every configured lineage is reported whatever its outcome (no lineage is selected post hoc).

**colorectal** (`Bowel`) — 34 KRAS-mutant vs 29 KRAS-WT.

| gene | n KRAS-mutant/KRAS-WT | tested | mean diff | Hedges' g | p | q (family) |
| --- | --- | --- | --- | --- | --- | --- |
| `CFLAR (8837)` | 34/29 | yes | -0.082 | -0.145 | 5.58e-01 | 7.01e-01 |
| `CTNNB1 (1499)` | 34/29 | yes | +0.092 | +0.135 | 5.93e-01 | 7.01e-01 |
| `DBF4 (10926)` | 34/29 | yes | -0.230 | -0.513 | 3.81e-02 | 1.24e-01 |
| `DOCK5 (80005)` | 34/29 | yes | -0.184 | -0.856 | 7.24e-04 | 4.71e-03 |
| `GMPS (8833)` | 34/29 | yes | -0.011 | -0.023 | 9.28e-01 | 9.28e-01 |
| `KLF5 (688)` | 34/29 | yes | +0.026 | +0.039 | 8.77e-01 | 9.28e-01 |
| `KRAS (3845)` | 34/29 | yes | -1.141 | -1.986 | 3.19e-11 | 4.15e-10 |
| `MYC (4609)` | 34/29 | yes | -0.107 | -0.197 | 4.31e-01 | 7.01e-01 |
| `UROD (7389)` | 34/29 | yes | -0.108 | -0.206 | 4.06e-01 | 7.01e-01 |
| `YRDC (79693)` | 34/29 | yes | -0.108 | -0.185 | 4.70e-01 | 7.01e-01 |
| `NRAS (4893)` | 34/29 | yes | +0.039 | +0.152 | 5.42e-01 | 7.01e-01 |
| `HRAS (3265)` | 34/29 | yes | +0.033 | +0.220 | 3.88e-01 | 7.01e-01 |
| `BRAF (673)` | 34/29 | yes | +0.199 | +0.582 | 3.37e-02 | 1.24e-01 |

**lung** (`Lung`) — 38 KRAS-mutant vs 88 KRAS-WT.

| gene | n KRAS-mutant/KRAS-WT | tested | mean diff | Hedges' g | p | q (family) |
| --- | --- | --- | --- | --- | --- | --- |
| `CFLAR (8837)` | 38/88 | yes | -0.314 | -0.650 | 1.80e-03 | 1.17e-02 |
| `CTNNB1 (1499)` | 38/88 | yes | -0.065 | -0.262 | 1.51e-01 | 3.56e-01 |
| `DBF4 (10926)` | 38/88 | yes | +0.034 | +0.103 | 5.75e-01 | 6.80e-01 |
| `DOCK5 (80005)` | 38/88 | yes | -0.129 | -0.571 | 2.71e-02 | 8.80e-02 |
| `GMPS (8833)` | 38/88 | yes | +0.103 | +0.240 | 1.92e-01 | 3.56e-01 |
| `KLF5 (688)` | 38/88 | yes | +0.014 | +0.038 | 8.52e-01 | 9.23e-01 |
| `KRAS (3845)` | 38/88 | yes | -0.971 | -2.376 | 1.12e-12 | 1.45e-11 |
| `MYC (4609)` | 38/88 | yes | -0.119 | -0.172 | 3.30e-01 | 5.31e-01 |
| `UROD (7389)` | 38/88 | yes | -0.008 | -0.017 | 9.23e-01 | 9.23e-01 |
| `YRDC (79693)` | 38/88 | yes | +0.108 | +0.153 | 4.08e-01 | 5.31e-01 |
| `NRAS (4893)` | 38/88 | yes | +0.088 | +0.318 | 2.30e-02 | 8.80e-02 |
| `HRAS (3265)` | 38/88 | yes | +0.026 | +0.151 | 4.05e-01 | 5.31e-01 |
| `BRAF (673)` | 38/88 | yes | +0.043 | +0.287 | 1.80e-01 | 3.56e-01 |

**pancreatic** (`Pancreas`) — 44 KRAS-mutant vs 3 KRAS-WT.

UNTESTABLE: pancreatic cohort below the frozen min-10-per-arm floor (n=44/3); reported UNTESTABLE rather than relaxing the floor

## Confounder table

**Lineage composition — crispr:**

| lineage | n KRAS-mutant | n KRAS-WT |
| --- | --- | --- |
| Lung | 38 | 88 |
| Lymphoid | 5 | 88 |
| CNS/Brain | 2 | 88 |
| Head and Neck | 0 | 77 |
| Skin | 1 | 73 |
| Esophagus/Stomach | 8 | 61 |
| Bowel | 34 | 29 |
| Ovary/Fallopian Tube | 9 | 50 |
| Breast | 3 | 50 |
| Pancreas | 44 | 3 |
| Bone | 1 | 45 |
| Soft Tissue | 1 | 44 |
| Peripheral Nervous System | 1 | 43 |
| Myeloid | 3 | 39 |
| Biliary Tract | 12 | 23 |
| Bladder/Urinary Tract | 1 | 33 |
| Kidney | 0 | 34 |
| Uterus | 6 | 28 |
| Liver | 0 | 24 |
| Pleura | 0 | 21 |
| Cervix | 2 | 16 |
| Eye | 2 | 13 |
| Thyroid | 1 | 10 |
| Prostate | 0 | 10 |
| Testis | 0 | 5 |
| Ampulla of Vater | 2 | 2 |
| Vulva/Vagina | 0 | 2 |
| Adrenal Gland | 0 | 1 |
| Fibroblast | 0 | 1 |
| Other | 0 | 1 |

**Per-gene arm sizes (tested genes):**

| arm | tested genes | n KRAS-mutant min/median/max | n KRAS-WT min/median/max |
| --- | --- | --- | --- |
| crispr | 17787 | 151/176.0/176 | 878/1002.0/1002 |

Excluded/missing counts at every join step are in the cohort-construction tables above.

> KRAS mutation status is strongly lineage-collinear (Prior 2020, at the tumour level: PAAD 88%, COAD/READ 50%, LUAD 32% — cell-line composition is measured by this run's lineage table, never assumed), so a pan-cancer mutant-vs-wild-type split partly measures lineage. LANTERN applies no covariate adjustment. Controls are design-based only: the per-lineage restricted stage and the lineage-preserving label permutation. KRAS itself is the least exposed gene to this confounder (the mechanism is direct), but every OTHER gene in the top-N is fully exposed and none of them is a verdict target.

## Comparison to published (per-claim verdicts)

| claim | published | observed | verdict |
| --- | --- | --- | --- |
| KRAS-mutant lines are MORE dependent on KRAS (more negative gene effect) than KRAS-WT lines, pan-cancer. | "KRAS-mutant cell lines remained substantially enriched over wild-type for KRAS gene dependency" (Meyers et al. 2017, Fig. 3d). QUALITATIVE: no effect size, no p-value, no cohort sizes published. KRAS's rank is REPORTED but is NOT a criterion — the paper does not claim KRAS is the top mutant-selective dependency. | gene_column=KRAS (3845); rank_by_effect=1; rank_by_q=1; mean_difference=-1.22508; hedges_g=-3.369; q_value=2.61142e-51; is_hit=1; n_kras_mutant=176; n_kras_wt=1002 | **REPRODUCED-DIRECTION** |
| KRAS self-dependency direction holds within Bowel lines alone. | No lineage-restricted KRAS statement is published for this claim. This is LANTERN's own pre-registered confounder control against the lineage-collinearity of KRAS mutation status, not a published contrast; the verdict describes LANTERN's analysis only. | gene_column=KRAS (3845); n_kras_mutant=34; n_kras_wt=29; mean_difference=-1.14097; hedges_g=-1.9856; p_value=3.19236e-11; q_value_family=4.15007e-10 | **DIRECTION-HOLDS** (internal control) |
| KRAS self-dependency direction holds within Lung lines alone. | No lineage-restricted KRAS statement is published for this claim; this is LANTERN's own pre-registered confounder control. | gene_column=KRAS (3845); n_kras_mutant=38; n_kras_wt=88; mean_difference=-0.971258; hedges_g=-2.37631; p_value=1.11892e-12; q_value_family=1.4546e-11 | **DIRECTION-HOLDS** (internal control) |
| KRAS self-dependency direction holds within Pancreas lines alone — expected a priori to be UNTESTABLE if the wild-type arm falls below the frozen min-10 floor. | No lineage-restricted KRAS statement is published for this claim; this is LANTERN's own pre-registered confounder control. Pancreatic lines are overwhelmingly KRAS-mutant, so an UNTESTABLE outcome here is an expected power limit, NOT evidence against the claim. | reason=pancreatic cohort below the frozen min-10-per-arm floor (n=44/3); reported UNTESTABLE rather than relaxing the floor | **UNTESTABLE** (internal control) |
| The claim's second clause: the KRAS result "generalized to other known oncogenes (Supplementary Fig. 6)". | Meyers et al. 2017 Supplementary Fig. 6, referenced in the verbatim claim sentence. | reason=UNVERIFIED: the supplementary PDF was not fetched, so which oncogenes it covers, and what it shows, are unknown. Out of the pre-registered scope; no verdict criteria were declared for it before analysis. Reported as an untested layer, never assumed to hold. | **UNTESTABLE** |
| The copy-number half of published Fig. 3d (KRAS gene dependency AND copy number shown together after CERES correction). | "(d) KRAS gene dependency and CN are shown for all cell lines after CERES correction, with mutant KRAS lines in orange." (Meyers et al. 2017, Fig. 3d caption.) | reason=Out of the pre-registered study scope: this study analyses gene dependency only and performs no copy-number analysis, so the CN axis of the figure has no counterpart here. Declared, not silently dropped. | **UNTESTABLE** |

Verdict criteria (mechanical, pre-declared in the study config):

- `kras-self-dependency`: UNTESTABLE if KRAS absent/untested; REPRODUCED-DIRECTION if the mean difference is negative AND q < 0.05 AND |mean difference| >= 0.2 (the frozen hit criteria); ATTENUATED if the direction matches but the hit criteria fail; else DISCORDANT. Rank is reported as an observation, never a criterion.
- `kras-restricted-colorectal`: UNTESTABLE if KRAS untested in the restricted colorectal cohort; DIRECTION-HOLDS if the negative direction holds with family-BH q < 0.05; DIRECTION-WEAK if only the direction holds; else DIRECTION-FAILS. Internal-control target (ADR-0012): LANTERN's own pre-registered control, not a published claim, so the outcome vocabulary is DIRECTION-*, never REPRODUCED-*.
- `kras-restricted-lung`: UNTESTABLE if KRAS untested in the restricted lung cohort; DIRECTION-HOLDS if the negative direction holds with family-BH q < 0.05; DIRECTION-WEAK if only the direction holds; else DIRECTION-FAILS. Internal-control target (ADR-0012): LANTERN's own pre-registered control, not a published claim, so the outcome vocabulary is DIRECTION-*, never REPRODUCED-*.
- `kras-restricted-pancreatic`: UNTESTABLE if KRAS untested in the restricted pancreatic cohort; DIRECTION-HOLDS if the negative direction holds with family-BH q < 0.05; DIRECTION-WEAK if only the direction holds; else DIRECTION-FAILS. Internal-control target (ADR-0012): LANTERN's own pre-registered control, not a published claim, so the outcome vocabulary is DIRECTION-*, never REPRODUCED-*.
- `other-oncogenes-supplementary-fig6`: Pre-declared untestable with the pinned data (say why).
- `fig3d-copy-number-panel`: Pre-declared untestable with the pinned data (say why).

## Limitations

- Maximum verdict is REPRODUCED-DIRECTION. The published claim is qualitative and figure-based — no effect size, no p-value, no cohort sizes — so REPRODUCED-MAGNITUDE is structurally unavailable and magnitudes are never inferred from the figure.
- The cohort rule is LANTERN-DEFINED, not published. No verified flagship paper specifies a KRAS-mutant filter, so this study reproduces a direction under LANTERN's own cohort definition (ADR-0011), which is materially weaker than a cohort-matched reproduction.
- Data-version delta: DepMap 24Q4 Chronos (1178 models) vs the paper's own 342-line Avana CERES dataset — different cell-line set, screen processing and scoring algorithm.
- The mutant arm is intrinsically heterogeneous: Singh et al. 2009 report (abstract only, UNVERIFIED-FULLTEXT) that KRAS-mutant lines split into K-Ras-dependent and -independent classes, so a mean-based effect size is expected to be attenuated and the mutant arm's variance inflated. The per-cohort distribution figure is reported alongside the mean difference for this reason.
- KRAS mutation status is heavily lineage-collinear and LANTERN has no covariate adjustment; only design-based controls are used (per-lineage restricted stage and lineage-preserving permutation).
- KRAS mutation frequently co-occurs with KRAS copy-number gain, so mutation status partly encodes copy number. This is survivable only because the pinned CRISPRGeneEffect matrix is Chronos copy-number-corrected; no copy-number analysis is performed here and none is claimed.
- Cancer cell lines only: no human tumour validation and no experimental drug-response validation are part of this run. Cell-line cohort proportions are never presented as tumour epidemiology.

## Negative and untested evidence

- NO PUBLISHED NEGATIVE CONTROL EXISTS for this claim. Unlike study 0001 (where Chan et al. state the other four RecQ helicases are non-selective), Meyers et al. publish no gene that should NOT come out, so this study declares an empty negative-control set rather than inventing one.
- Supplementary Fig. 6 ("generalized to other known oncogenes") is UNTESTED and UNVERIFIED: the supplement was not fetched, so its content is unknown. Out of scope; never assumed to hold or to fail.
- The copy-number half of published Fig. 3d is untested: this study performs no copy-number analysis (declared scope delta).
- No per-line concordance stage exists in this study: the paper publishes no per-line values, so there is nothing to compare per line. Declared, not omitted.
- NRAS, HRAS and BRAF results are REPORTED WITHOUT A PUBLISHED EXPECTATION. No verified flagship statement exists about them under a KRAS-mutant vs KRAS-WT split, so their outcomes corroborate and contradict nothing.
- Pancreatic lines are overwhelmingly KRAS-mutant; if the wild-type arm falls below the frozen min-10-per-arm floor the lineage is reported UNTESTABLE. That is a power limit of the pinned data, NOT evidence against the claim, and the floor is never relaxed to manufacture a result.
- Drug-sensitivity, human-tumour, expression and mechanism evidence layers are all untested in this study.
- Context gene (reported factually, no published expectation) — crispr/NRAS: not a hit.
- Context gene (reported factually, no published expectation) — crispr/HRAS: not a hit.
- Context gene (reported factually, no published expectation) — crispr/BRAF: not a hit.

## Reproduction

- Command: `lantern reproduce /mnt/projects/project-lantern/lantern/studies/kras-oncogene-addiction-meyers2017.yaml --seed 29083409`
- Run ID: `2026-08-17-kras-oncogene-addiction-meyers2017-005`
- Seed: `29083409`
- Study config: `/mnt/projects/project-lantern/lantern/studies/kras-oncogene-addiction-meyers2017.yaml` (sha256 `6085c601c43bad6dac85d49dc9bdc477d5d3a76efffefaa5ad5bf4db2421edd5`)
- Frozen resolved configuration: `config.yaml` (immutable, sha256-recorded in `metadata.json`)
- Provenance chain: `provenance.json` (source_dataset -> imported_artifact -> analysis -> result per arm)
- Machine-readable results: `results/reproduction.json` (schema_version 1)
- Machine-key naming: JSON keys and Parquet columns with `msi`/`mss` name tokens are schema-stable keys meaning the KRAS-mutant / KRAS-WT cohorts of this study (mapping: `internal_key_mapping` in `results/reproduction.json`); microsatellite status plays no role in this analysis.
- Software: lantern 0.1.0, matplotlib 3.11.1, numpy 2.5.2, openpyxl 3.1.5, pandas 3.0.5, pyarrow 25.0.1, python 3.12.3, scipy 1.18.0
