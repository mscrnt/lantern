# ADR-0014: Discovery Mode hypothesis scoring, evidence layers, and novelty scope

- **Status:** Accepted
- **Date:** 2026-08-17
- **Source:** [Groundwork 0003](../research/0003-discovery-mode-groundwork.md) §5.5–§5.7
  (the verified Discovery Mode dossier) and the `CLAUDE.md` sections
  "Research Result Model", "Validation Strategy" and "Discovery Mode".
- **Statistics:** [ADR-0013](0013-discovery-statistics.md) governs the scan;
  this ADR governs what is done with its output.
- **Implementation:** `src/lantern/discover/` (config, cards, stages,
  pipeline), `src/lantern/reports/discovery.py`, first study
  `studies/msi-high-discovery-001.yaml`, tests in `tests/test_discover.py`.

## Context

`CLAUDE.md` requires Discovery Mode to "rank hypotheses using transparent
evidence scoring" while forbidding arbitrary LLM confidence percentages and
requiring that confidence "derive from explicit evidence criteria". It also
requires that LANTERN "explicitly display which evidence layers are present
and absent" and never hide negative evidence.

Two things make a naive scoring scheme dangerous here:

1. **A composite score hides its inputs.** Any weighted combination of effect
   size, q-value and drug evidence produces a number that looks calibrated
   and is not. Ranking by it would reintroduce exactly the "rank highly
   because p is small" failure `CLAUDE.md` forbids.
2. **Absence of evidence has two very different causes.** A gene that the RNAi
   screen never measured and a gene that the RNAi screen measured and
   contradicted are not the same result, and collapsing them into one
   "missing" state is how a pipeline silently converts an untested layer into
   a null result.

Novelty carries its own hazard. The dossier's post-2019 MSI-dependency
baseline (§5.6) is explicitly **not exhaustive** — it came from Europe PMC
queries returning 873 and 846 hits with only top-ranked results reviewed — and
no literature agent exists yet. Anything the pipeline calls "novel" on that
basis would be an unverifiable claim of the kind `CLAUDE.md` classifies as
fabrication risk.

## Decision

### 1. Four pre-registered evidence layers — three counted, one annotation

| Layer | PRESENT when |
|---|---|
| `crispr_dependency` | The gene is a hit in the primary CRISPR arm under the lineage-adjusted moderated model, in the declared direction, meeting the frozen q threshold AND effect floor. |
| `rnai_dependency` | An independent RNAi arm measured the gene and it meets the frozen support rule (direction-concordant, moderated p below the frozen bound, absolute effect at or above the frozen floor). |
| `drug_sensitivity_link` | At least one compound in the pinned drug screen is annotated against the gene by the frozen exact-symbol target rule AND is selectively active in the biomarker-positive cohort under the frozen drug-scan criteria. |
| `lineage_robustness` | The gene is a hit under BOTH the lineage-adjusted moderated model and the naive unadjusted model — the association does not depend on the lineage-model choice. **ANNOTATION ONLY, never counted.** |

Layers are computed from data only. A citation can never satisfy a layer, so
a review article cannot contribute to a score (`CLAUDE.md` policy, made
mechanical).

The first three are **independent measurements**: a CRISPR screen, a separate
RNAi screen, and a drug screen. `lineage_robustness` is not. It compares two
statistics computed on the SAME data, the SAME cohort and the SAME arm, and
the study's own permutation calibration is the argument that one of those two
statistics is lineage-confounded. Counting agreement with a confounded
statistic as equal in weight to corroboration from an independent screen would
let a robustness annotation outrank real corroboration — so it is displayed on
every card, with its status and reason, and contributes nothing to the count
(`lantern.discover.cards.COUNTED_LAYERS` / `ANNOTATION_LAYERS`).

The pre-registered **Benjamini-Yekutieli sensitivity** is displayed the same
way: an annotation row on every card stating whether the candidate meets
`q_by` below the frozen threshold, plus a run-level count of the candidates
that do not. It does not gate candidacy — the frozen rule is BH-primary — but
its result is stated rather than left for a reader to derive from a printed
number.

### 2. Three layer states, not two

`PRESENT` / `ABSENT` / `NOT-MEASURED`. `ABSENT` means measured and failed the
frozen criterion; `NOT-MEASURED` means the assay never covered it. Both are
displayed on every card with the reason recorded, and **neither counts toward
the score**. The distinction is load-bearing: "no PRISM compound in the 19Q4
library annotates WRN as a target" is a fact about the library, not a fact
about WRN.

### 3. The score is a COUNT of INDEPENDENT layers

`evidence_layer_count` is the number of `PRESENT` layers among the three
counted ones. `confidence` is a mechanical restatement of it
(`evidence-layers-N-of-3`). Every card also prints its layer **composition**
(which counted layers are present, and which annotations), so a reader never
has to infer what a number is made of. There is no probability, no weighting,
no calibration, and no LLM confidence anywhere in the card. Ranking is: layer
count descending, then absolute primary-arm effect descending, then
primary-arm BH q ascending, then gene symbol — frozen in the study YAML.
`selectivity_score` is deliberately `null`, with a recorded note explaining
that the layer count plus the per-arm effect sizes and confidence intervals
are the transparent substitute.

### 3b. Every hit is accounted for on its way to a card

The path from primary-arm hits to cards is emitted as a funnel — moderated
hits, hits dropped for being direction-DISCORDANT (with their genes and
statistics), direction-concordant hits, hits disqualified by the frozen support
rule, cards — and the three outcomes sum to the hit count by construction. A
direction-discordant hit (for a dependency scan: the biomarker-positive cohort
is *less* dependent) is a result of the scan, not noise, and is listed in the
negative-evidence section rather than filtered away in silence. The drug layer
is evaluated for disqualified genes too, so a measured-and-negative drug result
survives the loss of its candidate.

### 4. Cards use the CLAUDE.md model plus four dossier fields

The card is the documented research-result model verbatim, extended with:
`nominal_biomarker` and `mechanistic_determinant` as SEPARATE fields (dossier
§5.5: MSI-H is a coarse proxy for TA-repeat expansion load, so no card may
assert the unqualified "biomarker implies dependency"); `evidence_tier` on
every literature record (dossier §5.7 enum); and `novelty_flag` with
`novelty_check_scope`.

`evidence_tier` separations enforced in the schema: `trial_registry_record` is
not `clinical_trial_result` (all six WRN programs are registry records with
`hasResults=false`), and `preprint` is not peer-reviewed.

### 5. Novelty is a scope, never a claim

Discovery Mode v1 checks candidates ONLY against the frozen baseline in the
study YAML. Every card carries
`novelty_check_scope: "dossier-baseline-only (full literature agent pending)"`,
enforced at config load: a study declaring any other scope string is rejected.

- A candidate matching the baseline (by symbol or declared alias) is `KNOWN`,
  with the baseline's verified citations, recorded conflicts and negative
  evidence attached.
- A candidate not matching is `UNCHECKED-NOVEL`, carrying the verbatim note
  that this **means not checked, not novel**. LANTERN makes no novelty claim.

The baseline's own non-exhaustiveness is reproduced in the report.

### 6. Negative evidence is structural

First-class and never a footnote: primary-arm hits disqualified by the frozen
support rule are reported with their statistics; pre-declared absent evidence
(human tumour validation, gastric MSI, covariates beyond lineage, MOA-level
aggregation) is declared in the study YAML BEFORE execution so an absent layer
can never be presented as a null result; and recorded literature conflicts
(e.g. MUS81 vs MRN for TA-repeat cleavage) are shown with both sides and
resolved by neither.

### 7. No verdicts

The reproduction verdict vocabulary (`REPRODUCED-*`, `ATTENUATED`,
`DISCORDANT`) and the internal-control vocabulary (`DIRECTION-*`, ADR-0012)
are reserved for claims that exist. A discovery candidate has no published
claim to be judged against, so Discovery Mode defines, imports and emits no
verdict. A regression test asserts the tokens are absent from `report.md` and
`discovery.json`.

## Alternatives Considered

- **A weighted composite score.** Rejected: it hides its inputs, invites
  comparison across studies that share no scale, and would rank on
  significance by the back door.
- **Two layer states (present/absent).** Rejected: it silently converts
  "never measured" into a negative result, the exact failure mode
  `CLAUDE.md` calls out.
- **Requiring every layer for candidacy.** Rejected: it would suppress
  genuine single-arm candidates and hide the absence pattern that makes a
  card informative. Candidacy is the primary-arm hit plus the frozen
  cross-arm rule; the layer count is a display and a rank key.
- **Counting `lineage_robustness` toward the score** (the v1 behaviour, since
  corrected). Rejected: it made agreement with the study's own naive statistic
  — computed on the same data, cohort and arm, and argued to be
  lineage-confounded by this study's own calibration — worth exactly as much
  as corroboration from an independent RNAi screen, and it demonstrably
  reordered the candidate list in favour of genes with no independent support.
  It is now displayed as an annotation.
- **Calling unmatched candidates "novel".** Rejected outright — with no
  literature agent and a self-declared non-exhaustive baseline, "novel" would
  be an unverifiable claim.
- **Gating support arms on genome-wide FDR.** Rejected: the discovery family
  and its FDR live in the primary arm; re-applying a genome-wide correction to
  a targeted corroboration penalizes it for the size of a family it is not
  part of. The support rule is direction + effect floor + moderated p, with
  `q_bh`/`q_by` reported anyway.
- **MOA-level aggregation of the drug scan in v1** (dossier §3.5). Deferred
  and recorded as an absent analysis, not a null result.

## Consequences

- Cards are comparable within a run and honestly incomparable across runs with
  different frozen criteria — which is the truthful state of affairs.
- The count saturates at three, so ties are common and are broken by effect
  size, not by manufacturing precision.
- Adding a counted layer (human tumour evidence, once the GDC adapter is real)
  changes every card's denominator, so the layer set — and which layers are
  counted rather than annotated — is versioned by this ADR and a change
  requires a new one.
- A candidate can be dropped by the frozen rule and still carry a measured
  result worth reading, so the drug layer is evaluated for disqualified genes
  too and the direction-discordant hits are reported with their statistics.
- The novelty scope string is a load-bearing constant
  (`lantern.discover.config.NOVELTY_SCOPE`). It may only change when a real
  literature agent exists, and changing it requires a new ADR describing what
  was actually searched.

## References

Reproduced from the verified-citations register of
[Groundwork 0003](../research/0003-discovery-mode-groundwork.md) §7; nothing is
cited from memory.

| Citation | IDs |
|---|---|
| Chan EM, "WRN helicase is a synthetic lethal target in microsatellite unstable cancers," *Nature*, 2019 | DOI `10.1038/s41586-019-1102-x`; PMID 30971823 |
| van Wietmarschen N, "Repeat expansions confer WRN dependence in microsatellite-unstable cancers," *Nature*, 2020 | DOI `10.1038/s41586-020-2769-8`; PMID 32999459 |
| Borck PC, "SKI complex loss renders 9p21.3-deleted or MSI-H cancers dependent on PELO," *Nature*, 2025 | DOI `10.1038/s41586-024-08509-3`; PMID 39910293 |
| Prindle V, "Synthetic lethality of mRNA quality control complexes in cancer," *Nature*, 2025 | DOI `10.1038/s41586-024-08398-6`; PMID 39910291 |
| Castro J, "A Potent, Selective, Small-Molecule Inhibitor of DHX9 Abrogates Proliferation of Microsatellite Instable Cancers with Deficient Mismatch Repair," *Cancer Research*, 2025 | DOI `10.1158/0008-5472.can-24-0397`; PMID 39589774 |
| Weinstein HNW, "RPL22 is a tumor suppressor in MSI-high cancers and a splicing regulator of MDM4," *Cell Reports*, 2024 | DOI `10.1016/j.celrep.2024.114622`; PMID 39146182 |
| Ma T, "CRISPR Screening Identifies SMARCAL1 and MRN as Modulators of WRN Dependency in MSI-H Colorectal Cancer," *Cancer Research*, 2026 | DOI `10.1158/0008-5472.can-26-1023`; PMID 42484294 |
| Corsello SM, "Discovering the anti-cancer potential of non-oncology drugs by systematic viability profiling," *Nature Cancer*, 2020 | DOI `10.1038/s43018-019-0018-6`; PMID 32613204 |
