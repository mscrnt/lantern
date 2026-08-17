# Benchmark proposal 0001 — WRN dependency in MSI cancer cell lines

- **Study slug:** `wrn-msi-chan2019`
- **Status:** Proposed benchmark for Milestone 3 (Reproduction Mode); analysis not yet executed
- **Date:** 2026-08-16
- **Target paper:** Chan EM et al., *Nature* 568(7753):551–556, 2019
- **North Star fit:** MSI-high cancer — the target disease class recorded in
  `CLAUDE.md` and [ADR-0010](../adr/0010-north-star-target-selection.md)
- **Verdict:** none yet. Verdicts are assigned only after execution, from the
  fixed vocabulary in `CLAUDE.md` § Reproduction Verdicts.

This document is the pre-registration required by `CLAUDE.md` ("Present the
proposed benchmark and supporting source before implementing the scientific
analysis"). Everything in it — cohort rules, guardrails, controls, verdict
criteria — is frozen **before** any statistic is computed. Adjusting any
threshold after seeing results would be falsification, and is forbidden.

---

## 1. The claim being reproduced

Verbatim from Chan et al. 2019, verified at
<https://pmc.ncbi.nlm.nih.gov/articles/PMC6580861/>:

> "Projects Achilles CRISPR/Cas9 and DRIVE each independently identified
> *WRN*, encoding a RecQ DNA helicase, as the top preferential dependency in
> MSI compared to MSS cell lines (*Q* values = 4.8×10⁻²⁴ and 1.5×10⁻⁴⁵,
> respectively, Fig. 1c)."

Figure 1c legend, verbatim: "Projects Achilles (*n* = 32 MSI, 412 MSS) and
DRIVE (*n* = 34 MSI, 327 MSS)." The legend also states the axes are "False
discovery rate adjusted (FDR) *Q* values (Benjamini–Hochberg method) plotted
against the mean difference of dependency scores between MSI and MSS cell
lines."

Supporting statements from the same paper, each verified in the fetched text
and each used below as a control:

| # | Statement (verified) | Role in this study |
|---|---|---|
| C1 | WRN is the **top** preferential MSI dependency in Achilles CRISPR (*Q* = 4.8×10⁻²⁴) | Primary claim, Arm A |
| C2 | WRN is the **top** preferential MSI dependency in DRIVE RNAi (*Q* = 1.5×10⁻⁴⁵) | Primary claim, Arm B |
| C3 | **RPL22L1** is the second-ranked MSI dependency | Positive control (CRISPR arm) |
| C4 | "None of the other four RecQ helicases were preferentially essential with MSI" | Negative control (BLM, RECQL, RECQL4, RECQL5) |
| C5 | Lineage-restricted comparison (colorectal, endometrial, gastric, ovarian): MSI *n* = 37 vs MSS *n* = 91, *P* = 4.2×10⁻¹³, Wilcoxon rank-sum | Lineage-restricted confirmation stage |
| C6 | 51 unique MSI and 541 unique MSS lines across both screens, exclusive of indeterminate | Cohort-scale context |
| C7 | Dependency scores normalized so 0 = median of negative-control genes, −1 = median of pan-essential genes | Interpretation scale for mean differences |
| C8 | Published method: limma linear modelling, empirical-Bayes moderated *t*-statistics, Benjamini–Hochberg *Q* values; CRISPR from the 18Q4 Avana dataset with CERES gene effects | Baseline for the declared method delta |

**No published WRN effect size exists.** Chan et al. plot the mean dependency
difference as the x-axis of Fig. 1c but state no numeric value in body text or
methods. The magnitude is therefore `UNVERIFIED`; LANTERN reports its own and
must never infer a value from the figure, and can never earn a
REPRODUCED-MAGNITUDE verdict on effect size.

---

## 2. Declared deltas

Per `CLAUDE.md` § Instrument Substitutions, every departure from the original
study is declared here, immediately after the claim — not in a footnote.

| Delta class | Arm | Description | Expected consequence |
|---|---|---|---|
| `data_version` | A (CRISPR) | Chan used DepMap **18Q4 Avana / CERES**; LANTERN uses **DepMap Public 24Q4 / Chronos** (copy-number-, scale- and screen-quality-corrected). More models, different inference algorithm. | Absolute gene-effect values differ. Ranking expected to survive; magnitude is not comparable to the paper. Quantified directly by the per-line CERES-vs-Chronos concordance check (§7). |
| `data_version` | B (RNAi) | **None.** Chan cited DEMETER2 `10.6084/m9.figshare.6025238.v4`; the `D2_DRIVE_*` files in v6 carry identical Figshare file IDs, byte sizes and md5s. LANTERN analyses the same bytes. | Arm B is a zero-data-delta reproduction. A material per-line mismatch against Chan's published `DRIVE_WRN_D2` column is a LANTERN bug, not a scientific finding. |
| `statistic` | A + B | Chan used **limma empirical-Bayes moderated *t*-statistics** + BH. LANTERN uses **Welch's two-sided unequal-variance *t*-test** + BH (`lantern.analysis.statistics`). limma shrinks each gene's variance toward a global prior; Welch does not. | Ranking expected to reproduce; exact *Q* values expected **not** to. The published *Q* is a method/data delta, **not** a verdict target. |
| `statistic` | A + B (lineage stage) | Chan's lineage-restricted comparison used **Wilcoxon rank-sum** (C5); LANTERN uses Welch. | Direction comparable; *P* values not comparable. |
| `statistic` | A + B | Chan tested the full screened gene family; LANTERN applies its own pre-registered coverage guardrails (§6) before BH. Published biomarker analyses in this field also pre-filter gene universes differently (e.g. by NormLRT). | LANTERN's FDR values are not comparable in principle to any published FDR value. Stated, not implied. |
| `scope` | A | **RECQL4 is absent** from the 24Q4 `CRISPRGeneEffect.csv` gene columns (verified). One of the four published negative controls (C4) is therefore **UNTESTABLE** in Arm A. | Reported explicitly as an untestable control, never silently dropped. Presence in Arm B is checked and reported either way. |
| `scope` | both | Microsatellite-deletion correlation (ρ = −0.74) and Behan 2019 corroboration are out of scope (§10). | Reported as untested evidence layers. |
| *(none)* | both | **MSI labels are NOT substituted.** LANTERN uses Chan's own Supplementary Table 1 `CCLE_MSI` calls — the same instrument as the paper. See §4. | No label-instrument substitution to declare. MSIsensor2 is demoted to a cross-check. |

---

## 3. Two-arm design

Chan et al.'s claim is explicitly a *two-screen* claim ("each independently
identified"). Reproducing one arm would reproduce half the claim. LANTERN runs
both, in one study, with per-arm provenance chains and per-arm verdicts.

### Arm A — CRISPR (Achilles/Chronos)

Pinned release: **DepMap Public 24Q4**, Figshare article 27993248,
DOI `10.25452/figshare.plus.27993248.v1`, CC BY 4.0. Files are on disk at
`data/raw/depmap/depmap-public-24q4/` with `RETRIEVAL.txt`, `MD5SUMS` and
`SHA256SUMS`; every md5 below matches the publisher-supplied value.

| File | Bytes | md5 | Role |
|---|---|---|---|
| `CRISPRGeneEffect.csv` | 428,678,699 | `6edf7ade09b9b34199210b559d4745d3` | Chronos gene effect; **rows = ModelID (1178), columns = `SYMBOL (entrez)` (17,916)** (format verified on the real file) |
| `Model.csv` | 645,696 | `675210d17675f3517b0ce39a3c274f16` | ModelID ↔ CCLEName bridge; `OncotreeLineage` for stratification |
| `OmicsSignatures.csv` | 131,912 | `14bdb13656a584dab52e2959a1e11c5a` | `MSIScore` (MSIsensor2), 1,929 ModelID rows — **cross-check instrument only** |
| `OmicsSomaticMutationsMatrixHotspot.csv` | 4,210,723 | `a5aeb1deef897ead3c955c372148d840` | Hotspot matrix (ModelID rows, `SYMBOL (entrez)` columns); not used for cohort definition in this study |
| `README.txt` | 43,103 | `54628c15a10b9ff6536db245cfed5231` | Authoritative per-file format documentation |

Verified gene-column presence: `WRN (7486)`, `BLM`, `RECQL`, `RECQL5`,
`RPL22L1`, `KRAS` are present. **`RECQL4` is absent** — see the `scope` delta.

Why 24Q4 rather than the newer 26Q1: 24Q4 is the newest DepMap release that is
*pinnable* (version DOI + stable auth-free URLs + publisher md5s). The
reasoning and the two-track policy are recorded in
[ADR-0008](../adr/0008-data-release-pinning.md).

### Arm B — RNAi (Project DRIVE / DEMETER2)

Pinned release: **DEMETER2 v6**, Figshare article 6025238,
DOI `10.6084/m9.figshare.6025238.v6`, CC BY 4.0. Data citation: McFarland JM
et al., *Nat Commun* 9:4610, 2018. Files on disk at `data/raw/demeter2-v6/`.

| File | Bytes | md5 | Role |
|---|---|---|---|
| `D2_DRIVE_gene_dep_scores.csv` | 58,652,780 | `69b13ed329a027cad2d28166e1af20b0` | DEMETER2 DRIVE dependency scores; **rows = genes `SYMBOL (entrez)`, columns = 397 CCLE names** (e.g. `HCT116_LARGE_INTESTINE`) — transposed relative to DepMap; the importer must transpose to lines × genes |
| `D2_DRIVE_CL_data.csv` | 43,938 | `62d90078ec8815a3a9b554496799d5fa` | Per-line DEMETER2 model parameters (QC) |
| `sample_info.csv` | 76,352 | `5e563f94ef9ba26c86bfefe9ea62eff7` | DEMETER2 cell-line metadata keyed by `CCLE_ID`; `in_DRIVE` flags the 397 columns |

`D2_combined_gene_dep_scores.csv` is **excluded by design**: it is a different
(joint Achilles+DRIVE+Marcotte) model fit and its content changed between v4
and v6. Using it would introduce both a model-scope and a data-version delta
where Arm B currently has neither.

---

## 4. MSI label instrument — original, no substitution

The instrument that assigns MSI/MSS is the single most consequential choice in
this study, because it defines both cohorts. LANTERN uses **the paper's own
labels**.

**Primary instrument — Chan et al. 2019 Supplementary Table 1.** On disk at
`data/raw/chan2019-supplements/Chan2019_Supp_Table_1.xlsx`, 246,004 bytes,
md5 `1adc34ee627e038e7c54f6cbe1f375dd`. Keyed by `CCLE_ID`. Column `CCLE_MSI`
takes values in {`MSI`, `MSS`, `indeterminate`, `NA`} with counts
**99 / 1218 / 13 / 85** over 1,415 lines. The table also carries `GDSC_MSI`
and the paper's own per-line `CRISPR_WRN_CERES` and `DRIVE_WRN_D2` values,
which power the concordance checks in §7. `NA` appears as a **literal string**
inside numeric columns — the parser must handle this defensively.

**Upstream same-instrument record — Ghandi et al. 2019 (CCLE) Supplementary
Table 7.** On disk at
`data/raw/ccle2019-supplements/Ghandi2019_Suppl_Table_7.xlsx`, 107,027 bytes,
md5 `bddcc7a1dbbf59f1e374eafeadadcfb0`. Column `CCLE.MSI.call` ∈
{`inferred-MSI`, `inferred-MSS`, `undetermined`}, **1330/1330 concordant** with
Chan's `CCLE_MSI` on the shared lines. Every row carries a `depMapID`
(`ACH-xxxxxx`), giving a direct ModelID join.

**Cross-check instrument only — MSIsensor2.** The 24Q4 `OmicsSignatures.csv`
`MSIScore` (MSIsensor2) with the commonly used `>20` cutoff is **not** used to
define cohorts. It is reported as a confusion matrix against `CCLE_MSI` at
cutoffs 10/20/30. Rationale and the demotion decision are recorded in
[ADR-0009](../adr/0009-msi-label-instrument.md).

Both supplements are NIHMS author-manuscript files behind a JavaScript
proof-of-work gate; LANTERN vendors md5-verified local copies with recorded
retrieval provenance and does **not** redistribute them.

---

## 5. Cohort construction

Frozen rules, written to the immutable run config before any statistic:

- **MSI arm:** `CCLE_MSI == 'MSI'`
- **MSS arm:** `CCLE_MSI == 'MSS'`
- **Excluded:** `indeterminate` and `NA`, with counts reported — exactly as
  the paper did ("our analysis excluded cell lines classified as
  'indeterminate'"). Excluded lines are never folded into MSS.
- **Excluded-missing:** models present in a dependency matrix but carrying no
  MSI label, and labelled lines with no dependency row. Counted and reported
  at **every** join step.

**Join strategy**

- Arm A (primary): Ghandi `depMapID` → 24Q4 `Model.ModelID`.
- Arm A (validation): Chan `CCLE_ID` → `Model.CCLEName`, cross-checked against
  the primary join. Mismatches and unmapped lines are reported explicitly, not
  silently dropped. (ACH-ID stability from 2019 to 24Q4 is expected but
  `UNVERIFIED`; this cross-join is what tests it.)
- Arm B: Chan `CCLE_ID` joins **directly** to the DRIVE column names — the
  same identifier scheme, no translation.

**Lineage values** are read from the actual `Model.csv` `OncotreeLineage`
column and the mapping to Chan's four MSI-predominant lineages (colorectal,
endometrial, gastric, ovarian) is recorded in the study config. It is never
assumed from the DepMap portal's context grouping, which is documented as in
flux.

**Known upstream anomaly to investigate and report.** Rows of Chan's
Supplementary Table 1 with a non-`NA` `CRISPR_WRN_CERES` give MSI *n* = 32
(matches Fig. 1c) but MSS *n* = **413** against the figure legend's **412**.
The DRIVE side matches exactly (34 / 327). This one-line discrepancy is
recorded here before execution, must be investigated during the run, and its
outcome appears in the report's negative/untested-evidence section whatever it
turns out to be. Neither number is assumed correct.

All LANTERN cohort sizes are `UNVERIFIED` until computed. No count in this
proposal was measured from LANTERN's own pipeline.

---

## 6. Statistics and frozen guardrails

Engine: the existing `lantern.analysis.statistics` module (Welch t-test,
Benjamini–Hochberg, effect sizes). No new statistical machinery.

Per gene, per arm, for **every tested gene** — not only hits:

- Welch two-sided *t*-test, MSI vs MSS
- Benjamini–Hochberg *q* across the full tested family for that arm; the
  family size is recorded
- mean difference in native gene-effect units, with a 95% CI
  (Welch–Satterthwaite df)
- **Cohen's d and Hedges' g** — g is the headline standardized effect given
  n_MSI ≈ 30
- n_MSI, n_MSS, mean_MSI, mean_MSS, raw *p*

Interpretation scale: dependency scores are normalized so 0 = median of
negative controls and −1 = median of pan-essential genes (C7).

### Pre-registered guardrails (frozen; never adjusted after seeing results)

| Guardrail | Value |
|---|---|
| Minimum models per arm, per gene | **10** |
| Maximum missingness, either arm | **20 %** (gene dropped above this) |
| Hit definition | **q < 0.05 AND \|mean difference\| ≥ 0.2** gene-effect units |
| Ranking | primarily by **effect size**; *q* is a secondary filter |
| Reporting | the **full** per-gene table is a run artifact, hits and non-hits alike |

These floors are LANTERN decisions, not published recommendations. They are
deliberately stricter than the lowest defensible floors in published
toolchains because LANTERN has **no covariate adjustment** — control of
confounding here is design-based only (§8, §9).

---

## 7. Per-line concordance checks (pipeline validation)

Two checks, both reported with Pearson *r*, Spearman ρ, *n*, and a scatter
figure:

1. **Arm B vs Chan's `DRIVE_WRN_D2`.** Same data version, same bytes, same
   lines. Near-perfect agreement is expected. A material mismatch means the
   LANTERN importer or join is wrong: **halt and fix**, do not report a
   scientific result over a broken pipeline. This check may earn a
   REPRODUCED-MAGNITUDE verdict in its own right — it is the one place in this
   study where a published per-line number exists to match.
2. **Arm A vs Chan's `CRISPR_WRN_CERES`.** Chronos 24Q4 against CERES 18Q4.
   This is not a validity check — it is the honest quantification of the
   declared `data_version` delta.

---

## 8. Falsification battery

Run and reported **even when everything passes**.

| Test | Expectation | If it fails |
|---|---|---|
| WRN rank, Arm A | rank 1 (C1) | Report ATTENUATED or DISCORDANT honestly. Never tune to force rank 1. |
| WRN rank, Arm B | rank 1 (C2) | As above. |
| RPL22L1, Arm A | 2nd most significant (C3) | Reported as a control miss; investigated, not hidden. |
| BLM, RECQL, RECQL5 | **non**-selective (C4) | Selectivity here is evidence against the pipeline or of a genuine discrepancy; report it. |
| RECQL4 | **UNTESTABLE in Arm A** (absent from the 24Q4 matrix) | Presence in Arm B is checked; reported either way. |
| Label permutation, ≥1000 iterations, recorded seed | empirical distribution of hit counts at q < 0.05 | Cross-check on BH under correlated gene-effect profiles. |
| **Lineage-preserving** permutation (shuffle within `OncotreeLineage`) | fewer hits than naive permutation | The drop is the study's direct measure of lineage confounding. |
| MSIScore threshold sensitivity, cutoffs 10/20/30 | cross-check instrument only | Reported as a confusion matrix vs `CCLE_MSI`; does not alter cohorts. |
| Lineage-restricted confirmation (colorectal + endometrial + gastric + ovarian) | direction consistent with C5 (Chan: MSI *n* = 37 vs MSS *n* = 91, *P* = 4.2×10⁻¹³, Wilcoxon) | BH restricted to the **pre-specified family** {pan-cancer top-10} ∪ {WRN, RPL22L1, BLM, RECQL, RECQL5}. Genome-wide FDR is *not* re-run per lineage and the best lineage is *not* selected post hoc. |

If an arm's MSI cohort is too small to clear the ≥10-per-arm floor at the
lineage-restricted stage, the result is **UNTESTABLE**, not negative.

---

## 9. Mandatory confounder table

The report is invalid without it. Contents:

- lineage composition of both arms, per arm, per screen;
- excluded / excluded-missing counts at **every** join step;
- per-gene arm sizes;
- the explicit statement that MSI status correlates with gastrointestinal and
  endometrial lineage, that LANTERN performs **no covariate adjustment**, and
  that the only controls available are design-based: the lineage-restricted
  stage and the lineage-preserving permutation.

---

## 10. Out of scope — reported as untested evidence layers

- **Microsatellite-deletion correlation.** Chan et al. report WRN dependency
  vs number of microsatellite deletions at Spearman ρ = −0.74 (*n* = 54,
  *P* < 2.2×10⁻¹⁶, all MSI) and ρ = −0.57 (*n* = 37, *P* = 3.3×10⁻⁴,
  MSI-predominant lineages). Verified, but the deletion counts are not in the
  pinned files. **Untested layer**, recorded, not silently omitted.
- **Behan et al. 2019 corroboration.** Not open access, no PMCID, not in
  Europe PMC or PMC; only the abstract was verifiable. It may be mentioned as
  an independent same-month report of the WRN/MSI direction at
  title/abstract level only, marked `UNVERIFIED-FULLTEXT`. **No number from
  Behan 2019 may appear anywhere in this study.**
- **Tumour evidence, expression evidence, drug-response evidence.** Absent
  evidence layers, marked absent in the evidence checklist rather than omitted.

---

## 11. Verdict criteria

Fixed vocabulary from `CLAUDE.md` § Reproduction Verdicts — the word
"confirmed" is deliberately excluded:

```text
REPRODUCED-DIRECTION | REPRODUCED-MAGNITUDE | ATTENUATED | DISCORDANT | UNTESTABLE
```

Assignment rules, frozen in advance:

| Claim | Verdict target | Best attainable |
|---|---|---|
| C1 — WRN top MSI dependency, CRISPR arm | rank of WRN in Arm A | REPRODUCED-DIRECTION |
| C2 — WRN top MSI dependency, RNAi arm | rank of WRN in Arm B | REPRODUCED-DIRECTION |
| Per-line DRIVE WRN scores vs `DRIVE_WRN_D2` | correlation with published per-line values | **REPRODUCED-MAGNITUDE** (zero data delta) |
| C3 — RPL22L1 second | rank of RPL22L1 in Arm A | REPRODUCED-DIRECTION |
| C4 — other RecQ helicases non-selective | selectivity of BLM / RECQL / RECQL5 | REPRODUCED-DIRECTION; **RECQL4 = UNTESTABLE** in Arm A |
| C5 — lineage-restricted MSI vs MSS | direction in the four-lineage subset | REPRODUCED-DIRECTION (Wilcoxon→Welch delta forbids magnitude) |
| Published *Q* values (4.8×10⁻²⁴, 1.5×10⁻⁴⁵) | **not a verdict target** — method + data delta | n/a |
| WRN effect-size magnitude | **no published value exists** (Fig-1c axis only) | REPRODUCED-MAGNITUDE structurally unavailable |

Each arm's WRN rank claim receives its **own** verdict. A verdict is never
softened because the result is disappointing, and never strengthened because
the result is exciting.

---

## 12. Run outputs

A standard LANTERN run directory (ADR-0005), containing:

- `config.yaml` — the resolved study YAML, immutable after execution
- `provenance.json` — per arm: `source_dataset → imported_artifact →
  analysis → result`
- `results/` — per-gene tables as Parquet + JSON, per arm
- `figures/` — per-arm volcano (WRN, RPL22L1 and the RecQ set highlighted),
  WRN-by-cohort strip/box per arm, and the two concordance scatters
- `logs/`, `intermediate/`
- `report.md` — title; verbatim claim + citations; **declared-deltas table
  immediately after the claim**; cohort construction with all counts; per-arm
  results; falsification battery; confounder table; comparison-to-published
  table with per-claim verdicts; limitations (non-empty); negative/untested
  evidence (non-empty — RECQL4 in Arm A, the microsatellite-deletion layer,
  the 412-vs-413 anomaly outcome); reproduction command, run ID and seed.

---

## 13. Verified citations

Every entry below was verified during the research phase; the
`verified_at_url` column records where. Nothing here is cited from memory, and
no citation appears in this study that is not on this list.

### Primary target

| Ref | Citation | IDs | Verified at |
|---|---|---|---|
| **Chan 2019** | Chan EM et al. "WRN helicase is a synthetic lethal target in microsatellite unstable cancers." *Nature* 568(7753):551–556, 2019. Open access. | DOI `10.1038/s41586-019-1102-x`; PMID 30971823; PMCID PMC6580861 | <https://www.ncbi.nlm.nih.gov/pmc/articles/PMC6580861/> |

### Data sources

| Ref | Citation | IDs | Verified at |
|---|---|---|---|
| **McFarland 2018** | McFarland JM et al. "Improved estimation of cancer dependencies from large-scale RNAi screens using model-based normalization and data integration." *Nat Commun* 9:4610, 2018. Open access. (DEMETER2) | DOI `10.1038/s41467-018-06916-5`; PMID 30389920 | Europe PMC REST title search (`resultType=lite`) |
| **Ghandi 2019** | Ghandi M et al., CCLE. *Nature* 569:503–508, 2019. Supplementary Table 7 "MSI calls" is the upstream record of the MSI label instrument. | DOI `10.1038/s41586-019-1186-3`; PMID 31068700; PMCID PMC6697103 | <https://pmc.ncbi.nlm.nih.gov/articles/PMC6697103/> (record verified via Europe PMC REST; supplement downloaded and md5-recorded) |
| **DepMap 24Q4** | "DepMap 24Q4 Public", Figshare article 27993248, published 2024-12-10, CC BY 4.0. | DOI `10.25452/figshare.plus.27993248.v1` | <https://api.figshare.com/v2/articles/27993248> |
| **DEMETER2 v6** | Cancer Data Science, "DEMETER2 data", Figshare article 6025238, CC BY 4.0. Chan et al. cited v4; the `D2_DRIVE_*` files are byte-identical in v6. | DOI `10.6084/m9.figshare.6025238.v6` (Chan cited `…6025238.v4`) | <https://api.figshare.com/v2/articles/6025238> and its `/versions/4/files` listing |

### Method and interpretation references

| Ref | Citation | IDs | Verified at |
|---|---|---|---|
| Meyers 2017 | Meyers RM et al. "Computational correction of copy number effect improves specificity of CRISPR-Cas9 essentiality screens in cancer cells." *Nat Genet* 49(12):1779–1784, 2017. Open access. (CERES) | DOI `10.1038/ng.3984`; PMID 29083409 | <https://www.ebi.ac.uk/europepmc/webservices/rest/PMC5709193/fullTextXML>; also <https://pmc.ncbi.nlm.nih.gov/articles/PMC5709193/> |
| Dempster 2021 | Dempster JM et al. "Chronos: a cell population dynamics model of CRISPR experiments that improves inference of gene fitness effects." *Genome Biol* 22(1):343, 2021. Open access. | DOI `10.1186/s13059-021-02540-7`; PMID 34930405 | <https://pmc.ncbi.nlm.nih.gov/articles/PMC8686573/> |
| Dempster 2019 | Dempster JM et al. "Agreement between two large pan-cancer CRISPR-Cas9 gene dependency data sets." *Nat Commun* 10(1):5817, 2019. Open access. | DOI `10.1038/s41467-019-13805-y`; PMID 31862961 | <https://pmc.ncbi.nlm.nih.gov/articles/PMC6925302/> |
| Pacini 2021 | Pacini C et al. "Integrated cross-study datasets of genetic dependencies in cancer." *Nat Commun* 12(1):1661, 2021. Open access. | DOI `10.1038/s41467-021-21898-7`; PMID 33712601 | <https://pmc.ncbi.nlm.nih.gov/articles/PMC7955067/> |
| Tsherniak 2017 | Tsherniak A et al. "Defining a Cancer Dependency Map." *Cell* 170(3):564–576.e16, 2017. | DOI `10.1016/j.cell.2017.06.010`; PMID 28753430 | <https://pmc.ncbi.nlm.nih.gov/articles/PMC5667678/> |
| Iorio 2016 | Iorio F et al. "A Landscape of Pharmacogenomic Interactions in Cancer." *Cell*, 2016. Open access. | DOI `10.1016/j.cell.2016.06.017`; PMID 27397505 | <https://pmc.ncbi.nlm.nih.gov/articles/PMC4967469/> |
| Stephens 2017 | Stephens M. "False discovery rates: a new deal." *Biostatistics* 18(2):275–294, 2017. Open access. | DOI `10.1093/biostatistics/kxw041`; PMID 27756721 | Europe PMC REST DOI query |
| Delacre 2017 | Delacre M, Lakens D, Leys C. "Why Psychologists Should by Default Use Welch's t-test Instead of Student's t-test." *Int Rev Soc Psychol* 30(1), 2017. Open access. | DOI `10.5334/irsp.82` | <https://rips-irsp.com/articles/10.5334/irsp.82> |

### Artifact, confounder and model-validity references

| Ref | Citation | IDs | Verified at |
|---|---|---|---|
| Aguirre 2016 | Aguirre AJ et al. "Genomic Copy Number Dictates a Gene-Independent Cell Response to CRISPR/Cas9 Targeting." *Cancer Discov* 6(8):914–929, 2016. | DOI `10.1158/2159-8290.cd-16-0154`; PMID 27260156 | <https://pmc.ncbi.nlm.nih.gov/articles/PMC4972686/> |
| Munoz 2016 | Munoz DM et al. "CRISPR Screens Provide a Comprehensive Assessment of Cancer Vulnerabilities but Generate False-Positive Hits for Highly Amplified Genomic Regions." *Cancer Discov* 6(8):900–913, 2016. | DOI `10.1158/2159-8290.cd-16-0178`; PMID 27260157 | Europe PMC REST title search |
| Gonçalves 2019 | Gonçalves E et al. "Structural rearrangements generate cell-specific, gene-independent CRISPR-Cas9 loss of fitness effects." *Genome Biol* 20:27, 2019. Open access. | DOI `10.1186/s13059-019-1637-z`; PMID 30722791 | Europe PMC REST title search |
| Krill-Burger 2023 | Krill-Burger JM et al. "Partial gene suppression improves identification of cancer vulnerabilities when CRISPR-Cas9 knockout is pan-lethal." *Genome Biol* 24:192, 2023. Open access. | DOI `10.1186/s13059-023-03020-w`; PMID 37612728 | Europe PMC REST title search |
| Ben-David 2018 | Ben-David U et al. "Genetic and transcriptional evolution alters cancer cell line drug response." *Nature* 560:325–330, 2018. | DOI `10.1038/s41586-018-0409-3`; PMID 30089904 | Europe PMC REST title search |
| Ben-David 2019 | Ben-David U, Beroukhim R, Golub TR. "Genomic evolution of cancer models: perils and opportunities." *Nat Rev Cancer* 19:97–109, 2019. Review. | DOI `10.1038/s41568-018-0095-3`; PMID 30578414 | Europe PMC REST title search |
| Lin 2020 | Lin A, Sheltzer JM. "Discovering and validating cancer genetic dependencies: approaches and pitfalls." *Nat Rev Genet* 21(11):671–682, 2020. **Review; abstract only — full text not read.** | DOI `10.1038/s41576-020-0247-7`; PMID 32561862 | Europe PMC REST (`resultType=core`) |
| Shi 2024 | Shi X et al. "Building a translational cancer dependency map for The Cancer Genome Atlas." *Nat Cancer* 5:1176–1194, 2024. Open access. | DOI `10.1038/s43018-024-00789-y`; PMID 39009815 | <https://pmc.ncbi.nlm.nih.gov/articles/PMC11358024/> |

### Independent WRN/MSI literature (context; not evidence in this study)

| Ref | Citation | IDs | Verified at |
|---|---|---|---|
| Lieb 2019 | Lieb S et al. "Werner syndrome helicase is a selective vulnerability of microsatellite instability-high tumor cells." *eLife* 8:e43333, 2019. Open access; full text read. | DOI `10.7554/eLife.43333`; PMID 30910006; PMCID PMC6435321 | <https://pmc.ncbi.nlm.nih.gov/articles/PMC6435321/> |
| Kategaya 2019 | Kategaya L et al. "Werner Syndrome Helicase Is Required for the Survival of Cancer Cells with Microsatellite Instability." *iScience* 13:488–497, 2019. Open access; full text read. | DOI `10.1016/j.isci.2019.02.006`; PMID 30898619; PMCID PMC6441948 | <https://pmc.ncbi.nlm.nih.gov/articles/PMC6441948/> |
| **Behan 2019** | Behan FM et al. "Prioritization of cancer therapeutic targets using CRISPR-Cas9 screens." *Nature* 568(7753):511–516, 2019. **Not open access, no PMCID — abstract only. `UNVERIFIED-FULLTEXT`.** | DOI `10.1038/s41586-019-1103-9`; PMID 30971826 | Europe PMC REST (`resultType=core`) — abstract only |
| van Wietmarschen 2020 | van Wietmarschen N et al. "Repeat expansions confer WRN dependence in microsatellite-unstable cancers." *Nature* 586(7828):292–298, 2020. **Metadata only — full text not read.** | DOI `10.1038/s41586-020-2769-8`; PMID 32999459 | Europe PMC REST (`resultType=core`) |
| Fowler 2026 | Fowler F et al. "Microsatellite Instable Cancer Cells Acquire On-target Resistance Mutations to WRN Helicase Inhibitors." *Mol Cancer Ther* 25(8):1381–1392, 2026. **Bibliographic record only.** | DOI `10.1158/1535-7163.mct-25-0666`; PMID 41656870 | Europe PMC REST (`EXT_ID` query) |
| Fletcher 2026 | Fletcher CT et al. "Structural insights into WRN helicase reveal conformational states and opportunities for MSI-H cancer drug discovery." *Commun Biol* 9(1):334, 2026. Open access. **Bibliographic record only.** | DOI `10.1038/s42003-026-09584-0`; PMID 41606312 | Europe PMC REST search |
| Chen 2025 | Chen S et al. "Targeting the Werner syndrome protein in microsatellite instability cancers: mechanisms and therapeutic potential." *Clin Exp Med* 25(1):278, 2025. **Review — not primary evidence.** | DOI `10.1007/s10238-025-01781-1`; PMID 40767886 | Europe PMC REST search |

### Non-peer-reviewed sources (documentation and forum; weighted accordingly)

| Ref | Source | Verified at |
|---|---|---|
| DepMap FAQ | "DepMap Genetic Dependencies FAQ" (gene-effect interpretation: < −0.5 depletion, < −1 strong killing; caution on positive scores), Dempster J, Broad Institute forum, 2020 | <https://forum.depmap.org/t/depmap-genetic-dependencies-faq/131> |
| DepMap two-class | "Details on methodology of 'Two Class Comparison'" (linear model + adaptive shrinkage; ≈ pooled-variance t-test for binary features), Kocak M, Broad Institute forum, 2020 | <https://forum.depmap.org/t/details-on-methodology-of-two-class-comparison/211> |
| DepMap lineage | "Cancer type specific dependencies" (lineage enrichment measured by a t-test of in-context vs out-of-context lines), Montgomery P, Broad Institute forum, 2020 | <https://forum.depmap.org/t/cancer-type-specific-dependencies/209> |
| DepMap on Figshare | "Availability of DepMap 25Q2 On FigShare" (future releases on the portal, not Figshare), Montgomery P, Broad Institute forum, 2025 | <https://forum.depmap.org/t/availability-of-depmap-25q2-on-figshare/4424> |
| DepMap predictability | "Random forest code" (portal predictability pipeline; external group could not exactly reproduce a portal panel), Montgomery P, Broad Institute forum, 2025 | <https://forum.depmap.org/t/random-forest-code/4261> |
| GDSCTools | "The ANOVA analysis in details" — `Y ~ C(tissue) + C(media) + C(MSI) + Feature`; documented filtering floors | <https://gdsctools.readthedocs.io/en/master/anova_parttwo.html> |
| DepMap mutations | "25Q2 DepMap Mutation Pipeline Documentation" (hotspot definition) | <https://storage.googleapis.com/shared-portal-files/Tools/25Q2_Mutation_Pipeline_Documentation.pdf> |

---

## 14. `UNVERIFIED` register

Carried into the report as-is; none of these may be asserted as fact.

- **WRN mean gene-effect difference (published).** Not stated anywhere in Chan
  et al.'s text or methods; only the Fig. 1c axis. Never inferred from the
  figure.
- **Behan et al. 2019 full text.** `UNVERIFIED-FULLTEXT` — abstract only.
- **van Wietmarschen 2020, Fowler 2026, Fletcher 2026 contents.** Metadata /
  bibliographic records only.
- **ACH-ID stability from the 2019 Ghandi table to 24Q4 `Model.csv`.**
  Expected but not verified; tested by the dual-join cross-check (§5).
- **The 412-vs-413 MSS count.** Neither the paper's figure legend nor the
  supplementary table is assumed correct; the discrepancy is investigated and
  reported.
- **All LANTERN cohort sizes and statistics.** Nothing has been computed yet.

---

## 15. Safety boundary

This benchmark reproduces a **computational cell-line dependency association**.
It supports no statement about clinical efficacy, dosing, safety, or treatment,
and it is not medical advice. WRN inhibitor programmes appear in the recent
literature as bibliographic records only. The strongest honest description of a
successful run is: *LANTERN computationally reproduced the direction of a
published cell-line dependency association under declared data and method
deltas.*
