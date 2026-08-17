# ADR-0008: Data release pinning — a two-track policy

- **Status:** Accepted
- **Date:** 2026-08-16

## Context

LANTERN's provenance contract ([ADR-0004](0004-provenance-model.md)) requires
every dataset import to record a release, a URL or identifier, and a checksum,
and requires every derived artifact to chain back to those records. A
reproduction study additionally requires that a reader can obtain *the same
bytes we analysed*, years later, without our help.

The DepMap release landscape makes that harder than it sounds. Verified during
the WRN/MSI investigation:

- **DepMap Public 24Q4** (Figshare article 27993248, published 2024-12-10) is
  the **last full release mirrored on Figshare**. It has a version DOI
  (`10.25452/figshare.plus.27993248.v1`), CC BY 4.0 licensing, stable
  auth-free `ndownloader.figshare.com` URLs, and publisher-supplied md5s for
  every file. A Figshare search over the release lineage (18Q3 … 24Q4)
  confirms the series stops there; searches for "DepMap 25Q2" and
  "DepMap 25Q4" return zero results.
- Broad staff stated on the DepMap forum (2025-08-18): *"No, at this time, the
  plan moving forward is to release DepMap data directly on the DepMap portal
  without hosting it on figshare."*
  (<https://forum.depmap.org/t/availability-of-depmap-25q2-on-figshare/4424>)
- **26Q1** (the newest release, `isLatest: true` on the portal) is therefore
  portal-only. Every `/portal/*` route — HTML pages *and* JSON APIs — sits
  behind an application-level Cloudflare Turnstile gate that FlareSolverr
  cannot pass. A Turnstile-passed session 302-redirects to **signed Google
  Cloud Storage URLs valid ~24 h**; the unsigned object path returns 403. The
  portal's own download payload carries **no md5 field** and only
  human-readable size strings ("440.6 MB").
- The only public-DOI 26Q1 CRISPR artifact is a five-file "Chronos parameters
  (Public 26Q1)" Figshare item (`10.6084/m9.figshare.31660582.v2`) with no
  `Model.csv`, no Omics files and no README. Its `gene_effect.csv`
  (413,544,937 B) is **not** byte-identical to the portal's
  `CRISPRGeneEffect.csv` (440,646,050 B), and its relationship to the portal
  matrix is UNVERIFIED.
- 26Q1 *is* well-checksummed if fetched properly: ranged GETs on the signed
  URLs return `x-goog-stored-content-length`, an `etag` equal to the hex of
  `x-goog-hash: md5=…`, and an `x-goog-generation` object-version pin — i.e.
  **server-supplied** md5s, which are stronger evidence than locally computed
  ones.
- Newer releases also change file shape: 24Q4's model-keyed
  `OmicsSignatures.csv` becomes `OmicsGlobalSignatures.csv` in later releases,
  keyed per `SequencingID` and requiring an `IsDefaultEntryForModel == "Yes"`
  filter to recover one row per model.

Choosing "always newest" would forfeit pinnability. Choosing "always Figshare"
would freeze LANTERN at 24Q4 forever and forgo real new data. Neither extreme
is honest.

## Decision

LANTERN operates **two data tracks**, both legitimate, never conflated. This
ADR is the mechanism behind the Data Release Policy section of `CLAUDE.md`.

### Track 1 — Pinned anchors

A release qualifies as a **pinned anchor** only when it has all three of:

1. a version DOI (or equivalent immutable identifier),
2. stable, auth-free download URLs,
3. publisher-supplied checksums.

**Reproduction studies, and any result LANTERN stakes credibility on, must
anchor to a pinned release — even when newer unpinnable data exists.**

Current anchors:

| Anchor | Identifier | Licence |
|---|---|---|
| DepMap Public 24Q4 | Figshare 27993248, DOI `10.25452/figshare.plus.27993248.v1` | CC BY 4.0 |
| DEMETER2 v6 (DRIVE files) | Figshare 6025238, DOI `10.6084/m9.figshare.6025238.v6` | CC BY 4.0 |

Provenance for an anchored import records, together: the release label, the
article ID, the **version** DOI, each file ID, the `ndownloader` URL, the
publisher md5, the locally recomputed md5 and sha256, the byte size, and the
retrieval timestamp. Redirect targets (signed S3 URLs, ~10 s validity) are
**never** pinned — only the stable `ndownloader` URL.

### Track 2 — Newest-data cross-checks

Portal-only or otherwise unpinnable releases may be used for **discovery and
corroboration**, never as the anchor of a reproduction. Their provenance
records must carry:

- the canonical object path (e.g.
  `downloads-by-canonical-id/26q1-public-3b44.1/CRISPRGeneEffect.csv`), not
  the expiring signed URL;
- the **server-supplied** md5 (GCS `etag` / `x-goog-hash`) plus a locally
  recomputed one;
- `x-goog-generation` and `last-modified` where available;
- an explicit flag that the result is anchored to an **unpinnable** source.

For the WRN/MSI study specifically: 24Q4 is the anchor; 26Q1 is available as a
release-stability cross-check only, and — importantly — it does **not** change
the label-instrument question, because its MSI carrier is still MSIsensor2
output (see [ADR-0009](0009-msi-label-instrument.md)).

### Shared rules

- When a newer release is unpinnable, **record the tradeoff in provenance**
  rather than silently preferring either recency or stability.
- Never mix tracks inside one analysis without labelling which artifact came
  from which.
- Re-run the Figshare release search before starting Discovery Mode, in case a
  newer pinnable release has appeared.
- Practical fetch rules learned the hard way: follow redirects at request time;
  always pass `page_size=100` to the Figshare files endpoint (it paginates at
  10 and truncates silently); honour the portal's request not to be scraped —
  bulk downloads go through the sanctioned endpoint at human-scale rates.

## Alternatives Considered

- **Pin the newest release (26Q1) regardless.** Rejected: expiring signed URLs
  on a private bucket, an interactive bot gate, and no publisher checksums in
  the payload. A reader could not re-obtain our bytes from our provenance
  record alone, which is precisely what provenance is for.
- **Use the 26Q1 "Chronos parameters" Figshare item as a stand-in pin.**
  Rejected: it lacks `Model.csv`, the Omics files and a README, and its
  `gene_effect.csv` is not byte-identical to the portal matrix. Substituting it
  would be a silent, unverified data swap.
- **Use a repackaged distribution (e.g. the Bioconductor `depmap` package).**
  Rejected: adds a transformation layer between us and the publisher's bytes,
  weakening rather than strengthening provenance.
- **Single-track "pinned only, forever".** Rejected: it would bar LANTERN from
  ever using current data, including for the corroboration that Discovery Mode
  needs. The two-track split keeps recency available without letting it
  contaminate reproduction claims.

## Consequences

- Reproduction results are re-obtainable from the provenance record alone, by
  anyone, without our machine or our session cookies.
- LANTERN's flagship reproduction runs on data that is **not** the newest
  available. That is a deliberate, recorded trade — and it must be stated in
  every report that uses an anchor, not buried.
- Adapters must tolerate cross-release schema drift by design: the
  `OmicsSignatures.csv` → `OmicsGlobalSignatures.csv` rename plus per-profile
  keying is already a known break between 24Q4 and later releases.
- Cross-check results carry a weaker provenance class than anchored results,
  and reports must say which class a number belongs to.
- Some sources (author-manuscript supplements) are gated in ways that no policy
  can fix; those are handled by vendoring md5-verified copies — see
  [ADR-0009](0009-msi-label-instrument.md).
