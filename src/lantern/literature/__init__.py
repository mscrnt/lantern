"""Literature evidence subsystem: sources, claims, cards, stance, novelty scope.

Three record types at three authority levels, never merged (Groundwork 0006
§4.1, ADR-0017): a :class:`~lantern.literature.models.SourceRecord` is what the
API returned plus custody of the bytes; a
:class:`~lantern.literature.models.Claim` is an interpretation bound to a
verbatim quote of that source; a
:class:`~lantern.literature.models.StanceRecord` is a model's or a human's
judgement of a claim, stored apart so it can never be read as evidence.

A claim is unconstructable without a ``source_id`` and a quote that validates
verbatim against the stored source text — enforced at the type, validator,
storage and provenance layers.

Fetching lives in :mod:`lantern.datasets.literature`; this package holds the
schema (:mod:`~lantern.literature.models`), the store
(:mod:`~lantern.literature.store`), the seeded WRN card set
(:mod:`~lantern.literature.seed`) and the lexical novelty checker
(:mod:`~lantern.literature.novelty`), with
:mod:`~lantern.literature.check` wiring the checker over a discovery run.

Nothing imported by *this* module calls an LLM or loads a model. Two subsystems
are deliberately left out of these imports and must be reached explicitly by the
caller that wants them, so the package stays LLM-free and torch-free by default:
the M-L5 review stage (:mod:`lantern.literature.extraction`), and the M-L6
semantic recall channel (:mod:`lantern.literature.embeddings`,
:mod:`lantern.literature.semantic`, :mod:`lantern.literature.recall_gate`), whose
GPU chain is an optional install extra. Extraction proposes quote spans and
stances — it writes no record that has not passed the validators above. The
semantic channel proposes RETRIEVALS only: its hits pass the same verbatim-quote
test as a lexical hit, and a similarity score is never evidence.
"""

from lantern.literature.models import (
    ABSTRACT_REDISTRIBUTION_NOTE,
    CITED_BY_COUNT_NOTE,
    LICENSE_POLICY,
    NON_EVIDENCE_TIERS,
    NOVELTY_ABSENCE_SENTENCE,
    NOVELTY_SCOPE_VERSIONS,
    SCHEMA_VERSION,
    Claim,
    EntityMention,
    EvidenceCard,
    EvidenceTier,
    ExecutedQuery,
    LicenseClass,
    LiteratureRecordError,
    NoveltyOutcome,
    NoveltySearchRecord,
    QuoteLocator,
    QuoteNotFoundError,
    SourceRecord,
    StanceRecord,
    card_dict,
    claim_provenance_record,
    classify_license,
    derive_card_id,
    derive_claim_id,
    derive_mention_id,
    derive_search_id,
    derive_stance_id,
    locate_quote,
    mechanical_tier,
    normalize_ws,
    novelty_provenance_record,
    quote_is_verbatim,
    sha256_text,
    source_provenance_record,
    stance_provenance_record,
)
from lantern.literature.novelty import (
    CHECKER_ASSERTED_BY,
    LIVE_ARM_DISABLED_NOTE,
    LOCAL_ARM_NOTE,
    LocalCorpus,
    NoveltyCheckConfig,
    NoveltyCheckConfigError,
    NoveltyChecker,
    NoveltyCheckResult,
    NoveltyQueryError,
    NoveltyQueryTemplate,
    load_novelty_config,
)
from lantern.literature.seed import (
    DHX9_TRIAL_REGISTRY_RECORDS,
    REGISTRY_CUSTODY_NOTE,
    SEED_CARD_SPECS,
    SEED_NEGATIVE_EVIDENCE,
    SEED_SET_VERSION,
    WRN_TRIAL_REGISTRY_RECORDS,
    QuoteRef,
    SeedCardSet,
    SeedCardSpec,
    SeedClaimSpec,
    SeedNegativeEvidence,
    TrialRegistryRecord,
    build_seed_cards,
    quote_ref_for,
    resolve_quote_ref,
)
from lantern.literature.store import (
    EMBEDDING_TABLE,
    NOVELTY_LOG_TABLE,
    TABLES,
    EmbeddingRow,
    LiteratureStore,
    LiteratureStoreError,
    StoredPayload,
)

__all__ = [
    "ABSTRACT_REDISTRIBUTION_NOTE",
    "CHECKER_ASSERTED_BY",
    "CITED_BY_COUNT_NOTE",
    "DHX9_TRIAL_REGISTRY_RECORDS",
    "EMBEDDING_TABLE",
    "LICENSE_POLICY",
    "LIVE_ARM_DISABLED_NOTE",
    "LOCAL_ARM_NOTE",
    "NON_EVIDENCE_TIERS",
    "NOVELTY_ABSENCE_SENTENCE",
    "NOVELTY_LOG_TABLE",
    "NOVELTY_SCOPE_VERSIONS",
    "REGISTRY_CUSTODY_NOTE",
    "SCHEMA_VERSION",
    "SEED_CARD_SPECS",
    "SEED_NEGATIVE_EVIDENCE",
    "SEED_SET_VERSION",
    "TABLES",
    "WRN_TRIAL_REGISTRY_RECORDS",
    "Claim",
    "EmbeddingRow",
    "EntityMention",
    "EvidenceCard",
    "EvidenceTier",
    "ExecutedQuery",
    "LicenseClass",
    "LiteratureRecordError",
    "LiteratureStore",
    "LiteratureStoreError",
    "LocalCorpus",
    "NoveltyCheckConfig",
    "NoveltyCheckConfigError",
    "NoveltyCheckResult",
    "NoveltyChecker",
    "NoveltyOutcome",
    "NoveltyQueryError",
    "NoveltyQueryTemplate",
    "NoveltySearchRecord",
    "QuoteLocator",
    "QuoteNotFoundError",
    "QuoteRef",
    "SeedCardSet",
    "SeedCardSpec",
    "SeedClaimSpec",
    "SeedNegativeEvidence",
    "SourceRecord",
    "StanceRecord",
    "StoredPayload",
    "TrialRegistryRecord",
    "build_seed_cards",
    "card_dict",
    "claim_provenance_record",
    "classify_license",
    "derive_card_id",
    "derive_claim_id",
    "derive_mention_id",
    "derive_search_id",
    "derive_stance_id",
    "load_novelty_config",
    "locate_quote",
    "mechanical_tier",
    "normalize_ws",
    "novelty_provenance_record",
    "quote_is_verbatim",
    "quote_ref_for",
    "resolve_quote_ref",
    "sha256_text",
    "source_provenance_record",
    "stance_provenance_record",
]
