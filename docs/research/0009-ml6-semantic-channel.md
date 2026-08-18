# Study record 0009 — M-L6 semantic recall channel: the measured gate

- **Document type:** study record of an EXECUTED instrument evaluation — not a
  discovery study, not a reproduction, and **not a biological finding**
- **Gate:** `ml6-recall-gate-v1`, sha256
  `7f15110a8131a2cb8d8e811d6fd2aa0bb5a72ff9f91f95e9225a8ed2387fe5ba`
  (`src/lantern/literature/recall_gate.py`) — **frozen and hashed before any
  channel was measured**
- **Decision: SHIP the embedder. DO NOT SHIP the reranker.** Both verdicts are
  measured, and both are qualified in §7.
- **Corpus release:** `2026-08-17-2` (3,277 Europe PMC source records)
- **Checked run (read-only, unmodified):** `2026-08-17-msi-high-discovery-012`,
  the 15-candidate Discovery Mode v1 slate of study
  [0005](0005-msi-high-discovery-001.md)
- **Runs:** `2026-08-18-literature-check-001` (arm A, lexical, scope v3) and
  `2026-08-18-literature-check-002` (arm B, lexical + dense, scope v4);
  `runs/` is gitignored local history
- **Contract:** `studies/literature-novelty-v2-semantic.yaml`, scope
  `v4-lexical-plus-semantic-qwen3-8b`
- **Date:** 2026-08-18

**What this record is.** A statement of how a second recall instrument was
measured against the first, on a ground truth defined before the measurement,
against a pass mark chosen before the measurement, and what happened to the 15
candidates when the new instrument was switched on.

**What this record is not.** Not evidence about any gene. Retrieval is a
bibliographic operation: it says which papers exist and were returned, never what
they mean. No stance was judged, no evidence layer was added to any Discovery
card, and no candidate's biology changed. The one outcome that moved (§5) moved
in the *bibliographic* record only, and §5.2 argues against over-reading it.

---

## 1. Why a gate at all

Dossier [0006](0006-literature-subsystem-groundwork.md) §4.5 sets the M-L6
acceptance condition in five words: **"If it adds nothing, it does not ship."**
A recall channel that costs 15 GB of VRAM, an optional dependency chain and a new
failure mode has to earn its place with a number, not with the intuition that
embeddings are good.

That only means something if the measurement cannot be adjusted after the
numbers appear. So the definition, the ground truth, the pass marks and the
arithmetic were written into `lantern/literature/recall_gate.py`, hashed, and the
hash printed, **before the lexical baseline was computed**. The hash is asserted
by a unit test (`test_the_frozen_gate_is_exactly_what_the_research_record_cites`),
so editing the definition after the fact breaks the suite rather than quietly
rewriting history.

## 2. The frozen measurement definition

Reproduced from the frozen module, verbatim in substance:

- **Ground truth.** The (gene, source_id) pairs obtained by flattening the **18
  curated M-L3 seed cards** of release `2026-08-17-2` over the genes each card is
  literature *about* (`SeedCardSpec.genes`). That is **34 pairs over 17 genes**:
  WRN 13, HBS1L 2, MUS81 2, PELO 2, RPL22 2, SMARCAL1 2, and ATM / DHX9 / ERCC1 /
  ERCC4 / MRE11 / NBN / PPM1D / RAD50 / RPL22L1 / SKIC3 / TTC37 one each. Every
  one of these sources is present in the searched snapshot, so both channels
  could in principle return all of them.
- **Query set.** Those 17 genes.
- **Hit.** The channel's retrieval set for gene *g* contains source *s* for a
  ground-truth pair *(g, s)*. **Retrieval sets, before any card budget** — the
  6-cards-per-candidate cap is a reporting cap, not a property of a recall
  channel.
- **Recall.** Pooled `|retrieved ∩ GT| / |GT|` over all 34 pairs. Per-gene recall
  is reported beside it, never instead of it.
- **GT-precision-proxy.** Pooled `|retrieved ∩ GT| / |retrieved|`. This is a
  **lower bound on precision, not precision**: the ground truth is not an
  exhaustive relevance judgement of 3,277 records, so a retrieved record outside
  it may be perfectly relevant. It is used **only** to compare channels on
  identical data.
- **Layer B (diagnostic only, never in the gate arithmetic).** The lexical
  channel's own retrieval sets, which are known-retrievable by construction.

### 2.1 The pre-registered ship criterion

All four must hold. Any failure ⇒ the channel does not ship enabled, and the
negative result is published.

| # | Condition | Frozen mark |
|---|---|---|
| **G1** | Of the ground-truth pairs the **lexical** channel misses, the **semantic** channel must retrieve at least this share. If the lexical channel misses nothing, G1 fails by construction. | ≥ **0.30** |
| **G2** | Union recall ≥ this multiple of lexical recall (the union must never lose). | ≥ **1.0×** |
| **G3** | Union GT-precision-proxy ≥ this multiple of the lexical channel's, so recall is not bought by flooding candidates. | ≥ **0.50×** |
| **G4** | Of the **11** candidates the M-L4 lexical check resolved `NOVELTY-CHECKED-NEGATIVE`, at most this many may become `NOVELTY-CHECK-FAILED` (retrieved, unbindable). Genuinely *finding* literature is the desired outcome and is not penalised. | ≤ **3** |

The **reranker is a separate stage with a separate rule**: pinned only if it
improves GT-precision-proxy *without* losing ground-truth recall relative to the
embedder alone.

### 2.2 The ground truth's weaknesses, stated up front

These travel with the numbers rather than sitting in a footnote, and they are
asserted in code (`GATE_LIMITATIONS`) so they cannot be dropped when this record
is superseded.

1. **It is small** — 34 pairs. One pair moves pooled recall by ~3 points. Nothing
   here supports a narrow confidence interval, and none is quoted.
2. **It is partly self-referential** — the seed set was curated from the same
   WRN-program literature the lexical channel was designed around, and Layer B is
   literally the lexical channel's own output. This measurement can show that one
   channel finds what the other misses. It **cannot** establish either channel's
   absolute recall against the literature.
3. **It is gene-imbalanced** — WRN supplies 13 of 34 pairs, so pooled recall is
   weighted toward one gene's literature. Per-gene recall is in §3.2.
4. **It measures retrieval, not evidence** — a retrieved record is a
   bibliographic fact and nothing more.
5. **Nothing samples what BOTH channels miss.** The union's 0.971 is recall over
   a curated set, never over the literature.

## 3. Measured results

Both channels were measured on the identical ground truth, the identical corpus
snapshot, and identical alias tables. The full artifact is
`data/results/ml6_recall_gate.json` (gitignored local history).

### 3.1 Pooled

| Channel | Recall | Hits / GT | Retrieved pairs | GT-precision-proxy |
|---|---|---|---|---|
| **Lexical** (M-L4 as shipped, evidence probes, local arm) | **0.824** | 28 / 34 | 85 | 0.329 |
| **Semantic** (Qwen3-Embedding-8B, no reranker) | **0.971** | 33 / 34 | 102 | 0.324 |
| **Union** (lexical ∪ semantic) | **0.971** | 33 / 34 | 120 | 0.275 |
| Semantic + reranker (0.6B, keep 20) | 0.676 | 23 / 34 | 72 | 0.319 |
| Union with reranked semantic | 0.912 | 31 / 34 | 114 | 0.272 |

**The recall delta is the headline.** The lexical channel missed **6** of the 34
ground-truth pairs. The semantic channel recovered **5 of those 6 — a recovery
rate of 0.833 against a pre-registered mark of 0.30.**

Recovered pairs (the papers the frozen lexical query could not reach):

| Gene | Source | Why the lexical arm missed it |
|---|---|---|
| WRN | `MED:41656870` (Fowler 2026) | title/abstract does not carry the frozen MSI **and** dependency phrase pair |
| WRN | `MED:38587317` (Picco 2024) | same |
| RPL22 | `MED:39146182` (Weinstein 2024) | same |
| RPL22 | `MED:41005533` (Osborne-Frazier 2026) | same |
| RPL22L1 | `MED:39146182` (Weinstein 2024) | same |

The single pair **neither** channel retrieved is `HBS1L` → `MED:39910293`
(Borck 2025). The dense arm admitted exactly one HBS1L record and it was not this
one; the record is in the corpus and is a curated seed card, so this is a
genuine, recorded miss by both instruments.

Two of the five recoveries — Fowler 2026 and Osborne-Frazier 2026 — are papers
dossier 0006 §2.3 explicitly warns must not be re-"discovered". The dense channel
reaching them is the failure mode that warning describes being *closed*, not
opened.

### 3.2 Per gene (lexical / semantic / union)

| Gene | Lexical | Semantic | Union |
|---|---|---|---|
| WRN | 11/13 | **13/13** | 13/13 |
| RPL22 | **0/2** | **2/2** | 2/2 |
| RPL22L1 | **0/1** | **1/1** | 1/1 |
| HBS1L | 1/2 | 1/2 | **1/2** |
| MUS81, PELO, SMARCAL1 | 2/2 | 2/2 | 2/2 |
| ATM, DHX9, ERCC1, ERCC4, MRE11, NBN, PPM1D, RAD50, SKIC3, TTC37 | 1/1 | 1/1 | 1/1 |

The dense channel is not uniformly better: it matches the lexical arm on 14 of 17
genes, wins decisively on RPL22 / RPL22L1 (0 → full recall) and on WRN
(11 → 13), and neither channel closes HBS1L.

### 3.3 Precision cost

The union's GT-precision-proxy is 0.275 against the lexical channel's 0.329 —
**0.835× , comfortably above the 0.50× mark.** Read this only as "the union did
not flood the candidate sets": both absolute numbers are lower bounds, because
most retrieved records are simply not in a 34-pair curated set.

### 3.4 The reranker: measured, and NOT pinned

`Qwen/Qwen3-Reranker-0.6B` @ `e61197ed45024b0ed8a2d74b80b4d909f1255473`
(595,776,512 params, Apache-2.0, `Qwen3ForCausalLM`; metadata verified live
against the Hugging Face model API before pinning, as the dossier required).

As a **set** operation at the frozen keep-depth of 20 it dropped recall from
0.971 to 0.676 while leaving GT-precision-proxy essentially unchanged
(0.324 → 0.319). Because keep-depth and ordering are confounded in that number, a
separate **post-hoc ordering diagnostic** (`data/results/ml6_reranker_diagnostic.json`;
post-hoc, and it did not and could not influence the frozen gate) re-ran both
orderings over the *identical* admitted pool:

| Ordering | R@5 | R@10 | R@20 | R@30 | R@50 |
|---|---|---|---|---|---|
| Cosine (dense) | 0.618 | **0.706** | **0.794** | **0.882** | 0.971 |
| Qwen3-Reranker-0.6B | 0.618 | 0.618 | 0.676 | 0.853 | 0.971 |

**The reranker's ordering is never better than raw cosine and is worse at every
intermediate depth.** It fails its own rule (it loses recall and buys no
precision), so it is **not pinned**, and `rerank_keep`/the reranker fields stay in
the contract as recorded-but-unused parameters. The dossier's expectation that
the reranker choice must be settled by measurement rather than architecture is
upheld — in the negative direction.

**Scope of that negative.** It is a result about *this* reranker, at *this* size,
on *this* 34-pair ground truth, with *this* instruction string. It is **not**
evidence that Qwen3-Reranker-4B/8B or MedCPT-Cross-Encoder would fail; those were
not run. The 4B and 8B siblings' metadata **were** verified this session
(`22e683669bc0f0bd69640a1354a6d0aebcfeede5`, 4,021,784,576 params;
`77d193c791ed757ca307ee72715aa132723da912`, 8,188,548,096 params; both
Apache-2.0, both `Qwen3ForCausalLM`), closing the dossier's "not metadata-verified"
gap, but neither was evaluated.

### 3.5 Gate verdict

| Condition | Measured | Mark | Verdict |
|---|---|---|---|
| G1 recall delta | 5 of 6 lexically-missed pairs recovered = **0.833** | ≥ 0.30 | **PASS** |
| G2 no regression | union 0.971 vs lexical 0.824 | ≥ 1.0× | **PASS** |
| G3 precision cost | 0.275 vs 0.329 = 0.835× | ≥ 0.50× | **PASS** |
| G4 negative stability | **0** of 11 negatives became inconclusive | ≤ 3 | **PASS** |

**Decision: SHIP the dense embedding channel. DO NOT SHIP the reranker.**

Shipping here means: the channel is implemented, contract-parameterised, tested,
and available behind `lantern literature check --semantic` and a study contract
that declares scope v4. It is **default-off** (`--no-semantic` is the default and
the shipped v1 contract remains lexical-only), because it requires an optional GPU
dependency chain and a built index that a fresh clone does not have; a channel
that silently no-ops is worse than one you have to ask for.

## 4. What was measured on the hardware

Every figure below is a measurement on this workstation, not an estimate. The
dossier's VRAM arithmetic was explicitly flagged `UNVERIFIED` (params × 2 bytes,
excluding activations, CUDA context and WSL2 overhead); these numbers replace it.

| Fact | Measured |
|---|---|
| Torch wheel | `torch==2.13.0+cu130`, CUDA runtime 13.0, **no nvcc needed** |
| Device | RTX 5090, compute capability **(12, 0)** = sm_120, 31.84 GiB |
| sm_120 support | present in `torch.cuda.get_arch_list()`: `sm_75, sm_80, sm_86, sm_90, sm_100, sm_120`; a BF16 matmul was executed to confirm, not inferred |
| Stack | `sentence-transformers==5.7.0`, `transformers==5.15.0`, `triton==3.7.1` |
| Corpus embedded | **3,277 / 3,277 chunks, 0 skipped** (one chunk per source: title + abstract) |
| Embedding wall clock | **123.41 s** = **26.55 chunks/s**, batch size 16, `max_seq_length` 2048 |
| Embedding peak VRAM | **21.94 GiB allocated / 24.50 GiB reserved** (dossier arithmetic said 14.09 GiB weights-only — the ~7.8 GiB difference is activations, context and fragmentation) |
| Index | 4096-dim, BF16 compute, fp32 storage, normalized, `embeddings.parquet` |
| Query latency (dense, 3,277-vector brute-force scan incl. query embedding) | **0.23–0.90 s** per gene, 17 genes in 7.24 s total |
| Lexical baseline, same 17 genes | 3.64 s |
| Reranker load + score, isolated | **1.505 GiB allocated / 1.545 GiB reserved**, 2.29 s load, 0.505 s for 8 pairs |
| Reranker peak in the gate run | 18.47 GiB — **process-wide with an embedder resident**, NOT the reranker's footprint; the isolated 1.505 GiB above is the reranker's own |

The dense scan is **well under the ADR-0015 revisit threshold** (> ~1M chunks or
> 1 s p95): 3,277 chunks, sub-second, no `vss` extension, no vector index.

Model conventions were **read from the pinned snapshot, not assumed**, and are
re-verified at every index build (`verify_model_conventions` raises on
disagreement): query prompt `"Instruct: …\nQuery:"`, **document prompt empty**,
`pooling_mode_lasttoken: true`, `word_embedding_dimension: 4096`, a `Normalize`
module present, `similarity_fn_name: cosine`. The query/document asymmetry is the
single detail most likely to silently degrade retrieval, so it is asserted rather
than trusted.

## 5. Effect on the 15 discovery candidates

Both arms ran **back to back in one session**, against the same snapshot and the
same live Europe PMC index, from contracts whose lexical halves are byte-identical
(asserted by a test). The only difference between them is the dense arm.

- **Arm A** (`2026-08-18-literature-check-001`, scope v3, lexical):
  `KNOWN-BASELINE` ×4, `NOVELTY-CHECKED-NEGATIVE` ×11 — **exactly reproducing
  study [0007](0007-literature-check-001.md)**.
- **Arm B** (`2026-08-18-literature-check-002`, scope v4, lexical + dense):
  `KNOWN-BASELINE` ×4, `NOVELTY-CHECKED-NEGATIVE` ×10, `KNOWN-LITERATURE` ×1.

### 5.1 Ten of the eleven negatives did not move — and that matters

| Candidate | Arm A | Arm B | Dense hits admitted |
|---|---|---|---|
| RNPC3, WDR74, TRNAU1AP, HSD17B10, CDAN1, ESPL1, PRPF39, EARS2, RPS23, MRPL33 | NOVELTY-CHECKED-NEGATIVE | **unchanged** | **0** |
| PDS5A | NOVELTY-CHECKED-NEGATIVE | **KNOWN-LITERATURE** | 1 |

**RNPC3 and TRNAU1AP specifically did not change**, and the dense arm returned
**zero** admitted records for each. A second, independent recall instrument —
one that does not depend on the frozen phrase list at all, and which we have just
shown recovers literature the lexical arm misses — searched the same 3,277-record
corpus and also found nothing. That **strengthens** those recorded negatives. It
does not convert them into novelty claims: the absence sentence still applies
verbatim, and the scope is still a scope.

The four `KNOWN-BASELINE` outcomes were unaffected, as designed: the frozen
dossier baseline is evaluated first and is dispositive, and the dense arm can only
add citations to it (it added 4 semantic-only cards to WRN, 3 to RPL22L1, 2 to
DHX9, 0 to PELO).

### 5.2 The one change, reported with its weakness in the same breath

**PDS5A → `KNOWN-LITERATURE`**, on a single dense-retrieved record:

- `MED:34070827` — *"PDS5A and PDS5B in Cohesin Function and Human Disease"*,
  International Journal of Molecular Sciences, 2021-05-30,
  DOI `10.3390/ijms22115868`.
- Cosine similarity **0.602**; mechanical tier **`review_commentary`**;
  `may_satisfy_evidence_layer: false`.
- Bound quote (verbatim, from the stored abstract): *"Vertebrates have two
  paralogs of PDS5, PDS5A and PDS5B, which have redundant and unique roles in
  regulating cohesin functions."*

**Do not over-read this.** The quoted span says nothing about microsatellite
instability, and nothing about PDS5A being a dependency in anything. What actually
happened is narrower and should be stated narrowly: a review naming PDS5A sits
inside the MSI × dependency corpus snapshot (it entered at ingest because Europe
PMC's **full-text** index matched the CORE query), the dense arm found it, and it
survived the admission rule because it names the symbol. It is a **co-mention**,
and the weakest kind.

The system says so itself rather than leaving it to a reader. The outcome note
records that the supporting record *"did NOT satisfy the frozen lexical phrase
condition: their MSI/dependency context was NOT lexically verified in the quoted
span, and a topical similarity score is not a statement about the paper's
subject"*, and the result carries `semantic_only_basis: true` with the explicit
instruction to treat it as the weakest form of `KNOWN-LITERATURE` and as a
priority case for the M-L5 review stage — which is the component that can actually
judge whether the paper says anything about this candidate.

**This is the honest cost of the channel**, and it is the reason the outcome note
was rewritten during this milestone: an earlier draft inherited the lexical
wording ("mentioning this symbol in the frozen MSI/dependency context"), which
would have been **false** for a dense hit. A note that claims a property the
retrieval did not test is exactly the silent upgrade M-L6 was required not to
perform.

## 6. How the channel is bounded

- **It only adds.** Dense hits union with lexical hits. Nothing is removed,
  replaced or reordered, and the frozen baseline stays dispositive.
- **The same quote test.** A dense hit becomes a card only if a verbatim span
  naming the symbol can be extracted from the stored text — the identical rule a
  lexical hit passes. Similarity never earns a card by itself.
- **The admission rule is a stated bound, not a hidden filter.** A record is
  admitted only when it is in the frozen top-k (50), clears the frozen similarity
  threshold (0.50), **and** names the symbol or a declared alias, word-bounded, in
  the stored title or abstract. The dense arm widens the *context* requirement,
  **not the symbol requirement**: a paper that discusses the biology without ever
  naming the gene is invisible to both channels. Admitting such records could not
  produce a quote-bound claim under the M-L4 evidence rules — it could only
  manufacture inconclusive outcomes.
- **The scope is written down or the record will not validate.** An enabled
  channel must record its rung name (which names the *model*, not bare
  "semantic"), pinned revision, dimension, corpus size, top-k, threshold and
  admission rule; `NoveltySearchRecord` raises otherwise. A disabled channel may
  carry none of them. Both directions are unit-tested.
- **An index may only be queried by the model that built it.** Model id, revision
  and dim live in the Parquet metadata; a cross-model query raises rather than
  joining incomparable vectors, and writing a second model's vectors into an
  existing index raises too.
- **Default off.** `semantic_channel: disabled` remains the default everywhere,
  and the shipped v1 contract is unchanged and still lexical-only.

## 7. Limitations

1. **The ground truth is small (34 pairs), partly self-referential and
   gene-imbalanced** (§2.2). Every number in §3 inherits all three weaknesses.
   The union's 0.971 is recall over a curated set, never over the literature.
2. **Titles and abstracts only.** The 1,812 stored OA full texts are **not**
   embedded. This is deliberate parity with the lexical arm (which searches
   `TITLE_ABS`), but it means the channel cannot find a paper whose relevance
   lives only in its body text. Full-text embedding is future work.
3. **The dense index is snapshot-bound.** It holds vectors for exactly the 3,277
   records of release `2026-08-17-2` and cannot contain a paper published after
   it. This is the dossier's dense-only novelty trap, and it is why the **live**
   lexical arm is not optional.
4. **top-k saturated for WRN.** The dense arm admitted exactly 50 records for WRN
   — the frozen ceiling — so its WRN retrieval set is truncated. It still reached
   13/13 ground-truth pairs, but a more published symbol could hide pairs below
   the cut. `top_k` is a frozen scope parameter, and raising it is a new scope.
5. **The similarity threshold was frozen at 0.50 before any similarity on this
   corpus was observed.** Admitted similarities ranged 0.54–0.85, so the
   threshold did essentially no work at this operating point; whether a
   better-calibrated value exists is untested, and tuning it after seeing these
   numbers would void the gate.
6. **Alias coverage is unchanged and still hand-curated.** The dense channel does
   **not** close that gap — its admission rule needs a declared name to appear.
7. **The reranker verdict is narrow** (§3.4): one model, one size, one
   instruction, 34 pairs.
8. **No stance, no evidence layers.** Nothing here judged whether any retrieved
   record supports or contradicts a candidate; no Discovery card's
   `evidence_layer_count` changed; the checked discovery run is unmodified.
9. **A single measurement, not a distribution.** Wall-clock, VRAM and latency are
   one run each on one machine under WSL2. No variance is reported because none
   was measured.
10. **`UNVERIFIED`:** whether the biomedical-specialist second arm (MedCPT) would
    add recall on top of this — it was not built or run, so the dossier's dual-arm
    question remains open. Also `UNVERIFIED`: the ONNX/CPU and 0.6B rungs of the
    degradation ladder, none of which were exercised.

## 8. Reproducibility

- Frozen gate: `src/lantern/literature/recall_gate.py`, version
  `ml6-recall-gate-v1`, sha256
  `7f15110a8131a2cb8d8e811d6fd2aa0bb5a72ff9f91f95e9225a8ed2387fe5ba`.
- Frozen contract: `studies/literature-novelty-v2-semantic.yaml` (scope
  `v4-lexical-plus-semantic-qwen3-8b`); its lexical half is byte-identical to
  `studies/literature-novelty-v1.yaml`.
- Pinned models (repo revision SHAs, never tags):
  - embedder **`Qwen/Qwen3-Embedding-8B` @
    `1d8ad4ca9b3dd8059ad90a75d4983776a23d44af`**, 4096-dim, last-token pooling,
    normalized, Apache-2.0, 7,567,295,488 params;
  - reranker (measured, **not pinned for use**) `Qwen/Qwen3-Reranker-0.6B` @
    `e61197ed45024b0ed8a2d74b80b4d909f1255473`.
- Commands:
  ```bash
  uv sync --extra gpu
  .venv/bin/python scripts/ml6_embed_corpus.py --corpus-release 2026-08-17-2
  .venv/bin/python scripts/ml6_recall_gate.py
  .venv/bin/python scripts/ml6_recheck.py
  .venv/bin/python scripts/ml6_reranker_diagnostic.py
  ```
- Artifacts (gitignored local history): `data/results/ml6_recall_gate.json`,
  `ml6_recheck.json`, `ml6_reranker_diagnostic.json`;
  `data/processed/literature/2026-08-17-2/embeddings.parquet` +
  `embedding_build_report.json`; runs `2026-08-18-literature-check-001` and
  `-002` with immutable configs, `results/novelty.json`, `report.md` and
  provenance chains; the `novelty_search_log` table in `data/lantern.duckdb`.
- **The core install stays torch-free.** `torch` and `sentence-transformers` are
  an optional extra (`[project.optional-dependencies] gpu`). The full offline test
  suite, `ruff check`, `ruff format --check` and `mypy --strict src/lantern` all
  pass with the extra **absent**; the GPU-dependent test skips itself and says why.

## Safety boundary

This record evaluates a retrieval instrument. It contains no biological,
clinical, efficacy, dosing or safety result, and it does not evaluate any
treatment. Retrieval outcomes are bibliographic facts about what has been
published and was returned by a search — never facts about biology. The one
outcome that changed (PDS5A) is a statement about a 2021 review article's presence
in a corpus, not a statement about PDS5A, cohesin, or any cancer. Nothing here
supports any statement about treatment for any person.
