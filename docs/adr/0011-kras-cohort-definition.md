# ADR-0011: KRAS-mutant cohort definition for the Meyers 2017 reproduction

- **Status:** Accepted
- **Date:** 2026-08-17
- **Study:** `kras-oncogene-addiction-meyers2017`
  ([proposal 0002](../research/0002-kras-oncogene-addiction.md))

## Context

The stretch benchmark reproduces one sentence of Meyers et al. 2017
(*Nat Genet* 49:1779–1784), verified verbatim in the Europe PMC `fullTextXML`
of the paper:

> "Additionally, *KRAS*-mutant cell lines remained substantially enriched over
> wild-type for *KRAS* gene dependency (Fig. 3d), which generalized to other
> known oncogenes (Supplementary Fig. 6)."

To test that statement LANTERN must split cell lines into a KRAS-mutant arm
and a KRAS-wild-type arm. **No verified flagship paper says how.** This is the
central problem this ADR exists to record, and it is a different situation
from [ADR-0009](0009-msi-label-instrument.md), where the paper's own per-line
labels were obtainable and the substitution was therefore *eliminated*.

What the research dossier actually established, source by source:

- **Meyers et al. 2017** states only that "Gene expression and mutation data
  for all cell lines were obtained from CCLE data portal…
  `https://data.broadinstitute.org/ccle/ccle2maf_081117.txt`". **No mutation
  filter of any kind is described.** Whether Fig. 3d used hotspot-only,
  missense-only, or any nonsynonymous KRAS variant is `UNVERIFIED`.
- **Tsherniak et al. 2017** (*Cell*, the RNAi flagship) says only that it
  considered "any hotspot mutations, missense mutations, and the copy number
  of the gene", fitted by a conditional-inference-tree model (ATLANTIS) — not
  a cohort-split t-test. The codons are never enumerated.
- **Dempster et al. 2021 (Chronos)** and **Pacini et al. 2021** define
  oncogene cohorts from **OncoKB** annotations filtered to "(Likely)
  Oncogenic" with "(Likely) Gain-of-Function or Switch-of-Function" mutation
  effects — variant-level, and therefore *de facto* hotspot-based, but the
  codons are again never spelled out, and both papers score oncogene addiction
  by NNMD and ROC/PR AUC rather than by a two-class test.
- That any DepMap flagship restricted KRAS to **G12/G13/Q61** is `UNVERIFIED`
  in every text the dossier could fetch. Prior et al. 2020 states the tumour
  biology ("almost all detected in patients clustering in three hotspots at
  codons 12, 13 and 61") — but that is epidemiology, not a DepMap cohort rule,
  and Prior 2020 is classified as a review.

So any cohort rule LANTERN adopts is **LANTERN's own choice**. The only
dishonest option is to adopt one silently and describe the result as a
reproduction of the paper's cohort.

The pinned release does offer one documented, checksummed, mechanical option.
The DepMap Public 24Q4 `README.txt` (md5 `54628c15a10b9ff6536db245cfed5231`,
read from the local copy) says of `OmicsSomaticMutationsMatrixHotspot.csv`:

> "Genotyped matrix determining for each cell line whether each gene has at
> least one hot spot mutation. A variant is considered a hot spot if it's
> present in one of the following: Hess et al. 2019 paper, OncoKB hotspot,
> COSMIC mutation significance tier 1. (0 == no mutation; If there is one or
> more hot spot mutations in the same gene for the same cell line, the allele
> frequencies are summed, and if the sum is greater than 0.95, a value of 2 is
> assigned and if not, a value of 1 is assigned.)"

The file is already pinned and md5-verified in
`data/raw/depmap/depmap-public-24q4/` (4,210,723 bytes, md5
`a5aeb1deef897ead3c955c372148d840`). Its real header was inspected: 543 gene
columns in the published `SYMBOL (entrez)` convention, with an unnamed first
column of `ModelID` row keys, and **`KRAS (3845)` is present**.

## Decision

**LANTERN defines the cohort rule; the definition is declared as a LANTERN
decision everywhere it appears, and never as a reproduction of a published
choice.**

1. **The rule** — mechanical, frozen in `studies/kras-oncogene-addiction-meyers2017.yaml`
   before any statistic runs:
   - **KRAS-mutant** = a **nonzero** `KRAS (3845)` entry in
     `OmicsSomaticMutationsMatrixHotspot` (values 1 and 2 alike);
   - **KRAS-WT** = a **zero** entry;
   - **EXCLUDED-MISSING** = a missing entry, or a screened model with no row in
     the matrix at all. Counted and reported at every step; **never** folded
     into the wild-type arm.
2. **No codon restriction.** 1 and 2 are treated alike and no codon subset is
   imposed, because no verified flagship enumerates codons for its cohort.
   Inventing a G12/G13/Q61 filter would add a second undeclared LANTERN choice
   on top of the first.
3. **Declared in three places, none of them a footnote**: the study YAML's
   `label_instrument.declaration` and its `cohort_rule` declared delta; the
   report's *Label instrument* section, which prints **LANTERN-DEFINED** and
   the rule in full; and this ADR. `cohort_rule` was added to the declared
   delta vocabulary specifically so this class of deviation cannot be filed
   under `scope` and lost.
4. **The verdict ceiling is REPRODUCED-DIRECTION**, and is capped by the claim
   itself (qualitative, figure-based, no effect size or p-value published),
   not by the cohort rule. REPRODUCED-MAGNITUDE is structurally unavailable in
   this study and must never be assigned.
5. **Lineage collinearity is controlled by design, not adjusted away.** KRAS
   mutation frequency ranges from ~88 % (PAAD) to ~1 % (BRCA) at tumour level
   (Prior 2020, review), so the pan-cancer split partly measures lineage.
   The study therefore runs a **pre-specified per-lineage confirmation** in
   Bowel, Lung and Pancreas, plus a lineage-preserving label permutation, plus
   a mandatory lineage-composition table. Pancreas is expected to be
   overwhelmingly mutant; if either arm falls below the frozen
   min-10-per-arm floor the lineage is reported **UNTESTABLE** — the floor is
   never relaxed to manufacture a result.
6. **KRAS's rank is reported, never verdicted.** The paper does not claim KRAS
   is the top mutant-selective dependency, so `expect_rank1` is false and the
   observed top genes are reported with no pass/fail.
7. **NRAS, HRAS and BRAF are context genes: reported, never verdicted.** No
   verified flagship statement exists about them under a KRAS-mutant vs
   KRAS-WT split, so the study attaches no expectation to them and says so.

## Alternatives Considered

- **OncoKB "(Likely) Oncogenic + Gain/Switch-of-Function", as Chronos and
  Pacini use.** Rejected as the cohort definer: the 24Q4 release explicitly
  **cannot ship OncoKB or COSMIC annotations as individual columns** under its
  licence, so the filter is not reconstructible from the pinned files. The
  hotspot matrix already folds OncoKB hotspots into its definition, so this
  choice buys the same substance with a checksummed, offline-reproducible
  input.
- **A codon whitelist (G12/G13/Q61, optionally A146).** Rejected. It looks
  more precise, but it is a *second* invented rule with no published warrant,
  and it would let a reader mistake LANTERN's specificity for the paper's.
- **`OmicsSomaticMutations.csv` (the full MAF) with a hand-written filter.**
  Rejected for the cohort rule for the same reason, and it is a 339 MB input
  where a 4 MB one suffices. It remains the right future input for an *allele
  breakdown* (G12C/G12D/G12V/G13D/Q61) reported as a confounder descriptor,
  which this study does not attempt.
- **Any-nonsynonymous-KRAS-mutation.** Rejected: it drags hypermutator and MSI
  lines into the mutant arm for non-oncogenic reasons, and MSI is itself a
  strong dependency biomarker (LANTERN's own study 0001), so the contrast
  would import an unrelated real signal.
- **Copy-number-aware mutant definition.** Rejected as out of scope: this
  study performs no copy-number analysis. It is survivable only because the
  pinned `CRISPRGeneEffect` matrix is Chronos copy-number-corrected; the
  copy-number half of published Fig. 3d is declared untested.
- **Dropping the benchmark because no published cohort exists.** Rejected. The
  study is still worth running — it exercises the mutation-cohort code path
  that the MSI benchmark never touches and gives a second, structurally
  different reproduction — provided the weakness is stated rather than
  papered over. It is the *stretch* benchmark for exactly this reason.

## Consequences

- LANTERN gains a second label-instrument type (`hotspot-matrix`) in
  `lantern.reproduce`, alongside the published-per-line-table instrument
  (`msi-xlsx`) that study 0001 uses. The instrument is config-driven; study
  0001's behaviour and its study YAML are untouched.
- The reproduction is honestly weaker than study 0001's. Study 0001 uses the
  paper's own labels and can even earn REPRODUCED-MAGNITUDE on its per-line
  concordance check. This study can earn direction only, under a cohort rule
  the paper never stated, with no per-line values to check against and no
  published negative control. Every one of those gaps is enumerated in the
  study's limitations and negative/untested-evidence sections.
- A future study that wants a *cohort-matched* KRAS reproduction must first
  find a paper that publishes its filter. Until then, any LANTERN result on
  this benchmark describes LANTERN's cohort, and comparisons across studies
  that use different KRAS rules are not comparable and must not be pooled.
- `EXCLUDED-MISSING` becomes a first-class reported category for hotspot-based
  cohorts, mirroring how study 0001 reports `indeterminate`/`NA` exclusions.
  Silently defaulting unlabeled models to wild-type would inflate the
  wild-type arm with unknowns and bias the contrast; it is prohibited by the
  instrument's implementation, not merely discouraged.
