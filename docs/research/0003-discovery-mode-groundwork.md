# Groundwork 0003 — Discovery Mode on MSI-high cancers

- **Document type:** planning dossier (groundwork), **not** an evidence report
- **Status:** proposed; nothing here has been executed by LANTERN
- **Date:** 2026-08-17
- **North Star fit:** MSI-high cancer — `CLAUDE.md` and [ADR-0010](../adr/0010-north-star-target-selection.md)
- **Reproduction gate:** **PASSED** (§1)

Every factual claim below is attributed to the verified research findings gathered for this dossier (four tracks: covariate statistics, PRISM, GDC/TCGA, WRN clinical landscape). `UNVERIFIED` marks are carried through verbatim. Counts quoted were measured by that research pass against public APIs and already-vendored files — **not** by a LANTERN pipeline run. This is a plan; it contains no LANTERN-computed scientific result and supports no statement about clinical efficacy, dosing, safety, or treatment.

---

## 1. Purpose and the reproduction gate

`CLAUDE.md` forbids large-scale novelty searching "until at least one meaningful published result has been successfully reproduced." That gate is **passed**. Study [0001](0001-wrn-msi-reproduction.md) (Chan et al. 2019, WRN/MSI synthetic lethality) executed as run **`2026-08-17-wrn-msi-chan2019-002`**, seed `20190411`:

| Claim | Verdict | Observed |
|---|---|---|
| WRN top MSI dependency, CRISPR arm | **REPRODUCED-DIRECTION** | rank-by-effect 1; mean diff −0.7015; Hedges' g −2.389; q 3.77e-05; n 63/727 |
| WRN top MSI dependency, DRIVE arm | **REPRODUCED-DIRECTION** | rank-by-effect 1; mean diff −0.9053; g −3.088; q 7.87e-04; n 34/327 |
| Per-line DRIVE WRN vs Chan Supp. Table 1 | **REPRODUCED-MAGNITUDE** | n 383; Pearson 1; mean abs diff 9.9e-10 |
| RPL22L1 second (CRISPR) | **ATTENUATED** | rank-by-q 19; rank-by-effect 5 |
| Lineage-restricted WRN, both arms | **REPRODUCED-DIRECTION** | CRISPR n 38/145; DRIVE n 27/61 |
| MS-deletion correlation; Behan 2019 corroboration | **UNTESTABLE** | out of pre-registered scope / not open access |

This dossier is the groundwork for what follows: the four things 0001 deliberately left out — a covariate-adjusted statistic, a drug-sensitivity layer, a human-tumor layer, and a literature/novelty baseline — with pins, protocols and guardrails fixed **before** any scan runs.

0001 also produced the measurement motivating §2: its lineage-preserving permutation null was materially hotter than the naive null — mean hits **0.01 → 0.10** (CRISPR, ~10×) and **0.02 → 0.23** (DRIVE, ~11.5×), p95 **0 → 1** in both arms. The findings explicitly corrected an earlier "~20×" characterisation to this measured ~10–11.5×. That gap is unmodelled lineage confounding; Discovery Mode cannot run on a statistic that ignores it.

---

## 2. Statistical protocol for Discovery Mode

*Input to a future **ADR-0012**, "Discovery Mode biomarker–dependency association statistics." (The findings' text names it "ADR-0011"; numbering is reconciled when the ADR is written.) Nothing here is adopted until that ADR exists.*

### 2.1 Recommended route

Per arm, per gene: `gene_effect ~ intercept + biomarker + C(OncotreeLineage)`, **biomarker term last**, fitted by OLS, then empirical-Bayes moderated *t*.

| Element | Choice | Anchor (verified) |
|---|---|---|
| Model form | OLS, biomarker last, lineage always a covariate | GDSCTools docs; Iorio 2016; Smyth 2004 (general linear model, arbitrary coefficients/contrasts) |
| Variance shrinkage | **Primary:** EB moderated *t* via pinned `inmoose==0.9.1` (`lmFit`/`eBayes`/`topTable`) | Smyth 2004; Ritchie 2015; Colange 2025 (published inmoose DE subsystem) |
| Fallback / cross-check | Vectorized `statsmodels` OLS (0.14.6); coefficients **must** match inmoose exactly — moderation touches only SE and df | Smyth 2004; Seabold & Perktold 2010 |
| Effect size | Unshrunk lineage-adjusted coefficient + 95 % CI + Hedges' g; hit = q-threshold **AND** effect floor (keeps 0001's rule) | Smyth 2004; study 0001 convention |
| FDR | **BH primary** within each (arm × biomarker) pre-registered family; **BY reported alongside** as dependence-robust sensitivity; arms never pooled | Benjamini & Hochberg 1995; Benjamini & Yekutieli 2001; `statsmodels.stats.multitest.multipletests` (`fdr_bh`, `fdr_by`) |
| Calibration | Retain the seeded **lineage-preserving permutation null** as the empirical check that adjustment removed what the permutation detected | run `2026-08-17-wrn-msi-chan2019-002` |
| Effect-size shrinkage (ash) | **Deferred** — no maintained Python port located (§2.4) | Stephens 2017 (method) |
| Regression gate | WRN must remain the top MSI dependency in **both** arms after lineage adjustment before any novel biomarker scan | Chan 2019 + study 0001 |

Compute is a non-issue. The findings' engineering assessment (their estimate, not a cited benchmark): ~800 lines × ~18k genes with ~30 lineage dummies reduces to one pseudoinverse plus a single matmul — sub-second on this workstation; genes × ~100 biomarkers is minutes. **There is no compute reason to avoid covariate adjustment.**

### 2.2 Precedents verified in the findings

**GDSC / Sanger ANOVA** — verified from GDSCTools documentation (same consortium as Iorio 2016; software citation Cokelaer 2018): default OLS `Y ~ C(tissue) + C(media) + C(MSI) + Feature`, feature always last, tissue included when >2 tissues, **Type I (sequential) sums of squares** — the feature effect is assessed *after* tissue is absorbed. BH applied globally. Role swap to note: MSI is a standing covariate there because their tests are drug-vs-feature; when MSI is the biomarker it occupies the Feature slot and tissue/media remain covariates.

**DepMap two-class comparison** — verified from the Broad's own `cdsr_models` source (`R/linear_association.R`), which carries **both** machineries: `run_lm_stats_limma` = `limma::lmFit` + `eBayes` (+ optional covariates appended to the design matrix) + `topTable`, with `logFC` renamed `EffectSize` and BH-adjusted p as `q.value`; and `lin_associations` = pairwise-complete OLS betas with a confounder matrix **projected out** of X and Y (df reduced by `ncol(W)`), BH q-values, plus `ashr::ash(..., mixcompdist="halfuniform")` giving PosteriorMean, lfsr and s-values. Corroborated by a Broad staff forum answer (2020-10-09).

The findings' takeaway: **covariate adjustment is standard practice in both reference frameworks**, and DepMap separates concerns — moderated *t* for testing, ash for effect-size ranking. `UNVERIFIED`: whether the current portal build still executes that code (the staff statement dates to 2020; a 2024 follow-up went unanswered).

### 2.3 Multiple testing under dependence

Verified from Benjamini & Yekutieli 2001 (content read from the author's own hosted PDF; projecteuclid.org was Incapsula-blocked): BH controls FDR under **positive regression dependency** on the true nulls; "for all other forms of dependency, a simple conservative modification of the procedure controls the false discovery rate" — the BY procedure. Gene–gene dependence in dependency screens is **not proven PRDS**, so BY is the honest *pre-registered* sensitivity, not a footnote. Both are one keyword apart in statsmodels.

### 2.4 Deferred and conditional

- **ash — deferred.** No maintained Python port of `ashr` located; reference implementation is R. Bounded search (WebSearch + PyPI), **not exhaustive**. Record in the ADR as rejected-for-now, not unconsidered.
- **inmoose fidelity — gated.** `inmoose.limma` is self-described as a *partial* port; fidelity to R limma was not benchmarked. The pin is conditional on a new tiny fixture test reproducing a known R `limma::eBayes` output. Until it passes, vectorized statsmodels OLS is the operative statistic.
- **MixedLM — diagnostic-only.** Feasible but slower, and neither reference framework uses random effects for tissue. Escalation criteria belong in the ADR.
- **Within-lineage stratification stays tier two.** It is Chan 2019's own confirmation pattern and already in LANTERN's falsification battery. MSI-relevant lineages (Bowel, Uterus, Esophagus/Stomach) are where moderation earns its keep — n in the tens.
- **Version drift.** `statsmodels` 0.14.6 and `inmoose` 0.9.1 (released 2026-01-21) were current at fetch time; re-check at pin time.

**ADR-worthy decisions:** (1) moderated *t* vs plain OLS as primary; (2) ash at the cost of an R dependency (recommend defer); (3) BH-per-family vs any pooled scheme for the genes × biomarkers expansion, and BY's role; (4) fixed-effect lineage vs MixedLM escalation criteria.

---

## 3. PRISM Repurposing — pin plan and honest rationale

### 3.1 Which release

Pin **PRISM Repurposing 19Q4**, Figshare article `9393293`, DOI `10.6084/m9.figshare.9393293.v4`, **CC BY 4.0** (license verified from the Figshare API). It carries the **secondary dose-response** screen — 1,448 compounds × 489 lines, 8-step 4-fold dilution from 10 µM — with per-line AUC/EC50/IC50 plus MOA/target/SMILES/phase annotation on every row.

**23Q2 and 24Q2 "Repurposing Public" are single-dose (2.5 µM) only** and cannot supply AUC. 20Q2 also has dose-response and its secondary files are *larger* than 19Q4's (290,170,269 B vs 264,340,589 B; cell-line info 84,730 B vs 40,979 B), so it may have broader coverage — but its schema match is `UNVERIFIED` (header not fetched). Choose 19Q4: it matches the published methods.

Record the dataset version as the **article DOI** (`.v4` is immutable), not a bare "19Q4" string — the pinned-anchor track of the Data Release Policy.

**Do not build against the DepMap portal API.** `depmap.org/portal/download/api/downloads` sits behind a Cloudflare Turnstile interstitial that explicitly asks not to be scraped, and FlareSolverr did **not** get through: `status: ok`, `"Challenge not detected!"`, HTTP 200, interstitial HTML passed straight through. Figshare is the canonical ungated host; `depmap.org/repurposing/` itself serves direct `ndownloader.figshare.com` links to the same files.

### 3.2 Exact six-file manifest (verified against the Figshare API)

Download via `https://ndownloader.figshare.com/files/<id>`; ≈ **268 MB** total, one time. Do not mirror whole articles (19Q4 ≈ 1.0 GB).

| # | File | File id | Bytes | md5 | Role |
|---|---|---|---|---|---|
| 1 | `secondary-screen-dose-response-curve-parameters.csv` | 20237739 | 264,340,589 | `e629b9d505ad3d6bf65fde96f1c54bee` | AUC/EC50/IC50 payload; carries `depmap_id`, `ccle_name`, `moa`, `target`, `smiles`, `phase` |
| 2 | `secondary-screen-replicate-collapsed-treatment-info.csv` | 20237763 | 3,788,355 | `54765b3639f91cede751378d694e3583` | compound → target/MOA dictionary |
| 3 | `secondary-screen-cell-line-info.csv` | 20237769 | 40,979 | `6737b4aa9fd85404fd2f0cf825b037e4` | identity + `passed_str_profiling` |
| 4 | `secondary-screen-pooling-info.csv` | 20237766 | 264,680 | `74d2e9b1d9c8a574f2a9db3bc206f397` | `pool_id` batch covariate |
| 5 | `secondary-screen-readme.txt` | 20238123 | 7,647 | `421d0bbadec381adc0d7981ee7e16bd7` | processing-provenance record — vendor it, do not paraphrase it |
| 6 | `Confounders.csv` (article `10277810`, DOI `10.6084/m9.figshare.10277810.v1`) | 18661922 | 63,420 | `98e6513e334be180a4d55dd7abd48ded` | Corsello's own culture-format/pool confounder matrix (487 lines, keyed by CCLE name) |

The findings downloaded four of these and confirmed local `md5sum` matched the API's `computed_md5` on every one — the Figshare `computed_md5` field is trustworthy for pinning.

### 3.3 Three correctness requirements (not polish)

1. **Filter on `passed_str_profiling`.** Older releases carry `originally_assigned_depmap_id` / `originally_assigned_ccle_name` for lines whose identity changed after STR profiling. Never silently fall back to the original assignment.
2. **Deduplicate `broad_id` → drug.** `broad_id` identifies a *drug-batch*, not a drug: **1,502 distinct `broad_id` for 1,448 distinct names** (measured). The collapse rule is a real decision and must be recorded in provenance.
3. **`ic50` is legitimately missing for non-responders.** Use **AUC as the primary endpoint**; never impute IC50. Honour the README's `convergence`/`r2` fit-quality fields, and make the HTS002-vs-MTS010 `screen_id` choice an explicit logged config parameter (the README notes MTS010 was *not* in the Corsello analysis yet says "use MTS010 when available").

Two parsing traps also verified: `smiles` values are sometimes comma-joined repeats of the same structure (naive `split(',')` corrupts them), and `target` is a comma-joined gene list needing explode-on-split.

### 3.4 The MSI slice, computed

The findings joined PRISM's `secondary-screen-cell-line-info.csv` against LANTERN's already-vendored Ghandi 2019 CCLE MSI calls (`data/processed/msi-labels/ghandi2019_msi_calls.parquet`):

- 588 rows / **568 distinct ACH ids** (remainder are control barcodes) — a *superset* of the 489 lines the README says were screened.
- **547 of 568 carry a call → 49 inferred-MSI, 495 inferred-MSS, 3 undetermined.**
- MSI by tissue: colorectal 15, uterus 15, ovary 7, gastric 3, prostate 3, one each in soft tissue / urinary tract / breast / skin / thyroid / lung.
- MSI vs MSS in target lineages: **colorectal 15/20, uterus 15/8 (inverted), gastric 3/18, ovary 7/30.**

**Power reading.** 49 vs 495 supports a pan-cancer MSI-vs-MSS test *with lineage adjustment*. It does **not** support a standalone gastric test at n = 3 MSI — pre-declare gastric as **absent evidence, not a null result**. Uterus being inverted means MSI and lineage are strongly entangled: an unadjusted pooled test will report lineage effects as MSI effects.

Carried caveats: 49/495 was computed over the 568-line superset, so the analyzable MSI count after restricting to lines present in the data matrix will be **lower** — recompute from the matrix before relying on the power estimate. And the labels are Ghandi's *computational inferences* ("inferred-MSI"/"inferred-MSS"), not orthogonally validated assays; using them as ground truth imports that inference's error rate into any downstream FDR.

### 3.5 First analysis design

MSI-high vs MSS differential drug sensitivity across the 1,448-compound secondary screen: per compound on **AUC**, rank-based statistic plus explicit effect size (median AUC difference and Cliff's delta), BH-FDR across compounds, then **aggregate to the MOA level** (530 distinct labels) so the readout is drug *classes* rather than single noisy compounds. Lineage-aware from the start; carry `pool_id` and culture format (files 4 and 6) as batch covariates.

### 3.6 The repurposing rationale, REFRAMED

"WRN has no inhibitor" is **false as stated** and must not appear in LANTERN output. Verified: a **clinical-stage covalent allosteric WRN inhibitor exists** — VVD-214/RO7589831 (Kikuchi 2025), preceded by the chemoproteomic discovery paper (Baltgalvis 2024). Whether any WRN inhibitor is **approved** is `UNVERIFIED` in either direction — no regulatory database was checked.

What *is* verified, by grepping the 19Q4 secondary `target` column: **zero PRISM compounds are annotated against WRN**, and zero against MLH1/MSH2/MSH6/PMS2/POLQ. DNA-damage-adjacent coverage present: CHEK1 11 compounds, TOP1 12, PARP1 7, ATR 4, WEE1 2.

So the defensible rationale is **not** "repurposing fills an empty target space." It is: *the 2019-era repurposing library contains no WRN-directed agent, so any MSI-selective hit it surfaces is mechanistically independent of the WRN axis LANTERN just reproduced.* PRISM is an orthogonal second evidence layer, not a restatement of Chan et al. Its three honest niches:

1. **Combination candidates** — agents pairable with a WRN-directed mechanism (four of six registered WRN trials pair with a PD-1 agent; §5.1).
2. **Resistance-bypass candidates** — on-target WRN resistance is fast and convergent (§5.4), so mechanistically independent MSI-selective agents have standing value.
3. **Non-WRN MSI-selective vulnerabilities** — the published space is thin (§5.6).

**Query trap.** The Corsello title is hyphenated: *"Discovering the **anti-cancer** potential of non-oncology drugs by systematic viability profiling."* The unhyphenated "anticancer" returns **0 Europe PMC hits** — any hardcoded query using it silently fails.

---

## 4. GDC / TCGA — first tumor-validation study plan

### 4.1 Access, verified live and credential-free

`GET https://api.gdc.cancer.gov/status` → `{"status":"OK","tag":"8.5.0","data_release":"Data Release 46.0 - August 10, 2026"}`. **No API key or token was sent for any query.** Project scale verified: TCGA-COAD 461 cases, READ 172, UCEC 560, STAD 443.

### 4.2 MSI labels come from open *metadata*, not downloads

`files.msi_status`, `files.msi_score` and `files.proportion_base_mismatch` are populated on **Aligned Reads BAMs (WXS/WGS)**. Across the four projects, 3,624 BAMs carry `msi_status` (facets: mss 2,931, msi 693). The BAMs are `access: "controlled"` — but **their metadata is retrievable through the open API with no auth**, which is all the label study needs. No bulk download at all.

Tool provenance, verified from GDC docs: *"The GDC adopts MSIsensor2 … uses only the tumor BAM as input, and calculates the numeric MSI score (number of msi sites / all valid sites). The MSI status of MSI … or MSS … is then determined using a MSI score cutoff value of 20%."*

MSI-flagged unique cases (deduplicated by case submitter_id; 346 file hits → 330 cases): **COAD 78, READ 9, UCEC 159, STAD 84.**

**GDC clinical fields are not a usable MSI source here** (verified by faceting `/cases`): `follow_ups.molecular_tests.mismatch_repair_mutation` is 100 % missing; `molecular_analysis_method` is mostly "not reported" (466) with only 65 `ihc` records. There is no case-level `msi_status` in the current mapping.

### 4.3 Second instrument — cBioPortal MANTIS

cBioPortal's open API (`https://www.cbioportal.org/api`, no auth) supplies per-sample **`MSI_SCORE_MANTIS`** ("suggested thresholds MSI: >0.6, Indeterminate: 0.4–0.6") alongside `MSI_SENSOR_SCORE` (MSI: >10, Indeterminate: 4–10). Coverage verified: **557 coadread / 526 ucec / 437 stad** samples. Studies: `coadread_tcga_pan_can_atlas_2018` (594 samples), `ucec_…` (529), `stad_…` (440).

Licensing: cBioPortal data are **ODC-ODbL** (attribution + share-alike) — any redistributed derived dataset must remain open under ODbL. Cite Cerami 2012 and de Bruijn 2023 plus the study. `UNVERIFIED`: the attribution of `MSI_SCORE_MANTIS` to Bonneville et al. is *inferred* from the attribute description and the study PMID list (which includes 29850653), not read from a methods statement.

### 4.4 Expression payload

Open-access **STAR - Counts** TSVs, `access = "open"`, no auth:

| Cohort | Files | Size | Primary-Tumor only |
|---|---|---|---|
| TCGA-COAD | 524 | 2.21 GB | 481 / 2.03 GB |
| TCGA-READ | 177 | 0.75 GB | 166 / 0.70 GB |
| TCGA-UCEC | 589 | 2.49 GB | 553 / 2.33 GB |
| TCGA-STAD | 448 | 1.90 GB | 412 / 1.75 GB |
| **Total** | **1,738** | **7.35 GB** | **1,612 / 6.82 GB** |
| **COAD + READ PT (study 1)** | — | — | **647 files / 2.73 GB** |

Download verified: ranged `GET /data/{file_id}` → `206 Partial Content` with `Content-MD5` **matching the metadata API's `md5sum`**. Body is a genuine `augmented_star_gene_counts.tsv`, header `# gene-model: GENCODE v36`, columns including `tpm_unstranded`. (HEAD is rejected with 400; use GET.) Case-level join verified end to end: MSI-flagged case TCGA-AD-5900 → exactly one open Primary Tumor TSV. An alternative bulk path: UCSC Xena serves one ~52 MB gzip per cohort (`TCGA-COAD.star_counts.tsv.gz`, 51,851,569 bytes); cite Goldman 2020. Xena hub terms beyond citation are `UNVERIFIED`.

### 4.5 Study design — COAD + READ first

TCGA-READ has only **9** MSI-flagged cases, too few for standalone statistics, so analyze **COAD + READ merged** (as cBioPortal's own `coadread` study does), then extend to UCEC and STAD. Proposed run: `2026-08-XX-wrn-msi-tumor-001`.

1. Promote the `GdcAdapter` stub (`src/lantern/datasets/gdc/adapter.py`, currently `StubDatasetAdapter`) to a real adapter: JSON-filter metadata client over `/files`, `/cases`, `/projects`, plus a `/data/{file_id}` downloader verifying the API `md5sum` against `Content-MD5`.
2. Pull MSI labels **twice**, from the two independent instruments, and measure concordance.
3. Download the 647 COAD+READ Primary Tumor TSVs (2.73 GB) into `data/raw` with provenance; aggregate to a genes-by-samples Parquet.
4. Test the tumor questions bearing on the WRN hypothesis: MSI prevalence vs published rates, and whether WRN is *expressed* (not lost) in MSI vs MSS tumors — with effect sizes and a label-instrument sensitivity analysis.

### 4.6 Mandatory instrument-substitution declaration

Per `CLAUDE.md` § Instrument Substitutions, the report must declare **in the claim section, not a footnote**: GDC `msi_status` is a **tumor-only MSIsensor2 binary at a 20 % msi_score cutoff**, and cBioPortal MANTIS is a continuous score with its own thresholds. **Neither is the clinical MSI-H / MSI-L / MSS PCR panel.** Both are substitutions, both must be declared, and their measured concordance reported. An undeclared substitution invalidates the study.

### 4.7 Third label source, queued

The **Cortes-Ciriano 2017** supplement is open access and verified fetchable (`.../PMC5467167/supplementaryFiles` → `application/zip`) but exceeded the findings session's 5 MB cap, so its per-sample content is `UNVERIFIED`. It is the first thing an MSI-label adapter should pull and inspect, before any conclusion is staked on a single instrument. The alternatives are not fetchable: **Bonneville 2017** is not OA in PMC (verified error response) and **Hause 2016** is not in PMC at all.

### 4.8 Operational notes

- **Pinning:** the API serves the *current* release only. Record `data_release` from `/status` plus per-file **UUID + md5sum** in provenance — file-level pinning consistent with the Data Release Policy. Historical-release retrieval was not verified; all counts and sizes above will drift.
- **Observed pitfall:** GDC facet aggregations **ignore the filter clause on the faceted field** (a project-filtered query returned buckets for all programs). Use `pagination.total` on filtered queries, never facet `doc_count`s.
- Aliquot-level multiplicity exists and per-aliquot `msi_score` values can differ; case counts above are deduplicated on case submitter_id.
- RNA-seq and WXS/WGS BAMs are controlled-access (dbGaP). This plan uses only open-tier files and open metadata; no mutation-level (MAF) access was verified.

---

## 5. WRN clinical/translational landscape and the novelty baseline

### 5.1 Six registered WRN-inhibitor programs (ClinicalTrials.gov API v2, fetched live)

| Compound | Sponsor | NCT | Phase | Status | Enrollment | Combos |
|---|---|---|---|---|---|---|
| HRO761 | Novartis | NCT05838768 | 1 | ACTIVE_NOT_RECRUITING | 123 (actual) | pembrolizumab, irinotecan |
| VVD-133214 | Vividion | NCT06004245 | 1 | RECRUITING | 280 (est.) | pembrolizumab, bevacizumab |
| GSK4418959 ("SYLVER") | GSK (collab. IDEAYA) | NCT06710847 | 1/2 | ACTIVE_NOT_RECRUITING | 14 (actual) | PD-1 inhibitor |
| NDI-219216 | Nimbus Wadjet | NCT06898450 | 1/2 | RECRUITING | 134 (est.) | monotherapy only |
| EIK1005 | Eikon (collab. MSD) | NCT07262619 | 1/2 | RECRUITING | 160 (est.) | pembrolizumab |
| FS-207 | Foresight Therapeutics | NCT07593144 | 1a/1b | NOT_YET_RECRUITING | 156 (est.) | monotherapy only |

### 5.2 The load-bearing negative finding

**No clinical efficacy or safety results exist in public form for any WRN inhibitor.** `hasResults=false` on **all six** trials (verified), and a targeted Europe PMC search returned only reviews, med-chem papers and preclinical work — **no primary clinical-outcome publication** (verified within the limits of those queries).

Attach this as **first-class negative evidence** on every WRN hypothesis card, with the six registry fetches as provenance. The correct status line: *"target pharmacologically validated preclinically; clinical activity unreported."* Every available efficacy statement about WRN inhibitors is **cell-culture or animal** evidence.

Two registry facts reported without interpretation: GSK4418959 shows **14 actual** enrollment for a Phase 1/2 with status ACTIVE_NOT_RECRUITING and an empty `whyStopped`; and Fowler et al. 2026 state "at least five phase I clinical trials" while six programs were located. The CTG search was keyword-based and is **not guaranteed exhaustive**.

### 5.3 The two 2024 Nature pharmacology primaries

- **Ferretti 2024 (HRO761).** Allosteric inhibitor binding the D1/D2 helicase-domain interface, locking WRN inactive; selective DNA damage and growth inhibition in MSI cells, **p53-independent**; induced WRN degradation in MSI but not MSS cells; oral dosing gave dose-dependent in vivo DNA damage and tumour growth inhibition in MSI CDX and PDX models. Names NCT05838768. Tier: **cell culture + animal**.
- **Baltgalvis 2024 (VVD-133214).** Chemoproteomics-derived **covalent allosteric** inhibitor engaging **cysteine C727**; binds cooperatively with nucleotide, causing widespread dsDNA breaks and death in MSI-H but not MSS cells; tumour regression in MSI-H CRC lines and PDX models; circumvents ATP-cofactor competition. Tier: **cell culture + animal**. An Author Correction exists (PMID 38961306).

**Identity ambiguity to preserve, not resolve.** Kikuchi 2025 names the clinical-stage compound "VVD-214/RO7589831", while NCT06004245 lists "VVD-133214" with no `otherNames`, and a CTG query for "VVD-214 OR RO7589831" returned **0 studies**. Whether these are the same molecule is `UNVERIFIED`. **Do not merge the identifiers** — hold both with an `identity_unverified` flag. This is the class of error that quietly corrupts a compound-mapping layer.

Also verified: **Picco 2024** (Cancer Discovery) base-editing mapped the WRN helicase domain as the primary drug target, linked **TA-repeat expansions and mismatch-repair alterations** to compound activity, and confirmed efficacy in **immunotherapy-resistant** organoids and PDX models.

### 5.4 Resistance literature

Peer-reviewed:

- **Fowler 2026** (Mol Cancer Ther): "rapid emergence of resistance both in vitro and in vivo," with **clustered mutations within the WRN helicase domain**. Most conferred broad cross-resistance; **L528S, C727R and F730L** showed selectivity between chemical scaffolds. Notes dMMR tumours "can sample increased fitness landscapes owing to a higher mutational burden."
- **Ma 2026** (Cancer Research): genome-wide CRISPR screens ± HRO761 identify **SMARCAL1** as a key modulator — depletion confers **resistance**, requiring ATPase/translocase activity; **MRN complex disruption conferred profound resistance**; ATM deficiency a more modest phenotype. Validated with the structurally distinct VVD-214.

Preprints — **not peer-reviewed**, tiered below the two above:

- **Picco 2025** (bioRxiv): WRN knockout screens "did not identify bypass mechanisms, underscoring WRN's essential, non-redundant function in MSI cells" — a meaningfully *favourable* negative result; on-target mutations drive acquired resistance, mitigated by combination with standard chemotherapies.
- **Orcholski 2026** (bioRxiv): base editing + deep mutational scanning against HRO761 and VVD-214 — **single heterozygous alleles at the drug-binding site suffice** to abrogate cytotoxicity; resistance profiles diverge between the two drugs; NHEJ factors and checkpoint phosphatase **WIP1** identified as combination vulnerabilities.
- **Zhou 2026** (bioRxiv): ten resistance models across three MSI-H lines — **HRO761 (non-covalent) resistance clustered at G729/F730/I852; VVD-214 (covalent) at E846**; "functional orthogonality" enabling a 7-day alternating regimen that delayed xenograft regrowth; **F730L** is a cross-resistant bottleneck.

**Synthesis (the findings'):** resistance is on-target, fast, and largely predictable — but divergent per-chemotype spectra are a genuine opportunity (switching/alternating), not purely a liability.

**Open literature conflict — record, do not resolve.** van Wietmarschen 2020 assigns cleavage of expanded TA repeats after WRN loss to **MUS81**; Ma 2026 reports the **MRN complex, "rather than MUS81 or ERCC1/XPF"**, as the principal mediator of cruciform processing after WRN inhibition. Both verified from abstracts. This belongs in `literature_conflicts`; LANTERN must not silently pick one.

`UNVERIFIED`: **reversibility** as a liability of WRN inhibition. Only the chemistry is verified — HRO761 non-covalent/allosteric, VVD-214/VVD-133214 covalent at C727. No fetched source treats reversibility per se as a documented liability. Do not assert it.

### 5.5 The biomarker caveat — MSI-H is a proxy label

**van Wietmarschen 2020** (Nature): TA-dinucleotide repeats undergo **large-scale expansions** in MSI cells (distinct from the few-nucleotide indels usually described); expanded TA repeats form non-B DNA that stalls forks, activates ATR, and requires WRN unwinding. Framed explicitly as "a distinct biomarker that underlies the synthetic lethal dependence on WRN." Picco 2024 independently ties compound activity to TA-repeat expansion load.

**Implication for the whole MSI-H program:** MSI-H status is a **coarse proxy** for the actual dependency determinant. Any card asserting "MSI-H ⇒ WRN-dependent" over-claims relative to the primary literature. Encode this as a **card-level field, not prose** — `nominal_biomarker` (MSI-H/dMMR) distinct from `mechanistic_determinant` (TA-dinucleotide repeat expansion load) — so no LANTERN output can assert the unqualified form.

A second boundary on selectivity: **Kim 2026** (Sci Adv) reports WRN as a vulnerability in **ARID1A-mutated** cancers, with defective Chk1 signalling and compensatory Chk2 activation, validated in CDX and PDX. WRN dependency is therefore **not strictly MSI-exclusive** — directly relevant to the endometrial arm, where ARID1A mutation is common, and to any selectivity claim.

### 5.6 Post-2019 MSI-dependency novelty baseline

The list Discovery Mode **must not "discover."**

| Target | Evidence | Cautionary note |
|---|---|---|
| **PELO** | Borck 2025 (Nature): DepMap CRISPR identifies PELO synthetic lethal in biallelic 9p21.3 deletion (via FOCAD loss) and **MSI-H (via MSI-associated TTC37/SKIC3 mutations)**, converging on superkiller-complex destabilization → UPR. Prindle 2025 (Nature): independent identification of **PELO-HBS1L / SKI complex** synthetic lethality in the same two contexts via IRE1-driven UPR. | No PELO-directed clinical trial found (CTG query returned 0). |
| **DHX9** | Castro 2025 (Cancer Research): MSI-H/dMMR tumours show strong DHX9 dependence; tool inhibitor ATX968 gave durable responses in MSI-H/dMMR xenografts but not MSS. | **ATX-559 (Accent Therapeutics), NCT06625515: TERMINATED, 17 actual enrollment, `whyStopped` = "The study was terminated by sponsor based on the adverse event profile."** First-class negative evidence and the cautionary precedent for MSI-selective helicase-adjacent targets. |
| **RPL22 / RPL22L1 axis** | Weinstein 2024 (Cell Reports): RPL22 frameshift among the most frequent MSI-H mutations; RPL22 loss increases **MDM4 exon 6 inclusion**, raises proliferation, and **augments resistance to the MDM inhibitor Nutlin-3a**; RPL22 represses its paralog RPL22L1. Osborne-Frazier 2026 (Mod Pathol): human tumour evidence — RPL22 protein loss marks an MLH1-deficient endometrial subset with lower β-2 microglobulin, absent immune-activation pathways and fewer CD8+ TILs. | Implies both a paralog-dependency candidate and a documented *resistance* liability for MDM-directed agents in this genotype. RPL22L1 is also LANTERN's ATTENUATED control from study 0001. |

**Modifiers, not standalone dependencies — do not nominate as novel:** SMARCAL1, MRE11/RAD50/NBS1, ATM, NHEJ factors, WIP1/PPM1D, LIG3, MUS81 — all already published in the WRN context.

**This baseline is NOT exhaustive.** The findings' broad Europe PMC queries returned hit counts of 873 and 846 and only top-ranked results were reviewed. Discovery Mode must re-run a systematic novelty check before *any* novelty claim; this list is a floor, not a ceiling.

### 5.7 Recommended `evidence_tier` enum for literature cards

```text
cell_culture | animal | human_observational | clinical_trial_result
            | trial_registry_record | review_commentary | preprint
```

Three distinctions this source material proved **load-bearing**:

1. **`trial_registry_record` must be separate from `clinical_trial_result`.** All six WRN trials are registry records with `hasResults=false`. Treating a registered NCT as clinical evidence is the single most likely way LANTERN over-claims.
2. **`preprint` must be separate from peer-reviewed.** Three of the five strongest resistance sources are bioRxiv preprints.
3. **`review_commentary` must never satisfy an evidence layer alone** — already `CLAUDE.md` policy; the enum makes it mechanical.

**Seed card set, pre-tiered:** Chan 2019 / Lieb 2019 / Kategaya 2019 (genetic, cell culture — three independent groups, so the reproduction does not rest on one paper); van Wietmarschen 2020 (mechanism + true biomarker); Ferretti 2024 and Baltgalvis 2024 (pharmacological validation, cell + animal); Picco 2024; Fowler 2026 and Ma 2026 (peer-reviewed resistance); the three 2026 preprints; Morales-Juarez 2022 (review, tiered as such). The one available `clinical_trial_result`-tier card in this space is KEYNOTE-177 (Andre 2020, NCT02563002: PFS 16.5 vs 8.2 months, HR 0.60 [95 % CI 0.45–0.80], ORR 43.8 % vs 33.1 %) — recorded as context for what the MSI-H clinical landscape already contains, with no comparative or therapeutic inference drawn here.

**Negative-evidence fields to populate now:** the zero-clinical-results finding (§5.2); rapid on-target resistance with single-allele sufficiency (§5.4); the ATX-559 termination (§5.6); the MUS81-vs-MRN conflict (§5.4).

---

## 6. Proposed next milestones, in order

1. Write **ADR-0012** adopting the §2 protocol (OLS + lineage covariates + EB moderation, BH primary / BY sensitivity, ash deferred, MixedLM diagnostic-only).
2. Add the **inmoose fixture test** reproducing a known R `limma::eBayes` output; the pin is not accepted until it passes.
3. **Re-run the WRN benchmark under the lineage-adjusted model** as the regression gate — WRN must remain rank 1 in both arms before any scan.
4. Ship the **literature evidence-card schema** with the `evidence_tier` enum, `nominal_biomarker`/`mechanistic_determinant` fields, and `identity_unverified` flag.
5. **Seed the WRN card set** (§5.7) and populate the four negative-evidence entries as first-class records.
6. Build the **PRISM adapter** against the 19Q4 six-file pin, with the three correctness requirements enforced in code and recorded in provenance.
7. Run the **PRISM MSI-vs-MSS AUC scan** with lineage and pool/culture covariates, MOA-level aggregation, and gastric pre-declared as absent evidence.
8. Promote the **`GdcAdapter`** stub to a real metadata client + md5-verifying downloader, pinning `data_release` plus per-file UUID/md5.
9. Pull **both MSI instruments** (GDC MSIsensor2, cBioPortal MANTIS), measure concordance, declare the substitution in the claim section.
10. Execute the **COAD+READ tumor-validation run** (647 STAR counts TSVs, 2.73 GB): MSI prevalence vs published rates, WRN expression MSI vs MSS, with label-instrument sensitivity.
11. Inspect the **Cortes-Ciriano supplement** as the third MSI label source before staking any conclusion on a single instrument.
12. **Q1 —** quantify whether TA-repeat expansion load outperforms MSI-H status as a predictor of WRN dependency across the DepMap panel (cheapest, strongest positive control, feeds Q2 and Q3).
13. **Q2 —** test whether WRN dependency is preserved, lost or enhanced in immune-evasion genotypes (B2M, JAK1/2, HLA, RPL22), where a negative result is as valuable as a positive one.
14. **Q3 —** run the systematic FDR-controlled MSI-selective dependency scan, using WRN/PELO/DHX9 as positive controls and the §5.6 baseline plus modifier list as the novelty filter.

---

## 7. Verified citations

Every entry is reproduced from the findings' `citations` arrays. Nothing is cited from memory.

### Statistical method and multiple testing

| Citation | IDs | OA | Verified at |
|---|---|---|---|
| Smyth GK, "Linear models and empirical Bayes methods for assessing differential expression in microarray experiments," *Statistical Applications in Genetics and Molecular Biology*, 2004 | DOI `10.2202/1544-6115.1027`; PMID 16646809 | no | Europe PMC REST `EXT_ID:16646809` (`resultType=core`) |
| Ritchie ME, "limma powers differential expression analyses for RNA-sequencing and microarray studies," *Nucleic Acids Research*, 2015 | DOI `10.1093/nar/gkv007`; PMID 25605792 | yes | Europe PMC REST title search |
| Colange M, "Differential expression analysis with inmoose, the integrated multi-omic open-source environment in Python," *BMC Bioinformatics*, 2025 | DOI `10.1186/s12859-025-06180-7`; PMID 40551108 | yes | Europe PMC REST DOI query |
| Seabold S, "statsmodels: Econometric and statistical modeling with python," *Proceedings of the 9th Python in Science Conference*, 2010 | — | — | <https://www.statsmodels.org/stable/index.html> |
| Iorio F, "A Landscape of Pharmacogenomic Interactions in Cancer," *Cell*, 2016 | DOI `10.1016/j.cell.2016.06.017`; PMID 27397505 | yes | Europe PMC REST title search |
| Cokelaer T, "GDSCTools for mining pharmacogenomic interactions in cancer," *Bioinformatics*, 2018 | DOI `10.1093/bioinformatics/btx744`; PMID 29186349 | yes | Europe PMC REST title search |
| Benjamini Y, "Controlling the False Discovery Rate: A Practical and Powerful Approach to Multiple Testing," *Journal of the Royal Statistical Society: Series B*, 1995 | DOI `10.1111/j.2517-6161.1995.tb02031.x` | — | <https://api.crossref.org/works/10.1111/j.2517-6161.1995.tb02031.x> |
| Benjamini Y, "The control of the false discovery rate in multiple testing under dependency," *The Annals of Statistics*, 2001 | DOI `10.1214/aos/1013699998` | — | <http://www.math.tau.ac.il/~ybenja/MyPapers/benjamini_yekutieli_ANNSTAT2001.pdf> |
| Stephens M, "False discovery rates: a new deal," *Biostatistics*, 2017 | DOI `10.1093/biostatistics/kxw041`; PMID 27756721 | yes | Europe PMC REST title search |

### PRISM / drug sensitivity

| Citation | IDs | OA | Verified at |
|---|---|---|---|
| Corsello SM, "Discovering the anti-cancer potential of non-oncology drugs by systematic viability profiling," *Nature Cancer*, 2020 | DOI `10.1038/s43018-019-0018-6`; PMID 32613204 | no | Europe PMC REST title search |
| Broad DepMap, "PRISM Repurposing 19Q4 Dataset (Figshare, CC BY 4.0)," 2019 | DOI `10.6084/m9.figshare.9393293.v4` | yes | <https://api.figshare.com/v2/articles/9393293> |
| Broad DepMap, "PRISM Repurposing 20Q2 Dataset (Figshare, CC BY 4.0)," 2022 | DOI `10.6084/m9.figshare.20564034.v1` | yes | <https://api.figshare.com/v2/articles/20564034> |
| Broad DepMap, "Repurposing Public 24Q2 (Figshare, CC BY 4.0)," 2024 | DOI `10.6084/m9.figshare.25917643.v1` | yes | <https://api.figshare.com/v2/articles/25917643> |
| Broad DepMap, "Cell line feature sets used in Corsello et al., 2020 (Figshare, CC BY 4.0)," 2019 | DOI `10.6084/m9.figshare.10277810.v1` | yes | <https://api.figshare.com/v2/articles/10277810> |

### Tumor genomics, MSI instruments and portals

| Citation | IDs | OA | Verified at |
|---|---|---|---|
| Bonneville R, "Landscape of Microsatellite Instability Across 39 Cancer Types," *JCO Precision Oncology*, 2017 | DOI `10.1200/po.17.00073`; PMID 29850653 | **no** | Europe PMC REST title search |
| Hause RJ, "Classification and characterization of microsatellite instability across 18 cancer types," *Nature Medicine*, 2016 | DOI `10.1038/nm.4191`; PMID 27694933 | **no** | Europe PMC REST title search |
| Cortes-Ciriano I, "A molecular portrait of microsatellite instability across multiple cancers," *Nature Communications*, 2017 | DOI `10.1038/ncomms15180`; PMID 28585546 | yes | Europe PMC REST title search |
| Goldman MJ, "Visualizing and interpreting cancer genomics data via the Xena platform," *Nature Biotechnology*, 2020 | DOI `10.1038/s41587-020-0546-8`; PMID 32444850 | no | Europe PMC REST title search |
| Cerami E, "The cBio cancer genomics portal: an open platform for exploring multidimensional cancer genomics data," *Cancer Discovery*, 2012 | DOI `10.1158/2159-8290.cd-12-0095`; PMID 22588877 | no | Europe PMC REST title search |
| de Bruijn I, "Analysis and Visualization of Longitudinal Genomic and Clinical Data from the AACR Project GENIE Biopharma Collaborative in cBioPortal," *Cancer Research*, 2023 | DOI `10.1158/0008-5472.can-23-0816`; PMID 37668528 | no | Europe PMC REST title search |

### WRN — genetics, pharmacology, resistance, context

| Citation | IDs | OA | Verified at |
|---|---|---|---|
| Chan EM, "WRN helicase is a synthetic lethal target in microsatellite unstable cancers," *Nature*, 2019 | DOI `10.1038/s41586-019-1102-x`; PMID 30971823 | yes | Europe PMC REST `EXT_ID:30971823` |
| Lieb S, "Werner syndrome helicase is a selective vulnerability of microsatellite instability-high tumor cells," *eLife*, 2019 | DOI `10.7554/elife.43333`; PMID 30910006 | yes | Europe PMC REST WRN/MSI 2019 query |
| Kategaya L, "Werner Syndrome Helicase Is Required for the Survival of Cancer Cells with Microsatellite Instability," *iScience*, 2019 | DOI `10.1016/j.isci.2019.02.006`; PMID 30898619 | yes | Europe PMC REST WRN/MSI 2019 query |
| van Wietmarschen N, "Repeat expansions confer WRN dependence in microsatellite-unstable cancers," *Nature*, 2020 | DOI `10.1038/s41586-020-2769-8`; PMID 32999459 | no | Europe PMC REST `EXT_ID:32999459` |
| Ferretti S, "Discovery of WRN inhibitor HRO761 with synthetic lethality in MSI cancers," *Nature*, 2024 | DOI `10.1038/s41586-024-07350-y`; PMID 38658754 | yes | Europe PMC REST `EXT_ID:38658754` |
| Baltgalvis KA, "Chemoproteomic discovery of a covalent allosteric inhibitor of WRN helicase," *Nature*, 2024 | DOI `10.1038/s41586-024-07318-y`; PMID 38658751 | no | Europe PMC REST `EXT_ID:38658751` |
| Picco G, "Novel WRN Helicase Inhibitors Selectively Target Microsatellite-Unstable Cancer Cells," *Cancer Discovery*, 2024 | DOI `10.1158/2159-8290.cd-24-0052`; PMID 38587317 | yes | Europe PMC REST `EXT_ID:38587317` |
| Kikuchi S, "Identification of VVD-214/RO7589831, a Clinical-Stage, Covalent Allosteric Inhibitor of WRN Helicase for the Treatment of MSI-High Cancers," *Journal of Medicinal Chemistry*, 2025 | DOI `10.1021/acs.jmedchem.5c01805`; PMID 40964743 | yes | Europe PMC REST `EXT_ID:40964743` |
| Rodriguez Perez F, "WRN inhibition leads to its chromatin-associated degradation via the PIAS4-RNF4-p97/VCP axis" — **metadata only; abstract not fetched**, *Nature Communications*, 2024 | DOI `10.1038/s41467-024-50178-3`; PMID 39025847 | yes | Europe PMC REST HRO761 query |
| Fowler F, "Microsatellite Instable Cancer Cells Acquire On-target Resistance Mutations to WRN Helicase Inhibitors," *Molecular Cancer Therapeutics*, 2026 | DOI `10.1158/1535-7163.mct-25-0666`; PMID 41656870 | no | Europe PMC REST `EXT_ID:41656870` |
| Ma T, "CRISPR Screening Identifies SMARCAL1 and MRN as Modulators of WRN Dependency in MSI-H Colorectal Cancer," *Cancer Research*, 2026 | DOI `10.1158/0008-5472.can-26-1023`; PMID 42484294 | no | Europe PMC REST `EXT_ID:42484294` |
| Picco G, "On-target mutations confer resistance to WRN helicase inhibitors in Microsatellite Unstable Cancer Cells" — **PREPRINT, not peer-reviewed**, *bioRxiv*, 2025 | DOI `10.64898/2025.12.23.695783` | no | Europe PMC REST `EXT_ID:PPR1229931` |
| Orcholski ME, "Anticipating on-target resistance to WRN inhibitors in microsatellite unstable cancers" — **PREPRINT, not peer-reviewed**, *bioRxiv*, 2026 | DOI `10.64898/2026.01.22.700152` | no | Europe PMC REST `EXT_ID:PPR1227970` |
| Zhou G, "Functional orthogonality of WRN inhibitor resistance enables alternating therapy and mutation-tolerant inhibitor design in MSI-H cancers" — **PREPRINT, not peer-reviewed**, *bioRxiv*, 2026 | DOI `10.64898/2026.06.09.731233` | no | Europe PMC REST `EXT_ID:PPR1251651` |
| Morales-Juarez DA, "Clinical prospects of WRN inhibition as a treatment for MSI tumours" — **REVIEW**, *npj Precision Oncology*, 2022 | DOI `10.1038/s41698-022-00319-y`; PMID 36379964 | yes | Europe PMC REST `EXT_ID:36379964` |
| Hao S, "Targeting WRN Helicase in Microsatellite Instable Colorectal Cancer Induces Antitumor Immunity through Extrachromosomal Circular DNA Release," *Cancer Research*, 2026 | DOI `10.1158/0008-5472.can-25-3567`; PMID 42461083 | no | Europe PMC REST `EXT_ID:42461083` |
| Kim J, "Differential DNA damage response to WRN inhibition identifies a targetable vulnerability in ARID1A-mutated cancers," *Science Advances*, 2026 | DOI `10.1126/sciadv.aeb3726`; PMID 42247504 | yes | Europe PMC REST `EXT_ID:42247504` |
| Andre T, "Pembrolizumab in Microsatellite-Instability-High Advanced Colorectal Cancer (KEYNOTE-177)," *New England Journal of Medicine*, 2020 | DOI `10.1056/nejmoa2017699`; PMID 33264544 | no | Europe PMC REST `EXT_ID:33264544` |

### Non-WRN MSI-selective dependency baseline

| Citation | IDs | OA | Verified at |
|---|---|---|---|
| Borck PC, "SKI complex loss renders 9p21.3-deleted or MSI-H cancers dependent on PELO," *Nature*, 2025 | DOI `10.1038/s41586-024-08509-3`; PMID 39910293 | yes | Europe PMC REST `EXT_ID:39910293` |
| Prindle V, "Synthetic lethality of mRNA quality control complexes in cancer," *Nature*, 2025 | DOI `10.1038/s41586-024-08398-6`; PMID 39910291 | yes | Europe PMC REST `EXT_ID:39910291` |
| Castro J, "A Potent, Selective, Small-Molecule Inhibitor of DHX9 Abrogates Proliferation of Microsatellite Instable Cancers with Deficient Mismatch Repair," *Cancer Research*, 2025 | DOI `10.1158/0008-5472.can-24-0397`; PMID 39589774 | yes | Europe PMC REST `EXT_ID:39589774` |
| Weinstein HNW, "RPL22 is a tumor suppressor in MSI-high cancers and a splicing regulator of MDM4," *Cell Reports*, 2024 | DOI `10.1016/j.celrep.2024.114622`; PMID 39146182 | yes | Europe PMC REST `EXT_ID:39146182` |
| Osborne-Frazier ML, "Loss of Ribosomal Protein L22 (RPL22) Expression Identifies a Transcriptional Subset of MLH1-Deficient Endometrial Cancers With Lower Numbers of Tumor-Associated Lymphocytes," *Modern Pathology*, 2026 | DOI `10.1016/j.modpat.2025.100899`; PMID 41005533 | no | Europe PMC REST `EXT_ID:41005533` |

**Registry records** (ClinicalTrials.gov API v2, fetched live; `trial_registry_record` tier — **not** citations and **not** results): NCT05838768, NCT06004245, NCT06710847, NCT06898450, NCT07262619, NCT07593144 (WRN inhibitors, all `hasResults=false`); NCT06625515 (ATX-559, DHX9, TERMINATED); NCT02563002 (KEYNOTE-177).

---

## Appendix — `UNVERIFIED` register

Carried through exactly as the findings marked them. None may be asserted as fact; none may be dropped when this dossier is superseded.

- **DepMap portal build vs `cdsr_models`** — whether the current portal executes the inspected code; staff statement dates to 2020.
- **inmoose numerical fidelity to R limma** — not benchmarked; hence the fixture-test gate.
- **ashr Python port absence** — a bounded search (WebSearch + PyPI), not exhaustive.
- **Iorio 2016 methods text** — not re-read; the ANOVA model form was verified from GDSCTools documentation (same consortium) plus the Cokelaer 2018 citation.
- **"No PRISM release newer than 24Q2 exists"** — only that the findings' Figshare searches surfaced none; the `:author:` filter returned unrelated records.
- **20Q2 secondary dose-response schema** — header not fetched; 20Q2's files are larger than 19Q4's despite identically-worded descriptions.
- **PRISM dose-response row count (~796,000)** — an ESTIMATE extrapolated from a 400 KB mid-file range sample, not an exact line count.
- **Unresolved PRISM source discrepancies, reported as observed** — depmap.org/repurposing says the secondary screen used **499** cell lines while the README in the same file set says **489**; the 24Q2 description says 1,514 compounds (1,280+234) while its own README says 1,522 (1,280+242).
- **PRISM analyzable MSI count** — 49/495 was computed over the 568-line superset; the count after restricting to the data matrix will be lower.
- **WRN inhibitor approval status** — UNVERIFIED in either direction; no regulatory database checked. Clinical-*stage* status is verified.
- **VVD-214 / VVD-133214 identity** — UNVERIFIED. Do not merge the identifiers.
- **Reversibility as a WRN-inhibitor liability** — not corroborated by any fetched source. Do not assert it.
- **Bonneville / Hause / Cortes-Ciriano supplement contents** — not inspected; claims that they contain per-sample MSI calls remain UNVERIFIED.
- **MANTIS → Bonneville derivation chain** — inferred from the cBioPortal attribute description and study PMID list, not from a fetched methods statement.
- **UCSC Xena hub terms** beyond citing Goldman 2020.
- **GDC historical-release querying** — not verified; the API served DR 46.0 only. All GDC counts and sizes will drift.
- **The novelty baseline (§5.6)** — NOT exhaustive; 873 and 846 hits, top-ranked results only.
- **The ClinicalTrials.gov WRN program list** — keyword-derived; a trial registered without matching keywords would have been missed.
- **Abstract-level extraction** — every WRN-track paper was read at abstract level via Europe PMC, not full text. Rodriguez Perez 2024 is title/metadata only. Citation counts drift; 2026 publication years are as reported by Europe PMC metadata.
- **Everything LANTERN would compute from these plans** — no PRISM, GDC or Discovery Mode statistic here has been computed. All are UNVERIFIED until a run produces them.

---

## Safety boundary

This is a planning document for computational hypothesis generation. It records no clinical efficacy or safety result — and for WRN inhibitors specifically, **none exists in public form** (§5.2). Registry records are not results. Preclinical regression, resistance and combination findings quoted here are cell-culture or animal evidence and are labelled as such. Nothing in this dossier supports any statement about treatment for any person.
