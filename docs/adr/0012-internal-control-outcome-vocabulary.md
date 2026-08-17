# ADR-0012: Outcome vocabulary for internal-control verdict targets

- **Status:** Accepted
- **Date:** 2026-08-17
- **Study prompting the decision:** `kras-oncogene-addiction-meyers2017`
  ([proposal 0002](../research/0002-kras-oncogene-addiction.md)); applies to
  every reproduction study from now on

## Context

`CLAUDE.md` § Reproduction Verdicts fixes the vocabulary for reproduction
claims:

```text
REPRODUCED-DIRECTION | REPRODUCED-MAGNITUDE | ATTENUATED | DISCORDANT | UNTESTABLE
```

and defines REPRODUCED-DIRECTION as "the published direction/ranking holds in
our analysis". That definition presupposes a *published* direction.

Study 0002 exposed a gap. Its verdict-target list contains, alongside the one
published claim (KRAS self-dependency, Meyers et al. 2017 Fig. 3d), three
**lineage-restricted confirmations** (Bowel, Lung, Pancreas). Those three are
LANTERN's own pre-registered confounder controls against the heavy lineage
collinearity of KRAS mutation status — their own `published` fields state
verbatim that *"No lineage-restricted KRAS statement is published for this
claim."* Under the original implementation they nevertheless reported
**REPRODUCED-DIRECTION** when they passed, so a reader skimming the verdict
column could count three-plus reproductions where exactly one published claim
exists. Review flagged this as vocabulary stretch: transparent in context
(every row disclosed the absence of a published contrast) but wrong at the
headline level.

## Decision

1. **Verdict targets carry a `target_class`**: `published-claim` (default) or
   `internal-control`. An internal-control target is one LANTERN itself
   pre-registered with **no published statement behind it** (e.g. a
   lineage-restricted confounder check). `per_line_concordance` targets can
   never be internal controls — they compare against published per-line values
   by definition.
2. **REPRODUCED-\* is reserved strictly for published claims.**
   Internal-control targets report from a parallel vocabulary produced by the
   **same mechanical branch logic** with only the labels changed:

   ```text
   published-claim        internal-control
   REPRODUCED-DIRECTION   DIRECTION-HOLDS
   ATTENUATED             DIRECTION-WEAK
   DISCORDANT             DIRECTION-FAILS
   UNTESTABLE             UNTESTABLE
   ```

   No threshold, guardrail, or branch condition changed — only the reported
   word. Relabeling an outcome is not retuning a criterion, so applying this
   to a pre-registered study does not touch what was frozen.
3. **Reports annotate the class.** The comparison table renders internal
   outcomes as e.g. `**DIRECTION-HOLDS** (internal control)`, the criterion
   text states the internal vocabulary and cites this ADR, and
   `reproduction.json` carries `target_class` per verdict row.
4. **`CLAUDE.md` is unchanged.** Its fixed vocabulary governs reproduction
   claims; internal controls are not reproduction claims, which is exactly the
   point of separating them.

## Alternatives Considered

- **Keep REPRODUCED-DIRECTION with a disclosing `published` field** (the
  as-reviewed state). Rejected: the disclosure lives two columns away from the
  headline word, and headline words travel without their context.
- **An `INTERNAL-` prefix on the existing words**
  (`INTERNAL-REPRODUCED-DIRECTION`). Rejected: it still contains "REPRODUCED"
  and still reads as a reproduction on a skim.
- **A separate `target class` column in the verdict table.** Rejected as the
  primary mechanism (kept as JSON field): the WRN report's table layout would
  change, and a column is easier to overlook than a different verdict word.
- **Excluding internal controls from the verdict table entirely.** Rejected:
  they are pre-registered falsification machinery and their outcomes must stay
  as visible as the claims they guard — an internal control that FAILS must be
  impossible to hide.

## Consequences

- Study 0002's three lineage-restricted targets are `internal-control`; its
  headline now contains exactly one REPRODUCED-* row, matching the one
  published claim. Study 0001 declares no internal-control targets, so its
  reports and committed artifacts are byte-identical under this change.
- The proposal document of study 0002 (§10) carries a dated amendment noting
  the relabeling; the mechanical criteria remain exactly as pre-registered.
- Future studies must classify every LANTERN-invented control target as
  `internal-control` at pre-registration time; classifying one as
  `published-claim` requires a published statement to point at.
