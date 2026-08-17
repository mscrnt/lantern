# ADR-0010: North Star — selecting MSI-high cancer as the target form

- **Status:** Accepted
- **Date:** 2026-08-16

## Context

Until now LANTERN's stated direction was methodological: *identify
cancer-specific genetic dependencies and determine whether existing drugs or
known compounds may exploit those dependencies.* That is a description of a
pipeline, not of an ambition. It gives no basis for deciding which datasets to
deepen, which reproductions to attempt, or which hypotheses are worth ranking
first — every cancer looks equally deserving, so the platform drifts toward
whatever data is easiest.

Project direction on 2026-08-16 set a long-term ambition: LANTERN should aim to
**contribute materially to solving one form of cancer**. That forces a choice
of form, and a choice of form is exactly the kind of decision `CLAUDE.md`
forbids making silently.

The choice interacts with the platform's actual constraints. LANTERN is
local-first, CPU-first, has no covariate-adjustment machinery, and depends
entirely on public data. A target form whose biomarker is fuzzy, whose public
data is thin, or whose literature offers no reproducible anchor would put the
platform's first milestone out of reach.

## Decision

**LANTERN's North Star target form is MSI-high cancer** — microsatellite-
instable colorectal, endometrial, and gastric cancers. This ADR is the
target-selection record referenced by the North Star section of `CLAUDE.md`.

Four selection reasons, in the order they carried weight:

1. **A well-defined disease class with a clean, measurable biomarker.** MSI
   status is a binary-ish call with established classifiers and published
   per-line label sets. Compare the alternative of an oncogene-addiction target
   where no flagship paper specifies its own cohort rule — LANTERN would be
   inventing the cohort and calling it a reproduction.
2. **A validated flagship vulnerability that anchors reproduction.** WRN
   synthetic lethality in MSI cancers is stated in plain prose, in an
   open-access paper, with cohort sizes, a named statistical method, two
   independent screens, a named second-ranked hit, and an explicit published
   negative control set. A first benchmark that can demonstrate which genes
   should *not* come out is worth more to LANTERN's credibility than one that
   only confirms the obvious.
3. **Deep public data coverage** across CRISPR dependency, RNAi dependency,
   drug screens, and tumour genomics — so the multi-layer evidence model in
   `CLAUDE.md` § Validation Strategy can actually be populated for this form,
   layer by layer, rather than stalling after one.
4. **An active clinical frontier**, so a computationally supported hypothesis
   has a plausible path to experimental follow-up by groups already working on
   the disease class. A hypothesis nobody can act on is a hypothesis that dies
   in a run directory.

**Operational definition of progress toward "solving".** LANTERN succeeds by
producing novel, reproducible, multi-evidence therapeutic hypotheses for the
target form that are strong enough for experimental groups to act on — **and by
killing weak hypotheses before they waste laboratory effort.** The second half
is not decoration: negative results that prevent wasted wet-lab work are
first-class output, and are reported with the same care as positive ones.

**What this decision does not license.** The ambition does not relax any
integrity rule. LANTERN itself cannot solve cancer: wet-lab validation and
clinical development are outside its boundary. Its outputs are never described
as treatments or cures, never as demonstrated therapeutic effects, and never as
medical advice. The strongest permitted claim remains *"we found a
computationally supported candidate that may warrant experimental
investigation."*

**Revisit clause (explicit and binding).** The target-form choice **should be
revisited if evidence shows the platform can contribute more elsewhere.**
Concretely, this ADR is superseded — not quietly reinterpreted — if any of the
following becomes true:

- the MSI-high evidence layers saturate, so additional LANTERN work adds no
  discriminating signal;
- the reproduction anchor fails to reproduce and the failure is traced to the
  target form rather than to LANTERN;
- another form's public data and literature offer a materially better ratio of
  actionable hypotheses to platform effort;
- experimental collaborators indicate the bottleneck for this form is not
  hypothesis generation.

Revisiting means writing a superseding ADR with the evidence, not editing this
one.

## Alternatives Considered

- **Stay form-agnostic.** Rejected: it is the status quo that produced no
  prioritisation. Being agnostic sounds humble but in practice means the
  platform optimises for whatever is convenient, and the evidence layers never
  get deep anywhere.
- **A KRAS-mutant / oncogene-addiction target form.** Rejected as the North
  Star. The strongest verified flagship statement available is qualitative
  ("substantially enriched over wild-type") with no effect size, no *p* value
  and no cohort definition; the mutant cohort is documented to be
  intrinsically heterogeneous (dependent and non-dependent classes), which
  attenuates any mean-based effect; and pan-cancer mutation status is heavily
  collinear with lineage, which LANTERN cannot adjust for. It survives as a
  useful secondary pipeline exercise, not as a direction.
- **A broad tissue-defined form (e.g. "colorectal cancer").** Rejected: the
  biomarker is lineage, and lineage is precisely the confounder LANTERN is
  least equipped to disentangle. MSI-high cuts *across* lineages, which lets
  the lineage-restricted and lineage-preserving controls do real work.
- **A rare cancer with unmet need.** Rejected for now on data grounds: thin
  public cell-line and tumour coverage would leave most evidence layers empty
  and most statistics underpowered — the platform would produce confident-
  looking output from very little evidence, the exact failure mode `CLAUDE.md`
  exists to prevent.

## Consequences

- Dataset, adapter and evidence-layer work is now prioritised by relevance to
  MSI-high cancer; general-purpose capability is built where the target form
  needs it, not speculatively.
- The first reproduction benchmark follows directly from the choice: WRN
  dependency in MSI cell lines
  ([`docs/research/0001-wrn-msi-reproduction.md`](../research/0001-wrn-msi-reproduction.md)),
  which also forces the MSI label instrument decision
  ([ADR-0009](0009-msi-label-instrument.md)) and the release pinning policy
  ([ADR-0008](0008-data-release-pinning.md)).
- Discovery Mode, when it arrives, starts inside this form rather than
  scanning everything — smaller, more defensible search spaces with a real
  literature-novelty check available.
- LANTERN accepts a concentration risk: if MSI-high turns out to be the wrong
  bet, effort spent deepening it is partially sunk. The revisit clause above,
  and the requirement to supersede this ADR in writing, are the mitigation.
- Every report for this form must carry the safety boundary explicitly. An
  ambitious North Star raises, not lowers, the bar on how carefully results are
  described.
