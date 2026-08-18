"""Literature evidence records: three authority levels that are never merged.

Groundwork 0006 §4.1 fixes the shape of this subsystem: a fetched payload, an
interpreted claim about it, and a model's judgement of that claim are three
DIFFERENT kinds of statement, and LANTERN stores them in three different record
types so no rendering step can quietly promote one into another.

1. :class:`SourceRecord` — verbatim from the Europe PMC API. Nothing here is
   interpreted; every field is either a field the API returned or a custody
   field (``retrieved_at``, ``query_string``, ``api_endpoint``,
   ``raw_payload_path``, ``raw_payload_sha256``, ``corpus_release``) recording
   how the bytes were obtained. ``cited_by_count`` is recorded and is NEVER a
   ranking signal.
2. :class:`Claim` / :class:`EvidenceCard` — the interpreted layer. A claim is
   UNCONSTRUCTABLE without a ``source_id`` and a verbatim ``quote``, and the
   card validator re-checks that quote against the stored source text.
3. :class:`StanceRecord` — a review-stage judgement, stored separately so it can
   never be mistaken for a claim. Defined here for M-L5; **nothing in this
   module calls an LLM**, and no LLM caller exists yet.

The "no LLM summary without its source" guarantee is four layers deep
(0006 §4.1), and three of them live here:

* **Type level** — ``source_id`` and ``quote`` have no defaults; every model is
  ``frozen=True, extra="forbid"``. There is no constructor path to a sourceless
  claim, and no path to a stance record carrying a numeric confidence.
* **Validator level** — :meth:`EvidenceCard` resolves each claim against its
  source and asserts the normalized quote appears in the stored source text at
  the recorded locator. A hallucinated quote cannot be constructed.
* **Provenance level** — :func:`claim_provenance_record` requires the
  ``imported_artifact`` record id of the raw API response, and an
  ``llm_assisted`` claim can only ever emit ``kind="hypothesis"``. An LLM-derived
  record may never be ``kind="result"`` or ``kind="source_dataset"``.

The fourth layer (storage: ``claims.source_id`` is a foreign key, and writes
re-validate quotes against the stored source) lives in
:mod:`lantern.literature.store`.

Tier honesty (0003 §5.7, 0006 §4.1): the ``evidence_tier`` enum has ONE
definition — :data:`lantern.discover.config.EvidenceTier` — re-exported here so
it cannot drift. A card's ``tier_mechanical`` is a computed property derived
from the source's own metadata (``SRC:PPR`` → preprint; ``Review`` pub type →
review_commentary) and therefore cannot be falsified; an assigned tier that
contradicts it is rejected. An LLM can never upgrade a preprint to a
peer-reviewed tier, and ``clinical_trial_result`` is rejected without a
published result identifier.

Nothing in this module retrieves anything, computes a statistic, or makes a
statement about treatment. Records here are bibliographic facts about what has
been published, plus custody of the bytes that carried them.
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import TYPE_CHECKING, Annotated, Any, Final, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from lantern.discover.config import NOVELTY_SCOPE, EvidenceTier
from lantern.provenance import ProvenanceKind, ProvenanceRecord, collect_software_versions

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = [
    "ABSTRACT_REDISTRIBUTION_NOTE",
    "CITED_BY_COUNT_NOTE",
    "LICENSE_POLICY",
    "NON_EVIDENCE_TIERS",
    "NOVELTY_ABSENCE_SENTENCE",
    "NOVELTY_SCOPE_VERSIONS",
    "SCHEMA_VERSION",
    "SECTION_ABSTRACT",
    "SECTION_FULL_TEXT",
    "TEXT_SEPARATOR",
    "AssertionMethod",
    "Claim",
    "EntityChannel",
    "EntityMention",
    "EvidenceCard",
    "EvidenceTier",
    "ExecutedQuery",
    "FullTextStatus",
    "HumanReviewStatus",
    "LicenseClass",
    "LiteratureRecordError",
    "MatchStatus",
    "NoveltyOutcome",
    "NoveltySearchRecord",
    "QuoteLocator",
    "QuoteNotFoundError",
    "SourceRecord",
    "Stance",
    "StanceMethod",
    "StanceRecord",
    "TierMethod",
    "card_dict",
    "claim_provenance_record",
    "classify_license",
    "derive_card_id",
    "derive_claim_id",
    "derive_mention_id",
    "derive_search_id",
    "derive_stance_id",
    "locate_quote",
    "mechanical_tier",
    "normalize_ws",
    "novelty_provenance_record",
    "quote_is_verbatim",
    "sha256_text",
    "source_provenance_record",
    "stance_provenance_record",
]

#: Schema version of the literature record set (ADR-0017).
SCHEMA_VERSION: Final = 1

#: Separator joining abstract and full text into the single addressable string
#: quote locators index into. Always present, so offsets are stable whether or
#: not either part is available.
TEXT_SEPARATOR: Final = "\n\n"

SECTION_ABSTRACT: Final = "abstract"
SECTION_FULL_TEXT: Final = "full_text"

#: Recorded on every source, used by nothing. Citation counts measure attention,
#: not evidence, and ranking by them was measured to be worthless on this corpus
#: (0006 §4.2: the top-3-by-citation for WRN x MSI were three generic reviews).
CITED_BY_COUNT_NOTE: Final = (
    "cited_by_count is recorded verbatim for provenance and is NEVER used as a "
    "ranking, relevance or evidence signal."
)

#: The abstract tier of the licensing three-way split (0006 §3.4). Abstracts are
#: storable, indexable and embeddable for internal research; the text itself is
#: not blanket-licensed for redistribution.
ABSTRACT_REDISTRIBUTION_NOTE: Final = (
    "Abstract text is stored for local research use only and is NOT "
    "redistributable: NLM states some abstracts may be protected by copyright. "
    'Attribution required by NLM terms: "Courtesy of the U.S. National Library '
    'of Medicine".'
)

#: Verbatim sentence every NOVELTY-CHECKED-NEGATIVE record must carry, so a
#: recorded absence can never be read as a novelty claim (0006 §4.2).
NOVELTY_ABSENCE_SENTENCE: Final = (
    "This records the ABSENCE OF RETRIEVED EVIDENCE within the recorded search "
    "scope, not evidence of novelty. Nothing outside the queries, databases and "
    "date window listed on this record was searched."
)

#: Tiers that can never satisfy an evidence layer, whatever else a card carries.
#: ``review_commentary``: CLAUDE.md policy (a review is not primary evidence).
#: ``trial_registry_record``: 0003 §5.7 (a registered trial is not a result).
#: NOTE Discovery Mode v1 counts NO literature layer at all (ADR-0014); this
#: constant exists so that a future layer rule cannot silently count either one.
NON_EVIDENCE_TIERS: Final = ("review_commentary", "trial_registry_record")


class LiteratureRecordError(ValueError):
    """A literature record violates a schema invariant.

    A ``ValueError`` deliberately: pydantic re-raises it as a
    ``ValidationError`` carrying this message, so one ``except ValueError``
    catches every record rejection whether it came from a field constraint, a
    cross-field validator, or a direct call — the contract every caller in the
    codebase already relies on. Direct calls (``locate_quote``,
    ``Claim.validate_against``, the store's write paths) still raise the
    specific subclass unwrapped.
    """


class QuoteNotFoundError(LiteratureRecordError):
    """A quote does not appear verbatim in the stored source text."""


def normalize_ws(text: str) -> str:
    """Collapse all whitespace runs to single spaces and strip the ends.

    Verbatim comparison is whitespace-insensitive because API payloads wrap
    lines arbitrarily; it is insensitive to nothing else.
    """
    return " ".join(text.split())


def sha256_text(text: str) -> str:
    """Return the lowercase hex sha256 of ``text`` encoded as UTF-8."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _normalized_with_offsets(text: str) -> tuple[str, list[int]]:
    """Return ``normalize_ws(text)`` plus each output char's index in ``text``."""
    chars: list[str] = []
    offsets: list[int] = []
    pending_space = False
    for index, char in enumerate(text):
        if char.isspace():
            pending_space = bool(chars)
            continue
        if pending_space:
            chars.append(" ")
            offsets.append(index)
            pending_space = False
        chars.append(char)
        offsets.append(index)
    return "".join(chars), offsets


def quote_is_verbatim(quote: str, text: str) -> bool:
    """Return whether ``quote`` appears in ``text`` up to whitespace normalization."""
    normalized = normalize_ws(quote)
    return bool(normalized) and normalized in normalize_ws(text)


def _require_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamps must be timezone-aware (UTC)")
    return value


#: Timezone-aware timestamp (naive datetimes are rejected).
UtcDatetime = Annotated[datetime, AfterValidator(_require_utc)]
#: Lowercase 64-character hex digest.
Sha256Hex = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
#: Corpus release id: ``<utc-date>-<n>`` (0006 §4.3), the pin for an unpinnable
#: moving source under the CLAUDE.md Data Release Policy.
CorpusRelease = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}-\d+$")]

#: PMC's three machine-readable licence groupings, verbatim in meaning
#: (0006 §3.4). ``other_or_unknown`` covers a null licence, a custom licence and
#: "no machine-readable Creative Commons license" alike — all default to NO
#: redistribution.
LicenseClass = Literal["commercial_use_allowed", "non_commercial_only", "other_or_unknown"]

#: Export policy per licence class, gated on the STORED per-article licence.
LICENSE_POLICY: Final[dict[LicenseClass, str]] = {
    "commercial_use_allowed": (
        "Full text redistributable with attribution (CC0 / CC BY / CC BY-SA / CC BY-ND)."
    ),
    "non_commercial_only": (
        "Full text stored for internal research only; NOT redistributable "
        "(CC BY-NC / CC BY-NC-SA / CC BY-NC-ND)."
    ),
    "other_or_unknown": (
        "No machine-readable redistribution grant (null, custom or unstated "
        "licence): stored for internal research only, NEVER redistributed."
    ),
}

#: Outcome of the OA full-text probe. ``unavailable`` is a FACT with its HTTP
#: code, not a failure: isOpenAccess=Y is not a promise of retrievable full text
#: (0006 §3.6 trap 2, measured on PMC6580861). ``not_open_access`` records that
#: closed text was never fetched — LANTERN never routes literature acquisition
#: through browser automation or a CF-bypass path (0006 §3.4).
FullTextStatus = Literal["retrieved", "not_attempted", "unavailable", "not_open_access"]

#: How a claim was asserted. Only ``llm_assisted`` may be model-derived, and it
#: is the only one whose provenance record is a ``hypothesis``.
AssertionMethod = Literal[
    "source_verbatim", "source_metadata", "third_party_annotation", "llm_assisted"
]

#: Who assigned the tier. ``llm_proposed`` can never override a mechanical tier.
TierMethod = Literal["source_metadata", "llm_proposed", "human_confirmed"]

#: Provenance-distinct channels an entity mention can arrive through. The
#: Europe PMC Annotations API (``third_party_annotation``) is a recall aid with
#: attribution, never authority (0006 §4.1).
EntityChannel = Literal["source_metadata", "third_party_annotation", "llm_assisted"]

#: Whether a mention reconciled against LANTERN's DepMap symbol space. Unmatched
#: mentions are RECORDED as unmatched, never dropped (Development Principle 11).
MatchStatus = Literal["matched", "unmatched", "ambiguous"]

#: Review-stage judgement vocabulary (0006 §4.1c).
Stance = Literal["supports", "contradicts", "unrelated", "insufficient_text"]

#: How a stance was produced.
StanceMethod = Literal["llm_assisted", "rule_based", "human"]

#: Human disposition of a stance record.
HumanReviewStatus = Literal["unreviewed", "agreed", "corrected"]

#: The novelty outcome vocabulary (0006 §4.2), used EXACTLY as written.
#: ``UNCHECKED-NOVEL`` is preserved verbatim from Discovery v1 and means the
#: subsystem was disabled — it is never a novelty claim.
NoveltyOutcome = Literal[
    "KNOWN-BASELINE",
    "KNOWN-LITERATURE",
    "NOVELTY-CHECKED-NEGATIVE",
    "NOVELTY-AMBIGUOUS-SYMBOL",
    "NOVELTY-CHECK-FAILED",
    "UNCHECKED-NOVEL",
]

#: Versioned registry of novelty-check scope strings, one entry per checker
#: release (ADR-0017). Discovery v1's ``NOVELTY_SCOPE`` is entry ``v1``; a
#: literature-backed checker registers its own key rather than redefining the
#: string in place, so every stored card's scope stays resolvable. Replacing
#: ``NoveltyBaseline._check_scope``'s hard equality with a lookup here is a
#: BREAKING contract change scheduled for M-L7.
NOVELTY_SCOPE_VERSIONS: Final[dict[str, str]] = {
    "v1-dossier-baseline-only": NOVELTY_SCOPE,
    "v2-lexical-europepmc": (
        "frozen fielded Europe PMC title/abstract queries (M-L4 lexical checker): "
        "the frozen dossier baseline is evaluated first and is dispositive; then "
        "each candidate symbol and its declared aliases are searched with the "
        "query templates frozen in the check config, over BOTH the local corpus "
        "snapshot (named by corpus_release) and live Europe PMC probes. NO "
        "semantic/embedding channel and NO LLM review stage are part of this "
        "scope: nothing here judges whether a retrieved record supports or "
        "contradicts a candidate, only that it was retrieved."
    ),
    "v3-lexical-europepmc": (
        "frozen fielded Europe PMC title/abstract queries (M-L4 lexical checker, "
        "second release): identical decision ladder to v2-lexical-europepmc, with "
        "three scope changes. (1) Every template carries an explicit SRC "
        "restriction, so the databases a query declares are the databases Europe "
        "PMC actually searches. (2) The MSI term block is defined once and shared "
        "by the evidence, preprint and ambiguity templates, so the ambiguity "
        "probe's hit set is a superset of the evidence probes it gates by "
        "construction. (3) The ambiguity ceiling's calibration was re-measured "
        "against the frozen ambiguity template itself, not a neighbouring query. "
        "NO semantic/embedding channel and NO LLM review stage are part of this "
        "scope: nothing here judges whether a retrieved record supports or "
        "contradicts a candidate, only that it was retrieved."
    ),
    "v4-lexical-plus-semantic-qwen3-8b": (
        "the v3-lexical-europepmc scope PLUS an additional dense-retrieval recall "
        "channel (M-L6): every frozen fielded query of v3 still runs over both the "
        "local snapshot and live Europe PMC, and in addition each candidate symbol "
        "and alias is embedded into a natural-language retrieval query and matched "
        "by brute-force cosine similarity against a local Qwen3-Embedding-8B index "
        "of the same corpus snapshot's stored titles and abstracts. The semantic "
        "channel ADDS retrieved records; it never removes, replaces or overrides a "
        "lexical result, and it is bound by the SAME evidence rules as the lexical "
        "channel — a retrieved record becomes a quote-bound card only when a "
        "verbatim span naming the symbol can be extracted from the stored text, so "
        "a dense hit can never upgrade an outcome on similarity alone. The channel's "
        "admission rule, model id and revision, vector dimension, top-k, similarity "
        "threshold and whether a reranker ran are recorded on every search record. "
        "Only titles and abstracts are embedded (parity with the lexical arm, which "
        "searches TITLE_ABS), so stored full text is outside this scope. NO LLM "
        "review stage is part of this scope: nothing here judges whether a "
        "retrieved record supports or contradicts a candidate, only that it was "
        "retrieved and by which channel."
    ),
}

#: Scope fields an ENABLED semantic channel must fill in. A dense channel that
#: searched with an unrecorded depth, threshold or admission rule cannot support
#: an auditable NOVELTY-CHECKED-NEGATIVE (0006 §4.2).
_SEMANTIC_SCOPE_FIELDS: Final = (
    "semantic_channel_name",
    "embedding_model_revision",
    "embedding_dim",
    "semantic_top_k",
    "semantic_similarity_threshold",
    "semantic_admission_rule",
)

_NON_REDISTRIBUTABLE: Final = ("non_commercial_only", "other_or_unknown")
_REVIEW_PUB_TYPES: Final = ("review", "review-article")
_PREPRINT_SOURCE_DB: Final = "PPR"
_CLINICAL_TRIAL_PREFIX: Final = "clinical trial"


def classify_license(license_raw: str | None) -> LicenseClass:
    """Map a raw Europe PMC ``license`` string to its PMC grouping.

    A null, empty, custom or unrecognized licence classifies as
    ``other_or_unknown`` — the no-redistribution default. 34 of 200 sampled
    corpus records carried a null licence (0006 §3.3), so this is the common
    case, not an edge case.
    """
    if license_raw is None:
        return "other_or_unknown"
    value = normalize_ws(license_raw).lower().replace("_", "-")
    if not value:
        return "other_or_unknown"
    compact = value.replace(" ", "-")
    if compact.startswith("cc-by-nc") or compact.startswith("cc-nc"):
        return "non_commercial_only"
    if compact in {"cc0", "cc-0"} or compact.startswith("cc0-"):
        return "commercial_use_allowed"
    if compact in {"cc-by", "cc-by-sa", "cc-by-nd"} or compact.startswith(
        ("cc-by-4", "cc-by-3", "cc-by-sa-", "cc-by-nd-")
    ):
        return "commercial_use_allowed"
    return "other_or_unknown"


def mechanical_tier(*, source_db: str, pub_type_list: Sequence[str]) -> EvidenceTier | None:
    """Derive the tier assignable from source metadata alone — no model involved.

    Two separations are machine-derivable and both are load-bearing (0003 §5.7):
    ``SRC:PPR`` is a preprint (not peer reviewed), and a ``Review`` publication
    type is review/commentary (never primary evidence). Returns ``None`` when the
    metadata decides nothing: ``cell_culture`` vs ``animal`` vs
    ``human_observational`` is NOT derivable from any verified API field
    (0006 §3.8), and a ``Clinical Trial`` publication type is a candidate for
    human review, never an automatic ``clinical_trial_result``.
    """
    if source_db.strip().upper() == _PREPRINT_SOURCE_DB:
        return "preprint"
    for pub_type in pub_type_list:
        if pub_type.strip().lower() in _REVIEW_PUB_TYPES:
            return "review_commentary"
    return None


def derive_card_id(source_id: str, corpus_release: str) -> str:
    """Deterministic card id for one source within one corpus release."""
    return f"card-{sha256_text(f'{source_id}|{corpus_release}')[:12]}"


def derive_claim_id(card_id: str, quote: str, text: str) -> str:
    """Deterministic claim id from the card, the verbatim quote and the claim text."""
    return f"claim-{sha256_text(f'{card_id}|{normalize_ws(quote)}|{normalize_ws(text)}')[:12]}"


def derive_mention_id(card_id: str, entity_type: str, surface_form: str, provider: str) -> str:
    """Deterministic entity-mention id (provider kept, so channels never collapse)."""
    key = f"{card_id}|{entity_type}|{normalize_ws(surface_form)}|{provider}"
    return f"mention-{sha256_text(key)[:12]}"


def derive_stance_id(candidate_id: str, claim_id: str, run_id: str, method: str) -> str:
    """Deterministic stance id for one (candidate, claim) judged in one run."""
    return f"stance-{sha256_text(f'{candidate_id}|{claim_id}|{run_id}|{method}')[:12]}"


def derive_search_id(run_id: str, candidate_symbol: str, scope_version: str) -> str:
    """Deterministic novelty-search id for one candidate in one run and scope."""
    return f"search-{sha256_text(f'{run_id}|{candidate_symbol}|{scope_version}')[:12]}"


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SourceRecord(_Frozen):
    """One Europe PMC record, verbatim, with custody of the bytes it came from.

    Every field is either returned by ``resultType=core`` or records how the
    payload was obtained. Nothing here is interpreted: no tier, no relevance, no
    summary. ``license_raw`` is the API's own string and ``license_class`` is
    its mechanical PMC grouping — a validator rejects any hand-assigned class
    that disagrees, so a licence cannot be quietly upgraded.

    Closed access is a fact, not a gap: when ``is_open_access`` is not true the
    record carries ``full_text_status="not_open_access"`` and NO full text.
    LANTERN never fetches closed text by any route.

    Path anchoring: ``raw_payload_path`` and ``full_text_path`` are recorded
    RELATIVE TO THE DATA ROOT (the ``data/`` directory the store was opened
    on), not to the repository root or the current working directory. The
    resolved data root travels in the store's provenance parameters and in
    every literature-check run config, so the custody pointers resolve without
    knowing the store's internal convention.
    """

    source_id: str = Field(min_length=3)
    source_db: str = Field(min_length=1)
    external_id: str = Field(min_length=1)
    pmid: str | None = None
    pmcid: str | None = None
    doi: str | None = None
    title: str = Field(min_length=1)
    author_string: str | None = None
    author_list: tuple[str, ...] = ()
    journal_title: str | None = None
    first_publication_date: str | None = None
    abstract_text: str | None = None
    full_text: str | None = None
    source_url: str = Field(min_length=1)
    full_text_url_list: tuple[str, ...] = ()
    # --- raw carriers: recorded, never interpreted ---
    pub_type_list: tuple[str, ...] = ()
    is_open_access: bool | None = None
    in_epmc: bool | None = None
    is_retracted: bool | None = None
    mesh_heading_list: tuple[str, ...] = ()
    chemical_list: tuple[str, ...] = ()
    cited_by_count: int | None = Field(default=None, ge=0)
    # --- licensing (0006 §3.4 three-way split) ---
    license_raw: str | None = None
    license_class: LicenseClass
    full_text_status: FullTextStatus
    full_text_http_status: int | None = None
    # --- full-text custody: the XML bytes have their own checksum, distinct
    # from raw_payload_sha256 (which anchors the SEARCH page, a payload that
    # does not contain the full text). Both are data_root-relative.
    full_text_path: str | None = None
    full_text_sha256: Sha256Hex | None = None
    # --- custody ---
    retrieved_at: UtcDatetime
    query_string: str = Field(min_length=1)
    api_endpoint: str = Field(min_length=1)
    api_version: str | None = None
    raw_payload_path: str = Field(min_length=1)
    raw_payload_sha256: Sha256Hex
    corpus_release: CorpusRelease

    @property
    def searchable_text(self) -> str:
        """Abstract and full text joined by :data:`TEXT_SEPARATOR`.

        This exact string is what quote locators index into, so offsets are
        reproducible from the stored record alone.
        """
        return f"{self.abstract_text or ''}{TEXT_SEPARATOR}{self.full_text or ''}"

    @property
    def mechanical_tier(self) -> EvidenceTier | None:
        """Tier derivable from this record's own metadata, or ``None``."""
        return mechanical_tier(source_db=self.source_db, pub_type_list=self.pub_type_list)

    @property
    def clinical_trial_pub_type(self) -> bool:
        """Whether a ``Clinical Trial*`` publication type is present (a PRIOR, not a tier)."""
        return any(
            pub_type.strip().lower().startswith(_CLINICAL_TRIAL_PREFIX)
            for pub_type in self.pub_type_list
        )

    @property
    def has_publication_identifier(self) -> bool:
        """Whether the record carries a DOI, PMID or PMCID (i.e. is a publication)."""
        return any(value is not None for value in (self.doi, self.pmid, self.pmcid))

    @property
    def may_redistribute_full_text(self) -> bool:
        """Whether the stored full text carries a redistribution grant."""
        return self.full_text is not None and self.license_class == "commercial_use_allowed"

    @property
    def redistribution_note(self) -> str:
        """Verbatim export policy for this record: abstract tier plus licence tier."""
        return f"{ABSTRACT_REDISTRIBUTION_NOTE} {LICENSE_POLICY[self.license_class]}"

    @model_validator(mode="after")
    def _check_record(self) -> SourceRecord:
        expected_id = f"{self.source_db}:{self.external_id}"
        if self.source_id != expected_id:
            raise LiteratureRecordError(
                f"source_id {self.source_id!r} must be {expected_id!r} "
                "(source database and external id, verbatim from the API)"
            )
        declared = classify_license(self.license_raw)
        if self.license_class != declared:
            raise LiteratureRecordError(
                f"license_class {self.license_class!r} contradicts license_raw "
                f"{self.license_raw!r}, which classifies as {declared!r}: the "
                "licence grouping is mechanical and cannot be hand-assigned"
            )
        if (self.full_text is not None) != (self.full_text_status == "retrieved"):
            raise LiteratureRecordError(
                "full_text and full_text_status must agree: text present iff "
                f"status is 'retrieved' (got status {self.full_text_status!r})"
            )
        if self.full_text is not None and self.is_open_access is not True:
            raise LiteratureRecordError(
                "full text may only be stored for an open-access record: closed "
                "full text is never fetched by any route (0006 §3.4)"
            )
        if self.full_text_status == "unavailable" and self.full_text_http_status is None:
            raise LiteratureRecordError(
                "full_text_status 'unavailable' must record the HTTP status it "
                "was observed with (0006 §3.6 trap 2)"
            )
        has_ft_custody = self.full_text_path is not None and self.full_text_sha256 is not None
        if self.full_text_status == "retrieved" and not has_ft_custody:
            raise LiteratureRecordError(
                "full_text_status 'retrieved' requires full_text_path AND "
                "full_text_sha256: quotes validate against searchable_text, so "
                "stored full text must carry its own byte custody, not only the "
                "search page's checksum"
            )
        if self.full_text_status != "retrieved" and (
            self.full_text_path is not None or self.full_text_sha256 is not None
        ):
            raise LiteratureRecordError(
                "full_text_path/full_text_sha256 may only be set when "
                f"full_text_status is 'retrieved' (got {self.full_text_status!r})"
            )
        if self.full_text_status == "not_open_access" and self.is_open_access is True:
            raise LiteratureRecordError(
                "full_text_status 'not_open_access' contradicts is_open_access=True"
            )
        return self


class QuoteLocator(_Frozen):
    """Where a quote sits in :attr:`SourceRecord.searchable_text`.

    ``char_start``/``char_end`` are offsets into that exact string, so a stored
    locator is checkable against the stored source with no extra context.
    """

    section: str = Field(min_length=1)
    char_start: int = Field(ge=0)
    char_end: int = Field(gt=0)

    @model_validator(mode="after")
    def _check_span(self) -> QuoteLocator:
        if self.char_end <= self.char_start:
            raise LiteratureRecordError(
                f"quote locator span must be non-empty and ordered: "
                f"[{self.char_start}, {self.char_end})"
            )
        return self


def locate_quote(source: SourceRecord, quote: str) -> QuoteLocator:
    """Locate ``quote`` in ``source`` and return its locator.

    Matching is whitespace-normalized (payloads wrap lines arbitrarily) but
    otherwise exact. Raises :class:`QuoteNotFoundError` when the span does not
    appear in the stored source text — which is the point: a quote that cannot
    be located cannot be stored.
    """
    normalized_quote = normalize_ws(quote)
    if not normalized_quote:
        raise QuoteNotFoundError("a quote cannot be empty or whitespace-only")
    text = source.searchable_text
    normalized_text, offsets = _normalized_with_offsets(text)
    position = normalized_text.find(normalized_quote)
    if position < 0:
        raise QuoteNotFoundError(
            f"quote is not verbatim in source {source.source_id!r}: {normalized_quote[:80]!r}"
        )
    char_start = offsets[position]
    char_end = offsets[position + len(normalized_quote) - 1] + 1
    abstract_length = len(source.abstract_text or "")
    section = SECTION_ABSTRACT if char_end <= abstract_length else SECTION_FULL_TEXT
    return QuoteLocator(section=section, char_start=char_start, char_end=char_end)


def _validate_quote(*, quote: str, locator: QuoteLocator, source: SourceRecord, label: str) -> None:
    """Raise unless ``quote`` is verbatim in ``source`` at ``locator``."""
    normalized_quote = normalize_ws(quote)
    if not normalized_quote:
        raise QuoteNotFoundError(f"{label}: a quote cannot be empty or whitespace-only")
    text = source.searchable_text
    if normalized_quote not in normalize_ws(text):
        raise QuoteNotFoundError(
            f"{label}: quote is not verbatim in source {source.source_id!r} "
            f"({normalized_quote[:80]!r})"
        )
    if locator.char_end > len(text):
        raise QuoteNotFoundError(
            f"{label}: quote locator [{locator.char_start}, {locator.char_end}) "
            f"runs past the {len(text)}-character source text"
        )
    span = text[locator.char_start : locator.char_end]
    if normalize_ws(span) != normalized_quote:
        raise QuoteNotFoundError(
            f"{label}: quote locator [{locator.char_start}, {locator.char_end}) "
            f"points at {normalize_ws(span)[:80]!r}, not at the recorded quote"
        )
    if locator.section == SECTION_ABSTRACT and locator.char_end > len(source.abstract_text or ""):
        raise QuoteNotFoundError(
            f"{label}: locator section is 'abstract' but the span extends beyond "
            "the stored abstract"
        )


class Claim(_Frozen):
    """One interpreted statement, bound to a verbatim span of its source.

    ``source_id`` and ``quote`` have no defaults: a claim with no citation is
    unconstructable, by type. ``text`` may paraphrase; ``quote`` may not — it is
    validated character-for-character (up to whitespace) against the stored
    source by :class:`EvidenceCard` and again at write time by the store.
    """

    claim_id: str = Field(min_length=1)
    card_id: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    quote_locator: QuoteLocator
    assertion_method: AssertionMethod
    asserted_by: str = Field(min_length=1)
    experimental_system: str | None = None
    cancer_types: tuple[str, ...] = ()

    @classmethod
    def from_source(
        cls,
        *,
        source: SourceRecord,
        card_id: str,
        text: str,
        quote: str,
        assertion_method: AssertionMethod,
        asserted_by: str,
        experimental_system: str | None = None,
        cancer_types: Sequence[str] = (),
    ) -> Claim:
        """Build a claim, locating ``quote`` in ``source`` (raises if absent)."""
        locator = locate_quote(source, quote)
        return cls(
            claim_id=derive_claim_id(card_id, quote, text),
            card_id=card_id,
            source_id=source.source_id,
            text=text,
            quote=quote,
            quote_locator=locator,
            assertion_method=assertion_method,
            asserted_by=asserted_by,
            experimental_system=experimental_system,
            cancer_types=tuple(cancer_types),
        )

    def validate_against(self, source: SourceRecord) -> None:
        """Raise unless this claim's source and quote match ``source`` exactly."""
        if source.source_id != self.source_id:
            raise LiteratureRecordError(
                f"claim {self.claim_id!r} cites source {self.source_id!r} but was "
                f"checked against {source.source_id!r}"
            )
        _validate_quote(
            quote=self.quote,
            locator=self.quote_locator,
            source=source,
            label=f"claim {self.claim_id!r}",
        )


class EntityMention(_Frozen):
    """One gene/chemical/disease mention, with the channel that produced it.

    Channels are provenance-distinct and never merged. An unmatched symbol is
    RECORDED as unmatched — never dropped — and two identifiers that may or may
    not denote the same thing are held separately under
    ``identity_unverified`` rather than merged (0003 §5.4 VVD-214 case).
    """

    mention_id: str = Field(min_length=1)
    card_id: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    entity_type: str = Field(min_length=1)
    surface_form: str = Field(min_length=1)
    channel: EntityChannel
    provider: str | None = None
    external_id: str | None = None
    matched_symbol: str | None = None
    match_status: MatchStatus
    identity_unverified: bool = False
    note: str | None = None

    @model_validator(mode="after")
    def _check_mention(self) -> EntityMention:
        if self.channel == "third_party_annotation" and not self.provider:
            raise LiteratureRecordError(
                f"entity mention {self.mention_id!r}: a third-party annotation "
                "must name its provider (attribution is what makes it usable)"
            )
        if self.match_status == "matched" and not self.matched_symbol:
            raise LiteratureRecordError(
                f"entity mention {self.mention_id!r}: match_status 'matched' "
                "requires the matched symbol"
            )
        if self.match_status != "matched" and self.matched_symbol:
            raise LiteratureRecordError(
                f"entity mention {self.mention_id!r}: match_status "
                f"{self.match_status!r} cannot carry a matched symbol"
            )
        if (self.identity_unverified or self.match_status == "ambiguous") and not self.note:
            raise LiteratureRecordError(
                f"entity mention {self.mention_id!r}: an unverified or ambiguous "
                "identity must record WHY, so the identifiers are held apart "
                "rather than silently merged"
            )
        return self


class EvidenceCard(_Frozen):
    """One source plus every claim and mention bound to it.

    The card is where the claim-to-citation binding is enforced: it holds the
    :class:`SourceRecord` itself, so its validator can resolve every claim's
    ``source_id`` and re-check every quote against the stored text. Construction
    fails on a hallucinated quote.

    Tier precedence is mechanical-wins. :attr:`tier_mechanical` is DERIVED from
    the source (not a stored field, so it cannot be falsified); when it is set,
    ``tier_assigned`` must equal it. A model may propose a tier only where the
    metadata decides nothing, and ``clinical_trial_result`` requires a published
    result identifier — a registry id is not a result.
    """

    card_id: str = Field(min_length=1)
    corpus_release: CorpusRelease
    source: SourceRecord
    claims: tuple[Claim, ...] = ()
    entities: tuple[EntityMention, ...] = ()
    tier_assigned: EvidenceTier | None = None
    tier_method: TierMethod | None = None
    tier_asserted_by: str | None = None
    tier_rationale_quote: str | None = None
    trial_registry_ids: tuple[str, ...] = ()
    identity_unverified: bool = False
    identity_note: str | None = None
    #: True when this card exists ONLY because a lexical query co-mentioned the
    #: candidate with the frozen terms (M-L4 retrieval). Such a card carries a
    #: bibliographic fact with no stance judged, so it can never satisfy an
    #: evidence layer regardless of its mechanical tier.
    is_comention_only: bool = False
    created_at: UtcDatetime
    provenance_ids: tuple[str, ...] = ()

    @property
    def tier_mechanical(self) -> EvidenceTier | None:
        """Tier derived from the source's own metadata — no model, unfalsifiable."""
        return self.source.mechanical_tier

    @property
    def tier_display(self) -> str:
        """Assigned tier, or ``"unrated"`` when no tier could be quoted (0006 §3.8)."""
        return self.tier_assigned if self.tier_assigned is not None else "unrated"

    @property
    def may_satisfy_evidence_layer(self) -> bool:
        """Whether this card's tier could ever count as an evidence layer.

        False for reviews, registry records, unrated cards and unjudged lexical
        co-mention cards (``is_comention_only``). Discovery v1 counts no
        literature layer at all (ADR-0014); this exists so a future rule cannot
        silently count a bibliographic fact as a biological one.
        """
        if self.is_comention_only:
            return False
        return self.tier_assigned is not None and self.tier_assigned not in NON_EVIDENCE_TIERS

    @property
    def claim_ids(self) -> tuple[str, ...]:
        """Ids of this card's claims, in order."""
        return tuple(claim.claim_id for claim in self.claims)

    @model_validator(mode="after")
    def _check_card(self) -> EvidenceCard:
        if self.corpus_release != self.source.corpus_release:
            raise LiteratureRecordError(
                f"card {self.card_id!r} declares corpus release "
                f"{self.corpus_release!r} but its source was captured in "
                f"{self.source.corpus_release!r}"
            )
        seen: set[str] = set()
        for claim in self.claims:
            if claim.card_id != self.card_id:
                raise LiteratureRecordError(
                    f"claim {claim.claim_id!r} belongs to card {claim.card_id!r}, "
                    f"not {self.card_id!r}"
                )
            if claim.claim_id in seen:
                raise LiteratureRecordError(f"duplicate claim id on card: {claim.claim_id!r}")
            seen.add(claim.claim_id)
            claim.validate_against(self.source)
        for mention in self.entities:
            if mention.card_id != self.card_id:
                raise LiteratureRecordError(
                    f"entity mention {mention.mention_id!r} belongs to card "
                    f"{mention.card_id!r}, not {self.card_id!r}"
                )
            if mention.source_id != self.source.source_id:
                raise LiteratureRecordError(
                    f"entity mention {mention.mention_id!r} cites source "
                    f"{mention.source_id!r}, not {self.source.source_id!r}"
                )
        if (self.tier_assigned is None) != (self.tier_method is None):
            raise LiteratureRecordError(
                f"card {self.card_id!r}: tier_assigned and tier_method must be set "
                "together (both unset means 'unrated', which is a legitimate state)"
            )
        if self.tier_assigned is not None and not self.tier_asserted_by:
            raise LiteratureRecordError(
                f"card {self.card_id!r}: an assigned tier must record who assigned it"
            )
        mechanical = self.tier_mechanical
        if mechanical is not None and self.tier_assigned != mechanical:
            raise LiteratureRecordError(
                f"card {self.card_id!r}: tier_assigned {self.tier_assigned!r} "
                f"contradicts the mechanical tier {mechanical!r} derived from the "
                "source metadata; the mechanical tier always wins"
            )
        if self.tier_method == "llm_proposed":
            if mechanical is not None:
                raise LiteratureRecordError(
                    f"card {self.card_id!r}: tier_method 'llm_proposed' is not "
                    f"permitted where the source metadata already decides the "
                    f"tier ({mechanical!r})"
                )
            if not self.tier_rationale_quote:
                raise LiteratureRecordError(
                    f"card {self.card_id!r}: an LLM-proposed tier requires a "
                    "verbatim rationale quote; an unquotable tier is 'unrated'"
                )
        if self.tier_rationale_quote is not None:
            label = f"card {self.card_id!r} tier rationale"
            try:
                locator = locate_quote(self.source, self.tier_rationale_quote)
            except QuoteNotFoundError as exc:
                raise QuoteNotFoundError(f"{label}: {exc}") from exc
            _validate_quote(
                quote=self.tier_rationale_quote,
                locator=locator,
                source=self.source,
                label=label,
            )
        if (
            self.tier_assigned == "clinical_trial_result"
            and not self.source.has_publication_identifier
        ):
            raise LiteratureRecordError(
                f"card {self.card_id!r}: 'clinical_trial_result' requires a "
                "published result (DOI/PMID/PMCID); a registry record is not a "
                "result — use 'trial_registry_record'"
            )
        if self.tier_assigned == "trial_registry_record" and not self.trial_registry_ids:
            raise LiteratureRecordError(
                f"card {self.card_id!r}: 'trial_registry_record' requires at least one registry id"
            )
        if self.identity_unverified and not self.identity_note:
            raise LiteratureRecordError(
                f"card {self.card_id!r}: identity_unverified must record why the "
                "identifiers are held apart rather than merged"
            )
        return self


class StanceRecord(_Frozen):
    """A review-stage judgement about one claim — stored apart from the claim.

    Defined now for M-L5; **no LLM caller exists in this workflow**. A stance is
    not a claim and not an evidence tier: it can never enter
    ``evidence_layer_count``, and it gates only the novelty flag (0006 §4.1c).

    There is deliberately NO confidence field of any kind. ``extra="forbid"``
    means one cannot be smuggled in at call time either: an arbitrary LLM
    confidence percentage is exactly what CLAUDE.md forbids.

    ``stance == "contradicts"`` records flow into ``literature_conflicts`` and
    are never resolved (reference case: van Wietmarschen 2020 MUS81 vs Ma 2026
    MRN).
    """

    stance_id: str = Field(min_length=1)
    candidate_id: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    claim_id: str = Field(min_length=1)
    stance: Stance
    quote: str | None = None
    quote_locator: QuoteLocator | None = None
    rationale: str = Field(min_length=1)
    method: StanceMethod
    model_id: str | None = None
    model_provider: str | None = None
    model_revision: str | None = None
    endpoint: str | None = None
    prompt_template_sha256: Sha256Hex | None = None
    temperature: float | None = Field(default=None, ge=0.0)
    seed: int | None = None
    run_id: str = Field(min_length=1)
    reviewed_at: UtcDatetime
    human_review_status: HumanReviewStatus = "unreviewed"
    human_reviewer: str | None = None

    def validate_against(self, source: SourceRecord) -> None:
        """Raise unless the stance's quote (when present) is verbatim in ``source``."""
        if source.source_id != self.source_id:
            raise LiteratureRecordError(
                f"stance {self.stance_id!r} cites source {self.source_id!r} but was "
                f"checked against {source.source_id!r}"
            )
        if self.quote is None or self.quote_locator is None:
            return
        _validate_quote(
            quote=self.quote,
            locator=self.quote_locator,
            source=source,
            label=f"stance {self.stance_id!r}",
        )

    @model_validator(mode="after")
    def _check_stance(self) -> StanceRecord:
        if (self.quote is None) != (self.quote_locator is None):
            raise LiteratureRecordError(
                f"stance {self.stance_id!r}: quote and quote_locator must be set together"
            )
        if self.stance in {"supports", "contradicts"} and self.quote is None:
            raise LiteratureRecordError(
                f"stance {self.stance_id!r}: a {self.stance!r} stance requires a "
                "verbatim quote — an unquotable judgement is 'insufficient_text'"
            )
        model_fields = {
            "model_id": self.model_id,
            "model_provider": self.model_provider,
            "prompt_template_sha256": self.prompt_template_sha256,
            "temperature": self.temperature,
            "seed": self.seed,
        }
        if self.method == "llm_assisted":
            missing = sorted(name for name, value in model_fields.items() if value is None)
            if missing:
                raise LiteratureRecordError(
                    f"stance {self.stance_id!r}: an LLM-assisted stance must record "
                    f"its instrument in full; missing {missing}"
                )
        else:
            present = sorted(name for name, value in model_fields.items() if value is not None)
            if present or self.model_revision is not None or self.endpoint is not None:
                raise LiteratureRecordError(
                    f"stance {self.stance_id!r}: a {self.method!r} stance must not "
                    f"carry model fields {present or [self.method]}"
                )
        if self.human_review_status != "unreviewed" and not self.human_reviewer:
            raise LiteratureRecordError(
                f"stance {self.stance_id!r}: human_review_status "
                f"{self.human_review_status!r} must record the reviewer"
            )
        if self.human_review_status == "unreviewed" and self.human_reviewer:
            raise LiteratureRecordError(
                f"stance {self.stance_id!r}: a reviewer is recorded but the status "
                "is still 'unreviewed'"
            )
        return self


class ExecutedQuery(_Frozen):
    """One query actually executed against a corpus API, with its outcome.

    A query with no ``hit_count`` MUST carry an error: a failed search is never
    recorded as a search that found nothing.
    """

    query_string: str = Field(min_length=1)
    databases: tuple[str, ...] = Field(min_length=1)
    synonym: bool
    api_endpoint: str = Field(min_length=1)
    api_version: str | None = None
    result_type: str | None = None
    page_size: int | None = Field(default=None, ge=1)
    hit_count: int | None = Field(default=None, ge=0)
    http_status: int | None = None
    error: str | None = None
    executed_at: UtcDatetime

    @property
    def failed(self) -> bool:
        """Whether this query failed (and therefore proves nothing)."""
        return self.error is not None

    @model_validator(mode="after")
    def _check_query(self) -> ExecutedQuery:
        if (self.hit_count is None) == (self.error is None):
            raise LiteratureRecordError(
                f"query {self.query_string!r}: record EITHER a hit count (the "
                "query succeeded) OR an error (it failed) — never both, never "
                "neither, because a failed query is not a zero-hit query"
            )
        return self


class NoveltySearchRecord(_Frozen):
    """What was searched, in what scope, by which instrument — and what came back.

    This record is what makes ``NOVELTY-CHECKED-NEGATIVE`` honest. Without it,
    "nothing found" is indistinguishable from "nothing searched", which is
    exactly how a false novelty claim is manufactured (0006 §4.2).
    """

    search_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    candidate_symbol: str = Field(min_length=1)
    aliases_searched: tuple[str, ...] = ()
    alias_coverage_gaps: tuple[str, ...] = ()
    queries: tuple[ExecutedQuery, ...] = ()
    date_window: str | None = None
    corpus_release: CorpusRelease
    scope_version: str = Field(min_length=1)
    scope_sentence: str = Field(min_length=1)
    outcome: NoveltyOutcome
    ambiguity_ceiling: int | None = Field(default=None, ge=0)
    semantic_channel: Literal["enabled", "disabled"] = "disabled"
    #: Which dense channel ran, by name — "semantic" alone is not a scope, because
    #: every degradation rung is a different model and therefore a different index
    #: (0006 §4.3 index-separation rule, §4.4 degradation ladder).
    semantic_channel_name: str | None = None
    embedding_model_id: str | None = None
    embedding_model_revision: str | None = None
    embedding_dim: int | None = Field(default=None, ge=1)
    embedding_corpus_size: int | None = Field(default=None, ge=0)
    semantic_top_k: int | None = Field(default=None, ge=1)
    semantic_similarity_threshold: float | None = None
    #: What a dense hit must satisfy before it is admitted as a retrieved record.
    #: Recorded verbatim so a negative outcome states the filter it passed through.
    semantic_admission_rule: str | None = None
    semantic_reranker_model_id: str | None = None
    semantic_reranker_revision: str | None = None
    review_model_id: str | None = None
    review_prompt_template_sha256: Sha256Hex | None = None
    supporting_claim_ids: tuple[str, ...] = ()
    baseline_entry_gene: str | None = None
    failure_detail: str | None = None
    searched_at: UtcDatetime

    @property
    def total_hits(self) -> int:
        """Sum of hit counts over the successful queries."""
        return sum(query.hit_count or 0 for query in self.queries)

    @property
    def failed_queries(self) -> tuple[ExecutedQuery, ...]:
        """The queries that errored (each one voids a negative outcome)."""
        return tuple(query for query in self.queries if query.failed)

    @model_validator(mode="after")
    def _check_search(self) -> NoveltySearchRecord:
        if self.scope_version not in NOVELTY_SCOPE_VERSIONS:
            raise LiteratureRecordError(
                f"scope_version {self.scope_version!r} is not in the scope registry "
                f"{sorted(NOVELTY_SCOPE_VERSIONS)}: every checker release registers "
                "its scope string before it can record a search"
            )
        if (self.semantic_channel == "enabled") != (self.embedding_model_id is not None):
            raise LiteratureRecordError(
                f"search {self.search_id!r}: semantic_channel 'enabled' requires an "
                "embedding model id, and 'disabled' forbids one — a degraded "
                "channel is recorded, never silent"
            )
        if self.semantic_channel == "enabled" and self.embedding_corpus_size is None:
            raise LiteratureRecordError(
                f"search {self.search_id!r}: an enabled semantic channel must record "
                "the size of the corpus it searched"
            )
        # An enabled dense channel widens what was searched, so it must widen what
        # is WRITTEN DOWN by exactly as much: a NOVELTY-CHECKED-NEGATIVE produced
        # with an unrecorded retrieval depth, threshold or admission rule is not an
        # auditable scope (0006 §4.2/§4.3).
        if self.semantic_channel == "enabled":
            missing = [name for name in _SEMANTIC_SCOPE_FIELDS if getattr(self, name) is None]
            if missing:
                raise LiteratureRecordError(
                    f"search {self.search_id!r}: an enabled semantic channel must record "
                    f"its full scope; missing {missing}. A dense channel searched with an "
                    "unrecorded depth, threshold or admission rule cannot support an "
                    "auditable negative."
                )
        else:
            present = [
                name
                for name in (
                    *_SEMANTIC_SCOPE_FIELDS,
                    "semantic_reranker_model_id",
                    "semantic_reranker_revision",
                )
                if getattr(self, name) is not None
            ]
            if present:
                raise LiteratureRecordError(
                    f"search {self.search_id!r}: semantic_channel is 'disabled' but "
                    f"{present} are set — a channel that did not run has no scope"
                )
        if (self.semantic_reranker_model_id is None) != (self.semantic_reranker_revision is None):
            raise LiteratureRecordError(
                f"search {self.search_id!r}: a reranker is recorded by id AND pinned "
                "revision together, or not at all"
            )
        if self.outcome == "NOVELTY-CHECKED-NEGATIVE":
            if not self.queries:
                raise LiteratureRecordError(
                    f"search {self.search_id!r}: NOVELTY-CHECKED-NEGATIVE requires the "
                    "executed queries — an unrecorded scope is not a negative result"
                )
            if self.failed_queries:
                raise LiteratureRecordError(
                    f"search {self.search_id!r}: {len(self.failed_queries)} query/queries "
                    "failed, so the outcome is NOVELTY-CHECK-FAILED; a failure is never "
                    "downgraded to a negative"
                )
            if self.total_hits:
                raise LiteratureRecordError(
                    f"search {self.search_id!r}: NOVELTY-CHECKED-NEGATIVE contradicts "
                    f"{self.total_hits} retrieved hits"
                )
            if self.scope_sentence != NOVELTY_ABSENCE_SENTENCE:
                raise LiteratureRecordError(
                    f"search {self.search_id!r}: NOVELTY-CHECKED-NEGATIVE must carry the "
                    "verbatim absence-of-evidence sentence (NOVELTY_ABSENCE_SENTENCE)"
                )
        if self.outcome == "KNOWN-LITERATURE" and not self.supporting_claim_ids:
            raise LiteratureRecordError(
                f"search {self.search_id!r}: KNOWN-LITERATURE requires at least one "
                "supporting claim id bound to a verbatim quote"
            )
        if self.outcome == "KNOWN-BASELINE" and not self.baseline_entry_gene:
            raise LiteratureRecordError(
                f"search {self.search_id!r}: KNOWN-BASELINE requires the matched frozen "
                "baseline entry"
            )
        if self.outcome == "NOVELTY-AMBIGUOUS-SYMBOL":
            if self.ambiguity_ceiling is None:
                raise LiteratureRecordError(
                    f"search {self.search_id!r}: NOVELTY-AMBIGUOUS-SYMBOL requires the "
                    "frozen ambiguity ceiling it tripped"
                )
            if self.total_hits <= self.ambiguity_ceiling:
                raise LiteratureRecordError(
                    f"search {self.search_id!r}: {self.total_hits} hits do not exceed the "
                    f"ambiguity ceiling {self.ambiguity_ceiling}"
                )
        if self.outcome == "NOVELTY-CHECK-FAILED" and not self.failure_detail:
            raise LiteratureRecordError(
                f"search {self.search_id!r}: NOVELTY-CHECK-FAILED must record what failed"
            )
        if self.outcome == "UNCHECKED-NOVEL" and self.queries:
            raise LiteratureRecordError(
                f"search {self.search_id!r}: UNCHECKED-NOVEL means the subsystem was "
                "disabled; a record with executed queries is a checked outcome"
            )
        return self


def source_provenance_record(
    source: SourceRecord, *, input_ids: Sequence[str] = ()
) -> ProvenanceRecord:
    """Provenance for the raw API payload a source was parsed from.

    ``kind="imported_artifact"``: the payload is bytes we fetched, not a result
    we computed. Its checksum is the custody anchor every downstream record
    chains to.
    """
    return ProvenanceRecord(
        kind="imported_artifact",
        name=f"europepmc-payload-{source.raw_payload_sha256[:12]}",
        description=(
            f"Europe PMC payload for {source.source_id} stored verbatim at "
            f"{source.raw_payload_path}"
        ),
        source_name="Europe PMC",
        source_url=source.api_endpoint,
        dataset_release=source.corpus_release,
        retrieved_at=source.retrieved_at,
        checksum_sha256=source.raw_payload_sha256,
        input_ids=list(input_ids),
        parameters={
            "query_string": source.query_string,
            "api_version": source.api_version,
            "source_id": source.source_id,
            "license_raw": source.license_raw,
            "license_class": source.license_class,
            "full_text_status": source.full_text_status,
            "raw_payload_path": source.raw_payload_path,
        },
        software=collect_software_versions(),
    )


#: Provenance kind per assertion method. An ``llm_assisted`` claim is a
#: HYPOTHESIS, never a result and never a source dataset (0006 §4.1 layer 4).
_CLAIM_KIND: Final[dict[AssertionMethod, ProvenanceKind]] = {
    "source_verbatim": "transformation",
    "source_metadata": "transformation",
    "third_party_annotation": "transformation",
    "llm_assisted": "hypothesis",
}


def claim_provenance_record(
    claim: Claim, *, source_import_id: str, extra_input_ids: Sequence[str] = ()
) -> ProvenanceRecord:
    """Provenance for one claim, anchored to the raw payload it quotes.

    ``source_import_id`` is REQUIRED and is the ``imported_artifact`` record id
    of the API response, so any lineage walk from a claim necessarily passes
    through the stored bytes. An ``llm_assisted`` claim emits
    ``kind="hypothesis"`` and can emit nothing else.
    """
    if not source_import_id:
        raise LiteratureRecordError(
            f"claim {claim.claim_id!r}: a claim's provenance must reference the "
            "imported raw payload; there is no sourceless lineage"
        )
    kind = _CLAIM_KIND[claim.assertion_method]
    return ProvenanceRecord(
        kind=kind,
        name=f"literature-claim-{claim.claim_id}",
        description=(
            f"{claim.assertion_method} claim on card {claim.card_id} quoting "
            f"source {claim.source_id} verbatim"
        ),
        input_ids=[source_import_id, *extra_input_ids],
        parameters={
            "claim_id": claim.claim_id,
            "card_id": claim.card_id,
            "source_id": claim.source_id,
            "assertion_method": claim.assertion_method,
            "asserted_by": claim.asserted_by,
            "quote_sha256": sha256_text(normalize_ws(claim.quote)),
            "quote_section": claim.quote_locator.section,
        },
        software=collect_software_versions(),
    )


def stance_provenance_record(
    stance: StanceRecord, *, source_import_id: str, extra_input_ids: Sequence[str] = ()
) -> ProvenanceRecord:
    """Provenance for one stance record — always ``kind="hypothesis"``.

    A stance is a judgement about published text, never a measurement and never
    a result, whichever method produced it.
    """
    if not source_import_id:
        raise LiteratureRecordError(
            f"stance {stance.stance_id!r}: a stance's provenance must reference the "
            "imported raw payload of the source it judges"
        )
    return ProvenanceRecord(
        kind="hypothesis",
        name=f"literature-stance-{stance.stance_id}",
        description=(
            f"{stance.method} stance {stance.stance!r} on claim {stance.claim_id} "
            f"for candidate {stance.candidate_id}; not evidence, not a layer"
        ),
        input_ids=[source_import_id, *extra_input_ids],
        parameters={
            "stance_id": stance.stance_id,
            "candidate_id": stance.candidate_id,
            "claim_id": stance.claim_id,
            "stance": stance.stance,
            "method": stance.method,
            "model_id": stance.model_id,
            "model_provider": stance.model_provider,
            "model_revision": stance.model_revision,
            "endpoint": stance.endpoint,
            "prompt_template_sha256": stance.prompt_template_sha256,
            "temperature": stance.temperature,
            "seed": stance.seed,
            "run_id": stance.run_id,
            "human_review_status": stance.human_review_status,
        },
        software=collect_software_versions(),
    )


def novelty_provenance_record(
    search: NoveltySearchRecord, *, input_ids: Sequence[str] = ()
) -> ProvenanceRecord:
    """Provenance for one novelty search: the scope, verbatim, as parameters."""
    return ProvenanceRecord(
        kind="analysis",
        name=f"literature-novelty-{search.search_id}",
        description=(
            f"Novelty check for {search.candidate_symbol}: {search.outcome} over "
            f"{len(search.queries)} recorded quer{'y' if len(search.queries) == 1 else 'ies'}"
        ),
        dataset_release=search.corpus_release,
        retrieved_at=search.searched_at,
        input_ids=list(input_ids),
        parameters={
            "search_id": search.search_id,
            "run_id": search.run_id,
            "candidate_symbol": search.candidate_symbol,
            "outcome": search.outcome,
            "scope_version": search.scope_version,
            "scope_sentence": search.scope_sentence,
            "queries": [query.model_dump(mode="json") for query in search.queries],
            "aliases_searched": list(search.aliases_searched),
            "alias_coverage_gaps": list(search.alias_coverage_gaps),
            "semantic_channel": search.semantic_channel,
            "embedding_model_id": search.embedding_model_id,
            "review_model_id": search.review_model_id,
            "total_hits": search.total_hits,
        },
        software=collect_software_versions(),
    )


def card_dict(card: EvidenceCard) -> dict[str, Any]:
    """JSON-compatible card payload, derived properties included.

    Emitted for reports and run outputs; the stored tables remain the canonical
    records. Licence and redistribution policy travel with the card so an export
    step cannot forget them.
    """
    payload: dict[str, Any] = card.model_dump(mode="json")
    payload["tier_mechanical"] = card.tier_mechanical
    payload["tier_display"] = card.tier_display
    payload["may_satisfy_evidence_layer"] = card.may_satisfy_evidence_layer
    payload["license_class"] = card.source.license_class
    payload["redistribution_note"] = card.source.redistribution_note
    payload["cited_by_count_note"] = CITED_BY_COUNT_NOTE
    return payload
