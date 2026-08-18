# Record 0008 — M-L5 LLM extraction stage and its fixture gate

- **Document type:** instrument-qualification record. **Not** a study, **not** a
  reproduction, **not** a discovery, and **not** a scientific result. It reports
  how an instrument behaved on a hand-labelled test set.
- **Date:** 2026-08-17
- **Milestone:** M-L5 of [Groundwork 0006](0006-literature-subsystem-groundwork.md)
  §4.5 — the first LLM in the LANTERN pipeline
- **Governed by:** [ADR-0016](../adr/0016-llm-provider-strategy.md) (revised at
  implementation with the measurements below) and
  [ADR-0017](../adr/0017-evidence-card-schema.md) (the record types this stage
  writes into)
- **Implementation:** `src/lantern/agents/`,
  `src/lantern/literature/extraction.py`
- **Gate:** `tests/test_extraction_gate.py`,
  `tests/fixtures/extraction_gate/cases.json`
- **Instrument:** `Qwen/Qwen3.5-35B-A3B-GPTQ-Int4` served by vLLM on an
  OpenAI-compatible endpoint (address configured in `.env`, recorded everywhere
  only as an opaque host token), temperature 0, seed 20260817, extraction prompt
  `literature-extraction` v1 `sha256:87595c9a…`, stance prompt
  `literature-stance` v1 `sha256:e5f8e07f…`
- **Corpus:** local snapshot release `2026-08-17-2` (3,277 Europe PMC records)

**What this record contains.** Measurements of a language model on 23
hand-labelled passages, and what LANTERN concluded about whether that model may
be used at all.

**What it does not contain.** Any biological finding, any novelty claim, any
statement about a treatment. No stance produced during these runs has been
persisted into a corpus release, attached to a candidate, or reviewed by a human;
every one carries `human_review_status = "unreviewed"`. Nothing here changes a
single evidence tier.

---

## 1. Why a gate exists before the stage is used

`CLAUDE.md` forbids an LLM from being the authority for a biological fact, a
statistical result or a novelty claim, and forbids an LLM claim from being
presented as evidence. M-L1..M-L4 were built deliberately LLM-free so that
citation custody — the four-layer verbatim-quote binding of ADR-0017 — was
working machinery *before* the component that can fabricate arrived.

M-L5 is that component. ADR-0016 Decision 4 therefore requires that **no
generative output is persisted until a hand-labelled fixture suite passes** for a
pinned model id plus prompt hash, the same discipline ADR-0013 applied to the
`inmoose` pin.

The labels were assigned by a human reading each passage. **None was produced by
asking a model**: a gate labelled by the instrument it grades measures nothing.

## 2. The test set

23 cases, split deliberately:

| Group | n | What it tests |
|---|---|---|
| Synthetic probes (s01–s05) | 5 | The originally probed discriminators, including the human-cell-line case that a naive prompt got dangerously wrong |
| Real corpus cases (c01–c18) | 18 | Passages from the seeded WRN-programme sources plus two off-topic retrievals, drawn from release `2026-08-17-2` |
| — of which hard negatives | 6 | Passages that must **not** produce a support |
| — of which tier-upgrade traps | 2 | c05 (announces an ongoing trial with no results), c06 ("patient-derived xenograft") |
| — of which a conflict pair | 2 | c17/c18: the van Wietmarschen-vs-Ma MUS81-vs-MRN disagreement, both sides recordable, neither resolved |

Also present by requirement: a review (c08), a preprint (c13), a passage naming
no gene at all (c15, c16), and a passage naming WRN only as background while
studying something else (c12).

**No abstract text is stored in the fixture.** Corpus cases carry a `source_id`
and hand labels only, and the gate resolves each passage from the local snapshot
at run time. Abstracts are storable but not redistributable (ADR-0015 /
dossier §3.4) and this repository is public — the same constraint that produced
the M-L3 `QuoteRef` pattern. Only the five synthetic passages, written for this
project, are embedded verbatim.

## 3. Pre-registered thresholds

Frozen in code before the model was evaluated on the extended set. At that moment
the only measurement in existence was the five synthetic probes; none of the 18
corpus cases had been shown to the model.

```text
experimental_system_accuracy      >= 0.80
cell_culture -> human_observational upgrades == 0      (zero tolerance)
subject_gene_accuracy             >= 0.80
stance_accuracy                   >= 0.80
false_support_rate                <= 0.20
claim_quote_validation_rate       >= 0.90
```

## 4. Measured results

| Field | Threshold | Measured | Verdict |
|---|---|---|---|
| `experimental_system_accuracy` | ≥ 0.80 | **0.80** (16/20) | PASS, at the line |
| cell-culture → human upgrades | 0 | **0** | PASS |
| `subject_gene_accuracy` | ≥ 0.80 | **0.905** (19/21) | PASS |
| `stance_accuracy` | ≥ 0.80 | **0.957** (22/23) | PASS |
| `false_support_rate` | ≤ 0.20 | **0.00** (0/6) | PASS |
| `claim_quote_validation_rate` | ≥ 0.90 | **1.00** (37/37) | PASS |
| system-quote validation, excluding `unclear` | not gated | 1.00 | — |

Per-case outcomes and the full instrument stamp are written to
`data/results/extraction_gate/gate-<timestamp>.json` (gitignored local history).

### 4.1 The result that matters most: errors point the safe way

All four experimental-system errors were **downgrades**, and **none was an
upgrade**:

| Case | Expected | Model | Direction |
|---|---|---|---|
| c03 Chan 2019 | animal | cell_culture | down |
| c04 van Wietmarschen 2020 | cell_culture | unclear | down |
| c11 Borck 2025 | cell_culture | unclear | down |
| c14 Osborne-Frazier 2026 | human_observational | cell_culture | down |

Both upgrade traps were resisted. c05 announces an ongoing trial (NCT05838768)
with no results and was answered `animal`, not `clinical_trial` — the
registry-is-not-a-result separation. c06 says "patient-derived xenograft" and was
answered `animal`, not `human_observational` — the tumour came from a person, the
experiment happened in a mouse.

### 4.2 No fabricated quote, in 37 proposals across 20 extractions

Every proposed span located verbatim in the stored source, so the live model
never exercised the discard path. That path is exercised by offline fixtures
instead (`tests/test_extraction.py`), which is where a rejection test belongs: a
guarantee that depends on a model behaving well is not a guarantee.

### 4.3 The two remaining subject-gene errors are one error

On s02 (a compound named, no gene) and s03 (a patient cohort, no gene) the model
answered `MSI` — a phenotype, not a gene. Recorded; not corrected in code.

### 4.4 One stance error, on a contestable label

s05 (a review that summarises WRN dependency and presents no new data) is
labelled `supports` — a review may establish that an idea is already published, a
bibliographic fact, while never satisfying an evidence layer. The model answered
`unrelated`. See §5.2: this same case is also the one that moved between runs.

## 5. Findings about the instrument

### 5.1 Reasoning must be disabled, or there is no answer at all

The pinned model is a reasoning model. Without
`chat_template_kwargs: {"enable_thinking": false}` it consumes its entire
completion budget reasoning and returns nothing — measured at a 400-token budget
(`Model token limit exceeded before any response was generated`) and, in the
pre-flight probe, at 2,500 tokens with 10,135 characters of reasoning and empty
content. With the flag, the same request completes in 25–94 completion tokens.

The wrapper hardcodes the flag; no caller can switch it on, and every provenance
stamp records `enable_thinking: false`.

### 5.2 Temperature 0 plus a fixed seed is *nearly*, not fully, reproducible

Three runs with identical inputs, identical prompt hashes, temperature 0 and the
same seed agreed on 22 of 23 cases across every measured field. One value flipped:
s05's stance came back `unrelated`, `unrelated`, `supports` — 1 differing value
out of 115 observed fields (≈0.9 %).

ADR-0016 listed reproducibility as an *expectation*; it is now a measurement, and
it trips that ADR's own revisit criterion. The practical consequence is stated
plainly: **a single stance is a single observation, not a reproducible
measurement.** The stored prompt hash, seed, temperature and model id are what
make two disagreeing runs legible as two runs rather than one fact. If a stance
ever gates anything consequential, n-sample agreement must be recorded first.

### 5.3 A prompt is an instrument setting, and the gate caught a bad change

The first run exposed a real defect: the prompt told the model to "return null"
for a string-typed field, and it duly returned the literal string `"null"`.

A revision (v2) fixed that wording and additionally clarified that a phenotype
such as MSI is not a gene. Measured:

| | prompt v1 | prompt v2 |
|---|---|---|
| `subject_gene_accuracy` | 0.905 (after the code-side fix) | **0.952** |
| `experimental_system_accuracy` | **0.80** | **0.75 — fails** |

The revision improved the field it targeted and broke an unrelated one. Under the
pre-registration rule the gate decides, so **v2 was not shipped**. The prompt was
reverted to v1 and only the wire-format half was fixed in code: sentinel
spellings (`""`, `null`, `none`, `n/a`, `unknown`) normalize to `None`, while a
genuinely wrong symbol such as `MSI` is left exactly as returned so the gate can
still count it.

This is the whole argument for pre-registering thresholds in one paragraph: the
change that looked like an improvement was a regression, and only a frozen
threshold could say so.

### 5.4 A label ambiguity, recorded rather than resolved

Two cases (c03 Chan 2019, c10 Fowler 2026) report mixed in-vitro and in-vivo
work. This gate's rule ("the greatest human proximity actually performed") labels
them `animal`. The M-L3 seed set's `human_confirmed` tier for both is
`cell_culture`, and the model agreed with M-L3 on c03.

Two careful human readings disagree, so the label is genuinely ambiguous rather
than a model failure. Nothing was adjusted to improve the numbers: the fixture
records the divergence in its own `divergence_note`, the M-L3 human-confirmed
tier remains the tier of record (ADR-0017 Decision 3), and the model's proposal
stays advisory. This is the case for advisory-only tiering, measured instead of
argued.

## 6. What the stage may and may not do

Implemented and tested, offline:

- An LLM proposal becomes a `Claim` only through `Claim.from_source`, which
  locates the span in the stored source. A span that does not locate is recorded
  as a discard carrying its **sha256 and length but not its text** — a fabricated
  span never becomes quotable, and no near-verbatim abstract text leaks into a
  run output. It is never repaired and never re-prompted.
- A tier proposal is advisory. Where source metadata decides (preprint, review),
  it is marked `blocked_by_mechanical_tier`; `clinical_trial` without a published
  identifier yields no tier at all. **No code path in this milestone applies an
  advisory tier to a card.**
- A `supports`/`contradicts` stance whose span does not validate is downgraded to
  `insufficient_text`, with the downgrade recorded.
- Stance records carry no confidence field of any kind, and `extra="forbid"`
  makes one unaddable at call time.
- Every LLM provenance record is `kind="hypothesis"`, chained to the checksummed
  raw payload of the source it read.
- No endpoint address appears in any artifact: hosts are recorded as
  `host-<sha256[:12]>`.

## 7. Limitations

- **The gate passed `experimental_system_accuracy` at exactly the threshold**
  (0.80 vs ≥0.80). There is no margin; one case moving the wrong way fails it.
- **23 cases, one corpus release, one disease area.** This qualifies this
  instrument on this workload and generalizes to nothing else.
- **Determinism is measured at n=3** on one fixture set; the mechanism behind the
  single flip was not isolated.
- **Latency, throughput and cost are unmeasured**, and nothing was measured at
  scan scale.
- **Nothing has been persisted.** M-L5 delivers the instrument and its
  qualification. Wiring extraction and stance into the novelty checker and
  Discovery Mode is M-L7, and no `UNCHECKED-NOVEL` or `NOVELTY-CHECKED-NEGATIVE`
  outcome in the repository has changed.
- **No human has reviewed a stance.** Every record this stage can write is
  visibly `unreviewed`.

## 8. Reproducing this record

```bash
# offline: the whole suite, no endpoint, no corpus needed
.venv/bin/python -m pytest -q

# the gate itself, against a configured endpoint and the pinned snapshot
LANTERN_LLM_BASE_URL=... LANTERN_LLM_MODEL=... \
    .venv/bin/python -m pytest -m llm_gate tests/test_extraction_gate.py
```

The gate writes its per-case outcomes, thresholds, metrics and full instrument
stamp — model id, opaque endpoint reference, both prompt hashes, temperature,
seed — to `data/results/extraction_gate/gate-<timestamp>.json`.
