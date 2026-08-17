# ADR-0017: Literature evidence-card schema and claim-to-citation binding

- **Status:** Accepted
- **Date:** 2026-08-17
- **Governs:** `src/lantern/literature/models.py`, `src/lantern/literature/store.py`
  (M-L1), and every downstream consumer of a literature record
- **Grounded by:** [Groundwork 0006](../research/0006-literature-subsystem-groundwork.md)
  §4.1–§4.3 (the verified literature dossier) and
  [Groundwork 0003](../research/0003-discovery-mode-groundwork.md) §5.7
  (the `evidence_tier` enum and the seeded WRN card set)
- **Related:** ADR-0002 (Parquet + DuckDB storage), ADR-0004 (provenance model),
  ADR-0014 (Discovery evidence scoring and novelty scope),
  ADR-0015 (literature corpus definition, acquisition and licensing)
- **Implementation:** `src/lantern/literature/{models,store}.py`, tests in
  `tests/test_literature.py`
- **Numbering:** the dossier §5 drafted its three ADRs as 0015/0016/0017 and told
  implementers not to hardcode those numbers. At write time 0015 was already
  taken by the corpus ADR and 0016 is allocated to the LLM/review-stage ADR of
  this same workflow, so the schema decision — dossier item (1) — is recorded
  here as **ADR-0017**. Cross-references to it elsewhere should use 0017.

## Context

Discovery Mode v1 emits candidates flagged `UNCHECKED-NOVEL` and carries
literature only as verbatim citation records frozen into a study YAML. Retiring
that flag honestly means storing real retrieved literature — and the moment
LANTERN stores retrieved text, it acquires the failure mode `CLAUDE.md` is most
emphatic about: an LLM summary presented as evidence, a citation that does not
say what the card claims it says, a search that found nothing being reported as
a search that proved nothing exists.

The dossier's design answer is that a fetched payload, an interpretation of it,
and a judgement about that interpretation are three different kinds of statement
with three different authority levels, and that the schema — not a docstring and
not reviewer discipline — is what keeps them apart. This ADR fixes that schema
before any of it is populated, and before the component that can fabricate (the
LLM review stage, M-L5, ADR-0016) exists at all. That ordering is deliberate:
citation custody first, generation later.

Two further constraints come from outside the dossier. `CLAUDE.md` forbids
arbitrary LLM confidence values and requires that negative evidence never be
hidden; ADR-0002 fixes storage as Parquet-plus-DuckDB with `lantern.storage` as
the only module touching those APIs.

## Decision 1 — Three record types at three authority levels, never merged

- **`SourceRecord`** — verbatim from the Europe PMC API plus non-negotiable
  custody: `retrieved_at`, `query_string`, `api_endpoint`, `api_version`,
  `raw_payload_path`, `raw_payload_sha256`, `corpus_release`. Raw carriers
  (`pub_type_list`, `is_open_access`, `in_epmc`, `is_retracted`,
  `mesh_heading_list`, `chemical_list`, `cited_by_count`) are recorded and never
  interpreted. `cited_by_count` in particular is stored and used by nothing: the
  dossier measured that citation-sorted unfielded retrieval returns three
  generic reviews for the WRN × MSI query, so citation count is not a relevance
  signal here and a constant on the model says so.
- **`Claim`** (assembled into an **`EvidenceCard`**) — the interpreted layer:
  `claim_id`, required `source_id`, `text`, verbatim `quote`,
  `quote_locator {section, char_start, char_end}`,
  `assertion_method ∈ {source_verbatim, source_metadata, third_party_annotation,
  llm_assisted}`, `asserted_by`.
- **`StanceRecord`** — the review-stage judgement, in its own table so it can
  never be read as a claim: stance vocabulary, verbatim quote, rationale,
  method, model id/provider/revision, endpoint, prompt-template sha256,
  temperature, seed, run id, and `human_review_status`. It is defined now and
  **has no caller**: nothing in M-L1..M-L4 invokes an LLM.

`EntityMention` and `NoveltySearchRecord` complete the set (Decisions 4 and 6).

## Decision 2 — The claim-to-citation binding is enforced four layers deep

1. **Type.** `source_id` and `quote` have no defaults; every model is
   `frozen=True, extra="forbid"`. There is no constructor path to a sourceless
   claim, and no path to a stance record carrying a numeric confidence — a
   `confidence=0.87` keyword is rejected as an unknown field rather than stored.
2. **Validator.** `EvidenceCard` holds the `SourceRecord` itself, so its
   validator resolves every claim and asserts the whitespace-normalized quote
   appears in `source.searchable_text` **at the recorded locator**. Both halves
   matter: containment alone would let a locator point anywhere, and offsets
   alone would drift with line wrapping. Comparison is insensitive to whitespace
   and to nothing else.
3. **Storage.** `claims.source_id` and `stance.claim_id` are foreign keys
   checked against what is actually stored, and every quote is re-validated
   against the **stored** source text rather than the caller's copy. A card
   carrying a source that differs from the stored record is refused: stored
   payloads are authoritative. Reads reassemble cards through the same
   validators, so tampering fails on read as well as on write.
4. **Provenance.** `claim_provenance_record` requires the `imported_artifact`
   record id of the raw payload — there is no sourceless lineage — and an
   `llm_assisted` claim emits `kind="hypothesis"` and can emit nothing else.
   LLM-derived records may never be `kind="result"` or `kind="source_dataset"`.
   The store refuses to write an `llm_assisted` claim at all unless that
   imported-artifact record is present in the chain.

`LiteratureRecordError` (and its `QuoteNotFoundError` subclass) is a
`ValueError`, so one `except ValueError` catches every record rejection —
field constraint, cross-field validator, or direct helper call alike. That is
the contract callers already rely on: `lantern.datasets.literature.bridge`
collects rejected records into a listed-rejection report on exactly that
assumption, and a rejection that escaped it would abort a corpus ingest instead
of being recorded. The specific subclass still propagates unwrapped from direct
calls (`locate_quote`, `Claim.validate_against`, the store's write paths), and
pydantic's wrapped message quotes the validator verbatim, so which rule broke is
never lost.

## Decision 3 — Tier honesty: mechanical wins, and `unrated` is a legitimate answer

The `evidence_tier` enum stays exactly as dossier 0003 §5.7 wrote it
(`cell_culture | animal | human_observational | clinical_trial_result |
trial_registry_record | review_commentary | preprint`), with **one definition in
the codebase** — `lantern.discover.config.EvidenceTier`, re-exported by
`lantern.literature.models` rather than redeclared, so the two cannot drift.
Moving the canonical home into the literature package is deferred to whenever
`discover/` is next opened (M-L7).

- `tier_mechanical` is a **computed property** derived from the source's own
  metadata (`SRC:PPR` → `preprint`; a `Review`/`review-article` publication type
  → `review_commentary`) — not a stored field, therefore not falsifiable.
- `tier_assigned` + `tier_method ∈ {source_metadata, llm_proposed,
  human_confirmed}` + `tier_asserted_by` + `tier_rationale_quote` record who
  decided and on what quoted basis.
- **Precedence: mechanical wins.** An assigned tier that contradicts the
  mechanical one is rejected, and `llm_proposed` is refused outright where the
  metadata already decides. An LLM can never upgrade a preprint to a
  peer-reviewed tier.
- `clinical_trial_result` requires a published result identifier
  (DOI/PMID/PMCID); a bare registry record must use `trial_registry_record`,
  which in turn requires at least one registry id. This extends the existing
  `NegativeEvidence._check_registry_tier` rule to cards.
- A tier that cannot be quoted is **unrated** (`tier_assigned` and `tier_method`
  both unset), never guessed. `cell_culture` vs `animal` vs `human_observational`
  is not derivable from any verified API field, so this is the common case until
  a reviewer or the M-L5 stage supplies a quote.
- `may_satisfy_evidence_layer` is False for `review_commentary`,
  `trial_registry_record` and unrated cards. Discovery v1 counts **no**
  literature layer at all (ADR-0014 invariant: literature touches no `layers`,
  no `evidence_layer_count`, no `confidence`); the property exists so a future
  layer rule cannot silently count a bibliographic fact as a biological one. A
  review may establish that an idea is already published; it can never satisfy
  an evidence layer.

## Decision 4 — Entities keep their channel, and unverified identities stay apart

`EntityMention` records `channel ∈ {source_metadata, third_party_annotation,
llm_assisted}` and keeps the `provider` for third-party annotations (the
Europe PMC Annotations API is a recall aid with attribution, not authority — the
dossier measured reagent proteins and a non-human UniProt id among its
`Gene_Proteins` annotations). `match_status ∈ {matched, unmatched, ambiguous}`
against LANTERN's DepMap symbol space, and an unmatched symbol is **recorded as
unmatched, never dropped**.

The `identity_unverified` flag (0003 §5.4, the VVD-214/VVD-133214 case) exists
on both mentions and cards and **requires a note**: two identifiers that may or
may not denote the same thing are held apart with the reason recorded, never
merged.

## Decision 5 — Licensing is enforced by the schema, not by convention

The three-way split (ADR-0015, dossier §3.4) is mechanical on the record:

- `license_class` must equal `classify_license(license_raw)` — a licence cannot
  be hand-upgraded; a null, custom or unrecognized licence is
  `other_or_unknown`, the no-redistribution default (34/200 sampled records
  carried a null licence).
- Full text may be stored only for an open-access record: a `SourceRecord` with
  closed-access flags and full text is unconstructable. LANTERN never fetches
  closed text by any route, and never through browser automation or a
  CF-bypass path.
- `full_text_status ∈ {retrieved, not_attempted, unavailable, not_open_access}`
  with `full_text_http_status` mandatory for `unavailable`: `isOpenAccess=Y` is
  not a promise of retrievable full text, and a 404 is recorded as **the fact
  "no OA full text"**, not as a failure.
- Abstract text is storable and never redistributable; the NLM attribution
  string travels on the record via `redistribution_note`, so an export step
  cannot forget it.

## Decision 6 — Novelty outcomes, and the record that makes a negative honest

The outcome vocabulary is exactly the dossier's, used verbatim:

```text
KNOWN-BASELINE | KNOWN-LITERATURE | NOVELTY-CHECKED-NEGATIVE
              | NOVELTY-AMBIGUOUS-SYMBOL | NOVELTY-CHECK-FAILED | UNCHECKED-NOVEL
```

`NoveltySearchRecord` carries every executed query with its per-query hit count,
databases searched, synonym flag, API version, date window, corpus release,
alias coverage gaps, semantic-channel state with its model id, review model id
and prompt hash. The validators are the teeth:

- `NOVELTY-CHECKED-NEGATIVE` requires recorded queries, zero total hits, no
  failed query, and the verbatim absence-of-evidence sentence. A failed query
  forces `NOVELTY-CHECK-FAILED` — a failure is **never** downgraded to a
  negative, which is precisely how a false novelty claim is manufactured.
- An `ExecutedQuery` records **either** a hit count **or** an error, never both
  and never neither.
- `NOVELTY-AMBIGUOUS-SYMBOL` requires the frozen ambiguity ceiling it tripped
  and hits exceeding it; `KNOWN-LITERATURE` requires ≥1 supporting claim id
  bound to a verbatim quote; `KNOWN-BASELINE` requires the matched baseline
  entry; `UNCHECKED-NOVEL` requires that no query ran (the subsystem was
  disabled — today's Discovery behaviour, preserved verbatim).
- The semantic channel's state is written down either way, so a card retrieved
  in a degraded mode says so.

**Contract change (breaking, scheduled for M-L7).** `NOVELTY_SCOPE` in
`discover/config.py` is today a hard equality check at study-load time.
`lantern.literature.models.NOVELTY_SCOPE_VERSIONS` introduces the versioned
registry the dossier called for — one entry per novelty-checker release, seeded
with Discovery v1's string — and a `NoveltySearchRecord` may only cite a
registered scope version. Replacing `NoveltyBaseline._check_scope`'s equality
with a registry lookup, and widening `NoveltyFlag` from `KNOWN` to
`KNOWN-BASELINE`/`KNOWN-LITERATURE`, changes a frozen study contract and every
stored card's flag vocabulary. It is recorded here and deliberately **not**
done as a quiet edit inside this milestone.

## Decision 7 — Storage layout and identifiers

The dossier's layout is adopted as written (ADR-0002 unchanged, no new
dependency, no vector index), with two implementation decisions:

- **`cards.parquet` is added** to the dossier's file list. The layout named
  `entities.parquet` with an FK to `card_id` but no table for the card itself,
  and card-level state (tier assignment, method, rationale, identity flags) has
  to live somewhere. Cards store their own fields; the source, claims and
  entities live in their tables and are rejoined on read.
- **Each row is a typed scalar projection plus a canonical `record_json`.**
  Literature records are irregular and partly nested (author lists, MeSH
  headings, locators), and an exact round-trip matters more than a wide schema.
  The scalar columns are what DuckDB views query; `record_json` is what
  reconstructs the validated model. Writes are append-only within a corpus
  release: re-writing an existing id with different content raises rather than
  amending fetched data.
- **Identifiers are derived, not random.** `card_id`, `claim_id`, `mention_id`,
  `stance_id` and `search_id` are sha256-derived from their content and context,
  so the same inputs produce the same ids on a re-run (Development Principle 7).
- **Embeddings carry their model id, revision and dimension in the Parquet file
  metadata**, one index per model; mixing two models raises, and a query from
  another model raises rather than joining incomparable vectors. The stored
  vector column's type is asserted before the `FLOAT[dim]` cast, because a
  Parquet round-trip erases the fixed-size array type. No embedding model is
  loaded anywhere in M-L1; the schema and guards exist so M-L6 cannot skip them.

## Alternatives Considered

- **One merged "literature record" type.** Simplest to write and the single
  most dangerous option in this subsystem: with source text, interpretation and
  model judgement in one row, nothing structural stops a rendering step from
  printing an LLM sentence beside a DOI as though the paper said it. Rejected —
  the separation is the whole point.
- **A `quote` field with a docstring telling authors to keep it verbatim.**
  Rejected: the dossier is explicit that the guarantee must be "four layers
  deep, not one docstring", and an unenforced convention fails exactly when a
  generative component is added later.
- **Storing an LLM summary with a citation but no quoted span.** Rejected: a
  citation without a quote cannot be checked, and an unquotable extraction is
  precisely the case that must be recorded as unrated rather than asserted.
- **Letting a model assign any tier, with review afterwards.** Rejected: the
  two separations the tier enum exists for (registry ≠ result, preprint ≠
  peer-reviewed) are exactly the ones a fluent model would smooth over. Where
  metadata decides, the model is not consulted.
- **A numeric confidence on stance records** (0–1, or "high/medium/low" mapped
  to a number). Rejected by `CLAUDE.md`: confidence must derive from explicit
  evidence criteria, and `extra="forbid"` makes the field unaddable at call
  time, not merely undocumented.
- **Treating "no results" as a novelty result without recording the scope.**
  Rejected: 0003 §5.6's own warning ("NOT exhaustive; top-ranked results only")
  is the standing precedent for why `NoveltySearchRecord` exists.
- **A single denormalized card table** (claims and entities inline as JSON).
  Rejected: FK enforcement and per-claim provenance are easier and stronger with
  real tables, and DuckDB views over separate Parquet files cost nothing.
- **Randomly generated record ids** (uuid4, as the provenance chain uses for its
  own records). Rejected here: re-running an ingest would produce new ids for
  identical content, making diffs across corpus releases unreadable.
- **Making `EvidenceCard` hold only `source_id`** rather than the source itself.
  Rejected: the validator could then not check the quote, which would move the
  entire binding into the storage layer and leave in-memory cards unchecked.

## Consequences

- A hallucinated quote cannot be constructed, stored, or read back — proved by
  fixture tests covering a fabricated quote, a misplaced locator, an
  overrunning locator and a claim citing another source.
- An `llm_assisted` claim cannot enter the store unless the fetched bytes it
  descends from are in the provenance chain, so every lineage walk from a card
  reaches a checksummed payload. When M-L5 lands, its output is bound by
  machinery that already exists and is already tested.
- Cards are cheap to reject and cheap to leave unrated. Expect most M-L3 seed
  cards to be `unrated` or mechanically tiered until a human confirms a quoted
  rationale; that is the intended shape, not an implementation gap.
- The novelty vocabulary is wider than Discovery v1's, so wiring it in is a
  breaking contract change with a scheduled milestone rather than an
  opportunistic edit.
- **Two `SourceRecord` models now exist**: the adapter's fetch-layer record
  (`lantern.datasets.literature.records`) and this schema's store record, with
  `lantern.datasets.literature.bridge` converting between them and a documented
  field-by-field mapping. They were built in parallel by design. The duplication
  is real and is recorded, not hidden: consolidating on one model (and one
  `classify_license`/`LicenseClass` vocabulary) should be settled before M-L3
  seeds the WRN card set, and belongs in a follow-up ADR amendment rather than a
  silent refactor of either package.
- Nothing here retrieves anything, ranks anything, or says anything about
  treatment. A literature record is a bibliographic fact about what has been
  published — never a biological or clinical fact in its own right.
