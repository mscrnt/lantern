"""Bridge: adapter-level records into the M-L1 literature store.

The adapter (:mod:`lantern.datasets.literature`) owns fetching and raw-payload
custody; the store (:mod:`lantern.literature`) owns the subsystem's canonical
``sources.parquet`` and everything above it. This module converts the
adapter's verbatim :class:`~lantern.datasets.literature.records.SourceRecord`
into the store's :class:`lantern.literature.models.SourceRecord` and writes
through :meth:`lantern.literature.store.LiteratureStore.write_sources` — the
store's public API, nothing bypassed.

Known, deliberate deltas between the two layers (recorded, not hidden):

* the store model has no ``query_family``/``pub_year``/``keyword_list``
  columns — the adapter Parquet keeps them;
* the store model carries OA full text **inline** (verbatim ``fullTextXML``
  bytes decoded as UTF-8) AND the adapter's path + sha256 custody of those
  bytes: the search-page checksum (``raw_payload_sha256``) does not cover the
  full text, so the XML keeps its own checksum on the record and the bytes
  are re-hashed against it at conversion time;
* full-text status vocabularies differ; the mapping here is total:
  ``retrieved -> retrieved``; 404/HTTP errors -> ``unavailable`` (HTTP code
  kept); OA-predicate-false -> ``not_open_access``; everything not attempted
  -> ``not_attempted``.

A record the store's validators reject is returned as a listed rejection —
never silently dropped (Development Principle 11) and never silently
"repaired" to pass validation.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from lantern.datasets.literature.records import SourceRecord as AdapterSourceRecord
from lantern.literature import LiteratureStore
from lantern.literature import SourceRecord as StoreSourceRecord
from lantern.literature.models import FullTextStatus as StoreFullTextStatus
from lantern.literature.models import classify_license as store_classify_license
from lantern.provenance import ProvenanceChain, ProvenanceRecord, collect_software_versions

if TYPE_CHECKING:
    from pathlib import Path

    from lantern.datasets.literature.adapter import LiteratureAdapter


class StoreBridgeError(RuntimeError):
    """The snapshots cannot be exported to the store as requested."""


@dataclass(frozen=True)
class StoreExport:
    """Outcome of one export: what was written, what the store rejected.

    ``cross_family_overlap`` lists the source_ids that matched more than one
    query family; the store's per-release ``sources`` table holds one row per
    article, so the first-listed family's copy is kept — the per-family
    membership survives in the adapter's ``sources_<family>.parquet`` files.
    """

    corpus_release: str
    records_written: int
    rejections: tuple[tuple[str, str], ...]  # (source_id, validation error)
    cross_family_overlap: tuple[str, ...]  # source_ids present in >1 family
    provenance: ProvenanceRecord
    sources_parquet: Path


def _names_from_json(
    payload_json: str | None, container: str, item: str, key: str
) -> tuple[str, ...]:
    """Extract a flat name tuple from a stored raw-carrier JSON string.

    The adapter stores the VALUE of the container key (e.g.
    ``result["meshHeadingList"]`` == ``{"meshHeading": [...]}``), so the item
    key is looked up first; the container key is kept only as a fallback for a
    payload that was stored with the wrapper still on. Looking up the container
    key inside its own value was the bug that silently emptied three raw
    carriers on every stored source — an empty tuple here is indistinguishable
    from "the API returned nothing" (dossier 0006 §3.6 trap 1).
    """
    if payload_json is None:
        return ()
    parsed = json.loads(payload_json)
    if not isinstance(parsed, dict):
        return ()
    items = parsed.get(item, parsed.get(container, []) if container else [])
    if isinstance(items, dict):
        items = items.get(item, [])
    if not isinstance(items, list):
        return ()
    names: list[str] = []
    for entry in items:
        if isinstance(entry, dict):
            value = entry.get(key)
            if isinstance(value, str) and value:
                names.append(value)
        elif isinstance(entry, str) and entry:
            names.append(entry)
    return tuple(names)


def _author_names(author_list_json: str | None) -> tuple[str, ...]:
    if author_list_json is None:
        return ()
    parsed = json.loads(author_list_json)
    authors = parsed.get("author", []) if isinstance(parsed, dict) else []
    names: list[str] = []
    for author in authors if isinstance(authors, list) else []:
        if not isinstance(author, dict):
            continue
        name = author.get("fullName") or author.get("collectiveName")
        if isinstance(name, str) and name:
            names.append(name)
    return tuple(names)


def _store_full_text_status(record: AdapterSourceRecord) -> StoreFullTextStatus:
    if record.full_text_status == "retrieved":
        return "retrieved"
    if record.full_text_status in ("http_404_no_oa_fulltext", "http_error"):
        return "unavailable"
    if record.full_text_status == "not_in_oa_subset" and not record.is_open_access:
        return "not_open_access"
    return "not_attempted"


def to_store_record(
    record: AdapterSourceRecord, *, data_root: Path, corpus_release: str | None = None
) -> StoreSourceRecord:
    """Convert one adapter record to the store model (validators fully applied).

    Raises whatever the store's validators raise; the caller decides whether a
    rejection aborts or is collected — it is never ignored. When the record
    carries retrieved full text, the XML bytes are re-hashed and checked
    against the adapter's recorded ``full_text_sha256`` before they are
    inlined, and both the path and the checksum are carried onto the store
    record — the search page's ``raw_payload_sha256`` does not cover them.

    ``corpus_release`` overrides the release the STORE record declares (used
    when existing snapshots are re-bridged into a new release after a bridge
    fix); the adapter snapshot's own release is untouched.
    """
    full_text: str | None = None
    full_text_path: str | None = None
    full_text_sha256: str | None = None
    if record.full_text_status == "retrieved" and record.full_text_path is not None:
        raw_bytes = (data_root / record.full_text_path).read_bytes()
        observed_sha = hashlib.sha256(raw_bytes).hexdigest()
        if record.full_text_sha256 is not None and observed_sha != record.full_text_sha256:
            raise ValueError(
                f"full text at {record.full_text_path} hashes to {observed_sha}, "
                f"not the recorded {record.full_text_sha256}: refusing to inline "
                "bytes that do not match their custody record"
            )
        full_text = raw_bytes.decode("utf-8")
        full_text_path = record.full_text_path
        full_text_sha256 = observed_sha
    return StoreSourceRecord(
        source_id=f"{record.source}:{record.ext_id}",
        source_db=record.source,
        external_id=record.ext_id,
        pmid=record.pmid,
        pmcid=record.pmcid,
        doi=record.doi,
        title=record.title if record.title is not None else "",
        author_string=record.author_string,
        author_list=_author_names(record.author_list_json),
        journal_title=record.journal_title,
        first_publication_date=record.first_publication_date,
        abstract_text=record.abstract_text,
        full_text=full_text,
        source_url=record.source_url,
        full_text_url_list=_names_from_json(
            record.full_text_url_list_json, "fullTextUrlList", "fullTextUrl", "url"
        ),
        pub_type_list=tuple(record.pub_type_list),
        is_open_access=record.is_open_access,
        in_epmc=record.in_epmc,
        is_retracted=True if record.has_retracted_pub_type else None,
        mesh_heading_list=_names_from_json(
            record.mesh_heading_list_json, "meshHeadingList", "meshHeading", "descriptorName"
        ),
        chemical_list=_names_from_json(
            record.chemical_list_json, "chemicalList", "chemical", "name"
        ),
        cited_by_count=record.cited_by_count,
        license_raw=record.license,
        license_class=store_classify_license(record.license),
        full_text_status=_store_full_text_status(record),
        full_text_http_status=record.full_text_http_status,
        full_text_path=full_text_path,
        full_text_sha256=full_text_sha256,
        retrieved_at=record.retrieved_at,
        query_string=record.query_string,
        api_endpoint=record.api_endpoint,
        api_version=record.api_version,
        raw_payload_path=record.raw_payload_path,
        raw_payload_sha256=record.raw_payload_sha256,
        corpus_release=corpus_release if corpus_release is not None else record.corpus_release,
    )


def export_snapshots_to_store(
    adapter: LiteratureAdapter,
    dataset_ids: list[str],
    *,
    chain: ProvenanceChain | None = None,
    corpus_release: str | None = None,
) -> StoreExport:
    """Write every family's records into the store's ``sources.parquet``.

    All snapshots must share one ``corpus_release`` (families fetched the same
    day form one release). An article matching more than one family is written
    once — the first-listed family's copy wins (list ``europepmc-core`` first:
    its copy carries the full-text custody) and every overlapping source_id is
    returned in ``cross_family_overlap``. Store-validator rejections are
    collected and returned — loudly, next to the count — while the convertible
    records are written through :meth:`LiteratureStore.write_sources`.

    ``corpus_release`` re-labels the STORE release (a re-bridge of existing
    snapshots after a bridge fix; the snapshot release it was bridged from is
    recorded in the export provenance). Every retrieved full text gets its own
    ``imported_artifact`` provenance record — checksummed XML bytes distinct
    from the search page — appended to the chain before the write, so a
    lineage walk from a full-text quote reaches the bytes it quotes.
    """
    converted: dict[str, StoreSourceRecord] = {}
    rejections: list[tuple[str, str]] = []
    overlaps: list[str] = []
    releases: set[str] = set()
    for dataset_id in dataset_ids:
        for record in adapter.source_records(dataset_id):
            releases.add(record.corpus_release)
            source_id = f"{record.source}:{record.ext_id}"
            if source_id in converted:
                overlaps.append(source_id)
                continue
            try:
                converted[source_id] = to_store_record(
                    record, data_root=adapter.data_root, corpus_release=corpus_release
                )
            except (ValueError, OSError) as exc:  # pydantic errors are ValueErrors
                rejections.append((source_id, str(exc)))
    if len(releases) != 1:
        raise StoreBridgeError(
            f"snapshots span corpus releases {sorted(releases)}; one export must "
            "cover exactly one release"
        )
    if not converted:
        raise StoreBridgeError("no records survived conversion; nothing to write")
    snapshot_release = releases.pop()
    store_release = corpus_release if corpus_release is not None else snapshot_release
    export_chain = chain if chain is not None else ProvenanceChain()
    software = collect_software_versions("pandas", "pyarrow", "duckdb", "pydantic")
    for source in converted.values():
        if source.full_text_sha256 is None or source.full_text_path is None:
            continue
        export_chain.append(
            ProvenanceRecord(
                kind="imported_artifact",
                name=f"europepmc-fulltext-{source.full_text_sha256[:12]}",
                description=(
                    f"OA full-text XML for {source.source_id} stored verbatim at "
                    f"{source.full_text_path} (data_root-relative); its checksum "
                    "is the custody anchor for full-text quote spans — the search "
                    "page's raw_payload_sha256 does not cover these bytes"
                ),
                source_name="Europe PMC",
                source_url=source.api_endpoint,
                dataset_release=store_release,
                retrieved_at=source.retrieved_at,
                checksum_sha256=source.full_text_sha256,
                parameters={
                    "source_id": source.source_id,
                    "full_text_path": source.full_text_path,
                    "data_root": str(adapter.data_root),
                    "license_raw": source.license_raw,
                    "license_class": source.license_class,
                },
                software=software,
            )
        )
    store = LiteratureStore(adapter.data_root, corpus_release=store_release, chain=export_chain)
    provenance = store.write_sources(list(converted.values()))
    if snapshot_release != store_release:
        export_chain.append(
            ProvenanceRecord(
                kind="transformation",
                name=f"literature-rebridge-{store_release}",
                description=(
                    f"Store release {store_release} was re-bridged from the adapter "
                    f"snapshots of release {snapshot_release} (same raw payloads, "
                    "same fetch; bridge extraction fixed)"
                ),
                dataset_release=store_release,
                input_ids=[provenance.id],
                parameters={
                    "snapshot_release": snapshot_release,
                    "store_release": store_release,
                    "dataset_ids": list(dataset_ids),
                },
                software=software,
            )
        )
    return StoreExport(
        corpus_release=store_release,
        records_written=len(converted),
        rejections=tuple(rejections),
        cross_family_overlap=tuple(overlaps),
        provenance=provenance,
        sources_parquet=store.table_path("sources"),
    )
