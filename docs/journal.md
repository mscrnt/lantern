# LANTERN Operations Journal

Running log of autonomous work sessions. Newest entries at the bottom. Each entry points at the durable artifacts (commits, runs, reports, ADRs) rather than duplicating them.

---

## 2026-08-16 — Foundation (Milestone 1)

- Repo bootstrapped at commit `0e031d4`: uv + Python 3.12, provenance chains, immutable run dirs, DuckDB/Parquet storage, adapter registry, CLI, synthetic end-to-end demo. 182 tests; ruff + strict mypy clean.
- Environment recorded in `docs/architecture/environment.md` (WSL2, Ryzen 9 9950X3D, RTX 5090 32 GB, 738 GB free ext4).

## 2026-08-16 — Benchmark selection (research workflows)

- Two research workflows (9 agents total) surveyed candidate benchmarks against the live literature and data access:
  - KRAS/BRAF oncogene addiction: strongest anchor (Meyers 2017) is qualitative/figure-only → weak first target; kept as stretch.
  - **Selected primary: WRN dependency in MSI vs MSS lines — Chan et al. 2019, Nature 568:551 (PMC6580861)**: precise verified claim (top preferential dependency, Achilles Q=4.8e-24, DRIVE Q=1.5e-45), open access, paper supplies its own positive (RPL22L1) and negative (RecQ helicases) controls.
  - Data pinned to DepMap Public 24Q4 (Figshare DOI 10.25452/figshare.plus.27993248.v1) over newer portal-only releases — see ADR-0008.
- Spec amendments (CLAUDE.md): North Star (target form: MSI-high cancers), Data Release Policy, Reproduction Verdicts vocabulary, Instrument Substitutions rule.

## 2026-08-16 — Data acquisition

- DepMap 24Q4 (5 files, ~434 MB) downloaded; all md5s match Figshare-published values. `data/raw/depmap/depmap-public-24q4/`
- DEMETER2 DRIVE (3 files) downloaded; md5-verified; DRIVE files byte-identical to the v4 Chan cited → RNAi arm has zero data-version delta. `data/raw/demeter2-v6/`
- Chan 2019 Supp Table 1 + Ghandi 2019 Suppl Table 7 vendored (md5-verified; PMC gated by JS proof-of-work, fetched via Playwright): the paper's own MSI labels — eliminates the planned MSIsensor2 label substitution. `data/raw/chan2019-supplements/`, `data/raw/ccle2019-supplements/`
- Schema verification: CRISPRGeneEffect = 1,178 ModelID rows × 17,916 `SYMBOL (entrez)` columns; **RECQL4 absent from the 24Q4 matrix** → one of Chan's four negative controls is UNTESTABLE in the CRISPR arm (reported, not hidden).

## 2026-08-17 — WRN/MSI reproduction executed (run 2026-08-17-wrn-msi-chan2019-001)

- Two-arm `lantern reproduce studies/wrn-msi-chan2019.yaml` on real data. Headline (pre-registered guardrails, mechanical verdicts):
  - CRISPR arm (63 MSI / 727 MSS): WRN **rank 1** by effect; mean diff −0.702 [−0.923, −0.480]; Hedges g −2.39; q=3.8e-5 → REPRODUCED-DIRECTION
  - DRIVE arm: WRN **rank 1**; per-gene n **exactly 34/327 as published**; g −3.09 → REPRODUCED-DIRECTION
  - Per-line DRIVE concordance vs paper's recorded scores: Pearson ≈ 1.0000 → **REPRODUCED-MAGNITUDE**
  - Negative controls clean (BLM/RECQL/RECQL5 all q ≥ 0.21 both arms); RECQL4 UNTESTABLE (arm A) / non-hit (arm B)
  - Honest deltas: RPL22L1 rank 5 vs published 2nd → ATTENUATED; published 412 MSS reproduces as 413 (NO MATCH, flagged); Chronos-vs-CERES per-line r = 0.835 (declared data delta, quantified)
  - Permutations (1000×, seeded): observed 33/44 hits vs null means ≤0.23; lineage-preserving null ~10–12× hotter than naive → lineage confounding quantified
- Adversarial review: 0 blocking findings; reviewer independently recomputed all headline numbers from raw pinned data (incl. 200-iteration permutation cross-check) — exact match. 4 generator fixes applied; final run `2026-08-17-wrn-msi-chan2019-002` byte-identical statistics.
- **Milestone 3 committed as `74b61db`** (258 tests, all gates green). Report in-repo: `docs/research/0001-wrn-msi-reproduction-report.md`.
- **📄 Published report (read me):** https://claude.ai/code/artifact/62fef8dc-bce9-4fc1-b950-93c75c361952
- Final verdicts: WRN top dependency REPRODUCED-DIRECTION (both arms); DRIVE per-line concordance REPRODUCED-MAGNITUDE (r=1.0000); lineage-restricted REPRODUCED-DIRECTION (both arms); RPL22L1-second ATTENUATED (rank 5 by effect); ms-deletion + Behan UNTESTABLE. Reproduction gate for Discovery Mode: **passed**.

## 2026-08-17 — Overnight queue

1. Commit reproduction milestone; publish report artifact (link will appear below).
2. KRAS direction-only stretch benchmark (data already local).
3. DepMap 26Q1 unpinned cross-check (Playwright through portal Turnstile; server-supplied GCS md5s recorded).
4. Discovery Mode groundwork for MSI-high: moderated/covariate statistics ADR, PRISM repurposing dataset verification, GDC/TCGA tumor-validation access. Research in flight.

## 2026-08-17 — Discovery groundwork research landed (4 investigators, all verified-source)

- **Statistics:** covariate-adjusted limma-class route confirmed feasible in Python (inmoose 0.9.1, published; vectorized statsmodels fallback). DepMap's own cdsr_models source verified as limma lmFit+eBayes with covariates; GDSC ANOVA form verified (Y ~ tissue + media + MSI + feature, Type-I SS). BH primary / BY sensitivity. → future ADR-0012.
- **PRISM:** 19Q4 secondary dose-response is pinnable (Figshare 9393293, DOI .v4, CC BY 4.0, 6 files ≈268 MB with md5s). MSI slice: 49 MSI / 495 MSS lines. **Framing correction:** clinical-stage WRN inhibitors exist (VVD-214/RO7589831) — repurposing niche is combinations/resistance-bypass/non-WRN targets, not an empty target space.
- **GDC/TCGA:** open API verified live (DR 46.0, no auth); MSIsensor2 msi_status exposed via open file metadata for COAD/READ/UCEC/STAD; COAD+READ expression = 647 open STAR-counts files (2.73 GB); cBioPortal MANTIS verified as independent second MSI instrument. First tumor study designed.
- **WRN clinical landscape:** six WRN-inhibitor trials verified via ClinicalTrials.gov API (HRO761, VVD-133214, GSK4418959, NDI-219216, EIK1005, FS-207) — **all hasResults=false: zero public clinical efficacy data**; every efficacy claim is cell/animal tier. Resistance literature substantial (on-target helicase-domain mutations; SMARCAL1/MRN loss). **Key caveat:** true biomarker is TA-dinucleotide repeat expansion, not MSI per se (van Wietmarschen 2020). Novelty baseline for Discovery: PELO (2× Nature 2025), DHX9 (ATX-559 trial TERMINATED on AEs — cautionary), RPL22/RPL22L1.
- Dossier: `docs/research/0003-discovery-mode-groundwork.md` (422 lines, all citations carried verbatim with verification marks; 14 proposed milestones).

## 2026-08-17 — DepMap 26Q1 cross-check data acquired (unpinned, per ADR-0008)

- Playwright through the portal Turnstile (cleared first load); signed URLs obtained by replaying the portal's sanctioned download endpoint (302 Location capture), fetched via curl in tmux; header metadata via ranged GET (V2 signatures are GET-bound).
- All 5 files server-verified: local md5 == GCS `x-goog-hash` md5 for every file; sizes match `x-goog-stored-content-length`; generations + canonical paths recorded. `data/raw/depmap/depmap-public-26q1-unpinned/RETRIEVAL.txt` documents everything, incl. that no publisher checksum or version DOI exists for this release.
- Schema findings: 1,208 models × 18,531 genes; **WRN present; RECQL4 (9401) PRESENT — unlike 24Q4**, so the fourth RecQ negative control becomes testable in the 26Q1 cross-check. `OmicsGlobalSignatures.csv` confirmed per-SequencingID with `IsDefaultEntryForModel` filter recovering exactly 1,968 unique models.
- 26Q1 WRN robustness study queued behind the KRAS stretch (both touch `src/lantern/reproduce/`).

## 2026-08-17 — KRAS stretch landed (study 0002, run …-kras-oncogene-addiction-meyers2017-005)

- **KRAS self-dependency REPRODUCED-DIRECTION** (the verdict ceiling — Meyers 2017's claim is qualitative/figure-only): 176 KRAS-mutant vs 1002 WT; mean diff −1.225 Chronos units [−1.331, −1.119]; Hedges g −3.37; q = 2.6e-51; rank 1 by effect AND q (rank reported, never verdicted).
- Lineage honesty: colorectal (34/29) and lung (38/88) internal controls DIRECTION-HOLDS; **pancreatic UNTESTABLE** (44 mutant / 3 WT — below the frozen min-10 floor, as pre-declared; 94% of pancreatic lines are KRAS-mutant). Lineage-preserving permutation null: mean 11.28 hits vs naive ~0 — heavy lineage confounding of the overall hit count, quantified; KRAS's own signal vastly exceeds both nulls.
- Context genes (no published expectation, reported factually): NRAS +0.124 (q=1e-8 but below effect floor — disclosed), HRAS/BRAF null.
- Adversarial review: 0 blocking, 4 minors — all fixed. Notable improvement: **ADR-0012 splits verdict vocabularies** — REPRODUCED-* reserved for published claims; internal controls now use DIRECTION-HOLDS/WEAK/FAILS/UNTESTABLE. (Discovery statistics ADR renumbers to 0013.)
- Committed as study 0002 + ADR-0011 (LANTERN-defined KRAS cohort rule) + ADR-0012. 273 tests green.

## 2026-08-17 — In flight

- PRISM 19Q4 secondary-screen download complete: all 6 files md5-verified vs Figshare-published values (`data/raw/prism-repurposing-19q4/`). Schema confirmed: depmap_id-keyed dose-response with auc/ec50/ic50 + moa/target/smiles/phase inline — joins directly to ModelID.
- 26Q1 WRN robustness study workflow launched: Chan claim re-tested on newest data (published-claim vocabulary), pinned-result stability (internal-control vocabulary), RECQL4 negative-control attempt (present in 26Q1, absent in 24Q4), 24Q4↔26Q1 per-line WRN concordance.
- Execution outcome correction (close-out): the pre-registered "RECQL4 now testable" premise did NOT hold — RECQL4 (9401) is present in the 26Q1 matrix header but carries values for only 74/1208 models (~94% unmeasured), leaving 3 MSI / 31 MSS in-cohort — below the frozen min-10/arm floor. Verdict: **UNTESTABLE** (insufficient_n). 'Present' is not 'measured'; proposal 0004 carries a dated amendment.

## 2026-08-17 — 26Q1 cross-check landed (study 0004, run …-wrn-msi-26q1-crosscheck-009)

- **WRN holds on the newest data**: chan-wrn-top-26q1 REPRODUCED-DIRECTION — rank 1 by effect (64 MSI / 729 MSS), mean diff −0.770, g −2.34, q 3.9e-05. Internal controls DIRECTION-HOLDS: effect within the pre-registered ±50% tolerance of the pinned −0.702; cross-release per-line WRN concordance r = 0.9923 (n = 1,177 shared models). BLM/RECQL/RECQL5 REPRODUCED-DIRECTION (non-selective, as published).
- Label-coverage honesty: 415/1,208 matrix models are post-2019 lines with no Chan label — excluded and counted, never folded into MSS.
- Adversarial review: 0 blocking (1 major + 4 documentation-level, all fixed); reviewer recomputed every attacked number from the raw CSVs/xlsx with independent code — exact match; independent seeded permutations consistent. Committed; 299 tests green.
- The pinned anchor (study 0001) now has corroboration on three axes: independent technology (DRIVE RNAi), independent data release (26Q1), and per-line magnitude (Supp-Table concordance).

## 2026-08-17 — Literature-subsystem groundwork landed (3 investigators)

- **Models (all HF-API/results-repo verified, no weights downloaded):** Qwen3-Embedding-0.6B primary (Apache-2.0, 32k ctx, MTEB-verified from the official results repo) + MedCPT as biomedical recall arm + Qwen3-Reranker-0.6B, served via sentence-transformers (vLLM optional batch path). TEI rejected on verified grounds. Biomedical-specialist embedder lineage found stale (nothing post-2024). torch 2.13 wheels align with the CUDA-13 driver, no nvcc needed.
- **Corpus (all API-measured):** Europe PMC primary spine — CORE MSI×dependency corpus = 2,166 records (measured), DRUG layer 5,719, TUMOR layer flagged too loose to ingest as-queried. Licensing three-way split documented from provider terms. **Deadline found: PMC OA change feed retires ≥2026-08-24** → incremental sync designed on UPDATE_DATE/EDAT windows instead.
- **Architecture:** three record types at three authority levels (verbatim SourceRecord → Claim with mandatory source_id + verbatim-quote validation → StanceRecord as LLM-assisted artifact with model/prompt-hash/seed/human-review status). Novelty outcomes: KNOWN-BASELINE / KNOWN-LITERATURE / NOVELTY-CHECKED-NEGATIVE(scope recorded) / NOVELTY-AMBIGUOUS-SYMBOL / NOVELTY-CHECK-FAILED. Storage: plain Parquet + DuckDB brute force (measured 0.45–0.79 s over 50k×768 — no VSS extension, offline-clean). **Phasing: M-L1..L4 ship with ZERO LLM (citation custody before the component that can fabricate); LLM review stage + 5090 semantic channel follow, the latter gated on measured recall delta.**
- **Compute plan (final; local-first per Kenneth):** primary semantic channel = **Qwen3-Embedding-8B locally on the RTX 5090** (strongest verified Apache model; corpus small enough that the upgrade costs minutes; ~15 GB of 32 GB) + **local Qwen3-Reranker** beside it (0.6B verified; 4B/8B metadata-verified at implementation before pinning). Overlord endpoints (verified via SSH: 8557 TEI Qwen3-Embedding-0.6B, 8558 TEI bge-reranker-v2-m3) are optional fallback/comparators only — nothing load-bearing. Extraction/classification deliberately remote on Overlord 8556 (vLLM Qwen3.5-35B) to keep the 5090 clear. Index-separation rule: embeddings are model-bound — 4096-dim (8B) and 1024-dim (0.6B) tables never mix; model ID recorded in every embedding Parquet. All endpoints env-configured, fixture-gated, provenance-stamped; local CPU is the last-rung fallback.
- Dossier being written → `docs/research/0006-literature-subsystem-groundwork.md`. Implementation workflow queued behind Discovery v1 (src collision).

## 2026-08-17 — Discovery Mode v1 launched

- Reproduction gate held three times over (0001 pinned two-arm, 0002 KRAS, 0004 newest-data robustness). Discovery implementation workflow starting: ADR-0013 moderated covariate statistics (inmoose lmFit/eBayes + lineage covariates, statsmodels cross-check, BH primary/BY sensitivity), PRISM 19Q4 adapter, `lantern discover` pipeline with hypothesis cards (evidence_tier enum), first covariate-adjusted MSI-high scan on the pinned 24Q4 anchor (both arms) + PRISM drug-sensitivity mapping — novelty-checked against the dossier baseline (WRN, RPL22L1, PELO, DHX9, RPL22), with that baseline's limits declared.

## 2026-08-17 — Discovery Mode v1 implemented (`lantern discover`)

- **New package `src/lantern/discover/`**: `DiscoveryConfig` (pydantic, YAML-loaded), stages, hypothesis cards, pipeline. `lantern discover <study.yaml>` + `--list`; run directory via `RunManager`; `results/discovery.json` (schema_version 1) + `report.md` rendered from the same payload. `ADR-0014` records the scoring/novelty decisions.
- **Statistics**: per arm, the ADR-0013 lineage-adjusted moderated scan AND study 0001's naive Welch scan run on the SAME pre-registered family (the coverage-guardrail-passing genes), so the **moderated-vs-naive delta is a reported result** — which associations lineage adjustment reveals and which it removes.
- **Reuse over reinvention**: cohorts come from the reproduce ledger (`build_label_table` / `map_labels_to_model_ids` / `build_matrix_cohort`), the naive scan from `scan_arm`, the import-or-reuse helper from the reproduce pipeline (renamed `ensure_imported`). Markdown primitives extracted to `reports/markdown.py`; verified the reproduction renderer's output is byte-identical to HEAD for every committed payload.
- **Integrity, made mechanical rather than editorial**: four evidence layers with three states (PRESENT / ABSENT / **NOT-MEASURED**, so an unmeasured layer can never read as a null result); score = COUNT of present layers, `confidence` a mechanical restatement of it, `selectivity_score` deliberately `null`; `nominal_biomarker` vs `mechanistic_determinant` as separate card fields (dossier §5.5); `evidence_tier` on every citation with `trial_registry_record` separated from `clinical_trial_result`; novelty scope string enforced at config load, so a non-baseline candidate is `UNCHECKED-NOVEL` = *not checked*, never "novel". **No verdict vocabulary anywhere** — a regression test asserts its absence from `report.md` and `discovery.json`.
- **Frozen before execution** in `studies/msi-high-discovery-001.yaml`: study 0001's floors reused verbatim for the dependency arms; the PRISM AUC floor pre-registered at 0.1 with a recorded derivation from the README's DMSO-normalized viability scale (1.0 = no effect, 0 = complete kill), computed before any MSI-vs-MSS AUC statistic; HTS002 screen choice logged with the README's contrary MTS010 recommendation recorded, not reconciled.
- **Runtime measurement that shaped a decision**: the pinned inmoose `lmFit` falls back to per-gene fitting whenever any value is missing (measured 5.85–6.19 ms/gene; ~105 s for a full 17.2k-gene CRISPR scan), so a full-family moderated permutation null at 1000 iterations would cost ~29 h/arm. The moderated null therefore runs on a seeded, frozen 500-gene subsample of the same family with the observed count recomputed on that identical subsample; the 1000-iteration naive null is retained on the full family. Recorded in the YAML and the report, not hidden.
- 373 tests green (29 new, synthetic fixtures only), ruff + mypy strict clean, reproduce studies unaffected.

## 2026-08-17 — Discovery Mode v1 LANDED (run 2026-08-17-msi-high-discovery-012)

- **LANTERN's first candidate slate for MSI-high cancers** (moderated lineage-adjusted scans on pinned 24Q4, both arms + PRISM; frozen guardrails sha aed0f4e0…, seed 20190411): 15 candidates. Baseline genes correctly KNOWN (WRN, RPL22L1, PELO, DHX9). Lead UNCHECKED-NOVEL candidates: **RNPC3** and **TRNAU1AP** (three evidence dimensions each), WDR74/HSD17B10 (CRISPR+RNAi). BY-sensitivity disclosed: DHX9, CDAN1, ESPL1, MRPL33 fail at BY 0.05. Candidate funnel rendered in full (28 moderated hits → 9 direction-discordant removed → 4 disqualified → 15 carded).
- **Lineage adjustment as a result**: CRISPR 33→28 hits, DRIVE 44→32; PRISM 11 naive compound hits → 7 effect-attenuated (the lineage-confounding signature) + 4 lost-on-precision; 0 MSI-selective compounds at frozen floors (honest negative; MDM2's measured-and-negative result preserved).
- **Infrastructure hardened through failure**: two API-outage supervisor deaths survived with zero recomputation (checkpoint/resume + review recovered verbatim from failed structured-output attempts); permutation stage now checkpointed + progress-logged; rank-deficient designs re-levelled (0 exclusions, exact FDR denominators printed); dossier's WRN regression gate now a frozen halt-on-failure YAML block (PASSED, rank 1 both arms).
- **Two genuine inmoose 0.9.1 eBayes bugs found and shimmed** (infinite df_prior crash; in-place df mutation clobbering CIs) — documented, value-preserving, unit-tested; worth reporting upstream.
- Adversarial review: 13 findings (2 blocking) recovered and all applied; independent recomputation matched to 1e-10. Final battery: 382 tests, 82/82 traceability checks, byte-identical re-renders of reports 0001/0002/0004. Report: `docs/research/0005-msi-high-discovery-001-report.md`.
- Residuals recorded: study-YAML-committed-before-run needs the coordinator commit (done in this commit — future runs will find it pre-committed); checkpoint-reload deferred pending a run-resume ADR.

## 2026-08-17 — LLM client decision (for the literature implementation ADR)

- **pydantic-ai** (pinned, verified at implementation) as the LLM client for the Overlord/Qwen extraction and stance-classification stages: extraction targets are the pipeline's own pydantic v2 models; validation-retry client-side plus vLLM guided/structured decoding server-side (defense in depth against exactly the malformed-structured-output failure observed in today's review agent). Wrapped behind `lantern.agents` which owns provenance stamping (model id, endpoint, prompt hash, seed, framework version) and keeps the framework swappable. Alternatives (raw openai SDK, instructor, heavyweight frameworks) to be recorded in the ADR with revisit criteria.

## 2026-08-17 — Discovery v1 adversarial review applied; re-run as `…-msi-high-discovery-012`

Two blocking findings, six major, five minor. Generators fixed, never artifacts; run 011 superseded by a fresh **012** on identical frozen guardrails.

- **The family is now genuinely identical between the two statistics.** Run 011's moderated scan silently dropped 425 CRISPR genes and 147 PRISM compounds as `design_rank_deficient` — almost all of them merely lacking one *unobserved lineage level* — so BH ran over 17,205/1,000 while the report printed 17,630/1,147, and two never-fit compounds were reported as "removed by lineage adjustment". The scan now **re-levels** such genes (drop the unobservable covariate columns, fit the same model on the estimable remainder) and only excludes a genuinely non-estimable biomarker term. Result on 012: **0 exclusions in all three arms** (re-levelled 425 / 0 / 147), the BH/BY denominator equals the family, and it is printed beside every q. Independent cross-check: the reviewer's manual refit of `BRD-K01773560` (coef −0.1866, p 4.4e-4) matches the pipeline's re-levelled fit (−0.1866, p 4.2e-4) — and its adjusted effect is *larger* than the naive one, so the delta lists now split naive-only genes into **effect-attenuated** (the lineage-confounding signature) and **not attenuated** (lost significance on precision, not on effect) instead of asserting one story for both.
- **Every hit is accounted for.** 28 CRISPR moderated hits → 9 **direction-discordant** (positive coefficient; listed with statistics as negative evidence, previously invisible) → 19 → 4 disqualified by the frozen support rule → **15 cards**. The funnel is in `discovery.json` and the report.
- **The layer count now counts independent measurements only.** `lineage_robustness` compares two statistics on the *same* data, cohort and arm — and this study's own calibration argues one of them is confounded — so it is displayed on every card as an annotation and never counted (`evidence-layers-N-of-3`). DHX9 (RNAi-corroborated, xenograft-validated in the literature) rises 10th → **5th**; ESPL1/PRPF39/EARS2, which scored only on agreement with the naive statistic, fall.
- **The pre-registered BY sensitivity now has a stated result**: 4 of 15 candidates meet BH but not BY at 0.05 (ESPL1, DHX9, CDAN1, MRPL33), in the section header, in `discovery.json`, and inline on each card's layer table.
- **The dossier's regression gate exists as an artifact.** `regression_gate` in the study YAML, evaluated before candidates, halting on failure: WRN is rank 1 by q and by |effect| in both arms after lineage adjustment (crispr −0.677/3.6e-46, drive −0.865/3.6e-30). A gate that leaves no artifact cannot fail a future run.
- **Permutation tables report the metric the claim rests on.** `mean_n_significant` added beside `mean_n_hits`, precision raised to 4 dp (011 rendered 0.016 and 0.024 both as "0.02", hiding a DRIVE inversion), and a per-arm sentence states the comparison *including* inversions rather than asserting a cooler moderated null.
- **Artifacts an auditor can open**: a second per-arm Parquet holds the full naive scan over every matrix column with its exclusion reason (the family table cannot, and the old "nothing is dropped" sentence pointed at an in-memory object); per-arm scan tables and per-arm calibration JSON are checkpointed into `intermediate/` as they are produced, with progress logged every 50 permutations; the drug layer is evaluated for *disqualified* genes too, so MDM2's measured-and-negative PRISM result survives its disqualification.
- **Two declarations that were missing.** The PRISM statistic is a declared substitution of the dossier's §3.5 rank-based test (moderated-t on raw AUC; rationale and consequences frozen in the YAML, Cliff's delta recorded as an ABSENT analysis). And every run now records its own **pre-registration status** as data: the study YAML was untracked when the run consumed it, so the report says `UNCOMMITTED` and states that the sha256 proves which file ran, not that it predates the results.
- Statistics unchanged where they should be: the moderated fit was refactored to one eBayes over the single biomarker column so per-gene designs may differ, and every hand-computed and OLS-identity test passes unchanged.
- 382 tests green (ruff + mypy strict clean); reproduction reports 0001/0002/0004 still re-render byte-identically from their committed payloads.

## 2026-08-17 — Discovery slate published; literature workflow in flight

- **🧭 Published candidate slate (read me):** https://claude.ai/code/artifact/0f607b2f-c62a-4b94-a95e-292ef67287c6
- Literature subsystem workflow (M-L1..L4, zero-LLM by design) launched: evidence-card custody, real Europe PMC corpus ingest (CORE ~2,166 records), seeded WRN card set, lexical novelty checker — ending with a real `lantern literature check` over the 15 discovery candidates. ADRs 0014–0016 (card schema; corpus storage; pydantic-ai LLM strategy for M-L5) authored inside it.

## 2026-08-17 — Public release

- **LANTERN is public: https://github.com/mscrnt/lantern** (Apache-2.0, CITATION.cff). Fresh-start release commit `e618b7d` built from HEAD's tree via commit-tree — full local history stays private; no internal addresses anywhere in public history (scrub verified against HEAD).
- Publishing flow going forward: after each local milestone commit, snapshot HEAD's tree onto the `public` branch (`git commit-tree <tree> -p public`) and push — public continuity without exposing local WIP history.

## 2026-08-17 — Literature subsystem M-L1..L4 LANDED (run 2026-08-17-literature-check-016)

- **The novelty verdicts are in — all 11 UNCHECKED-NOVEL candidates → NOVELTY-CHECKED-NEGATIVE**: RNPC3, TRNAU1AP, WDR74, HSD17B10, CDAN1, ESPL1, PRPF39, EARS2, PDS5A, RPS23, MRPL33. Zero hits in both the local 3,277-record corpus and live Europe PMC fielded probes; every verdict carries its full recorded scope (87+87 queries, verbatim strings, databases, hit counts, ambiguity probes, the alias-gap declaration, and the absence sentence: absence of retrieved evidence within recorded scope, NOT evidence of novelty — lexical-only, semantic channel pending M-L6).
- Checker self-validation: with the baseline disabled, all 4 known genes flip to KNOWN-LITERATURE (WRN 116 local hits/13 cards) and all 11 others stay negative — perfect separation.
- Real corpus ingested (release 2026-08-17-2): CORE 2,377 + drug-baseline 1,321 + seed-supplement → 3,277 unified sources, 474 MB raw custody with sha256 sidecars; corpus drift vs dossier reference recorded (+9.8%; the dossier never preserved its literal query string — v1 is a frozen reconstruction). Chan 2019's own fullTextXML 404 reproduced and stored as data.
- 18 seeded WRN-program evidence cards (incl. the MUS81-vs-MRN conflict recorded as two sides, VVD identity held apart as identity_unverified, preprints/review mechanically tiered). Adversarial review: 13 findings (1 blocking — verbatim abstract text embedded in seed.py, a licensing violation caught by our own enforcement; replaced with offset+sha256 QuoteRefs; history audit: never published). 564 tests; ADRs 0015/0016/0017.
- Study record: `docs/research/0007-literature-check-001.md`. Next: M-L5..L7 (Overlord extraction via pydantic-ai + guided decoding; Qwen3-Embedding-8B semantic channel on the 5090, gated on measured recall delta vs this lexical baseline).

## 2026-08-17 — M-L5 pre-flight: empirical LLM findings (measured, not assumed)

Probed the Overlord vLLM endpoint directly before designing the extraction stage. Three findings that change ADR-0016:

1. **`enable_thinking: false` is MANDATORY.** Qwen3.5-35B-A3B is a reasoning model; with thinking enabled it produced 10,135 chars of reasoning and hit `finish_reason: length` at 2,500 tokens **without ever emitting the answer** (twice, at 400 and 2,500 token budgets). With `chat_template_kwargs: {"enable_thinking": false}` the same request finished in 69–94 completion tokens with valid schema-conformant JSON. Batch extraction is not viable with thinking on.
2. **vLLM JSON-schema guided decoding works** (`response_format: {type: json_schema, strict: true}`) — every response validated against the schema on the first attempt. This is the server-side half of the defense-in-depth plan; pydantic-ai supplies the client-side half.
3. **Prompt specification is the accuracy lever, and the naive failure was the dangerous one.** With a naive prompt, the model classified a passage stating "experiments were performed in cultured human cell lines" as `human_observational` — upgrading cell-culture evidence to human evidence, exactly the error the CLAUDE.md evidence hierarchy exists to prevent. With the enum semantics spelled out (including the explicit rule "a human-derived cell line is cell_culture, never human_observational"), accuracy was **5/5** across cell-line / xenograft / patient-cohort / phase-I-trial / review passages, 62–91 completion tokens each.

Consequence for the design: the five hand-labelled probe cases become the seed of the M-L5 extraction fixture gate, with the human-cell-line case retained as its key discriminator. Mechanical tiering (metadata-derived) remains authoritative per ADR-0017; LLM tier proposals stay advisory and gated.

## 2026-08-17 — M-L5 LANDED: LLM extraction stage + fixture gate (first LLM in the pipeline)

- **The gate PASSED against the live endpoint** on 23 hand-labelled cases (5 synthetic probes + 18 real corpus passages from release `2026-08-17-2`), thresholds frozen in code *before* the model saw the extended set: experimental_system **0.80** (16/20, threshold ≥0.80), cell-culture→human upgrades **0** (zero tolerance), subject_gene **0.905**, stance **0.957**, false-support on hard negatives **0.00** (0/6), claim-quote validation **1.00 (37/37)**. Record: `docs/research/0008-ml5-extraction-gate.md`; ADR-0016 revised in place with every measurement.
- **Errors all point the safe way.** All four experimental-system misses were *downgrades*; zero upgrades. Both upgrade traps resisted — the paper announcing an ongoing trial answered `animal` not `clinical_trial`, and "patient-derived xenograft" answered `animal` not `human_observational`. Not one fabricated quote in 37 proposals.
- **The gate earned its keep immediately.** A prompt revision that raised subject-gene accuracy 0.81→0.952 *dropped* experimental_system 0.80→0.75 and failed the threshold. It was NOT shipped: the prompt reverted to v1 and only the wire-format half (the model returning the literal string `"null"`) was fixed in code. Pre-registration is what made that call possible.
- **Measured: temperature 0 + fixed seed is nearly, not fully, reproducible.** Three identical runs agreed on 22/23 cases; one stance flipped (`unrelated`/`unrelated`/`supports`) — ≈0.9% of observed fields. This trips ADR-0016's own revisit criterion, so a single stance is now explicitly *one observation*, not a measurement; n-sample agreement is deferred with this as its trigger.
- Pinned `pydantic-ai-slim[openai]==2.31.1` (26 packages, no torch) after verifying at the **wire level** that it targets a custom base_url, emits `response_format: json_schema strict:true`, and passes `chat_template_kwargs` — so the raw-`openai`-SDK fallback was not needed. `enable_thinking: false` is forced by the wrapper and unswitchable: without it the model burns its whole budget reasoning and returns nothing (reproduced).
- Built: `src/lantern/agents/` (the only module allowed to touch an LLM — config/prompts/client/errors, provenance stamp on every call, typed degradation) and `src/lantern/literature/extraction.py` (extraction + stance; LLM output only ever *proposes* a span, which must pass the existing four-layer verbatim binding or be discarded and counted, never repaired). Endpoint hosts are recorded only as `host-<sha256[:12]>` so no artifact can leak a private address. Env vars renamed to `LANTERN_LLM_BASE_URL` / `LANTERN_LLM_MODEL` / `LANTERN_LLM_TIMEOUT_S`.
- 612 tests green offline (gate deselected by default *and* self-skipping); ruff + `mypy --strict` clean. **Nothing persisted, nothing wired into Discovery Mode** — that is M-L7. No tier changed, no novelty outcome changed, no stance reviewed.
