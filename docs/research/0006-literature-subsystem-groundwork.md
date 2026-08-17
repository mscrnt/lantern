# Groundwork 0006 — Literature subsystem: models, corpus, architecture

- **Document type:** planning dossier (groundwork), **not** an evidence report
- **Status:** proposed; nothing here has been executed by LANTERN
- **Date:** 2026-08-17
- **North Star fit:** MSI-high cancer — `CLAUDE.md` and [ADR-0010](../adr/0010-north-star-target-selection.md)
- **Governs:** `CLAUDE.md` § Literature Agent, § Local Models, § AI / LLM Role
- **Predecessor:** [Groundwork 0003](0003-discovery-mode-groundwork.md) — this dossier builds the subsystem 0003 §6 items 4–5 called for

Every factual claim below is attributed to the verified research findings gathered for this dossier (three tracks: embedding/retrieval models, corpus APIs, subsystem architecture). `UNVERIFIED` marks are carried through verbatim. Every count, byte size, latency and HTTP status quoted was measured by that research pass against public APIs, package indexes and this workstation on **2026-08-17** — **not** by a LANTERN pipeline run. No model weights were downloaded, no package was installed into LANTERN's venv, and no repository file was written by that pass. This is a plan; it contains no LANTERN-computed scientific result and supports no statement about clinical efficacy, dosing, safety, or treatment.

---

## 1. Purpose, and what this subsystem is for

### 1.1 The job

Discovery Mode currently emits candidates flagged **`UNCHECKED-NOVEL`**: the scan found them, and nothing has looked to see whether the literature already knows them. `CLAUDE.md` requires that "novelty must be checked against existing literature" and that LLMs are *not* authoritative for novelty claims. This subsystem exists to retire that flag honestly — replacing it with an outcome that records **what was searched, in what scope, by which instrument** (§4.2).

It also delivers the Literature Agent field set (title, authors, journal, date, DOI, PMID, abstract, relevant claims, experimental system, cancer type, genes, drugs, source URL) as *structured records with custody*, and the 0003 §5.7 seed card set including its four first-class negative-evidence entries.

### 1.2 Hybrid compute plan

**The design is local-first on the RTX 5090.** Retrieval — embedding *and* reranking — runs on the workstation. Exactly one component is deliberately remote: batch generative extraction/classification, which is pushed off the box specifically to keep the 5090 clear for embedding batches. Everything else on Overlord is **optional**.

| Tier | Where | What | Load-bearing? |
|---|---|---|---|
| **Retrieval (primary)** | **Local RTX 5090** (31.84 GiB, driver 591.86, no nvcc) | Corpus embedding with **Qwen3-Embedding-8B**; reranking with the **Qwen3-Reranker** family (§2.1) | **Yes** |
| **Generative extraction / classification** | **Overlord `<lan-host>:8556`** — vLLM v0.19.0-cu130, OpenAI-compatible, `Qwen/Qwen3.5-35B-A3B-GPTQ-Int4`, 32k ctx | The review stage (§4.2 N3), tier-rationale extraction, entity-normalization proposals | Yes, for M-L5 onward (the whole M-L1→M-L4 sequence needs no LLM at all) |
| **Optional GPU fallback / comparator** | **Overlord `:8557`** TEI `Qwen/Qwen3-Embedding-0.6B` fp16; **`:8558`** TEI `BAAI/bge-reranker-v2-m3` fp16 | GPU-backed degradation path above local CPU; A/B comparator for the reranker choice (§2.1) | **No — nothing depends on them** |
| **Local CPU-only** | Workstation, no GPU | Last-rung fallback (§4.4) | No |

Overlord's inventory was **verified live 2026-08-17** by the session that commissioned this dossier (SSH to the Unraid box plus endpoint probes — an infrastructure check, not one of the three literature tracks, and therefore not a citation in §6). Operational notes for a client: TEI routes are `/embed`, `/rerank`, `/v1/embeddings`, `/info` — **not** `/v1/models`. Host GPUs are an RTX 6000 Ada 48 GB (~39 GB already used) plus an RTX 3060 12 GB, so **the 8B embedder could not run there even if we wanted it to** — the heavy tier is local by necessity as well as by preference.

Every one of these endpoints is **an instrument like any other**, and each gets the same three guardrails every LANTERN instrument gets:

1. **Fixture-gate before trust.** No generative output is persisted until a tiny offline fixture suite passes: verbatim-quote validation (§4.1), stance classification against a hand-labelled slice of the 0003 seed card set, and a refusal case. This is the same pattern 0003 §2.4 applied to the `inmoose` pin — *the pin is not accepted until the fixture test passes.*
2. **Per-output provenance.** Every generative output carries `model_id`, `model_provider`, `model_revision`, endpoint, `prompt_template_sha256`, `temperature`, `seed`, `run_id`. A changed prompt is a **visibly different analysis**, not silent drift.
3. **Env-var configured and degradable.** Every endpoint URL and any credential lives in `.env` (never in study YAML — `CLAUDE.md` § Configuration). When an endpoint is unreachable the pipeline **does not stall and does not guess**: it falls to the next tier down, and if none is available the review stage is skipped, `review_method` records the skip, and the affected candidates exit as `NOVELTY-CHECK-FAILED` or stay lexical-only. Degradation is written onto every card, never silent (§4.4).

The whole M-L1→M-L4 sequence (§4.5) runs with **zero LLM in the loop**. That ordering is deliberate: get citation custody and search-scope recording right *before* introducing the component that can fabricate.

---

## 2. Model selection — embedding and reranking

*Input to a future ADR on LLM/model strategy (§5). Nothing here is adopted until that ADR exists.*

### 2.1 Recommendation

| Role | Model | License | Key facts (verified from HF API + repo configs) |
|---|---|---|---|
| **Primary embedder — LOCAL 5090** | `Qwen/Qwen3-Embedding-8B` | Apache-2.0 | 7,567,295,488 params; **4096-dim**; 40,960 max_pos; last-token pooling; instruction-aware; ~15 GB BF16 |
| **Reranker — LOCAL 5090** | `Qwen/Qwen3-Reranker` family; `0.6B` @ `e61197ed45024b0ed8a2d74b80b4d909f1255473` verified this session | Apache-2.0 | 0.6B: 595,776,512 params, Qwen3ForCausalLM, 40,960 max_pos (card says 32K). **4B/8B siblings to be metadata-verified at implementation before pinning** |
| **Second recall arm** | `ncbi/MedCPT-Query-Encoder` + `-Article-Encoder` | **US public domain** (NLM) | 109,482,240 params each; 768-dim; **512** tokens; CLS; trained on 255M PubMed query–article pairs |
| **Reranker cross-check** | `ncbi/MedCPT-Cross-Encoder` | public domain | BertForSequenceClassification, 512 tokens, single logit per (query, article) |
| *Optional* light embedder | `Qwen/Qwen3-Embedding-0.6B` @ `97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3` — local, or via Overlord `:8557` | Apache-2.0 | 595,776,512 params; 1024-dim with **MRL 32–1024**; **32,768** ctx; last-token pooling; 1.11 GiB BF16 |
| *Optional* remote reranker comparator | `BAAI/bge-reranker-v2-m3` fp16 via Overlord `:8558` | Apache-2.0 | 567,755,777 params; XLMRobertaForSequenceClassification; 8194 max_pos — the architecture family TEI actually supports |
| **Serving** | `sentence-transformers==5.7.0` default and only *required* path; `vllm==0.27.1` behind an optional feature flag; Overlord endpoints consumed as an optional **client** | — | ST is a pure-Python wheel; identical code path CPU and GPU |

**Why 8B and not 0.6B as primary.** The corpus is small — CORE is **2,166 records**, and ≤ ~15k documents once the linked DRUG layer and chunking are counted (§3.3). At that scale a stronger model costs **minutes of one-time GPU work per corpus release**, not an ongoing budget. 8B is the strongest **Apache-2.0** model in the verified MTEB table (§2.2b): NFCorpus 41.45 / SciFact 78.46 / **TRECCOVID 94.99** / SCIDOCS 32.74 — the only rows above it belong to `cc-by-nc` NV-Embed-v2, excluded on licensing. At ~15 GB BF16 it fits the 32 GB card with reranker headroom (§2.4). Its 4096-dim vectors cost ~4× the storage of 1024-dim, which is **trivial at this corpus scale** and still sub-second under DuckDB brute force (§4.3).

**The reranker is local too.** Same card, same batch job, no network dependency in the retrieval path: 15 GB (embedder) + up to ~8 GB (reranker) fits 32 GB with headroom (§2.4). Size within the Qwen3-Reranker family is chosen at implementation — **only the 0.6B was metadata-verified this session; the 4B and 8B siblings must be metadata-verified before either is pinned.**

**Reranker choice is settled by A/B, not by architecture.** No biomedical reranking benchmark exists for any candidate (§2.7), so run the local Qwen3-Reranker against the optional remote `bge-reranker-v2-m3` (Overlord `:8558`) on the seeded WRN fixture set (§4.5 M-L3), **pin the winner and record both results** in the ADR. The comparator is a convenience, not a dependency: if Overlord is unavailable the A/B is simply deferred and the local reranker is pinned on its own measurement. (MedCPT-Cross-Encoder remains available as a domain second opinion.)

**The 0.6B is not discarded** — it is the cheap interactive/fallback embedder, runnable locally or through Overlord `:8557`. Its index is a **separate index**, never mixed with the 8B's (§4.3).

The embedder's instruction string is a **config parameter recorded in provenance**, never hardcoded. Verified from the 0.6B's `config_sentence_transformers.json`: query prefix `"Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:"`, **empty** document prefix, cosine similarity.

`ibm-granite/granite-embedding-english-r2` (149M, 8192 ctx, Apache-2.0) remains the honest small-model runner-up and the right choice if CPU-only throughput ever dominates.

### 2.2 The decisive verified findings

**(a) The biomedical-specialist lineage is stale.** MedCPT (2023), SPECTER2 (2023), SapBERT (last modified 2023-06-14), MedEmbed and BMRetriever (2024). No biomedical-specialized *retrieval* embedder created after 2024 surfaced in any HF search performed (`search=MedCPT`, `search=specter`, `search=biomedical embedding`, `filter=medical`, `filter=biology`, plus trending lists); the newest biomedical item found was `SINAI/ALIA-MrBERT-es-biomedical-embeddings` (2026-04-23, Spanish, 321 downloads). Integration costs compound it: SPECTER2 needs AdapterHub `adapters`, whose 1.3.0 release declares `transformers~=4.57.6` — adopting it hard-pins the environment off transformers 5.x; BioLORD-2023 carries `ihtsdo-and-nlm-licences` (SNOMED-derived), not a permissive license.

**(b) The specialists are unmeasured on MTEB — and the one that is measured loses.** **No MedCPT, SPECTER2, SapBERT, BMRetriever, BioLORD or MedEmbed-large row exists in MTEB at all.** MedEmbed-small is the only biomedical specialist present, and Qwen3-Embedding-0.6B beats it on NFCorpus and TRECCOVID.

Scores were read from the **official `embeddings-benchmark/results` GitHub repo** (672 model directories, pushed 2026-08-16), per-task JSON **at pinned revisions** — MTEB-run scores, not card self-reports. The live leaderboard Space is Docker/JS-rendered and returned no rows; the `mteb/results` datasets-server returned *"The dataset index is corrupted and being rebuilt"* then *"the dataset index is loading"* across three retries over ~30 minutes. `main_score` ×100 (NDCG@10):

| Model | NFCorpus | SciFact | TRECCOVID | SCIDOCS | CUREv1 | mteb_ver |
|---|---|---|---|---|---|---|
| NV-Embed-v2 (cc-by-nc, excluded) | **44.96** | **80.11** | 88.85 | – | 65.07 | 1.20.0 |
| Qwen3-Embedding-8B | 41.45 | 78.46 | **94.99** | **32.74** | 62.36 | 1.38.9 |
| Qwen3-Embedding-4B | 41.10 | 78.33 | 92.92 | 31.44 | – | 1.38.9 |
| granite-embedding-english-r2 | 37.49 | 75.80 | 70.56 | 24.95 | 45.90 | 1.36.8 |
| **Qwen3-Embedding-0.6B** | **36.71** | 69.72 | **90.52** | 24.41 | – | 1.38.9 |
| MedEmbed-small-v0.1 | 34.62 | 70.69 | 77.70 | – | 47.82 | 1.20.0 |
| bge-m3 | 31.41 | 64.37 | 54.72 | 16.31 | 54.52 | 1.36.32 |
| pubmedbert-base-embeddings-**8M** (static) | 27.43 | 60.25 | 39.84 | – | – | 1.36.32 |

TRECCOVID is the task closest to LANTERN's "find all literature on topic X" recall problem, and **Qwen3-Embedding-8B tops it at 94.99** while also leading its family on NFCorpus, SciFact and SCIDOCS — the decisive reason it takes the primary slot now that corpus size makes its cost negligible. Within the sub-1B tier the same reasoning still favours the 0.6B over granite (granite's NFCorpus +0.78 and SciFact +6.08 do not pay for losing TRECCOVID by 19.96). RTEB was also inspected: its healthcare datasets are **clinical/consumer-health**, *not* scientific-abstract retrieval, so RTEB healthcare is not a proxy for LANTERN's task.

**(c) TEI is rejected *as a LANTERN-local serving path*** — three verified reasons: (i) HTTP 404 on PyPI — Docker or `cargo install` only; (ii) the RTX 50-series image is `ghcr.io/huggingface/text-embeddings-inference:120-1.9`, marked **(experimental)**; (iii) reranker support, verbatim from its README: *"Text Embeddings Inference currently supports CamemBERT, and XLM-RoBERTa Sequence Classification models with absolute positions."* — which excludes **both** Qwen3-Reranker (Qwen3) and MedCPT-Cross-Encoder (BERT).

**Scope of that rejection.** It applies to LANTERN standing up its own TEI on the workstation's Blackwell card — which the local-first design has no reason to do, since the local path is sentence-transformers. **Consuming the TEI instances already running on Overlord as an optional HTTP client is fine** (`:8557` embeddings, `:8558` reranking): different GPU generation, someone else's operational surface, and the reranker constraint is *satisfied* there rather than violated — `bge-reranker-v2-m3` is XLM-RoBERTa, exactly the family the README names, which is why the optional remote comparator is bge and not Qwen3.

**(d) `google/embeddinggemma-300m` is gated (`gated: manual`).** Both its `config.json` and `README.md` returned *"Access to model … is restricted. You must have access to it and be authenticated"*. For a local-first reproducible pipeline that is real friction: credentialed fetch, and no guarantee a future re-run can re-download.

**(e) The wheels align with the driver.** PyPI `torch` 2.13.0's Linux `requires_dist` pins `cuda-toolkit[...]==13.0.3`, `nvidia-cudnn-cu13==9.20.0.48`, `nvidia-cusparselt-cu13==0.8.1`, `nvidia-nccl-cu13==2.29.7`; a dry-run additionally pulled `nvidia-cublas==13.1.1.3`, `nvidia-cuda-runtime==13.0.96`, `triton==3.7.1`. The default PyPI torch is a **CUDA 13 build shipping its own runtime — nvcc is not needed**, matching the 591.86 / CUDA 13.1 driver level. Conversely `flash-attn` 2.8.3.post1 has **zero wheels, sdist only**, and would require nvcc: **unavailable in this environment.** Resolution results (`uv pip install --dry-run`, throwaway venv, deleted): ST → torch 2.13.0 + transformers 5.15.0, clean; vllm → clean; **both ONNX paths downgrade the environment to `transformers==4.57.6`** — so the ONNX path lives in a **separate venv**. CPU fallback `torch==2.13.0+cpu` resolves in 10 packages.

**(f) vLLM caveat.** `gpu_memory_utilization` defaults to **0.92** (`vllm/config/cache.py`) and vLLM *pre-allocates* that fraction — two concurrent vLLM engines on one 5090 will not coexist without explicit tuning. Hence "one engine at a time".

### 2.3 Mandatory design constraint — the dense-only novelty trap

NCBI hosts precomputed MedCPT article embeddings (`ftp.ncbi.nlm.nih.gov/pub/lu/MedCPT/pubmed_embeddings/`): 115 files, **~152.7 GB**, 38 chunks. Per its README, "chunk 0 contains PMIDs from 0 - 999,999", so the highest PMID covered is **~37,999,999**. The 0003 novelty baseline cites PMIDs **41656870** (Fowler 2026), **42484294** (Ma 2026), **41005533** (Osborne-Frazier 2026). **The precomputed index provably cannot contain them.**

Therefore: **novelty checking must union a live Europe PMC lexical/boolean arm with any dense arm.** A dense-only check would silently return "no prior art" for exactly the 2024–2026 papers 0003 §5.6 warns must not be re-"discovered" — the highest-consequence failure mode in this subsystem. Record **which arm surfaced each card and its rank in each arm**, so a false novelty claim can be traced to a missed-recall arm.

### 2.4 VRAM arithmetic (BF16 = 2 bytes/param, weights only; card total 31.84 GiB)

| Configuration | Weights | % of card |
|---|---|---|
| **Adopted:** Qwen3-Embedding-8B (14.09) + Qwen3-Reranker-0.6B (1.11) | **15.20 GiB** | 48 % |
| **Adopted, upper bound:** Qwen3-Embedding-8B (14.09) + Qwen3-Reranker-4B (7.49) | **21.58 GiB** | 68 % |
| + MedCPT ×2 encoders (0.20 each) + MedCPT-Cross-Encoder (~0.20) | +0.60 GiB | +2 % |
| Light/fallback only: Qwen3-Embedding-0.6B (1.11) + Qwen3-Reranker-0.6B (1.11) | 2.22 GiB | 7 % |

The adopted stack — **~15 GB embedder plus up to ~8 GB reranker — fits the 32 GB card with headroom**, and stays within budget even with the MedCPT trio resident alongside. Note the constraint that follows: at the 68 % configuration there is no room for vLLM's 0.92 pre-allocation, so the local path is sentence-transformers and vLLM stays a one-engine-at-a-time optional accelerator (§2.2f). Vector storage: **4096-dim fp32 = 16,384 B/vector** (8B) vs 1024-dim fp32 = 4,096 B (0.6B); fp16 halves both. At ~15k documents the 8B index is well under 1 GB, held in the 94 GB host RAM, not VRAM.

### 2.5 Licenses

The recommended set is **Apache-2.0 + US public domain throughout** — clean for a platform that must publish provenance. Explicitly avoided: `cc-by-nc-4.0` (jina-embeddings-v3/v5-omni-small, NV-Embed-v2, Linq-Embed-Mistral, S-PubMedBert-MS-MARCO); gated `gemma` (embeddinggemma-300m); `openmdw-1.1` and `nvidia-open-model-license` (Nemotron family); `ihtsdo-and-nlm-licences` (BioLORD-2023). MedCPT's card carries an NCBI disclaimer that its output *"is not intended for direct diagnostic use or medical decision-making"* — consistent with LANTERN's safety boundary and worth surfacing verbatim on cards it retrieves.

### 2.6 Pins and the index-invalidation rule

Apply the Data Release Policy's **pinned-anchor** track to models: pin **repo revision SHAs**, not tags, recorded in `provenance.json` alongside role, pooling mode, instruction string, dtype and batch size.

| Repo | sha (fetched 2026-08-17) |
|---|---|
| Qwen/Qwen3-Embedding-8B (primary) | **not fetched — obtain and pin at implementation** |
| Qwen/Qwen3-Embedding-0.6B | `97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3` |
| Qwen/Qwen3-Reranker-0.6B | `e61197ed45024b0ed8a2d74b80b4d909f1255473` |
| Qwen/Qwen3-Reranker-4B | `22e683669bc0f0bd69640a1354a6d0aebcfeede5` |
| ncbi/MedCPT-Query-Encoder | `d83a36cc6b8e3a5c5e9d9d6ba156808c1643dcbc` |
| ncbi/MedCPT-Article-Encoder | `d05a736da4bb84ee4057b7f7999485be6ed85465` |
| ncbi/MedCPT-Cross-Encoder | `71caf65d4927987813984f54c284405a13fcca49` |
| ibm-granite/granite-embedding-english-r2 | `47ea694b257b703fee9253d75c2b1f2985180498` |
| NeuML/pubmedbert-base-embeddings-8M | `b6a0de4964b05d69fea61532cd6ae1241a3ee9fd` |

Package pins: `sentence-transformers==5.7.0`, `torch==2.13.0`, `transformers==5.15.0`, `vllm==0.27.1` (optional extra), `model2vec==0.9.0`; ONNX path isolated at `onnxruntime-gpu==1.28.0` + `transformers==4.57.6`. `Qwen3-Embedding-0.6B` was last modified 2026-04-20 — **re-check the sha at pin time**, and treat any embedding-model change as an **index-invalidating event requiring full re-embedding**: vectors from two revisions are not comparable.

Two sha rows are deliberately absent: **Qwen3-Embedding-8B** (the primary — its repo metadata was verified from the HF API, but no revision sha was captured this session) and the **Qwen3-Reranker-4B/8B** siblings beyond the 4B sha listed. Both must be fetched, verified and pinned at implementation time; neither may be adopted on the strength of this dossier alone.

**Schema hook:** retrieval must never touch the `evidence_tier` enum. Tier is asserted from the record's own source (registry vs preprint vs peer-reviewed), **never inferred from similarity or reranker score**. Store per card: embedding model id + sha, instruction string, pooling mode, retrieval arm(s), rank in each arm, reranker score.

### 2.7 `UNVERIFIED` in this track

Throughput and latency are **entirely unmeasured** — no weights were downloaded, so no tokens/sec, docs/sec or wall-clock figure exists for any model on this GPU. VRAM figures are **arithmetic, not measurement** (params × 2 bytes; excludes activations, KV cache, CUDA context, fragmentation, WSL2 overhead). MTEB rows are not perfectly comparable (mteb_version 1.12.75 → 2.14.3; `trained_on` contamination flags unchecked; missing cells mean "no result file at that revision", not zero). No biomedical **reranking** benchmark exists for any of the eleven rerankers surveyed — the reranker choice rests on license, architecture, serving support and family-consistency only. Full register in the Appendix.

---

## 3. Corpus strategy — Europe PMC primary, PubMed secondary

*Input to a future ADR on corpus storage and acquisition (§5).*

### 3.1 Why Europe PMC leads, measured

Europe PMC indexes **full text**; PubMed indexes the citation record. Measured contrast on the same MSI × dependency concept: **Europe PMC 2,166 vs PubMed 86**. Landscape: `"microsatellite instability"` → Europe PMC **52,465** vs PubMed 15,282 (MeSH-only 6,088).

Search mechanics, all measured (API version string `6.9` in every response): `pageSize` 1–1000 (1001 → `"Invalid page size provided"`); **`cursorMark` is the only pagination** — `page=1`, `page=2` and `pageNumber=2` returned *identical* ID lists; the full 2,166-record CORE walk took **4 requests / 18.0 s / 2,166 unique**; `sort=P_PDATE_D desc` works alongside cursorMark; `POST /searchPOST` accepts long boolean queries (409 chars → HTTP 200) while `POST /search` returns 405; **`synonym` defaults to `false`** and flipping it changed a hitCount 744 → 745, so it must be pinned explicitly in provenance.

### 3.2 The four pre-registered query families

Each stored with its exact query string, `synonym=false`, API version `6.9`, hitCount and fetch timestamp.

| # | Family | Measured hits (2026-08-17) | Disposition |
|---|---|---|---|
| 1 | **CORE** — (MSI terms) ∧ (dependency terms) | **2,166** — MED 2,084 · PMC 57 · PPR 23 · **PAT 2** | **Ingest in full.** OA 1,670 · HAS_FT 2,109 · Review **1,128** · ≥2015 2,012 · `cc by` 1,211 · `cc by-nc` 149. Title/abstract-only variant 174 (precision arm). Exclude `SRC:PAT`. |
| 2 | **DRUG** — MSI ∧ (drug sensitivity \| screen \| repurposing \| small-molecule inhibitor \| pharmacological inhibition) | **5,719** | Ingest as a **linked** set, not merged into CORE; restrict to records intersecting the 0003 §5.6 baseline genes. |
| 3 | **TUMOR** — MSI ∧ tumour-genomics terms ∧ (colorectal\|endometrial\|gastric\|uterine) | **14,112** | **Too loose to ingest as written.** Tighten before any ingestion. Flagged, not a corpus. |
| 4 | **NOVELTY-BASELINE probes** — per candidate gene, title/abstract-restricted | see table below | Not stored as a corpus; run per candidate at scan time. |

Adjacent measurement: DepMap/Achilles/DRIVE ∧ MSI/MMR = 550. **Do not ingest the 52,465-record MSI landscape** — it is ~27 % reviews and adds no dependency evidence.

Per-gene novelty probes (`gene ∧ MSI-terms ∧ dependency-terms`):

| Gene | full-text hits | title/abs + dependency | title/abs + MSI |
|---|---|---|---|
| WRN | 642 | **113** | 141 |
| ATR | 1,850 | 152 | 205 |
| DHX9 | 87 | **11** | 12 |
| RPL22L1 | 38 | **7** | 12 |
| SMARCAL1 | 68 | 5 | 5 |
| PELO | 20 | **3** | 4 |
| SLC25A28 / TMEM161B / ZNF692 (controls) | 3 / 3 / 4 | **0 / 1 / 1** | 0 / 1 / 2 |

Full-text counts are dominated by symbol collisions; **the title/abstract-restricted count is the separable novelty signal** — known baseline genes sit at 3–113, unknown controls at 0–1.

### 3.3 Payload sizes and storage estimate

`resultType=core` measured over 200 corpus records: **7,743 B/record**. Field completeness (n=200): `pubTypeList` 200, `isOpenAccess` 200, `fullTextUrlList` 200, `authorList` 198, `journalInfo` 196, `doi` 195, `abstractText` 193, `pmid` 191, `pmcid` 174, **`license` 166**, `keywordList` 143, **`meshHeadingList` 119**. Abstract length mean 1,499 chars. Licenses observed: `cc by` 110, `cc by-nc-nd` 40, **null 34**, `cc by-nc` 15, `cc0` 1. `fullTextXML` mean **160,127 B** over 10 OA articles (range 8,572–374,871).

| Component | Estimate (uncompressed) |
|---|---|
| Core metadata JSON, 2,166 × 7,743 B | ≈ **17 MB** |
| OA full-text XML, 678–1,670 × 160 KB | ≈ **0.11–0.27 GB** |
| Annotations (~150 KB per OA article, ~10 KB per abstract-only) | ≈ **0.25 GB** worst case |
| **Total raw** | **≈ 0.3–0.55 GB** (embeddings add roughly the same order again — ESTIMATE) |

This corpus is trivially local-first: **there is no size argument for any cloud or distributed component.** Do **not** mirror the PubMed baseline in v1 — 50.6 GiB (1,334 files) plus 14.2 GiB of updates (258 files) for a corpus that needs 2,166 records.

### 3.4 Licensing — a clean three-way split

- **Abstracts (PubMed/MEDLINE): storable, not redistributable.** PubMed FTP README, verbatim: *"NLM freely provides PubMed data. Please note some abstracts may be protected by copyright."* Attribution string required by NLM T&C: *"Courtesy of the U.S. National Library of Medicine"*; redistributors must maintain the most current data or say clearly that they do not. → Local storage, indexing and embedding for internal research: supported. Redistribution of abstract text: **not blanket-licensed**.
- **OA full text: redistributable only per-article, per its machine-readable license.** PMC defines three groupings verbatim: *"Commercial Use Allowed - CC0, CC BY, CC BY-SA, CC BY-ND licenses; Non-Commercial Use Only - CC BY-NC, CC BY-NC-SA, CC BY-NC-ND licenses; and Other - no machine-readable Creative Commons license, no license, or a custom license"*. Europe PMC: *"The license terms are not identical for all articles in this subset."* **34/200 sampled records had a null license** → default those to "unknown = no redistribution". Author manuscripts (the Chan 2019 case) are covered by PMC's statement that it makes them *"free to read, text mine, and for other uses consistent with the principles of Fair Use"* — text mining contemplated, redistribution not granted.
- **Closed full text: unobtainable, and that is final.** Verified 404s in code, plus both providers' prohibitions. PMC: *"Systematic downloading of batches of articles from the main PMC web site, in any way, is prohibited because of copyright restrictions."* Europe PMC: *"Bulk downloading of articles from the main Europe PMC site, in any way, is prohibited … Do not use any other automated processes for bulk downloading, even if you are only retrieving articles from the Europe PMC open access subset."* → **LANTERN must never route literature acquisition through browser automation or a CF-bypass path** (Playwright, FlareSolverr) against publisher or PMC/Europe PMC pages. Closed-access papers get abstract + metadata tier only, and the absence of full text is recorded as a **data field, not a failure**.

Gate every export on the stored per-article license: CC BY / CC0 redistributable with attribution; CC BY-NC\* internal only; null / Other → no redistribution.

### 3.5 Rate limits, verified

- **Europe PMC:** no numeric limit appears on `/RestfulWebService`, `/developers`, `/AnnotationsApi`, `/OaiService`, or in the Web Service Reference PDF. Staff reply (Developer Forum, 2024-12-11): *"The API is completely free to use."* and *"The API limit is applied per IP address."* The "10 requests per second (or 500 per minute)" figure appears **only in the questioner's message** → `UNVERIFIED`. EMBL-EBI Terms of Use: use to a level that prevents EMBL-EBI serving others *"will result in the user being blocked."* → Run **single-threaded at ≤3 req/s** with jittered exponential backoff and hard concurrency 1. This is a conservative engineering choice, not a documented limit; the whole corpus build is ~300 requests, so parallelism buys nothing.
- **NCBI E-utilities:** *"post no more than three URL requests per second"* without a key, 10/s with one; `tool`/`email` *"must be registered with NCBI"*; large jobs limited to weekends or 21:00–05:00 US Eastern. **Enforcement verified live:** 12 sequential `esearch` calls in 2.72 s (≈4.4/s) produced **four HTTP 429s**; 8 parallel calls produced **seven 429s, one 200**. Result cap measured: `retmax=10000` → 9,999 ids; `retmax=100000` → 9,999. Route the API key through `.env`, never config.
- **Annotations API:** hard cap of **8 article IDs per call**, verbatim *"The articleIds list parameter must contain between 1 and 8 values."* → 2,166 / 8 = **271 calls**.

### 3.6 The three traps

1. **Unknown field names return 0 hits, silently.** `NOTAFIELD:[…] AND "microsatellite instability"` → **0 hits, no error**; `FOO:bar AND …` → 0 hits, no error. A typo'd field name yields an empty corpus that looks like a valid negative. **Every canned query needs a non-zero assertion plus a known-positive control** (WRN must appear in the MSI × dependency corpus).
2. **`isOpenAccess=Y` is not a promise of retrievable full text.** `fullTextXML` returned **404 for Chan 2019 (PMC6580861)** despite `isOpenAccess: "Y"`, `inEPMC: "Y"`, `hasPDF: "Y"`, `hasTextMinedTerms: "Y"` — with `license: null`. The retrievable predicate is `OPEN_ACCESS:y AND IN_EPMC:y` (10/10 sample succeeded). Treat 404 as **the fact "no OA full text"** and write it to a `full_text_status` field with the HTTP code.
3. **The advertised ID mapping file is broken.** `ftp.ebi.ac.uk/pub/databases/pmc/DOI/PMID_PMCID_DOI.csv.gz` is **130 bytes**, Last-Modified 2026-08-01, and decompresses to `ORA-12537: TNS:connection closed` / `SP2-0751: Unable to connect to Oracle. Exiting SQL*Plus`. Any pipeline ingesting it blindly gets a **silently empty ID map**. Checksum and row-count-validate every FTP artifact. (Also prefer `ftp.ebi.ac.uk/pub/databases/pmc/` over `europepmc.org/ftp/`, which returned 502/503 repeatedly.)

Further trap notes: `SRC:PAT` patents leak into the corpus (2 in v1); hit counts drift daily (61,497 records updated site-wide in one day); **reviews are the modal document** (1,128 of 2,166); `PUB_TYPE:"Retracted Publication"` ∧ MSI = 60 and PMC exposes `is_retracted` — retraction status is cheap to capture and belongs on every card.

### 3.7 URGENT — the change feed retires on or after 2026-08-24

The **PMC OA Web Service (`oa.fcgi`)** is the only true "updated-since" feed verified in the stack (`?from=2026-08-15` → `total-count="17552"`, 1,000-record pages with `resumptionToken`, each record carrying `license`, **`retracted="yes|no"`**, an `updated` timestamp and a tgz href). Its retirement notice, verbatim: **"On or after August 24 the legacy PMC Article Datasets files — including the FTP Service files, the PMC OA Web Service API, and the legacy Cloud Service files on AWS — will no longer be available."** That is **seven days after this dossier's measurements**.

**Therefore: do not build incremental sync on it.** Build on:

| Mechanism | Status |
|---|---|
| **Europe PMC `UPDATE_DATE` windows** (primary) | Works and is indexed. MSI ∧ `[2026-08-16 TO 2026-08-17]` = 84; ∧ `[2026-01-01 TO 2026-08-17]` = 9,316; unscoped 1-day = 61,497. `FIRST_IDATE`/`CREATION_DATE` and `FIRST_PDATE` also work. |
| **PubMed `EDAT`/`LR` windows + daily update files** (independent instrument) | Works: EDAT 41, CRDT 40, MHDA 56, LR 518 for MSI over Aug 1–17. The daily files carry new, revised **and deleted** citations — **the only verified deletion/retraction feed in the stack**. |
| **Monthly full cursorMark re-walk + diff** (correctness backstop) | Mandatory, because `UPDATE_DATE` semantics are undocumented on any fetched page and Europe PMC reindexes. |
| PMC OAI-PMH (`https://pmc.ncbi.nlm.nih.gov/api/oai/v1/mh/`, `from`/`until`, `set=pmc-open`) | Live, `Identify` 200, and **not named in the retirement announcement**. Fallback path. Add a dated note to re-verify after 2026-08-24. |
| PMC AWS `pmc-oa-opendata` bucket | Anonymous listing and README verified; the bulk replacement path. Its README adds a redistribution clause absent elsewhere: users who redistribute agree to *"only distribute data that are licensed for redistribution"*. |
| Europe PMC's own OAI-PMH (`europepmc.org/oai.cgi`) | **Down** — 301 → `/backend/oai.cgi` → HTTP 500 for both `Identify` and `ListIdentifiers`. Tested once; transient vs decommissioned is `UNVERIFIED`. |
| Europe PMC OA FTP | **No change feed** — weekly full rebuild (all 1,279 files / 161.0 GB stamped 2026-07-25); manifests only. |

### 3.8 Fetch pipeline shape

Discovery pass (`resultType=idlist`, `pageSize=1000`, cursorMark; persist the ID frontier as the resumable checkpoint) → metadata pass (`resultType=core`, `pageSize=200`; raw JSON stored verbatim in `data/raw`, never overwritten) → full-text pass (only `OPEN_ACCESS:y AND IN_EPMC:y`; record `full_text_status`) → annotation pass (8 IDs/call, 271 calls) → PubMed enrichment (`efetch` for MeSH descriptors and PublicationType, which Europe PMC `core` carries for only 119/200 records) → weekly incremental (§3.7) → monthly full re-walk.

Per-fetch provenance: endpoint URL, exact query string, `synonym`, `resultType`, `pageSize`, cursorMark chain, API version `6.9`, hitCount, HTTP status, byte count, retrieval timestamp — and per stored document, its licence string and full-text availability status.

**Tier assignment from this data.** Machine-derivable today: `preprint` (`SRC:PPR`), `review_commentary` (`PUB_TYPE:"Review"` / `review-article`), `clinical_trial_result` *candidate* (`PUB_TYPE:"Clinical Trial*"`), retraction status. **Not machine-derivable from any verified field: `cell_culture` vs `animal` vs `human_observational`.** That distinction requires text extraction — done by an LLM constrained to return a **verbatim quoted span plus its section**, stored next to the tier, with an unquotable tier recorded as `unrated`. The Annotations API's `Experimental Methods` type (19 hits on Chan 2019) is a useful prior, **not** a tier.

---

## 4. Architecture

*Input to a future ADR on the evidence-card schema (§5). The design was grounded by reading the actual code: `discover/cards.py`, `discover/config.py`, `discover/pipeline.py`, `discover/stages.py`, `provenance/models.py`, `storage/*`, `datasets/base.py`, `datasets/literature/adapter.py` (today a `StubDatasetAdapter`), `reproduce/config.py:Citation`, `runs/manager.py`, ADR-0002, and dossier 0003.*

### 4.1 Three record types at three authority levels — never merged

**(a) `SourceRecord`** — verbatim from the API, nothing interpreted. Europe PMC `resultType=core` maps 1:1 onto every `CLAUDE.md` Literature Agent field (title → `title`; authors → `authorString` + `authorList`; journal → `journalInfo.journal.title`; date → `firstPublicationDate`; DOI → `doi`; PMID → `pmid`/`pmcid`/`id`+`source`; abstract → `abstractText`; URL → `https://europepmc.org/article/{source}/{id}` + `fullTextUrlList`), all confirmed present on `EXT_ID:30971823`. Plus non-negotiable custody fields: `retrieved_at`, `query_string`, `api_endpoint`, `raw_payload_path`, `raw_payload_sha256`, `corpus_release`; plus raw carriers `pub_type_list`, `is_open_access`, `in_epmc`, `mesh_heading_list`, `chemical_list`, and `cited_by_count` — **recorded, never used as a ranking signal**.

**(b) `Claim` / `EvidenceCard`** — the interpreted layer, carrying `claim_id`, **required `source_id`**, `text`, **`quote` (verbatim span)**, `quote_locator {section, char_start, char_end}`, `assertion_method ∈ {source_verbatim, source_metadata, third_party_annotation, llm_assisted}`, `asserted_by`.

The "no LLM summary without its source" guarantee is **four layers deep, not one docstring**:

1. **Type level** — `source_id` and `quote` have no defaults; models are `frozen=True, extra="forbid"` like the rest of the codebase. There is no constructor path to a sourceless claim.
2. **Validator level** — an `EvidenceCard` model_validator resolves each claim's `source_id` and asserts `normalize_ws(quote) in normalize_ws(source.abstract_text + source.full_text)`, raising otherwise. **A hallucinated quote cannot be stored**, and this is testable offline with fixtures.
3. **Storage level** — `claims.source_id` is a foreign key to `sources`; writes go through `lantern.storage` (ADR-0002's access boundary).
4. **Provenance level** — an `llm_assisted` claim emits `ProvenanceRecord(kind="hypothesis")` whose `input_ids` **must** include the `imported_artifact` record of the API response. `ProvenanceChain.append` rejects dangling inputs, so any lineage walk from a card necessarily passes through the raw payload. LLM-derived records may never be `kind="result"` or `kind="source_dataset"`.

**(c) `StanceRecord`** — the review-stage judgement, stored **separately** so it can never be mistaken for a claim: `candidate_id`, `source_id`, `claim_id`, `stance ∈ {supports, contradicts, unrelated, insufficient_text}`, verbatim validated `quote`, `rationale`, `method ∈ {llm_assisted, rule_based, human}`, `model_id`, `model_provider`, `model_revision`, `prompt_template_sha256`, `temperature`, `seed`, `run_id`, `reviewed_at`, and `human_review_status ∈ {unreviewed, agreed, corrected}`. **No numeric confidence is ever stored** — consistent with `CONFIDENCE_BASIS` on the hypothesis card. A stance record is not an evidence tier and not a claim; it can never enter `evidence_layer_count`; it gates the novelty flag only.

**Tier honesty.** Keep the 0003 §5.7 enum verbatim, and split *who decided*: `tier_mechanical` (derived from source metadata, no model — measured: `EXT_ID:PPR1229931` returns `source: "PPR"`, `pubTypeList == ["Preprint"]`, `pmid: None`; `EXT_ID:36379964` returns `["review-article","Review","Journal Article"]`, so the two load-bearing separations are assignable **without an LLM**) versus `tier_assigned` + `tier_method ∈ {source_metadata, llm_proposed, human_confirmed}` + `tier_rationale_quote`. **Precedence enforced in a validator: mechanical wins.** An LLM can never upgrade a preprint to a peer-reviewed tier, and `clinical_trial_result` is rejected without a result citation — extending the existing `NegativeEvidence._check_registry_tier` pattern.

**Entity mentions** get three provenance-distinct channels (`source_metadata`, `third_party_annotation`, `llm_assisted`). The Europe PMC Annotations API is a real non-LLM channel (709 typed annotations on Chan 2019 across 16 types from providers OntoGene 423, Europe PMC 273, Open Targets 13) — **but it is a recall aid with attribution, not authority**: measured on Borck 2025, its 65 `Gene_Proteins` annotations include reagent proteins (`dCas9`, `Cas9`, `blasticidin-S deaminase`, `luciferase`, `HA`) and map `CDKN2A` to UniProt `O77617`, a **non-human** entry. Every mention keeps its `provider`; symbols reconcile against LANTERN's DepMap symbol space, and **unmatched symbols are recorded as unmatched, never dropped** (Development Principle 11).

**Two things that must not share a table.** `stance == "contradicts"` records flow into `literature_conflicts` and are **never resolved** (reference case: van Wietmarschen 2020 MUS81 vs Ma 2026 MRN). Standing negative evidence reuses the existing `NegativeEvidence` shape. **A search that found nothing is a `NoveltySearchRecord`, not a negative-evidence record** — absence of retrieved evidence is not evidence of absence.

**Attachment invariants.** `cards.build_card()` gains one optional `literature` keyword emitting dicts with the *same key set* the frozen contract emits today. (1) The frozen dossier baseline is evaluated **first and is dispositive**; literature can only add, never override a `KNOWN` match. (2) **Literature touches no `layers`, no `evidence_layer_count`, no `confidence`** (ADR-0014). (3) Card `provenance` gains the literature record ids so a lineage walk goes candidate → stance → claim → source record → raw payload → query string.

### 4.2 Novelty checking — outcome vocabulary and the queries that earn it

Fielded queries are mandatory. Measured: `WRN AND "microsatellite instability"` unfielded = **744** hits, whose top-3-by-citation were three generic DNA-damage reviews, none about WRN/MSI; `TITLE_ABS:"WRN" AND TITLE_ABS:"microsatellite instability"` = **72**; plus a dependency block = **48**. Unfielded retrieval with citation sorting is measurably worthless here.

**Symbol-ambiguity guard (mandatory).** `TITLE_ABS:"SET" AND TITLE_ABS:"microsatellite instability"` → **778** hits; `TITLE_ABS:"MAX" AND …` → 12; `TITLE_ABS:"TMEM249" AND …` → 0. English-word gene symbols destroy precision. If `hitCount > ambiguity_ceiling` (a frozen study parameter), the candidate exits as `NOVELTY-AMBIGUOUS-SYMBOL` and is queued for human query refinement — **never silently truncated to top-N**, because a truncated search reporting "nothing found" is exactly how a false novelty claim is manufactured. Aliases are queried across the candidate's full alias set (the TTC37/SKIC3 case); unresolved aliases are recorded as a coverage gap. Preprints must be queried explicitly (`SRC:"PPR"`) or they are missed — three of 0003's five strongest resistance sources are bioRxiv preprints.

The LLM's allowed role here is exactly `CLAUDE.md`'s "query construction": it may **propose** term blocks, which a human writes into the study YAML and freezes. It never composes a query at run time — otherwise the search scope is unreproducible.

| Outcome | Meaning |
|---|---|
| `KNOWN-BASELINE` | matched the frozen dossier baseline (today's `KNOWN`, unchanged) |
| `KNOWN-LITERATURE` | ≥1 `supports` stance bound to a verbatim quote; citations + tiers attached |
| `NOVELTY-CHECKED-NEGATIVE` | searched, nothing retrieved — **scope recorded in full** |
| `NOVELTY-AMBIGUOUS-SYMBOL` | ambiguity ceiling tripped; needs human query refinement |
| `NOVELTY-CHECK-FAILED` | API error / timeout — **never** silently downgraded to negative |
| `UNCHECKED-NOVEL` | subsystem disabled (today's behaviour, preserved verbatim) |

`NoveltySearchRecord` is what makes `NOVELTY-CHECKED-NEGATIVE` honest: every query string executed, per-query `hitCount`, databases searched (`MED`/`PPR`/`PMC`), date window, `corpus_release` id, embedding `model_id` + corpus size (or `null` + `semantic_channel: disabled`), review `model_id` + `prompt_template_sha256`, `retrieved_at`, alias coverage gaps, and a verbatim scope sentence stating this is **absence of retrieved evidence within a recorded scope, not evidence of novelty**. 0003 §5.6's own warning ("NOT exhaustive; 873 and 846 hits, top-ranked results only") is the standing precedent for why this record must exist.

One precise tier interaction: **a review article may establish `KNOWN`** (that an idea is already published is a bibliographic fact) **but may never satisfy an evidence layer** (a biological fact). The card must display which tier its `KNOWN` rests on.

### 4.3 Storage — Parquet + DuckDB brute force, no vector index

Measured on this workstation with DuckDB **1.5.5** (repo venv), where `core_functions`, `icu`, `json`, `parquet` are `STATICALLY_LINKED` and `vss` is `NOT_INSTALLED`:

| Scenario | Time |
|---|---|
| 200,000 × 384-dim, in-memory, `array_cosine_distance` top-10 | **0.095 s** |
| 50,000 × 768-dim, straight off ZSTD Parquet (137.5 MB), 3 runs | **0.777 / 0.785 / 0.729 s** (a later run 0.458 s) |
| same via `list_cosine_distance` (no cast) | 0.451 s |

LANTERN's corpus is at most tens of thousands of abstracts, so a full brute-force scan is sub-second. `array_cosine_similarity`, `array_cosine_distance`, `array_distance`, `array_inner_product` and their `list_*` counterparts all ship in `core_functions` and work **offline with zero extensions**.

**VSS is rejected**, measured and verified: `INSTALL vss` writes a **32,821,718-byte** network-fetched binary (`install_mode REPOSITORY`) pinned to the DuckDB build, so every DuckDB upgrade re-requires the fetch — incompatible with offline reproducibility. Worse, `CREATE INDEX … USING HNSW` on a **persistent** database is refused unless `hnsw_enable_experimental_persistence` is set, and DuckDB's own docs state WAL recovery *"is not yet properly implemented for custom indexes"*, warn that on unexpected shutdown *"you can end up with data loss or corruption of the index"*, note the index *"must be able to fit into RAM memory"* and is *"not buffer managed"*, and that deletes need `PRAGMA hnsw_compact_index`. **Revisit threshold, stated numerically rather than as "if it gets slow": > ~1M chunks or > 1 s p95.**

```text
data/processed/literature/<corpus-release>/
    sources.parquet      # verbatim API fields + custody
    claims.parquet       # FK source_id
    entities.parquet     # FK card_id, provider retained
    stance.parquet       # FK claim_id, model_id, prompt hash, seed
    embeddings.parquet   # card_id, chunk_id, chunk_text_sha256,
                         # model_id, model_revision, dim, normalized, vector
data/raw/literature/europepmc/<date>/<query_sha256>/response-*.json  (+ sha256 sidecars)
data/lantern.duckdb  : views over the above + a novelty_search_log table
runs/<run-id>/results/novelty.json  (immutable per-run output)
```

This is ADR-0002 exactly as written — *"DuckDB queries Parquet in place… the DuckDB file remains a rebuildable catalog, never the sole home of data"* — with **no new dependency and no new infrastructure**, so ADR-0002 needs no amendment.

**Implementation gotcha to encode in the storage helper:** a Parquet round-trip **erases the fixed-size array type**. `DESCRIBE` returns `v FLOAT[]`, and `array_cosine_distance(FLOAT[], FLOAT[768])` raises `Binder Error: No function matches…`. Store `dim` as a column and cast on read (`v::FLOAT[768]`) so a dimension mismatch **fails loudly** — there is no measurable speed cost (0.458 s vs 0.451 s).

**Corpus release id.** Literature is an unpinnable moving source under the Data Release Policy, so the pin is the local snapshot: `corpus_release = <utc-date>-<n>`, recorded on every source row, every embedding row, and every `NoveltySearchRecord`.

**Determinism rule.** An embedding is comparable only to embeddings sharing `model_id` + `model_revision` + pooling + `normalized`. `embeddings.parquet` is partitioned by model id, and a query against a mismatched model id is a **hard error, never a silent join**. Switching models = new corpus release + full re-embed (§2.6).

**Index separation rule (design constraint, not a convention).** The 8B index (**4096-dim**) and the 0.6B index (**1024-dim**) are **separate indexes and are never mixed**. Every embedding Parquet carries its **model id and dimension in metadata**, and **an index may only be queried by the model that built it** — cross-model nearest-neighbour is meaningless, and at different dimensionalities it is not even type-compatible (§4.3's `v::FLOAT[dim]` cast makes the mismatch fail loudly rather than silently). The light 0.6B tier therefore maintains **its own cheap index** of the same corpus; a card retrieved through it records that, and its `recall_channel` names the model, not just "semantic".

### 4.4 CPU-only degradation

The GPU is used for **exactly one thing: batch embedding generation.** Everything else is CPU + I/O. Fully functional with no GPU and no local model: Europe PMC retrieval, verbatim source records, raw-payload preservation, checksums, corpus snapshots; Annotations-API entity extraction; mechanical tiering; the **complete lexical novelty check** — hence `KNOWN-LITERATURE`, `NOVELTY-CHECKED-NEGATIVE`, `NOVELTY-AMBIGUOUS-SYMBOL` and the full `NoveltySearchRecord`; all storage, provenance, validation, card assembly and report rendering; and the review stage, since the Overlord endpoint is a **network call, not a local GPU workload**.

**Only the semantic recall channel degrades, and it degrades loudly:** `recall_channels` and the embedding model id are written onto every card and into the search record, so a card retrieved in a degraded mode says so. The degradation ladder, in order:

1. **`torch-gpu`, local 5090, Qwen3-Embedding-8B** — the design target (§2.1).
2. **`torch-gpu`, local 5090, Qwen3-Embedding-0.6B** — cheap local tier, its own index (§4.3).
3. **Overlord `:8557` TEI client** — *optional* GPU-backed remote tier, 0.6B, same 1024-dim index rules. Better than CPU when available; nothing depends on it.
4. **`onnx-cpu`** — `onnxruntime` 1.28.0, MIT, `requires_python >=3.11`, **no torch**; ONNX weights already published for `BAAI/bge-small-en-v1.5` and `sentence-transformers/all-MiniLM-L6-v2`, both 384-dim. A torch-free *and* onnxruntime-free floor also exists (`model2vec` 0.9.0, MIT).
5. **`none`** — semantic channel off; the lexical checker still delivers every outcome except semantic-only hits.

Each rung is a distinct model id and therefore a **distinct index**; rungs are never blended in one query. The heavy chain lives in an optional extra (`lantern[embeddings]`) so the core install stays torch-free. **No retrieval-quality benchmark was run for any model on any rung** — the bake-off against the seeded WRN card set is what settles the ladder's rungs 2–4.

### 4.5 Milestones — zero-LLM first

| # | Milestone | Content | Acceptance |
|---|---|---|---|
| **M-L1** | Schema + store, **no network** | `literature/models.py` (SourceRecord, Claim, EvidenceCard, EntityMention, StanceRecord, NoveltySearchRecord), storage helpers, DuckDB views, provenance emission | quote-not-in-source rejected; claim without `source_id` unconstructable; LLM claim emits only `kind="hypothesis"`; registry≠result and mechanical-tier-wins validators; Parquet round-trip incl. the `FLOAT[]` cast |
| **M-L2** | Europe PMC adapter (promote the stub) | search + annotations + `fullTextXML` **probe**, raw-payload preservation with sha256, corpus-release id, ≤3 req/s throttling + on-disk cache | tiny fixture-based tests, **no live network in CI** |
| **M-L3** | **Seed the 0003 §5.7 WRN card set** | Chan / Lieb / Kategaya, van Wietmarschen, Ferretti, Baltgalvis, Picco 2024, Fowler, Ma, the three 2026 preprints, Morales-Juarez (review), KEYNOTE-177 (the one `clinical_trial_result`) + the four negative-evidence records | needs **no LLM**: retrieval + mechanical tiering + human tier confirmation. Doubles as the regression fixture for M-L4/M-L6 |
| **M-L4** | **Lexical novelty checker**, CPU-only | frozen query templates in the study YAML, alias expansion, ambiguity guard, `NoveltySearchRecord`, new flag vocabulary, `lantern literature novelty` CLI | WRN / PELO / DHX9 / RPL22L1 → `KNOWN-LITERATURE` with citations; a nonsense symbol → `NOVELTY-CHECKED-NEGATIVE` with the query recorded; `SET` trips `NOVELTY-AMBIGUOUS-SYMBOL` |
| **M-L5** | **Review stage** (first LLM persistence) | behind a config flag, Overlord `:8556` vLLM endpoint, temperature 0 + seed, prompt hash, verbatim-quote validation, `human_review_status`, fixture gate | the MUS81-vs-MRN pair lands as a recorded `literature_conflicts` entry with **both** sides and **no resolution** |
| **M-L6** | Semantic channel (optional) | embedder protocol + degradation ladder (§4.4), local Qwen3-Embedding-8B index, `embeddings.parquet` with model id + dim metadata, brute-force search, `recall_channel` per hit, MedCPT second arm; **reranker A/B** (local Qwen3-Reranker vs optional Overlord `:8558` bge) with both results recorded and the winner pinned | **measured recall delta over M-L4** on the seeded set. **If it adds nothing, it does not ship.** Cross-model index query must raise, not join |
| **M-L7** | Wire into Discovery Mode | post-scan stage in `discover/pipeline.py`, versioned `NOVELTY_SCOPE`, re-run the MSI-high scan | the run's `UNCHECKED-NOVEL` cards upgrade, each carrying its search scope verbatim |

**Contract-change note:** `NOVELTY_SCOPE` in `discover/config.py` is today a hard equality check at study-load time (`NoveltyBaseline._check_scope` rejects any other string). Moving it to a versioned registry of scope strings — one per novelty-checker release — is a **breaking contract change** and belongs in the schema ADR, not a quiet edit.

---

## 5. Proposed ADRs, by topic

`CLAUDE.md` requires an ADR for "LLM provider/model strategy" and for storage decisions. Three are needed here, kept separate because each carries a different kind of teeth:

1. **Literature evidence-card schema and claim-to-citation binding** — the three record types, the four-layer no-summary-without-source enforcement, the mechanical-vs-assigned tier split and its precedence rule, the `identity_unverified` flag, and the `NOVELTY_SCOPE` versioning contract change.
2. **LLM provider/model strategy and the review-stage contract** — the local-first split (retrieval local on the 5090; generative extraction deliberately remote on Overlord `:8556`), env-var configuration of every endpoint, the fixture gate, temperature/seed policy, prompt-template hashing, the "no numeric confidence" rule, `human_review_status`, the degradation ladder (§4.4) including the *optional* Overlord `:8557`/`:8558` rungs, and the rule that stance records never enter `evidence_layer_count`. **Kept separate from (1) deliberately** — this is the one with the integrity teeth.
3. **Literature corpus storage and embedding policy** — Europe PMC primary / PubMed secondary, the four query families verbatim with their 2026-08-17 hit counts as the drift baseline, the licence-tier storage/export policy, the explicit rule that no browser-automation path may ever be used for literature acquisition, the 2026-08-24 PMC service change and the OAI-PMH fallback, model pinning by repo SHA with re-embed-on-change, the **index-separation rule** (model id + dimension in Parquet metadata; an index queried only by the model that built it), the **reranker A/B result with both arms recorded and the winner pinned**, and "Parquet brute force, no VSS" with the measured numbers and the numeric revisit threshold.

**ADR numbers are assigned at implementation time.** The findings drafted these as 0015/0016/0017; the highest ADR in the repository today is 0014 and other work is in flight, so **do not hardcode those numbers** — allocate at write time and update cross-references then. (This mirrors 0003 §2's own numbering reconciliation.)

---

## 6. Verified citations

Every entry is reproduced from the three findings tracks' `citations` arrays with its `verified_at_url`. Nothing is cited from memory.

### 6.1 Models, benchmarks and serving

| Citation | IDs | Verified at |
|---|---|---|
| Jin Q, "MedCPT: Contrastive Pre-trained Transformers with large-scale PubMed search logs for zero-shot biomedical information retrieval," 2023 | DOI `10.1093/bioinformatics/btad651`; PMID 37930897 | Europe PMC REST `TITLE:"MedCPT" AND SRC:MED` (`resultType=core`) |
| Xu R, "BMRetriever: Tuning Large Language Models as Better Biomedical Text Retrievers," 2024 | DOI `10.18653/v1/2024.emnlp-main.1241`; PMID 41766792 | Europe PMC REST `TITLE:"BMRetriever"` |
| Remy F, "BioLORD-2023: semantic textual representations fusing large language models and clinical knowledge graph insights," 2024 | DOI `10.1093/jamia/ocae029`; PMID 38412333 | Europe PMC REST `TITLE:"BioLORD"` |
| Zhang Y, "Qwen3 Embedding: Advancing Text Embedding and Reranking Through Foundation Models," 2025 | — | <http://arxiv.org/abs/2506.05176v3> |
| Chen J, "M3-Embedding: Multi-Linguality, Multi-Functionality, Multi-Granularity Text Embeddings Through Self-Knowledge Distillation (BGE-M3)," 2024 | — | <http://arxiv.org/abs/2402.03216v5> |
| Singh A, "SciRepEval: A Multi-Format Benchmark for Scientific Document Representations (SPECTER2)," 2022 | — | <http://arxiv.org/abs/2211.13308v4> |
| MTEB results (official benchmark result store, 672 model directories, pushed 2026-08-16) | — | <https://api.github.com/repos/embeddings-benchmark/results> |
| Qwen3-Embedding-0.6B model card and repository metadata (Apache-2.0, 595,776,512 params, 32K context, last-token pooling) | — | <https://huggingface.co/api/models/Qwen/Qwen3-Embedding-0.6B> |
| MedCPT Query Encoder repository metadata and card (public-domain license, CLS pooling, 512 max positions) | — | <https://huggingface.co/api/models/ncbi/MedCPT-Query-Encoder> |
| PubMed Embeddings by MedCPT — README and directory listing (38 chunks, ~152.7 GB, PMIDs to ~37,999,999) | — | <https://ftp.ncbi.nlm.nih.gov/pub/lu/MedCPT/pubmed_embeddings/README.txt> |
| Text Embeddings Inference README — Blackwell RTX 50X0 image 120-1.9 (experimental); reranker support limited to CamemBERT and XLM-RoBERTa | — | <https://raw.githubusercontent.com/huggingface/text-embeddings-inference/main/README.md> |
| vLLM supported pooling models — embedding architectures | — | <https://raw.githubusercontent.com/vllm-project/vllm/main/docs/models/pooling_models/embed.md> |
| vLLM supported scoring/cross-encoder models and hf_overrides for Qwen3-Reranker | — | <https://raw.githubusercontent.com/vllm-project/vllm/main/docs/models/pooling_models/scoring.md> |
| vLLM CacheConfig source — `gpu_memory_utilization` default 0.92 | — | <https://raw.githubusercontent.com/vllm-project/vllm/main/vllm/config/cache.py> |
| PyPI torch 2.13.0 metadata — Linux deps pin cuda-toolkit==13.0.3 and nvidia-cudnn-cu13 | — | <https://pypi.org/pypi/torch/json> |
| PyPI adapters 1.3.0 metadata — declares transformers~=4.57.6 (SPECTER2 dependency constraint) | — | <https://pypi.org/pypi/adapters/json> |
| RTEB: Retrieval Embedding Benchmark — hybrid open/private design, healthcare datasets, NDCG@10 | — | <https://huggingface.co/blog/rteb> |
| PyPI sentence-transformers 5.7.0 — requires torch>=1.11.0, transformers, scikit-learn | — | <https://pypi.org/pypi/sentence-transformers/json> |
| PyPI onnxruntime 1.28.0 — MIT License, requires_python >=3.11, no torch dependency | — | <https://pypi.org/pypi/onnxruntime/json> |
| PyPI model2vec 0.9.0 — MIT License, deps jinja2/joblib/numpy/safetensors/tokenizers/tqdm (no torch, no onnxruntime) | — | <https://pypi.org/pypi/model2vec/json> |
| NeuML/pubmedbert-base-embeddings model metadata — apache-2.0, BertModel, 109,482,240 params | — | <https://huggingface.co/api/models/NeuML/pubmedbert-base-embeddings> |
| NeuML/pubmedbert-base-embeddings pooling config — 768-dim, mean pooling | — | <https://huggingface.co/NeuML/pubmedbert-base-embeddings/raw/main/1_Pooling/config.json> |
| BAAI/bge-small-en-v1.5 model metadata — MIT, 33,360,512 params, `onnx/model.onnx` present | — | <https://huggingface.co/api/models/BAAI/bge-small-en-v1.5> |
| BAAI/bge-small-en-v1.5 pooling config — 384-dim, CLS pooling | — | <https://huggingface.co/BAAI/bge-small-en-v1.5/raw/main/1_Pooling/config.json> |
| sentence-transformers/all-MiniLM-L6-v2 model metadata — apache-2.0, 22,713,728 params, ONNX variants including int8 | — | <https://huggingface.co/api/models/sentence-transformers/all-MiniLM-L6-v2> |
| sentence-transformers/all-MiniLM-L6-v2 pooling config — 384-dim, mean pooling | — | <https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/raw/main/1_Pooling/config.json> |

### 6.2 Corpus APIs, terms and licensing

| Citation | Verified at |
|---|---|
| Europe PMC Articles RESTful API documentation (result types, sorting, formats, releases) | <https://europepmc.org/RestfulWebService> |
| Europe PMC Developer resources (protocol summary table, bulk download links) | <https://europepmc.org/developers> |
| Europe PMC Bulk downloads (OA weekly, PDF monthly, metadata weekly, DOI mappings monthly) | <https://europepmc.org/downloads> |
| Europe PMC Open access subset (copyright, FTP paths, licence variability) | <https://europepmc.org/downloads/openaccess> |
| Europe PMC Copyright notice — Restrictions on Systematic Downloading of Articles | <https://europepmc.org/Copyright> |
| Europe PMC OAI service documentation (base URL, from/until, metadataPrefix, segmentation limits) | <https://europepmc.org/OaiService> |
| Europe PMC Annotations API documentation (JSON-LD model, annotation types) | <https://europepmc.org/AnnotationsApi> |
| Levchenko (2024), Europe PMC Developer Forum thread "Europe PMC API Usage for Web Service" — staff reply: API free, limit applied per IP address | <https://groups.google.com/a/ebi.ac.uk/g/epmc-webservices/c/cZLnV1JhCj8> |
| EMBL-EBI Terms of Use (revised 5 February 2024) | <https://www.ebi.ac.uk/about/terms-of-use/> |
| Europe PMC REST search endpoint (live probes: pageSize cap, cursorMark, synonym flag, hit counts) | <https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=%22microsatellite%20instability%22&format=json&pageSize=1> |
| Europe PMC `annotationsByArticleIds` (live probe: 709 annotations for MED:30971823; 8-ID cap) | <https://www.ebi.ac.uk/europepmc/annotations_api/annotationsByArticleIds?articleIds=MED:30971823&format=JSON> |
| Europe PMC Annotations API, Gene_Proteins filter on Borck 2025 (MED:39910293) — 65 annotations, 23 distinct surface forms including reagent proteins and a non-human UniProt id for CDKN2A | <https://www.ebi.ac.uk/europepmc/annotations_api/annotationsByArticleIds?articleIds=MED:39910293&type=Gene_Proteins&format=JSON> |
| Europe PMC `fullTextXML` (live probes: 200 for PMC6435321; 404 for PMC6580861) | <https://www.ebi.ac.uk/europepmc/webservices/rest/PMC6435321/fullTextXML> |
| Europe PMC full-text XML availability probe — 200 for PMC12183803 / PMC11864980 / PMC7616858; **404 for PMC6580861 (Chan 2019) despite isOpenAccess=Y** | <https://www.ebi.ac.uk/europepmc/webservices/rest/PMC6580861/fullTextXML> |
| Europe PMC OA bulk FTP directory listing (1,279 files, 161.0 GB, all 2026-07-25) | <https://europepmc.org/ftp/oa/> |
| EMBL-EBI FTP mirror of Europe PMC datasets (DOI/, PMCLiteMetadata/, oa/, preprints/, manuscripts/) | <https://ftp.ebi.ac.uk/pub/databases/pmc/> |
| PMID_PMCID_DOI.csv.gz — 130-byte file containing an Oracle error instead of data (Last-Modified 2026-08-01) | <https://ftp.ebi.ac.uk/pub/databases/pmc/DOI/PMID_PMCID_DOI.csv.gz> |
| E-utilities Usage Guidelines and Requirements (3/s without key, 10/s with key, registered tool+email, off-peak large jobs) | <https://www.ncbi.nlm.nih.gov/books/NBK25497/> |
| E-utilities In-Depth: Parameters, Syntax and More (retmax max 10,000; ESearch 10,000-record cap; History server) | <https://www.ncbi.nlm.nih.gov/books/NBK25499/> |
| NCBI E-utilities esearch/efetch live probes (429 enforcement, 9,999-id cap, PubMed hit counts) | <https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pubmed&term=%22microsatellite+instability%22&retmode=json&retmax=0> |
| PubMed Baseline Repository and Daily Update files README (annual baseline; daily new/revised/deleted; md5) | <https://ftp.ncbi.nlm.nih.gov/pubmed/baseline/README.txt> |
| PubMed baseline FTP directory (1,334 files, 50.6 GiB gzipped) | <https://ftp.ncbi.nlm.nih.gov/pubmed/baseline/> |
| PubMed updatefiles FTP directory (258 files, 14.2 GiB, latest 2026-08-16) | <https://ftp.ncbi.nlm.nih.gov/pubmed/updatefiles/> |
| National Library of Medicine Terms and Conditions (attribution "Courtesy of the U.S. National Library of Medicine") | <https://www.nlm.nih.gov/databases/download/terms_and_conditions.html> |
| NCBI Website and Data Usage Policies and Disclaimers — copyright status of webpages | <https://www.ncbi.nlm.nih.gov/home/about/policies/> |
| PMC Open Access Subset (three licence groupings; permitted automated retrieval services) | <https://pmc.ncbi.nlm.nih.gov/tools/openftlist/> |
| PMC Copyright Notice (systematic downloading prohibition; author-manuscript text-mining statement) | <https://pmc.ncbi.nlm.nih.gov/about/copyright/> |
| PMC OA Web Service API documentation and live change-feed probe (`from` parameter, 1000-record pages, retirement notice) | <https://pmc.ncbi.nlm.nih.gov/tools/oa-service/> |
| Accessing PMC Article Datasets Using Amazon Web Services (bucket ARN, structure, JSON metadata fields) | <https://pmc.ncbi.nlm.nih.gov/tools/pmcaws/> |
| Changes to PMC Article Dataset Distribution Services Coming in 2026 (NCBI Insights, 12 Feb 2026) | <https://ncbiinsights.ncbi.nlm.nih.gov/2026/02/12/pmc-article-dataset-distribution-services/> |
| PMC Article Datasets on AWS README (terms: only distribute data licensed for redistribution) | <https://pmc-oa-opendata.s3.amazonaws.com/README.txt> |
| PMC OAI-PMH service live probe (Identify, ListIdentifiers with from/until and set=pmc-open) | <https://www.ncbi.nlm.nih.gov/pmc/oai/oai.cgi?verb=Identify> |

### 6.3 Architecture — storage engine and the article records used as design fixtures

| Citation | IDs | Verified at |
|---|---|---|
| DuckDB Vector Similarity Search Extension (VSS) documentation — HNSW metrics, `hnsw_enable_experimental_persistence`, RAM/rebuild behavior, index maintenance | — | <https://duckdb.org/docs/current/core_extensions/vss.html> |
| Europe PMC RESTful Web Service documentation — base URL, no API key indicated, no rate limit stated on this page | — | <https://europepmc.org/RestfulWebService> |
| Chan EM, "WRN helicase is a synthetic lethal target in microsatellite unstable cancers," 2019 | DOI `10.1038/s41586-019-1102-x`; PMID 30971823 | Europe PMC REST `EXT_ID:30971823` (`resultType=core`) |
| Morales-Juarez DA, "Clinical prospects of WRN inhibition as a treatment for MSI tumours" (pubTypeList = review-article, Review, Journal Article — mechanical `review_commentary` tiering) | DOI `10.1038/s41698-022-00319-y`; PMID 36379964 | Europe PMC REST `EXT_ID:36379964` |
| Picco G, "On-target mutations confer resistance to WRN helicase inhibitors in Microsatellite Unstable Cancer Cells" (source=PPR, pubTypeList=[Preprint], pmid=None — mechanical `preprint` tiering) | DOI `10.64898/2025.12.23.695783` | Europe PMC REST `EXT_ID:PPR1229931` |
| Ferretti S, "Discovery of WRN inhibitor HRO761 with synthetic lethality in MSI cancers," 2024 | DOI `10.1038/s41586-024-07350-y`; PMID 38658754 | Europe PMC REST `EXT_ID:38658754` |

---

## Appendix — `UNVERIFIED` register

Carried through exactly as the three findings tracks marked them. None may be asserted as fact; none may be dropped when this dossier is superseded.

**Models and serving**

- **Throughput and latency, entirely** — no weights were downloaded; no tokens/sec, docs/sec, batch-size or wall-clock figure was measured. The only throughput number quoted anywhere is IBM's self-reported 144 docs/sec for granite-embedding-english-r2 on an **H100** — their measurement, different GPU, not transferable.
- **VRAM figures are arithmetic, not measurements** — params × 2 bytes; exclude activations, KV cache, CUDA context, fragmentation and WSL2 overhead. Actual footprint will be higher and must be measured before the budget is relied upon.
- **MTEB cross-row comparability** — `mteb_version` ranges 1.12.75 → 2.14.3; `trained_on` contamination flags were not checked; missing cells mean "no result file at that revision", not zero.
- **The live MTEB leaderboard was never read** — any claim about current leaderboard *rank* is UNVERIFIED, including TEI's undated README claim of ranks 2/3/4 for Qwen3-Embedding-8B/4B/0.6B.
- **No biomedical reranking benchmark exists** for any of the eleven rerankers surveyed. Whether Qwen3-Reranker-0.6B beats MedCPT-Cross-Encoder on PubMed abstracts is **unknown** and must be measured locally.
- **Biomedical specialists are unmeasured, not proven inferior** — the inference rests on one datapoint (MedEmbed-small) plus the absence of newer biomedical releases.
- **Model discovery was bounded, not exhaustive** — fixed hand-written list plus HF lists capped at 30–40 rows; several post-cutoff models were verified at metadata level only.
- **License texts were not read** for openmdw-1.1, nvidia-open-model-license, gemma, or ihtsdo-and-nlm-licences — only the declared identifier. Hence exclusion, not judgement.
- **No installation was performed, only resolution** — dry-runs prove nothing about wheels importing, Blackwell sm_120 kernels being present, or any model running on this GPU. TEI's Blackwell image was not pulled; vLLM's Qwen3-Reranker `hf_overrides` incantation is quoted from docs, not executed.
- **The MedCPT PMID-coverage argument** generalizes the README's "chunk 0 contains PMIDs from 0 - 999,999" to chunk 37; no `.npy` or `pmids_chunk_37.json` was opened to confirm the maximum empirically.
- **MedCPT-Cross-Encoder's ~109M param count** is inferred from its BERT-base config, not read from safetensors. **transformers v5 `.bin` loading** was checked in the v5.0.0 release notes (no removal statement found) but never tested.
- **Qwen3-Embedding's MTEB multilingual rank No.1 / 70.58 claim** is self-reported by Qwen, dated 5 June 2025 — reproduced as a card claim, not verification.
- **Whether biomedical-domain retrieval actually helps LANTERN more than general retrieval quality** is untested on both sides; the dual-arm design exists so it can be measured.
- **Qwen3-Embedding-8B was verified at HF-API metadata level only** — params, dimension, max_pos, pooling, license. **No revision sha was captured** and no weights were downloaded; its ~15 GB BF16 footprint is the same params × 2 bytes arithmetic as every other row. Fetch, verify and pin the sha at implementation.
- **Qwen3-Reranker-4B / 8B were not metadata-verified this session** beyond the 4B sha listed in §2.6. Only the 0.6B was verified. Neither larger sibling may be pinned before its own metadata check.
- **The Overlord tier (`:8556` vLLM, `:8557`/`:8558` TEI) was verified by an infrastructure probe, not by the three literature research tracks** — it is not represented in any §6 citation array. Its container versions, model ids and routes are as observed on 2026-08-17 and will drift; nothing load-bearing in this design depends on `:8557` or `:8558` remaining available.

**Corpus and APIs**

- **Every hit count is a 2026-08-17 timestamped measurement, not a constant** — 61,497 records were updated site-wide in one day. Re-measure before staking anything on them.
- **Europe PMC's numeric rate limit** — no figure on any fetched page; the "10 req/s (500/min)" number comes from a forum questioner, not staff. The recommended ≤3 req/s is a conservative engineering choice, not a documented limit; the ceiling was never located (probing never exceeded ~1.4 req/s, never saw a 429).
- **Europe PMC's own OAI-PMH HTTP 500** — tested once; transient outage vs decommissioning is unresolved. **PMC OAI-PMH page size** returned 50 identifiers where the docs claim 1,000 — reported as observed, unresolved.
- **`UPDATE_DATE` semantics** — what event sets it is undocumented on any fetched page; hence the mandatory periodic full re-walk.
- **The PMC AWS bucket's change feed / manifest / last-modified index** was **not** verified — only anonymous listing and README retrieval. Total size unmeasured.
- **Storage estimates extrapolate from small samples** — 7,743 B over 200 core records; 160,127 B mean over 10 OA articles; three abstract-only annotation payloads. **Embedding storage figures are estimates with no measurement behind them.**
- **The rate of `fullTextXML` 404s across the whole `OPEN_ACCESS:y` set (1,670 records) was not measured** — only that such 404s exist (Chan 2019).
- **Embeddings and licensing** — no terms page from NLM, PMC, Europe PMC or EMBL-EBI mentions embeddings, vectors or model training in any form. **Whether an embedding of licensed text is a derivative work is UNVERIFIED and is a legal question, not a technical one** — record the decision in the ADR rather than assuming.
- **PMC's OA Subset page and Copyright Notice disagree** about which services may be used for automated retrieval (the former includes E-Utilities and BioC; the latter lists only OAI-PMH, FTP and Cloud). Observed, unresolved.
- **The PubMed README says the annual baseline is "released in December"** yet the 2026 baseline files carry 2026-01-29 timestamps. Observed, unresolved.
- **The corpus v1 query is a construction and has NOT been validated for recall against a gold set.** 2,166 is what this query returns, not the literature's true size; a recall audit against the 0003 §5.6 baseline papers should precede ingestion. The TUMOR layer (14,112) is explicitly too loose to ingest as written.
- **PubMed counts were obtained without an API key**, using `tool`/`email` values **not registered with NCBI** as their policy requires. Registration must happen before any production E-utilities use.
- **The `cell_culture` / `animal` / `human_observational` distinctions** cannot be derived from any verified API field; nothing here validates the accuracy of the text extraction that will be needed.

**Architecture**

- **The Annotations API noise is demonstrated, not quantified** — the reagent-protein and non-human-UniProt findings on MED:39910293 establish that the channel is a recall aid, not a precision figure.
- **Timings were measured against synthetic random float vectors** in a single process with unrecorded DuckDB thread settings; real embeddings and concurrent load may differ. The 137.5 MB Parquet size is for random floats.
- **VSS facts are pinned to DuckDB 1.5.5 / vss `b833341` / linux_amd64**; the 32,821,718-byte binary and persistence-flag behaviour may change in other versions. The **Parquet fixed-size-array erasure** may be fixed in a future version — the storage helper should **assert** the read-back type rather than assume either behaviour.
- **Run `2026-08-17-msi-high-discovery-011` had an empty `results/` directory** when inspected, so the design could not be grounded against actual `UNCHECKED-NOVEL` candidate genes from the current scan. The novelty examples (WRN, PELO, DHX9, RPL22L1, SMARCAL1) come from the frozen 0003 baseline, not live scan output.
- **The review stage, the flag vocabulary extension and `NOVELTY_SCOPE` versioning are design only** — nothing is implemented, no prompt has been written or evaluated. **That temperature-0 plus a seed yields reproducible stance classification is an expectation, not a measurement.**
- **No HGNC/alias resolution service was verified**, so alias expansion rests on an unverified assumption that a suitable open symbol-alias source is available.
- **"A review article may establish KNOWN but never satisfy an evidence layer"** is a design inference from `CLAUDE.md` policy text, not a quotation of an existing project rule.
- **Everything LANTERN would compute from this plan** — no corpus has been fetched, no card built, no novelty check run. All are UNVERIFIED until a run produces them.

---

## Safety boundary

This is a planning document for computational hypothesis generation. It records no clinical efficacy or safety result. The subsystem it describes retrieves and structures **published literature**; it does not evaluate treatments, and its outputs are bibliographic facts about what has been published — never biological or clinical facts in their own right. Per `CLAUDE.md` § AI / LLM Role, no LLM output produced by this subsystem may serve as the authoritative source for a biological fact, drug mechanism, clinical effectiveness, toxicity, statistical result or novelty claim; the stance record exists precisely so an LLM judgement is stored as an LLM judgement. MedCPT's own NCBI disclaimer — its output *"is not intended for direct diagnostic use or medical decision-making"* — applies to everything retrieved through it. Nothing in this dossier supports any statement about treatment for any person.
