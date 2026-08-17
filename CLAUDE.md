# Project LANTERN

**Learning-Assisted Network for Tumor Evidence, Research, and Nomination**

Project LANTERN is a local-first computational cancer research platform for discovering, reproducing, and ranking testable hypotheses from public biomedical datasets.

The primary initial research direction is:

> Identify cancer-specific genetic dependencies and determine whether existing drugs or known compounds may exploit those dependencies.

This project is for **hypothesis generation and computational research**, not clinical diagnosis or treatment recommendations.

---

# Core Philosophy

LANTERN must separate:

1. **Observed evidence**
2. **Computed results**
3. **Statistical inference**
4. **Literature-supported interpretation**
5. **LLM-generated hypotheses**

Never present an LLM-generated claim as experimental evidence.

Every important conclusion must be traceable back to its originating data, computation, paper, model, or API response.

Reproducibility is more important than producing exciting results.

---

# Hardware

Development workstation:

* GPU: NVIDIA RTX 5090, 32 GB VRAM
* CPU: AMD Ryzen 9 9950X3D
* RAM: 128 GB
* Primary OS target: Linux / WSL2
* Docker available
* CUDA GPU acceleration should be used where beneficial

Prefer workloads that can run locally.

Do not assume cloud resources are available.

---

# Initial Goal

Build an MVP capable of answering questions similar to:

> Which genes are unusually essential to cancer cells carrying mutation X?

Then:

> Are there known drugs or compounds targeting those genes, proteins, or associated pathways?

Then:

> Is there independent evidence supporting or contradicting this hypothesis?

The MVP should initially focus on **reproducing known published findings** before attempting novel discovery.

Only after successful reproduction should the pipeline search for previously unreported associations.

---

# North Star

*Added 2026-08-16 by project direction; see docs/adr/ for the target-selection record.*

LANTERN's long-term ambition is to contribute materially to solving **one form of cancer**.

The selected target form is **MSI-high cancer** (microsatellite-instable colorectal, endometrial, and gastric cancers), chosen because:

* it is a well-defined disease class with a clean, measurable biomarker (MSI status);
* it carries a validated flagship vulnerability (WRN synthetic lethality) that anchors reproduction;
* public data coverage is deep across CRISPR, RNAi, drug screens, and tumor genomics;
* it is an active clinical frontier, so novel computational hypotheses have a path to experimental follow-up.

**Operational definition of progress toward "solving":** LANTERN succeeds by producing novel, reproducible, multi-evidence therapeutic hypotheses for the target form that are strong enough for experimental groups to act on — and by killing weak hypotheses before they waste laboratory effort.

This ambition does not relax the integrity rules. LANTERN itself cannot solve cancer: wet-lab validation and clinical development are outside its boundary, and it must never describe its outputs as treatments or cures. The target-form choice should be revisited if evidence shows the platform can contribute more elsewhere.

---

# Initial Data Sources

Design adapters rather than tightly coupling the application to any one dataset.

Priority sources include:

## DepMap

Use for:

* CRISPR gene dependency data
* cancer cell-line metadata
* mutation status
* expression data
* drug sensitivity where available

Primary purpose:

Identify selective vulnerabilities in cancer subtypes.

## NCI Genomic Data Commons / TCGA

Use for:

* tumor mutation data
* gene expression
* cancer subtype information
* clinical and genomic cohort analysis

Primary purpose:

Determine whether dependencies discovered in cell lines correspond to features observed in human tumors.

## PubChem

Use for:

* compound structures
* known targets
* bioassays
* chemical identifiers

## PubMed / Europe PMC

Use for literature discovery and evidence gathering.

Do not allow literature summaries to replace reading and recording the actual cited source.

Additional sources can be added later.

## Data Release Policy

*Added 2026-08-16 after the DepMap 24Q4/26Q1 pinnability investigation.*

Two tracks, both legitimate, never conflated:

* **Pinned anchors** — releases with a version DOI, stable auth-free URLs, and publisher-supplied checksums. Reproduction studies and any result LANTERN stakes credibility on must anchor to a pinned release, even when newer unpinnable data exists.
* **Newest-data cross-checks** — portal-only or otherwise unpinnable current releases may be used for discovery and corroboration, with locally computed checksums recorded and the result explicitly labeled as anchored to an unpinnable source.

When a newer release is unpinnable, record the tradeoff in provenance rather than silently preferring either recency or stability.

---

# Research Pipeline

Conceptual pipeline:

```text
Cancer subtype / mutation
        |
        v
Genomic cohort selection
        |
        v
DepMap dependency analysis
        |
        v
Candidate vulnerability genes
        |
        v
Pathway / protein mapping
        |
        v
Known drug / compound search
        |
        v
Drug sensitivity evidence
        |
        v
Literature evidence
        |
        v
Cross-dataset validation
        |
        v
Candidate hypothesis ranking
        |
        v
Research report
```

Each stage must save intermediate results.

A failed later stage must not require recomputing the entire pipeline.

---

# Architecture

Prefer Python.

Recommended structure:

```text
lantern/
├── CLAUDE.md
├── README.md
├── pyproject.toml
├── .env.example
├── docker/
├── docs/
│   ├── architecture/
│   ├── research/
│   └── adr/
├── data/
│   ├── raw/
│   ├── processed/
│   ├── cache/
│   └── results/
├── notebooks/
├── scripts/
├── tests/
└── src/
    └── lantern/
        ├── api/
        ├── cli/
        ├── config/
        ├── datasets/
        │   ├── depmap/
        │   ├── gdc/
        │   ├── pubchem/
        │   └── literature/
        ├── analysis/
        │   ├── dependency/
        │   ├── genomics/
        │   ├── statistics/
        │   └── validation/
        ├── compounds/
        ├── pathways/
        ├── literature/
        ├── models/
        ├── agents/
        ├── reports/
        └── provenance/
```

Business logic should live in reusable Python modules rather than notebooks.

Notebooks are for exploration and visualization.

---

# Data Provenance

This is a critical feature.

Every dataset import must record:

* source
* dataset name
* release/version
* download URL or identifier
* retrieval date
* checksum where practical
* transformation steps
* filters applied
* software version
* relevant parameters

Every derived artifact should maintain a provenance chain.

Example:

```text
hypothesis
 -> drug ranking
 -> dependency result
 -> DepMap release
 -> source files
```

A result without provenance should be considered incomplete.

---

# Research Result Model

Represent hypotheses as structured data.

Example:

```json
{
  "cancer_type": "example",
  "biomarker": "example mutation",
  "candidate_gene": "GENE1",
  "candidate_compound": "Compound A",
  "dependency_effect": null,
  "selectivity_score": null,
  "drug_sensitivity_score": null,
  "tumor_evidence": [],
  "literature_support": [],
  "literature_conflicts": [],
  "confidence": "unrated",
  "status": "hypothesis",
  "provenance": []
}
```

Do not use arbitrary LLM confidence percentages.

Confidence should ultimately derive from explicit evidence criteria.

---

# Statistical Requirements

Avoid simple correlation hunting.

Analyses should consider, where applicable:

* sample size
* effect size
* confidence intervals
* multiple-hypothesis correction
* false discovery rate
* confounding variables
* tissue lineage
* mutation co-occurrence
* expression differences
* batch effects

Prefer established statistical methods over custom heuristics.

Never rank something highly merely because its p-value is small.

Record both statistical significance and biological effect size.

---

# Validation Strategy

A candidate should become more interesting only when independent evidence agrees.

Possible evidence layers:

```text
CRISPR dependency
+
mutation association
+
expression evidence
+
drug sensitivity
+
human tumor evidence
+
known biological mechanism
+
literature support
```

Not every candidate requires every layer.

However, LANTERN should explicitly display which evidence layers are present and absent.

Negative evidence is important and must not be hidden.

---

# Reproduction Mode

The first major milestone is **REPRODUCTION MODE**.

Select published cancer dependency or drug-response findings and attempt to reproduce them using public data.

For each reproduction:

1. Record the original claim.
2. Record the publication.
3. Identify required datasets.
4. Reproduce cohort selection.
5. Reproduce statistics.
6. Compare calculated results to published findings.
7. Record differences.
8. Produce a reproducibility report.

## Reproduction Verdicts

*Added 2026-08-16.* Every reproduction claim receives exactly one verdict from this fixed vocabulary — the word "confirmed" is deliberately excluded:

```text
REPRODUCED-DIRECTION   the published direction/ranking holds in our analysis
REPRODUCED-MAGNITUDE   a published quantitative value is matched within stated tolerance
ATTENUATED             the effect exists but is materially weaker than published
DISCORDANT             our analysis contradicts the published claim
UNTESTABLE             the claim cannot be evaluated with the pinned data (say why)
```

A claim with no published effect size can never earn REPRODUCED-MAGNITUDE; do not infer magnitudes from figures.

## Instrument Substitutions

When a reproduction replaces a measurement instrument used by the original study (different classifier, different scoring algorithm, different label source), the substitution must be declared in the claim section of the report — not in a footnote — together with whatever concordance between the instruments is measurable. An undeclared substitution invalidates the reproduction.

Do not begin large-scale novelty searching until at least one meaningful published result has been successfully reproduced.

---

# Discovery Mode

After reproduction works, implement **DISCOVERY MODE**.

Discovery Mode may search for:

* mutation-specific dependencies
* lineage-specific dependencies
* synthetic-lethal relationships
* unexpected drug sensitivity
* drug-repurposing candidates
* pathway vulnerabilities
* discrepancies between cell-line and tumor evidence

Novelty must be checked against existing literature.

The proper output is:

> "We found a computationally supported candidate that may warrant experimental investigation."

Never:

> "We found a treatment."

---

# Literature Agent

The literature subsystem should collect:

* title
* authors
* journal
* publication date
* DOI
* PMID or equivalent ID
* abstract
* relevant claims
* experimental system
* cancer type
* genes
* drugs
* source URL

LLMs may summarize papers but must preserve citations.

When possible, distinguish:

* cell culture evidence
* animal evidence
* observational human evidence
* clinical trial evidence
* review/commentary

A review article should not be treated as equivalent to primary experimental evidence.

---

# AI / LLM Role

Claude or another LLM may help with:

* writing code
* explaining unfamiliar biology
* literature triage
* query construction
* extracting structured information
* identifying possible confounders
* generating hypotheses
* preparing research reports

LLMs must NOT be used as the authoritative source for:

* biological facts
* drug mechanisms
* clinical effectiveness
* toxicity
* statistical results
* novelty claims

Verify those against primary sources or datasets.

---

# Local Models

Local ML models may eventually be incorporated for:

* embeddings
* biomedical literature retrieval
* molecular representations
* protein representations
* structure-based models
* ranking

GPU-heavy components must be modular.

Do not make the core pipeline dependent on a single enormous model.

The system should remain usable even when optional GPU models are disabled.

---

# Molecular Modeling

Molecular docking and structure prediction are secondary evidence.

They must never be treated as proof that a compound works.

If implemented, save:

* receptor structure identifier
* ligand identifier
* preparation procedure
* software/version
* parameters
* docking scores
* poses
* random seeds where applicable

Docking results should be treated as prioritization signals only.

---

# Storage

Initially prefer simple, reproducible storage.

Suggested:

* Parquet for large tabular datasets
* SQLite or DuckDB for metadata/querying
* JSON for structured reports
* standard filesystem for raw datasets

Do not introduce distributed infrastructure unless dataset size actually requires it.

---

# CLI

Build a useful CLI early.

Target examples:

```bash
lantern datasets list

lantern depmap search \
    --cancer pancreatic \
    --mutation KRAS_G12D

lantern dependency analyze \
    --mutation KRAS_G12D \
    --cancer PAAD

lantern compounds find \
    --gene GENE_NAME

lantern literature search \
    --gene GENE_NAME \
    --cancer pancreatic

lantern reproduce ./studies/example.yaml

lantern report ./results/run-id
```

Exact syntax may evolve.

---

# Runs

Every analysis execution should receive a run ID.

Example:

```text
2026-08-16-kras-g12d-001
```

Each run should contain:

```text
runs/<run-id>/
├── config.yaml
├── provenance.json
├── logs/
├── intermediate/
├── results/
├── figures/
└── report.md
```

The original configuration must remain immutable after execution.

---

# Configuration

Configuration should be explicit and version-controlled where appropriate.

Use environment variables only for:

* API keys
* credentials
* machine-specific paths
* secrets

Research parameters belong in YAML/TOML configuration files.

Provide `.env.example`.

Never commit secrets.

---

# Testing

Tests should include:

* unit tests
* data transformation tests
* statistical sanity tests
* provenance tests
* integration tests for external adapters

Where possible, maintain tiny fixture datasets so tests do not require downloading gigabytes of research data.

Statistical functions should be tested against known outputs.

---

# Documentation

Maintain Architecture Decision Records under:

```text
docs/adr/
```

Create ADRs for significant decisions such as:

* storage engine
* dataset version strategy
* statistical methodology
* LLM provider/model strategy
* molecular modeling tools
* hypothesis scoring system

Do not silently make major architectural decisions.

---

# Safety and Scientific Integrity

LANTERN is a research platform.

It must not generate personalized medical recommendations.

Do not recommend that a person:

* start a drug
* stop a drug
* change dosage
* combine medications
* avoid standard cancer treatment

Do not describe computational predictions as demonstrated therapeutic effects.

Never fabricate:

* citations
* datasets
* experimental results
* statistical values
* drug targets
* clinical trials

If evidence cannot be verified, label it:

```text
UNVERIFIED
```

Unexpected or exciting results require **more validation**, not less.

---

# Development Principles

When implementing features:

1. Inspect the existing codebase before changing architecture.
2. Prefer simple solutions.
3. Keep modules independently testable.
4. Preserve raw data.
5. Record provenance.
6. Cache expensive operations.
7. Make analyses deterministic where possible.
8. Record random seeds.
9. Avoid hidden transformations.
10. Make research results reproducible from configuration.
11. Never silently discard contradictory evidence.
12. Never substitute an LLM response for a scientific computation.

---

# Initial Development Milestones

## Milestone 1 — Foundation

Build:

* Python project
* configuration system
* logging
* CLI
* run management
* provenance system
* DuckDB/Parquet storage
* testing framework

## Milestone 2 — DepMap

Build:

* DepMap dataset importer
* metadata normalization
* gene dependency querying
* mutation-based cohort selection
* dependency comparison
* statistics
* visualization

Goal:

Given a mutation and cancer lineage, identify genes showing differential dependency.

## Milestone 3 — Reproduce Known Result

Choose one well-documented dependency.

Reproduce it end-to-end.

Generate a Markdown research report containing:

* question
* methods
* cohort
* datasets
* statistics
* figures
* result
* limitations
* comparison with published result

## Milestone 4 — Compound Mapping

Given a candidate gene:

* identify protein
* identify pathways
* identify known drugs
* identify experimental compounds
* retrieve known bioactivity

## Milestone 5 — Literature Evidence

Automate literature collection and structured evidence extraction.

Generate evidence cards connected to hypotheses.

## Milestone 6 — Cross Validation

Compare candidate findings against:

* tumor genomics
* expression
* independent datasets
* drug response
* literature

## Milestone 7 — Discovery Mode

Run systematic searches across selected biomarkers and cancers.

Rank hypotheses using transparent evidence scoring.

---

# First Task

Before implementing anything substantial:

1. Inspect the local development environment.
2. Verify Python, Docker, CUDA, NVIDIA driver, and available disk space.
3. Determine whether the repository is empty or contains existing work.
4. Create an architecture proposal.
5. Create initial ADRs.
6. Create the project skeleton.
7. Create `README.md`.
8. Create `.env.example`.
9. Implement the run/provenance foundation.
10. Add tests.

Do not begin downloading very large biological datasets until the architecture and storage locations have been established.

After the foundation is complete, identify a suitable **published result to reproduce as LANTERN's first benchmark**.

The benchmark should:

* use publicly available data
* be computationally reproducible
* involve cancer dependency or drug sensitivity
* have a clearly stated biomarker
* be small enough for an initial end-to-end test

Present the proposed benchmark and supporting source before implementing the scientific analysis.

---

# Definition of Success

LANTERN succeeds when it can produce a result like:

```text
Hypothesis:
Cancer cells with biomarker X appear selectively dependent on gene Y.

Evidence:
✓ DepMap CRISPR dependency
✓ statistically significant cohort difference
✓ meaningful effect size
✓ observed across multiple cell lines
✓ biological mechanism supported in literature
✓ candidate compounds targeting pathway identified
? human tumor validation incomplete
✗ no experimental drug-response validation yet

Conclusion:
Candidate warrants additional computational and potentially
experimental investigation.

Reproducibility:
Complete analysis available under run ID XYZ.
```

The goal is not to make impressive claims.

The goal is to produce **interesting claims that survive attempts to prove them wrong.**
