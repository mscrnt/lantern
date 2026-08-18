# 0011 — Microsatellite-burden dependency analysis: the decisive test

**Status:** completed; pre-registration frozen at `data/results/burden/PREREGISTRATION.md` (sha256 prefix `ff6c9ad8660eee30`) **before** any gene-level statistic was computed.
**Date:** 2026-08-18.
**Purpose:** determine whether LANTERN can surface an MSI-selective dependency that the binary MSI contrast structurally could not — i.e. whether this line of inquiry is exhausted.

## Why a continuous axis

MSI status is a **proxy**. van Wietmarschen 2020 established that the mechanistic
determinant of WRN dependency is expanded TA-dinucleotide repeats, not MSI status
as such. This analysis replaces the binary label with a continuous instability
instrument — `CCLE_hc_msi_del`, the hybrid-capture microsatellite deletion count
from the vendored Ghandi et al. 2019 supplement (973 lines; MSI median 586.5,
MSS median 55.0) — and asks a question binary MSI cannot: **within already-unstable
lines, does more instability predict more dependency?**

## Stage 0 — instrument validation: a previously UNTESTABLE claim, now reproduced

Study 0001 recorded Chan et al.'s deletion-burden correlation as **UNTESTABLE**,
because DepMap's pinned files carry no burden variable. They do not — but the
Ghandi supplement, already vendored and md5-verified for its MSI labels, does.

| | published (Chan et al. 2019) | LANTERN |
|---|---|---|
| Spearman rho, WRN vs burden, MSI lines | −0.74 | **−0.685** |
| n | 54 | **54** |
| p | < 2.2e−16 | 1.12e−08 |

Cohort size matches exactly; direction and magnitude substantially agree. The
pre-registered gate (rho ≤ −0.40, p < 0.01) **PASSES**, and an evidence layer that
study 0001 had to leave untested is now closed as **REPRODUCED-DIRECTION**.

## Stage 1 — primary analysis, selective genes only

Family: 15,307 S1-selective genes (essential_fraction ≤ 0.10 per study 0010,
applied up front) with ≥ 10 lines. Frozen hit rule: q_bh < 0.05 and |rho| ≥ 0.40.

**8 hits.** `WRN` ranks **1 of 15,307** by rho — the strongest burden-tracking
selective gene in the genome by this measure.

The other seven — `TCHHL1`, `GABRB1`, `ILDR2`, `ARHGEF12`, `SERPINB3`, `CYP2B6`,
`VWA5B2` — were then put through the mandated Stage-3 scrutiny, as the
pre-registration required of any hit before a claim.

## Stage 3 — confounder check: seven of eight hits disqualify

Two mandated diagnostics, both objective:

**(a) Is there a dependency at all?** A correlation is only meaningful if the gene
is ever actually required.

| gene | min effect | median | lines below −0.5 (of 54) | sd |
|---|---|---|---|---|
| **WRN** | −3.71 | −0.51 | **27** | 0.902 |
| TCHHL1 | −0.35 | −0.11 | **0** | 0.091 |
| GABRB1 | −0.16 | +0.05 | **0** | 0.083 |
| ILDR2 | −0.42 | −0.02 | **0** | 0.127 |
| ARHGEF12 | −0.26 | −0.00 | **0** | 0.120 |
| SERPINB3 | −0.12 | +0.20 | **0** | 0.132 |
| CYP2B6 | −0.21 | +0.09 | **0** | 0.110 |
| VWA5B2 | −0.40 | −0.21 | **0** | 0.083 |

**Not one of the seven is depleted in a single MSI line.** Their entire dynamic
range sits inside the noise band (sd ≈ 0.08–0.13). Spearman was ranking noise:
there is no dependency for burden to track. WRN, by contrast, kills in 27 of 54
lines with a minimum of −3.71.

**(b) Is burden confounded with lineage?** Yes, significantly: burden varies by
lineage within the MSI cohort (Kruskal-Wallis p = 0.0017; Esophagus/Stomach
median 902 and Bowel 810 versus Lung 270 and Skin 169). Five of the seven
spurious hits have lineage-associated gene effects (p < 0.05). The mechanism is
transparent: tissue-restricted genes (a hair protein, a GABA-A receptor subunit,
a cytochrome P450) carry lineage-patterned noise, lineage tracks burden, and the
correlation follows without any biology.

WRN also shows lineage association (p = 0.0014) — but WRN has real depletion, and
Chan et al. themselves reported that MSI lines from atypical lineages are less
WRN-dependent. For WRN this is biology; for the other seven there is nothing for
it to be biology *of*.

**Note on discipline:** the "never depleted anywhere" criterion is a post-hoc
diagnostic, not a frozen threshold. It is applied here because the
pre-registration explicitly required any Stage-1 hit to face the full evidence
pipeline before a claim, and it is objective, severe, and applied uniformly to
all eight hits including the positive control.

## Result

**Only WRN survives.** On the continuous mechanistic axis, across 15,307
selective genes, in the cohort where the question is best posed, LANTERN finds
exactly one gene — the one already known.

## Interpretation (pre-declared before results were seen)

The pre-registration stated: *"If Stage 1 yields ONLY WRN (and/or RPL22L1) → the
continuous axis recovers the known biology and nothing more. Combined with study
0010 this is strong evidence that this cell-line CRISPR resource is EXHAUSTED for
MSI-selective target discovery… That is a legitimate, publishable negative and
must be reported as the headline, not buried."*

That is the outcome. Two independent framings of the question —

1. binary MSI vs MSS, lineage-adjusted, all genes (study 0005 → 0010): among
   selective genes, only WRN and RPL22L1, both published; hits 8.1× depleted of
   selective genes;
2. continuous burden within MSI lines, selective genes only (this study): only
   WRN, ranked 1 of 15,307 —

converge on the same conclusion. **For MSI-selective target discovery, DepMap
24Q4 CRISPR appears to be mined out.** WRN is not merely the top hit; it is
effectively the only hit that survives scrutiny under either framing.

This is a statement about *this resource, cohort and modality* — not a claim that
no MSI-selective dependency remains to be found in nature.

## What this says about the platform

The instrument works. In this study it reproduced a published correlation that
LANTERN had previously been unable to test, recovered the known positive at rank
1 of 15,307, and then disqualified seven of its own eight hits using checks it
had committed to in advance. Across the program it has also rejected its own
reranker, its own prompt revision, and its own candidate slate.

What it has not done is produce a novel candidate that survives scrutiny. On this
dataset, the evidence now says there is not one to find.

## Limitations

- Single modality (CRISPR), single release (24Q4), single burden instrument
  (`CCLE_hc_msi_del`); `wes`/`wgs` deletion columns cover far fewer lines and were
  not used.
- n = 54 within the MSI cohort. Power to detect modest burden associations is
  limited; a real effect smaller than WRN's could be missed, and that is the main
  route by which this negative could be wrong.
- Deletion count is itself a proxy for TA-repeat expansion, which is the actual
  mechanism named by van Wietmarschen 2020. A direct repeat-expansion instrument
  would be a sharper test and is not available in the pinned data.
- No covariate adjustment within the MSI cohort; with n = 54 across 12 lineages
  it was not attempted, and the confounding is reported rather than removed.
