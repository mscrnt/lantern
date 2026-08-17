"""Literature store: raw payload custody, Parquet tables, DuckDB views.

Layout is Groundwork 0006 §4.3, which is ADR-0002 exactly as written — Parquet
holds the data, DuckDB is a rebuildable catalog of views over it, and raw bytes
live untouched on the filesystem::

    data/raw/literature/europepmc/<date>/<query_sha256>/response-*.json
                                                        (+ .sha256.json sidecars)
    data/processed/literature/<corpus-release>/
        sources.parquet      # verbatim API fields + custody
        cards.parquet        # tier assignment and card-level flags
        claims.parquet       # FK source_id, FK card_id
        entities.parquet     # FK card_id, provider retained
        stance.parquet       # FK claim_id, model id, prompt hash, seed
        embeddings.parquet   # model id + dim in file metadata
    data/lantern.duckdb      # views over the above + novelty_search_log

No new dependency and no new infrastructure: brute-force cosine over Parquet is
sub-second at this corpus scale, and the DuckDB ``vss`` extension is rejected
(0006 §4.3) because installing it fetches a build-pinned binary over the
network — incompatible with offline reproducibility.

This module is the STORAGE layer of the four-layer "no LLM summary without its
source" guarantee (0006 §4.1):

* ``claims.source_id`` and ``stance.claim_id`` are foreign keys, checked on
  write against what is actually stored;
* every quote is re-validated verbatim against the STORED source text, not
  against the copy the caller passed in;
* an ``llm_assisted`` claim cannot be written unless the ``imported_artifact``
  provenance record of its raw payload is in the chain, so its lineage
  necessarily reaches the fetched bytes;
* every write appends a provenance record chained to the records it derives
  from.

All Parquet and DuckDB access goes through :mod:`lantern.storage` (ADR-0002's
access boundary). Nothing here touches the network.
"""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

import pandas as pd

from lantern.literature.models import (
    Claim,
    EntityMention,
    EvidenceCard,
    NoveltySearchRecord,
    SourceRecord,
    StanceRecord,
    claim_provenance_record,
    novelty_provenance_record,
    sha256_text,
    stance_provenance_record,
)
from lantern.provenance import (
    ProvenanceChain,
    ProvenanceRecord,
    collect_software_versions,
    sha256_file,
)
from lantern.storage import (
    ArtifactStore,
    DuckDBStore,
    read_parquet,
    read_parquet_metadata,
    write_parquet,
)

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime

__all__ = [
    "EMBEDDING_TABLE",
    "NOVELTY_LOG_TABLE",
    "TABLES",
    "EmbeddingRow",
    "LiteratureStore",
    "LiteratureStoreError",
    "StoredPayload",
]

#: Parquet tables of one corpus release, in dependency order.
TABLES: Final = ("sources", "cards", "claims", "entities", "stance")
EMBEDDING_TABLE: Final = "embeddings"
#: DuckDB table (not a view) holding every executed novelty search.
NOVELTY_LOG_TABLE: Final = "novelty_search_log"

_VIEW_PREFIX: Final = "literature_"
_RELEASE_RE: Final = re.compile(r"^\d{4}-\d{2}-\d{2}-\d+$")
_SOFTWARE: Final = ("pandas", "pyarrow", "duckdb", "pydantic")
_JSON_COLUMN: Final = "record_json"


class LiteratureStoreError(RuntimeError):
    """A literature store operation violated an integrity rule."""


class StoredPayload:
    """A raw API payload written to ``data/raw`` with its checksum sidecar."""

    def __init__(self, *, path: Path, sha256: str, artifact_name: str, query_sha256: str) -> None:
        """Record where the bytes landed and what they hash to."""
        self.path = path
        self.sha256 = sha256
        self.artifact_name = artifact_name
        self.query_sha256 = query_sha256

    def __repr__(self) -> str:
        return f"StoredPayload(path={str(self.path)!r}, sha256={self.sha256!r})"


class EmbeddingRow:
    """One embedded chunk. Vectors are compared only within one model index."""

    def __init__(
        self,
        *,
        card_id: str,
        chunk_id: str,
        chunk_text_sha256: str,
        model_id: str,
        model_revision: str,
        dim: int,
        normalized: bool,
        vector: Sequence[float],
    ) -> None:
        """Build a row, checking the vector length against the declared ``dim``."""
        if len(vector) != dim:
            raise LiteratureStoreError(
                f"embedding for chunk {chunk_id!r} declares dim {dim} but carries "
                f"{len(vector)} values"
            )
        self.card_id = card_id
        self.chunk_id = chunk_id
        self.chunk_text_sha256 = chunk_text_sha256
        self.model_id = model_id
        self.model_revision = model_revision
        self.dim = dim
        self.normalized = normalized
        self.vector = [float(value) for value in vector]

    def as_row(self) -> dict[str, Any]:
        """Row form for the embeddings table."""
        return {
            "card_id": self.card_id,
            "chunk_id": self.chunk_id,
            "chunk_text_sha256": self.chunk_text_sha256,
            "model_id": self.model_id,
            "model_revision": self.model_revision,
            "dim": self.dim,
            "normalized": self.normalized,
            "vector": self.vector,
        }


def _source_row(source: SourceRecord) -> dict[str, Any]:
    return {
        "source_id": source.source_id,
        "source_db": source.source_db,
        "external_id": source.external_id,
        "pmid": source.pmid,
        "pmcid": source.pmcid,
        "doi": source.doi,
        "title": source.title,
        "journal_title": source.journal_title,
        "first_publication_date": source.first_publication_date,
        "is_open_access": source.is_open_access,
        "in_epmc": source.in_epmc,
        "is_retracted": source.is_retracted,
        "license_raw": source.license_raw,
        "license_class": source.license_class,
        "full_text_status": source.full_text_status,
        "full_text_http_status": source.full_text_http_status,
        "full_text_path": source.full_text_path,
        "full_text_sha256": source.full_text_sha256,
        "has_full_text": source.full_text is not None,
        "cited_by_count": source.cited_by_count,
        "mechanical_tier": source.mechanical_tier,
        "corpus_release": source.corpus_release,
        "retrieved_at": source.retrieved_at,
        "query_string": source.query_string,
        "api_endpoint": source.api_endpoint,
        "raw_payload_path": source.raw_payload_path,
        "raw_payload_sha256": source.raw_payload_sha256,
        _JSON_COLUMN: source.model_dump_json(),
    }


def _card_row(card: EvidenceCard) -> dict[str, Any]:
    payload = card.model_dump(mode="json", exclude={"source", "claims", "entities"})
    return {
        "card_id": card.card_id,
        "source_id": card.source.source_id,
        "corpus_release": card.corpus_release,
        "tier_mechanical": card.tier_mechanical,
        "tier_assigned": card.tier_assigned,
        "tier_method": card.tier_method,
        "tier_display": card.tier_display,
        "may_satisfy_evidence_layer": card.may_satisfy_evidence_layer,
        "identity_unverified": card.identity_unverified,
        "n_claims": len(card.claims),
        "n_entities": len(card.entities),
        "created_at": card.created_at,
        _JSON_COLUMN: json.dumps(payload, sort_keys=True),
    }


def _claim_row(claim: Claim) -> dict[str, Any]:
    return {
        "claim_id": claim.claim_id,
        "card_id": claim.card_id,
        "source_id": claim.source_id,
        "assertion_method": claim.assertion_method,
        "asserted_by": claim.asserted_by,
        "experimental_system": claim.experimental_system,
        "quote_section": claim.quote_locator.section,
        "quote_char_start": claim.quote_locator.char_start,
        "quote_char_end": claim.quote_locator.char_end,
        _JSON_COLUMN: claim.model_dump_json(),
    }


def _entity_row(mention: EntityMention) -> dict[str, Any]:
    return {
        "mention_id": mention.mention_id,
        "card_id": mention.card_id,
        "source_id": mention.source_id,
        "entity_type": mention.entity_type,
        "surface_form": mention.surface_form,
        "channel": mention.channel,
        "provider": mention.provider,
        "external_id": mention.external_id,
        "matched_symbol": mention.matched_symbol,
        "match_status": mention.match_status,
        "identity_unverified": mention.identity_unverified,
        _JSON_COLUMN: mention.model_dump_json(),
    }


def _stance_row(stance: StanceRecord) -> dict[str, Any]:
    return {
        "stance_id": stance.stance_id,
        "candidate_id": stance.candidate_id,
        "claim_id": stance.claim_id,
        "source_id": stance.source_id,
        "stance": stance.stance,
        "method": stance.method,
        "model_id": stance.model_id,
        "model_provider": stance.model_provider,
        "model_revision": stance.model_revision,
        "prompt_template_sha256": stance.prompt_template_sha256,
        "temperature": stance.temperature,
        "seed": stance.seed,
        "run_id": stance.run_id,
        "reviewed_at": stance.reviewed_at,
        "human_review_status": stance.human_review_status,
        "human_reviewer": stance.human_reviewer,
        _JSON_COLUMN: stance.model_dump_json(),
    }


#: Columns written as UTC timestamps, normalized before every write so an
#: incremental append cannot drift a column to object dtype.
_TIMESTAMP_COLUMNS: Final = ("retrieved_at", "created_at", "reviewed_at")


def _normalize_timestamps(frame: pd.DataFrame) -> pd.DataFrame:
    for column in _TIMESTAMP_COLUMNS:
        if column in frame.columns:
            frame[column] = pd.to_datetime(frame[column], utc=True)
    return frame


_KEYS: Final[dict[str, str]] = {
    "sources": "source_id",
    "cards": "card_id",
    "claims": "claim_id",
    "entities": "mention_id",
    "stance": "stance_id",
}


class LiteratureStore:
    """Read/write access to one corpus release's literature tables.

    ``corpus_release`` is the local snapshot pin for an unpinnable moving source
    (CLAUDE.md Data Release Policy): ``<utc-date>-<n>``. Every stored row carries
    it, and tables of different releases never share a directory.

    The store owns a :class:`~lantern.provenance.ProvenanceChain`. Pass an
    existing chain to continue one across sessions; the store re-indexes its
    ``imported_artifact`` records so an ``llm_assisted`` claim written today can
    still prove it descends from bytes fetched yesterday.
    """

    def __init__(
        self,
        data_root: Path,
        *,
        corpus_release: str,
        chain: ProvenanceChain | None = None,
    ) -> None:
        """Open the store for ``corpus_release`` under ``data_root``."""
        if not _RELEASE_RE.fullmatch(corpus_release):
            raise LiteratureStoreError(
                f"invalid corpus_release {corpus_release!r}: expected <utc-date>-<n>, "
                "e.g. '2026-08-17-1'"
            )
        self.data_root = data_root
        self.corpus_release = corpus_release
        self._chain = chain if chain is not None else ProvenanceChain()
        self._payload_ids: dict[str, str] = {}
        self._table_ids: dict[str, str] = {}
        for record in self._chain.records():
            if record.kind == "imported_artifact" and record.checksum_sha256:
                self._payload_ids.setdefault(record.checksum_sha256, record.id)

    # --- paths ------------------------------------------------------------

    @property
    def raw_root(self) -> Path:
        """Root of the verbatim Europe PMC payload store (gitignored)."""
        return self.data_root / "raw" / "literature" / "europepmc"

    @property
    def release_dir(self) -> Path:
        """Directory holding this release's Parquet tables."""
        return self.data_root / "processed" / "literature" / self.corpus_release

    @property
    def duckdb_path(self) -> Path:
        """Path of the DuckDB catalog (rebuildable; never the sole home of data)."""
        return self.data_root / "lantern.duckdb"

    def table_path(self, table: str) -> Path:
        """Path of one table's Parquet file within this release."""
        if table not in {*TABLES, EMBEDDING_TABLE}:
            raise LiteratureStoreError(f"unknown literature table: {table!r}")
        return self.release_dir / f"{table}.parquet"

    @property
    def provenance(self) -> ProvenanceChain:
        """The chain every store operation appends to."""
        return self._chain

    # --- raw payload custody ---------------------------------------------

    def store_raw_payload(
        self,
        payload: bytes,
        *,
        query_string: str,
        api_endpoint: str,
        retrieved_at: datetime,
        sequence: int = 0,
    ) -> StoredPayload:
        """Write an API payload verbatim with a sha256 sidecar, and record provenance.

        Bytes are stored exactly as received and never overwritten: re-storing
        identical bytes under the same name is a no-op, and differing bytes
        raise rather than replacing the original.
        """
        query_sha256 = sha256_text(query_string)
        name = f"{retrieved_at.date().isoformat()}/{query_sha256}/response-{sequence:04d}.json"
        artifacts = ArtifactStore(self.raw_root)
        existing = artifacts.record(name) if name in artifacts else None
        with tempfile.NamedTemporaryFile(delete=False) as handle:
            handle.write(payload)
            staged = Path(handle.name)
        try:
            staged_sha = sha256_file(staged)
            if existing is not None and existing.sha256 != staged_sha:
                raise LiteratureStoreError(
                    f"raw payload {name!r} already stored with sha256 "
                    f"{existing.sha256}; refusing to overwrite fetched bytes "
                    f"with different content ({staged_sha})"
                )
            record = (
                existing if existing is not None else artifacts.put(staged, name, overwrite=False)
            )
        finally:
            staged.unlink(missing_ok=True)
        path = self.raw_root / name
        provenance = ProvenanceRecord(
            kind="imported_artifact",
            name=f"europepmc-payload-{record.sha256[:12]}",
            description=(
                f"Europe PMC response stored verbatim at {path} ({record.size_bytes} bytes)"
            ),
            source_name="Europe PMC",
            source_url=api_endpoint,
            dataset_release=self.corpus_release,
            retrieved_at=retrieved_at,
            checksum_sha256=record.sha256,
            parameters={
                "query_string": query_string,
                "query_sha256": query_sha256,
                "artifact_name": name,
                "size_bytes": record.size_bytes,
            },
            software=collect_software_versions(*_SOFTWARE),
        )
        if record.sha256 not in self._payload_ids:
            self._chain.append(provenance)
            self._payload_ids[record.sha256] = provenance.id
        return StoredPayload(
            path=path,
            sha256=record.sha256,
            artifact_name=name,
            query_sha256=query_sha256,
        )

    def payload_provenance_id(self, sha256: str) -> str | None:
        """Provenance id of the stored payload with ``sha256``, if this chain has it."""
        return self._payload_ids.get(sha256)

    # --- writes -----------------------------------------------------------

    def write_sources(self, sources: Sequence[SourceRecord]) -> ProvenanceRecord:
        """Store source records, chaining each to its raw payload's provenance.

        Records already stored must be byte-identical to what is written again;
        fetched data is preserved, never silently amended.
        """
        if not sources:
            raise LiteratureStoreError("write_sources requires at least one record")
        mismatched = sorted(
            {source.source_id for source in sources if source.corpus_release != self.corpus_release}
        )
        if mismatched:
            raise LiteratureStoreError(
                f"sources {mismatched} declare a different corpus release than the "
                f"store's {self.corpus_release!r}"
            )
        rows = [_source_row(source) for source in sources]
        frame = self._upsert("sources", rows)
        inputs: list[str] = []
        for source in sources:
            payload_id = self._payload_ids.get(source.raw_payload_sha256)
            if payload_id is not None and payload_id not in inputs:
                inputs.append(payload_id)
        record = ProvenanceRecord(
            kind="transformation",
            name=f"literature-sources-{self.corpus_release}",
            description=(
                f"{len(sources)} Europe PMC source record(s) parsed verbatim from "
                f"stored payloads into {self.table_path('sources')}"
            ),
            dataset_release=self.corpus_release,
            checksum_sha256=sha256_file(self.table_path("sources")),
            input_ids=inputs,
            parameters={
                "table": "sources",
                "rows_written": len(sources),
                "rows_total": len(frame),
                "path": str(self.table_path("sources")),
                # raw_payload_path / full_text_path on every stored record are
                # relative to THIS root; recorded so the pointers resolve alone.
                "data_root": str(self.data_root),
                "payload_provenance_missing": sorted(
                    {
                        source.raw_payload_sha256
                        for source in sources
                        if source.raw_payload_sha256 not in self._payload_ids
                    }
                ),
            },
            software=collect_software_versions(*_SOFTWARE),
        )
        self._append(record, table="sources")
        return record

    def write_cards(self, cards: Sequence[EvidenceCard]) -> ProvenanceRecord:
        """Store cards with their claims and entity mentions.

        Enforces the storage layer of the citation guarantee: every card's
        source must already be stored and identical to the card's copy, every
        claim quote is re-validated against the STORED source text, and an
        ``llm_assisted`` claim is refused unless its raw payload's
        ``imported_artifact`` record is in the chain.
        """
        if not cards:
            raise LiteratureStoreError("write_cards requires at least one card")
        stored = {source.source_id: source for source in self.read_sources()}
        for card in cards:
            source = stored.get(card.source.source_id)
            if source is None:
                raise LiteratureStoreError(
                    f"card {card.card_id!r} references source "
                    f"{card.source.source_id!r}, which is not in "
                    f"{self.table_path('sources')}: write the source first"
                )
            if source.model_dump_json() != card.source.model_dump_json():
                raise LiteratureStoreError(
                    f"card {card.card_id!r} carries a source record that differs "
                    f"from the stored {source.source_id!r}: stored payloads are "
                    "authoritative"
                )
            if card.corpus_release != self.corpus_release:
                raise LiteratureStoreError(
                    f"card {card.card_id!r} declares corpus release "
                    f"{card.corpus_release!r}, not the store's {self.corpus_release!r}"
                )
            for claim in card.claims:
                claim.validate_against(source)
                if (
                    claim.assertion_method == "llm_assisted"
                    and source.raw_payload_sha256 not in self._payload_ids
                ):
                    raise LiteratureStoreError(
                        f"claim {claim.claim_id!r} is llm_assisted but the "
                        f"imported_artifact provenance for payload "
                        f"{source.raw_payload_sha256[:12]} is not in the chain: an "
                        "LLM-derived claim must descend from the fetched bytes"
                    )
        card_frame = self._upsert("cards", [_card_row(card) for card in cards])
        claim_rows = [_claim_row(claim) for card in cards for claim in card.claims]
        if claim_rows:
            self._upsert("claims", claim_rows)
        entity_rows = [_entity_row(mention) for card in cards for mention in card.entities]
        if entity_rows:
            self._upsert("entities", entity_rows)
        inputs = [self._table_ids[name] for name in ("sources",) if name in self._table_ids]
        record = ProvenanceRecord(
            kind="transformation",
            name=f"literature-cards-{self.corpus_release}",
            description=(
                f"{len(cards)} evidence card(s), {len(claim_rows)} claim(s) and "
                f"{len(entity_rows)} entity mention(s); every claim quote validated "
                "verbatim against the stored source text"
            ),
            dataset_release=self.corpus_release,
            checksum_sha256=sha256_file(self.table_path("cards")),
            input_ids=inputs,
            parameters={
                "table": "cards",
                "cards_written": len(cards),
                "claims_written": len(claim_rows),
                "entities_written": len(entity_rows),
                "cards_total": len(card_frame),
                "path": str(self.table_path("cards")),
            },
            software=collect_software_versions(*_SOFTWARE),
        )
        self._append(record, table="cards")
        for card in cards:
            payload_id = self._payload_ids.get(card.source.raw_payload_sha256)
            for claim in card.claims:
                if claim.assertion_method != "llm_assisted" or payload_id is None:
                    continue
                self._chain.append(
                    claim_provenance_record(
                        claim, source_import_id=payload_id, extra_input_ids=[record.id]
                    )
                )
        return record

    def write_stance(self, stances: Sequence[StanceRecord]) -> ProvenanceRecord:
        """Store review-stage judgements, kept in their own table.

        Foreign keys are checked against the stored claims and sources, and any
        quote is re-validated verbatim. Stance records are provenance
        ``hypothesis`` records — never ``result``, never ``source_dataset``.
        """
        if not stances:
            raise LiteratureStoreError("write_stance requires at least one record")
        sources = {source.source_id: source for source in self.read_sources()}
        claims = {claim.claim_id: claim for claim in self.read_claims()}
        for stance in stances:
            claim = claims.get(stance.claim_id)
            if claim is None:
                raise LiteratureStoreError(
                    f"stance {stance.stance_id!r} references claim "
                    f"{stance.claim_id!r}, which is not stored"
                )
            if claim.source_id != stance.source_id:
                raise LiteratureStoreError(
                    f"stance {stance.stance_id!r} cites source {stance.source_id!r} "
                    f"but claim {claim.claim_id!r} quotes {claim.source_id!r}"
                )
            source = sources.get(stance.source_id)
            if source is None:
                raise LiteratureStoreError(
                    f"stance {stance.stance_id!r} references source "
                    f"{stance.source_id!r}, which is not stored"
                )
            stance.validate_against(source)
        self._upsert("stance", [_stance_row(stance) for stance in stances])
        inputs = [self._table_ids[name] for name in ("cards",) if name in self._table_ids]
        record = ProvenanceRecord(
            kind="hypothesis",
            name=f"literature-stance-{self.corpus_release}",
            description=(
                f"{len(stances)} review-stage stance record(s): model or human "
                "judgements about stored claims, never evidence layers"
            ),
            dataset_release=self.corpus_release,
            checksum_sha256=sha256_file(self.table_path("stance")),
            input_ids=inputs,
            parameters={
                "table": "stance",
                "rows_written": len(stances),
                "methods": sorted({stance.method for stance in stances}),
                "model_ids": sorted(
                    {stance.model_id for stance in stances if stance.model_id is not None}
                ),
                "path": str(self.table_path("stance")),
            },
            software=collect_software_versions(*_SOFTWARE),
        )
        self._append(record, table="stance")
        for stance in stances:
            source = sources[stance.source_id]
            payload_id = self._payload_ids.get(source.raw_payload_sha256)
            if payload_id is None:
                continue
            self._chain.append(
                stance_provenance_record(
                    stance, source_import_id=payload_id, extra_input_ids=[record.id]
                )
            )
        return record

    def write_embeddings(self, rows: Sequence[EmbeddingRow]) -> ProvenanceRecord:
        """Store one model's chunk embeddings, with its id and dim in file metadata.

        Index separation is a design constraint, not a convention (0006 §4.3):
        one embeddings file belongs to exactly one ``model_id`` +
        ``model_revision`` + ``dim``, and writing a second model's vectors into
        it raises rather than silently mixing incomparable spaces.
        """
        if not rows:
            raise LiteratureStoreError("write_embeddings requires at least one row")
        models = {(row.model_id, row.model_revision, row.dim) for row in rows}
        if len(models) != 1:
            raise LiteratureStoreError(
                f"embeddings must come from one model index; got {sorted(models)}"
            )
        model_id, model_revision, dim = models.pop()
        path = self.table_path(EMBEDDING_TABLE)
        frame = pd.DataFrame([row.as_row() for row in rows])
        if path.is_file():
            stored_meta = read_parquet_metadata(path)
            stored_key = (
                stored_meta.get("lantern.model_id"),
                stored_meta.get("lantern.model_revision"),
                stored_meta.get("lantern.dim"),
            )
            if stored_key != (model_id, model_revision, str(dim)):
                raise LiteratureStoreError(
                    f"embeddings file {path} holds index {stored_key}; refusing to "
                    f"mix in ('{model_id}', '{model_revision}', '{dim}') — vectors "
                    "from different models are not comparable"
                )
            existing = read_parquet(path)
            frame = pd.concat([existing, frame], ignore_index=True)
            frame = frame.drop_duplicates(subset=["card_id", "chunk_id"], keep="last")
        frame = frame.sort_values(["card_id", "chunk_id"], ignore_index=True)
        write_parquet(
            frame,
            path,
            metadata={
                "lantern.table": EMBEDDING_TABLE,
                "lantern.corpus_release": self.corpus_release,
                "lantern.model_id": model_id,
                "lantern.model_revision": model_revision,
                "lantern.dim": str(dim),
                "lantern.normalized": str(bool(rows[0].normalized)).lower(),
            },
        )
        record = ProvenanceRecord(
            kind="transformation",
            name=f"literature-embeddings-{self.corpus_release}",
            description=(
                f"{len(rows)} chunk embedding(s) from {model_id}@{model_revision} "
                f"({dim}-dim); an index may only be queried by the model that built it"
            ),
            dataset_release=self.corpus_release,
            checksum_sha256=sha256_file(path),
            input_ids=[self._table_ids[name] for name in ("cards",) if name in self._table_ids],
            parameters={
                "table": EMBEDDING_TABLE,
                "model_id": model_id,
                "model_revision": model_revision,
                "dim": dim,
                "normalized": bool(rows[0].normalized),
                "rows_written": len(rows),
                "rows_total": len(frame),
                "path": str(path),
            },
            software=collect_software_versions(*_SOFTWARE),
        )
        self._append(record, table=EMBEDDING_TABLE)
        return record

    # --- reads ------------------------------------------------------------

    def read_sources(self) -> list[SourceRecord]:
        """Return every stored source record, revalidated from its canonical JSON."""
        return [
            SourceRecord.model_validate_json(payload) for payload in self._json_column("sources")
        ]

    def read_claims(self) -> list[Claim]:
        """Return every stored claim."""
        return [Claim.model_validate_json(payload) for payload in self._json_column("claims")]

    def read_entities(self) -> list[EntityMention]:
        """Return every stored entity mention (unmatched ones included)."""
        return [
            EntityMention.model_validate_json(payload) for payload in self._json_column("entities")
        ]

    def read_stance(self) -> list[StanceRecord]:
        """Return every stored stance record."""
        return [
            StanceRecord.model_validate_json(payload) for payload in self._json_column("stance")
        ]

    def read_cards(self) -> list[EvidenceCard]:
        """Reassemble stored cards from the sources, claims and entities tables.

        Reassembly re-runs the card validators, so a card that no longer matches
        its stored source — a tampered quote, a swapped payload — fails on READ
        as well as on write.
        """
        sources = {source.source_id: source for source in self.read_sources()}
        claims: dict[str, list[Claim]] = {}
        for claim in self.read_claims():
            claims.setdefault(claim.card_id, []).append(claim)
        entities: dict[str, list[EntityMention]] = {}
        for mention in self.read_entities():
            entities.setdefault(mention.card_id, []).append(mention)
        cards: list[EvidenceCard] = []
        for source_id, payload in self._id_and_json("cards", "source_id"):
            fields = json.loads(payload)
            card_id = str(fields["card_id"])
            source = sources.get(source_id)
            if source is None:
                raise LiteratureStoreError(
                    f"card {card_id!r} references source {source_id!r}, which is "
                    "missing from the sources table"
                )
            cards.append(
                EvidenceCard.model_validate(
                    {
                        **fields,
                        "source": source,
                        "claims": claims.get(card_id, []),
                        "entities": entities.get(card_id, []),
                    }
                )
            )
        return cards

    def read_embeddings(self) -> pd.DataFrame:
        """Return the embeddings table as a DataFrame (vectors as lists)."""
        path = self.table_path(EMBEDDING_TABLE)
        if not path.is_file():
            return pd.DataFrame(
                columns=[
                    "card_id",
                    "chunk_id",
                    "chunk_text_sha256",
                    "model_id",
                    "model_revision",
                    "dim",
                    "normalized",
                    "vector",
                ]
            )
        return read_parquet(path)

    def embedding_index_metadata(self) -> dict[str, str]:
        """Return the embeddings file's model/dim metadata (empty when absent)."""
        path = self.table_path(EMBEDDING_TABLE)
        return read_parquet_metadata(path) if path.is_file() else {}

    # --- DuckDB catalog ---------------------------------------------------

    def register_views(self, duck: DuckDBStore) -> list[str]:
        """Create ``literature_*`` views over this release's Parquet tables.

        Returns the view names created. Missing tables are skipped rather than
        faked, so a partially built release is visibly partial.
        """
        created: list[str] = []
        for table in (*TABLES, EMBEDDING_TABLE):
            path = self.table_path(table)
            if not path.is_file():
                continue
            name = f"{_VIEW_PREFIX}{table}"
            duck.register_parquet(name, path)
            created.append(name)
        return created

    def append_novelty_search(
        self, duck: DuckDBStore, record: NoveltySearchRecord
    ) -> ProvenanceRecord:
        """Append one novelty search to ``novelty_search_log`` and record provenance.

        The log is a DuckDB TABLE rather than a view: it is the record of what
        was searched, and it is what makes a ``NOVELTY-CHECKED-NEGATIVE`` outcome
        auditable after the fact.
        """
        if record.corpus_release != self.corpus_release:
            raise LiteratureStoreError(
                f"novelty search {record.search_id!r} declares corpus release "
                f"{record.corpus_release!r}, not the store's {self.corpus_release!r}"
            )
        duck.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {NOVELTY_LOG_TABLE} (
                search_id VARCHAR PRIMARY KEY,
                run_id VARCHAR,
                candidate_symbol VARCHAR,
                outcome VARCHAR,
                scope_version VARCHAR,
                corpus_release VARCHAR,
                semantic_channel VARCHAR,
                n_queries INTEGER,
                total_hits BIGINT,
                searched_at TIMESTAMPTZ,
                record_json VARCHAR
            )
            """
        )
        duck.execute(f"DELETE FROM {NOVELTY_LOG_TABLE} WHERE search_id = ?", [record.search_id])
        duck.execute(
            f"INSERT INTO {NOVELTY_LOG_TABLE} VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                record.search_id,
                record.run_id,
                record.candidate_symbol,
                record.outcome,
                record.scope_version,
                record.corpus_release,
                record.semantic_channel,
                len(record.queries),
                record.total_hits,
                record.searched_at,
                record.model_dump_json(),
            ],
        )
        provenance = novelty_provenance_record(
            record,
            input_ids=[self._table_ids[name] for name in ("sources",) if name in self._table_ids],
        )
        self._chain.append(provenance)
        return provenance

    def read_novelty_searches(self, duck: DuckDBStore) -> list[NoveltySearchRecord]:
        """Return every logged novelty search, oldest first."""
        tables = duck.query(
            "SELECT table_name FROM information_schema.tables WHERE table_name = ?",
            [NOVELTY_LOG_TABLE],
        )
        if tables.empty:
            return []
        frame = duck.query(
            f"SELECT record_json FROM {NOVELTY_LOG_TABLE} ORDER BY searched_at, search_id"
        )
        return [
            NoveltySearchRecord.model_validate_json(str(payload))
            for payload in frame["record_json"]
        ]

    def search_embeddings(
        self,
        duck: DuckDBStore,
        query_vector: Sequence[float],
        *,
        model_id: str,
        model_revision: str,
        top_k: int = 10,
    ) -> pd.DataFrame:
        """Brute-force cosine search over this release's embedding index.

        No vector index and no extension: DuckDB's built-in
        ``array_cosine_distance`` over Parquet is sub-second at this corpus scale
        (0006 §4.3 measured 50k x 768 in ~0.5-0.8 s). Two guards are deliberate:
        a query from a different model raises rather than joining incomparable
        vectors, and the stored vector column's type is ASSERTED before the
        ``FLOAT[dim]`` cast, because a Parquet round-trip erases the fixed-size
        array type.
        """
        path = self.table_path(EMBEDDING_TABLE)
        if not path.is_file():
            raise LiteratureStoreError(f"no embedding index for release {self.corpus_release}")
        meta = read_parquet_metadata(path)
        stored_model = (meta.get("lantern.model_id"), meta.get("lantern.model_revision"))
        if stored_model != (model_id, model_revision):
            raise LiteratureStoreError(
                f"embedding index was built by {stored_model}, not "
                f"('{model_id}', '{model_revision}'): cross-model nearest-neighbour "
                "is meaningless and is never silently joined"
            )
        dim = int(meta["lantern.dim"])
        if len(query_vector) != dim:
            raise LiteratureStoreError(
                f"query vector has {len(query_vector)} values; index is {dim}-dim"
            )
        escaped = str(path.resolve()).replace("'", "''")
        described = duck.query(f"DESCRIBE SELECT vector FROM read_parquet('{escaped}')")
        column_type = str(described["column_type"].iloc[0])
        if column_type not in {"FLOAT[]", f"FLOAT[{dim}]", "DOUBLE[]", f"DOUBLE[{dim}]"}:
            raise LiteratureStoreError(
                f"stored vector column has type {column_type!r}; expected a FLOAT or "
                f"DOUBLE list/array of dimension {dim}"
            )
        return duck.query(
            f"""
            SELECT card_id, chunk_id, model_id, model_revision,
                   array_cosine_distance(vector::FLOAT[{dim}], ?::FLOAT[{dim}]) AS distance
            FROM read_parquet('{escaped}')
            ORDER BY distance, card_id, chunk_id
            LIMIT {int(top_k)}
            """,
            [list(query_vector)],
        )

    # --- internals --------------------------------------------------------

    def _json_column(self, table: str) -> list[str]:
        path = self.table_path(table)
        if not path.is_file():
            return []
        frame = read_parquet(path)
        return [str(value) for value in frame[_JSON_COLUMN]]

    def _id_and_json(self, table: str, column: str) -> list[tuple[str, str]]:
        path = self.table_path(table)
        if not path.is_file():
            return []
        frame = read_parquet(path)
        return [
            (str(key), str(payload))
            for key, payload in zip(frame[column], frame[_JSON_COLUMN], strict=True)
        ]

    def _upsert(self, table: str, rows: list[dict[str, Any]]) -> pd.DataFrame:
        """Merge ``rows`` into ``table``, refusing to change a stored record."""
        key = _KEYS[table]
        path = self.table_path(table)
        frame = _normalize_timestamps(pd.DataFrame(rows))
        duplicated = frame[key][frame[key].duplicated()].tolist()
        if duplicated:
            raise LiteratureStoreError(
                f"{table}: duplicate {key} in one write: {sorted(set(duplicated))}"
            )
        if path.is_file():
            existing = read_parquet(path)
            stored = dict(zip(existing[key], existing[_JSON_COLUMN], strict=True))
            conflicts = sorted(
                str(row[key])
                for row in rows
                if row[key] in stored and stored[row[key]] != row[_JSON_COLUMN]
            )
            if conflicts:
                raise LiteratureStoreError(
                    f"{table}: {conflicts} already stored with different content; "
                    "literature records are append-only within a corpus release"
                )
            fresh = [row for row in rows if row[key] not in stored]
            frame = (
                pd.concat([existing, _normalize_timestamps(pd.DataFrame(fresh))], ignore_index=True)
                if fresh
                else existing
            )
        frame = frame.sort_values(key, ignore_index=True)
        write_parquet(
            frame,
            path,
            metadata={
                "lantern.table": table,
                "lantern.corpus_release": self.corpus_release,
                "lantern.schema_version": "1",
            },
        )
        return frame

    def _append(self, record: ProvenanceRecord, *, table: str) -> None:
        self._chain.append(record)
        self._table_ids[table] = record.id
