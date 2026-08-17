# Benchmark proposal 0002 — KRAS self-dependency in KRAS-mutant cell lines

- **Study slug:** `kras-oncogene-addiction-meyers2017`
- **Status:** Proposed stretch benchmark; analysis not yet executed
- **Date:** 2026-08-17
- **Target paper:** Meyers RM et al., *Nat Genet* 49(12):1779–1784, 2017
- **North Star fit:** none directly. This benchmark sits **outside** the
  MSI-high target form recorded in `CLAUDE.md` and
  [ADR-0010](../adr/0010-north-star-target-selection.md). It is proposed as a
  *machinery* benchmark: it exercises the mutation-cohort code path that the
  WRN/MSI study never touches, and it forces LANTERN to handle a claim with no
  published number attached.
- **Verdict:** none yet. Verdicts are assigned only after execution, from the
  fixed vocabulary in `CLAUDE.md` § Reproduction Verdicts.
- **Verdict ceiling:** **REPRODUCED-DIRECTION.** REPRODUCED-MAGNITUDE is
  structurally unavailable in this study (§1) and must never be assigned.

This document is the pre-registration required by `CLAUDE.md`. Everything in
it — the cohort rule, guardrails, controls, verdict criteria — is frozen
**before** any statistic is computed. Adjusting any threshold after seeing
results would be falsification, and is forbidden.

**Two disclosures belong before anything else**, because they bound what a
successful run may be said to mean:

1. **The published claim is one qualitative sentence pointing at a figure.**
   It states no effect size, no p-value, and no cohort sizes. Direction is the
   only thing reproducible.
2. **The cohort rule is LANTERN's, not the paper's.** No verified flagship
   paper specifies a KRAS-mutant filter. See §4 and
   [ADR-0011](../adr/0011-kras-cohort-definition.md).

---

## 1. The claim being reproduced

Verbatim from Meyers et al. 2017, verified in the paper's Europe PMC
`fullTextXML` (body, paragraph P8) at
<https://www.ebi.ac.uk/europepmc/webservices/rest/PMC5709193/fullTextXML>:

> "Additionally, *KRAS*-mutant cell lines remained substantially enriched over
> wild-type for *KRAS* gene dependency (Fig. 3d), which generalized to other
> known oncogenes (Supplementary Fig. 6)."

Figure 3d caption, verbatim:

> "(**d**) *KRAS* gene dependency and CN are shown for all cell lines after
> CERES correction, with mutant *KRAS* lines in orange."

Read plainly: KRAS-mutant lines are **more** dependent on KRAS — a more
negative gene effect — than wild-type lines.

| # | Statement (verified) | Role in this study |
|---|---|---|
| C1 | KRAS-mutant lines "remained substantially enriched over wild-type for KRAS gene dependency" | **The** claim; the study's only substantive verdict target |
| C2 | Fig. 3d plots KRAS gene dependency **and copy number** together | Declared out of scope (§7) — this study performs no CN analysis |
| C3 | "which generalized to other known oncogenes (Supplementary Fig. 6)" | `UNVERIFIED` — supplement not fetched; out of scope (§7) |
| C4 | Screens: "genome-scale CRISPR-Cas9 loss-of-function screens in 342 cancer cell lines representing 27 cell lineages" | Scale context for the declared data-version delta |
| C5 | Scores are scaled so "0 and −1 represent the median effects of nonessential genes and common core essential genes" | Interpretation scale for mean differences |
| C6 | Mutation data came from a CCLE MAF (`ccle2maf_081117.txt`); **no filter is described** | The reason the cohort rule is LANTERN's (§4) |

### What is NOT published, and therefore never claimed

**No effect size. No p-value. No mutant/wild-type cohort sizes.** None appears
anywhere in the fetched text for this claim. LANTERN reports its own values
with the explicit note that no published value exists to compare against, and
never infers a magnitude from Fig. 3d. This forecloses REPRODUCED-MAGNITUDE
structurally — not as a judgement about how the run turns out, but as a
property of the claim.

Consequently the paper also states **no rank**: it does not claim KRAS is the
top mutant-selective dependency. KRAS's rank in LANTERN's scan is **reported**
and is **not** a verdict criterion. The study config sets `expect_rank1: false`
so the battery reports the observed top genes with no pass/fail.

---

## 2. Why this is the stretch benchmark, not the flagship

Set against [proposal 0001](0001-wrn-msi-reproduction.md), every axis is
weaker, and the honest summary is that this study primarily validates
machinery:

| | 0001 — WRN/MSI | 0002 — KRAS (this) |
|---|---|---|
| Published statistic | *Q* = 4.8×10⁻²⁴ and 1.5×10⁻⁴⁵ | **none** |
| Published cohort sizes | 32/412 and 34/327 | **none** |
| Cohort rule | the paper's own labels, obtained | **LANTERN-defined** (§4) |
| Per-line published values | yes (concordance stage, magnitude-testable) | **none** — no concordance stage |
| Published negative control | yes (four RecQ helicases) | **none** |
| Published positive control | yes (RPL22L1 second) | **none** |
| Expected effect shape | large, clean | attenuated by design (§8) |
| Verdict ceiling | REPRODUCED-MAGNITUDE (per-line check) | **REPRODUCED-DIRECTION** |

What it does buy: a second, structurally different reproduction that exercises
the **mutation-cohort code path** — binary labels from a genotype matrix, with
an explicit EXCLUDED-MISSING class — which the MSI study never touches; and a
worked example of a claim whose ceiling is set by the *publication*, not by
LANTERN's data.

---

## 3. Single-arm design

Chan et al.'s claim was a two-screen claim, so study 0001 runs two arms.
Meyers et al.'s claim is about their own CRISPR screen only, so this study
runs **one** arm.

### Arm A — CRISPR (DepMap Public 24Q4 Chronos)

Pinned release: **DepMap Public 24Q4**, Figshare article 27993248,
DOI `10.25452/figshare.plus.27993248.v1`, CC BY 4.0. Files are on disk at
`data/raw/depmap/depmap-public-24q4/` with `RETRIEVAL.txt`, `MD5SUMS` and
`SHA256SUMS`; every md5 below matches the publisher-supplied value.

| File | Bytes | md5 | Role |
|---|---|---|---|
| `CRISPRGeneEffect.csv` | 428,678,699 | `6edf7ade09b9b34199210b559d4745d3` | Chronos gene effect; rows = ModelID (1178), columns = `SYMBOL (entrez)` (17,916) |
| `OmicsSomaticMutationsMatrixHotspot.csv` | 4,210,723 | `a5aeb1deef897ead3c955c372148d840` | **Cohort definer** (§4); rows = ModelID, 543 `SYMBOL (entrez)` gene columns |
| `Model.csv` | 645,696 | `675210d17675f3517b0ce39a3c274f16` | `OncotreeLineage` for the lineage tables and the per-lineage stage |
| `README.txt` | 43,103 | `54628c15a10b9ff6536db245cfed5231` | Authoritative per-file format documentation; source of the hotspot definition |

Verified gene-column presence, read from the real files: `KRAS (3845)` is
present in **both** the gene-effect matrix and the hotspot matrix;
`NRAS (4893)`, `HRAS (3265)` and `BRAF (673)` are present in the gene-effect
matrix. Verified `OncotreeLineage` counts in `Model.csv`: Lung 260, Bowel 99,
Pancreas 68.

Why 24Q4 rather than a newer release: 24Q4 is the newest *pinnable* DepMap
release (version DOI + stable auth-free URLs + publisher md5s); see
[ADR-0008](../adr/0008-data-release-pinning.md). Note also that the paper's own
data are **not** re-derivable — it used its own 342-line Avana/CERES dataset —
so the data-version delta here can be declared but not quantified against any
published number.

Not used, and not silently omitted: `OmicsSomaticMutations.csv` (the full MAF,
339 MB) would support a KRAS **allele breakdown** (G12C/G12D/G12V/G13D/Q61) as
a confounder descriptor. This study does not attempt it; the allele-agnostic
choice is pre-registered rather than incidental.

---

## 4. Cohort rule — LANTERN-DEFINED, not published

**This is the single most consequential difference from study 0001, and it is
declared here, in the study YAML, in the report's claim-adjacent Label
instrument section, and in [ADR-0011](../adr/0011-kras-cohort-definition.md).**

In study 0001 the paper's own labels were obtainable, so the instrument
substitution was *eliminated*. Here there is nothing to obtain:

- **Meyers et al. 2017** state only that mutation data came from
  `https://data.broadinstitute.org/ccle/ccle2maf_081117.txt`. **No filter of
  any kind is described.** Whether Fig. 3d used hotspot-only, missense-only, or
  any nonsynonymous KRAS variant is `UNVERIFIED`.
- **Tsherniak et al. 2017** say only "any hotspot mutations, missense
  mutations, and the copy number of the gene", fitted by ATLANTIS — not a
  cohort split.
- **Dempster 2021 (Chronos)** and **Pacini 2021** use OncoKB "(Likely)
  Oncogenic" + "(Likely) Gain/Switch-of-Function", which is variant-level and
  therefore *de facto* hotspot-based — but the codons are never enumerated,
  and the 24Q4 licence forbids shipping OncoKB/COSMIC annotations as columns,
  so the filter is not reconstructible from the pinned files.
- That any DepMap flagship restricted KRAS to **G12/G13/Q61** is `UNVERIFIED`
  in every text the research phase could fetch.

**LANTERN's rule**, frozen in the study config:

- **KRAS-mutant** = **nonzero** `KRAS (3845)` entry in
  `OmicsSomaticMutationsMatrixHotspot` (values `1` and `2` alike);
- **KRAS-WT** = **zero** entry;
- **EXCLUDED-MISSING** = missing entry, or a screened model with no row in the
  matrix. Counted and reported; **never** folded into the wild-type arm.

The hotspot definition is the release's own, verbatim from the md5-verified
`README.txt`: *"A variant is considered a hot spot if it's present in one of
the following: Hess et al. 2019 paper, OncoKB hotspot, COSMIC mutation
significance tier 1. (0 == no mutation; If there is one or more hot spot
mutations in the same gene for the same cell line, the allele frequencies are
summed, and if the sum is greater than 0.95, a value of 2 is assigned and if
not, a value of 1 is assigned.)"*

No codon restriction is applied, because no verified flagship enumerates
codons for its cohort; imposing one would add a second invented rule on top of
the first. The declared delta class for this is `cohort_rule` — added to the
vocabulary specifically so this kind of deviation cannot be filed under
`scope` and lost.

**Join.** Hotspot-matrix `ModelID` → `CRISPRGeneEffect` `ModelID`: an
identical key space, so unlike study 0001 there is no identifier translation
and no join-conflict class. Lineage comes from `Model.csv` by `ModelID`;
models missing from it keep lineage `unknown`.

All LANTERN cohort sizes are `UNVERIFIED` until computed. No count in this
proposal was measured from LANTERN's own pipeline.

---

## 5. Statistics and frozen guardrails

Engine: the same `lantern.analysis.statistics` module and the same
`lantern.reproduce` stages as study 0001. **No new statistical machinery, and
the guardrail values are identical** — reusing them, rather than re-choosing
them per study, is what keeps them pre-registered rather than negotiable.

Per gene, for **every tested gene** — not only hits: Welch two-sided *t*-test
(KRAS-mutant vs KRAS-WT), Benjamini–Hochberg *q* across the full tested family
(family size recorded), mean difference in Chronos units with a 95 % CI
(Welch–Satterthwaite df), Cohen's *d* and Hedges' *g*, per-arm *n*, per-arm
means, raw *p*.

### Pre-registered guardrails (frozen; identical to study 0001)

| Guardrail | Value |
|---|---|
| Minimum models per arm, per gene | **10** |
| Maximum missingness, either arm | **20 %** (gene dropped above this) |
| Hit definition | **q < 0.05 AND \|mean difference\| ≥ 0.2** gene-effect units |
| Ranking | primarily by **effect size** among hits; *q* is a secondary filter |
| Reporting | the **full** per-gene table is a run artifact, hits and non-hits alike |

These are LANTERN decisions, not published recommendations, and they are
deliberately stricter than the lowest defensible floors in published
toolchains because LANTERN has **no covariate adjustment** — control of
confounding here is design-based only (§6, §8).

Interpretation scale: 0 = median of nonessential genes, −1 = median of common
core essentials (C5).

---

## 6. Falsification and context battery

Pre-registered; run and reported **even when everything passes**.

| Test | Expectation | If it fails |
|---|---|---|
| KRAS direction + hit criteria | negative mean difference, q < 0.05, \|mean diff\| ≥ 0.2 | Report ATTENUATED or DISCORDANT honestly. Never tune to force it. |
| KRAS **rank** | **none — reported, not scored** | The paper claims no rank; scoring one would invent a published claim. |
| Label permutation, 1000 iterations, seed `29083409` | empirical null for the hit count | Cross-check on BH under correlated gene-effect profiles. |
| **Lineage-preserving** permutation (shuffle within `OncotreeLineage`) | fewer hits than naive | The drop is this study's direct measure of lineage confounding. |
| Lineage composition table (mandatory) | reported per arm | KRAS mutation is heavily lineage-collinear; the composition is a finding to display, not to hide. |
| Per-lineage confirmation: **Bowel**, **Lung**, **Pancreas** | direction holds within lineage | An arm below the frozen min-10 floor ⇒ **UNTESTABLE** for that lineage, never a relaxed floor and never a negative. |
| Context genes NRAS, HRAS, BRAF | **no expectation attached** | Reported factually; see below. |

**No negative control exists.** Unlike Chan et al. — who state outright that
the other four RecQ helicases are *not* preferentially essential with MSI —
Meyers et al. publish no gene that should *not* come out. The study therefore
declares an **empty** negative-control set rather than inventing one, and
records the absence in the report's negative/untested-evidence section.

**Context genes are reported, never verdicted.** NRAS `(4893)`, HRAS `(3265)`
and BRAF `(673)` are reported with their full statistics and **no published
expectation attached**, because no verified flagship statement exists about
them under a KRAS-mutant vs KRAS-WT split. Tsherniak et al. 2017 do list
KRAS, NRAS, HRAS and BRAF among 47 "mutation-driven" marker–dependency pairs,
but that is **RNAi/DEMETER** data, a different assay, a different contrast and
no stated effect size; and the Meyers "other known oncogenes" supplement was
not fetched. Whatever these genes do in this run corroborates and contradicts
nothing.

The pre-specified BH family for the per-lineage stage is
{pan-cancer top-10 by the primary ranking} ∪ {KRAS, NRAS, HRAS, BRAF}, fixed
before the stage runs and never grown from its results. Benjamini–Hochberg is
applied within that family **separately per lineage**, and **all three
configured lineages are reported whatever their outcome**. Genome-wide FDR is
*not* re-run per lineage, and the best lineage is *not* selected post hoc —
each lineage carries its own pre-declared verdict target, so a lineage that
comes out ATTENUATED or DISCORDANT cannot be quietly dropped.

**Pancreas is expected to be UNTESTABLE and that is fine.** Pancreatic lines
are overwhelmingly KRAS-mutant, so the wild-type arm may not clear the
min-10 floor. That is a power limit of the pinned data, reported as
UNTESTABLE — *not* evidence against the claim, and *not* grounds to lower the
floor.

---

## 7. Out of scope — reported as untested evidence layers

- **The "other known oncogenes" clause (Supplementary Fig. 6).** `UNVERIFIED`:
  the supplement was not fetched, so which oncogenes it covers and what it
  shows are unknown. Never assumed to hold or to fail.
- **The copy-number half of Fig. 3d.** The published figure plots KRAS
  dependency *and* CN; this study analyses dependency only and performs no CN
  analysis. (KRAS mutation frequently co-occurs with KRAS copy gain, so
  mutation status partly encodes CN; this is survivable only because the
  pinned matrix is Chronos copy-number-corrected — which is itself the
  contribution of the very paper under reproduction.)
- **Per-line concordance.** No published per-line values exist, so this study
  has **no** concordance stage. Declared, not omitted.
- **Allele breakdown** (G12C/G12D/G12V/G13D/Q61), co-mutation structure,
  tumour evidence, expression evidence, drug-response evidence. Absent layers,
  marked absent rather than omitted.

---

## 8. Known biological complication: the mutant arm is heterogeneous

Singh et al. 2009 (*Cancer Cell* 15:489–500) report, verbatim from the
**abstract** — the full text was **not** read, so this is
`UNVERIFIED-FULLTEXT` and no number is attributed to it:

> "Using shRNAs to deplete K-Ras in lung and pancreatic cancer cell lines
> harboring K-Ras mutations, two classes were identified—lines that do or do
> not require K-Ras to maintain viability."

If the KRAS-mutant arm genuinely contains K-Ras-dependent *and* -independent
lines, a **mean-based** effect size is attenuated and the mutant arm's
variance is inflated by construction. Two pre-registered consequences: Welch
(unequal-variance) is the right test here rather than the pooled-variance
convention of the published biomarker analyses; and the report shows the
**per-cohort distribution** figure alongside the mean difference, because a
bimodal mutant arm is a feature of the biology, not noise to average away.

Lineage collinearity is the other standing complication. Prior et al. 2020 (a
**review**; treated as a secondary source per `CLAUDE.md`) reports KRAS
mutation in **88 %** of PAAD, **50 %** of COAD/READ and **32 %** of LUAD —
**tumour** frequencies, not DepMap cell-line frequencies. Whether LANTERN's
mutant arm is in fact lineage-dominated is measured by this run's lineage
table, never assumed from those numbers. KRAS itself is the gene least exposed
to this confounder (the mechanism is direct); every *other* gene in the top-N
is fully exposed, which is one more reason none of them is a verdict target.

---

## 9. Mandatory confounder table

The report is invalid without it. Contents: cohort composition by
`OncotreeLineage` for both arms; EXCLUDED-MISSING counts at every step;
per-gene arm sizes; and the explicit statement that KRAS mutation status is
lineage-collinear, that LANTERN performs **no covariate adjustment**, and that
the only controls available are design-based — the per-lineage restricted
stage and the lineage-preserving permutation.

---

## 10. Verdict criteria

Fixed vocabulary from `CLAUDE.md` § Reproduction Verdicts for **published
claims** — the word "confirmed" is deliberately excluded:

```text
REPRODUCED-DIRECTION | REPRODUCED-MAGNITUDE | ATTENUATED | DISCORDANT | UNTESTABLE
```

**Amendment, 2026-08-17 (post-review; criteria unchanged).** Review flagged
that stamping the three lineage-restricted targets — which are LANTERN's own
confounder controls, with *no* published lineage contrast behind them — with
REPRODUCED-DIRECTION lets a headline read as three-plus reproductions where
one published claim exists. Per
[ADR-0012](../adr/0012-internal-control-outcome-vocabulary.md), those targets
are now classed `internal-control` and report from the parallel vocabulary
`DIRECTION-HOLDS | DIRECTION-WEAK | DIRECTION-FAILS | UNTESTABLE`, produced by
the **identical mechanical branch logic** frozen below. No threshold,
guardrail, or branch condition was touched — only the reported word.
REPRODUCED-\* is reserved for `kras-self-dependency`, the study's one
published claim.

Mechanical rules, frozen in advance (the rule logic lives in
`lantern.reproduce.verdicts`; only parameters live in the study YAML):

| Target | Class | Rule | Best attainable |
|---|---|---|---|
| `kras-self-dependency` | published claim | UNTESTABLE if KRAS is absent/untested; **REPRODUCED-DIRECTION** if the mean difference is negative **and** q < 0.05 **and** \|mean diff\| ≥ 0.2; **ATTENUATED** if the direction holds but the hit criteria fail; else **DISCORDANT**. Rank is an observation, never a criterion. | REPRODUCED-DIRECTION |
| `kras-restricted-colorectal` / `-lung` / `-pancreatic` | **internal control** | UNTESTABLE if KRAS is untested in that lineage (including a cohort below the frozen floor); DIRECTION-HOLDS if the direction holds with family-BH q < 0.05; DIRECTION-WEAK if only the direction holds; else DIRECTION-FAILS. | DIRECTION-HOLDS |
| `other-oncogenes-supplementary-fig6` | published claim | pre-declared **UNTESTABLE** (supplement UNVERIFIED) | UNTESTABLE |
| `fig3d-copy-number-panel` | published claim | pre-declared **UNTESTABLE** (no CN analysis in scope) | UNTESTABLE |
| KRAS's rank | — | **not a verdict target** — the paper claims no rank | n/a |
| NRAS / HRAS / BRAF | — | **not verdict targets** — reported, no published expectation | n/a |
| Effect-size magnitude | — | **no published value exists** | REPRODUCED-MAGNITUDE structurally unavailable |

A verdict is never softened because the result is disappointing, and never
strengthened because the result is exciting.

---

## 11. Run outputs

A standard LANTERN run directory (ADR-0005), containing `config.yaml` (the
resolved study YAML, immutable after execution); `provenance.json`
(`source_dataset → imported_artifact → analysis → result`, with the arm's
analysis chaining back to the **hotspot matrix** as the label source);
`results/` (the full per-gene table as Parquet plus `reproduction.json`);
`figures/` (volcano with KRAS and the RAS-pathway context genes highlighted;
KRAS-by-cohort strip/box); `logs/`; `intermediate/`; and `report.md` —
verbatim claim + citations, the declared-deltas table **immediately** after
the claim, the LANTERN-DEFINED cohort rule printed in full, cohort
construction with all counts including EXCLUDED-MISSING, per-arm results, the
battery (with the per-lineage stage and any UNTESTABLE lineage spelled out),
the confounder table, per-claim verdicts, non-empty limitations, non-empty
negative/untested evidence, and the reproduction command, run ID and seed.

Seed: **29083409** — the target paper's PMID. Study 0001 seeded from its
paper's publication date; that date is not in the verified research dossier
for this paper, and a seed is never derived from an unverified value.

---

## 12. Verified citations

Every entry was verified during the research phase; nothing here is cited from
memory, and no citation appears in this study that is not on this list.

### Primary target

| Ref | Citation | IDs | Verified at |
|---|---|---|---|
| **Meyers 2017** | Meyers RM et al. "Computational correction of copy number effect improves specificity of CRISPR-Cas9 essentiality screens in cancer cells." *Nat Genet* 49(12):1779–1784, 2017. Open access; **full text read**. | DOI `10.1038/ng.3984`; PMID 29083409; PMCID PMC5709193 | <https://www.ebi.ac.uk/europepmc/webservices/rest/PMC5709193/fullTextXML> |

### Data source

| Ref | Citation | IDs | Verified at |
|---|---|---|---|
| **DepMap 24Q4** | "DepMap 24Q4 Public", Figshare article 27993248, published 2024-12-10, CC BY 4.0. | DOI `10.25452/figshare.plus.27993248.v1` | <https://api.figshare.com/v2/articles/27993248> |
| **DepMap 24Q4 README** | Release `README.txt` (Figshare file 51065795, md5 `54628c15a10b9ff6536db245cfed5231`) — source of the hotspot definition and 0/1/2 encoding. Publisher documentation, not peer-reviewed. | — | md5-verified local copy at `data/raw/depmap/depmap-public-24q4/README.txt` |

### Interpretation and confounder references

| Ref | Citation | IDs | Verified at |
|---|---|---|---|
| **Prior 2020** | Prior IA et al. "The Frequency of Ras Mutations in Cancer." *Cancer Res*, 2020. Classified in Europe PMC as both review and research-article; **treated as a REVIEW**. Source of the tumour-level KRAS prevalences (§8). | DOI `10.1158/0008-5472.can-19-3682`; PMID 32209560 | <https://pmc.ncbi.nlm.nih.gov/articles/PMC7367715/> |
| **Singh 2009** | Singh A et al. "A gene expression signature associated with 'K-Ras addiction' reveals regulators of EMT and tumor cell survival." *Cancer Cell* 15:489–500, 2009. **Abstract only — full text NOT read (`UNVERIFIED-FULLTEXT`).** Basis for expecting mutant-arm heterogeneity (§8); no number attributed. | DOI `10.1016/j.ccr.2009.03.022`; PMID 19477428 | <https://pmc.ncbi.nlm.nih.gov/articles/PMC2743093/> |
| Tsherniak 2017 | Tsherniak A et al. "Defining a Cancer Dependency Map." *Cell* 170(3):564–576.e16, 2017. Cited **only** for its cohort-rule wording and its RNAi-based oncogene list (§4, §6). | DOI `10.1016/j.cell.2017.06.010`; PMID 28753430 | <https://pmc.ncbi.nlm.nih.gov/articles/PMC5667678/> |
| Dempster 2021 | Dempster JM et al. "Chronos: a cell population dynamics model of CRISPR experiments that improves inference of gene fitness effects." *Genome Biol* 22(1):343, 2021. Open access. Cited for the OncoKB-based oncogene cohort approach (§4). | DOI `10.1186/s13059-021-02540-7`; PMID 34930405 | <https://pmc.ncbi.nlm.nih.gov/articles/PMC8686573/> |
| Pacini 2021 | Pacini C et al. "Integrated cross-study datasets of genetic dependencies in cancer." *Nat Commun* 12(1):1661, 2021. Open access. Cited for the same (§4) and for within-tissue biomarker testing. | DOI `10.1038/s41467-021-21898-7`; PMID 33712601 | <https://pmc.ncbi.nlm.nih.gov/articles/PMC7955067/> |
| Delacre 2017 | Delacre M, Lakens D, Leys C. "Why Psychologists Should by Default Use Welch's t-test Instead of Student's t-test." *Int Rev Soc Psychol* 30(1), 2017. Open access. | DOI `10.5334/irsp.82` | <https://rips-irsp.com/articles/10.5334/irsp.82> |

---

## 13. `UNVERIFIED` register

Carried into the report as-is; none of these may be asserted as fact.

- **Any published KRAS effect size, p-value or cohort size.** None exists in
  the fetched text. Never inferred from Fig. 3d.
- **Meyers et al.'s own KRAS cohort filter.** Not stated in the paper; only a
  CCLE MAF URL is given. This is why the rule is LANTERN's (§4).
- **Any DepMap flagship codon restriction (G12/G13/Q61; BRAF V600).** Not
  stated in any text the research phase fetched.
- **Supplementary Fig. 6 contents** ("other known oncogenes"). Not fetched.
- **Singh 2009 full text.** Abstract only.
- **Whether DepMap's KRAS-mutant arm is lineage-dominated.** An inference from
  *tumour* prevalences; measured by this run's lineage table, never assumed.
- **All LANTERN cohort sizes and statistics.** Nothing has been computed yet.

---

## 14. Safety boundary

This benchmark reproduces the **direction** of a computational cell-line
dependency association, under a cohort rule LANTERN defined itself. It
supports no statement about clinical efficacy, dosing, safety, or treatment,
and it is not medical advice. KRAS is an intensively pursued oncology target;
nothing here speaks to any drug or any patient. The strongest honest
description of a successful run is: *LANTERN computationally reproduced the
direction of a qualitative published cell-line dependency statement, under
declared data and method deltas and under LANTERN's own cohort definition.*
