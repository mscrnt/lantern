"""Europe PMC literature adapter — real corpus ingest with verbatim custody.

Promotes the former documented stub to the M-L2 adapter of the literature
subsystem (dossier 0006 §4.5). ``download`` executes the dossier §3.8 fetch
pipeline for one pre-registered query family:

1. probe (hit-count field guard) ->
2. discovery pass (``resultType=idlist``, pageSize 1000, cursorMark walk) ->
3. known-positive control guard ->
4. metadata pass (``resultType=core``, pageSize 200) ->
5. OA full-text probe (CORE only; ``fullTextXML``; 404 recorded as data) ->
6. manifest with the corpus-release pin.

Every payload is stored verbatim with a sha256 sidecar under
``data/raw/literature/europepmc/<family>/<date>/`` and never overwritten.
``import_data`` verifies every sha and converts the metadata pass to a
``SourceRecord`` Parquet under ``data/processed/literature/<corpus-release>/``.

Zero LLM anywhere in this module, by design (M-L1..M-L4 phasing discipline).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

import pandas as pd

from lantern.datasets.base import (
    AdapterMetadata,
    DatasetAdapter,
    DatasetInfo,
    ImportResult,
)
from lantern.datasets.literature.client import (
    EXPECTED_API_VERSION,
    REST_BASE_URL,
    EuropePmcClient,
    SearchPage,
)
from lantern.datasets.literature.custody import (
    PayloadRecord,
    verify_payload,
    write_payload,
)
from lantern.datasets.literature.queries import (
    DRUG_UNRESTRICTED_QUERY,
    QUERY_FAMILIES,
    QueryFamily,
)
from lantern.datasets.literature.records import (
    SourceRecord,
    record_from_core_result,
)
from lantern.datasets.registry import register_adapter
from lantern.provenance import ProvenanceRecord, collect_software_versions, sha256_file
from lantern.storage.parquet import write_parquet

_DATASET_PREFIX: Final = "europepmc-"
_IDLIST_PAGE_SIZE: Final = 1000
_CORE_PAGE_SIZE: Final = 200
_SORT: Final = "P_PDATE_D desc"
_MANIFEST_NAME: Final = "manifest.json"
_MANIFEST_VERSION: Final = 1
_SEARCH_ENDPOINT: Final = f"{REST_BASE_URL}/search"


class FieldGuardError(RuntimeError):
    """A pre-registered query tripped a corpus trap guard.

    Either it returned zero hits (the silent unknown-field-name trap: a typo'd
    field yields an empty corpus that looks like a valid negative) or its
    known-positive control record is missing from the fetched ID set.
    """


class IngestStateError(RuntimeError):
    """The raw snapshot directory is missing, partial, or already populated."""


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


@register_adapter
class LiteratureAdapter(DatasetAdapter):
    """Europe PMC adapter for the pre-registered literature corpus families.

    Literature is an unpinnable moving source under the Data Release Policy:
    the pin is the local snapshot — a dated ``corpus_release`` id recorded in
    the manifest together with the exact query string, ``synonym`` flag, API
    version, hit counts, and fetch window.
    """

    name = "literature"

    def __init__(self, data_root: Path, client: EuropePmcClient | None = None) -> None:
        """Create the adapter; ``client`` is injectable for fixture tests."""
        super().__init__(data_root)
        self._client = client if client is not None else EuropePmcClient()

    # -- description -------------------------------------------------------

    def metadata(self) -> AdapterMetadata:
        """Return the Europe PMC source description."""
        return AdapterMetadata(
            source_name="Europe PMC",
            homepage_url="https://europepmc.org",
            description=(
                "Europe PMC Articles RESTful API adapter for the pre-registered "
                "literature corpus families (dossier 0006 §3.2): CORE "
                "(MSI x dependency, ingested in full with OA full text where "
                "retrievable) and DRUG-baseline (drug layer restricted to the "
                "0003 §5.6 novelty-baseline genes). Raw JSON/XML payloads are "
                "stored verbatim with sha256 custody; abstracts are stored, "
                "never redistributed; closed full text is never fetched."
            ),
            citation_hint=(
                "Europe PMC Articles RESTful API "
                "(https://europepmc.org/RestfulWebService), API version "
                f"{EXPECTED_API_VERSION} at dossier measurement time"
            ),
        )

    def version(self) -> str | None:
        """Return ``None``: literature has no pinnable release.

        The pin is the per-snapshot ``corpus_release`` id recorded in each
        raw manifest and on every imported row.
        """
        return None

    def available_datasets(self) -> list[DatasetInfo]:
        """Enumerate the ingestable query families as datasets."""
        return [
            DatasetInfo(
                dataset_id=f"{_DATASET_PREFIX}{family.family}",
                title=f"Europe PMC {family.family} corpus family",
                description=family.description,
                release=None,
                formats=["json", "xml", "parquet"],
            )
            for family in QUERY_FAMILIES.values()
        ]

    # -- layout ------------------------------------------------------------

    @property
    def raw_base_dir(self) -> Path:
        """Raw custody root: ``data/raw/literature/europepmc/``."""
        return self.data_root / "raw" / "literature" / "europepmc"

    def raw_family_dir(self, family: str, fetch_date: str) -> Path:
        """Snapshot directory for one family and UTC fetch date."""
        return self.raw_base_dir / family / fetch_date

    def processed_release_dir(self, corpus_release: str) -> Path:
        """Import output directory: ``data/processed/literature/<corpus-release>/``."""
        return self.data_root / "processed" / "literature" / corpus_release

    def _family_for(self, dataset_id: str) -> QueryFamily:
        key = dataset_id.removeprefix(_DATASET_PREFIX)
        if not dataset_id.startswith(_DATASET_PREFIX) or key not in QUERY_FAMILIES:
            available = ", ".join(f"{_DATASET_PREFIX}{name}" for name in QUERY_FAMILIES)
            raise ValueError(
                f"unknown literature dataset id {dataset_id!r}; available: {available}"
            )
        return QUERY_FAMILIES[key]

    # -- download ----------------------------------------------------------

    def download(self, dataset_id: str, dest: Path | None = None) -> Path:
        """Fetch one query family for real and store every byte with custody.

        Runs the dossier §3.8 pipeline (probe -> idlist walk -> control guard
        -> core walk -> optional full-text probe -> manifest). Refuses to run
        into a directory that already holds any payload: raw snapshots are
        never overwritten, and a partial directory must be inspected and
        removed by a human, never silently resumed over.
        """
        family = self._family_for(dataset_id)
        started = _utc_now()
        fetch_date = started.strftime("%Y-%m-%d")
        corpus_release = f"{fetch_date}-1"
        dest_dir = dest if dest is not None else self.raw_family_dir(family.family, fetch_date)
        if dest_dir.exists() and any(dest_dir.iterdir()):
            raise IngestStateError(
                f"raw snapshot directory {dest_dir} is not empty; raw payloads are "
                "never overwritten. Inspect and remove the partial snapshot, or "
                "pass an explicit empty dest."
            )

        client = self._client
        requests_before = client.request_count
        api_versions: set[str] = set()

        # 1. Probe + zero-hit field guard (dossier §3.6 trap 1).
        probe = client.search(
            family.query, result_type="idlist", page_size=1, synonym=family.synonym
        )
        if probe.api_version:
            api_versions.add(probe.api_version)
        if probe.hit_count <= 0:
            raise FieldGuardError(
                f"pre-registered query family {family.family!r} returned 0 hits; "
                "an unknown field name returns 0 silently, so an empty corpus is "
                "treated as a broken query, never as a valid negative"
            )

        # Reference probe for the drug family: the unrestricted dossier count.
        drug_unrestricted_hits: int | None = None
        if family.family == "drug-baseline":
            unrestricted = client.search(
                DRUG_UNRESTRICTED_QUERY,
                result_type="idlist",
                page_size=1,
                synonym=family.synonym,
            )
            drug_unrestricted_hits = unrestricted.hit_count

        # 2. Discovery pass: idlist cursorMark walk (the resumable frontier).
        id_pages: list[dict[str, Any]] = []
        ids: list[tuple[str, str]] = []
        for index, page in enumerate(
            client.search_pages(
                family.query,
                result_type="idlist",
                page_size=_IDLIST_PAGE_SIZE,
                sort=_SORT,
                synonym=family.synonym,
            ),
            start=1,
        ):
            if page.api_version:
                api_versions.add(page.api_version)
            stored = write_payload(dest_dir, f"idlist-p{index:04d}.json", page.raw)
            id_pages.append(_page_entry(stored, page))
            ids.extend(
                (str(result["source"]), str(result["id"]))
                for result in page.results
                if "id" in result and "source" in result
            )
        unique_ids = {f"{source}:{ext_id}" for source, ext_id in ids}

        # 3. Known-positive control guard (dossier §3.6 trap 1, second half).
        control = f"{family.known_positive_source}:{family.known_positive_ext_id}"
        if control not in unique_ids:
            raise FieldGuardError(
                f"known-positive control {control} is missing from the fetched ID set "
                f"of family {family.family!r} ({len(unique_ids)} unique ids); the "
                "query no longer covers a record it must contain — refusing to "
                "store a corpus that fails its control"
            )

        # 4. Metadata pass: resultType=core, stored verbatim.
        core_pages: list[dict[str, Any]] = []
        core_results: list[dict[str, Any]] = []
        for index, page in enumerate(
            client.search_pages(
                family.query,
                result_type="core",
                page_size=_CORE_PAGE_SIZE,
                sort=_SORT,
                synonym=family.synonym,
            ),
            start=1,
        ):
            if page.api_version:
                api_versions.add(page.api_version)
            stored = write_payload(dest_dir, f"core-p{index:04d}.json", page.raw)
            core_pages.append(_page_entry(stored, page))
            core_results.extend(page.results)

        # 5. Full-text pass (CORE only): OPEN_ACCESS + IN_EPMC predicate, then
        #    a fullTextXML probe per article. 404 is recorded, never retried,
        #    and no other fetch path exists (no scraping, ever).
        full_text_articles: dict[str, dict[str, Any]] = {}
        tallies = {"attempted": 0, "retrieved": 0, "http_404_no_oa_fulltext": 0, "http_error": 0}
        if family.fetch_full_text:
            fulltext_dir = dest_dir / "fulltext"
            for pmcid in _retrievable_pmcids(core_results):
                tallies["attempted"] += 1
                response = client.full_text_xml(pmcid)
                if response.status == 200:
                    stored = write_payload(fulltext_dir, f"{pmcid}.xml", response.body)
                    full_text_articles[pmcid] = {
                        "status": "retrieved",
                        "http_status": 200,
                        "path": str(stored.path.relative_to(dest_dir)),
                        "sha256": stored.sha256,
                        "size_bytes": stored.size_bytes,
                    }
                    tallies["retrieved"] += 1
                elif response.status == 404:
                    full_text_articles[pmcid] = {
                        "status": "http_404_no_oa_fulltext",
                        "http_status": 404,
                    }
                    tallies["http_404_no_oa_fulltext"] += 1
                else:
                    full_text_articles[pmcid] = {
                        "status": "http_error",
                        "http_status": response.status,
                    }
                    tallies["http_error"] += 1

        # 6. Manifest: the corpus-release pin.
        finished = _utc_now()
        manifest: dict[str, Any] = {
            "manifest_version": _MANIFEST_VERSION,
            "corpus_release": corpus_release,
            "family": family.family,
            "dataset_id": dataset_id,
            "query": family.query,
            "synonym": family.synonym,
            "sort": _SORT,
            "api_endpoint": _SEARCH_ENDPOINT,
            "expected_api_version": EXPECTED_API_VERSION,
            "api_versions_observed": sorted(api_versions),
            "probe_hit_count": probe.hit_count,
            "unique_ids": len(unique_ids),
            "core_results": len(core_results),
            "dossier_reference_hits": family.dossier_reference_hits,
            "dossier_reference_note": family.dossier_reference_note,
            "drug_unrestricted_hit_count": drug_unrestricted_hits,
            "known_positive": {
                "source": family.known_positive_source,
                "ext_id": family.known_positive_ext_id,
                "present": True,
            },
            "fetch_started_utc": _iso(started),
            "fetch_finished_utc": _iso(finished),
            "request_count": client.request_count - requests_before,
            "rate_limit": {
                "min_interval_s": 0.4,
                "concurrency": 1,
                "note": (
                    "conservative engineering choice (<=3 req/s), not a documented "
                    "server limit; jittered exponential backoff on 429/5xx"
                ),
            },
            "id_pages": id_pages,
            "core_pages": core_pages,
            "full_text": {**tallies, "articles": full_text_articles},
        }
        manifest_bytes = json.dumps(manifest, indent=2, sort_keys=False).encode("utf-8") + b"\n"
        write_payload(dest_dir, _MANIFEST_NAME, manifest_bytes)
        return dest_dir

    # -- import ------------------------------------------------------------

    def import_data(
        self,
        dataset_id: str,
        source_path: Path | None = None,
        *,
        dest_dir: Path | None = None,
    ) -> ImportResult:
        """Convert one raw snapshot to a ``SourceRecord`` Parquet with provenance.

        Verifies the manifest and every core-page payload against its sha256
        sidecar before parsing (unverified data is never imported). Duplicate
        ids across pages are kept once and counted in ``details``; ``SRC:PAT``
        patent records are excluded per the dossier's CORE disposition with
        their ids listed in ``details`` — recorded, never silently dropped
        (the raw payloads retain them verbatim). Returns an
        ``imported_artifact`` provenance record chained to a fresh
        ``source_dataset`` record for the snapshot (also returned, in
        ``details["source_record"]``).
        """
        family = self._family_for(dataset_id)
        raw_dir = source_path if source_path is not None else self._latest_snapshot(family.family)
        manifest = self._load_manifest(raw_dir)
        corpus_release = str(manifest["corpus_release"])
        records, duplicates, excluded_patents = self._build_source_records(
            family, raw_dir, manifest
        )

        frame = pd.DataFrame([record.model_dump() for record in records])
        out_dir = dest_dir if dest_dir is not None else self.processed_release_dir(corpus_release)
        out_path = out_dir / f"sources_{family.family.replace('-', '_')}.parquet"
        write_parquet(
            frame,
            out_path,
            metadata={
                "lantern.dataset_id": dataset_id,
                "lantern.corpus_release": corpus_release,
                "lantern.query_family": family.family,
                "lantern.query": str(manifest["query"]),
                "lantern.synonym": json.dumps(manifest["synonym"]),
                "lantern.api_version": _first_api_version(manifest) or "",
                "lantern.manifest_sha256": verify_payload(raw_dir / _MANIFEST_NAME),
            },
        )

        source_record = self._source_record(family, manifest, raw_dir)
        imported = ProvenanceRecord(
            kind="imported_artifact",
            name=f"literature-{family.family}-{corpus_release}",
            description=(
                f"SourceRecord Parquet for Europe PMC family {family.family!r}, "
                f"corpus release {corpus_release}: {len(records)} records "
                f"({len(duplicates)} duplicate ids kept once), verbatim API fields "
                "plus custody columns. No interpretation, no LLM."
            ),
            source_name="Europe PMC",
            checksum_sha256=sha256_file(out_path),
            input_ids=[source_record.id],
            parameters={
                "dataset_id": dataset_id,
                "corpus_release": corpus_release,
                "records": len(records),
                "duplicate_ids": duplicates,
                "excluded_patent_ids": excluded_patents,
                "full_text_tallies": {
                    key: value
                    for key, value in manifest.get("full_text", {}).items()
                    if key != "articles"
                },
            },
            software=collect_software_versions("pandas", "pyarrow", "pydantic"),
        )
        return ImportResult(
            output_paths=[out_path],
            provenance=imported,
            details={
                "source_record": source_record,
                "records": len(records),
                "duplicates": len(duplicates),
                "excluded_patents": len(excluded_patents),
                "corpus_release": corpus_release,
            },
        )

    # -- helpers -----------------------------------------------------------

    def source_records(
        self, dataset_id: str, source_path: Path | None = None
    ) -> list[SourceRecord]:
        """Return the verified snapshot's :class:`SourceRecord` list (no Parquet write).

        Same sha256 verification and duplicate handling as :meth:`import_data`;
        used by the store bridge so downstream layers consume the exact records
        the adapter builds.
        """
        family = self._family_for(dataset_id)
        raw_dir = source_path if source_path is not None else self._latest_snapshot(family.family)
        manifest = self._load_manifest(raw_dir)
        records, _duplicates, _excluded = self._build_source_records(family, raw_dir, manifest)
        return records

    def _build_source_records(
        self, family: QueryFamily, raw_dir: Path, manifest: dict[str, Any]
    ) -> tuple[list[SourceRecord], list[str], list[str]]:
        """Parse verified core pages into records.

        Duplicates are kept once and counted; ``SRC:PAT`` patent records are
        excluded per the dossier's CORE disposition, with their ids returned so
        the exclusion lands in provenance (raw payloads retain them verbatim).
        """
        corpus_release = str(manifest["corpus_release"])
        full_text_articles: dict[str, dict[str, Any]] = manifest.get("full_text", {}).get(
            "articles", {}
        )
        records: list[SourceRecord] = []
        seen: set[str] = set()
        duplicates: list[str] = []
        excluded_patents: list[str] = []
        for entry in manifest["core_pages"]:
            page_path = raw_dir / str(entry["name"])
            verify_payload(page_path)
            payload = json.loads(page_path.read_bytes().decode("utf-8"))
            results = payload.get("resultList", {}).get("result", [])
            retrieved_at = datetime.fromisoformat(str(entry["retrieved_at"]))
            for result in results:
                record = record_from_core_result(
                    result,
                    retrieved_at=retrieved_at,
                    query_family=family.family,
                    query_string=str(manifest["query"]),
                    synonym=bool(manifest["synonym"]),
                    api_endpoint=str(manifest["api_endpoint"]),
                    api_version=_first_api_version(manifest),
                    raw_payload_path=str(page_path.relative_to(self.data_root)),
                    raw_payload_sha256=str(entry["sha256"]),
                    corpus_release=corpus_release,
                )
                key = f"{record.source}:{record.ext_id}"
                if record.source == "PAT":
                    if key not in excluded_patents:
                        excluded_patents.append(key)
                    continue
                if key in seen:
                    duplicates.append(key)
                    continue
                seen.add(key)
                records.append(
                    _with_full_text_status(record, full_text_articles, raw_dir, self.data_root)
                )
        return records, duplicates, excluded_patents

    def _latest_snapshot(self, family: str) -> Path:
        base = self.raw_base_dir / family
        if not base.is_dir():
            raise IngestStateError(
                f"no raw snapshot for family {family!r} under {base}; run download first"
            )
        candidates = sorted(
            (path for path in base.iterdir() if (path / _MANIFEST_NAME).is_file()),
            key=lambda path: path.name,
        )
        if not candidates:
            raise IngestStateError(
                f"no completed snapshot (manifest present) for family {family!r} under {base}"
            )
        return candidates[-1]

    def _load_manifest(self, raw_dir: Path) -> dict[str, Any]:
        manifest_path = raw_dir / _MANIFEST_NAME
        if not manifest_path.is_file():
            raise IngestStateError(f"snapshot {raw_dir} has no {_MANIFEST_NAME}; incomplete run")
        verify_payload(manifest_path)
        manifest = json.loads(manifest_path.read_bytes().decode("utf-8"))
        if manifest.get("manifest_version") != _MANIFEST_VERSION:
            raise IngestStateError(
                f"unsupported manifest_version {manifest.get('manifest_version')!r} in "
                f"{manifest_path} (expected {_MANIFEST_VERSION})"
            )
        return dict(manifest)

    def _source_record(
        self, family: QueryFamily, manifest: dict[str, Any], raw_dir: Path
    ) -> ProvenanceRecord:
        return ProvenanceRecord(
            kind="source_dataset",
            name=f"europepmc-{family.family}-{manifest['corpus_release']}",
            description=(
                "Europe PMC corpus snapshot (unpinnable moving source; the pin is "
                "this dated local snapshot per the Data Release Policy). Exact "
                "query, synonym flag, API version, hit counts and fetch window "
                "are recorded in the manifest beside the raw payloads."
            ),
            source_name="Europe PMC",
            source_url=str(manifest["api_endpoint"]),
            dataset_release=str(manifest["corpus_release"]),
            retrieved_at=datetime.fromisoformat(
                str(manifest["fetch_finished_utc"]).replace("Z", "+00:00")
            ),
            parameters={
                "family": family.family,
                "query": manifest["query"],
                "synonym": manifest["synonym"],
                "sort": manifest["sort"],
                "api_versions_observed": manifest["api_versions_observed"],
                "probe_hit_count": manifest["probe_hit_count"],
                "unique_ids": manifest["unique_ids"],
                "dossier_reference_hits": manifest["dossier_reference_hits"],
                "fetch_started_utc": manifest["fetch_started_utc"],
                "fetch_finished_utc": manifest["fetch_finished_utc"],
                "request_count": manifest["request_count"],
                "raw_dir": str(raw_dir),
            },
            software=collect_software_versions("pandas", "pyarrow", "pydantic"),
        )


def _page_entry(stored: PayloadRecord, page: SearchPage) -> dict[str, Any]:
    """Manifest entry for one stored search page."""
    return {
        "name": stored.path.name,
        "sha256": stored.sha256,
        "size_bytes": stored.size_bytes,
        "retrieved_at": _iso(_utc_now()),
        "cursor_mark": page.cursor_mark,
        "result_count": len(page.results),
        "hit_count": page.hit_count,
    }


def _retrievable_pmcids(core_results: list[dict[str, Any]]) -> list[str]:
    """PMCIDs satisfying the dossier's retrievable predicate, in result order.

    The predicate is ``isOpenAccess == "Y" AND inEPMC == "Y"`` — measured as
    the reliable gate; ``isOpenAccess`` alone is not a promise of retrievable
    full text (dossier §3.6 trap 2).
    """
    pmcids: list[str] = []
    seen: set[str] = set()
    for result in core_results:
        pmcid = result.get("pmcid")
        if (
            isinstance(pmcid, str)
            and pmcid
            and pmcid not in seen
            and str(result.get("isOpenAccess", "")).upper() == "Y"
            and str(result.get("inEPMC", "")).upper() == "Y"
        ):
            seen.add(pmcid)
            pmcids.append(pmcid)
    return pmcids


def _first_api_version(manifest: dict[str, Any]) -> str | None:
    versions = manifest.get("api_versions_observed") or []
    return str(versions[0]) if versions else None


def _with_full_text_status(
    record: SourceRecord,
    full_text_articles: dict[str, dict[str, Any]],
    raw_dir: Path,
    data_root: Path,
) -> SourceRecord:
    """Attach the manifest's full-text outcome to one record (absence is data)."""
    if not (record.is_open_access and record.in_epmc):
        return record
    if record.pmcid is None:
        return record.model_copy(update={"full_text_status": "no_pmcid"})
    outcome = full_text_articles.get(record.pmcid)
    if outcome is None:
        # Family fetched without a full-text pass (e.g. drug-baseline).
        return record.model_copy(update={"full_text_status": "not_attempted"})
    updates: dict[str, Any] = {
        "full_text_status": outcome["status"],
        "full_text_http_status": outcome.get("http_status"),
    }
    if outcome.get("path") is not None:
        updates["full_text_path"] = str((raw_dir / str(outcome["path"])).relative_to(data_root))
        updates["full_text_sha256"] = outcome.get("sha256")
    return record.model_copy(update=updates)
