# Study record 0007 — Literature novelty check 001 (M-L4, lexical, zero-LLM)

- **Document type:** study record of an EXECUTED literature novelty check —
  not a discovery study, not a reproduction, and **not a novelty claim**
- **Run:** `2026-08-17-literature-check-016` (`runs/` is gitignored local
  history; the run holds the immutable config, `results/novelty.json`,
  `report.md` and the provenance chain)
- **Checked run (read-only, unmodified):** `2026-08-17-msi-high-discovery-012`
  — the Discovery Mode v1 slate of study
  [0005](0005-msi-high-discovery-001.md), 15 candidates
- **Check contract:** `studies/literature-novelty-v1.yaml`, scope
  `v3-lexical-europepmc` (registered in `NOVELTY_SCOPE_VERSIONS`)
- **Corpus release:** `2026-08-17-2` (local snapshot pin; §2)
- **Instrument:** frozen fielded Europe PMC queries, two arms (local corpus
  snapshot + live REST probes), symbol-ambiguity guard. **Zero LLM, zero
  embedding model** — the M-L4 phasing discipline of dossier
  [0006](0006-literature-subsystem-groundwork.md) §1.2: citation custody
  before the component that can fabricate exists.
- **Date:** 2026-08-17

**What this record is.** A statement of what was searched for each candidate,
in what scope, with which instrument, and what came back. Every outcome below
is about the *search*, not the biology.

**What this record is not.** Not evidence that any candidate is new, not a
finding, not a treatment claim. `NOVELTY-CHECKED-NEGATIVE` records the
**absence of retrieved evidence within the recorded scope** — never evidence
of novelty. No retrieved record has been judged to support or contradict any
candidate; stance is the M-L5 review stage
([ADR-0016](../adr/0016-llm-provider-strategy.md)), which has not run.

---

## 1. Question

Discovery Mode v1 flagged 11 of its 15 MSI-high candidates `UNCHECKED-NOVEL` —
"we did not look." This check retires that flag honestly: each candidate (and
its declared aliases) is searched against the literature with frozen,
reproducible queries, and exits with one outcome from the fixed vocabulary of
dossier 0006 §4.2 /
[ADR-0017](../adr/0017-evidence-card-schema.md):

`KNOWN-BASELINE | KNOWN-LITERATURE | NOVELTY-CHECKED-NEGATIVE |
NOVELTY-AMBIGUOUS-SYMBOL | NOVELTY-CHECK-FAILED | UNCHECKED-NOVEL`

The frozen dossier baseline is evaluated first and is dispositive; a failed
query is never downgraded to a negative; an over-ambiguous symbol is queued
for human refinement, never truncated to a readable top-N.

## 2. Corpus

Release `2026-08-17-2`: **3,277** Europe PMC source records with verbatim
raw-payload custody (per-record `raw_payload_path` + sha256, data_root-
relative), from the three pre-registered families of
[ADR-0015](../adr/0015-literature-corpus-storage.md) — `core`
(MSI × dependency, OA full text where retrievable), `drug-baseline`
(MSI × drug terms ∩ baseline genes) and `seed-supplement` (the seed-set
sources the CORE walk did not return). 1,812 records carry retrieved OA
full-text XML, each with its **own** path + sha256 custody and an
`imported_artifact` provenance record (the search page's checksum does not
cover the XML bytes). Raw carriers on the stored records:
`mesh_heading_list` non-empty on 1,939, `chemical_list` on 1,502,
`full_text_url_list` on 3,277.

Release `-2` is a **re-bridge of the same 2026-08-17 adapter snapshots** as
release `-1` (same raw payloads, same fetch, no new network) after a bridge
extraction fix: in `-1` the three raw-carrier columns above were silently
empty on every row and full texts carried no record-level checksum. The store
is append-only within a release, so the fix ships as a new release; the
re-bridge is recorded in the release's provenance
(`data/processed/literature/2026-08-17-2/export_provenance.json`).

The M-L3 seeded WRN card set (18 cards, 29 claims + tier rationales; specs in
`src/lantern/literature/seed.py`) was built against this release with every
curated span resolved by offset + sha256 reference and validated verbatim
against the stored source text. The committed specs carry **no abstract
text** — offsets and hashes only — honouring the licensing three-way split
(0006 §3.4: abstracts are storable for local research, not redistributable).

## 3. Search scope (frozen; this is the whole scope)

Three templates per candidate symbol and per declared alias, all
title/abstract-fielded, all sharing ONE MSI term block (7 terms, defined once
in the config), all carrying an explicit `SRC` restriction so the declared
database set is the searched set:

1. `msi-dependency-title-abs` (evidence): symbol ∧ MSI block ∧ dependency
   block, over `MED`/`PMC`/`PPR`;
2. `msi-preprints` (evidence): symbol ∧ MSI block ∧ `SRC:"PPR"` — preprints
   queried explicitly or they are missed;
3. `ambiguity-probe`: symbol ∧ MSI block over `MED`/`PMC`/`PPR` — a superset
   of both evidence probes **by construction** (shared block).

Both arms run every query: the local arm evaluates the frozen string against
the corpus snapshot with a restricted boolean evaluator (recorded as an
approximation, not a reimplementation, of Europe PMC's indexing); the live arm
re-runs the identical string against Europe PMC REST (API 6.9 observed,
`synonym=false` pinned, observed HTTP status recorded). Hit counts are
recorded separately per arm and never summed.

**Ambiguity ceiling 300**, calibrated live 2026-08-17 against this contract's
own ambiguity template: SET 850 (English word; tripped ceiling would exit
`NOVELTY-AMBIGUOUS-SYMBOL`), WRN 80, ATR 49, MAX 15, RPL22L1 8, DHX9 4,
TMEM249 0. Dossier 0006's SET 778 / ATR 205 / WRN 141 figures came from a
different query and calibrate nothing here; the config records both tables,
separately labelled.

Aliases come from the hand-curated table in the config
(no HGNC service); the coverage gap is declared on every search record.

## 4. Per-candidate outcomes

Outcome tally: `KNOWN-BASELINE` × 4, `NOVELTY-CHECKED-NEGATIVE` × 11. Six
queries executed per alias-free candidate (3 templates × 2 arms; candidates
with declared aliases run each template once per alias); zero queries failed
in this run.

| Candidate | Flag before (scan) | Outcome (this check) | Local hits | Live hits | Ambiguity max | Seed cards | Retrieved cards | Hits not attached |
|---|---|---|---|---|---|---|---|---|
| `WRN` | KNOWN | **KNOWN-BASELINE** | 116 | 143 | 80 | 13 | 6 | 34 |
| `RPL22L1` | KNOWN | **KNOWN-BASELINE** | 3 | 11 | 8 | 1 | 0 | 0 |
| `RNPC3` | UNCHECKED-NOVEL | **NOVELTY-CHECKED-NEGATIVE** | 0 | 0 | 0 | 0 | 0 | 0 |
| `WDR74` | UNCHECKED-NOVEL | **NOVELTY-CHECKED-NEGATIVE** | 0 | 0 | 0 | 0 | 0 | 0 |
| `DHX9` | KNOWN | **KNOWN-BASELINE** | 5 | 7 | 4 | 1 | 1 | 0 |
| `TRNAU1AP` | UNCHECKED-NOVEL | **NOVELTY-CHECKED-NEGATIVE** | 0 | 0 | 0 | 0 | 0 | 0 |
| `HSD17B10` | UNCHECKED-NOVEL | **NOVELTY-CHECKED-NEGATIVE** | 0 | 0 | 0 | 0 | 0 | 0 |
| `PELO` | KNOWN | **KNOWN-BASELINE** | 7 | 8 | 4 | 2 | 1 | 0 |
| `CDAN1` | UNCHECKED-NOVEL | **NOVELTY-CHECKED-NEGATIVE** | 0 | 0 | 0 | 0 | 0 | 0 |
| `ESPL1` | UNCHECKED-NOVEL | **NOVELTY-CHECKED-NEGATIVE** | 0 | 0 | 0 | 0 | 0 | 0 |
| `PRPF39` | UNCHECKED-NOVEL | **NOVELTY-CHECKED-NEGATIVE** | 0 | 0 | 0 | 0 | 0 | 0 |
| `EARS2` | UNCHECKED-NOVEL | **NOVELTY-CHECKED-NEGATIVE** | 0 | 0 | 0 | 0 | 0 | 0 |
| `PDS5A` | UNCHECKED-NOVEL | **NOVELTY-CHECKED-NEGATIVE** | 0 | 0 | 0 | 0 | 0 | 0 |
| `RPS23` | UNCHECKED-NOVEL | **NOVELTY-CHECKED-NEGATIVE** | 0 | 0 | 0 | 0 | 0 | 0 |
| `MRPL33` | UNCHECKED-NOVEL | **NOVELTY-CHECKED-NEGATIVE** | 0 | 0 | 0 | 0 | 0 | 0 |

Reading the columns honestly:

- **Seed cards** are curated M-L3 citations LANTERN already holds for the
  symbol — attached by symbol match, **not** retrieval results of this run.
  **Retrieved cards** are quote-bound co-mention cards built from records this
  run's queries actually returned (local snapshot). The two populations are
  counted and worded separately end to end, and every retrieved card carries
  `is_comention_only=true` with `may_satisfy_evidence_layer=false`: a lexical
  co-mention with no stance judged can never count as an evidence layer,
  whatever its mechanical tier.
- The four `KNOWN-BASELINE` outcomes are dispositive baseline matches
  (0003 §5.6); literature can only add citations to them.
- The eleven `NOVELTY-CHECKED-NEGATIVE` outcomes each carry the full executed
  query set and the verbatim absence sentence: *absence of retrieved evidence
  within the recorded scope, not evidence of novelty.*
- **Hits not attached** are retrieved local records above the per-candidate
  retrieved-card budget (6) — counted and recorded, never hidden.

## 5. Limitations

1. **Lexical-only (v1).** No semantic/embedding channel runs in this scope
   (`semantic_channel: disabled` on every search record): a paper that never
   uses the frozen terms is invisible to this check. The 5090 embedding
   channel is M-L6..L7 (dossier 0006 §2, §4.3).
2. **No stance, no evidence layers.** A co-mention is a bibliographic fact.
   The LLM review stage (pydantic-ai against the Overlord vLLM endpoint,
   ADR-0016) is M-L5 and has not run; nothing here judged whether any
   retrieved record supports or contradicts a candidate, and no Discovery
   card's `evidence_layer_count` changed.
3. **Alias coverage is a hand-curated table.** A candidate whose literature
   uses an undeclared synonym is searched under a name that literature may
   not use; a zero-hit result reflects the alias table as much as the
   literature.
4. **The local arm is an approximation** of Europe PMC's own indexing
   (word-bounded phrase matching over stored title + abstract; no stemming,
   no synonym expansion, no full-text index). Quote-bound cards are built
   from the local snapshot only; live-arm hits beyond the snapshot are
   recorded as counts, not read.
5. **Hit counts drift.** Europe PMC reindexes daily (0006 §3.6); live counts
   are timestamped observations, and the local arm is bounded by the
   snapshot's fetch date.
6. **The checked Discovery run is unchanged.** Its cards keep the flags its
   own scan produced; the six-outcome vocabulary is wired back into the
   Discovery card contract only at M-L7 (ADR-0017 Decision 6, a breaking
   change).

## 6. Reproducibility

- Frozen contract: `studies/literature-novelty-v1.yaml`
  (sha256 recorded in the run config; scope `v3-lexical-europepmc`).
- Run artifacts: `runs/2026-08-17-literature-check-016/` — immutable
  `config.yaml`, `results/novelty.json` (every executed query with database
  set, hit count or error, observed HTTP status and timestamp, per
  candidate), `report.md`, `provenance.json`, plus the
  `novelty_search_log` table in `data/lantern.duckdb`.
- Corpus: `data/processed/literature/2026-08-17-2/` (sources, cards, claims
  Parquet + `seed_cards.json` + `export_provenance.json`); raw payloads under
  `data/raw/literature/europepmc/` with sha256 sidecars.
- Custody re-check performed on this run: all 69 attached claims validate
  verbatim against their stored source text; all referenced raw payload
  files and full-text files hash to their recorded sha256.
