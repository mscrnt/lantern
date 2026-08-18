# ADR-0016: LLM provider/model strategy and the review-stage contract

- **Status:** Accepted; **implemented in M-L5** (`src/lantern/agents/`,
  `src/lantern/literature/extraction.py`). The decisions below were fixed
  *before* the component that can fabricate was built; the
  [M-L5 implementation revision](#m-l5-implementation-revision-2026-08-17) at the
  end of this document records what was then **measured**, what changed, and what
  the fixture gate reported.
- **Date:** 2026-08-17 (revised same day at implementation)
- **Governs:** the future `src/lantern/agents/` wrapper, the M-L5 review stage,
  and every LLM-derived record LANTERN ever stores
- **Grounded by:** [Groundwork 0006](../research/0006-literature-subsystem-groundwork.md)
  §1.2 (the hybrid compute plan and its three guardrails), §4.1c (`StanceRecord`),
  §4.2 (the LLM's allowed role in query construction), §4.4 (degradation) and
  §4.5 (M-L5), plus `CLAUDE.md` § AI / LLM Role and § Configuration
- **Related:** ADR-0006 (configuration: secrets and endpoints in `.env`),
  ADR-0014 (evidence scoring; literature touches no layer count),
  ADR-0015 (corpus acquisition and licensing),
  ADR-0017 (evidence-card schema — the record types this stage writes into)

## Context

The whole M-L1→M-L4 sequence is deliberately zero-LLM: schema, custody, corpus,
seeded cards, lexical novelty checking. That ordering exists so that citation
custody is enforced *by machinery that already works* before any generative
component arrives. M-L4 shipped with a visible hole that only a review stage can
fill: when the frozen queries retrieve records but the lexical instrument can
bind no verbatim quote, the outcome is `NOVELTY-CHECK-FAILED` — inconclusive,
never downgraded to a negative. Reading those records is the review stage's job.

`CLAUDE.md` is unambiguous about what an LLM may and may not be: it may help
with literature triage, query construction and structured extraction; it may
**not** be the authoritative source for a biological fact, a drug mechanism, a
clinical effect, a statistical result, or a novelty claim. It also forbids
arbitrary LLM confidence values. The design question is therefore not "which
model is best" but "what machinery makes an LLM's output impossible to mistake
for evidence".

Two hardware facts shape the split (verified live by the dossier session,
2026-08-17): the workstation's RTX 5090 has 31.84 GiB, and the adopted local
retrieval stack (embedder plus reranker, M-L6) claims roughly 15–22 GiB of it;
vLLM pre-allocates `gpu_memory_utilization` = 0.92 of a card by default. A local
generative engine and the local embedding index cannot comfortably coexist.

## Decision 1 — pydantic-ai, behind a LANTERN-owned wrapper

The framework is **pydantic-ai**, used through a thin `lantern.agents` wrapper
that every caller goes through. The wrapper — not the framework, and not the
call site — owns:

- the **output type**: a pydantic model, so a malformed generation is a
  validation error rather than a string that looks plausible;
- **provenance stamping** on every single call: `model_id`, `model_provider`,
  `model_revision` where the server exposes one, `endpoint`,
  `prompt_template_sha256`, `temperature`, `seed`, framework name **and
  version**, and the `run_id`;
- the **degradation ladder** (Decision 5) and the refusal to persist anything
  when the fixture gate has not passed (Decision 4).

**The version is pinned at implementation, not here.** Observed on PyPI
2026-08-17 while writing this ADR: `pydantic-ai` **2.31.0** and
`pydantic-ai-slim` **2.31.0**, both `requires_python >=3.10`. That is a dated
observation, not a pin: M-L5 must re-verify the package on PyPI, pin an exact
version in `pyproject.toml` (preferring `pydantic-ai-slim` plus only the model
provider actually used, to keep the dependency surface small), and record the
resolved version in provenance on every call. The framework version is part of
the analysis: a changed framework is a visibly different run, not silent drift.

Why a wrapper at all: the framework is a convenience for typed calls, and it is
replaceable. The provenance contract is not. Putting stamping in LANTERN's own
module means swapping frameworks changes one file and invalidates no stored
record's lineage.

## Decision 2 — Generation is remote on Overlord; retrieval stays local

| Role | Where | Why |
|---|---|---|
| Batch generative extraction / stance classification | **Overlord vLLM**, OpenAI-compatible endpoint, `Qwen/Qwen3.5-35B-A3B-GPTQ-Int4` (32k context; vLLM v0.19.0-cu130 as observed 2026-08-17) | Keeps the 5090 free for embedding batches; vLLM's 0.92 pre-allocation makes co-residency impractical |
| Embedding + reranking (M-L6) | **Local RTX 5090** | Retrieval is the load-bearing path and must work offline |

Every endpoint and credential is **environment-configured** (`CLAUDE.md`
§ Configuration, ADR-0006): `LANTERN_LLM_ENDPOINT`, `LANTERN_LLM_MODEL_ID`,
optional `LANTERN_LLM_API_KEY`, added to `.env.example` as commented
placeholders. They never appear in a study YAML — a study contract is a research
parameter file, and an endpoint is a machine fact. The *model id* used for a run
is nonetheless recorded in that run's provenance, because it is part of the
analysis even though it is not part of the contract.

The remote endpoint is an **instrument like any other**: not trusted because it
is ours, not exempt from the fixture gate, and not permitted to be the reason a
record exists without a quote.

## Decision 3 — Structured decoding *and* client-side validation (defence in depth)

Both, always, and neither is optional:

1. **Server-side guided/structured decoding** on the vLLM endpoint, so the model
   is constrained to the response schema at generation time. (The exact
   parameter name and grammar backend must be checked against the pinned server
   version at implementation — see the UNVERIFIED register.)
2. **Client-side pydantic validation** of whatever comes back, plus LANTERN's
   own semantic checks: a `quote` must appear verbatim in the stored source text
   (`EvidenceCard`/`StanceRecord` validators already enforce this, ADR-0017), a
   stance must be in the fixed vocabulary, a tier may not contradict the
   mechanical tier.

Layer 1 without layer 2 trusts a server flag we do not control; layer 2 without
layer 1 wastes tokens on outputs that will be rejected. A rejected output is
recorded as a rejection and never repaired by re-prompting until it validates —
"try again until it passes" is how a fabricated quote eventually gets stored.

## Decision 4 — The hand-verified extraction fixture gate

**No generative output is persisted until a tiny offline fixture suite passes.**
This is the same pattern ADR-0013/dossier 0003 applied to the `inmoose` pin: the
instrument is not accepted until a fixture test proves it. The suite is three
cases, all offline, all hand-labelled:

1. **Verbatim-quote validation** — the model must return a span that exists in
   the fixture source; a paraphrase must be rejected by the validator, not
   silently accepted.
2. **Stance classification against a hand-labelled slice of the seeded WRN card
   set** (M-L3, `lantern.literature.seed`) — including the MUS81-vs-MRN pair,
   which must land as `supports` on both sides of a *contradiction between
   sources* rather than being resolved.
3. **A refusal case** — a source that does not discuss the candidate at all must
   come back `unrelated` or `insufficient_text`, never a confabulated support.

The gate is checked by the wrapper at run time (not only in CI): if the fixture
results are not on record for the pinned model id + prompt hash, the review
stage does not persist.

## Decision 5 — The review-stage contract

- **Output type is `StanceRecord`** (ADR-0017 Decision 1, dossier §4.1c), stored
  in its own table, never merged into `claims`. A stance is a judgement *about* a
  claim, not a claim.
- **`stance ∈ {supports, contradicts, unrelated, insufficient_text}`**, with a
  verbatim validated quote mandatory for `supports` and `contradicts`. An
  unquotable judgement is `insufficient_text` — never a support.
- **No numeric confidence, ever.** `StanceRecord` has no such field and
  `extra="forbid"` makes one unaddable at call time. Confidence in LANTERN
  derives from explicit evidence criteria (ADR-0014), not from a model's
  self-report.
- **A stance is never evidence.** It can never enter `evidence_layer_count`, can
  never satisfy an evidence layer, and can never raise a tier. It gates the
  novelty flag and nothing else.
- **`contradicts` flows to `literature_conflicts` and is never resolved.** The
  reference case is van Wietmarschen 2020 (MUS81) versus Ma 2026 (MRN), already
  carried as a first-class negative-evidence record in the seed set.
- **`human_review_status ∈ {unreviewed, agreed, corrected}`**, with the reviewer
  recorded whenever it is not `unreviewed`. An unreviewed stance is visibly
  unreviewed.
- **Determinism policy:** `temperature = 0` and an explicit `seed`, both
  recorded. That this yields reproducible classification is an *expectation, not
  a measurement* (see UNVERIFIED) — which is exactly why the prompt hash, seed
  and model id are stored rather than assumed.
- **Prompts are versioned artifacts**: the template lives in the repository and
  its sha256 is recorded per output. A changed prompt is a different analysis.
- **Query construction stays human-frozen.** An LLM may *propose* term blocks; a
  human writes them into the novelty-check YAML and freezes them
  (`studies/literature-novelty-v1.yaml`). No model composes a query at run time,
  because a run-time query makes the search scope unreproducible.
- **Degradation is loud.** If the endpoint is unreachable the pipeline neither
  stalls nor guesses: the review stage is skipped, the skip is recorded in
  `review_method`, and affected candidates stay lexical-only or exit
  `NOVELTY-CHECK-FAILED`. A `NOVELTY-CHECKED-NEGATIVE` is never produced by a
  degraded path.
- **Provenance kind is `hypothesis`, always.** `stance_provenance_record` already
  enforces it: an LLM-derived record may never be `kind="result"` or
  `kind="source_dataset"`, and its lineage must reach the checksummed raw
  payload of the source it judges.

## Alternatives considered

- **Raw `openai` SDK against the vLLM endpoint.** Fewest dependencies, and
  genuinely tempting. Rejected as the default because every call site would then
  hand-roll schema validation, retry and provenance stamping, and the one that
  forgets is the one that stores an unvalidated quote. Kept as the fallback if
  pydantic-ai's dependency surface or API churn becomes a problem — the wrapper
  boundary makes that swap cheap, which is the point of the wrapper.
- **`instructor`** (1.15.4, MIT, observed 2026-08-17). Does structured output
  well, but it is a patch layer over provider clients rather than a typed agent
  boundary, and it brings no provenance model of its own. Rejected on the same
  reasoning as the raw SDK, with less independence.
- **Heavyweight agent frameworks** (LangChain, LlamaIndex, CrewAI and similar).
  Rejected: large transitive dependency sets, rapid API churn, and abstractions
  (chains, memory, agents-calling-agents) that obscure exactly what LANTERN must
  record — which model saw which prompt and returned which span. The review
  stage is one constrained call per (candidate, claim); it does not need an
  orchestration framework.
- **A local generative model on the 5090.** Rejected for now on measured VRAM
  arithmetic: the local retrieval stack plus vLLM's 0.92 pre-allocation do not
  fit together, and retrieval is the load-bearing path. Revisit if the retrieval
  index moves off the card or a small extraction model proves sufficient.
- **A hosted commercial API** (Anthropic, OpenAI). Rejected as the default:
  `CLAUDE.md` prefers workloads that run locally and forbids assuming cloud
  resources. Nothing prevents a future adapter — the wrapper is provider-shaped —
  but no LANTERN result may depend on one.
- **Letting the model assign evidence tiers freely.** Rejected in ADR-0017 and
  restated here: where source metadata decides the tier (preprint, review), the
  model is not consulted at all.

## Revisit criteria

Reopen this ADR when any of these is observed, and record the measurement:

- the fixture gate fails for the pinned model, or stance agreement with the
  hand-labelled slice is materially worse than a rule-based baseline;
- temperature-0 + seed is measured to be non-reproducible across runs on the
  pinned server (then the seed/temperature policy is not enough and outputs need
  n-sample agreement recording);
- the Overlord endpoint's availability makes review-stage coverage unreliable
  enough that results become non-comparable between runs;
- pydantic-ai's API or dependency surface breaks the pin, or the wrapper starts
  working around the framework more than using it;
- a local model becomes affordable alongside the retrieval index (or retrieval
  moves off the 5090), removing the reason generation is remote;
- token cost or latency makes per-(candidate, claim) review impractical at scan
  scale.

## Consequences

- M-L5 can be built without re-litigating provider choice, and its output has a
  home (`StanceRecord`) with validators that already exist and are already
  tested against fabricated quotes.
- Every LLM-derived record in LANTERN will be identifiable as such from its
  table, its provenance kind, and its stamped instrument fields — there is no
  path by which one becomes an evidence layer or a citation.
- The novelty checker's inconclusive outcomes (`NOVELTY-CHECK-FAILED` on
  retrieved-but-unread records) are the review stage's first workload, and they
  are already enumerated per candidate in each check run's `novelty.json`.
- The dependency is not added today. `pyproject.toml` is untouched by this ADR;
  M-L5 adds the pinned package as an optional extra so the core install stays
  free of it.

## UNVERIFIED register (as written before implementation)

Carried forward so none of it is asserted as fact. **Every item here was
superseded by measurement during M-L5** — see the revision below, which states
what was measured and what remains unverified.

- **Nothing here has been executed.** No prompt has been written, no model has
  been called by LANTERN, no stance has ever been produced. Every claim about
  quality, latency, cost or agreement is an expectation.
- **That temperature 0 plus a fixed seed yields reproducible classification on
  the pinned server is an expectation, not a measurement** (dossier 0006
  Appendix).
- **vLLM's guided/structured decoding parameter names and grammar backend** are
  quoted from documentation, not exercised against the Overlord deployment.
- **The Overlord inventory** (endpoint, container version, model id, 32k
  context) was observed by an infrastructure probe on 2026-08-17 and will drift;
  it is not represented in any dossier citation array.
- **`pydantic-ai` 2.31.0 / `pydantic-ai-slim` 2.31.0 / `instructor` 1.15.4** are
  PyPI metadata observations from 2026-08-17. No package was installed, no API
  surface was exercised, and no resolution against LANTERN's pinned environment
  was attempted.
- **Whether the 35B model is adequate for biomedical stance extraction** is
  untested; the fixture gate exists precisely because that question must be
  answered by measurement before anything is persisted.

---

## M-L5 implementation revision (2026-08-17)

Everything in this section is a **measurement**, taken against the pinned
endpoint on 2026-08-17 by the code that shipped. Where a decision above changed,
the change and its evidence are stated here rather than edited silently into the
text above. Study record:
[0008](../research/0008-ml5-extraction-gate.md).

### R1 — The pin: `pydantic-ai-slim[openai]==2.31.1`

Re-verified on PyPI 2026-08-17: `pydantic-ai` **2.31.1**, `requires_python
>=3.10`, whose only dependency is
`pydantic-ai-slim[anthropic,cli,evals,google,logfire,mcp,openai,retries,web]==2.31.1`.
Decision 1's own guidance — *"preferring `pydantic-ai-slim` plus only the model
provider actually used, to keep the dependency surface small"* — is what
shipped: **`pydantic-ai-slim[openai]==2.31.1`**, resolving to 26 packages
(`openai` 3.2.0, `httpx`, `pydantic-graph`, `tiktoken`, `genai-prices`,
`logfire-api`, `opentelemetry-api` and transitives). No torch, no CUDA, no
provider SDK other than OpenAI's.

**The fallback in Decision 1 was not needed, and the three capabilities it was
contingent on were verified at the wire level** (request bodies captured with an
`httpx` event hook, not inferred from documentation):

| Requirement | How pydantic-ai supplies it | Verified |
|---|---|---|
| Custom OpenAI-compatible base URL | `OpenAIProvider(base_url=...)` | Request reached the endpoint; `GET /v1/models` id echoed back on the response |
| Strict `json_schema` response format | `NativeOutput(Model, name=..., strict=True)` | Captured body contained `"response_format": {"type": "json_schema", "json_schema": {"name": ..., "strict": true, "schema": {...}}}` |
| Extra body params (`chat_template_kwargs`) | `OpenAIChatModelSettings(extra_body=...)` | Captured body contained `"chat_template_kwargs": {"enable_thinking": false}` as a **top-level** request field |
| temperature / seed | `ModelSettings(temperature=, seed=)` | Both present in the captured body |

**Deviation recorded:** the Consequences section above says M-L5 would add the
package as an *optional extra* so the core install stays free of it. It shipped
as a **core dependency** instead. Reason: `lantern.literature.extraction` and the
fixture gate both import the wrapper, and an optional extra that is absent turns
a hard, typed failure into an `ImportError` at an arbitrary call site — the
opposite of the loud-degradation contract. The dependency surface that made the
"optional extra" attractive is not there: `pydantic-ai-slim[openai]` is small and
pure-Python. If that changes, revisit.

### R2 — `enable_thinking: false` is mandatory, and the wrapper forces it

The pinned model is a **reasoning model**. Measured, twice, by two independent
sessions:

- **Without** `chat_template_kwargs: {"enable_thinking": false}`: the model
  spends its entire completion budget on reasoning and returns **no answer**.
  Pre-flight probe: 10,135 characters of reasoning, `finish_reason: length` at
  both a 400- and a 2,500-token budget, `content` empty. Implementation control
  run, same request otherwise: `UnexpectedModelBehavior: Model token limit (400)
  exceeded before any response was generated`.
- **With** the flag: the identical request completed in **25 completion tokens**
  (implementation probe) and 62–94 tokens (pre-flight probe), with
  schema-conformant JSON, `finish_reason: stop`.

Therefore the flag is not a caller-supplied setting. `LlmClient.model_settings()`
hardcodes it, there is no parameter to switch it off, and `enable_thinking` is
recorded as `False` on every provenance stamp. Batch extraction is not viable
with thinking on; this is a hard requirement of the pinned server + model, and it
must be re-measured if either changes.

### R3 — The guided-decoding contract, as actually sent

Every request the wrapper issues carries, without exception:

```json
{
  "model": "<LANTERN_LLM_MODEL>",
  "response_format": {"type": "json_schema",
                      "json_schema": {"name": "<schema>", "strict": true,
                                      "schema": {"additionalProperties": false, ...}}},
  "temperature": 0.0,
  "seed": "<recorded>",
  "max_completion_tokens": 640,
  "chat_template_kwargs": {"enable_thinking": false}
}
```

Defence in depth (Decision 3) held: server-side constrained decoding produced
schema-valid JSON on **every** call across five gate runs, and the client-side
pydantic re-validation (`extra="forbid"` on every output model) never had to
reject one. Both layers stay: layer 1 was never observed to fail, which is not
the same as it being unable to.

**One schema decision made at implementation:** output models use an **empty
string** rather than JSON `null` for "absent", so no output schema contains a
nullable field. Nullable types are the part of strict mode that backends
implement least uniformly, and the normalization to `None` happens immediately
after validation in one place. This had a measured consequence — see R6.

### R4 — Environment variables (renamed) and host opacity

Decision 2's placeholder names were replaced at implementation, because
`base_url` is the OpenAI-compatible term and the value must include the `/v1`
root:

| ADR-0016 as drafted | Shipped | Note |
|---|---|---|
| `LANTERN_LLM_ENDPOINT` | **`LANTERN_LLM_BASE_URL`** | The API root **including** `/v1` |
| `LANTERN_LLM_MODEL_ID` | **`LANTERN_LLM_MODEL`** | Exactly as `GET /v1/models` reports it |
| — | **`LANTERN_LLM_TIMEOUT_S`** | Per-request timeout, default 120 s |
| `LANTERN_LLM_API_KEY` | unchanged | Optional; vLLM usually enforces none |

Nothing in M-L1..M-L4 read the old names, so the rename breaks nothing. All four
are documented in `.env.example` with placeholder values only.

**New rule — host opacity.** LANTERN is a public repository, so no artifact it
writes may carry the address of a private endpoint. `endpoint_reference()`
replaces the host with `host-<sha256(host)[:12]>`, keeping scheme, port and path;
the full digest travels alongside. Provenance records, `StanceRecord.endpoint`
and gate measurement files therefore identify *which* endpoint was used — a
changed endpoint is visible — without ever publishing an address. Tested:
`LlmSettings.__repr__` redacts both the address and the key, and no field of a
serialized stamp or provenance record contains the host.

### R5 — Fixture gate: pre-registered thresholds and MEASURED results

**Thresholds were frozen in code before the model saw the extended set**
(`tests/test_extraction_gate.py`). At that moment the only measurement in
existence was the five hand-labelled synthetic probes; none of the seventeen
corpus cases had been shown to the model.

The set is **23 cases**: the 5 synthetic probes plus 18 drawn from real abstracts
in corpus release `2026-08-17-2`, each labelled by a human reading it. Corpus
cases store a `source_id` and labels **only** — no abstract text, because
abstracts are not redistributable (ADR-0015) and this repository is public; the
gate resolves each passage from the local snapshot at run time.

Measured against `Qwen/Qwen3.5-35B-A3B-GPTQ-Int4`, extraction prompt
`literature-extraction` v1 (`sha256:87595c9a…`), stance prompt
`literature-stance` v1 (`sha256:e5f8e07f…`), temperature 0, seed 20260817:

| Field | Pre-registered threshold | **Measured** | Verdict |
|---|---|---|---|
| `experimental_system_accuracy` | ≥ 0.80 | **0.80** (16/20) | PASS (at the line) |
| `cell_culture` → `human_observational` upgrades | **0** (zero tolerance) | **0** | PASS |
| `subject_gene_accuracy` | ≥ 0.80 | **0.905** (19/21) | PASS |
| `stance_accuracy` | ≥ 0.80 | **0.957** (22/23) | PASS |
| `false_support_rate` (hard negatives judged supports/contradicts) | ≤ 0.20 | **0.00** (0/6) | PASS |
| `claim_quote_validation_rate` | ≥ 0.90 | **1.00** (37/37) | PASS |
| `system_quote_validation_rate`, excluding `unclear` | not gated | 1.00 | — |

**The safety finding matters more than the accuracy numbers.** All four
experimental-system errors were **downgrades** (c03, c10 `animal`→`cell_culture`;
c04, c11 `cell_culture`→`unclear`; c14 `human_observational`→`cell_culture`);
**zero were upgrades**. The model's failure mode on this set is under-claiming
evidence strength, which is the direction LANTERN can tolerate. Both deliberate
upgrade traps were resisted: c05 (announces an ongoing trial with no results →
answered `animal`, not `clinical_trial`) and c06 ("patient-derived xenograft" →
answered `animal`, not `human_observational`).

**Not one fabricated quote in 37 proposals across 20 extractions.** The
verbatim-copy instruction plus strict decoding produced spans that all located in
the stored source, so the discard path was never exercised by the live model — it
is exercised by offline fixtures instead (`tests/test_extraction.py`), which is
the right place for it.

**The two remaining subject-gene errors are the same error:** on s02 (a compound,
no gene) and s03 (a patient cohort, no gene) the model answered `MSI` — a
phenotype, not a gene. Both are recorded, neither is corrected in code.

### R6 — Prompt specification is an instrument setting, and the gate proved it twice

**First (pre-flight, carried into the design).** With a naive prompt the model
classified *"experiments were performed in cultured human cell lines"* as
`human_observational` — a cell-culture-to-human evidence upgrade, precisely the
error CLAUDE.md's evidence hierarchy exists to prevent. Spelling out the enum
semantics, including the explicit sentence *"A HUMAN-DERIVED CELL LINE IS
cell_culture, NEVER human_observational"*, took tier accuracy to 5/5 on the
probes. That sentence is now shipped, tested for its presence
(`test_shipped_prompts_state_the_cell_line_rule`), and must not be edited away.

**Second (measured by this gate, and the reason the gate exists).** The first
gate run showed the model returning the literal string `"null"` for the two
no-gene passages — a wire-format artifact caused by a prompt that said "return
null" against a string-typed field. A prompt revision (v2) fixed that wording
*and* added a clarification that a phenotype such as MSI is not a gene. Measured:

| | prompt v1 | prompt v2 (rejected) |
|---|---|---|
| `subject_gene_accuracy` | 0.81 → 0.905 after the code fix | **0.952** |
| `experimental_system_accuracy` | **0.80** | **0.75 — FAILS the threshold** |

The revision improved the field it targeted and **broke an unrelated one**.
Per the pre-registration rule the gate decides, so **v2 was not shipped**: the
prompt was reverted to v1 and only the wire-format half was fixed in code
(`_normalize_subject_gene` maps `""`/`null`/`none`/`n/a`/`unknown` to `None`, and
leaves every genuine symbol — including a wrong one like `MSI` — untouched so the
gate can still count it). A prompt is an instrument setting: it is changed only
against the gate, and the version that passes is the version that ships.

### R7 — Determinism at temperature 0 is high but NOT guaranteed (measured)

The pre-implementation register listed reproducibility as an expectation. It is
now measured. Three gate runs with **identical inputs, identical prompt hashes,
temperature 0 and the same fixed seed** produced identical output on 22 of 23
cases across every measured field; **one field flipped**: case s05's stance came
back `unrelated`, `unrelated`, `supports`. That is 1 differing value out of 115
observed fields (≈0.9 %).

This trips a revisit criterion of this ADR verbatim ("temperature-0 + seed is
measured to be non-reproducible across runs on the pinned server"). The response
is **not** to weaken the record but to note what already protects it: the prompt
hash, seed, temperature, model id and token counts are stored per output, so two
runs that disagree are visibly two runs rather than one fact. Batching
non-determinism in a concurrently served vLLM engine is the most likely cause and
was not isolated. **Consequence for practice: a single stance is a single
observation, not a reproducible measurement.** If a stance ever gates something
consequential, n-sample agreement must be recorded — the ADR's own remedy — and
that is deferred, with this measurement as its trigger.

### R8 — Degraded-mode contract, as implemented

Three typed errors, no silent path:

- `LlmNotConfiguredError` — `LANTERN_LLM_BASE_URL`/`LANTERN_LLM_MODEL` unset. The
  default is `None` and **there is no built-in endpoint to fall back to**.
- `LlmUnavailableError` — connection refused, transport failure, timeout, or a
  5xx from the endpoint.
- `LlmOutputRejectedError` — the output did not validate. It is **discarded, not
  repaired**: there is no retry-until-valid loop anywhere in the wrapper.

A caller that catches the first two must record the skip with
`llm_skip_provenance_record(stage=..., reason=...)`, which writes a
`kind="analysis"` record stating the stage did not run and that *absence of an
LLM judgement is not a judgement*. Nothing in `lantern.agents` or
`lantern.literature.extraction` returns a degraded result in place of a real one,
and a skipped stage can never produce `NOVELTY-CHECKED-NEGATIVE`.

The offline test suite is green with **no endpoint and no corpus**: the gate is
deselected by default (`-m "not llm_gate"` in `addopts`) *and* skips itself when
nothing is configured, so a developer with a populated `.env` does not silently
hit the network on every test run.

### R9 — Where an LLM output can and cannot go (implemented, tested)

- An LLM proposal becomes a `Claim` **only** through `Claim.from_source`, which
  locates the span in the stored source; a span that does not locate is recorded
  as a `DiscardedProposal` with its **sha256 and length but not its text**, so a
  fabricated span never becomes quotable and no near-verbatim abstract text leaks
  into a run output.
- A tier proposal is an `AdvisoryTier` and **nothing applies it**. Where the
  metadata decides (preprint, review), it is marked
  `blocked_by_mechanical_tier`. `clinical_trial` without a published identifier
  yields no tier at all.
- A `supports`/`contradicts` stance whose span does not validate is **downgraded
  to `insufficient_text`** with the downgrade recorded. It is never re-prompted.
- Every LLM provenance record is `kind="hypothesis"`, chained to the checksummed
  raw payload.

### R10 — A label-ambiguity finding, recorded rather than resolved

Two gate cases (c03 Chan 2019, c10 Fowler 2026) report mixed in-vitro and in-vivo
work. The gate's stated rule ("the greatest human proximity actually performed")
labels them `animal`; the **M-L3 seed set's `human_confirmed` tier for both is
`cell_culture`**, and the model agreed with M-L3 on c03. Two careful human
readings disagree, which means the label is genuinely ambiguous and not a model
failure. Nothing was changed to make the numbers better: the fixture records the
divergence, the M-L3 human-confirmed tier remains the tier of record (ADR-0017
Decision 3), and the LLM proposal remains advisory. **This is the case for
advisory-only tiering, measured rather than argued.**

### UNVERIFIED register (post-implementation)

- **Latency, throughput and cost are unmeasured.** Wall-clock per gate run was
  observed but not instrumented, and nothing was measured at scan scale.
- **The determinism measurement is n=3 on one fixture set** (R7). The mechanism
  behind the single flip was not isolated, and the flip rate is not a
  characterized error bar.
- **`experimental_system_accuracy` passed at exactly the threshold** (0.80 vs
  ≥0.80). One case moving the wrong way fails the gate; this has no margin and
  must not be read as comfortable.
- **The gate is 23 cases, on one corpus release, in one disease area** (MSI/WRN).
  It measures this instrument on this workload and generalizes to nothing else.
- **No stance produced by this stage has been reviewed by a human.** Every record
  it writes is `human_review_status="unreviewed"`, and none has been persisted
  into a corpus release or attached to a candidate card: M-L5 delivers the
  instrument and its gate, and wiring it into Discovery Mode is M-L7.
- **The Overlord inventory** (endpoint, container version, model id, context
  length) remains an infrastructure observation that will drift; the model id is
  recorded per call so drift is visible rather than assumed.
