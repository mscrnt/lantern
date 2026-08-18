# 0010 — Selectivity stratification of the study-0005 candidate slate (diagnostic)

**Status:** diagnostic re-analysis, not a new discovery result.
**Date:** 2026-08-18.
**Subject:** study 0005 / run `2026-08-17-msi-high-discovery-012`.
**Criterion:** frozen at `data/results/selectivity/CRITERION_FROZEN.md` (sha256 prefix `e5751c29d2bd2cd7`) **before** any candidate stratum was computed.

## Why this analysis exists

Study 0005 tested all 17,630 guardrail-passing genes for MSI-vs-MSS differential
dependency without asking whether a gene is essential in *every* cell line.
Established practice (Dempster 2019 *Nat Commun*; Pacini 2021 *Nat Commun*, both
verified in the benchmark dossier and cited in `docs/research/0003-...`)
restricts differential-dependency testing to **selective** genes first. LANTERN's
own groundwork recorded that precedent and the discovery contract did not carry
it. This is the correction, run as a diagnostic to decide whether a full
pre-registered re-scan is warranted.

## Instrument and strata (frozen before use)

`essential_fraction(g)` = fraction of the 1,178 screened models in DepMap 24Q4
with gene effect < −0.5 (DepMap's own documented "depleted" mark), computed over
**all** models independently of MSI status, so the instrument cannot be
influenced by the contrast under test.

| stratum | rule | meaning |
|---|---|---|
| **S1 SELECTIVE** | ≤ 0.10 | dispensable in most lines — therapeutic window exists |
| **S2 CONTEXT-ESSENTIAL** | 0.10–0.90 | differential dependency on a broadly required gene; narrow window, higher artifact exposure |
| **S3 PAN-ESSENTIAL** | > 0.90 | essential in effectively every line; not a therapeutic hypothesis |

**Instrument validation (pre-declared):** WRN = 0.044 and RPL22L1 = 0.075 must
both fall in S1. **Both do.** The instrument is calibrated on published positives,
never on the candidates.

## Result 1 — the slate, stratified

| gene | stratum | ess_frac | CRISPR coef | q | novelty flag |
|---|---|---|---|---|---|
| WRN | **S1** | 0.044 | −0.677 | 3.58e−46 | KNOWN |
| RPL22L1 | **S1** | 0.075 | −0.316 | 2.63e−18 | KNOWN |
| PELO | S2 | 0.775 | −0.497 | 1.25e−10 | KNOWN |
| CDAN1 | S2 | 0.689 | −0.270 | 1.47e−02 | unchecked |
| PRPF39 | S2 | 0.463 | −0.247 | 2.61e−09 | unchecked |
| EARS2 | S2 | 0.275 | −0.220 | 2.22e−03 | unchecked |
| TRNAU1AP | S2 | 0.166 | −0.214 | 4.74e−07 | unchecked |
| HSD17B10 | S2 | 0.386 | −0.208 | 3.27e−03 | unchecked |
| PDS5A | S2 | 0.218 | −0.207 | 2.22e−03 | unchecked |
| MRPL33 | S2 | 0.349 | −0.202 | 2.34e−02 | unchecked |
| RNPC3 | **S3** | 0.999 | −0.299 | 1.80e−06 | unchecked |
| ESPL1 | **S3** | 0.998 | −0.258 | 8.13e−03 | unchecked |
| WDR74 | **S3** | 1.000 | −0.244 | 5.89e−04 | unchecked |
| DHX9 | **S3** | 0.992 | −0.215 | 9.51e−03 | KNOWN |
| RPS23 | **S3** | 1.000 | −0.202 | 4.01e−03 | unchecked |

Counts: **2 S1, 8 S2, 5 S3.** Every S1 member is an already-published MSI
dependency. Every previously-unchecked candidate is S2 or S3.

## Result 2 — the whole scan contains no novel selective hit

Applying the criterion to all 19 direction-concordant moderated hits in the
CRISPR arm:

| stratum | hits |
|---|---|
| S1 SELECTIVE | **2** — `WRN`, `RPL22L1`, and nothing else |
| S2 CONTEXT-ESSENTIAL | 12 |
| S3 PAN-ESSENTIAL | 5 |

**The scan, restricted to therapeutically-shaped genes, recovered exactly the two
known published MSI dependencies and produced zero novel selective candidates.**

## Result 3 — hits are strongly depleted of selective genes

S1 genes are **85.5%** of the 17,630-gene tested universe. If hits were
shape-agnostic, ~16.2 of 19 would be S1. Observed: **2**
(binomial p = **7.05e−13**, depletion; 8.1× fewer than expected).

Broadly- and pan-essential genes are therefore *massively over-represented* among
"MSI-selective" hits. That is the expected signature of differential sensitivity
to essential-gene knockout — small differences in how hard a knockout bites in
one cohort versus another — rather than of specific MSI vulnerabilities. It is
not proof of artifact for any individual gene, but it is the correct prior for
the class, and it was invisible before this stratification.

## Result 4 — publishedness and selectivity are independent axes

As pre-declared, published MSI dependencies do **not** all land in S1: PELO is S2
(0.775) and DHX9 is S3 (0.992). Being a real, published MSI dependency does not
imply a therapeutic window. Conversely, S2/S3 membership does not make a gene
biologically uninteresting — it makes it a poor *target* and a weaker
*hypothesis* under this framework. Both facts are reported rather than resolved.

## Consequences

1. Study 0005's candidate ranking is superseded for therapeutic-hypothesis
   purposes. The slate is not withdrawn — its statistics stand — but selectivity
   stratification must accompany every candidate presentation from now on.
2. The lead candidates named in the study-0005 summary (RNPC3, TRNAU1AP) are
   re-characterised: **RNPC3 is S3 pan-essential** (essential in 99.9% of lines)
   and is not a therapeutic hypothesis; TRNAU1AP is S2 (0.166), the most
   selective of the previously-unchecked set but still not S1.
3. `essential_fraction` (or an equivalent selectivity statistic) must become a
   **frozen guardrail in the discovery study config**, applied before candidate
   assembly, with the stratum recorded on every hypothesis card.
4. A full pre-registered re-scan is **not** justified on the strength of a
   different filter alone: this diagnostic already establishes that no novel S1
   hit exists in the current arm at the current thresholds. The productive next
   step is a change of *evidence*, not of filtering — human-tumour validation, or
   the TA-repeat mechanistic axis — not another pass over the same matrix.

## Limitations

- Post-hoc stratification of already-computed statistics. No q-value here is
  re-reported as pre-registered over the filtered family.
- `essential_fraction` at a −0.5 cut is one defensible selectivity instrument;
  NormLRT (Dempster 2019) and DepMap's published common-essential list are
  others and were not computed. The strata could shift at their margins under a
  different instrument; the S1/S3 extremes (0.04 vs 0.999) would not.
- Single arm (CRISPR, DepMap 24Q4) and single release.
- Absence of a novel S1 hit is evidence about *this cohort, matrix, and
  threshold set*, not a general claim that no MSI-selective dependency remains
  to be found.
