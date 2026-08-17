"""The seeded WRN card set (M-L3): the first real evidence cards LANTERN holds.

Dossier 0003 §5.7 named the set and dossier 0006 §4.5 scheduled it: the
WRN/MSI literature the platform already leans on, converted from prose in a
planning document into :class:`~lantern.literature.models.EvidenceCard` records
whose every claim is bound to a verbatim quote of a **fetched, checksummed**
Europe PMC payload. It is deliberately built with **zero LLM in the loop** —
retrieval, mechanical tiering, and human-curated quotes only — because citation
custody has to be right before the component that can fabricate exists (M-L5,
ADR-0016).

The set does two jobs at once:

1. It is LANTERN's first real card set, and the standing evidence behind the
   WRN, PELO, DHX9 and RPL22/RPL22L1 entries of the frozen novelty baseline.
2. It is the **regression fixture** for the novelty checker
   (:mod:`lantern.literature.novelty`): a symbol whose literature is in this
   set must never come back as "nothing found".

Three integrity properties hold by construction:

* **Every quote is verbatim — and none of its text ships in this repository.**
  A curated quote is specified as a :class:`QuoteRef`: character offsets into
  the stored source's ``searchable_text`` plus the sha256 of the normalized
  span. :func:`build_seed_cards` resolves each ref against the local corpus at
  build time and refuses to build a card whose resolved span does not hash to
  the curated checksum — a re-fetched abstract that drifted, a wrong offset, or
  a tampered store all fail loudly. Because only offsets and hashes are
  committed, no abstract text (storable for local research, NOT
  redistributable — dossier 0006 §3.4) ever lives in git.
* **Nothing is fabricated when a source is absent.** A spec whose source is not
  in the store yields **no card** and is reported in
  :attr:`SeedCardSet.missing_source_ids` — never a card with an invented id.
* **Registry records are not evidence and not sources.** The six WRN trial
  registrations (plus the ATX-559 cautionary precedent) are transcribed from
  the dossier's own live ClinicalTrials.gov fetch and carried as
  ``trial_registry_record``-tier records with ``has_results=False``. LANTERN has
  fetched no ClinicalTrials.gov payload itself, so they are **not**
  ``SourceRecord``s and carry **no claims** (:data:`REGISTRY_CUSTODY_NOTE`).

Licensing is respected throughout: the repository carries offsets and hashes
only; resolved quote spans exist in the local store and in gitignored run
artifacts (``data/``, ``runs/``), never in committed files. The per-article
licence class and its redistribution note travel on every emitted card via
:func:`card_summary`, and no run artifact copies a stored abstract or full text
— only the short verbatim spans claims are bound to.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final

from lantern.literature.models import (
    AssertionMethod,
    Claim,
    EvidenceCard,
    EvidenceTier,
    LiteratureRecordError,
    QuoteNotFoundError,
    SourceRecord,
    TierMethod,
    derive_card_id,
    locate_quote,
    normalize_ws,
    sha256_text,
)

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime

__all__ = [
    "DHX9_TRIAL_REGISTRY_RECORDS",
    "NO_CLINICAL_RESULT_STATUS_LINE",
    "REGISTRY_CUSTODY_NOTE",
    "SEEDED_BY",
    "SEED_CARD_SPECS",
    "SEED_NEGATIVE_EVIDENCE",
    "SEED_SET_VERSION",
    "SEED_SOURCE_IDS",
    "TIER_SINGLE_VALUE_NOTE",
    "WRN_TRIAL_REGISTRY_RECORDS",
    "QuoteRef",
    "SeedCardSet",
    "SeedCardSpec",
    "SeedClaimSpec",
    "SeedNegativeEvidence",
    "TrialRegistryRecord",
    "build_seed_cards",
    "card_summary",
    "quote_ref_for",
    "resolve_quote_ref",
]

#: Version of the seed set itself (bumped when specs change, so a stored card
#: set can be traced to the spec revision that produced it). Version 2 replaced
#: committed verbatim quote text with offset+sha256 references (QuoteRef).
SEED_SET_VERSION: Final = 2

#: ``asserted_by`` on every seed claim: a human-curated verbatim span, selected
#: from the stored abstract by the M-L3 implementation. No model was involved.
SEEDED_BY: Final = (
    "lantern.literature.seed (M-L3 seeded WRN card set; human-curated verbatim "
    "quotes selected from the stored Europe PMC payload — zero LLM)"
)

#: Why a card can carry a tier that under-describes its source. ``evidence_tier``
#: holds exactly one value (0003 §5.7), but a single paper routinely reports
#: cell-culture AND animal work. The tier records the level the frozen study
#: contract assigns; the other systems present in the same source are recorded
#: as claims with their own verbatim quotes, never dropped.
TIER_SINGLE_VALUE_NOTE: Final = (
    "evidence_tier is single-valued, so a source reporting more than one "
    "experimental system is tiered at the level the frozen study contract "
    "assigns and the other systems are recorded verbatim as claims. Read the "
    "claims, not only the tier."
)

#: Custody status of the trial registry records below — stated because it is a
#: real gap, not a formality.
REGISTRY_CUSTODY_NOTE: Final = (
    "These registry records are transcribed verbatim from "
    "docs/research/0003-discovery-mode-groundwork.md §5.1/§5.6, whose session "
    "fetched them live from the ClinicalTrials.gov API v2. LANTERN itself has "
    "fetched NO ClinicalTrials.gov payload: there is no locally stored response "
    "and no sha256 custody for them, so they are NOT SourceRecords, they carry "
    "NO claims, and no quote of theirs can be validated. They may be displayed "
    "and cited as registry facts and never as evidence. A ClinicalTrials.gov "
    "adapter with real custody is future work."
)

#: The status line dossier 0003 §5.2 requires on every WRN hypothesis card.
NO_CLINICAL_RESULT_STATUS_LINE: Final = (
    "target pharmacologically validated preclinically; clinical activity unreported"
)


@dataclass(frozen=True)
class QuoteRef:
    """A curated verbatim span, referenced by position and hash — never by text.

    ``char_start``/``char_end`` index into the stored source's
    ``searchable_text`` (the exact string quote locators use); ``sha256`` is
    the checksum of the **whitespace-normalized** span. Resolution
    (:func:`resolve_quote_ref`) re-reads the span from the local store and
    verifies the hash, so a drifted abstract, a wrong offset or a tampered
    store fails loudly — the same drift guarantee a literal quote had, without
    committing non-redistributable abstract text to the repository.
    """

    char_start: int
    char_end: int
    sha256: str

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible reference (offsets and hash only, no text)."""
        return {
            "char_start": self.char_start,
            "char_end": self.char_end,
            "sha256": self.sha256,
        }


def quote_ref_for(source: SourceRecord, quote: str) -> QuoteRef:
    """Build a :class:`QuoteRef` by locating ``quote`` in ``source``.

    The curation-time inverse of :func:`resolve_quote_ref`: run locally against
    the stored corpus to derive the offsets and hash that are then written into
    a spec. Raises :class:`~lantern.literature.models.QuoteNotFoundError` when
    the text is not verbatim in the stored source.
    """
    locator = locate_quote(source, quote)
    span = source.searchable_text[locator.char_start : locator.char_end]
    return QuoteRef(
        char_start=locator.char_start,
        char_end=locator.char_end,
        sha256=sha256_text(normalize_ws(span)),
    )


def resolve_quote_ref(source: SourceRecord, ref: QuoteRef, *, label: str) -> str:
    """Return the verbatim span ``ref`` points at in ``source``, hash-checked.

    Raises :class:`~lantern.literature.models.QuoteNotFoundError` when the
    span does not hash to the curated checksum — the stored text has drifted
    from what was curated, or the ref is wrong. The seed set is never completed
    by weakening this check.
    """
    text = source.searchable_text
    if ref.char_start < 0 or ref.char_end <= ref.char_start or ref.char_end > len(text):
        raise QuoteNotFoundError(
            f"{label}: quote ref [{ref.char_start}, {ref.char_end}) does not fit "
            f"the {len(text)}-character stored text of {source.source_id!r}"
        )
    span = text[ref.char_start : ref.char_end]
    observed = sha256_text(normalize_ws(span))
    if observed != ref.sha256:
        raise QuoteNotFoundError(
            f"{label}: the span at [{ref.char_start}, {ref.char_end}) of "
            f"{source.source_id!r} hashes to {observed[:12]}…, not the curated "
            f"{ref.sha256[:12]}… — the stored text has drifted or the ref is wrong"
        )
    return span


@dataclass(frozen=True)
class SeedClaimSpec:
    """One curated claim: a statement plus the referenced span that carries it.

    ``text`` may restate; the referenced span may not — it is resolved from the
    stored source text and hash-verified at build time, so a drifted or
    mis-referenced quote fails loudly. No quote text is stored in the spec.
    """

    text: str
    quote_ref: QuoteRef
    experimental_system: str | None = None
    cancer_types: tuple[str, ...] = ()
    assertion_method: AssertionMethod = "source_verbatim"

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible spec (the quote travels as offsets + hash, no text)."""
        return {
            "text": self.text,
            "quote_ref": self.quote_ref.as_dict(),
            "experimental_system": self.experimental_system,
            "cancer_types": list(self.cancer_types),
            "assertion_method": self.assertion_method,
        }


@dataclass(frozen=True)
class SeedCardSpec:
    """One seed card: which stored source, which tier, which curated claims.

    ``citation_key`` links the card to the frozen study contract's citation of
    the same paper (``studies/msi-high-discovery-001.yaml``), so the tier a card
    carries and the tier a Discovery card cites cannot drift apart.
    ``genes`` are the symbols this card is literature *about* — the novelty
    checker uses them to attach curated claims to a candidate.
    ``tier_rationale_ref`` is the tier's own justification span, held to the
    same offset+hash standard as a claim quote.
    """

    key: str
    source_id: str
    citation_key: str | None
    genes: tuple[str, ...]
    tier_assigned: EvidenceTier | None
    tier_method: TierMethod | None
    tier_rationale_ref: QuoteRef | None
    claims: tuple[SeedClaimSpec, ...]
    dossier_reference: str
    trial_registry_ids: tuple[str, ...] = ()
    identity_unverified: bool = False
    identity_note: str | None = None

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible spec."""
        return {
            "key": self.key,
            "source_id": self.source_id,
            "citation_key": self.citation_key,
            "genes": list(self.genes),
            "tier_assigned": self.tier_assigned,
            "tier_method": self.tier_method,
            "tier_rationale_ref": (
                self.tier_rationale_ref.as_dict() if self.tier_rationale_ref else None
            ),
            "claims": [claim.as_dict() for claim in self.claims],
            "dossier_reference": self.dossier_reference,
            "trial_registry_ids": list(self.trial_registry_ids),
            "identity_unverified": self.identity_unverified,
            "identity_note": self.identity_note,
        }


@dataclass(frozen=True)
class TrialRegistryRecord:
    """One trial REGISTRATION — never a trial result.

    ``has_results`` is carried explicitly and is ``False`` for every record in
    this set: dossier 0003 §5.2's load-bearing negative finding is that no
    clinical efficacy or safety result exists in public form for any WRN
    inhibitor. Treating a registered NCT as clinical evidence is the single most
    likely way LANTERN would over-claim, so the tier is fixed at
    ``trial_registry_record`` and cannot be raised here.
    """

    registry_id: str
    compound: str
    sponsor: str
    phase: str
    status: str
    enrollment: str
    combinations: tuple[str, ...]
    has_results: bool
    source: str
    note: str | None = None
    identity_unverified: bool = False
    evidence_tier: EvidenceTier = "trial_registry_record"

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible record, custody status included."""
        return {
            "registry_id": self.registry_id,
            "compound": self.compound,
            "sponsor": self.sponsor,
            "phase": self.phase,
            "status": self.status,
            "enrollment": self.enrollment,
            "combinations": list(self.combinations),
            "has_results": self.has_results,
            "evidence_tier": self.evidence_tier,
            "source": self.source,
            "note": self.note,
            "identity_unverified": self.identity_unverified,
            "custody": REGISTRY_CUSTODY_NOTE,
        }


@dataclass(frozen=True)
class SeedNegativeEvidence:
    """One first-class negative-evidence record (dossier 0003 §5.7 mandates four).

    Negative evidence is displayed, never hidden, and never resolved: the
    MUS81-vs-MRN entry carries ``is_conflict=True`` and BOTH sides' sources,
    because LANTERN records a disagreement and picks neither.
    """

    key: str
    description: str
    evidence_tier: EvidenceTier
    genes: tuple[str, ...]
    source: str
    source_ids: tuple[str, ...] = ()
    registry_ids: tuple[str, ...] = ()
    is_conflict: bool = False
    status_line: str | None = None

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible record."""
        return {
            "key": self.key,
            "description": self.description,
            "evidence_tier": self.evidence_tier,
            "genes": list(self.genes),
            "source": self.source,
            "source_ids": list(self.source_ids),
            "registry_ids": list(self.registry_ids),
            "is_conflict": self.is_conflict,
            "status_line": self.status_line,
        }


# --- the six WRN trial registrations (0003 §5.1), all hasResults=false -------

WRN_TRIAL_REGISTRY_RECORDS: Final[tuple[TrialRegistryRecord, ...]] = (
    TrialRegistryRecord(
        registry_id="NCT05838768",
        compound="HRO761",
        sponsor="Novartis",
        phase="1",
        status="ACTIVE_NOT_RECRUITING",
        enrollment="123 (actual)",
        combinations=("pembrolizumab", "irinotecan"),
        has_results=False,
        source="docs/research/0003-discovery-mode-groundwork.md §5.1",
        note="Named in Ferretti 2024's abstract as the ongoing clinical trial for HRO761.",
    ),
    TrialRegistryRecord(
        registry_id="NCT06004245",
        compound="VVD-133214",
        sponsor="Vividion",
        phase="1",
        status="RECRUITING",
        enrollment="280 (est.)",
        combinations=("pembrolizumab", "bevacizumab"),
        has_results=False,
        source="docs/research/0003-discovery-mode-groundwork.md §5.1",
        note=(
            "Kikuchi 2025 names the clinical-stage compound 'VVD-214/RO7589831' while this "
            "registration lists 'VVD-133214' with no otherNames, and a registry query for "
            "'VVD-214 OR RO7589831' returned 0 studies. Whether these denote one molecule is "
            "UNVERIFIED: the identifiers are held apart, never merged."
        ),
        identity_unverified=True,
    ),
    TrialRegistryRecord(
        registry_id="NCT06710847",
        compound='GSK4418959 ("SYLVER")',
        sponsor="GSK (collaboration with IDEAYA)",
        phase="1/2",
        status="ACTIVE_NOT_RECRUITING",
        enrollment="14 (actual)",
        combinations=("PD-1 inhibitor",),
        has_results=False,
        source="docs/research/0003-discovery-mode-groundwork.md §5.1",
        note=(
            "Reported without interpretation: 14 ACTUAL enrollment for a phase 1/2 with status "
            "ACTIVE_NOT_RECRUITING and an empty whyStopped field."
        ),
    ),
    TrialRegistryRecord(
        registry_id="NCT06898450",
        compound="NDI-219216",
        sponsor="Nimbus Wadjet",
        phase="1/2",
        status="RECRUITING",
        enrollment="134 (est.)",
        combinations=(),
        has_results=False,
        source="docs/research/0003-discovery-mode-groundwork.md §5.1",
        note="Monotherapy only.",
    ),
    TrialRegistryRecord(
        registry_id="NCT07262619",
        compound="EIK1005",
        sponsor="Eikon (collaboration with MSD)",
        phase="1/2",
        status="RECRUITING",
        enrollment="160 (est.)",
        combinations=("pembrolizumab",),
        has_results=False,
        source="docs/research/0003-discovery-mode-groundwork.md §5.1",
    ),
    TrialRegistryRecord(
        registry_id="NCT07593144",
        compound="FS-207",
        sponsor="Foresight Therapeutics",
        phase="1a/1b",
        status="NOT_YET_RECRUITING",
        enrollment="156 (est.)",
        combinations=(),
        has_results=False,
        source="docs/research/0003-discovery-mode-groundwork.md §5.1",
        note="Monotherapy only.",
    ),
)

#: The cautionary precedent for MSI-selective helicase-adjacent targets
#: (0003 §5.6): a registration that was TERMINATED on its adverse-event profile.
DHX9_TRIAL_REGISTRY_RECORDS: Final[tuple[TrialRegistryRecord, ...]] = (
    TrialRegistryRecord(
        registry_id="NCT06625515",
        compound="ATX-559",
        sponsor="Accent Therapeutics",
        phase="1",
        status="TERMINATED",
        enrollment="17 (actual)",
        combinations=(),
        has_results=False,
        source="docs/research/0003-discovery-mode-groundwork.md §5.6",
        note=(
            'whyStopped, verbatim: "The study was terminated by sponsor based on the adverse '
            'event profile."'
        ),
    ),
)


# --- the four mandated negative-evidence records (0003 §5.7) ----------------

SEED_NEGATIVE_EVIDENCE: Final[tuple[SeedNegativeEvidence, ...]] = (
    SeedNegativeEvidence(
        key="wrn-no-clinical-results",
        description=(
            "NO clinical efficacy or safety result exists in public form for any WRN "
            "inhibitor. All six registered programs carry hasResults=false, and the "
            "dossier's targeted Europe PMC search returned only reviews, medicinal-chemistry "
            "and preclinical work — no primary clinical-outcome publication (verified within "
            "the limits of those queries). Every available efficacy statement about WRN "
            "inhibitors is cell-culture or animal evidence."
        ),
        evidence_tier="trial_registry_record",
        genes=("WRN",),
        source="docs/research/0003-discovery-mode-groundwork.md §5.2",
        registry_ids=tuple(record.registry_id for record in WRN_TRIAL_REGISTRY_RECORDS),
        status_line=NO_CLINICAL_RESULT_STATUS_LINE,
    ),
    SeedNegativeEvidence(
        key="wrn-on-target-resistance",
        description=(
            "Resistance to WRN inhibitors emerges rapidly, is on-target, and clusters in the "
            "helicase domain; preprint evidence reports that single heterozygous alleles at "
            "the drug-binding site suffice to abrogate cytotoxicity. Peer-reviewed and "
            "preprint sources are tiered separately and both are carried."
        ),
        evidence_tier="cell_culture",
        genes=("WRN",),
        source="docs/research/0003-discovery-mode-groundwork.md §5.4",
        source_ids=("MED:41656870", "PPR:PPR1227970", "PPR:PPR1229931", "PPR:PPR1251651"),
    ),
    SeedNegativeEvidence(
        key="dhx9-atx559-terminated",
        description=(
            "ATX-559 (Accent Therapeutics, NCT06625515) was TERMINATED with 17 actual "
            'enrollment; whyStopped = "The study was terminated by sponsor based on the '
            'adverse event profile." The cautionary precedent for MSI-selective '
            "helicase-adjacent targets, carried on every DHX9 card."
        ),
        evidence_tier="trial_registry_record",
        genes=("DHX9",),
        source="docs/research/0003-discovery-mode-groundwork.md §5.6",
        registry_ids=("NCT06625515",),
    ),
    SeedNegativeEvidence(
        key="wrn-mus81-vs-mrn",
        description=(
            "OPEN CONFLICT, RECORDED AND NOT RESOLVED: van Wietmarschen 2020 assigns cleavage "
            "of expanded TA repeats after WRN loss to MUS81, while Ma 2026 reports the MRN "
            "complex, 'rather than MUS81 or ERCC1/XPF', as the principal mediator of cruciform "
            "processing after WRN inhibition. Both sides are stored with verbatim quotes on "
            "their own cards; LANTERN picks neither."
        ),
        evidence_tier="cell_culture",
        genes=("WRN", "MUS81", "MRE11", "RAD50", "NBN", "ERCC1", "ERCC4"),
        source="docs/research/0003-discovery-mode-groundwork.md §5.4",
        source_ids=("MED:32999459", "MED:42484294"),
        is_conflict=True,
    ),
)


# --- the seed cards ---------------------------------------------------------
#
# Every QuoteRef below was derived by running `quote_ref_for` against the
# stored corpus (offsets into the source's searchable_text; sha256 of the
# normalized span). The quoted TEXT lives only in the local store — committing
# it would redistribute abstract text the licensing split forbids
# (0006 §3.4) — while the hash still pins the exact curated span.

_MSI = ("MSI-high / dMMR cancers",)
_CRC = ("MSI-high colorectal cancer",)

SEED_CARD_SPECS: Final[tuple[SeedCardSpec, ...]] = (
    SeedCardSpec(
        key="chan2019",
        source_id="MED:30971823",
        citation_key="chan2019",
        genes=("WRN",),
        tier_assigned="cell_culture",
        tier_method="human_confirmed",
        # The paper's own description of its screen data (CRISPR + RNAi).
        tier_rationale_ref=QuoteRef(
            834, 942, "c638dd1e810ff991decb9fff531cb0ebb7d9bd6781c1f95d12c0c715b42f3d0c"
        ),
        claims=(
            SeedClaimSpec(
                text=(
                    "WRN is selectively essential in MSI cancer models and dispensable in "
                    "microsatellite-stable models (the flagship MSI synthetic-lethal "
                    "dependency, and LANTERN's own reproduced anchor result)."
                ),
                quote_ref=QuoteRef(
                    959, 1114, "aabb0fb71abb945d0476b50ee38f8c8ba8323bbeadd963bb77297cfa71b3945f"
                ),
                experimental_system=(
                    "cancer cell lines (CRISPR-Cas9 and RNAi screens) and in vivo models"
                ),
                cancer_types=_MSI,
            ),
            SeedClaimSpec(
                text=(
                    "The dependency requires WRN's helicase activity but not its exonuclease "
                    "activity — the structure-function fact the later inhibitor programs target."
                ),
                quote_ref=QuoteRef(
                    1240, 1329, "d408e3a5c5e646dbd8290a20a4afe9cf6581162d65a8e98259ff04097d9d9557"
                ),
                experimental_system="cancer cell lines",
                cancer_types=_MSI,
            ),
        ),
        dossier_reference="0003 §5.7 seed set (genetic, cell culture); 0006 §6.3",
    ),
    SeedCardSpec(
        key="lieb2019",
        source_id="MED:30910006",
        citation_key="lieb2019",
        genes=("WRN",),
        tier_assigned="cell_culture",
        tier_method="human_confirmed",
        tier_rationale_ref=QuoteRef(
            422, 562, "edf150a4471060cd1458b0ad07887672c49119f11fc5be3ff85a79661cf23372"
        ),
        claims=(
            SeedClaimSpec(
                text=(
                    "Independent group 2 of 3: WRN inactivation selectively impairs MSI-H but "
                    "not MSS colorectal and endometrial cell-line viability."
                ),
                quote_ref=QuoteRef(
                    402, 562, "9d502b6ffe4b29ab51828df9483228a9aa514b7f7f881e4e36460d5bc8b77054"
                ),
                experimental_system="colorectal and endometrial cancer cell lines",
                cancer_types=("MSI-high colorectal cancer", "MSI-high endometrial cancer"),
            ),
        ),
        dossier_reference="0003 §5.7 seed set (genetic, cell culture; three independent groups)",
    ),
    SeedCardSpec(
        key="kategaya2019",
        source_id="MED:30898619",
        citation_key="kategaya2019",
        genes=("WRN",),
        tier_assigned="cell_culture",
        tier_method="human_confirmed",
        tier_rationale_ref=QuoteRef(
            493, 626, "8339189311ed4e27bc16a46b0887f3ab4b04b9ae47477ff5dc3b7f1175569864"
        ),
        claims=(
            SeedClaimSpec(
                text=(
                    "Independent group 3 of 3: WRN knockdown reduces MSI-H cell viability while "
                    "MSS lines tolerate WRN depletion; only helicase activity loss drives it."
                ),
                quote_ref=QuoteRef(
                    628, 710, "6eb6c6c5c142d9833120948b249ef9c4164c05b72bcc2407cc909f261a82659a"
                ),
                experimental_system="cancer cell lines",
                cancer_types=_MSI,
            ),
        ),
        dossier_reference="0003 §5.7 seed set (genetic, cell culture; three independent groups)",
    ),
    SeedCardSpec(
        key="vanwietmarschen2020",
        source_id="MED:32999459",
        citation_key="vanwietmarschen2020",
        genes=("WRN", "MUS81"),
        tier_assigned="cell_culture",
        tier_method="human_confirmed",
        tier_rationale_ref=QuoteRef(
            435, 544, "ffe2bd5054157c0052b6e5551ef995fe683357f2d21f4a89a8171925943665d3"
        ),
        claims=(
            SeedClaimSpec(
                text=(
                    "THE BIOMARKER CAVEAT: the determinant of WRN dependence is TA-dinucleotide "
                    "repeat expansion, a distinct biomarker — MSI-H status is a coarse proxy for "
                    "it, which is why LANTERN keeps nominal_biomarker and "
                    "mechanistic_determinant as separate card fields."
                ),
                quote_ref=QuoteRef(
                    965, 1063, "e4f5b43be64364ab70fdcb333c9398dcef7ced90d62aa08fe8039e375f583aed"
                ),
                experimental_system="cancer cell lines",
                cancer_types=_MSI,
            ),
            SeedClaimSpec(
                text=(
                    "Expanded TA repeats form non-B DNA that stalls forks, activates ATR and "
                    "requires WRN unwinding — the mechanism behind the dependency."
                ),
                quote_ref=QuoteRef(
                    647, 810, "d11070ed9f27484f580215a5bda47e44b4687a2bf176121095738f8e91392122"
                ),
                experimental_system="cancer cell lines",
                cancer_types=_MSI,
            ),
            SeedClaimSpec(
                text=(
                    "CONFLICT SIDE A (see negative-evidence record 'wrn-mus81-vs-mrn'): cleavage "
                    "of the expanded repeats after WRN loss is assigned to MUS81."
                ),
                quote_ref=QuoteRef(
                    812, 963, "87f197e6c8768ac57aeb9f5fc00b5f1ff51342bf185ed73fe1ef301504e751e6"
                ),
                experimental_system="cancer cell lines",
                cancer_types=_MSI,
            ),
        ),
        dossier_reference="0003 §5.5 (biomarker caveat) and §5.4 (conflict side A)",
    ),
    SeedCardSpec(
        key="ferretti2024",
        source_id="MED:38658754",
        citation_key="ferretti2024",
        genes=("WRN",),
        tier_assigned="animal",
        tier_method="human_confirmed",
        tier_rationale_ref=QuoteRef(
            1028, 1189, "c5a6a73a7f870210250253c0e1910c09a95c79545587978ac2777ceea060a016"
        ),
        claims=(
            SeedClaimSpec(
                text=(
                    "HRO761 is an allosteric WRN inhibitor binding the D1/D2 helicase-domain "
                    "interface and locking the enzyme inactive."
                ),
                quote_ref=QuoteRef(
                    560, 718, "d19c4f24d6250ed9eda7950c40112b7f017b7232c30d56de962df200fbd598b5"
                ),
                experimental_system="biochemical, cell-line and xenograft models",
                cancer_types=_MSI,
            ),
            SeedClaimSpec(
                text=(
                    "PRECLINICAL, NOT CLINICAL: the authors describe their own result as "
                    "preclinical pharmacological validation of the target."
                ),
                quote_ref=QuoteRef(
                    1191, 1300, "e1cab7b7226f45d7065ba4eebe9aef625233f1bd12ff32f55f655b891418e36d"
                ),
                experimental_system="cell-line and patient-derived xenograft models",
                cancer_types=_MSI,
            ),
            SeedClaimSpec(
                text=(
                    "The paper names an ONGOING trial (NCT05838768) — a registration, not a "
                    "result: no outcome is reported here."
                ),
                quote_ref=QuoteRef(
                    1302, 1494, "31b309b6d1b9c292f7b7f3de06912ec0241a545720cbfa4f6ea2ae2750304361"
                ),
                experimental_system="trial registration named in a preclinical paper",
                cancer_types=_CRC,
            ),
        ),
        trial_registry_ids=("NCT05838768",),
        dossier_reference="0003 §5.3 (pharmacology primary, cell + animal)",
    ),
    SeedCardSpec(
        key="baltgalvis2024",
        source_id="MED:38658751",
        citation_key="baltgalvis2024",
        genes=("WRN",),
        tier_assigned="animal",
        tier_method="human_confirmed",
        tier_rationale_ref=QuoteRef(
            1043, 1202, "c2b841c86190894ca3784c8c0b8eb56c3c16ead0a0ebf9f106fa87534cf41cce"
        ),
        claims=(
            SeedClaimSpec(
                text=(
                    "VVD-133214 is a covalent allosteric WRN inhibitor engaging cysteine C727 — "
                    "a chemically distinct modality from HRO761's non-covalent binding."
                ),
                quote_ref=QuoteRef(
                    580, 727, "536ebb86d29bb2623ce6a1ecb596df72797dfaaa3e7fbb57b2455021a609b30b"
                ),
                experimental_system="chemoproteomics, cell lines and xenograft models",
                cancer_types=_MSI,
            ),
            SeedClaimSpec(
                text=(
                    "Selectivity is reported at the cell-line level: MSI-H but not "
                    "microsatellite-stable cells die."
                ),
                quote_ref=QuoteRef(
                    897, 1041, "f378aca57bf56a95b68ed702b2034fc857156fd2ad6c7a8b09a3de2c9f5224a4"
                ),
                experimental_system="cancer cell lines",
                cancer_types=_MSI,
            ),
        ),
        identity_unverified=True,
        identity_note=(
            "IDENTITY HELD APART, NOT MERGED (0003 §5.4): this paper's compound is VVD-133214, "
            "the identifier NCT06004245 also lists; Kikuchi 2025 names the clinical-stage "
            "compound 'VVD-214/RO7589831', and a ClinicalTrials.gov query for "
            "'VVD-214 OR RO7589831' returned 0 studies. Whether VVD-133214 and VVD-214/RO7589831 "
            "denote the same molecule is UNVERIFIED. Ma 2026's abstract independently uses the "
            "name VVD-214. LANTERN does not merge the identifiers."
        ),
        trial_registry_ids=("NCT06004245",),
        dossier_reference="0003 §5.3 (pharmacology primary, cell + animal) and §5.4 (identity)",
    ),
    SeedCardSpec(
        key="picco2024",
        source_id="MED:38587317",
        citation_key="picco2024",
        genes=("WRN",),
        tier_assigned="animal",
        tier_method="human_confirmed",
        tier_rationale_ref=QuoteRef(
            801, 897, "e8d4bbb5bfd05bced1f871e730169dc83c66c35596a0277a653c386006b13821"
        ),
        claims=(
            SeedClaimSpec(
                text=(
                    "Independent corroboration of the TA-repeat determinant: compound activity "
                    "tracks TA-repeat expansions and mismatch-repair alterations, not MSI-H "
                    "status alone."
                ),
                quote_ref=QuoteRef(
                    672, 799, "8df901746416223dbf11488319cd17e2270d8da6014a66f62532d2679636f090"
                ),
                experimental_system="preclinical models (organoids, PDX)",
                cancer_types=_MSI,
            ),
            SeedClaimSpec(
                text=(
                    "Base editing mapped the helicase domain as the primary drug target, "
                    "confirming the structure-function result genetically."
                ),
                quote_ref=QuoteRef(
                    250, 384, "29feb84392642fd7e03286b277adc671c9e95b2068e31a99bae50184b23e5c26"
                ),
                experimental_system="base-editing screens in cancer cell lines",
                cancer_types=_MSI,
            ),
        ),
        dossier_reference="0003 §5.3 (Picco 2024, TA-repeat biomarker corroboration)",
    ),
    SeedCardSpec(
        key="moralesjuarez2022",
        source_id="MED:36379964",
        citation_key=None,
        genes=("WRN",),
        # Mechanically tiered: pubTypeList carries "Review"/"review-article", so
        # the tier is derived from source metadata and no model may raise it.
        tier_assigned="review_commentary",
        tier_method="source_metadata",
        tier_rationale_ref=None,
        claims=(
            SeedClaimSpec(
                text=(
                    "A REVIEW may establish that an idea is already published (a bibliographic "
                    "fact) but can never satisfy an evidence layer (a biological one). Recorded "
                    "here as the WRN-inhibition landscape review as of 2022."
                ),
                quote_ref=QuoteRef(
                    502, 585, "64e9d9d9a64674a13c44b48e538a6df87ad839579683fbd4b75786b0c2b1b5eb"
                ),
                experimental_system="review / commentary (no primary experiment)",
                cancer_types=_MSI,
                assertion_method="source_verbatim",
            ),
        ),
        dossier_reference="0003 §5.7 (review, tiered as such); 0006 §6.3 mechanical-tier example",
    ),
    SeedCardSpec(
        key="ma2026",
        source_id="MED:42484294",
        citation_key="ma2026",
        genes=("WRN", "SMARCAL1", "MRE11", "RAD50", "NBN", "ATM", "MUS81", "ERCC1", "ERCC4"),
        tier_assigned="cell_culture",
        tier_method="human_confirmed",
        tier_rationale_ref=QuoteRef(
            435, 542, "177a1105d98a6e7f35801a5e5a7026d09fd993dfe9818d755f711800f6400873"
        ),
        claims=(
            SeedClaimSpec(
                text=(
                    "SMARCAL1 is a modifier of WRN dependency, NOT a standalone MSI dependency: "
                    "its depletion confers resistance to WRN inhibition."
                ),
                quote_ref=QuoteRef(
                    616, 760, "a8ca8063136ca11d9351b1008d5034619ba00b1d0aa87f30e652b1275b81267d"
                ),
                experimental_system="genome-wide CRISPR screens in colorectal cancer cell lines",
                cancer_types=_CRC,
            ),
            SeedClaimSpec(
                text=(
                    "CONFLICT SIDE B (see negative-evidence record 'wrn-mus81-vs-mrn'): the MRN "
                    "complex, rather than MUS81 or ERCC1/XPF, is reported as the principal "
                    "mediator of cruciform processing after WRN inhibition."
                ),
                quote_ref=QuoteRef(
                    901, 1048, "77640824de57cc1aae18aef83e187aad09d31324b558194cad754ebf9a76043f"
                ),
                experimental_system="genome-wide CRISPR screens in colorectal cancer cell lines",
                cancer_types=_CRC,
            ),
            SeedClaimSpec(
                text=(
                    "MRN disruption confers profound resistance; ATM deficiency a more modest "
                    "phenotype — both modifiers, neither a novel dependency."
                ),
                quote_ref=QuoteRef(
                    1050, 1200, "2a7d11bc652efa5e63b8598923a6630779a986563f08c15d804d56774c0a9add"
                ),
                experimental_system="genome-wide CRISPR screens in colorectal cancer cell lines",
                cancer_types=_CRC,
            ),
        ),
        dossier_reference="0003 §5.4 (peer-reviewed resistance; conflict side B)",
    ),
    SeedCardSpec(
        key="fowler2026",
        source_id="MED:41656870",
        citation_key="fowler2026",
        genes=("WRN",),
        tier_assigned="cell_culture",
        tier_method="human_confirmed",
        tier_rationale_ref=QuoteRef(
            475, 613, "d0cf9a94df012137f7714de2e703db4e5229a9db3cb07a23ec20e5f7e142c50d"
        ),
        claims=(
            SeedClaimSpec(
                text=(
                    "NEGATIVE EVIDENCE: on-target resistance to WRN inhibitors emerges rapidly, "
                    "in vitro and in vivo, clustered in the helicase domain."
                ),
                quote_ref=QuoteRef(
                    615, 764, "c1e299a1d18efab43349b8fb2c6d322fd776dcab3dfd49f8bc4d660a2cb98ed8"
                ),
                experimental_system="MSI cell lines and xenograft models",
                cancer_types=_MSI,
            ),
            SeedClaimSpec(
                text=(
                    "Chemotype-selective resistance alleles (L528S, C727R, F730L) distinguish "
                    "scaffolds — the switching opportunity as well as the liability."
                ),
                quote_ref=QuoteRef(
                    1037, 1151, "f828e71ae49787e2df7dab6163071ff1c175c025394f62dfacea4776d9afdefb"
                ),
                experimental_system="MSI cell lines and xenograft models",
                cancer_types=_MSI,
            ),
            SeedClaimSpec(
                text=(
                    "COUNT DISCREPANCY, RECORDED NOT RESOLVED: this paper states at least five "
                    "phase I trials while the dossier's registry search located six WRN "
                    "programs; the registry search was keyword-based and is not guaranteed "
                    "exhaustive."
                ),
                quote_ref=QuoteRef(
                    108, 174, "f39e7c0c39ef4971bfd5624a82def538d796c7266127b93f8cde43f9853cecfc"
                ),
                experimental_system="statement about the trial landscape, not an experiment",
                cancer_types=_MSI,
            ),
        ),
        dossier_reference="0003 §5.4 (peer-reviewed resistance) and §5.2 (trial-count note)",
    ),
    SeedCardSpec(
        key="orcholski2026",
        source_id="PPR:PPR1227970",
        citation_key="orcholski2026",
        genes=("WRN", "PPM1D"),
        # Mechanically tiered: SRC:PPR. A preprint is not peer-reviewed and no
        # assigned tier may raise it.
        tier_assigned="preprint",
        tier_method="source_metadata",
        tier_rationale_ref=None,
        claims=(
            SeedClaimSpec(
                text=(
                    "PREPRINT (not peer-reviewed): single heterozygous alleles at the drug-binding "
                    "site suffice to abrogate WRN-inhibitor cytotoxicity."
                ),
                quote_ref=QuoteRef(
                    558, 683, "30455f3f78d5747c0318fcafff996eb571f4b42f490ff89094c30395edd99d09"
                ),
                experimental_system="base-editing and deep mutational scanning screens",
                cancer_types=_MSI,
            ),
            SeedClaimSpec(
                text=(
                    "PREPRINT: NHEJ factors and the checkpoint phosphatase WIP1/PPM1D are "
                    "reported as combination vulnerabilities — modifiers, not novel MSI "
                    "dependencies."
                ),
                quote_ref=QuoteRef(
                    817, 1010, "ddfe7fce20006f3e0f40e485a46b1cec0b22ce5a913affdb8758ebd9c853130b"
                ),
                experimental_system="genome-wide CRISPR screens",
                cancer_types=_MSI,
            ),
        ),
        dossier_reference="0003 §5.4 (preprint resistance evidence, tiered below peer review)",
    ),
    SeedCardSpec(
        key="picco2025preprint",
        source_id="PPR:PPR1229931",
        citation_key=None,
        genes=("WRN", "SMARCAL1"),
        tier_assigned="preprint",
        tier_method="source_metadata",
        tier_rationale_ref=None,
        claims=(
            SeedClaimSpec(
                text=(
                    "PREPRINT: a meaningfully FAVOURABLE negative result — WRN knockout screens "
                    "found no bypass mechanism, i.e. the dependency is non-redundant."
                ),
                quote_ref=QuoteRef(
                    265, 420, "69deead942fd8aad8fe00ca2e0d213a900638aa22eca1ee24875c1073e4b1425"
                ),
                experimental_system="genome-wide CRISPR screens in MSI cell lines",
                cancer_types=_MSI,
            ),
        ),
        dossier_reference="0003 §5.4 (Picco 2025 preprint)",
    ),
    SeedCardSpec(
        key="zhou2026",
        source_id="PPR:PPR1251651",
        citation_key=None,
        genes=("WRN",),
        tier_assigned="preprint",
        tier_method="source_metadata",
        tier_rationale_ref=None,
        claims=(
            SeedClaimSpec(
                text=(
                    "PREPRINT: resistance spectra are modality-specific between the non-covalent "
                    "and covalent inhibitor classes."
                ),
                quote_ref=QuoteRef(
                    806, 900, "1504b3828f2c814e5be08c4cd35bffc6de08824476e039aeae7b27bbf1ab0942"
                ),
                experimental_system="ten acquired-resistance models across three MSI-H cell lines",
                cancer_types=_MSI,
            ),
        ),
        dossier_reference="0003 §5.4 (Zhou 2026 preprint)",
    ),
    SeedCardSpec(
        key="borck2025",
        source_id="MED:39910293",
        citation_key="borck2025",
        genes=("PELO", "TTC37", "SKIC3", "HBS1L"),
        tier_assigned="cell_culture",
        tier_method="human_confirmed",
        tier_rationale_ref=QuoteRef(
            277, 418, "1498275fe8622df1bd711b0af2f1099b31a91a2e5854f70434f223cfefe1c810"
        ),
        claims=(
            SeedClaimSpec(
                text=(
                    "PELO is a published MSI-H synthetic-lethal dependency via MSI-associated "
                    "TTC37/SKIC3 mutations — on the frozen baseline, never a LANTERN discovery."
                ),
                quote_ref=QuoteRef(
                    711, 846, "b7800897f2a9e9607ded9689e1ce20c750512e2f5185e859105567d103e5dcf7"
                ),
                experimental_system="DepMap CRISPR knockout screens and cell lines",
                cancer_types=_MSI,
            ),
        ),
        dossier_reference="0003 §5.6 novelty baseline (PELO)",
    ),
    SeedCardSpec(
        key="prindle2025",
        source_id="MED:39910291",
        citation_key="prindle2025",
        genes=("PELO", "HBS1L"),
        tier_assigned="cell_culture",
        tier_method="human_confirmed",
        tier_rationale_ref=QuoteRef(
            456, 604, "8e315c4aed8b6f39bd462d234f71a333f40418d62159e3db58961a7fcc4e1223"
        ),
        claims=(
            SeedClaimSpec(
                text=(
                    "Independent identification of the same PELO-HBS1L/SKI synthetic lethality in "
                    "MSI-H and 9p21.3-deleted contexts."
                ),
                quote_ref=QuoteRef(
                    714, 830, "48ff397a1adc628e8e8ee15a9590a6f39010c7138e6df15fa7fb7d8c37d6476d"
                ),
                experimental_system="cancer cell lines",
                cancer_types=_MSI,
            ),
        ),
        dossier_reference="0003 §5.6 novelty baseline (PELO/HBS1L, second group)",
    ),
    SeedCardSpec(
        key="castro2025",
        source_id="MED:39589774",
        citation_key="castro2025",
        genes=("DHX9",),
        tier_assigned="animal",
        tier_method="human_confirmed",
        tier_rationale_ref=QuoteRef(
            871, 1003, "3a0aaee6de676984d72f57ecbdc9001951d3834f505cec1b5159bf67908bc602"
        ),
        claims=(
            SeedClaimSpec(
                text=(
                    "DHX9 is a published MSI-H/dMMR dependency — on the frozen baseline, never a "
                    "LANTERN discovery. Carry the ATX-559 termination alongside it."
                ),
                quote_ref=QuoteRef(
                    249, 366, "cf80e9a10cd35214e9d486b70642c8f25bddf11634cba53ac373d4676eb4d160"
                ),
                experimental_system="cancer cell lines and xenograft models",
                cancer_types=_MSI,
            ),
        ),
        dossier_reference="0003 §5.6 novelty baseline (DHX9)",
    ),
    SeedCardSpec(
        key="weinstein2024",
        source_id="MED:39146182",
        citation_key="weinstein2024",
        genes=("RPL22", "RPL22L1"),
        tier_assigned="cell_culture",
        tier_method="human_confirmed",
        tier_rationale_ref=QuoteRef(
            255, 355, "8959da1920b27ae0b66045d23bf4febb43254d3c5ad2c3aea83c0f3721828b98"
        ),
        claims=(
            SeedClaimSpec(
                text=(
                    "RPL22 loss augments RESISTANCE to the MDM inhibitor Nutlin-3a — a documented "
                    "resistance liability in this genotype, not a dependency."
                ),
                quote_ref=QuoteRef(
                    357, 477, "a05ae454affd72097eb0d063b4d933c5010b817d13d58ae23920f978c0fdf00e"
                ),
                experimental_system="cancer cell lines",
                cancer_types=_MSI,
            ),
            SeedClaimSpec(
                text=(
                    "RPL22 represses its paralog RPL22L1 — the published axis behind LANTERN's "
                    "RPL22L1 baseline entry and ATTENUATED control."
                ),
                quote_ref=QuoteRef(
                    479, 618, "807ecd797819371178ecf254b393a1e713bfdb807dcfd59090ee63c9c6e0af84"
                ),
                experimental_system="cancer cell lines",
                cancer_types=_MSI,
            ),
        ),
        dossier_reference="0003 §5.6 novelty baseline (RPL22 / RPL22L1 axis)",
    ),
    SeedCardSpec(
        key="osbornefrazier2026",
        source_id="MED:41005533",
        citation_key="osbornefrazier2026",
        genes=("RPL22",),
        tier_assigned="human_observational",
        tier_method="human_confirmed",
        tier_rationale_ref=QuoteRef(
            505, 593, "68f98d4cdf6163a97f577b4ef433c528df8f574539d8fa435786dfb6eeecd634"
        ),
        claims=(
            SeedClaimSpec(
                text=(
                    "HUMAN TUMOUR EVIDENCE (observational): RPL22 protein loss marks an "
                    "MLH1-deficient endometrial subset with lower B2M and fewer CD8+ TILs."
                ),
                quote_ref=QuoteRef(
                    708, 851, "5a5d5de3b2b3b3de492f4696fb1d10fc073ab6e8a8e5cb4823a9fb0a14a9638e"
                ),
                experimental_system=(
                    "human endometrial cancer cohort (IHC, digital spatial transcriptomics)"
                ),
                cancer_types=("MLH1-deficient endometrial cancer",),
            ),
        ),
        dossier_reference="0003 §5.6 novelty baseline (RPL22, human tumour evidence)",
    ),
)

#: Every source id the seed set needs, in spec order (the fetch contract for
#: ``lantern.datasets.literature.queries.SEED_SUPPLEMENT_IDS`` to satisfy).
SEED_SOURCE_IDS: Final[tuple[str, ...]] = tuple(spec.source_id for spec in SEED_CARD_SPECS)


def card_summary(card: EvidenceCard) -> dict[str, Any]:
    """Compact, redistribution-safe view of one card.

    Deliberately NOT :func:`~lantern.literature.models.card_dict`: that emits the
    whole source record, abstract and stored full text included, which would copy
    licensed text into every run artifact. Here the source appears as its
    identity, licence class and redistribution note, and the only source text
    that travels is the short verbatim quote each claim is bound to. The stored
    Parquet tables remain the canonical records.
    """
    source = card.source
    return {
        "card_id": card.card_id,
        "corpus_release": card.corpus_release,
        "tier_display": card.tier_display,
        "tier_mechanical": card.tier_mechanical,
        "tier_assigned": card.tier_assigned,
        "tier_method": card.tier_method,
        "tier_asserted_by": card.tier_asserted_by,
        "tier_rationale_quote": card.tier_rationale_quote,
        "may_satisfy_evidence_layer": card.may_satisfy_evidence_layer,
        "is_comention_only": card.is_comention_only,
        "trial_registry_ids": list(card.trial_registry_ids),
        "identity_unverified": card.identity_unverified,
        "identity_note": card.identity_note,
        "source": {
            "source_id": source.source_id,
            "source_db": source.source_db,
            "pmid": source.pmid,
            "pmcid": source.pmcid,
            "doi": source.doi,
            "title": source.title,
            "author_string": source.author_string,
            "journal_title": source.journal_title,
            "first_publication_date": source.first_publication_date,
            "source_url": source.source_url,
            "pub_type_list": list(source.pub_type_list),
            "is_open_access": source.is_open_access,
            "is_retracted": source.is_retracted,
            "license_raw": source.license_raw,
            "license_class": source.license_class,
            "full_text_status": source.full_text_status,
            "retrieved_at": source.retrieved_at.isoformat(),
            "query_string": source.query_string,
            "api_endpoint": source.api_endpoint,
            "raw_payload_path": source.raw_payload_path,
            "raw_payload_sha256": source.raw_payload_sha256,
            "redistribution_note": source.redistribution_note,
        },
        "claims": [
            {
                "claim_id": claim.claim_id,
                "text": claim.text,
                "quote": claim.quote,
                "quote_locator": claim.quote_locator.model_dump(mode="json"),
                "assertion_method": claim.assertion_method,
                "asserted_by": claim.asserted_by,
                "experimental_system": claim.experimental_system,
                "cancer_types": list(claim.cancer_types),
            }
            for claim in card.claims
        ],
    }


@dataclass(frozen=True)
class SeedCardSet:
    """The built seed set: cards, what was missing, and the records beside them.

    ``missing_source_ids`` is the honest half: a source the corpus does not hold
    produces no card and is listed here, so an incomplete seed set is visibly
    incomplete rather than quietly short.
    """

    corpus_release: str
    cards: tuple[EvidenceCard, ...]
    specs: tuple[SeedCardSpec, ...]
    missing_source_ids: tuple[str, ...]
    registry_records: tuple[TrialRegistryRecord, ...] = WRN_TRIAL_REGISTRY_RECORDS
    cautionary_registry_records: tuple[TrialRegistryRecord, ...] = DHX9_TRIAL_REGISTRY_RECORDS
    negative_evidence: tuple[SeedNegativeEvidence, ...] = SEED_NEGATIVE_EVIDENCE
    spec_by_card_id: dict[str, SeedCardSpec] = field(default_factory=dict)

    @property
    def card_by_key(self) -> dict[str, EvidenceCard]:
        """Cards keyed by their spec key (``chan2019``, ``ferretti2024``, ...)."""
        return {spec.key: card for card, spec in zip(self.cards, self.specs, strict=True)}

    def cards_for_symbol(self, symbol: str) -> tuple[tuple[SeedCardSpec, EvidenceCard], ...]:
        """Seed cards that are literature about ``symbol`` (exact symbol match)."""
        upper = symbol.strip().upper()
        return tuple(
            (spec, card)
            for card, spec in zip(self.cards, self.specs, strict=True)
            if upper in {gene.upper() for gene in spec.genes}
        )

    def negative_evidence_for_symbol(self, symbol: str) -> tuple[SeedNegativeEvidence, ...]:
        """Negative-evidence records that attach to ``symbol``."""
        upper = symbol.strip().upper()
        return tuple(
            record
            for record in self.negative_evidence
            if upper in {gene.upper() for gene in record.genes}
        )

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible seed set, cards included, custody notes attached."""
        return {
            "seed_set_version": SEED_SET_VERSION,
            "corpus_release": self.corpus_release,
            "seeded_by": SEEDED_BY,
            "tier_note": TIER_SINGLE_VALUE_NOTE,
            "n_cards": len(self.cards),
            "missing_source_ids": list(self.missing_source_ids),
            "cards": [
                {"seed_key": spec.key, "spec": spec.as_dict(), **card_summary(card)}
                for card, spec in zip(self.cards, self.specs, strict=True)
            ],
            "trial_registry_records": {
                "custody": REGISTRY_CUSTODY_NOTE,
                "wrn_programs": [record.as_dict() for record in self.registry_records],
                "cautionary_precedents": [
                    record.as_dict() for record in self.cautionary_registry_records
                ],
                "has_results_any": any(
                    record.has_results
                    for record in (*self.registry_records, *self.cautionary_registry_records)
                ),
            },
            "negative_evidence": [record.as_dict() for record in self.negative_evidence],
        }


def build_seed_cards(
    sources: Sequence[SourceRecord],
    *,
    corpus_release: str,
    created_at: datetime,
    specs: Sequence[SeedCardSpec] = SEED_CARD_SPECS,
) -> SeedCardSet:
    """Build the seed cards from stored sources, resolving every quote ref.

    ``sources`` are the records already in the literature store (fetched through
    the real adapter, with sha256 custody). A spec whose source is absent yields
    no card and is listed in :attr:`SeedCardSet.missing_source_ids`; a spec whose
    referenced span does not hash to its curated checksum raises
    :class:`~lantern.literature.models.QuoteNotFoundError` — the seed set is
    never completed by weakening the check. The resolved span is then bound as
    the claim's verbatim quote and re-validated by the card validator.
    """
    by_id = {source.source_id: source for source in sources}
    cards: list[EvidenceCard] = []
    built_specs: list[SeedCardSpec] = []
    missing: list[str] = []
    spec_by_card_id: dict[str, SeedCardSpec] = {}
    for spec in specs:
        source = by_id.get(spec.source_id)
        if source is None:
            missing.append(spec.source_id)
            continue
        if source.corpus_release != corpus_release:
            raise LiteratureRecordError(
                f"seed card {spec.key!r}: source {spec.source_id!r} was captured in "
                f"corpus release {source.corpus_release!r}, not {corpus_release!r}"
            )
        card_id = derive_card_id(source.source_id, corpus_release)
        claims = tuple(
            Claim.from_source(
                source=source,
                card_id=card_id,
                text=claim_spec.text,
                quote=resolve_quote_ref(
                    source,
                    claim_spec.quote_ref,
                    label=f"seed card {spec.key!r} claim {index}",
                ),
                assertion_method=claim_spec.assertion_method,
                asserted_by=SEEDED_BY,
                experimental_system=claim_spec.experimental_system,
                cancer_types=claim_spec.cancer_types,
            )
            for index, claim_spec in enumerate(spec.claims)
        )
        card = EvidenceCard(
            card_id=card_id,
            corpus_release=corpus_release,
            source=source,
            claims=claims,
            tier_assigned=spec.tier_assigned,
            tier_method=spec.tier_method,
            tier_asserted_by=(
                None
                if spec.tier_method is None
                else (
                    "mechanical (Europe PMC source metadata)"
                    if spec.tier_method == "source_metadata"
                    else SEEDED_BY
                )
            ),
            tier_rationale_quote=(
                None
                if spec.tier_rationale_ref is None
                else resolve_quote_ref(
                    source,
                    spec.tier_rationale_ref,
                    label=f"seed card {spec.key!r} tier rationale",
                )
            ),
            trial_registry_ids=spec.trial_registry_ids,
            identity_unverified=spec.identity_unverified,
            identity_note=spec.identity_note,
            created_at=created_at,
        )
        cards.append(card)
        built_specs.append(spec)
        spec_by_card_id[card_id] = spec
    return SeedCardSet(
        corpus_release=corpus_release,
        cards=tuple(cards),
        specs=tuple(built_specs),
        missing_source_ids=tuple(missing),
        spec_by_card_id=spec_by_card_id,
    )
