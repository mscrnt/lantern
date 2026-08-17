# ADR-0016: LLM provider/model strategy and the review-stage contract

- **Status:** Accepted for implementation (M-L5). **Nothing in M-L1..M-L4 calls an
  LLM**, and no code in the repository today invokes one: this ADR fixes the
  decisions *before* the component that can fabricate is built.
- **Date:** 2026-08-17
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

## UNVERIFIED register

Carried forward so none of it is asserted as fact:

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
