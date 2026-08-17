<!-- Generated from run 2026-08-17-msi-high-discovery-012 by `lantern discover studies/msi-high-discovery-001.yaml`; the full artifact tree (config, provenance, per-arm parquet, discovery.json, intermediate checkpoints, logs) lives under runs/2026-08-17-msi-high-discovery-012/ (runs/ is gitignored local history). Pre-registration proposal: 0005-msi-high-discovery-001.md. -->

# Discovery Mode v1: MSI-high selective dependencies and drug-sensitivity links (cell lines only)

> **DISCOVERY MODE — COMPUTATIONALLY SUPPORTED CANDIDATES, NOT VALIDATED FINDINGS**

**Run:** `2026-08-17-msi-high-discovery-012` — study `msi-high-discovery-001`, seed `20190411`, mode `discovery`.

**What this report is.** A ranked list of computationally supported candidates that may warrant experimental investigation, generated from public cancer cell-line data under thresholds frozen before execution.

**What this report is not.** It is not a finding, not a validated result, not a novelty claim, and not a treatment. No candidate here has been tested experimentally by LANTERN or anyone else on LANTERN's behalf, no human tumour or clinical cohort was analysed, and nothing in it supports any statement about treatment for any person. A drug-sensitivity LINK means a compound annotated against the gene changed cell-line viability in vitro — it is not evidence of clinical activity.

## Question

> Which genes show a lineage-adjusted selective CRISPR dependency in MSI-high cancer cell lines, which of those are corroborated by an independent RNAi screen, and which of those have any drug-sensitivity link in the PRISM Repurposing 19Q4 secondary screen? Every answer is a candidate for experimental investigation, never a treatment.

## Biomarker and label instrument

- **Biomarker:** MSI-high (cohorts: MSI vs MSS).
- **Nominal biomarker:** MSI-H / dMMR, operationalized as the Ghandi et al. 2019 CCLE computational MSI call (CCLE_MSI_call in {inferred-MSI, inferred-MSS, undetermined}).
- **Mechanistic determinant (NOT measured in this study):** TA-dinucleotide repeat expansion load (van Wietmarschen et al. 2020, Nature; corroborated by Picco et al. 2024). NOT measured in this study.
- **Instrument:** Ghandi et al. 2019 CCLE Supplementary Table 7, column CCLE.MSI.call (`CCLE_MSI_call`; excluded values ['undetermined'], excluded with counts below).

> **INSTRUMENT DECLARATION: cohort labels are Ghandi et al. 2019 CCLE COMPUTATIONAL MSI INFERENCES ('inferred-MSI'/'inferred-MSS'), not the clinical MSI-H/MSI-L/MSS PCR panel, not MSIsensor2, and not an orthogonally validated assay. Using them as ground truth imports that inference's error rate into every FDR value reported here. Study 0001 recorded 1330/1330 concordance between this instrument and the Chan et al. 2019 CCLE_MSI column at retrieval, which is same-instrument agreement, not independent validation.**

## Methods

- **Model (ADR-0013):** `score ~ intercept + C(OncotreeLineage) + biomarker`, biomarker term LAST, fitted by OLS with empirical-Bayes moderated t (pinned inmoose port of limma). Effects are the UNSHRUNK coefficients in native units with moderated confidence intervals at 0.95.
- **Lineage source:** DepMap Public 24Q4 Model.csv OncotreeLineage, joined by ModelID. The same covariate instrument is used for every arm INCLUDING PRISM, so the three arms are adjusted on identical lineage labels; PRISM's own primary_tissue column is deliberately NOT used as a second lineage vocabulary.
- **Multiple testing:** Benjamini-Hochberg is primary (`q_bh`) within each (arm x biomarker) family; Benjamini-Yekutieli (`q_by`) is reported alongside as the dependence-robust sensitivity. Families are never pooled across arms.
- **Family:** Both the moderated and the naive scan of an arm run on the SAME pre-registered family: the genes passing that arm's frozen coverage guardrails (min models per cohort arm, max missing fraction per cohort arm) under the naive scan. Fixing one family means the moderated-vs-naive delta reflects the MODEL and nothing else.
- **Hit rule (frozen):** BH q below the threshold AND absolute effect at or above the floor. Significance alone ranks nothing.

**Frozen guardrails (fixed before execution, never tuned afterwards):**

| stage | min per cohort arm | max missing fraction | q threshold | effect floor |
| --- | --- | --- | --- | --- |
| dependency arms | 10 | 0.2 | 0.05 | 0.2 |
| PRISM sensitivity | 10 | 0.2 | 0.05 | 0.1 |

- **Dependency effect floor rationale:** Reused verbatim from study 0001 (wrn-msi-chan2019), where these floors were pre-registered and executed before this study existed. 0.2 gene-effect units on the Chronos/DEMETER2 scale, on which a complete essential-gene knockout sits near -1.0 and a neutral gene near 0.0.
- **PRISM effect floor rationale:** The vendored PRISM README documents AUC as the area under a dose-response curve fitted to VIABILITY normalized to DMSO controls (viability = 2^logfold-change vs negative-control wells), so AUC ~ 1.0 is 'no viability effect at any of the 8 doses' and AUC -> 0 is 'complete killing at every dose'. The floor of 0.1 AUC units is therefore 10% of that documented full dynamic range, matching in spirit the 0.2-of-1.0 (20%) floor used on the gene-effect scale while being the more conservative fraction. Derived from the documented scale only; no MSI-vs-MSS AUC difference was computed before this value was frozen.
- **Permutation calibration:** 1000 iterations, lineage-preserving True, moderated calibration family 500. Coarse-resolution by construction: with 1000 iterations the smallest reportable empirical p is 1/1001, and the subsampled family measures the null hit RATE of the moderated model, not the full-family hit count.

**Frozen candidate rule:**

- Primary arm: `crispr`; direction: `negative`; support arms: ['drive'].
- A support arm SUPPORTS a primary-arm hit iff the gene is in that arm's pre-registered tested family AND its lineage-adjusted coefficient is direction-concordant with the primary arm AND the moderated p is below support_max_p AND the absolute coefficient is at or above support_min_abs_effect. Corroboration in the smaller independent arm is deliberately NOT FDR-gated: the discovery family and its FDR control live in the primary arm, and re-applying a genome-wide FDR to a targeted corroboration would penalize the corroboration for the size of a family it is not part of. q_bh and q_by are reported for every support arm anyway. A gene ABSENT from a support arm's tested family is NOT-MEASURED - an absent evidence layer, never a negative result. A gene PRESENT in the support arm that fails this rule disqualifies the candidate (require_support_where_measured) and is reported in the negative-evidence section.
- Ranking: evidence_layer_count descending, then absolute primary-arm coefficient descending, then primary-arm q_bh ascending, then gene symbol ascending. The rank key is a COUNT of present INDEPENDENT evidence layers out of three (crispr_dependency, rnai_dependency, drug_sensitivity_link) - each a separate measurement. lineage_robustness is displayed on every card but is NOT counted: it compares two statistics computed on the same data, cohort and arm, and this study's own calibration argues the naive one is lineage-confounded, so counting agreement with it as equal to independent RNAi corroboration would rank a robustness annotation as evidence. The count is not a probability, not a composite score, not a confidence, and it is never calibrated against anything. A candidate with three layers is a candidate with three layers; that is the whole claim.

## Cohort construction

Label instrument accounting (all counts; exclusions are never hidden):

| step | detail | counts |
| --- | --- | --- |
| label-instrument-rows | rows in Ghandi et al. 2019 CCLE Supplementary Table 7, column CCLE.MSI.call | total=1330, inferred-MSS=1218, inferred-MSI=99, undetermined=13 |
| label-exclusions | rows excluded because CCLE_MSI_call is in ['undetermined'] (excluded with counts, never hidden) | undetermined=13, total_excluded=13 |
| labeled-lines | lines labeled inferred-MSI or inferred-MSS | n_msi=99, n_mss=1218 |

**Arm A - CRISPR (Project Achilles, DepMap Public 24Q4 Chronos):**

| step | detail | counts |
| --- | --- | --- |
| modelid-join | primary join Ghandi depMapID -> ModelID, validated against CCLE_ID -> Model.CCLEName -> ModelID; CCLEName join used as fallback for lines absent from Ghandi; resolved ModelIDs validated against Model.csv ModelID (ids absent from the study release excluded as stale, never folded into unscreened-line exclusions) | agree_both_paths=1301, ghandi_only=15, ccle_name_fallback=0, conflicts_excluded=1, unmapped_excluded=0, stale_model_id_excluded=8, duplicate_model_ids_excluded=0, mapped=1308 |
| modelid-join-conflicts | lines whose two join paths disagree (excluded): ['NCIH748_LUNG'] | n=1 |
| modelid-join-stale | lines whose resolved ModelID is absent from the study release's Model.csv (excluded as stale ids): ['ACCS_URINARY_TRACT', 'KOSC2_UPPER_AERODIGESTIVE_TRACT', 'KP1NL_PANCREAS', 'NCIH513_PLEURA', 'PL18_PANCREAS', 'RH1_SOFT_TISSUE', 'SCC90_UPPER_AERODIGESTIVE_TRACT', 'SF8657_SKIN'] | n=8 |
| crispr-matrix-models-unlabeled | models present in the crispr score matrix but carrying no usable label from the instrument (absent from it, label excluded, or unmappable) — EXCLUDED-UNLABELED with counts, never folded into either cohort | matrix_models=1178, excluded_unlabeled=388 |
| crispr-matrix-intersection | labeled, mapped lines present in the crispr score matrix | candidates=1308, no_screen_excluded_msi=36, no_screen_excluded_mss=482, n_msi=63, n_mss=727 |

Final crispr cohort: **63 MSI vs 727 MSS**. Lineage composition (the confounder this study adjusts for):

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

**Arm B - RNAi (Project DRIVE, DEMETER2 v6 D2 scores):**

| step | detail | counts |
| --- | --- | --- |
| modelid-join | primary join Ghandi depMapID -> ModelID, validated against CCLE_ID -> Model.CCLEName -> ModelID; CCLEName join used as fallback for lines absent from Ghandi; resolved ModelIDs validated against Model.csv ModelID (ids absent from the study release excluded as stale, never folded into unscreened-line exclusions) | agree_both_paths=1301, ghandi_only=15, ccle_name_fallback=0, conflicts_excluded=1, unmapped_excluded=0, stale_model_id_excluded=8, duplicate_model_ids_excluded=0, mapped=1308 |
| modelid-join-conflicts | lines whose two join paths disagree (excluded): ['NCIH748_LUNG'] | n=1 |
| modelid-join-stale | lines whose resolved ModelID is absent from the study release's Model.csv (excluded as stale ids): ['ACCS_URINARY_TRACT', 'KOSC2_UPPER_AERODIGESTIVE_TRACT', 'KP1NL_PANCREAS', 'NCIH513_PLEURA', 'PL18_PANCREAS', 'RH1_SOFT_TISSUE', 'SCC90_UPPER_AERODIGESTIVE_TRACT', 'SF8657_SKIN'] | n=8 |
| drive-matrix-models-unlabeled | models present in the drive score matrix but carrying no usable label from the instrument (absent from it, label excluded, or unmappable) — EXCLUDED-UNLABELED with counts, never folded into either cohort | matrix_models=397, excluded_unlabeled=22 |
| drive-matrix-intersection | labeled, mapped lines present in the drive score matrix | candidates=1308, no_screen_excluded_msi=61, no_screen_excluded_mss=872, n_msi=38, n_mss=337 |

Final drive cohort: **38 MSI vs 337 MSS**. Lineage composition (the confounder this study adjusts for):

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

**PRISM Repurposing 19Q4 secondary screen (AUC):**

| step | detail | counts |
| --- | --- | --- |
| modelid-join | primary join Ghandi depMapID -> ModelID, validated against CCLE_ID -> Model.CCLEName -> ModelID; CCLEName join used as fallback for lines absent from Ghandi; resolved ModelIDs validated against Model.csv ModelID (ids absent from the study release excluded as stale, never folded into unscreened-line exclusions) | agree_both_paths=1301, ghandi_only=15, ccle_name_fallback=0, conflicts_excluded=1, unmapped_excluded=0, stale_model_id_excluded=8, duplicate_model_ids_excluded=0, mapped=1308 |
| modelid-join-conflicts | lines whose two join paths disagree (excluded): ['NCIH748_LUNG'] | n=1 |
| modelid-join-stale | lines whose resolved ModelID is absent from the study release's Model.csv (excluded as stale ids): ['ACCS_URINARY_TRACT', 'KOSC2_UPPER_AERODIGESTIVE_TRACT', 'KP1NL_PANCREAS', 'NCIH513_PLEURA', 'PL18_PANCREAS', 'RH1_SOFT_TISSUE', 'SCC90_UPPER_AERODIGESTIVE_TRACT', 'SF8657_SKIN'] | n=8 |
| prism-matrix-models-unlabeled | models present in the prism score matrix but carrying no usable label from the instrument (absent from it, label excluded, or unmappable) — EXCLUDED-UNLABELED with counts, never folded into either cohort | matrix_models=480, excluded_unlabeled=7 |
| prism-matrix-intersection | labeled, mapped lines present in the prism score matrix | candidates=1308, no_screen_excluded_msi=52, no_screen_excluded_mss=783, n_msi=47, n_mss=426 |

Final prism cohort: **47 MSI vs 426 MSS**. Lineage composition (the confounder this study adjusts for):

| lineage | n MSI | n MSS |
| --- | --- | --- |
| Lung | 1 | 92 |
| Esophagus/Stomach | 3 | 38 |
| Skin | 1 | 38 |
| CNS/Brain | 0 | 34 |
| Pancreas | 0 | 33 |
| Ovary/Fallopian Tube | 7 | 22 |
| Bowel | 13 | 14 |
| Head and Neck | 0 | 23 |
| Uterus | 16 | 7 |
| Bladder/Urinary Tract | 1 | 21 |
| Breast | 1 | 21 |
| Kidney | 0 | 19 |
| Liver | 0 | 17 |
| Bone | 0 | 11 |
| Pleura | 0 | 9 |
| Thyroid | 1 | 7 |
| Biliary Tract | 0 | 6 |
| Soft Tissue | 0 | 6 |
| Peripheral Nervous System | 0 | 5 |
| Prostate | 3 | 1 |
| Ampulla of Vater | 0 | 1 |
| Fibroblast | 0 | 1 |

## Per-arm scans

| arm | role | evidence layer | cohort | matrix genes | family | moderated tested (BH/BY denominator) | moderated excluded | moderated hits | naive hits | family results | full naive results |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| crispr | primary | `crispr_dependency` | 63/727 | 17916 | 17630 | 17630 | 0 (none) | 28 | 33 | `results/arm_crispr_scan.parquet` | `results/arm_crispr_naive_full.parquet` |
| drive | support | `rnai_dependency` | 38/337 | 7975 | 7973 | 7973 | 0 (none) | 32 | 44 | `results/arm_drive_scan.parquet` | `results/arm_drive_naive_full.parquet` |
| prism | support | `drug_sensitivity_link` | 47/426 | 1395 | 1147 | 1147 | 0 (none) | 0 | 11 | `results/arm_prism_scan.parquet` | `results/arm_prism_naive_full.parquet` |

Read the two result files as a pair, because they answer different questions. The **family results** file has one row per column of the pre-registered family, carrying the moderated and naive statistics side by side plus the moderated model's own exclusion reason where it could not fit a family column. The **full naive results** file has one row per column of the score MATRIX, including the columns the coverage guardrails removed before either statistic ran, each with its exclusion reason. Together they account for every matrix column; neither does so alone, and nothing is dropped silently.

The `moderated tested` column is the ACTUAL Benjamini-Hochberg and Benjamini-Yekutieli denominator of that arm — q-values are computed over the columns the adjusted model fit, never over the whole family. `moderated excluded` lists the remainder by recorded reason.

## Moderated vs naive scan (a reported result, not a diagnostic)

Both scans are run on the SAME pre-registered family per arm — the columns passing that arm's frozen coverage guardrails — so where both statistics exist the difference between them is the MODEL alone: the lineage-adjusted moderated t of ADR-0013 versus the naive unadjusted Welch statistic of study 0001. The exception is stated rather than assumed: a family column whose observed rows cannot support the adjusted model at all is counted in the `untested` column below, is NOT part of the moderated FDR family, and is never reported as removed by adjustment, because no adjusted estimate for it exists. Only moderated hits can become candidates.

| arm | family | moderated tested (BH/BY denominator) | untested by the moderated model | re-levelled | moderated hits | naive hits | both | moderated only | naive only |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| crispr | 17630 | 17630 | 0 | 425 | 28 | 33 | 15 | 13 | 18 |
| drive | 7973 | 7973 | 0 | 0 | 32 | 44 | 18 | 14 | 26 |
| prism | 1147 | 1147 | 0 | 147 | 0 | 11 | 0 | 0 | 11 |

`re-levelled` counts columns whose observed rows never see some lineage level: the unobservable covariate columns are dropped and the SAME model is fitted on the estimable remainder, rather than abandoning the column.

**crispr** — moderated_only = revealed once lineage is absorbed; naive_only = TESTED under both models and reported only by the unadjusted one; untested = never estimable under the moderated model, so no comparison exists and none is claimed. Only moderated hits can become candidates. A negative effect means the biomarker-positive cohort is more depleted (dependency arms) or more sensitive (PRISM). naive_only is NOT uniformly the lineage-confounding signature: it is only that where the adjusted effect also SHRANK (effect_attenuated). Where the adjusted effect held or grew, the association fell below the q threshold on precision — fewer residual degrees of freedom once lineage is absorbed — and calling that lineage-explained would misdescribe it, so the two are counted and flagged apart.

- Revealed by adjustment (moderated only, 13 total, top 25 by absolute effect, signed moderated coefficient in brackets — a negative sign is the direction this study calls a dependency): `CDAN1` (-0.270) [effect NOT attenuated], `EFR3A` (+0.255) [effect NOT attenuated], `WDR74` (-0.244) [effect NOT attenuated], `CDK2` (+0.244) [effect NOT attenuated], `DHX9` (-0.215), `MDM2` (-0.213) [effect NOT attenuated], `DBF4` (+0.212) [effect NOT attenuated], `TWNK` (-0.208) [effect NOT attenuated], `HSD17B10` (-0.208) [effect NOT attenuated], `PDS5A` (-0.207) [effect NOT attenuated], `WNK1` (+0.203) [effect NOT attenuated], `RPS23` (-0.202) [effect NOT attenuated], `MRPL33` (-0.202) [effect NOT attenuated]
- Reported by the naive statistic only (naive only — TESTED under both models, 18 total, of which 18 also had the adjusted effect SHRINK — the lineage-confounding signature — and 0 did not, losing significance on precision rather than on effect; top 25 by absolute effect): `POLR2I` (+0.199), `MDM4` (-0.192), `BRD2` (-0.192), `TFAM` (-0.189), `LSM8` (+0.186), `IGF1R` (+0.184), `CHMP7` (+0.178), `YRDC` (-0.177), `IGBP1` (-0.177), `PTEN` (-0.175), `XPO1` (+0.172), `AHCY` (-0.168), `OGDH` (-0.167), `DTYMK` (-0.164), `SNUPN` (+0.156), `SBDS` (+0.153), `SDHB` (-0.139), `TSC2` (-0.135)
- Never estimable under the moderated model (0 columns), of which 0 were naive hits — NOT removed by adjustment, never fit: none

**drive** — moderated_only = revealed once lineage is absorbed; naive_only = TESTED under both models and reported only by the unadjusted one; untested = never estimable under the moderated model, so no comparison exists and none is claimed. Only moderated hits can become candidates. A negative effect means the biomarker-positive cohort is more depleted (dependency arms) or more sensitive (PRISM). naive_only is NOT uniformly the lineage-confounding signature: it is only that where the adjusted effect also SHRANK (effect_attenuated). Where the adjusted effect held or grew, the association fell below the q threshold on precision — fewer residual degrees of freedom once lineage is absorbed — and calling that lineage-explained would misdescribe it, so the two are counted and flagged apart.

- Revealed by adjustment (moderated only, 14 total, top 25 by absolute effect, signed moderated coefficient in brackets — a negative sign is the direction this study calls a dependency): `NDUFA3` (-0.523) [effect NOT attenuated], `SBK1` (-0.313) [effect NOT attenuated], `SRSF2` (-0.309) [effect NOT attenuated], `S100A1` (-0.292) [effect NOT attenuated], `GRM5` (-0.260) [effect NOT attenuated], `CD8B2` (+0.253) [effect NOT attenuated], `CXCL2` (-0.252) [effect NOT attenuated], `RALY` (-0.251) [effect NOT attenuated], `HCFC1` (+0.248) [effect NOT attenuated], `OSBPL2` (-0.242) [effect NOT attenuated], `TRIM49D2` (-0.231) [effect NOT attenuated], `RFC3` (-0.225) [effect NOT attenuated], `PRRT2` (-0.208) [effect NOT attenuated], `SIRPD` (-0.206) [effect NOT attenuated]
- Reported by the naive statistic only (naive only — TESTED under both models, 26 total, of which 18 also had the adjusted effect SHRINK — the lineage-confounding signature — and 8 did not, losing significance on precision rather than on effect; top 25 by absolute effect): `UBC` (+0.587) [effect NOT attenuated], `NXF1` (+0.382) [effect NOT attenuated], `POLR2A` (+0.358) [effect NOT attenuated], `CTNNB1` (-0.343), `PABPC3` (-0.308) [effect NOT attenuated], `VPS28` (+0.289) [effect NOT attenuated], `UBA1` (+0.271), `EIF3A` (+0.245) [effect NOT attenuated], `PSMC1` (+0.243) [effect NOT attenuated], `FBXO5` (+0.230) [effect NOT attenuated], `PSMA4` (+0.221), `MED28` (+0.213), `PSMC6` (+0.211), `HIST1H2BO` (-0.210), `PRPF4` (-0.207), `CCNA2` (+0.202), `WDR70` (-0.183), `CHAF1A` (+0.183), `MED11` (+0.183), `SCAP` (-0.182), `CDK1` (+0.180), `DDX19B` (+0.165), `SFPQ` (+0.165), `TTK` (-0.160), `PSMA3` (+0.157)
- Never estimable under the moderated model (0 columns), of which 0 were naive hits — NOT removed by adjustment, never fit: none

**prism** — moderated_only = revealed once lineage is absorbed; naive_only = TESTED under both models and reported only by the unadjusted one; untested = never estimable under the moderated model, so no comparison exists and none is claimed. Only moderated hits can become candidates. A negative effect means the biomarker-positive cohort is more depleted (dependency arms) or more sensitive (PRISM). naive_only is NOT uniformly the lineage-confounding signature: it is only that where the adjusted effect also SHRANK (effect_attenuated). Where the adjusted effect held or grew, the association fell below the q threshold on precision — fewer residual degrees of freedom once lineage is absorbed — and calling that lineage-explained would misdescribe it, so the two are counted and flagged apart.

- Revealed by adjustment (moderated only, 0 total, top 25 by absolute effect, signed moderated coefficient in brackets — a negative sign is the direction this study calls a dependency): none
- Reported by the naive statistic only (naive only — TESTED under both models, 11 total, of which 7 also had the adjusted effect SHRINK — the lineage-confounding signature — and 4 did not, losing significance on precision rather than on effect; top 25 by absolute effect): `BRD-K01773560` (-0.187) [effect NOT attenuated], `BRD-K99023089` (-0.152), `BRD-K12251893` (-0.133) [effect NOT attenuated], `BRD-K71480163` (-0.133) [effect NOT attenuated], `BRD-K63923597` (-0.104) [effect NOT attenuated], `BRD-K61195623` (-0.101), `BRD-K62696033` (-0.096), `BRD-K38332599` (-0.092), `BRD-K25412176` (-0.085), `BRD-K54606188` (-0.083), `BRD-K36627727` (+0.029)
- Never estimable under the moderated model (0 columns), of which 0 were naive hits — NOT removed by adjustment, never fit: none

## Permutation calibration (seeded)

Calibrated arms: `crispr`, `drive`, `prism`. Every scanned arm is calibrated.

**crispr** — 1000 iterations, seed 20190411. Full family: 17630 genes, observed hits 33 (naive Welch (unadjusted) — study 0001's calibration, verbatim).

| null | mean hits | mean significant | p95 hits | max hits | empirical p (>= observed) |
| --- | --- | --- | --- | --- | --- |
| uniform shuffle | 0.0050 | 0.1460 | 0.0 | 1 | 9.99e-04 |
| within-lineage shuffle | 0.1040 | 1.0100 | 1.0 | 3 | 9.99e-04 |

Calibration subsample: 500 genes — seeded uniform random subsample of the arm's pre-registered family, size frozen in the study YAML; the observed hit counts below are recomputed on this identical subsample. Shuffle: within-lineage (labels permuted only inside OncotreeLineage groups). Observed hits on this subsample: naive 2, moderated 1.

| null | mean hits | mean significant | p95 hits | max hits | empirical p (>= observed) |
| --- | --- | --- | --- | --- | --- |
| naive statistic | 0.0490 | 0.1930 | 0.0 | 1 | 9.99e-04 |
| moderated statistic | 0.0010 | 0.1370 | 0.0 | 1 | 2.00e-03 |

*Both rows use the SAME genes and the SAME label shuffles, so the difference between them is the statistic alone. A cooler moderated null is the empirical check that lineage adjustment removed what the within-lineage permutation detects.*

Measured comparison for this arm — mean hits (q threshold AND effect floor): 0.0010 moderated vs 0.0490 naive — COOLER under the moderated statistic. mean significant (q threshold alone): 0.1370 moderated vs 0.1930 naive — COOLER under the moderated statistic.

**drive** — 1000 iterations, seed 20190411. Full family: 7973 genes, observed hits 44 (naive Welch (unadjusted) — study 0001's calibration, verbatim).

| null | mean hits | mean significant | p95 hits | max hits | empirical p (>= observed) |
| --- | --- | --- | --- | --- | --- |
| uniform shuffle | 0.0130 | 0.0770 | 0.0 | 1 | 9.99e-04 |
| within-lineage shuffle | 0.1890 | 1.8480 | 1.0 | 4 | 9.99e-04 |

Calibration subsample: 500 genes — seeded uniform random subsample of the arm's pre-registered family, size frozen in the study YAML; the observed hit counts below are recomputed on this identical subsample. Shuffle: within-lineage (labels permuted only inside OncotreeLineage groups). Observed hits on this subsample: naive 2, moderated 1.

| null | mean hits | mean significant | p95 hits | max hits | empirical p (>= observed) |
| --- | --- | --- | --- | --- | --- |
| naive statistic | 0.0160 | 0.4680 | 0.0 | 2 | 4.00e-03 |
| moderated statistic | 0.0240 | 0.0810 | 0.0 | 2 | 2.40e-02 |

*Both rows use the SAME genes and the SAME label shuffles, so the difference between them is the statistic alone. A cooler moderated null is the empirical check that lineage adjustment removed what the within-lineage permutation detects.*

Measured comparison for this arm — mean hits (q threshold AND effect floor): 0.0240 moderated vs 0.0160 naive — HOTTER under the moderated statistic — an inversion, stated as measured. mean significant (q threshold alone): 0.0810 moderated vs 0.4680 naive — COOLER under the moderated statistic.

**prism** — 1000 iterations, seed 20190411. Full family: 1147 genes, observed hits 11 (naive Welch (unadjusted) — study 0001's calibration, verbatim).

| null | mean hits | mean significant | p95 hits | max hits | empirical p (>= observed) |
| --- | --- | --- | --- | --- | --- |
| uniform shuffle | 0.2390 | 2.2060 | 1.0 | 21 | 4.00e-03 |
| within-lineage shuffle | 1.2010 | 8.4430 | 4.0 | 12 | 2.00e-03 |

Calibration subsample: 500 genes — seeded uniform random subsample of the arm's pre-registered family, size frozen in the study YAML; the observed hit counts below are recomputed on this identical subsample. Shuffle: within-lineage (labels permuted only inside OncotreeLineage groups). Observed hits on this subsample: naive 5, moderated 0.

| null | mean hits | mean significant | p95 hits | max hits | empirical p (>= observed) |
| --- | --- | --- | --- | --- | --- |
| naive statistic | 0.4750 | 4.0740 | 2.0 | 5 | 5.00e-03 |
| moderated statistic | 0.0660 | 0.0990 | 1.0 | 5 | 1.00e+00 |

*Both rows use the SAME genes and the SAME label shuffles, so the difference between them is the statistic alone. A cooler moderated null is the empirical check that lineage adjustment removed what the within-lineage permutation detects.*

Measured comparison for this arm — mean hits (q threshold AND effect floor): 0.0660 moderated vs 0.4750 naive — COOLER under the moderated statistic. mean significant (q threshold alone): 0.0990 moderated vs 4.0740 naive — COOLER under the moderated statistic.

## PRISM drug-sensitivity stage

Screens (frozen): HTS002. HTS002 is the screen behind the published Corsello et al. 2020 analysis and is the only screen covering the full 1,448-compound library. The README's contrary recommendation to prefer MTS010 (a later technical redo of 147 oncology compounds, explicitly excluded from the Corsello analysis) is recorded as an observed source discrepancy, not silently reconciled.

Endpoint: `auc`. AUC of a dose-response curve fitted to DMSO-normalized viability (vendored README): ~1.0 is no viability effect at any of the 8 doses and 0 is complete killing at every dose. ic50 is legitimately missing for non-responders and is never imputed or used here.

Matrix: 480 lines x 1395 compounds (0.1152 missing); 1112 compounds carry a target annotation. Cohort: 47 vs 426; 1147 compounds passed the frozen coverage guardrails, of which 0 meet the frozen q threshold and AUC effect floor (selective).

**Compound identity.** Compound identity is the within-release compound-level core id parsed from broad_id by the PRISM adapter's frozen dedup rule. NO cross-source identifier merging is performed, so the dossier's VVD-214 / VVD-133214 identity-ambiguity class is avoided rather than resolved.

**Target-mapping rule (frozen).** A PRISM compound is mapped to a candidate gene iff the gene symbol appears as an EXACT, case-sensitive item of that compound's comma-split `target` annotation (Broad Repurposing Hub). No substring matching, no synonym expansion, no pathway inference. The `moa` column is reported as context only and is NEVER used to assert that a compound targets a gene.

**MOA.** MOA labels are reported alongside each compound for context. MOA-level aggregation of the sensitivity scan (dossier §3.5) is NOT implemented in v1 and is listed as an absent analysis, not a null result.

**Statistic (declared substitution).** DECLARED SUBSTITUTION OF THE PRE-REGISTERED STATISTIC: dossier §3.5 specifies a RANK-BASED test on AUC with median AUC difference and Cliff's delta as the effect size. This run instead applies the SAME parametric lineage-adjusted moderated-t model as the dependency arms (auc ~ intercept + C(OncotreeLineage) + biomarker, ADR-0013) to raw AUC, with the unshrunk coefficient as the effect size. Rationale: the dossier's own power reading requires lineage adjustment for this cohort (MSI and lineage are strongly entangled - uterus is MSI-majority here), and no rank-based test in the dossier's §3.5 sketch admits a lineage covariate; running one unadjusted would reintroduce exactly the confounding this study exists to remove. The consequences are recorded rather than hidden: AUC is treated as an interval-scaled endpoint, outliers are not rank-damped, and NO Cliff's delta or median AUC difference is computed anywhere in this study. Adding the rank-based statistic as a declared lineage-stratified sensitivity analysis is queued for v2 and is an ABSENT analysis here, not a null result.

Top selective compounds by |AUC effect| (capped at 20):

| compound | id | MOA | targets | phase | AUC coefficient | q_bh | n +/- |
| --- | --- | --- | --- | --- | --- | --- | --- |
| NONE — 0 of 1147 tested compounds met the frozen q threshold and AUC effect floor. This is a deliberate null result under criteria frozen before execution, not a missing table. | n/a | n/a | n/a | n/a | n/a | n/a | n/a |

A negative AUC coefficient means lower area under the dose-response curve in the biomarker-positive cohort, i.e. greater in vitro sensitivity. This is a pooled cell-line viability measurement and is not evidence of clinical activity.

## Regression gate (checked before any candidate is reported)

**PASSED** — `WRN` must rank at or above 1 among direction-`negative` moderated hits in every one of ['crispr', 'drive'] under the lineage-adjusted model. Chan et al. 2019 plus LANTERN's own reproduction (study 0001, run 2026-08-17-wrn-msi-chan2019-002) put WRN first in both arms under the unadjusted statistic. The dossier requires that this survive lineage adjustment before any novel scan is trusted: if the anchor moves, the adjusted statistic - not the candidate list - is what needs explaining.

| arm | result | rank by q_bh | rank by abs(effect) | coefficient | q_bh | detail |
| --- | --- | --- | --- | --- | --- | --- |
| crispr | PASSED | 1 | 1 | -0.677 | 3.58e-46 | WRN ranks 1 by q_bh and 1 by absolute coefficient among 19 direction-concordant moderated hits |
| drive | PASSED | 1 | 1 | -0.865 | 3.64e-30 | WRN ranks 1 by q_bh and 1 by absolute coefficient among 28 direction-concordant moderated hits |

Halt on failure: `True`. The gate is evaluated and recorded on every run — a gate that leaves no artifact cannot fail a future one.

## Candidate hypothesis cards

15 candidate(s): 4 flagged KNOWN against the frozen baseline, 11 flagged UNCHECKED-NOVEL.

**Funnel from primary-arm hits to cards (every hit accounted for):** 28 moderated hits in `crispr` -> 9 dropped as direction-discordant (coefficient positive where the frozen direction is `negative`) -> 19 direction-concordant -> 4 disqualified by the frozen support rule -> 15 candidate(s). Direction-discordant genes: `COPG1`, `LSM2`, `EFR3A`, `CDK2`, `RPS6`, `DBF4`, `UFM1`, `WNK1`, `ADAR` (listed in full with their statistics in the negative-evidence section).

**Pre-registered BY sensitivity result:** 4 of 15 candidate(s) meet the primary BH FDR but NOT the dependence-robust Benjamini-Yekutieli sensitivity at q_by < 0.05: `DHX9` (q_by 9.84e-02), `CDAN1` (q_by 1.52e-01), `ESPL1` (q_by 8.41e-02), `MRPL33` (q_by 2.42e-01). They remain candidates under the frozen rule; each card's layer table flags the result inline.

**Novelty scope (binding): `dossier-baseline-only (full literature agent pending)`.** v1 checks candidates ONLY against the fixed baseline below. The dossier states this baseline is NOT exhaustive (its broad Europe PMC queries returned 873 and 846 hits and only top-ranked results were reviewed), so it is a floor and not a ceiling. LANTERN therefore makes NO novelty claim in this study. UNCHECKED-NOVEL means unchecked.

### 1. `WRN` — 2 of 3 independent evidence layers present — novelty: **KNOWN**

- **Layer composition (counted):** `crispr_dependency`, `rnai_dependency` — annotations (never counted): `lineage_robustness`: PRESENT
- **Cancer type:** MSI-high cancers (pan-cancer cell-line panel; no tumour or clinical cohort is analysed)
- **Nominal biomarker:** MSI-H / dMMR, operationalized as the Ghandi et al. 2019 CCLE computational MSI call (CCLE_MSI_call in {inferred-MSI, inferred-MSS, undetermined}).
- **Mechanistic determinant (NOT measured here):** TA-dinucleotide repeat expansion load (van Wietmarschen et al. 2020, Nature; corroborated by Picco et al. 2024). NOT measured in this study.
- **Status:** `hypothesis` — a candidate for investigation, never a finding.
- **Confidence:** `evidence-layers-2-of-3` — Mechanical restatement of evidence_layer_count: the number of INDEPENDENT pre-registered evidence layers observed PRESENT out of three (crispr_dependency, rnai_dependency, drug_sensitivity_link), under criteria frozen in the study YAML before execution (ADR-0014). lineage_robustness is displayed on every card but is NOT counted: it compares two statistics computed on the same data, cohort and arm, so it is a robustness annotation rather than independent corroboration. Not a probability, not a calibrated score, and never an LLM confidence.
- **Selectivity score:** `null` — LANTERN computes NO scalar selectivity score in Discovery Mode v1. A single number would hide which evidence layers produced it; the transparent substitute is evidence_layer_count (a count of the present INDEPENDENT layers, listed individually in evidence_layers_present_counted) together with the per-arm effect sizes and confidence intervals recorded in dependency_effect.
- **Novelty check scope:** `dossier-baseline-only (full literature agent pending)`
- **Novelty:** KNOWN: WRN is on the frozen dossier baseline as a published dependency and must not be reported as a discovery. The flagship MSI-high synthetic-lethal dependency and LANTERN's own reproduced result (study 0001). Three independent 2019 groups plus mechanism and pharmacology papers.

**Evidence layers (present AND absent, always both):**

| layer | role | status | detail |
| --- | --- | --- | --- |
| `crispr_dependency` | counted | PRESENT | lineage-adjusted moderated hit in crispr: coefficient -0.6775 [-0.7601, -0.5948] Chronos gene-effect units, q_bh 3.58e-46 (q_by 3.71e-45), n 63/727 |
| `rnai_dependency` | counted | PRESENT | Arm B - RNAi (Project DRIVE, DEMETER2 v6 D2 scores): meets every frozen support criterion |
| `drug_sensitivity_link` | counted | NOT-MEASURED | no compound in the pinned PRISM library annotates WRN as a target under the frozen exact-symbol mapping rule — the library never tested this gene's pharmacology, which is an absent layer, not a negative result |
| `lineage_robustness` | annotation | PRESENT | ANNOTATION, not counted — hit under BOTH the lineage-adjusted moderated model and the naive unadjusted model, so the association does not depend on the lineage-model choice |
| `fdr_sensitivity` (BY) | annotation | PASSES | Benjamini-Yekutieli q_by 3.71e-45 vs the pre-registered sensitivity threshold 0.05 (BH primary q_bh 3.58e-46). BH is the pre-registered primary FDR and BY the pre-registered dependence-robust sensitivity (ADR-0013). A candidate that meets BH but not BY still meets the frozen candidate rule; the sensitivity result is reported here rather than left for a reader to compute. |

**Primary-arm effect (crispr, lineage-adjusted, unshrunk, Chronos gene-effect units):** coefficient -0.677 [-0.760, -0.595], moderated p 2.03e-50, q_bh 3.58e-46 (primary FDR), q_by 3.71e-45 (dependence-robust sensitivity), n 63/727.

**Literature support (verbatim from the frozen baseline, tiered):**

- **chan2019**: Chan EM et al. WRN helicase is a synthetic lethal target in microsatellite unstable cancers. Nature 568(7753):551-556, 2019.. DOI 10.1038/s41586-019-1102-x. PMID 30971823. PMCID PMC6580861. Verified at: https://pmc.ncbi.nlm.nih.gov/articles/PMC6580861/ — evidence tier: `cell_culture`
- **lieb2019**: Lieb S et al. Werner syndrome helicase is a selective vulnerability of microsatellite instability-high tumor cells. eLife, 2019.. DOI 10.7554/elife.43333. PMID 30910006. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A30910006&format=json&resultType=core&pageSize=1 — evidence tier: `cell_culture`
- **kategaya2019**: Kategaya L et al. Werner Syndrome Helicase Is Required for the Survival of Cancer Cells with Microsatellite Instability. iScience, 2019.. DOI 10.1016/j.isci.2019.02.006. PMID 30898619. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A30898619&format=json&resultType=core&pageSize=1 — evidence tier: `cell_culture`
- **vanwietmarschen2020**: van Wietmarschen N et al. Repeat expansions confer WRN dependence in microsatellite-unstable cancers. Nature, 2020.. DOI 10.1038/s41586-020-2769-8. PMID 32999459. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A32999459&format=json&resultType=core&pageSize=1 — evidence tier: `cell_culture` — *Source of the mechanistic_determinant field: TA-dinucleotide repeat expansions, framed by the authors as "a distinct biomarker that underlies the synthetic lethal dependence on WRN".*
- **ferretti2024**: Ferretti S et al. Discovery of WRN inhibitor HRO761 with synthetic lethality in MSI cancers. Nature, 2024.. DOI 10.1038/s41586-024-07350-y. PMID 38658754. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A38658754&format=json&resultType=core&pageSize=1 — evidence tier: `animal` — *Cell-culture AND animal (CDX/PDX) evidence; tiered at the higher of the two.*
- **baltgalvis2024**: Baltgalvis KA et al. Chemoproteomic discovery of a covalent allosteric inhibitor of WRN helicase. Nature, 2024.. DOI 10.1038/s41586-024-07318-y. PMID 38658751. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A38658751&format=json&resultType=core&pageSize=1 — evidence tier: `animal` — *Covalent allosteric inhibitor engaging cysteine C727; an Author Correction exists (PMID 38961306).*
- **picco2024**: Picco G et al. Novel WRN Helicase Inhibitors Selectively Target Microsatellite-Unstable Cancer Cells. Cancer Discovery, 2024.. DOI 10.1158/2159-8290.cd-24-0052. PMID 38587317. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A38587317&format=json&resultType=core&pageSize=1 — evidence tier: `animal`

**Literature conflicts (recorded, never resolved):**

- `wrn-mus81-vs-mrn`: van Wietmarschen 2020 assigns cleavage of expanded TA repeats after WRN loss to MUS81; Ma 2026 reports the MRN complex, "rather than MUS81 or ERCC1/XPF", as the principal mediator of cruciform processing after WRN inhibition. Both were verified at abstract level. LANTERN records the conflict and resolves nothing.

**Negative evidence attached to this candidate:**

- `wrn-no-clinical-results` (tier `trial_registry_record`): NO clinical efficacy or safety result exists in public form for any WRN inhibitor: all six registered programs carry hasResults=false, and a targeted Europe PMC search returned only reviews, med-chem and preclinical work. The correct status line is "target pharmacologically validated preclinically; clinical activity unreported". Registry ids: NCT05838768, NCT06004245, NCT06710847, NCT06898450, NCT07262619, NCT07593144. Source: docs/research/0003-discovery-mode-groundwork.md §5.2 (ClinicalTrials.gov API v2, fetched live)
- `wrn-on-target-resistance` (tier `cell_culture`): Resistance to WRN inhibitors emerges rapidly, is on-target, and clusters in the helicase domain; preprint evidence reports that single heterozygous alleles at the drug-binding site suffice to abrogate cytotoxicity. Source: docs/research/0003-discovery-mode-groundwork.md §5.4

**Human tumour evidence:** none — `tumor_evidence` is empty by construction (no tumour cohort is analysed in this study), not by having looked and found nothing.

**Provenance:** `prov-562b8f4fcb21`

### 2. `RPL22L1` — 2 of 3 independent evidence layers present — novelty: **KNOWN**

- **Layer composition (counted):** `crispr_dependency`, `rnai_dependency` — annotations (never counted): `lineage_robustness`: PRESENT
- **Cancer type:** MSI-high cancers (pan-cancer cell-line panel; no tumour or clinical cohort is analysed)
- **Nominal biomarker:** MSI-H / dMMR, operationalized as the Ghandi et al. 2019 CCLE computational MSI call (CCLE_MSI_call in {inferred-MSI, inferred-MSS, undetermined}).
- **Mechanistic determinant (NOT measured here):** TA-dinucleotide repeat expansion load (van Wietmarschen et al. 2020, Nature; corroborated by Picco et al. 2024). NOT measured in this study.
- **Status:** `hypothesis` — a candidate for investigation, never a finding.
- **Confidence:** `evidence-layers-2-of-3` — Mechanical restatement of evidence_layer_count: the number of INDEPENDENT pre-registered evidence layers observed PRESENT out of three (crispr_dependency, rnai_dependency, drug_sensitivity_link), under criteria frozen in the study YAML before execution (ADR-0014). lineage_robustness is displayed on every card but is NOT counted: it compares two statistics computed on the same data, cohort and arm, so it is a robustness annotation rather than independent corroboration. Not a probability, not a calibrated score, and never an LLM confidence.
- **Selectivity score:** `null` — LANTERN computes NO scalar selectivity score in Discovery Mode v1. A single number would hide which evidence layers produced it; the transparent substitute is evidence_layer_count (a count of the present INDEPENDENT layers, listed individually in evidence_layers_present_counted) together with the per-arm effect sizes and confidence intervals recorded in dependency_effect.
- **Novelty check scope:** `dossier-baseline-only (full literature agent pending)`
- **Novelty:** KNOWN: RPL22L1 is on the frozen dossier baseline as a published dependency and must not be reported as a discovery. Published as the second most significant MSI-preferential dependency (Chan 2019) and the paralog repressed by RPL22 (Weinstein 2024). It is also the second-hit control of LANTERN's own study 0001, where its reproduction outcome came out materially weaker than published.

**Evidence layers (present AND absent, always both):**

| layer | role | status | detail |
| --- | --- | --- | --- |
| `crispr_dependency` | counted | PRESENT | lineage-adjusted moderated hit in crispr: coefficient -0.3159 [-0.3778, -0.2539] Chronos gene-effect units, q_bh 2.63e-18 (q_by 2.72e-17), n 63/727 |
| `rnai_dependency` | counted | PRESENT | Arm B - RNAi (Project DRIVE, DEMETER2 v6 D2 scores): meets every frozen support criterion |
| `drug_sensitivity_link` | counted | NOT-MEASURED | no compound in the pinned PRISM library annotates RPL22L1 as a target under the frozen exact-symbol mapping rule — the library never tested this gene's pharmacology, which is an absent layer, not a negative result |
| `lineage_robustness` | annotation | PRESENT | ANNOTATION, not counted — hit under BOTH the lineage-adjusted moderated model and the naive unadjusted model, so the association does not depend on the lineage-model choice |
| `fdr_sensitivity` (BY) | annotation | PASSES | Benjamini-Yekutieli q_by 2.72e-17 vs the pre-registered sensitivity threshold 0.05 (BH primary q_bh 2.63e-18). BH is the pre-registered primary FDR and BY the pre-registered dependence-robust sensitivity (ADR-0013). A candidate that meets BH but not BY still meets the frozen candidate rule; the sensitivity result is reported here rather than left for a reader to compute. |

**Primary-arm effect (crispr, lineage-adjusted, unshrunk, Chronos gene-effect units):** coefficient -0.316 [-0.378, -0.254], moderated p 2.98e-22, q_bh 2.63e-18 (primary FDR), q_by 2.72e-17 (dependence-robust sensitivity), n 63/727.

**Literature support (verbatim from the frozen baseline, tiered):**

- **chan2019**: Chan EM et al. WRN helicase is a synthetic lethal target in microsatellite unstable cancers. Nature 568(7753):551-556, 2019.. DOI 10.1038/s41586-019-1102-x. PMID 30971823. PMCID PMC6580861. Verified at: https://pmc.ncbi.nlm.nih.gov/articles/PMC6580861/ — evidence tier: `cell_culture`
- **weinstein2024**: Weinstein HNW et al. RPL22 is a tumor suppressor in MSI-high cancers and a splicing regulator of MDM4. Cell Reports, 2024.. DOI 10.1016/j.celrep.2024.114622. PMID 39146182. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A39146182&format=json&resultType=core&pageSize=1 — evidence tier: `cell_culture`

**Human tumour evidence:** none — `tumor_evidence` is empty by construction (no tumour cohort is analysed in this study), not by having looked and found nothing.

**Provenance:** `prov-8c66cc854541`

### 3. `RNPC3` — 2 of 3 independent evidence layers present — novelty: **UNCHECKED-NOVEL**

- **Layer composition (counted):** `crispr_dependency`, `rnai_dependency` — annotations (never counted): `lineage_robustness`: PRESENT
- **Cancer type:** MSI-high cancers (pan-cancer cell-line panel; no tumour or clinical cohort is analysed)
- **Nominal biomarker:** MSI-H / dMMR, operationalized as the Ghandi et al. 2019 CCLE computational MSI call (CCLE_MSI_call in {inferred-MSI, inferred-MSS, undetermined}).
- **Mechanistic determinant (NOT measured here):** TA-dinucleotide repeat expansion load (van Wietmarschen et al. 2020, Nature; corroborated by Picco et al. 2024). NOT measured in this study.
- **Status:** `hypothesis` — a candidate for investigation, never a finding.
- **Confidence:** `evidence-layers-2-of-3` — Mechanical restatement of evidence_layer_count: the number of INDEPENDENT pre-registered evidence layers observed PRESENT out of three (crispr_dependency, rnai_dependency, drug_sensitivity_link), under criteria frozen in the study YAML before execution (ADR-0014). lineage_robustness is displayed on every card but is NOT counted: it compares two statistics computed on the same data, cohort and arm, so it is a robustness annotation rather than independent corroboration. Not a probability, not a calibrated score, and never an LLM confidence.
- **Selectivity score:** `null` — LANTERN computes NO scalar selectivity score in Discovery Mode v1. A single number would hide which evidence layers produced it; the transparent substitute is evidence_layer_count (a count of the present INDEPENDENT layers, listed individually in evidence_layers_present_counted) together with the per-arm effect sizes and confidence intervals recorded in dependency_effect.
- **Novelty check scope:** `dossier-baseline-only (full literature agent pending)`
- **Novelty:** UNCHECKED-NOVEL means NOT CHECKED, not novel: this candidate did not match the frozen dossier baseline, and Discovery Mode v1 runs no literature search. No novelty claim is made or implied.

**Evidence layers (present AND absent, always both):**

| layer | role | status | detail |
| --- | --- | --- | --- |
| `crispr_dependency` | counted | PRESENT | lineage-adjusted moderated hit in crispr: coefficient -0.2988 [-0.3934, -0.2042] Chronos gene-effect units, q_bh 1.8e-06 (q_by 1.87e-05), n 63/727 |
| `rnai_dependency` | counted | PRESENT | Arm B - RNAi (Project DRIVE, DEMETER2 v6 D2 scores): meets every frozen support criterion |
| `drug_sensitivity_link` | counted | NOT-MEASURED | no compound in the pinned PRISM library annotates RNPC3 as a target under the frozen exact-symbol mapping rule — the library never tested this gene's pharmacology, which is an absent layer, not a negative result |
| `lineage_robustness` | annotation | PRESENT | ANNOTATION, not counted — hit under BOTH the lineage-adjusted moderated model and the naive unadjusted model, so the association does not depend on the lineage-model choice |
| `fdr_sensitivity` (BY) | annotation | PASSES | Benjamini-Yekutieli q_by 1.87e-05 vs the pre-registered sensitivity threshold 0.05 (BH primary q_bh 1.80e-06). BH is the pre-registered primary FDR and BY the pre-registered dependence-robust sensitivity (ADR-0013). A candidate that meets BH but not BY still meets the frozen candidate rule; the sensitivity result is reported here rather than left for a reader to compute. |

**Primary-arm effect (crispr, lineage-adjusted, unshrunk, Chronos gene-effect units):** coefficient -0.299 [-0.393, -0.204], moderated p 9.20e-10, q_bh 1.80e-06 (primary FDR), q_by 1.87e-05 (dependence-robust sensitivity), n 63/727.

**Human tumour evidence:** none — `tumor_evidence` is empty by construction (no tumour cohort is analysed in this study), not by having looked and found nothing.

**Provenance:** `prov-0b94b604f805`

### 4. `WDR74` — 2 of 3 independent evidence layers present — novelty: **UNCHECKED-NOVEL**

- **Layer composition (counted):** `crispr_dependency`, `rnai_dependency` — annotations (never counted): `lineage_robustness`: ABSENT
- **Cancer type:** MSI-high cancers (pan-cancer cell-line panel; no tumour or clinical cohort is analysed)
- **Nominal biomarker:** MSI-H / dMMR, operationalized as the Ghandi et al. 2019 CCLE computational MSI call (CCLE_MSI_call in {inferred-MSI, inferred-MSS, undetermined}).
- **Mechanistic determinant (NOT measured here):** TA-dinucleotide repeat expansion load (van Wietmarschen et al. 2020, Nature; corroborated by Picco et al. 2024). NOT measured in this study.
- **Status:** `hypothesis` — a candidate for investigation, never a finding.
- **Confidence:** `evidence-layers-2-of-3` — Mechanical restatement of evidence_layer_count: the number of INDEPENDENT pre-registered evidence layers observed PRESENT out of three (crispr_dependency, rnai_dependency, drug_sensitivity_link), under criteria frozen in the study YAML before execution (ADR-0014). lineage_robustness is displayed on every card but is NOT counted: it compares two statistics computed on the same data, cohort and arm, so it is a robustness annotation rather than independent corroboration. Not a probability, not a calibrated score, and never an LLM confidence.
- **Selectivity score:** `null` — LANTERN computes NO scalar selectivity score in Discovery Mode v1. A single number would hide which evidence layers produced it; the transparent substitute is evidence_layer_count (a count of the present INDEPENDENT layers, listed individually in evidence_layers_present_counted) together with the per-arm effect sizes and confidence intervals recorded in dependency_effect.
- **Novelty check scope:** `dossier-baseline-only (full literature agent pending)`
- **Novelty:** UNCHECKED-NOVEL means NOT CHECKED, not novel: this candidate did not match the frozen dossier baseline, and Discovery Mode v1 runs no literature search. No novelty claim is made or implied.

**Evidence layers (present AND absent, always both):**

| layer | role | status | detail |
| --- | --- | --- | --- |
| `crispr_dependency` | counted | PRESENT | lineage-adjusted moderated hit in crispr: coefficient -0.2442 [-0.3426, -0.1457] Chronos gene-effect units, q_bh 0.000589 (q_by 0.0061), n 63/727 |
| `rnai_dependency` | counted | PRESENT | Arm B - RNAi (Project DRIVE, DEMETER2 v6 D2 scores): meets every frozen support criterion |
| `drug_sensitivity_link` | counted | NOT-MEASURED | no compound in the pinned PRISM library annotates WDR74 as a target under the frozen exact-symbol mapping rule — the library never tested this gene's pharmacology, which is an absent layer, not a negative result |
| `lineage_robustness` | annotation | ABSENT | ANNOTATION, not counted — hit only under the lineage-adjusted model (naive mean difference -0.1926, naive q 0.0181): revealed by adjustment rather than robust to the model choice |
| `fdr_sensitivity` (BY) | annotation | PASSES | Benjamini-Yekutieli q_by 6.10e-03 vs the pre-registered sensitivity threshold 0.05 (BH primary q_bh 5.89e-04). BH is the pre-registered primary FDR and BY the pre-registered dependence-robust sensitivity (ADR-0013). A candidate that meets BH but not BY still meets the frozen candidate rule; the sensitivity result is reported here rather than left for a reader to compute. |

**Primary-arm effect (crispr, lineage-adjusted, unshrunk, Chronos gene-effect units):** coefficient -0.244 [-0.343, -0.146], moderated p 1.37e-06, q_bh 5.89e-04 (primary FDR), q_by 6.10e-03 (dependence-robust sensitivity), n 63/727.

**Human tumour evidence:** none — `tumor_evidence` is empty by construction (no tumour cohort is analysed in this study), not by having looked and found nothing.

**Provenance:** `prov-83d61bb87650`

### 5. `DHX9` — 2 of 3 independent evidence layers present — novelty: **KNOWN**

- **Layer composition (counted):** `crispr_dependency`, `rnai_dependency` — annotations (never counted): `lineage_robustness`: ABSENT
- **Cancer type:** MSI-high cancers (pan-cancer cell-line panel; no tumour or clinical cohort is analysed)
- **Nominal biomarker:** MSI-H / dMMR, operationalized as the Ghandi et al. 2019 CCLE computational MSI call (CCLE_MSI_call in {inferred-MSI, inferred-MSS, undetermined}).
- **Mechanistic determinant (NOT measured here):** TA-dinucleotide repeat expansion load (van Wietmarschen et al. 2020, Nature; corroborated by Picco et al. 2024). NOT measured in this study.
- **Status:** `hypothesis` — a candidate for investigation, never a finding.
- **Confidence:** `evidence-layers-2-of-3` — Mechanical restatement of evidence_layer_count: the number of INDEPENDENT pre-registered evidence layers observed PRESENT out of three (crispr_dependency, rnai_dependency, drug_sensitivity_link), under criteria frozen in the study YAML before execution (ADR-0014). lineage_robustness is displayed on every card but is NOT counted: it compares two statistics computed on the same data, cohort and arm, so it is a robustness annotation rather than independent corroboration. Not a probability, not a calibrated score, and never an LLM confidence.
- **Selectivity score:** `null` — LANTERN computes NO scalar selectivity score in Discovery Mode v1. A single number would hide which evidence layers produced it; the transparent substitute is evidence_layer_count (a count of the present INDEPENDENT layers, listed individually in evidence_layers_present_counted) together with the per-arm effect sizes and confidence intervals recorded in dependency_effect.
- **Novelty check scope:** `dossier-baseline-only (full literature agent pending)`
- **Novelty:** KNOWN: DHX9 is on the frozen dossier baseline as a published dependency and must not be reported as a discovery. MSI-H/dMMR tumours show strong DHX9 dependence; the tool inhibitor ATX968 gave durable responses in MSI-H/dMMR xenografts but not MSS.

**Evidence layers (present AND absent, always both):**

| layer | role | status | detail |
| --- | --- | --- | --- |
| `crispr_dependency` | counted | PRESENT | lineage-adjusted moderated hit in crispr: coefficient -0.2151 [-0.3211, -0.1092] Chronos gene-effect units, q_bh 0.00951 (q_by 0.0984), n 63/727 — DOES NOT MEET the pre-registered Benjamini-Yekutieli sensitivity at q_by < 0.05 |
| `rnai_dependency` | counted | PRESENT | Arm B - RNAi (Project DRIVE, DEMETER2 v6 D2 scores): meets every frozen support criterion |
| `drug_sensitivity_link` | counted | NOT-MEASURED | no compound in the pinned PRISM library annotates DHX9 as a target under the frozen exact-symbol mapping rule — the library never tested this gene's pharmacology, which is an absent layer, not a negative result |
| `lineage_robustness` | annotation | ABSENT | ANNOTATION, not counted — hit only under the lineage-adjusted model (naive mean difference -0.2400, naive q 0.0501): revealed by adjustment rather than robust to the model choice |
| `fdr_sensitivity` (BY) | annotation | FAILS | Benjamini-Yekutieli q_by 9.84e-02 vs the pre-registered sensitivity threshold 0.05 (BH primary q_bh 9.51e-03). BH is the pre-registered primary FDR and BY the pre-registered dependence-robust sensitivity (ADR-0013). A candidate that meets BH but not BY still meets the frozen candidate rule; the sensitivity result is reported here rather than left for a reader to compute. |

**Primary-arm effect (crispr, lineage-adjusted, unshrunk, Chronos gene-effect units):** coefficient -0.215 [-0.321, -0.109], moderated p 7.38e-05, q_bh 9.51e-03 (primary FDR), q_by 9.84e-02 (dependence-robust sensitivity), n 63/727.

**Literature support (verbatim from the frozen baseline, tiered):**

- **castro2025**: Castro J et al. A Potent, Selective, Small-Molecule Inhibitor of DHX9 Abrogates Proliferation of Microsatellite Instable Cancers with Deficient Mismatch Repair. Cancer Research, 2025.. DOI 10.1158/0008-5472.can-24-0397. PMID 39589774. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A39589774&format=json&resultType=core&pageSize=1 — evidence tier: `animal`

**Negative evidence attached to this candidate:**

- `dhx9-atx559-terminated` (tier `trial_registry_record`): ATX-559 (Accent Therapeutics, NCT06625515) was TERMINATED with 17 actual enrollment; whyStopped = "The study was terminated by sponsor based on the adverse event profile." The cautionary precedent for MSI-selective helicase-adjacent targets. Registry ids: NCT06625515. Source: docs/research/0003-discovery-mode-groundwork.md §5.6

**Human tumour evidence:** none — `tumor_evidence` is empty by construction (no tumour cohort is analysed in this study), not by having looked and found nothing.

**Provenance:** `prov-c8948cd5cb2f`

### 6. `TRNAU1AP` — 2 of 3 independent evidence layers present — novelty: **UNCHECKED-NOVEL**

- **Layer composition (counted):** `crispr_dependency`, `rnai_dependency` — annotations (never counted): `lineage_robustness`: PRESENT
- **Cancer type:** MSI-high cancers (pan-cancer cell-line panel; no tumour or clinical cohort is analysed)
- **Nominal biomarker:** MSI-H / dMMR, operationalized as the Ghandi et al. 2019 CCLE computational MSI call (CCLE_MSI_call in {inferred-MSI, inferred-MSS, undetermined}).
- **Mechanistic determinant (NOT measured here):** TA-dinucleotide repeat expansion load (van Wietmarschen et al. 2020, Nature; corroborated by Picco et al. 2024). NOT measured in this study.
- **Status:** `hypothesis` — a candidate for investigation, never a finding.
- **Confidence:** `evidence-layers-2-of-3` — Mechanical restatement of evidence_layer_count: the number of INDEPENDENT pre-registered evidence layers observed PRESENT out of three (crispr_dependency, rnai_dependency, drug_sensitivity_link), under criteria frozen in the study YAML before execution (ADR-0014). lineage_robustness is displayed on every card but is NOT counted: it compares two statistics computed on the same data, cohort and arm, so it is a robustness annotation rather than independent corroboration. Not a probability, not a calibrated score, and never an LLM confidence.
- **Selectivity score:** `null` — LANTERN computes NO scalar selectivity score in Discovery Mode v1. A single number would hide which evidence layers produced it; the transparent substitute is evidence_layer_count (a count of the present INDEPENDENT layers, listed individually in evidence_layers_present_counted) together with the per-arm effect sizes and confidence intervals recorded in dependency_effect.
- **Novelty check scope:** `dossier-baseline-only (full literature agent pending)`
- **Novelty:** UNCHECKED-NOVEL means NOT CHECKED, not novel: this candidate did not match the frozen dossier baseline, and Discovery Mode v1 runs no literature search. No novelty claim is made or implied.

**Evidence layers (present AND absent, always both):**

| layer | role | status | detail |
| --- | --- | --- | --- |
| `crispr_dependency` | counted | PRESENT | lineage-adjusted moderated hit in crispr: coefficient -0.2136 [-0.2785, -0.1487] Chronos gene-effect units, q_bh 4.74e-07 (q_by 4.91e-06), n 63/727 |
| `rnai_dependency` | counted | PRESENT | Arm B - RNAi (Project DRIVE, DEMETER2 v6 D2 scores): meets every frozen support criterion |
| `drug_sensitivity_link` | counted | NOT-MEASURED | no compound in the pinned PRISM library annotates TRNAU1AP as a target under the frozen exact-symbol mapping rule — the library never tested this gene's pharmacology, which is an absent layer, not a negative result |
| `lineage_robustness` | annotation | PRESENT | ANNOTATION, not counted — hit under BOTH the lineage-adjusted moderated model and the naive unadjusted model, so the association does not depend on the lineage-model choice |
| `fdr_sensitivity` (BY) | annotation | PASSES | Benjamini-Yekutieli q_by 4.91e-06 vs the pre-registered sensitivity threshold 0.05 (BH primary q_bh 4.74e-07). BH is the pre-registered primary FDR and BY the pre-registered dependence-robust sensitivity (ADR-0013). A candidate that meets BH but not BY still meets the frozen candidate rule; the sensitivity result is reported here rather than left for a reader to compute. |

**Primary-arm effect (crispr, lineage-adjusted, unshrunk, Chronos gene-effect units):** coefficient -0.214 [-0.278, -0.149], moderated p 1.88e-10, q_bh 4.74e-07 (primary FDR), q_by 4.91e-06 (dependence-robust sensitivity), n 63/727.

**Human tumour evidence:** none — `tumor_evidence` is empty by construction (no tumour cohort is analysed in this study), not by having looked and found nothing.

**Provenance:** `prov-5387c7ac60d6`

### 7. `HSD17B10` — 2 of 3 independent evidence layers present — novelty: **UNCHECKED-NOVEL**

- **Layer composition (counted):** `crispr_dependency`, `rnai_dependency` — annotations (never counted): `lineage_robustness`: ABSENT
- **Cancer type:** MSI-high cancers (pan-cancer cell-line panel; no tumour or clinical cohort is analysed)
- **Nominal biomarker:** MSI-H / dMMR, operationalized as the Ghandi et al. 2019 CCLE computational MSI call (CCLE_MSI_call in {inferred-MSI, inferred-MSS, undetermined}).
- **Mechanistic determinant (NOT measured here):** TA-dinucleotide repeat expansion load (van Wietmarschen et al. 2020, Nature; corroborated by Picco et al. 2024). NOT measured in this study.
- **Status:** `hypothesis` — a candidate for investigation, never a finding.
- **Confidence:** `evidence-layers-2-of-3` — Mechanical restatement of evidence_layer_count: the number of INDEPENDENT pre-registered evidence layers observed PRESENT out of three (crispr_dependency, rnai_dependency, drug_sensitivity_link), under criteria frozen in the study YAML before execution (ADR-0014). lineage_robustness is displayed on every card but is NOT counted: it compares two statistics computed on the same data, cohort and arm, so it is a robustness annotation rather than independent corroboration. Not a probability, not a calibrated score, and never an LLM confidence.
- **Selectivity score:** `null` — LANTERN computes NO scalar selectivity score in Discovery Mode v1. A single number would hide which evidence layers produced it; the transparent substitute is evidence_layer_count (a count of the present INDEPENDENT layers, listed individually in evidence_layers_present_counted) together with the per-arm effect sizes and confidence intervals recorded in dependency_effect.
- **Novelty check scope:** `dossier-baseline-only (full literature agent pending)`
- **Novelty:** UNCHECKED-NOVEL means NOT CHECKED, not novel: this candidate did not match the frozen dossier baseline, and Discovery Mode v1 runs no literature search. No novelty claim is made or implied.

**Evidence layers (present AND absent, always both):**

| layer | role | status | detail |
| --- | --- | --- | --- |
| `crispr_dependency` | counted | PRESENT | lineage-adjusted moderated hit in crispr: coefficient -0.2077 [-0.3013, -0.1140] Chronos gene-effect units, q_bh 0.00327 (q_by 0.0338), n 63/727 |
| `rnai_dependency` | counted | PRESENT | Arm B - RNAi (Project DRIVE, DEMETER2 v6 D2 scores): meets every frozen support criterion |
| `drug_sensitivity_link` | counted | NOT-MEASURED | no compound in the pinned PRISM library annotates HSD17B10 as a target under the frozen exact-symbol mapping rule — the library never tested this gene's pharmacology, which is an absent layer, not a negative result |
| `lineage_robustness` | annotation | ABSENT | ANNOTATION, not counted — hit only under the lineage-adjusted model (naive mean difference -0.1775, naive q 0.0194): revealed by adjustment rather than robust to the model choice |
| `fdr_sensitivity` (BY) | annotation | PASSES | Benjamini-Yekutieli q_by 3.38e-02 vs the pre-registered sensitivity threshold 0.05 (BH primary q_bh 3.27e-03). BH is the pre-registered primary FDR and BY the pre-registered dependence-robust sensitivity (ADR-0013). A candidate that meets BH but not BY still meets the frozen candidate rule; the sensitivity result is reported here rather than left for a reader to compute. |

**Primary-arm effect (crispr, lineage-adjusted, unshrunk, Chronos gene-effect units):** coefficient -0.208 [-0.301, -0.114], moderated p 1.52e-05, q_bh 3.27e-03 (primary FDR), q_by 3.38e-02 (dependence-robust sensitivity), n 63/727.

**Human tumour evidence:** none — `tumor_evidence` is empty by construction (no tumour cohort is analysed in this study), not by having looked and found nothing.

**Provenance:** `prov-085a0a992759`

### 8. `PELO` — 1 of 3 independent evidence layers present — novelty: **KNOWN**

- **Layer composition (counted):** `crispr_dependency` — annotations (never counted): `lineage_robustness`: PRESENT
- **Cancer type:** MSI-high cancers (pan-cancer cell-line panel; no tumour or clinical cohort is analysed)
- **Nominal biomarker:** MSI-H / dMMR, operationalized as the Ghandi et al. 2019 CCLE computational MSI call (CCLE_MSI_call in {inferred-MSI, inferred-MSS, undetermined}).
- **Mechanistic determinant (NOT measured here):** TA-dinucleotide repeat expansion load (van Wietmarschen et al. 2020, Nature; corroborated by Picco et al. 2024). NOT measured in this study.
- **Status:** `hypothesis` — a candidate for investigation, never a finding.
- **Confidence:** `evidence-layers-1-of-3` — Mechanical restatement of evidence_layer_count: the number of INDEPENDENT pre-registered evidence layers observed PRESENT out of three (crispr_dependency, rnai_dependency, drug_sensitivity_link), under criteria frozen in the study YAML before execution (ADR-0014). lineage_robustness is displayed on every card but is NOT counted: it compares two statistics computed on the same data, cohort and arm, so it is a robustness annotation rather than independent corroboration. Not a probability, not a calibrated score, and never an LLM confidence.
- **Selectivity score:** `null` — LANTERN computes NO scalar selectivity score in Discovery Mode v1. A single number would hide which evidence layers produced it; the transparent substitute is evidence_layer_count (a count of the present INDEPENDENT layers, listed individually in evidence_layers_present_counted) together with the per-arm effect sizes and confidence intervals recorded in dependency_effect.
- **Novelty check scope:** `dossier-baseline-only (full literature agent pending)`
- **Novelty:** KNOWN: PELO is on the frozen dossier baseline as a published dependency and must not be reported as a discovery. Synthetic lethal in MSI-H (via MSI-associated TTC37/SKIC3 mutations) and in biallelic 9p21.3 deletion, converging on superkiller-complex destabilization and the UPR. Identified independently by two 2025 Nature papers.

**Evidence layers (present AND absent, always both):**

| layer | role | status | detail |
| --- | --- | --- | --- |
| `crispr_dependency` | counted | PRESENT | lineage-adjusted moderated hit in crispr: coefficient -0.4965 [-0.6223, -0.3708] Chronos gene-effect units, q_bh 1.25e-10 (q_by 1.29e-09), n 63/727 |
| `rnai_dependency` | counted | NOT-MEASURED | Arm B - RNAi (Project DRIVE, DEMETER2 v6 D2 scores): absent from the drive matrix — NOT-MEASURED is an absent evidence layer, never a negative result |
| `drug_sensitivity_link` | counted | NOT-MEASURED | no compound in the pinned PRISM library annotates PELO as a target under the frozen exact-symbol mapping rule — the library never tested this gene's pharmacology, which is an absent layer, not a negative result |
| `lineage_robustness` | annotation | PRESENT | ANNOTATION, not counted — hit under BOTH the lineage-adjusted moderated model and the naive unadjusted model, so the association does not depend on the lineage-model choice |
| `fdr_sensitivity` (BY) | annotation | PASSES | Benjamini-Yekutieli q_by 1.29e-09 vs the pre-registered sensitivity threshold 0.05 (BH primary q_bh 1.25e-10). BH is the pre-registered primary FDR and BY the pre-registered dependence-robust sensitivity (ADR-0013). A candidate that meets BH but not BY still meets the frozen candidate rule; the sensitivity result is reported here rather than left for a reader to compute. |

**Primary-arm effect (crispr, lineage-adjusted, unshrunk, Chronos gene-effect units):** coefficient -0.497 [-0.622, -0.371], moderated p 2.84e-14, q_bh 1.25e-10 (primary FDR), q_by 1.29e-09 (dependence-robust sensitivity), n 63/727.

**Literature support (verbatim from the frozen baseline, tiered):**

- **borck2025**: Borck PC et al. SKI complex loss renders 9p21.3-deleted or MSI-H cancers dependent on PELO. Nature, 2025.. DOI 10.1038/s41586-024-08509-3. PMID 39910293. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A39910293&format=json&resultType=core&pageSize=1 — evidence tier: `cell_culture`
- **prindle2025**: Prindle V et al. Synthetic lethality of mRNA quality control complexes in cancer. Nature, 2025.. DOI 10.1038/s41586-024-08398-6. PMID 39910291. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A39910291&format=json&resultType=core&pageSize=1 — evidence tier: `cell_culture`

**Human tumour evidence:** none — `tumor_evidence` is empty by construction (no tumour cohort is analysed in this study), not by having looked and found nothing.

**Provenance:** `prov-f082fdb1c609`

### 9. `CDAN1` — 1 of 3 independent evidence layers present — novelty: **UNCHECKED-NOVEL**

- **Layer composition (counted):** `crispr_dependency` — annotations (never counted): `lineage_robustness`: ABSENT
- **Cancer type:** MSI-high cancers (pan-cancer cell-line panel; no tumour or clinical cohort is analysed)
- **Nominal biomarker:** MSI-H / dMMR, operationalized as the Ghandi et al. 2019 CCLE computational MSI call (CCLE_MSI_call in {inferred-MSI, inferred-MSS, undetermined}).
- **Mechanistic determinant (NOT measured here):** TA-dinucleotide repeat expansion load (van Wietmarschen et al. 2020, Nature; corroborated by Picco et al. 2024). NOT measured in this study.
- **Status:** `hypothesis` — a candidate for investigation, never a finding.
- **Confidence:** `evidence-layers-1-of-3` — Mechanical restatement of evidence_layer_count: the number of INDEPENDENT pre-registered evidence layers observed PRESENT out of three (crispr_dependency, rnai_dependency, drug_sensitivity_link), under criteria frozen in the study YAML before execution (ADR-0014). lineage_robustness is displayed on every card but is NOT counted: it compares two statistics computed on the same data, cohort and arm, so it is a robustness annotation rather than independent corroboration. Not a probability, not a calibrated score, and never an LLM confidence.
- **Selectivity score:** `null` — LANTERN computes NO scalar selectivity score in Discovery Mode v1. A single number would hide which evidence layers produced it; the transparent substitute is evidence_layer_count (a count of the present INDEPENDENT layers, listed individually in evidence_layers_present_counted) together with the per-arm effect sizes and confidence intervals recorded in dependency_effect.
- **Novelty check scope:** `dossier-baseline-only (full literature agent pending)`
- **Novelty:** UNCHECKED-NOVEL means NOT CHECKED, not novel: this candidate did not match the frozen dossier baseline, and Discovery Mode v1 runs no literature search. No novelty claim is made or implied.

**Evidence layers (present AND absent, always both):**

| layer | role | status | detail |
| --- | --- | --- | --- |
| `crispr_dependency` | counted | PRESENT | lineage-adjusted moderated hit in crispr: coefficient -0.2702 [-0.4088, -0.1316] Chronos gene-effect units, q_bh 0.0147 (q_by 0.152), n 63/727 — DOES NOT MEET the pre-registered Benjamini-Yekutieli sensitivity at q_by < 0.05 |
| `rnai_dependency` | counted | NOT-MEASURED | Arm B - RNAi (Project DRIVE, DEMETER2 v6 D2 scores): absent from the drive matrix — NOT-MEASURED is an absent evidence layer, never a negative result |
| `drug_sensitivity_link` | counted | NOT-MEASURED | no compound in the pinned PRISM library annotates CDAN1 as a target under the frozen exact-symbol mapping rule — the library never tested this gene's pharmacology, which is an absent layer, not a negative result |
| `lineage_robustness` | annotation | ABSENT | ANNOTATION, not counted — hit only under the lineage-adjusted model (naive mean difference -0.2175, naive q 0.0705): revealed by adjustment rather than robust to the model choice |
| `fdr_sensitivity` (BY) | annotation | FAILS | Benjamini-Yekutieli q_by 1.52e-01 vs the pre-registered sensitivity threshold 0.05 (BH primary q_bh 1.47e-02). BH is the pre-registered primary FDR and BY the pre-registered dependence-robust sensitivity (ADR-0013). A candidate that meets BH but not BY still meets the frozen candidate rule; the sensitivity result is reported here rather than left for a reader to compute. |

**Primary-arm effect (crispr, lineage-adjusted, unshrunk, Chronos gene-effect units):** coefficient -0.270 [-0.409, -0.132], moderated p 1.40e-04, q_bh 1.47e-02 (primary FDR), q_by 1.52e-01 (dependence-robust sensitivity), n 63/727.

**Human tumour evidence:** none — `tumor_evidence` is empty by construction (no tumour cohort is analysed in this study), not by having looked and found nothing.

**Provenance:** `prov-451dd0f81fbd`

### 10. `ESPL1` — 1 of 3 independent evidence layers present — novelty: **UNCHECKED-NOVEL**

- **Layer composition (counted):** `crispr_dependency` — annotations (never counted): `lineage_robustness`: PRESENT
- **Cancer type:** MSI-high cancers (pan-cancer cell-line panel; no tumour or clinical cohort is analysed)
- **Nominal biomarker:** MSI-H / dMMR, operationalized as the Ghandi et al. 2019 CCLE computational MSI call (CCLE_MSI_call in {inferred-MSI, inferred-MSS, undetermined}).
- **Mechanistic determinant (NOT measured here):** TA-dinucleotide repeat expansion load (van Wietmarschen et al. 2020, Nature; corroborated by Picco et al. 2024). NOT measured in this study.
- **Status:** `hypothesis` — a candidate for investigation, never a finding.
- **Confidence:** `evidence-layers-1-of-3` — Mechanical restatement of evidence_layer_count: the number of INDEPENDENT pre-registered evidence layers observed PRESENT out of three (crispr_dependency, rnai_dependency, drug_sensitivity_link), under criteria frozen in the study YAML before execution (ADR-0014). lineage_robustness is displayed on every card but is NOT counted: it compares two statistics computed on the same data, cohort and arm, so it is a robustness annotation rather than independent corroboration. Not a probability, not a calibrated score, and never an LLM confidence.
- **Selectivity score:** `null` — LANTERN computes NO scalar selectivity score in Discovery Mode v1. A single number would hide which evidence layers produced it; the transparent substitute is evidence_layer_count (a count of the present INDEPENDENT layers, listed individually in evidence_layers_present_counted) together with the per-arm effect sizes and confidence intervals recorded in dependency_effect.
- **Novelty check scope:** `dossier-baseline-only (full literature agent pending)`
- **Novelty:** UNCHECKED-NOVEL means NOT CHECKED, not novel: this candidate did not match the frozen dossier baseline, and Discovery Mode v1 runs no literature search. No novelty claim is made or implied.

**Evidence layers (present AND absent, always both):**

| layer | role | status | detail |
| --- | --- | --- | --- |
| `crispr_dependency` | counted | PRESENT | lineage-adjusted moderated hit in crispr: coefficient -0.2583 [-0.3835, -0.1330] Chronos gene-effect units, q_bh 0.00813 (q_by 0.0841), n 63/727 — DOES NOT MEET the pre-registered Benjamini-Yekutieli sensitivity at q_by < 0.05 |
| `rnai_dependency` | counted | NOT-MEASURED | Arm B - RNAi (Project DRIVE, DEMETER2 v6 D2 scores): absent from the drive matrix — NOT-MEASURED is an absent evidence layer, never a negative result |
| `drug_sensitivity_link` | counted | NOT-MEASURED | no compound in the pinned PRISM library annotates ESPL1 as a target under the frozen exact-symbol mapping rule — the library never tested this gene's pharmacology, which is an absent layer, not a negative result |
| `lineage_robustness` | annotation | PRESENT | ANNOTATION, not counted — hit under BOTH the lineage-adjusted moderated model and the naive unadjusted model, so the association does not depend on the lineage-model choice |
| `fdr_sensitivity` (BY) | annotation | FAILS | Benjamini-Yekutieli q_by 8.41e-02 vs the pre-registered sensitivity threshold 0.05 (BH primary q_bh 8.13e-03). BH is the pre-registered primary FDR and BY the pre-registered dependence-robust sensitivity (ADR-0013). A candidate that meets BH but not BY still meets the frozen candidate rule; the sensitivity result is reported here rather than left for a reader to compute. |

**Primary-arm effect (crispr, lineage-adjusted, unshrunk, Chronos gene-effect units):** coefficient -0.258 [-0.383, -0.133], moderated p 5.67e-05, q_bh 8.13e-03 (primary FDR), q_by 8.41e-02 (dependence-robust sensitivity), n 63/727.

**Human tumour evidence:** none — `tumor_evidence` is empty by construction (no tumour cohort is analysed in this study), not by having looked and found nothing.

**Provenance:** `prov-77b04a01fd91`

### 11. `PRPF39` — 1 of 3 independent evidence layers present — novelty: **UNCHECKED-NOVEL**

- **Layer composition (counted):** `crispr_dependency` — annotations (never counted): `lineage_robustness`: PRESENT
- **Cancer type:** MSI-high cancers (pan-cancer cell-line panel; no tumour or clinical cohort is analysed)
- **Nominal biomarker:** MSI-H / dMMR, operationalized as the Ghandi et al. 2019 CCLE computational MSI call (CCLE_MSI_call in {inferred-MSI, inferred-MSS, undetermined}).
- **Mechanistic determinant (NOT measured here):** TA-dinucleotide repeat expansion load (van Wietmarschen et al. 2020, Nature; corroborated by Picco et al. 2024). NOT measured in this study.
- **Status:** `hypothesis` — a candidate for investigation, never a finding.
- **Confidence:** `evidence-layers-1-of-3` — Mechanical restatement of evidence_layer_count: the number of INDEPENDENT pre-registered evidence layers observed PRESENT out of three (crispr_dependency, rnai_dependency, drug_sensitivity_link), under criteria frozen in the study YAML before execution (ADR-0014). lineage_robustness is displayed on every card but is NOT counted: it compares two statistics computed on the same data, cohort and arm, so it is a robustness annotation rather than independent corroboration. Not a probability, not a calibrated score, and never an LLM confidence.
- **Selectivity score:** `null` — LANTERN computes NO scalar selectivity score in Discovery Mode v1. A single number would hide which evidence layers produced it; the transparent substitute is evidence_layer_count (a count of the present INDEPENDENT layers, listed individually in evidence_layers_present_counted) together with the per-arm effect sizes and confidence intervals recorded in dependency_effect.
- **Novelty check scope:** `dossier-baseline-only (full literature agent pending)`
- **Novelty:** UNCHECKED-NOVEL means NOT CHECKED, not novel: this candidate did not match the frozen dossier baseline, and Discovery Mode v1 runs no literature search. No novelty claim is made or implied.

**Evidence layers (present AND absent, always both):**

| layer | role | status | detail |
| --- | --- | --- | --- |
| `crispr_dependency` | counted | PRESENT | lineage-adjusted moderated hit in crispr: coefficient -0.2465 [-0.3131, -0.1800] Chronos gene-effect units, q_bh 2.61e-09 (q_by 2.71e-08), n 63/727 |
| `rnai_dependency` | counted | NOT-MEASURED | Arm B - RNAi (Project DRIVE, DEMETER2 v6 D2 scores): absent from the drive matrix — NOT-MEASURED is an absent evidence layer, never a negative result |
| `drug_sensitivity_link` | counted | NOT-MEASURED | no compound in the pinned PRISM library annotates PRPF39 as a target under the frozen exact-symbol mapping rule — the library never tested this gene's pharmacology, which is an absent layer, not a negative result |
| `lineage_robustness` | annotation | PRESENT | ANNOTATION, not counted — hit under BOTH the lineage-adjusted moderated model and the naive unadjusted model, so the association does not depend on the lineage-model choice |
| `fdr_sensitivity` (BY) | annotation | PASSES | Benjamini-Yekutieli q_by 2.71e-08 vs the pre-registered sensitivity threshold 0.05 (BH primary q_bh 2.61e-09). BH is the pre-registered primary FDR and BY the pre-registered dependence-robust sensitivity (ADR-0013). A candidate that meets BH but not BY still meets the frozen candidate rule; the sensitivity result is reported here rather than left for a reader to compute. |

**Primary-arm effect (crispr, lineage-adjusted, unshrunk, Chronos gene-effect units):** coefficient -0.247 [-0.313, -0.180], moderated p 8.89e-13, q_bh 2.61e-09 (primary FDR), q_by 2.71e-08 (dependence-robust sensitivity), n 63/727.

**Human tumour evidence:** none — `tumor_evidence` is empty by construction (no tumour cohort is analysed in this study), not by having looked and found nothing.

**Provenance:** `prov-7d46535a0933`

### 12. `EARS2` — 1 of 3 independent evidence layers present — novelty: **UNCHECKED-NOVEL**

- **Layer composition (counted):** `crispr_dependency` — annotations (never counted): `lineage_robustness`: PRESENT
- **Cancer type:** MSI-high cancers (pan-cancer cell-line panel; no tumour or clinical cohort is analysed)
- **Nominal biomarker:** MSI-H / dMMR, operationalized as the Ghandi et al. 2019 CCLE computational MSI call (CCLE_MSI_call in {inferred-MSI, inferred-MSS, undetermined}).
- **Mechanistic determinant (NOT measured here):** TA-dinucleotide repeat expansion load (van Wietmarschen et al. 2020, Nature; corroborated by Picco et al. 2024). NOT measured in this study.
- **Status:** `hypothesis` — a candidate for investigation, never a finding.
- **Confidence:** `evidence-layers-1-of-3` — Mechanical restatement of evidence_layer_count: the number of INDEPENDENT pre-registered evidence layers observed PRESENT out of three (crispr_dependency, rnai_dependency, drug_sensitivity_link), under criteria frozen in the study YAML before execution (ADR-0014). lineage_robustness is displayed on every card but is NOT counted: it compares two statistics computed on the same data, cohort and arm, so it is a robustness annotation rather than independent corroboration. Not a probability, not a calibrated score, and never an LLM confidence.
- **Selectivity score:** `null` — LANTERN computes NO scalar selectivity score in Discovery Mode v1. A single number would hide which evidence layers produced it; the transparent substitute is evidence_layer_count (a count of the present INDEPENDENT layers, listed individually in evidence_layers_present_counted) together with the per-arm effect sizes and confidence intervals recorded in dependency_effect.
- **Novelty check scope:** `dossier-baseline-only (full literature agent pending)`
- **Novelty:** UNCHECKED-NOVEL means NOT CHECKED, not novel: this candidate did not match the frozen dossier baseline, and Discovery Mode v1 runs no literature search. No novelty claim is made or implied.

**Evidence layers (present AND absent, always both):**

| layer | role | status | detail |
| --- | --- | --- | --- |
| `crispr_dependency` | counted | PRESENT | lineage-adjusted moderated hit in crispr: coefficient -0.2197 [-0.3162, -0.1232] Chronos gene-effect units, q_bh 0.00222 (q_by 0.023), n 63/727 |
| `rnai_dependency` | counted | NOT-MEASURED | Arm B - RNAi (Project DRIVE, DEMETER2 v6 D2 scores): absent from the drive matrix — NOT-MEASURED is an absent evidence layer, never a negative result |
| `drug_sensitivity_link` | counted | NOT-MEASURED | no compound in the pinned PRISM library annotates EARS2 as a target under the frozen exact-symbol mapping rule — the library never tested this gene's pharmacology, which is an absent layer, not a negative result |
| `lineage_robustness` | annotation | PRESENT | ANNOTATION, not counted — hit under BOTH the lineage-adjusted moderated model and the naive unadjusted model, so the association does not depend on the lineage-model choice |
| `fdr_sensitivity` (BY) | annotation | PASSES | Benjamini-Yekutieli q_by 2.30e-02 vs the pre-registered sensitivity threshold 0.05 (BH primary q_bh 2.22e-03). BH is the pre-registered primary FDR and BY the pre-registered dependence-robust sensitivity (ADR-0013). A candidate that meets BH but not BY still meets the frozen candidate rule; the sensitivity result is reported here rather than left for a reader to compute. |

**Primary-arm effect (crispr, lineage-adjusted, unshrunk, Chronos gene-effect units):** coefficient -0.220 [-0.316, -0.123], moderated p 9.10e-06, q_bh 2.22e-03 (primary FDR), q_by 2.30e-02 (dependence-robust sensitivity), n 63/727.

**Human tumour evidence:** none — `tumor_evidence` is empty by construction (no tumour cohort is analysed in this study), not by having looked and found nothing.

**Provenance:** `prov-4ae97cfff587`

### 13. `PDS5A` — 1 of 3 independent evidence layers present — novelty: **UNCHECKED-NOVEL**

- **Layer composition (counted):** `crispr_dependency` — annotations (never counted): `lineage_robustness`: ABSENT
- **Cancer type:** MSI-high cancers (pan-cancer cell-line panel; no tumour or clinical cohort is analysed)
- **Nominal biomarker:** MSI-H / dMMR, operationalized as the Ghandi et al. 2019 CCLE computational MSI call (CCLE_MSI_call in {inferred-MSI, inferred-MSS, undetermined}).
- **Mechanistic determinant (NOT measured here):** TA-dinucleotide repeat expansion load (van Wietmarschen et al. 2020, Nature; corroborated by Picco et al. 2024). NOT measured in this study.
- **Status:** `hypothesis` — a candidate for investigation, never a finding.
- **Confidence:** `evidence-layers-1-of-3` — Mechanical restatement of evidence_layer_count: the number of INDEPENDENT pre-registered evidence layers observed PRESENT out of three (crispr_dependency, rnai_dependency, drug_sensitivity_link), under criteria frozen in the study YAML before execution (ADR-0014). lineage_robustness is displayed on every card but is NOT counted: it compares two statistics computed on the same data, cohort and arm, so it is a robustness annotation rather than independent corroboration. Not a probability, not a calibrated score, and never an LLM confidence.
- **Selectivity score:** `null` — LANTERN computes NO scalar selectivity score in Discovery Mode v1. A single number would hide which evidence layers produced it; the transparent substitute is evidence_layer_count (a count of the present INDEPENDENT layers, listed individually in evidence_layers_present_counted) together with the per-arm effect sizes and confidence intervals recorded in dependency_effect.
- **Novelty check scope:** `dossier-baseline-only (full literature agent pending)`
- **Novelty:** UNCHECKED-NOVEL means NOT CHECKED, not novel: this candidate did not match the frozen dossier baseline, and Discovery Mode v1 runs no literature search. No novelty claim is made or implied.

**Evidence layers (present AND absent, always both):**

| layer | role | status | detail |
| --- | --- | --- | --- |
| `crispr_dependency` | counted | PRESENT | lineage-adjusted moderated hit in crispr: coefficient -0.2068 [-0.2976, -0.1160] Chronos gene-effect units, q_bh 0.00222 (q_by 0.023), n 63/727 |
| `rnai_dependency` | counted | NOT-MEASURED | Arm B - RNAi (Project DRIVE, DEMETER2 v6 D2 scores): absent from the drive matrix — NOT-MEASURED is an absent evidence layer, never a negative result |
| `drug_sensitivity_link` | counted | NOT-MEASURED | no compound in the pinned PRISM library annotates PDS5A as a target under the frozen exact-symbol mapping rule — the library never tested this gene's pharmacology, which is an absent layer, not a negative result |
| `lineage_robustness` | annotation | ABSENT | ANNOTATION, not counted — hit only under the lineage-adjusted model (naive mean difference -0.1745, naive q 0.0678): revealed by adjustment rather than robust to the model choice |
| `fdr_sensitivity` (BY) | annotation | PASSES | Benjamini-Yekutieli q_by 2.30e-02 vs the pre-registered sensitivity threshold 0.05 (BH primary q_bh 2.22e-03). BH is the pre-registered primary FDR and BY the pre-registered dependence-robust sensitivity (ADR-0013). A candidate that meets BH but not BY still meets the frozen candidate rule; the sensitivity result is reported here rather than left for a reader to compute. |

**Primary-arm effect (crispr, lineage-adjusted, unshrunk, Chronos gene-effect units):** coefficient -0.207 [-0.298, -0.116], moderated p 8.94e-06, q_bh 2.22e-03 (primary FDR), q_by 2.30e-02 (dependence-robust sensitivity), n 63/727.

**Human tumour evidence:** none — `tumor_evidence` is empty by construction (no tumour cohort is analysed in this study), not by having looked and found nothing.

**Provenance:** `prov-d90b1c10030d`

### 14. `RPS23` — 1 of 3 independent evidence layers present — novelty: **UNCHECKED-NOVEL**

- **Layer composition (counted):** `crispr_dependency` — annotations (never counted): `lineage_robustness`: ABSENT
- **Cancer type:** MSI-high cancers (pan-cancer cell-line panel; no tumour or clinical cohort is analysed)
- **Nominal biomarker:** MSI-H / dMMR, operationalized as the Ghandi et al. 2019 CCLE computational MSI call (CCLE_MSI_call in {inferred-MSI, inferred-MSS, undetermined}).
- **Mechanistic determinant (NOT measured here):** TA-dinucleotide repeat expansion load (van Wietmarschen et al. 2020, Nature; corroborated by Picco et al. 2024). NOT measured in this study.
- **Status:** `hypothesis` — a candidate for investigation, never a finding.
- **Confidence:** `evidence-layers-1-of-3` — Mechanical restatement of evidence_layer_count: the number of INDEPENDENT pre-registered evidence layers observed PRESENT out of three (crispr_dependency, rnai_dependency, drug_sensitivity_link), under criteria frozen in the study YAML before execution (ADR-0014). lineage_robustness is displayed on every card but is NOT counted: it compares two statistics computed on the same data, cohort and arm, so it is a robustness annotation rather than independent corroboration. Not a probability, not a calibrated score, and never an LLM confidence.
- **Selectivity score:** `null` — LANTERN computes NO scalar selectivity score in Discovery Mode v1. A single number would hide which evidence layers produced it; the transparent substitute is evidence_layer_count (a count of the present INDEPENDENT layers, listed individually in evidence_layers_present_counted) together with the per-arm effect sizes and confidence intervals recorded in dependency_effect.
- **Novelty check scope:** `dossier-baseline-only (full literature agent pending)`
- **Novelty:** UNCHECKED-NOVEL means NOT CHECKED, not novel: this candidate did not match the frozen dossier baseline, and Discovery Mode v1 runs no literature search. No novelty claim is made or implied.

**Evidence layers (present AND absent, always both):**

| layer | role | status | detail |
| --- | --- | --- | --- |
| `crispr_dependency` | counted | PRESENT | lineage-adjusted moderated hit in crispr: coefficient -0.2024 [-0.2949, -0.1099] Chronos gene-effect units, q_bh 0.00401 (q_by 0.0416), n 63/727 |
| `rnai_dependency` | counted | NOT-MEASURED | Arm B - RNAi (Project DRIVE, DEMETER2 v6 D2 scores): absent from the drive matrix — NOT-MEASURED is an absent evidence layer, never a negative result |
| `drug_sensitivity_link` | counted | NOT-MEASURED | no compound in the pinned PRISM library annotates RPS23 as a target under the frozen exact-symbol mapping rule — the library never tested this gene's pharmacology, which is an absent layer, not a negative result |
| `lineage_robustness` | annotation | ABSENT | ANNOTATION, not counted — hit only under the lineage-adjusted model (naive mean difference -0.1776, naive q 0.0316): revealed by adjustment rather than robust to the model choice |
| `fdr_sensitivity` (BY) | annotation | PASSES | Benjamini-Yekutieli q_by 4.16e-02 vs the pre-registered sensitivity threshold 0.05 (BH primary q_bh 4.01e-03). BH is the pre-registered primary FDR and BY the pre-registered dependence-robust sensitivity (ADR-0013). A candidate that meets BH but not BY still meets the frozen candidate rule; the sensitivity result is reported here rather than left for a reader to compute. |

**Primary-arm effect (crispr, lineage-adjusted, unshrunk, Chronos gene-effect units):** coefficient -0.202 [-0.295, -0.110], moderated p 1.96e-05, q_bh 4.01e-03 (primary FDR), q_by 4.16e-02 (dependence-robust sensitivity), n 63/727.

**Human tumour evidence:** none — `tumor_evidence` is empty by construction (no tumour cohort is analysed in this study), not by having looked and found nothing.

**Provenance:** `prov-d2124c32a15c`

### 15. `MRPL33` — 1 of 3 independent evidence layers present — novelty: **UNCHECKED-NOVEL**

- **Layer composition (counted):** `crispr_dependency` — annotations (never counted): `lineage_robustness`: ABSENT
- **Cancer type:** MSI-high cancers (pan-cancer cell-line panel; no tumour or clinical cohort is analysed)
- **Nominal biomarker:** MSI-H / dMMR, operationalized as the Ghandi et al. 2019 CCLE computational MSI call (CCLE_MSI_call in {inferred-MSI, inferred-MSS, undetermined}).
- **Mechanistic determinant (NOT measured here):** TA-dinucleotide repeat expansion load (van Wietmarschen et al. 2020, Nature; corroborated by Picco et al. 2024). NOT measured in this study.
- **Status:** `hypothesis` — a candidate for investigation, never a finding.
- **Confidence:** `evidence-layers-1-of-3` — Mechanical restatement of evidence_layer_count: the number of INDEPENDENT pre-registered evidence layers observed PRESENT out of three (crispr_dependency, rnai_dependency, drug_sensitivity_link), under criteria frozen in the study YAML before execution (ADR-0014). lineage_robustness is displayed on every card but is NOT counted: it compares two statistics computed on the same data, cohort and arm, so it is a robustness annotation rather than independent corroboration. Not a probability, not a calibrated score, and never an LLM confidence.
- **Selectivity score:** `null` — LANTERN computes NO scalar selectivity score in Discovery Mode v1. A single number would hide which evidence layers produced it; the transparent substitute is evidence_layer_count (a count of the present INDEPENDENT layers, listed individually in evidence_layers_present_counted) together with the per-arm effect sizes and confidence intervals recorded in dependency_effect.
- **Novelty check scope:** `dossier-baseline-only (full literature agent pending)`
- **Novelty:** UNCHECKED-NOVEL means NOT CHECKED, not novel: this candidate did not match the frozen dossier baseline, and Discovery Mode v1 runs no literature search. No novelty claim is made or implied.

**Evidence layers (present AND absent, always both):**

| layer | role | status | detail |
| --- | --- | --- | --- |
| `crispr_dependency` | counted | PRESENT | lineage-adjusted moderated hit in crispr: coefficient -0.2016 [-0.3109, -0.0924] Chronos gene-effect units, q_bh 0.0234 (q_by 0.242), n 63/727 — DOES NOT MEET the pre-registered Benjamini-Yekutieli sensitivity at q_by < 0.05 |
| `rnai_dependency` | counted | NOT-MEASURED | Arm B - RNAi (Project DRIVE, DEMETER2 v6 D2 scores): absent from the drive matrix — NOT-MEASURED is an absent evidence layer, never a negative result |
| `drug_sensitivity_link` | counted | NOT-MEASURED | no compound in the pinned PRISM library annotates MRPL33 as a target under the frozen exact-symbol mapping rule — the library never tested this gene's pharmacology, which is an absent layer, not a negative result |
| `lineage_robustness` | annotation | ABSENT | ANNOTATION, not counted — hit only under the lineage-adjusted model (naive mean difference -0.1917, naive q 0.0569): revealed by adjustment rather than robust to the model choice |
| `fdr_sensitivity` (BY) | annotation | FAILS | Benjamini-Yekutieli q_by 2.42e-01 vs the pre-registered sensitivity threshold 0.05 (BH primary q_bh 2.34e-02). BH is the pre-registered primary FDR and BY the pre-registered dependence-robust sensitivity (ADR-0013). A candidate that meets BH but not BY still meets the frozen candidate rule; the sensitivity result is reported here rather than left for a reader to compute. |

**Primary-arm effect (crispr, lineage-adjusted, unshrunk, Chronos gene-effect units):** coefficient -0.202 [-0.311, -0.092], moderated p 3.11e-04, q_bh 2.34e-02 (primary FDR), q_by 2.42e-01 (dependence-robust sensitivity), n 63/727.

**Human tumour evidence:** none — `tumor_evidence` is empty by construction (no tumour cohort is analysed in this study), not by having looked and found nothing.

**Provenance:** `prov-e35e7a135e8d`

## Negative and absent evidence

Negative evidence is first-class here. Nothing in this section is a footnote, and an absent evidence layer is never reported as a null result.

**Pre-declared absent evidence (declared before execution):**

- Human tumour validation is ABSENT from this study. No GDC/TCGA or cBioPortal data is read; the GdcAdapter is still a stub. Every candidate's tumor_evidence list is empty by construction, not by finding nothing.
- Gastric MSI is pre-declared ABSENT EVIDENCE, not a null result: the dossier measured only 3 MSI gastric lines in the PRISM cell-line slice, so no standalone gastric test is attempted and none should be inferred from the pan-cancer result.
- No covariate beyond lineage is adjusted for. PRISM's own pool_id and culture-format confounder matrices (files 4 and 6 of the pinned manifest) are imported but NOT used as covariates in v1, and the dossier's MOA-level aggregation of the drug scan is not implemented.
- The dossier's rank-based PRISM statistic (median AUC difference and Cliff's delta, §3.5) is ABSENT, not null: this study declares a substitution to the lineage-adjusted moderated-t model on raw AUC (see prism.statistic_declaration), so no rank-based sensitivity analysis exists to agree or disagree with it.
- No experimental validation of any kind is performed. Every result here is computational, from cancer cell lines only.
- No novelty search is performed. Only the fixed dossier baseline is checked, so LANTERN makes no novelty claim in this study.

**Primary-arm hits disqualified by the frozen support rule (4):** measured in a support arm and failing it — reported, never dropped.

| gene | primary coefficient | primary q_bh | failed arms | reason | drug layer (evaluated anyway) |
| --- | --- | --- | --- | --- | --- |
| `ADSL` | -0.243 | 3.77e-02 | drive | moderated p 0.05 not below 0.05 | NOT-MEASURED — no compound in the pinned PRISM library annotates ADSL as a target under the frozen exact-symbol mapping rule — the library never tested this gene's pharmacology, which is an absent layer, not a negative result |
| `MDM2` | -0.213 | 3.75e-02 | drive | moderated p 0.167 not below 0.05 | ABSENT — 7 PRISM compound(s) annotate MDM2 as a target but NONE is selectively active in the biomarker-positive cohort under the frozen criteria — measured and negative, reported as such |
| `SDHC` | -0.201 | 2.22e-03 | drive | /coefficient/ 0.0966 below the frozen floor 0.1; moderated p 0.065 not below 0.05 | NOT-MEASURED — no compound in the pinned PRISM library annotates SDHC as a target under the frozen exact-symbol mapping rule — the library never tested this gene's pharmacology, which is an absent layer, not a negative result |
| `TWNK` | -0.208 | 1.60e-03 | drive | direction discordant (coefficient +0.0077); /coefficient/ 0.0077 below the frozen floor 0.1; moderated p 0.83 not below 0.05 | NOT-MEASURED — no compound in the pinned PRISM library annotates TWNK as a target under the frozen exact-symbol mapping rule — the library never tested this gene's pharmacology, which is an absent layer, not a negative result |

The drug layer is evaluated for disqualified genes too: a gene the drug screen DID measure and found non-selective is a measured negative result, and dropping it with the candidate would hide it.

**Primary-arm hits in the opposite direction (9):** genes meeting the frozen q threshold and effect floor with the SIGN opposite to the pre-registered candidate direction. They are not candidates, and they are counted and listed rather than filtered away in silence.

| gene | coefficient | direction | q_bh | q_by |
| --- | --- | --- | --- | --- |
| `COPG1` | +0.372 | positive | 3.64e-04 | 3.77e-03 |
| `LSM2` | +0.270 | positive | 3.94e-04 | 4.08e-03 |
| `EFR3A` | +0.255 | positive | 1.05e-03 | 1.08e-02 |
| `CDK2` | +0.244 | positive | 1.58e-04 | 1.64e-03 |
| `RPS6` | +0.221 | positive | 6.44e-03 | 6.67e-02 |
| `DBF4` | +0.212 | positive | 3.21e-03 | 3.32e-02 |
| `UFM1` | +0.204 | positive | 5.75e-03 | 5.95e-02 |
| `WNK1` | +0.203 | positive | 1.84e-02 | 1.91e-01 |
| `ADAR` | +0.201 | positive | 2.20e-02 | 2.27e-01 |

**Recorded negative-evidence records (carried onto the cards that cite them):**

- `wrn-no-clinical-results` (tier `trial_registry_record`): NO clinical efficacy or safety result exists in public form for any WRN inhibitor: all six registered programs carry hasResults=false, and a targeted Europe PMC search returned only reviews, med-chem and preclinical work. The correct status line is "target pharmacologically validated preclinically; clinical activity unreported". Registry ids: NCT05838768, NCT06004245, NCT06710847, NCT06898450, NCT07262619, NCT07593144. Source: docs/research/0003-discovery-mode-groundwork.md §5.2 (ClinicalTrials.gov API v2, fetched live)
- `wrn-on-target-resistance` (tier `cell_culture`): Resistance to WRN inhibitors emerges rapidly, is on-target, and clusters in the helicase domain; preprint evidence reports that single heterozygous alleles at the drug-binding site suffice to abrogate cytotoxicity. Source: docs/research/0003-discovery-mode-groundwork.md §5.4
- `dhx9-atx559-terminated` (tier `trial_registry_record`): ATX-559 (Accent Therapeutics, NCT06625515) was TERMINATED with 17 actual enrollment; whyStopped = "The study was terminated by sponsor based on the adverse event profile." The cautionary precedent for MSI-selective helicase-adjacent targets. Registry ids: NCT06625515. Source: docs/research/0003-discovery-mode-groundwork.md §5.6

**Recorded literature conflicts (LANTERN records both sides and picks neither):**

- `wrn-mus81-vs-mrn`: van Wietmarschen 2020 assigns cleavage of expanded TA repeats after WRN loss to MUS81; Ma 2026 reports the MRN complex, "rather than MUS81 or ERCC1/XPF", as the principal mediator of cruciform processing after WRN inhibition. Both were verified at abstract level. LANTERN records the conflict and resolves nothing.

## Novelty baseline (the list this scan must not 'discover')

| gene | aliases | class | citations | note |
| --- | --- | --- | --- | --- |
| `WRN` | n/a | published_dependency | chan2019, lieb2019, kategaya2019, vanwietmarschen2020, ferretti2024, baltgalvis2024, picco2024 | The flagship MSI-high synthetic-lethal dependency and LANTERN's own reproduced result (study 0001). Three independent 2019 groups plus mechanism and pharmacology papers. |
| `RPL22L1` | n/a | published_dependency | chan2019, weinstein2024 | Published as the second most significant MSI-preferential dependency (Chan 2019) and the paralog repressed by RPL22 (Weinstein 2024). It is also the second-hit control of LANTERN's own study 0001, where its reproduction outcome came out materially weaker than published. |
| `RPL22` | n/a | published_dependency | weinstein2024, osbornefrazier2026 | RPL22 frameshift is among the most frequent MSI-H mutations; loss increases MDM4 exon 6 inclusion and augments resistance to the MDM inhibitor Nutlin-3a (a documented resistance liability, not a dependency). Human tumour evidence in MLH1-deficient endometrial cancer. |
| `PELO` | n/a | published_dependency | borck2025, prindle2025 | Synthetic lethal in MSI-H (via MSI-associated TTC37/SKIC3 mutations) and in biallelic 9p21.3 deletion, converging on superkiller-complex destabilization and the UPR. Identified independently by two 2025 Nature papers. |
| `HBS1L` | n/a | published_dependency | prindle2025, borck2025 | Named by the dossier as part of the PELO-HBS1L / SKI complex synthetic lethality in the same two contexts. |
| `TTC37` | SKIC3 | published_dependency | borck2025, prindle2025 | SKI-complex subunit whose MSI-associated mutations are the route to PELO dependency in the dossier's account. |
| `DHX9` | n/a | published_dependency | castro2025 | MSI-H/dMMR tumours show strong DHX9 dependence; the tool inhibitor ATX968 gave durable responses in MSI-H/dMMR xenografts but not MSS. |
| `SMARCAL1` | n/a | published_modifier | ma2026 | Modifier of WRN dependency, not a standalone MSI dependency: depletion confers resistance to HRO761. |
| `MRE11` | n/a | published_modifier | ma2026 | MRN complex; disruption conferred profound resistance to WRN inhibition. |
| `RAD50` | n/a | published_modifier | ma2026 | MRN complex; disruption conferred profound resistance to WRN inhibition. |
| `NBN` | NBS1 | published_modifier | ma2026 | MRN complex; disruption conferred profound resistance to WRN inhibition. |
| `ATM` | n/a | published_modifier | ma2026 | ATM deficiency is a more modest resistance phenotype than MRN disruption in the same screen. |
| `PPM1D` | WIP1 | published_modifier | orcholski2026 | Checkpoint phosphatase identified as a combination vulnerability with WRN inhibition (PREPRINT evidence). |
| `MUS81` | n/a | published_modifier | vanwietmarschen2020, ma2026 | Assigned cleavage of expanded TA repeats after WRN loss by van Wietmarschen 2020; contested by Ma 2026. The conflict is recorded, not resolved. |
| `ERCC1` | n/a | published_modifier | ma2026 | Named in Ma 2026 as NOT the principal mediator of cruciform processing after WRN inhibition. |
| `ERCC4` | XPF | published_modifier | ma2026 | Named in Ma 2026 as NOT the principal mediator of cruciform processing after WRN inhibition. |
| `LIG3` | n/a | published_modifier | ma2026 | Listed by the dossier among published WRN-context modifiers, not standalone MSI dependencies. |

## Limitations

- DISCOVERY MODE OUTPUT IS A CANDIDATE LIST, NOT A FINDING. Nothing here is experimentally validated, and nothing here supports any statement about treatment for any person.
- Cancer cell lines only. Cell-line dependency is not tumour dependency, and PRISM AUC is pooled-format in vitro viability, not clinical response.
- The biomarker is a COARSE PROXY. MSI-H status stands in for the mechanistic determinant (TA-dinucleotide repeat expansion load, van Wietmarschen 2020), which is not measured here. Any card asserting "MSI-H => dependent on gene X" would over-claim relative to the primary literature, which is why nominal_biomarker and mechanistic_determinant are separate card fields.
- Cohort labels are computational MSI inferences (Ghandi 2019), not an orthogonally validated assay; their error rate propagates into every FDR reported here.
- WRN dependency is not strictly MSI-exclusive: Kim et al. 2026 (Sci Adv) report WRN as a vulnerability in ARID1A-mutated cancers. Selectivity claims in this study are relative to the MSS lines of this panel only.
- Lineage is the ONLY covariate. Mutation co-occurrence, expression, growth rate, screen batch and PRISM pool/culture format are unadjusted.
- The moderated permutation calibration runs on a seeded 500-gene subsample of each arm's family (a pinned-library runtime constraint, recorded in full above), so it measures the moderated null hit RATE at coarse resolution rather than the full-family hit count.
- The R-limma fidelity gate of ADR-0013 is still OPEN/UNVERIFIED: no R toolchain is available here, so inmoose's moderated columns rest on the exact OLS cross-check identities rather than on a reproduced R reference.
- The PRISM library contains no WRN-directed agent (zero 19Q4 compounds are annotated against WRN, MLH1, MSH2, MSH6, PMS2 or POLQ), so PRISM is an orthogonal second evidence layer here, not a restatement of the WRN axis.
- The novelty baseline is not exhaustive and no literature search is run, so UNCHECKED-NOVEL candidates may well be published elsewhere.
- Two standardized effect sizes appear in the per-arm results and must not be confused. `naive_hedges_g` belongs to the UNADJUSTED Welch scan and must never be quoted beside a lineage-adjusted coefficient; the adjusted counterpart is `adjusted_std_effect` (adjusted coefficient divided by the moderated residual SD). Neither is a Hedges' g of the adjusted model, and the dossier's adjusted-coefficient-plus-CI-plus-g triple is therefore only partly delivered.
- A column of a scan's pre-registered family whose observed rows cannot support the adjusted model is reported as UNTESTED and excluded from the BH/BY denominator. It is never counted as an association that lineage adjustment removed, because no adjusted estimate for it exists; where the only obstacle is an unobserved lineage level the design is re-levelled and the column IS fit, which is recorded per arm.

## Pre-registration status

> **PRE-REGISTRATION UNVERIFIABLE FROM VERSION CONTROL: this study contract was NOT committed when the run consumed it, so the only freezing evidence is the sha256 recorded by the run itself. That proves the run used this exact file; it does not prove the file predates the results. Commit the study YAML before citing this run.**

- Study contract: `/mnt/projects/project-lantern/lantern/studies/msi-high-discovery-001.yaml` (sha256 `aed0f4e0194447d9afb36bb7a0c6bd91c229bc765be9c4519d412167a79cf9b0`)
- Version-control status: `UNCOMMITTED` — tracked: `False`, study commit: `n/a`, uncommitted local modifications: `True`
- Repository HEAD at execution: `e9a066d5decdd79a2fe9845d0e3c9638fa87e93c`
- Run ids carry a per-CALENDAR-DAY sequence shared by every study, not a per-study counter, so gaps in a study's numbering are other studies' runs (or discarded run directories), never missing runs of this study.


## Citations

- **chan2019**: Chan EM et al. WRN helicase is a synthetic lethal target in microsatellite unstable cancers. Nature 568(7753):551-556, 2019.. DOI 10.1038/s41586-019-1102-x. PMID 30971823. PMCID PMC6580861. Verified at: https://pmc.ncbi.nlm.nih.gov/articles/PMC6580861/ — evidence tier: `cell_culture`
- **lieb2019**: Lieb S et al. Werner syndrome helicase is a selective vulnerability of microsatellite instability-high tumor cells. eLife, 2019.. DOI 10.7554/elife.43333. PMID 30910006. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A30910006&format=json&resultType=core&pageSize=1 — evidence tier: `cell_culture`
- **kategaya2019**: Kategaya L et al. Werner Syndrome Helicase Is Required for the Survival of Cancer Cells with Microsatellite Instability. iScience, 2019.. DOI 10.1016/j.isci.2019.02.006. PMID 30898619. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A30898619&format=json&resultType=core&pageSize=1 — evidence tier: `cell_culture`
- **vanwietmarschen2020**: van Wietmarschen N et al. Repeat expansions confer WRN dependence in microsatellite-unstable cancers. Nature, 2020.. DOI 10.1038/s41586-020-2769-8. PMID 32999459. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A32999459&format=json&resultType=core&pageSize=1 — evidence tier: `cell_culture` — *Source of the mechanistic_determinant field: TA-dinucleotide repeat expansions, framed by the authors as "a distinct biomarker that underlies the synthetic lethal dependence on WRN".*
- **ferretti2024**: Ferretti S et al. Discovery of WRN inhibitor HRO761 with synthetic lethality in MSI cancers. Nature, 2024.. DOI 10.1038/s41586-024-07350-y. PMID 38658754. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A38658754&format=json&resultType=core&pageSize=1 — evidence tier: `animal` — *Cell-culture AND animal (CDX/PDX) evidence; tiered at the higher of the two.*
- **baltgalvis2024**: Baltgalvis KA et al. Chemoproteomic discovery of a covalent allosteric inhibitor of WRN helicase. Nature, 2024.. DOI 10.1038/s41586-024-07318-y. PMID 38658751. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A38658751&format=json&resultType=core&pageSize=1 — evidence tier: `animal` — *Covalent allosteric inhibitor engaging cysteine C727; an Author Correction exists (PMID 38961306).*
- **picco2024**: Picco G et al. Novel WRN Helicase Inhibitors Selectively Target Microsatellite-Unstable Cancer Cells. Cancer Discovery, 2024.. DOI 10.1158/2159-8290.cd-24-0052. PMID 38587317. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A38587317&format=json&resultType=core&pageSize=1 — evidence tier: `animal`
- **weinstein2024**: Weinstein HNW et al. RPL22 is a tumor suppressor in MSI-high cancers and a splicing regulator of MDM4. Cell Reports, 2024.. DOI 10.1016/j.celrep.2024.114622. PMID 39146182. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A39146182&format=json&resultType=core&pageSize=1 — evidence tier: `cell_culture`
- **osbornefrazier2026**: Osborne-Frazier ML et al. Loss of Ribosomal Protein L22 (RPL22) Expression Identifies a Transcriptional Subset of MLH1-Deficient Endometrial Cancers With Lower Numbers of Tumor-Associated Lymphocytes. Modern Pathology, 2026.. DOI 10.1016/j.modpat.2025.100899. PMID 41005533. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A41005533&format=json&resultType=core&pageSize=1 — evidence tier: `human_observational`
- **borck2025**: Borck PC et al. SKI complex loss renders 9p21.3-deleted or MSI-H cancers dependent on PELO. Nature, 2025.. DOI 10.1038/s41586-024-08509-3. PMID 39910293. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A39910293&format=json&resultType=core&pageSize=1 — evidence tier: `cell_culture`
- **prindle2025**: Prindle V et al. Synthetic lethality of mRNA quality control complexes in cancer. Nature, 2025.. DOI 10.1038/s41586-024-08398-6. PMID 39910291. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A39910291&format=json&resultType=core&pageSize=1 — evidence tier: `cell_culture`
- **castro2025**: Castro J et al. A Potent, Selective, Small-Molecule Inhibitor of DHX9 Abrogates Proliferation of Microsatellite Instable Cancers with Deficient Mismatch Repair. Cancer Research, 2025.. DOI 10.1158/0008-5472.can-24-0397. PMID 39589774. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A39589774&format=json&resultType=core&pageSize=1 — evidence tier: `animal`
- **ma2026**: Ma T et al. CRISPR Screening Identifies SMARCAL1 and MRN as Modulators of WRN Dependency in MSI-H Colorectal Cancer. Cancer Research, 2026.. DOI 10.1158/0008-5472.can-26-1023. PMID 42484294. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A42484294&format=json&resultType=core&pageSize=1 — evidence tier: `cell_culture`
- **fowler2026**: Fowler F et al. Microsatellite Instable Cancer Cells Acquire On-target Resistance Mutations to WRN Helicase Inhibitors. Molecular Cancer Therapeutics, 2026.. DOI 10.1158/1535-7163.mct-25-0666. PMID 41656870. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A41656870&format=json&resultType=core&pageSize=1 — evidence tier: `cell_culture`
- **orcholski2026**: Orcholski ME et al. Anticipating on-target resistance to WRN inhibitors in microsatellite unstable cancers. bioRxiv, 2026. PREPRINT, not peer-reviewed.. DOI 10.64898/2026.01.22.700152. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3APPR1227970&format=json&resultType=core&pageSize=1 — evidence tier: `preprint`
- **ghandi2019**: Ghandi M et al. Next-generation characterization of the Cancer Cell Line Encyclopedia. Nature 569:503-508, 2019.. PMCID PMC6697103. Verified at: https://pmc.ncbi.nlm.nih.gov/articles/PMC6697103/ — evidence tier: `cell_culture`
- **corsello2020**: Corsello SM et al. Discovering the anti-cancer potential of non-oncology drugs by systematic viability profiling. Nature Cancer, 2020.. DOI 10.1038/s43018-019-0018-6. PMID 32613204. Verified at: https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID%3A32613204&format=json&resultType=core&pageSize=1 — evidence tier: `cell_culture` — *The title is hyphenated 'anti-cancer'; the unhyphenated spelling returns zero Europe PMC hits, so any hardcoded query must keep the hyphen.*
- **depmap-24q4**: DepMap Public 24Q4 release, Figshare article 27993248 (CC BY 4.0).. DOI 10.25452/figshare.plus.27993248.v1. Verified at: https://doi.org/10.25452/figshare.plus.27993248.v1 — evidence tier: `cell_culture`
- **demeter2-v6**: DEMETER2 data (v6), Figshare article 6025238 (CC BY 4.0); McFarland et al. 2018, Nat Commun 9:4610.. DOI 10.6084/m9.figshare.6025238.v6. Verified at: https://doi.org/10.6084/m9.figshare.6025238.v6 — evidence tier: `cell_culture`
- **prism-19q4**: PRISM Repurposing 19Q4 secondary dose-response screen, Figshare article 9393293 (CC BY 4.0).. DOI 10.6084/m9.figshare.9393293.v4. Verified at: https://doi.org/10.6084/m9.figshare.9393293.v4 — evidence tier: `cell_culture`

## Reproduction

- Command: `.venv/bin/lantern discover studies/msi-high-discovery-001.yaml`
- Run ID: `2026-08-17-msi-high-discovery-012`
- Seed: `20190411`
- Study config: `/mnt/projects/project-lantern/lantern/studies/msi-high-discovery-001.yaml` (sha256 `aed0f4e0194447d9afb36bb7a0c6bd91c229bc765be9c4519d412167a79cf9b0`)
- Frozen resolved configuration: `config.yaml` (immutable, sha256-recorded in `metadata.json`)
- Provenance chain: `provenance.json` (source_dataset -> imported_artifact -> analysis -> result -> hypothesis)
- Machine-readable results: `results/discovery.json` (schema_version 1)
- Software: inmoose 0.9.1, lantern 0.1.0, numpy 2.5.2, openpyxl 3.1.5, pandas 3.0.5, pyarrow 25.0.1, python 3.12.3, scipy 1.18.0
