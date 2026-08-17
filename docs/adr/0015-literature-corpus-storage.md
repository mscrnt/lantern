# ADR-0015: Literature corpus — definition, acquisition, storage, licensing

- **Status:** Accepted
- **Date:** 2026-08-17
- **Governs:** `src/lantern/datasets/literature/` (M-L2 adapter),
  `data/raw/literature/`, `data/processed/literature/`
- **Grounded by:** `docs/research/0006-literature-subsystem-groundwork.md`
  (the verified dossier; every measured number cited below is its 2026-08-17
  measurement unless marked as measured by a LANTERN run)
- **Related:** ADR-0002 (Parquet + DuckDB), ADR-0003 (adapter architecture),
  ADR-0008 (data release pinning)

## Context

The literature subsystem (milestones M-L1..M-L4, zero-LLM by design) needs a
real corpus: which queries define it, how it is fetched, where the bytes
live, how a moving source is pinned, how it stays current, and what the
licensing terms permit. The groundwork dossier measured the Europe PMC API's
actual behavior — pagination, payload sizes, rate-limit reality, retrieval
traps — and those measurements, not preferences, drive the decisions here.

## Decision 1 — Corpus definition: pre-registered query families

Europe PMC is the primary corpus instrument (it indexes full text; measured
contrast on the same MSI × dependency concept: Europe PMC 2,166 vs PubMed
86). PubMed remains a secondary, independent instrument for enrichment and
change detection (Decision 5).

The corpus is defined by **frozen, pre-registered query families**
(`lantern/datasets/literature/queries.py`), never by ad-hoc searches:

| Family | Disposition | Dossier reference (2026-08-17) | LANTERN v1 measured (ingest run 2026-08-17, release `2026-08-17-1`) |
|---|---|---|---|
| CORE — (MSI terms) AND (dependency terms) | ingested in full; metadata + OA full text | 2,166 | 2,379 fetched (MED 2,289 / PMC 64 / PPR 24 / PAT 2) → 2,377 imported (2 PAT excluded, recorded); see drift note |
| DRUG-baseline — MSI AND drug terms AND 0003 §5.6 baseline genes | ingested, linked set, metadata only, never merged into CORE | none published for the restriction (unrestricted DRUG: 5,719) | 1,321 ingested (unrestricted probe: 6,106, recorded as drift reference) |
| TUMOR | **not ingested** — pre-flagged "too loose to ingest as written" (14,112) | 14,112 | not run |
| Novelty probes | per-candidate at scan time (M-L4), never stored as a corpus | per-gene table | not in M-L2 scope |

**Measured run outcome (real ingest, 2026-08-17 UTC).** CORE: 1,845
requests over a 36-minute fetch window (~0.85 req/s average — under the
ceiling), full-text pass 1,827 probes → **1,812 retrieved, 15 HTTP 404**
(PMC6580861 / Chan 2019 among them — the dossier's trap case reproduced and
recorded as data), 0 other errors; both known-positive controls present;
API version 6.9 observed on every response. DRUG-baseline: 13 requests, 29
seconds. Unified store table: 3,274 unique articles (424 articles matched
both families; each written once, overlap recorded). License classes over
the store: 1,859 commercial-use-allowed / 680 non-commercial-only / 735
other-or-unknown (no redistribution).

**Drift note (a finding, not a failure).** The dossier recorded its hit
counts but not its literal query strings, so the v1 strings are LANTERN's
frozen reconstruction of the dossier's concepts. The CORE reconstruction
returned 2,379 vs the dossier's 2,166 (+9.8%): some combination of term-set
differences and one day of index movement (the dossier itself observed
61,497 records updated site-wide in a single day). Both numbers are recorded
in the snapshot manifest; neither is adjusted to match the other. The
dossier also flags that the CORE query has **not** been recall-audited
against a gold set — 2,379 is what this query returns, not the literature's
true size.

**Trap guards (mandatory, in code).** An unknown field name returns 0 hits
with no error, so every pre-registered query enforces (a) a non-zero
hit-count assertion and (b) a known-positive control that must appear in the
fetched ID set — CORE: MED:30971823 (Chan 2019); DRUG-baseline:
MED:39589774 (Castro 2025). A query that fails either guard aborts the
ingest (`FieldGuardError`); an empty corpus must never look like a valid
negative.

**Patent exclusion.** `SRC:PAT` records leak into the CORE result set (2 in
the dossier's count). Per the dossier's CORE disposition they are excluded at
import — with their ids recorded in the import provenance, and the raw
payloads retaining them verbatim. Nothing is silently dropped.

## Decision 2 — Acquisition pipeline and rate limits

The dossier §3.8 pipeline shape, implemented in `LiteratureAdapter.download`:

1. probe (hit-count guard) →
2. discovery pass (`resultType=idlist`, `pageSize=1000`, **cursorMark walk**
   — the only pagination that works; `page`/`pageNumber` silently return
   identical ID lists) →
3. known-positive control guard →
4. metadata pass (`resultType=core`, `pageSize=200`, raw JSON stored
   verbatim, never overwritten) →
5. full-text pass, CORE only: the retrievable predicate is
   `isOpenAccess=Y AND inEPMC=Y` (`isOpenAccess` alone is not a promise —
   measured 404 on PMC6580861 despite `isOpenAccess:Y`). A `fullTextXML`
   404 is recorded as the **fact "no OA full text"** with its HTTP code in
   `full_text_status` — it is data, not an error, and is never retried →
6. manifest (the corpus-release pin, Decision 3).

`synonym=false` is always sent explicitly (flipping it changes hit counts;
it is pinned in provenance). Sort is pinned (`P_PDATE_D desc`) so the cursor
walk is stable within a snapshot.

**Rate limits.** Europe PMC documents no numeric limit ("limit applied per
IP address" is the only staff statement; the 10 req/s figure is a forum
questioner's number, UNVERIFIED). LANTERN runs single-threaded, hard
concurrency 1, ≥0.4 s between request starts (≤2.5 req/s, under the
dossier's conservative ≤3 req/s ceiling), with jittered exponential backoff
on 429/5xx. This is an engineering courtesy, not a documented limit. NCBI
E-utilities (secondary instrument, future use) verifiably enforce 3 req/s
without a key — 429s were measured at 4.4 req/s — and require a registered
`tool`/`email`; any API key goes through `.env`, never config.

**Prohibited paths.** LANTERN never routes literature acquisition through
browser automation or a CF-bypass fetcher (Playwright, FlareSolverr) against
publisher, PMC, or Europe PMC pages — both providers prohibit systematic
bulk downloading of articles from their main sites. Closed-access papers get
the abstract + metadata tier only, and the absence of full text is a
recorded data field. There is deliberately no fallback fetch path in the
client to grow this behavior back.

## Decision 3 — Custody and the corpus-release pin

Literature is an unpinnable moving source under the Data Release Policy
(ADR-0008's "newest-data" track): the pin is the **local snapshot**.

```text
data/raw/literature/europepmc/<family>/<date>/
    idlist-p*.json  core-p*.json  fulltext/PMC*.xml   # verbatim bytes
    *.sha256                                          # one sidecar per payload
    manifest.json (+ .sha256)                         # the corpus-release pin
data/processed/literature/<corpus-release>/
    sources_<family>.parquet                          # adapter layer: per-family rows
    sources.parquet                                   # subsystem layer: one row per
                                                      # article, written through the
                                                      # M-L1 store API (ADR-0017)
```

The adapter layer keeps per-family membership, full-text path custody and
`query_family`; the subsystem table (written via
`lantern.literature.LiteratureStore.write_sources` by the bridge in
`lantern.datasets.literature.bridge`) holds one row per article with OA full
text inline — an article matching both families is written once, with the
overlap ids reported by the bridge, never silently merged.

- Every payload is stored **verbatim** with a sha256 sidecar and is never
  overwritten (`PayloadExistsError`); import re-verifies every sha before
  parsing (`PayloadIntegrityError`), so tampered or truncated raw data can
  never be imported silently.
- `corpus_release = <utc-date>-<n>` is recorded in the manifest, on every
  Parquet row, and in the Parquet schema metadata, together with the exact
  query string, `synonym` flag, sort, API version observed (6.9 at ingest),
  per-pass hit counts, request count, and the fetch window (start/end UTC).
- Import emits a `source_dataset` provenance record for the snapshot and an
  `imported_artifact` record (sha256 of the Parquet) chained to it, so a
  lineage walk from any downstream card reaches the raw payload and its
  query string.
- Each `SourceRecord` row carries its own custody columns:
  `raw_payload_path`, `raw_payload_sha256`, `retrieved_at`, `query_family`,
  `query_string`, `synonym`, `api_endpoint`, `api_version`,
  `corpus_release`, and the full-text outcome (`full_text_status`,
  HTTP code, XML path + sha where retrieved). `cited_by_count` is recorded
  and is never a ranking signal.

## Decision 4 — Storage and retrieval: Parquet + DuckDB brute force, no vector index

This corpus is trivially local-first (dossier estimate ≈0.3–0.55 GB raw,
uncompressed; there is no size argument for any cloud or distributed
component). Retrieval over it stays on ADR-0002's exact architecture —
Parquet queried in place by DuckDB, the DuckDB file a rebuildable catalog —
with **no new dependency and no new infrastructure**.

For the future semantic channel (M-L6), similarity search is **brute force
in DuckDB core functions**, measured by the dossier on this workstation
(DuckDB 1.5.5):

- 200,000 × 384-dim in-memory `array_cosine_distance` top-10: **0.095 s**
- 50,000 × 768-dim straight off ZSTD Parquet: **0.73–0.79 s**
  (`list_cosine_distance` without cast: 0.451 s)

At ≤ tens of thousands of abstracts, a full scan is sub-second. The **VSS
extension is rejected**: it is a 32.8 MB network-fetched binary pinned to
the DuckDB build (re-fetch on every upgrade — incompatible with offline
reproducibility), HNSW persistence sits behind an experimental flag with
documented WAL-recovery gaps and possible index corruption on unexpected
shutdown. **Numeric revisit threshold: > ~1M chunks or > 1 s p95** — not
"if it feels slow".

Implementation gotcha encoded in the storage layer: a Parquet round-trip
erases the fixed-size array type (`FLOAT[n]` → `FLOAT[]`), so embedding
tables must carry `dim` as a column/metadata and cast on read
(`v::FLOAT[dim]`) so a dimension mismatch fails loudly (no measurable cost:
0.458 s vs 0.451 s). Embedding Parquets carry model id + dimension in
metadata and an index may be queried only by the model that built it —
that rule lands with M-L6, but the storage contract is fixed here.

## Decision 5 — Incremental sync: not on the retiring feed

**The PMC OA Web Service (`oa.fcgi`) retires on or after 2026-08-24** —
seven days after the dossier's measurements — so nothing is built on it.
The sync design, in priority order:

| Mechanism | Role |
|---|---|
| Europe PMC `UPDATE_DATE` windows | primary incremental (works and is indexed; measured: MSI ∧ one-day window = 84) — but its event semantics are undocumented, hence the backstop |
| PubMed `EDAT`/`LR` windows + daily update files | independent second instrument; the daily files are the **only verified deletion/retraction feed** in the stack |
| Monthly full cursorMark re-walk + diff | mandatory correctness backstop (Europe PMC reindexes; `UPDATE_DATE` semantics unverified) |
| PMC OAI-PMH (`set=pmc-open`) | fallback; not named in the retirement notice — re-verify after 2026-08-24 |
| PMC AWS `pmc-oa-opendata` bucket | bulk replacement path; its README adds a "only distribute data licensed for redistribution" clause |

Each sync produces a **new corpus release** (new snapshot directory, new
manifest); releases are never edited in place. Retraction status is captured
mechanically per record (`Retracted Publication` in `pubTypeList`) and
belongs on every downstream card. Incremental sync is designed here but
implemented in a later milestone; v1 ships full-walk snapshots only.

## Decision 6 — Licensing: the three-way split, enforced per record

The split (dossier §3.4, from NLM/PMC/Europe PMC terms verbatim):

1. **Abstracts (PubMed/MEDLINE): storable, not redistributable.** "Some
   abstracts may be protected by copyright." Local storage, indexing and
   embedding for internal research is supported; redistribution of abstract
   text is not blanket-licensed. NLM attribution ("Courtesy of the U.S.
   National Library of Medicine") applies to any derived exposure.
2. **OA full text: redistributable only per article, per its
   machine-readable license.** Every record stores its raw `license` string
   and a mechanical `license_class`: CC0/CC BY/CC BY-SA/CC BY-ND →
   redistributable with attribution; CC BY-NC\* → internal use only;
   **null/custom/unrecognized → no redistribution** (the conservative
   default — 34/200 sampled records carried a null license). Every export
   path must gate on the stored per-article class.
3. **Closed full text: never fetched, by any route.** The 404 outcome is
   recorded as data (Decision 2); there is no scraping fallback.

Whether an *embedding* of licensed text is a derivative work is an open
legal question (no provider terms page mentions embeddings). Until resolved:
embeddings computed from the corpus are treated as **internal research
artifacts and are not redistributed**, regardless of the source license.

## Consequences

- The corpus is reproducible from configuration: frozen query strings, a
  dated snapshot with per-payload checksums, and drift recorded against the
  dossier baseline rather than papered over.
- Zero LLM and zero GPU anywhere in acquisition or storage; the whole M-L2
  surface runs on CPU + network and is fixture-testable offline.
- The dossier's literal query strings were not preserved in the dossier, so
  v1 counts are not directly comparable to the dossier's — both are carried,
  and a future recall audit against the 0003 §5.6 baseline papers can
  tighten the CORE family in a v2 release (new corpus release, new ADR note,
  never an in-place edit).
- A snapshot directory is written once; a failed run leaves a partial
  directory that must be inspected and removed by a human (the adapter
  refuses to write into a non-empty snapshot). Resumable checkpointing from
  the persisted ID frontier is a candidate improvement for the incremental
  milestone.
- ADR-0016 (LLM provider/model strategy for M-L5+) and the evidence-card
  schema ADR own everything downstream of `SourceRecord`; nothing in this
  ADR licenses any interpretive step.
