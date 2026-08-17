"""Markdown report rendering for the synthetic demo run.

The rendered report opens with the mandatory synthetic-data banner and states
explicitly that the recovered effect was planted by construction: this report
demonstrates LANTERN infrastructure only, never biology. Evidence layers
beyond the synthetic dependency comparison are explicitly marked absent —
negative evidence is never hidden.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd

from lantern.datasets.synthetic import SYNTHETIC_LABEL

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

#: Evidence layers (CLAUDE.md style) that a real candidate would need and that
#: this synthetic demo, by definition, does not have.
ABSENT_EVIDENCE_LAYERS: tuple[str, ...] = (
    "real CRISPR dependency data (DepMap)",
    "mutation association in human tumors (GDC/TCGA)",
    "expression evidence",
    "drug sensitivity evidence",
    "human tumor evidence",
    "known biological mechanism",
    "literature support",
)


def _fmt(value: float, spec: str = "+.3f") -> str:
    return format(value, spec)


def _markdown_table(header: list[str], rows: list[list[str]]) -> str:
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
    ]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return "\n".join(lines)


def render_demo_report(
    path: Path,
    *,
    run_id: str,
    slug: str,
    seed: int,
    biomarker: str,
    n_mutant: int,
    n_wildtype: int,
    results: pd.DataFrame,
    fdr_alpha: float,
    confidence_level: float,
    top_n: int,
    n_significant: int,
    designed_gene: str,
    figure_relpath: str,
    software: Mapping[str, str],
) -> str:
    """Render ``report.md`` for the synthetic demo run and return the text.

    ``results`` must carry columns ``gene``, ``n_mutant``, ``n_wildtype``,
    ``mean_mutant``, ``mean_wildtype``, ``mean_difference``, ``cohens_d``,
    ``t_statistic``, ``p_value``, ``q_value``, ``ci_low``, ``ci_high`` and be
    sorted with the most significant genes first.
    """
    top = results.head(top_n)
    top_rows = [
        [
            str(rank),
            f"`{row['gene']}`",
            _fmt(float(row["mean_mutant"])),
            _fmt(float(row["mean_wildtype"])),
            _fmt(float(row["mean_difference"])),
            _fmt(float(row["cohens_d"])),
            f"[{_fmt(float(row['ci_low']))}, {_fmt(float(row['ci_high']))}]",
            f"{float(row['p_value']):.2e}",
            f"{float(row['q_value']):.2e}",
        ]
        for rank, row in enumerate(top.to_dict("records"), start=1)
    ]
    top_gene = str(top.iloc[0]["gene"])

    versions = ", ".join(f"{name} {version}" for name, version in sorted(software.items()))
    evidence_lines = [
        "✓ synthetic cohort dependency difference (planted BY CONSTRUCTION - not evidence)",
    ]
    evidence_lines.extend(f"✗ {layer} - absent" for layer in ABSENT_EVIDENCE_LAYERS)
    evidence_block = "\n".join(evidence_lines)

    text = f"""# LANTERN Synthetic Demo Report

**Run:** `{run_id}`

> ## {SYNTHETIC_LABEL}
>
> Every input to this run was generated in-process by
> `lantern.datasets.synthetic` from seed `{seed}`. The top-ranked gene
> (`{designed_gene}`) carries a dependency shift planted **by construction**
> in the generator specification; recovering it demonstrates that LANTERN's
> run, storage, statistics, provenance, and reporting infrastructure works
> end-to-end. It supports **no biological conclusion whatsoever**.

## Question

Which synthetic genes show differential dependency between synthetic cell
lines carrying the fake biomarker `{biomarker}` and those without it?

(The answer is known in advance: the generator plants the effect in
`{designed_gene}`. This run checks that the pipeline recovers it.)

## Cohort

| group | n |
| --- | --- |
| {biomarker} mutant | {n_mutant} |
| wildtype | {n_wildtype} |
| total | {n_mutant + n_wildtype} |

## Methods

- Per-gene cohort comparison: Welch's two-sample t-test,
  `scipy.stats.ttest_ind(equal_var=False)`, two-sided.
- Multiple-testing correction: Benjamini-Hochberg FDR,
  `scipy.stats.false_discovery_control(method="bh")`, one family across all
  {len(results)} genes.
- Effect sizes: Cohen's d (pooled sample SD) and difference in means
  (mutant minus wildtype), with the {confidence_level:.0%} Welch confidence
  interval on the mean difference.
- Deterministic: single seed `{seed}` drives all data generation; no other
  randomness is used.
- Software: {versions}.

## Results

Top {len(top_rows)} of {len(results)} genes by q-value:

{
        _markdown_table(
            [
                "rank",
                "gene",
                "mean (mutant)",
                "mean (wildtype)",
                "mean diff",
                "Cohen's d",
                f"{confidence_level:.0%} CI (diff)",
                "p-value",
                "q-value",
            ],
            top_rows,
        )
    }

Genes with q < {fdr_alpha:g}: **{n_significant}**. Top gene by q-value:
`{top_gene}` (designed gene: `{designed_gene}`).

Full per-gene table: `results/differential_dependency.parquet`;
machine-readable summary: `results/summary.json`.

## Figure

![Effect size vs FDR-adjusted significance]({figure_relpath})

## Evidence layers

```text
{evidence_block}
```

Conclusion: this is an infrastructure exercise on labeled synthetic data.
No candidate, hypothesis, or biological claim of any kind follows from it.

## Limitations

- All data are synthetic; the "discovered" effect exists because the
  generator put it there.
- The noise model (i.i.d. Gaussian) is far simpler than real dependency
  screens; no lineage, batch, or confounder structure exists to correct for.

## Reproducibility

- Run ID: `{run_id}`
- Seed: `{seed}`
- Frozen configuration: `config.yaml` (immutable, sha256-recorded in
  `metadata.json`)
- Provenance chain: `provenance.json`
  (source_dataset -> imported_artifact -> analysis -> result)
- Reproduce with: `lantern demo --seed {seed} --slug {slug}`
  (allocates a new run ID; statistical outputs are identical for the same
  seed)
"""
    path.write_text(text, encoding="utf-8")
    return text
