# Research records: reproduction and discovery studies

This directory records LANTERN's reproduction studies — attempts to reproduce
published cancer-dependency or drug-response findings from public data, per
the Reproduction Mode contract in `CLAUDE.md` — and, once that gate is passed,
its Discovery Mode studies.

Reproduction comes before discovery: no large-scale novelty search begins
until at least one meaningful published result has been reproduced here.

The two document families are deliberately different. A reproduction study
judges a published claim and ends in a **verdict** from the fixed vocabulary.
A discovery study has no published claim to judge, so it has **no verdict**:
it emits hypothesis cards showing which evidence layers are present and which
are absent, and its proper reading is always *a computationally supported
candidate that may warrant experimental investigation* — never a finding and
never a treatment.

## Index

| # | Study | Target | Status |
|---|---|---|---|
| [0001](0001-wrn-msi-reproduction.md) | **WRN dependency in MSI cancer cell lines** (`wrn-msi-chan2019`) | Chan EM et al., *Nature* 568:551–556, 2019 — WRN is the top preferential dependency in MSI vs MSS cell lines, in Achilles CRISPR **and** DRIVE RNAi | Executed; [report](0001-wrn-msi-reproduction-report.md) |
| [0002](0002-kras-oncogene-addiction.md) | **KRAS self-dependency in KRAS-mutant cell lines** (`kras-oncogene-addiction-meyers2017`) | Meyers RM et al., *Nat Genet* 49:1779–1784, 2017 — KRAS-mutant lines are "substantially enriched over wild-type for KRAS gene dependency" (qualitative, Fig. 3d) | Executed; [report](0002-kras-oncogene-addiction-report.md) |
| [0004](0004-wrn-26q1-crosscheck.md) | **WRN/MSI robustness check on DepMap 26Q1** (`wrn-msi-26q1-crosscheck`) — **UNPINNED CROSS-CHECK** ([ADR-0008](../adr/0008-data-release-pinning.md) Track 2); corroborates, never replaces, the pinned anchor of 0001; attempted to close the RECQL4 gap, but RECQL4 — absent from 24Q4, present in the 26Q1 matrix — remained UNTESTABLE (measured in only 74/1208 matrix models, so the frozen guardrails exclude it) | Stability of study 0001's pinned result and Chan et al. 2019's headline claim on the newest (unpinnable) release | Executed; [report](0004-wrn-26q1-crosscheck-report.md) |

### Discovery Mode studies (no verdicts, by construction)

| # | Study | Scope | Status |
|---|---|---|---|
| [0003](0003-discovery-mode-groundwork.md) | **Discovery Mode groundwork** | Planning dossier: statistics protocol, PRISM pin, GDC plan, WRN landscape, novelty baseline, `evidence_tier` enum. Contains no LANTERN-computed result | Design source for 0005 |
| [0005](0005-msi-high-discovery-001.md) | **MSI-high selective dependencies and drug-sensitivity links** (`msi-high-discovery`) | Lineage-adjusted CRISPR scan (primary) + DRIVE RNAi corroboration + PRISM 19Q4 AUC drug link, pan-cancer cell lines only | Executed; [report](0005-msi-high-discovery-001-report.md) |
| [0006](0006-literature-subsystem-groundwork.md) | **Literature subsystem groundwork** | Planning dossier for the literature/novelty agent that Discovery Mode v1 deliberately does without | Planning |
| [0007](0007-literature-check-001.md) | **Literature novelty check 001** (`literature-novelty-v1`, scope `v3-lexical-europepmc`) | M-L4 lexical check of the 0005 candidate slate against corpus release `2026-08-17-2`: 4 × KNOWN-BASELINE, 11 × NOVELTY-CHECKED-NEGATIVE (recorded scopes, never novelty claims); zero LLM | Executed; run `2026-08-17-literature-check-016` |
| [0008](0008-ml5-extraction-gate.md) | **M-L5 extraction stage and its fixture gate** | **Instrument-qualification record, not a study**: measurements of the pinned LLM on 23 hand-labelled passages, against thresholds frozen before evaluation. No biological result, no novelty claim, nothing persisted | Executed; gate PASSED ([ADR-0016](../adr/0016-llm-provider-strategy.md) revision) |

Discovery Mode v1 makes **no novelty claim**: it checks candidates only against
the frozen dossier baseline, so an unmatched candidate is `UNCHECKED-NOVEL`,
which means *not checked*. Scoring, layers and that scope string are fixed by
[ADR-0014](../adr/0014-discovery-evidence-scoring.md); the scan statistic by
[ADR-0013](../adr/0013-discovery-statistics.md).

[Proposal 0001](0001-wrn-msi-reproduction.md) is the benchmark presented for
review before any scientific analysis is implemented, as `CLAUDE.md` requires.
It fixes — before a single statistic runs — the verbatim claim and its verified
citations, the two-arm (CRISPR + RNAi) design, the MSI label instrument (the
paper's own labels; no substitution), every declared data and method delta,
the cohort rules, the frozen guardrails, the falsification battery, the verdict
criteria, and the evidence layers that are out of scope. Supporting decisions:
[ADR-0008](../adr/0008-data-release-pinning.md) (release pinning),
[ADR-0009](../adr/0009-msi-label-instrument.md) (MSI label instrument),
[ADR-0010](../adr/0010-north-star-target-selection.md) (target form).

[Proposal 0002](0002-kras-oncogene-addiction.md) is the **stretch** benchmark.
It is deliberately weaker than 0001 and says so up front: the published claim
is a single qualitative sentence pointing at a figure — no effect size, no
p-value, no cohort sizes — so its verdict ceiling is REPRODUCED-DIRECTION and
REPRODUCED-MAGNITUDE is structurally unavailable. Critically, **no verified
flagship paper specifies a KRAS-mutant cohort filter**, so the cohort rule is
LANTERN's own decision, declared as such wherever it appears and recorded in
[ADR-0011](../adr/0011-kras-cohort-definition.md). Its value is that it
exercises the mutation-cohort code path the MSI study never touches and forces
LANTERN to handle a claim with no published number attached.

## Layout

A numbered proposal document per study, plus one directory per study named
after the claim, not the paper:

```text
docs/research/
├── README.md                      # this page
├── NNNN-<slug>.md                 # the benchmark proposal (pre-registration)
└── <slug>/                        # e.g. a biomarker-dependency pair
    ├── study.md                   # the study record (sections below)
    └── study.yaml                 # machine-readable config consumed by
                                   # `lantern reproduce` (future CLI)
```

The numbered proposal is written and reviewed **before** any analysis code
runs; it freezes the claim, cohort rules, guardrails, controls and verdict
criteria. `study.md` is written **after** execution and reports what happened.
Guardrails frozen in the proposal are never adjusted once results are visible —
tuning parameters to force an expected answer is falsification.

The heavy artifacts (cohort tables, statistics, figures, the rendered
reproducibility report) live in the study's run directories under `runs/`;
`study.md` links to them by run ID rather than duplicating them.

## Required sections of `study.md`

Every study record contains, in order:

1. **Original claim** — the finding being reproduced, stated precisely
   (biomarker, dependency/response, direction, effect magnitude as published).
   Quoted or faithfully paraphrased from the source; never sharpened. Any
   **instrument substitution** (different classifier, scoring algorithm or
   label source than the original study used) is declared here, in the claim
   section — not in a footnote — with whatever inter-instrument concordance is
   measurable. An undeclared substitution invalidates the reproduction.
2. **Publication** — full citation: authors, title, journal, year, DOI, and
   PMID/PMCID where available, plus the specific figure/table/section the
   claim comes from. Citations are transcribed from the actual source, never
   reconstructed from memory; anything that cannot be verified against the
   source is labelled `UNVERIFIED`.
3. **Datasets** — every dataset required, with source, exact release/version,
   download URL or identifier, retrieval date, and checksums (mirroring the
   import provenance records).
4. **Cohort** — how the original cohort was defined and how LANTERN
   reconstructed it: selection criteria, inclusion/exclusion rules, lineage
   filters, and final sample counts on both sides, with discrepancies listed.
5. **Statistics** — the methods used (tests, effect sizes, confidence
   intervals, multiple-testing correction), the published values, and
   LANTERN's computed values side by side. Both significance and biological
   effect size are reported.
6. **Comparison** — do the results agree? Every difference is recorded with
   its suspected cause (dataset release drift, cohort mismatch, method
   ambiguity, error in either direction). Disagreement is a result, not a
   failure to hide.
7. **Verdicts** — one verdict per published claim, from the fixed vocabulary in
   `CLAUDE.md` § Reproduction Verdicts (the word "confirmed" is deliberately
   excluded):

   ```text
   REPRODUCED-DIRECTION | REPRODUCED-MAGNITUDE | ATTENUATED | DISCORDANT | UNTESTABLE
   ```

   A claim with no published effect size can never earn REPRODUCED-MAGNITUDE,
   and magnitudes are never inferred from figures. Limitations accompany the
   verdicts and are never empty.

   Verdict targets that are **LANTERN's own pre-registered controls** — e.g. a
   lineage-restricted confounder check with no published contrast behind it —
   are classed `internal-control`
   ([ADR-0012](../adr/0012-internal-control-outcome-vocabulary.md)) and report
   from the parallel vocabulary
   `DIRECTION-HOLDS | DIRECTION-WEAK | DIRECTION-FAILS | UNTESTABLE` under the
   same mechanical branch logic. REPRODUCED-\* is reserved strictly for
   published claims, so a report's headline can never count an internal
   control as an additional reproduction.
8. **Runs** — the run IDs (`runs/<run-id>/`) holding the frozen config,
   provenance chain, intermediates, results, figures, and the generated
   reproducibility report.

## Ground rules

- The study config (`study.yaml`) is version-controlled; each execution
  freezes an immutable copy into its run directory (ADR-0005).
- Literature summaries never substitute for reading and recording the actual
  cited source.
- Negative and conflicting evidence is recorded with the same care as
  agreement.
- A study without complete provenance is incomplete, whatever its outcome.

## Choosing the first benchmark

Per `CLAUDE.md`, the first reproduction target must use publicly available
data, be computationally reproducible, involve cancer dependency or drug
sensitivity, have a clearly stated biomarker, and be small enough for an
end-to-end test. The proposed benchmark and its supporting source are
presented for review before any scientific analysis is implemented.

The first benchmark is
[0001 — WRN dependency in MSI cancer cell lines](0001-wrn-msi-reproduction.md).
It was chosen because the claim is stated in plain prose in an open-access
paper with cohort sizes and a named statistical method; because the paper
supplies its own positive **and** negative controls; because both of its
independent screens (CRISPR and RNAi) are reproducible from pinned public
data; and because it sits inside LANTERN's North Star target form
([ADR-0010](../adr/0010-north-star-target-selection.md)).
