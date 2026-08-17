# Discovery proposal 0005 — MSI-high selective dependencies and drug-sensitivity links (Discovery Mode v1)

- **Study slug:** `msi-high-discovery` (`studies/msi-high-discovery-001.yaml`,
  study id `msi-high-discovery-001`)
- **Document type:** pre-registration for a **DISCOVERY** study — not a
  reproduction, not a robustness check
- **Status:** executed; see the [report](0005-msi-high-discovery-001-report.md)
- **Date:** 2026-08-17
- **Design source:** the verified dossier
  [0003](0003-discovery-mode-groundwork.md) (statistics protocol §2, PRISM pin
  §3, novelty baseline §5.6, `evidence_tier` enum §5.7)
- **Decisions:** [ADR-0013](../adr/0013-discovery-statistics.md) (scan
  statistics), [ADR-0014](../adr/0014-discovery-evidence-scoring.md) (evidence
  scoring, layers, novelty scope), [ADR-0008](../adr/0008-data-release-pinning.md)
  (release pinning), [ADR-0009](../adr/0009-msi-label-instrument.md) (MSI label
  instrument), [ADR-0010](../adr/0010-north-star-target-selection.md) (target
  form)
- **Reproduction gate:** **PASSED** — study
  [0001](0001-wrn-msi-reproduction.md), run
  `2026-08-17-wrn-msi-chan2019-002`
- **Verdicts:** **none, by construction.** Discovery Mode has no verdict
  vocabulary; a candidate has no published claim to be judged against.

> **The output of this study is a list of computationally supported candidates
> that may warrant experimental investigation.** It is not a finding, not a
> validated result, not a novelty claim, and not a treatment. Nothing in it
> supports any statement about treatment for any person.

---

## 1. Why this study, and why only now

`CLAUDE.md` forbids large-scale novelty searching "until at least one
meaningful published result has been successfully reproduced". That gate is
passed (study 0001, both arms REPRODUCED-DIRECTION), which is what licenses a
systematic scan.

Study 0001 also produced the measurement that dictates this study's statistic:
its lineage-preserving permutation null was ~10x hotter than its naive null
(mean hits 0.01 → 0.10 CRISPR, 0.02 → 0.23 DRIVE). That gap is unmodelled
lineage confounding, and the PRISM MSI slice shows the same entanglement from
the other side (uterus is MSI-majority in this panel while gastric is
MSS-majority). A pooled unadjusted scan would report lineage effects as
biomarker effects, so Discovery Mode runs on the lineage-adjusted moderated
statistic of ADR-0013 — with the naive statistic run beside it on the same
family, because the difference between the two is itself a reportable result.

## 2. Question

> Which genes show a lineage-adjusted selective CRISPR dependency in MSI-high
> cancer cell lines; which of those are corroborated by an independent RNAi
> screen; and which of those have any drug-sensitivity link in the PRISM
> Repurposing 19Q4 secondary screen?

Every answer is a candidate for experimental investigation, never a treatment.

## 3. Data (all pinned, all already on disk)

| Role | Source | Pin |
|---|---|---|
| CRISPR dependency (primary arm) | DepMap Public 24Q4 Chronos gene effect | `10.25452/figshare.plus.27993248.v1` |
| RNAi dependency (support arm) | DEMETER2 v6, Project DRIVE | `10.6084/m9.figshare.6025238.v6` |
| Drug sensitivity (support arm) | PRISM Repurposing 19Q4 secondary dose-response | `10.6084/m9.figshare.9393293.v4` |
| Biomarker labels | Ghandi et al. 2019 CCLE `CCLE_MSI_call` | PMC6697103 |
| Lineage covariate | DepMap 24Q4 `Model.csv` `OncotreeLineage` | as above |

**Instrument declaration (claim section, not a footnote).** Cohort labels are
Ghandi et al. 2019 **computational MSI inferences**, not the clinical
MSI-H/MSI-L/MSS PCR panel, not MSIsensor2, and not an orthogonally validated
assay. Their error rate propagates into every FDR reported by this study.

**Statistic declaration (also not a footnote).** The dossier's §3.5 PRISM
design specifies a rank-based test with median AUC difference and Cliff's
delta. This study substitutes the same lineage-adjusted moderated-t model used
by the dependency arms, applied to raw AUC, because no rank-based test in that
sketch admits a lineage covariate and this cohort demonstrably needs one. The
substitution, its rationale and its consequences are frozen verbatim in the
study YAML (`prism.statistic_declaration`) and rendered in the report; the
rank-based statistic is therefore an **absent** analysis, not a null result.

## 4. What is frozen before execution

Everything below is fixed in `studies/msi-high-discovery-001.yaml` and never
tuned after seeing results. Tuning a threshold to produce a nicer candidate
list is falsification.

- **Model:** `score ~ intercept + C(OncotreeLineage) + biomarker`, biomarker
  term LAST, empirical-Bayes moderated *t* via pinned `inmoose==0.9.1`;
  effects are the UNSHRUNK coefficients in native units.
- **Guardrails:** dependency arms — ≥10 models per cohort arm, ≤0.2 missing
  fraction per arm, BH q < 0.05 **and** |effect| ≥ 0.2 (study 0001's floors,
  reused unchanged); PRISM — ≥10 lines per arm, ≤0.2 missing, q < 0.05 and
  |AUC effect| ≥ 0.1 (derived from the documented AUC scale before any
  MSI-vs-MSS AUC statistic existed).
- **FDR:** BH primary per (arm × biomarker) family, BY reported alongside as
  the pre-registered dependence-robust sensitivity. Families are never pooled.
- **Candidate rule:** primary-arm moderated hit in the declared direction;
  a support arm that MEASURED the gene and fails the frozen support rule
  disqualifies it (reported as negative evidence); a support arm that never
  measured it yields NOT-MEASURED, an absent layer and never a null result.
- **Regression gate:** WRN must still rank 1 among direction-concordant
  moderated hits in BOTH dependency arms before any candidate is reported.
  Evaluated and recorded on every run; `halt_on_failure` is set.
- **Ranking:** count of PRESENT **independent** evidence layers (CRISPR, RNAi,
  drug link) descending, then |primary coefficient|, then q_bh, then symbol.
  `lineage_robustness` is displayed on every card and never counted — it
  compares two statistics on the same data, and this study's own calibration
  argues one of them is confounded.
- **Novelty scope (binding):** `dossier-baseline-only (full literature agent
  pending)`. A candidate off the baseline is `UNCHECKED-NOVEL`, which means
  **not checked** — never "novel".
- **Seed:** `20190411` for every randomized component.

## 5. Pre-declared absent evidence

Declared here, before execution, so no absent layer can later be presented as
a null result: no human tumour or clinical cohort (the GDC adapter is still a
stub, so `tumor_evidence` is empty by construction); no standalone gastric
test (3 MSI gastric lines); no covariate beyond lineage (PRISM pool/culture
confounders imported but unused); no MOA-level aggregation; no rank-based
PRISM statistic; no literature search; no experimental validation of any kind.

## 6. What would make this study wrong

Recorded before the run, in the spirit of the falsification battery of 0001:

- **The anchor moving.** If WRN is no longer rank 1 under lineage adjustment,
  the adjusted statistic — not the candidate list — is what needs explaining.
  The regression gate halts the run.
- **A hot moderated null.** The seeded within-lineage permutation calibration
  runs on both statistics over an identical subsample. If the moderated null
  is not cooler, the adjustment did not do what it was adopted to do, and
  ADR-0013's MixedLM escalation criterion applies.
- **The labels.** Same-instrument agreement (1330/1330 with Chan's column) is
  not independent validation, and a systematic error in the MSI inference
  would propagate silently into every q-value here.
- **The biomarker being a proxy.** MSI-H stands in for TA-dinucleotide repeat
  expansion load, which this study does not measure. Cards keep
  `nominal_biomarker` and `mechanistic_determinant` as separate fields
  precisely so no output can assert the unqualified form.

## 7. Runs

| Run | Purpose |
|---|---|
| `2026-08-17-msi-high-discovery-012` | Executed study; artifacts under `runs/<run-id>/` (config, provenance, per-arm Parquet, `discovery.json`, `report.md`), rendered as [report 0005](0005-msi-high-discovery-001-report.md) |

**Pre-registration caveat, recorded rather than glossed.** `runs/` is
gitignored by design, and the study YAML was **not committed** when the run
consumed it — so the freezing evidence available to a reader is the sha256 of
the contract recorded by the run itself, which proves the run used that exact
file but not that the file predates the results. Every discovery run now
records this state as data (`pre_registration.status` in `discovery.json`, a
section in the report). Committing the contract before the next execution is
the fix, and until then the status line reads `UNCOMMITTED` on purpose.
Run ids carry a per-calendar-day sequence shared by every study, so gaps in a
study's numbering are other studies' runs, never missing runs of this one.
