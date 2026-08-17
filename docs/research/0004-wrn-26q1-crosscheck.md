# Robustness proposal 0004 — WRN/MSI on DepMap 26Q1 (UNPINNED cross-check)

- **Study slug:** `wrn-msi-26q1-crosscheck` (`studies/wrn-msi-26q1-crosscheck.yaml`)
- **Document type:** short pre-registration for a ROBUSTNESS CHECK — not a new
  reproduction benchmark and not a discovery study
- **Status:** proposed; analysis not yet executed
- **Date:** 2026-08-17
- **Data track:** **UNPINNED CROSS-CHECK** per
  [ADR-0008](../adr/0008-data-release-pinning.md) Track 2 — this study is
  anchored to an unpinnable source and CORROBORATES but never replaces the
  pinned anchor
- **Anchor under test:** study [0001](0001-wrn-msi-reproduction.md)
  (Chan et al. 2019 WRN/MSI), pinned run `2026-08-17-wrn-msi-chan2019-002`,
  seed `20190411`, commit `74b61db`
- **Verdicts:** none yet; assigned only after execution, mechanically, from
  the two vocabularies below

Everything cited here was verified in the dossiers of studies
[0001](0001-wrn-msi-reproduction.md) and [0003](0003-discovery-mode-groundwork.md)
or recorded in the 26Q1 acquisition record; nothing is cited from memory.
Guardrails and verdict criteria are frozen before any statistic is computed.
**If WRN does not hold on 26Q1, that is the finding and it is reported** — a
DISCORDANT robustness check would be scientifically important, not a failure.

---

## 1. Purpose

Two questions, both about *existing* claims — this study makes no new
biological claims:

1. **Does the pinned result hold on the newest data?** Study 0001 reproduced
   Chan et al. 2019's headline claim (WRN as the top preferential MSI
   dependency) on the pinned DepMap Public 24Q4 anchor: CRISPR arm
   REPRODUCED-DIRECTION, rank-by-effect 1, mean difference −0.702 (n 63/727).
   ADR-0008 explicitly reserves newest-data releases for exactly this kind of
   corroboration.
2. **Close a known gap.** RECQL4 — one of Chan's four RecQ-helicase negative
   controls — was **UNTESTABLE** in the pinned CRISPR arm (absent from the
   24Q4 `CRISPRGeneEffect.csv` gene columns, verified in study 0001). The
   26Q1 matrix carries `RECQL4 (9401)` (verified at acquisition), so the
   fourth negative control becomes testable for the first time.

**Amendment, 2026-08-17 (post-execution; criteria unchanged).** The
pre-registered premise above — and the "(newly testable)" label on the
`recql4-negative-control-26q1` target in §5 — did **not** hold when the run
executed: `RECQL4 (9401)` is present in the 26Q1 matrix *header* but carries
values for only **74/1208 models** (~94 % unmeasured; 'present' is not
'measured'), a matrix-coverage failure mode this proposal's `UNVERIFIED`
register (§9) never anticipated. In-cohort coverage was 3 MSI / 31 MSS —
below the frozen minimum of 10 models per arm — so the verdict is
**UNTESTABLE** (`insufficient_n`), exactly as the frozen branch logic
prescribes. No guardrail, threshold, or verdict criterion was touched; the
gap this study set out to close remains open.

## 2. Data (already on disk, server-verified)

DepMap Public 26Q1 is portal-only: **no version DOI, no stable auth-free
URLs, no publisher-published checksums** (ADR-0008 records the investigation).
Five files were acquired 2026-08-17 through the sanctioned portal endpoint;
for every file the local md5 matches the server-supplied GCS value
(`etag` == `x-goog-hash` md5) — *server-etag-verified, not
publisher-published*. Full record with canonical object paths, generations and
sha256s: `data/raw/depmap/depmap-public-26q1-unpinned/RETRIEVAL.txt`.

| File | Bytes | Server md5 (etag-verified) | Role |
|---|---|---|---|
| `CRISPRGeneEffect.csv` | 440,646,050 | `e4f75f92348388459c91401d20a9724e` | Chronos gene effect; 1,208 ModelID rows × 18,531 `SYMBOL (entrez)` columns (verified); WRN (7486) and **RECQL4 (9401) present** |
| `Model.csv` | 697,455 | `a15d75dffcc5219111ca39598948df9a` | ModelID ↔ CCLEName bridge; `OncotreeLineage` |
| `OmicsGlobalSignatures.csv` | 328,507 | `70795931333b44e188773c9097fb5c0d` | MSIScore carrier, keyed per `SequencingID`; `IsDefaultEntryForModel == "Yes"` recovers exactly 1,968 unique ModelIDs (verified) |
| `OmicsProfiles.csv` | 671,558 | `5943032f3359af5894c30523ca32f2a8` | Profile metadata (acquisition completeness) |
| `README.txt` | 47,292 | `21469e5912e9deb841d0356c65a491da` | Release documentation (first line confirms "DepMap Public 26Q1") |

Adapter: `depmap-26q1-unpinned` — second release entry of the depmap adapter
family. Its manifest embeds the values above with their provenance note; its
`download()` **raises by design** (signed URLs expire ~24 h; files must
pre-exist per the ADR-0008 acquisition procedure); `import_data()` writes
`data/processed/depmap/26q1-unpinned/` with the default-entry filter applied
to the signatures table **and the unfiltered table preserved**.

## 3. Labels — identical original instrument as study 0001

Cohorts are defined by Chan et al. 2019 Supplementary Table 1 `CCLE_MSI`
(md5-verified vendored copy; see study 0001 §4), joined Ghandi `depMapID` →
26Q1 `ModelID` with CCLEName validation, stale-ID exclusion, and
indeterminate/NA excluded with counts. **No substitution.**

- **Label coverage will shrink relative to the matrix**: 26Q1 carries many
  post-2019 lines with no `CCLE_MSI` label. These are EXCLUDED-UNLABELED and
  the count is reported **prominently** in cohort construction (a dedicated
  ledger step; declared as a scope delta).
- **MSIsensor2-class `MSIScore`** from `OmicsGlobalSignatures.csv`
  (default-entry filter) is the cross-check instrument at cutoffs 10/20/30 —
  **never cohort-defining** (ADR-0009 demotion carried over).

## 4. Design, deltas, statistics

Single arm (CRISPR). The DRIVE side of Chan's two-screen claim has no 26Q1
counterpart and is **not** re-run; study 0001's pinned Arm B result (zero
data delta) stands. All deltas are declared in the study YAML and rendered
immediately after the claim: data-version (18Q4 CERES → 26Q1 Chronos;
24Q4 → 26Q1 Chronos re-fit), statistic (Welch+BH vs limma; guardrail-filtered
BH family), scope (single arm; label-coverage shrink).

Statistics are the **identical frozen machinery and guardrails** of studies
0001/0002: genome-wide Welch + BH; min 10 models/arm; ≤20 % missing per arm;
hit = q < 0.05 AND |mean diff| ≥ 0.2; effect-first primary ranking; 1000
seeded label permutations, naive and lineage-preserving; lineage tables;
lineage-restricted pre-specified family (now including RECQL4). Seed:
**20260317**. Report-only per-line concordance vs Chan's published
`CRISPR_WRN_CERES` column quantifies the published-data delta (no halt — no
same-data-version pairing exists in this study).

## 5. Verdict targets — two vocabularies (ADR-0012)

**Published-claim targets** (REPRODUCED-* vocabulary):

| Target | Mechanical criterion (frozen) |
|---|---|
| `chan-wrn-top-26q1` | REPRODUCED-DIRECTION if WRN is rank 1 by the pre-registered effect ranking among hits with negative mean difference; ATTENUATED if direction matches and q < 0.05; else DISCORDANT; UNTESTABLE if absent/untested |
| `recql4-negative-control-26q1` (newly testable) | REPRODUCED-DIRECTION if RECQL4 is NOT a hit (q ≥ 0.05 OR \|mean diff\| < 0.2); DISCORDANT if it IS a hit |
| `blm-` / `recql-` / `recql5-negative-control-26q1` | Chan's family statement re-checked under the same criterion |

**Internal-control targets** (DIRECTION-HOLDS vocabulary — LANTERN vs
LANTERN's own pinned results; can never read as reproductions):

| Target | Mechanical criterion (frozen) |
|---|---|
| `pinned-result-stability` | DIRECTION-HOLDS if WRN's 26Q1 mean difference is within ±50 % of the pinned 24Q4 value (−0.702) AND rank 1; DIRECTION-WEAK if rank ≤ 5 with negative direction; else DIRECTION-FAILS |
| `per-line-wrn-concordance-24q4-26q1` | Pearson r of per-line WRN scores across releases on shared ModelIDs, against LANTERN's own 24Q4 processed Parquet (deterministic, on disk). r and n reported; DIRECTION-HOLDS at r ≥ 0.90, DIRECTION-WEAK at r ≥ 0.70, UNTESTABLE below 100 shared lines. **No halt gate**; expected high but NOT 1.0 (Chronos re-fit on more lines) |

The ±50 % tolerance, the rank ≤ 5 weak branch, and the 0.90/0.70/100
concordance floors are **LANTERN-chosen pre-registered values**, declared as
such in the study's limitations — there are no published criteria for them.

## 6. Framing rules

- Every report surface carries the **UNPINNED CROSS-CHECK** banner near the
  top (enforced at study-load time; ADR-0008 wording).
- This study **corroborates but never replaces** the pinned anchor. Whatever
  it reports, run `2026-08-17-wrn-msi-chan2019-002` remains the reproduction
  of record; a DISCORDANT outcome is a stability finding to investigate.
- Outputs are stability findings about existing claims — no new biological
  claims, no clinical statements of any kind.

## 7. Reproduction

```bash
lantern reproduce studies/wrn-msi-26q1-crosscheck.yaml
```

The executed run's report is to be committed as
`docs/research/0004-wrn-26q1-crosscheck-report.md`.

## 8. Citations

All previously verified — no new literature is introduced by this robustness
study:

| Ref | Where verified |
|---|---|
| Chan EM et al., *Nature* 568:551–556, 2019 (DOI `10.1038/s41586-019-1102-x`, PMID 30971823, PMCID PMC6580861) | Study 0001 dossier, <https://pmc.ncbi.nlm.nih.gov/articles/PMC6580861/> |
| Ghandi M et al., *Nature* 569:503–508, 2019 (PMCID PMC6697103; Suppl. Table 7 MSI calls) | Study 0001 dossier |
| DepMap Public 24Q4, Figshare 27993248, DOI `10.25452/figshare.plus.27993248.v1` (the pinned anchor / cross-release reference) | Study 0001 dossier |
| DepMap Public 26Q1, DepMap portal (portal-only; no DOI) | Acquisition record `data/raw/depmap/depmap-public-26q1-unpinned/RETRIEVAL.txt` (server-etag-verified, 2026-08-17); pinnability investigation in [ADR-0008](../adr/0008-data-release-pinning.md) |
| Pinned WRN/MSI result (mean diff −0.702, rank 1, CRISPR arm) | Run `2026-08-17-wrn-msi-chan2019-002` `results/reproduction.json`; summarized in [0003](0003-discovery-mode-groundwork.md) §1 |

## 9. `UNVERIFIED` register

- **All LANTERN 26Q1 cohort sizes and statistics** — nothing has been
  computed yet; every number above about 26Q1 content is from the acquisition
  record, not from a LANTERN pipeline run.
- **The expected label-coverage shrink** — expected from release growth,
  measured only when the run executes (the EXCLUDED-UNLABELED count).
- **Cross-release concordance magnitude** — expected high but not 1.0;
  measured by the run.

## 10. Safety boundary

This robustness check re-tests a computational cell-line dependency
association on newer data. It supports no statement about clinical efficacy,
dosing, safety, or treatment, and it is not medical advice.
