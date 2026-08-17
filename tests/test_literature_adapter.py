"""Tests for the Europe PMC literature adapter (M-L2).

Fixture-only: every payload here is CANNED SYNTHETIC TEST DATA — NOT
LITERATURE EVIDENCE — served through a fake transport. No network is touched
anywhere in this module (the real ingest is a separate, sanctioned run).
"""

from __future__ import annotations

import json
import urllib.parse
from pathlib import Path
from typing import Any

import pytest

from lantern.datasets.literature import (
    BASELINE_GENES,
    CORE_FAMILY,
    DRUG_BASELINE_FAMILY,
    EuropePmcClient,
    EuropePmcError,
    FieldGuardError,
    HttpResponse,
    IngestStateError,
    LiteratureAdapter,
    PayloadExistsError,
    PayloadIntegrityError,
    classify_license,
    verify_payload,
    write_payload,
)
from lantern.datasets.literature.queries import DRUG_UNRESTRICTED_QUERY
from lantern.provenance import ProvenanceChain, sha256_file
from lantern.storage.parquet import read_parquet, read_parquet_metadata

# --- fixture helpers --------------------------------------------------------


def _search_body(
    hit_count: int,
    results: list[dict[str, Any]],
    next_cursor: str | None,
) -> bytes:
    payload: dict[str, Any] = {
        "version": "6.9",
        "hitCount": hit_count,
        "resultList": {"result": results},
    }
    if next_cursor is not None:
        payload["nextCursorMark"] = next_cursor
    return json.dumps(payload).encode("utf-8")


def _params(url: str, data: bytes | None) -> dict[str, str]:
    query = data.decode("utf-8") if data is not None else urllib.parse.urlparse(url).query
    return {key: values[0] for key, values in urllib.parse.parse_qs(query).items()}


class RoutingTransport:
    """Fake transport: routes each request through a handler, logging URLs."""

    def __init__(self, handler: Any) -> None:
        self.handler = handler
        self.requests: list[str] = []

    def request(
        self,
        url: str,
        *,
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> HttpResponse:
        self.requests.append(url)
        response = self.handler(url, data)
        assert isinstance(response, HttpResponse)
        return response


def _fast_client(transport: RoutingTransport) -> EuropePmcClient:
    """Client with no real sleeping and a deterministic clock."""
    clock = {"now": 0.0}

    def monotonic() -> float:
        clock["now"] += 0.001
        return clock["now"]

    return EuropePmcClient(
        transport,
        sleep=lambda _s: None,
        monotonic=monotonic,
    )


# CANNED core results (SYNTHETIC TEST DATA). MED:30971823 mirrors the real
# Chan 2019 identity because it is the CORE family's known-positive control;
# every other value is invented for the fixture.
_CORE_RESULTS: list[dict[str, Any]] = [
    {
        "id": "30971823",
        "source": "MED",
        "pmid": "30971823",
        "pmcid": "PMC6580861",
        "doi": "10.1038/s41586-019-1102-x",
        "title": "Fixture control record (WRN/MSI flagship identity)",
        "authorString": "Fixture A, Fixture B.",
        "journalInfo": {"journal": {"title": "Fixture Journal"}},
        "firstPublicationDate": "2019-04-10",
        "pubYear": "2019",
        "abstractText": "Synthetic fixture abstract, not literature evidence.",
        "pubTypeList": {"pubType": ["research-article", "Journal Article"]},
        "isOpenAccess": "Y",
        "inEPMC": "Y",
        "citedByCount": 3,
    },
    {
        "id": "1000001",
        "source": "MED",
        "pmid": "1000001",
        "title": "Fixture closed-access record",
        "pubTypeList": {"pubType": ["Journal Article", "Retracted Publication"]},
        "isOpenAccess": "N",
        "inEPMC": "Y",
        "license": "cc by-nc",
    },
    {
        "id": "PPR900001",
        "source": "PPR",
        "title": "Fixture preprint record",
        "pubTypeList": {"pubType": ["Preprint"]},
        "isOpenAccess": "N",
        "inEPMC": "N",
    },
    {
        "id": "1000002",
        "source": "MED",
        "pmid": "1000002",
        "pmcid": "PMC1111",
        "title": "Fixture OA record with retrievable full text",
        "isOpenAccess": "Y",
        "inEPMC": "Y",
        "license": "CC BY",
        "keywordList": {"keyword": ["fixture"]},
    },
    {
        "id": "1000003",
        "source": "MED",
        "pmid": "1000003",
        "title": "Fixture OA record without a PMCID",
        "isOpenAccess": "Y",
        "inEPMC": "Y",
        "license": "cc0",
    },
    {
        "id": "EP1234567",
        "source": "PAT",
        "title": "Fixture patent record (excluded per CORE disposition)",
    },
]

_IDLIST_PAGES = [
    (
        [
            {"id": "30971823", "source": "MED"},
            {"id": "1000001", "source": "MED"},
            {"id": "PPR900001", "source": "PPR"},
        ],
        "CUR2",
    ),
    ([{"id": "1000002", "source": "MED"}, {"id": "1000003", "source": "MED"}], None),
]


def _core_corpus_handler(url: str, data: bytes | None) -> HttpResponse:
    """Serve a complete CORE-family walk from canned pages."""
    if url.endswith("/fullTextXML"):
        if "PMC6580861" in url:  # the Chan case: OA-flagged yet 404
            return HttpResponse(status=404, body=b"not found", url=url)
        if "PMC1111" in url:
            return HttpResponse(status=200, body=b"<article>fixture xml</article>", url=url)
        raise AssertionError(f"unexpected fullTextXML probe: {url}")
    params = _params(url, data)
    result_type = params["resultType"]
    cursor = params.get("cursorMark", "*")
    if result_type == "idlist":
        if params["pageSize"] == "1":  # probe
            return HttpResponse(
                status=200, body=_search_body(5, [{"id": "x", "source": "MED"}], None), url=url
            )
        pages = {"*": 0, "CUR2": 1}
        results, next_cursor = _IDLIST_PAGES[pages[cursor]]
        return HttpResponse(status=200, body=_search_body(5, results, next_cursor), url=url)
    if result_type == "core":
        if cursor == "*":
            # First core page; a duplicate of MED:1000001 appears on page 2.
            return HttpResponse(
                status=200, body=_search_body(5, _CORE_RESULTS[:4], "CORE2"), url=url
            )
        return HttpResponse(
            status=200,
            body=_search_body(5, [_CORE_RESULTS[4], _CORE_RESULTS[5], _CORE_RESULTS[1]], None),
            url=url,
        )
    raise AssertionError(f"unexpected request: {url}")


# --- client: cursor walking -------------------------------------------------


def test_cursor_walk_visits_every_page_and_stops() -> None:
    transport = RoutingTransport(_core_corpus_handler)
    client = _fast_client(transport)
    pages = list(client.search_pages(CORE_FAMILY.query, result_type="idlist", page_size=1000))
    ids = [result["id"] for page in pages for result in page.results]
    assert ids == ["30971823", "1000001", "PPR900001", "1000002", "1000003"]
    cursors = [page.cursor_mark for page in pages]
    assert cursors == ["*", "CUR2"]


def test_cursor_walk_stops_on_repeated_cursor() -> None:
    def handler(url: str, data: bytes | None) -> HttpResponse:
        # Exhaustion signalled by returning the same cursorMark forever.
        return HttpResponse(
            status=200,
            body=_search_body(1, [{"id": "1", "source": "MED"}], "SAME"),
            url=url,
        )

    transport = RoutingTransport(handler)
    client = _fast_client(transport)
    pages = []
    for page in client.search_pages("q", result_type="idlist", page_size=1000):
        pages.append(page)
        if len(pages) > 5:  # safety net: must terminate well before this
            break
    assert len(pages) == 2  # cursor "*" then "SAME"; "SAME" -> "SAME" stops


def test_long_query_goes_through_search_post() -> None:
    captured: dict[str, Any] = {}

    def handler(url: str, data: bytes | None) -> HttpResponse:
        captured["url"] = url
        captured["data"] = data
        return HttpResponse(status=200, body=_search_body(1, [], None), url=url)

    client = _fast_client(RoutingTransport(handler))
    long_query = " OR ".join(f'"GENE{i}"' for i in range(200))
    assert len(long_query) > 900
    client.search(long_query, result_type="idlist", page_size=1)
    assert captured["url"].endswith("/searchPOST")
    assert captured["data"] is not None


def test_synonym_flag_always_sent_explicitly() -> None:
    seen: list[str] = []

    def handler(url: str, data: bytes | None) -> HttpResponse:
        seen.append(_params(url, data)["synonym"])
        return HttpResponse(status=200, body=_search_body(1, [], None), url=url)

    client = _fast_client(RoutingTransport(handler))
    client.search("q", result_type="idlist", page_size=1)
    client.search("q", result_type="idlist", page_size=1, synonym=True)
    assert seen == ["false", "true"]


# --- client: throttling and backoff ----------------------------------------


def test_rate_limit_spaces_requests() -> None:
    sleeps: list[float] = []
    clock = {"now": 100.0}

    def handler(url: str, data: bytes | None) -> HttpResponse:
        return HttpResponse(status=200, body=_search_body(1, [], None), url=url)

    client = EuropePmcClient(
        RoutingTransport(handler),
        min_interval_s=0.4,
        sleep=sleeps.append,
        monotonic=lambda: clock["now"],
    )
    client.search("q", result_type="idlist", page_size=1)
    client.search("q", result_type="idlist", page_size=1)  # zero elapsed time
    assert sleeps == [pytest.approx(0.4)]


def test_backoff_retries_429_then_succeeds() -> None:
    statuses = iter([429, 429, 200])

    def handler(url: str, data: bytes | None) -> HttpResponse:
        status = next(statuses)
        body = _search_body(1, [], None) if status == 200 else b"slow down"
        return HttpResponse(status=status, body=body, url=url)

    sleeps: list[float] = []
    client = EuropePmcClient(
        RoutingTransport(handler),
        sleep=sleeps.append,
        monotonic=lambda: 0.0,
        backoff_base_s=2.0,
    )
    page = client.search("q", result_type="idlist", page_size=1)
    assert page.hit_count == 1
    assert client.request_count == 3
    backoff_sleeps = [s for s in sleeps if s >= 2.0]
    assert len(backoff_sleeps) == 2  # exponential, jittered
    assert backoff_sleeps[1] >= 4.0


def test_backoff_gives_up_after_max_retries() -> None:
    def handler(url: str, data: bytes | None) -> HttpResponse:
        return HttpResponse(status=503, body=b"", url=url)

    client = EuropePmcClient(
        RoutingTransport(handler),
        max_retries=2,
        sleep=lambda _s: None,
        monotonic=lambda: 0.0,
    )
    with pytest.raises(EuropePmcError, match="after 3 attempts"):
        client.search("q", result_type="idlist", page_size=1)


def test_annotations_id_cap_enforced() -> None:
    client = _fast_client(RoutingTransport(lambda url, data: HttpResponse(200, b"{}", url)))
    with pytest.raises(ValueError, match="between 1 and 8"):
        client.annotations([f"MED:{i}" for i in range(9)])


# --- license classing -------------------------------------------------------


@pytest.mark.parametrize(
    ("license_string", "expected"),
    [
        ("cc by", "redistributable_with_attribution"),
        ("CC BY", "redistributable_with_attribution"),
        ("cc0", "redistributable_with_attribution"),
        ("cc by-sa", "redistributable_with_attribution"),
        ("cc by-nd", "redistributable_with_attribution"),
        ("cc by-nc", "internal_use_only"),
        ("cc by-nc-nd", "internal_use_only"),
        ("cc by-nc-sa", "internal_use_only"),
        (None, "no_redistribution"),  # null license: unknown = no redistribution
        ("custom publisher terms", "no_redistribution"),
        ("", "no_redistribution"),
    ],
)
def test_license_three_way_split(license_string: str | None, expected: str) -> None:
    assert classify_license(license_string) == expected


# --- custody ----------------------------------------------------------------


def test_payload_custody_roundtrip(tmp_path: Path) -> None:
    record = write_payload(tmp_path, "response.json", b'{"synthetic": true}')
    assert record.path.read_bytes() == b'{"synthetic": true}'
    assert verify_payload(record.path) == record.sha256
    sidecar = tmp_path / "response.json.sha256"
    assert sidecar.read_text().split()[0] == record.sha256


def test_payload_overwrite_refused(tmp_path: Path) -> None:
    write_payload(tmp_path, "response.json", b"one")
    with pytest.raises(PayloadExistsError, match="refusing to overwrite"):
        write_payload(tmp_path, "response.json", b"two")


def test_payload_tamper_detected(tmp_path: Path) -> None:
    record = write_payload(tmp_path, "response.json", b"original")
    record.path.write_bytes(b"tampered")
    with pytest.raises(PayloadIntegrityError, match="does not match"):
        verify_payload(record.path)


def test_payload_missing_sidecar_detected(tmp_path: Path) -> None:
    path = tmp_path / "orphan.json"
    path.write_bytes(b"data")
    with pytest.raises(PayloadIntegrityError, match="missing sha256 sidecar"):
        verify_payload(path)


# --- field guards -----------------------------------------------------------


def test_zero_hit_query_trips_field_guard(tmp_path: Path) -> None:
    def handler(url: str, data: bytes | None) -> HttpResponse:
        return HttpResponse(status=200, body=_search_body(0, [], None), url=url)

    adapter = LiteratureAdapter(tmp_path, client=_fast_client(RoutingTransport(handler)))
    with pytest.raises(FieldGuardError, match="0 hits"):
        adapter.download("europepmc-core")


def test_missing_known_positive_trips_field_guard(tmp_path: Path) -> None:
    def handler(url: str, data: bytes | None) -> HttpResponse:
        return HttpResponse(
            status=200,
            body=_search_body(1, [{"id": "9999", "source": "MED"}], None),
            url=url,
        )

    adapter = LiteratureAdapter(tmp_path, client=_fast_client(RoutingTransport(handler)))
    with pytest.raises(FieldGuardError, match="known-positive control MED:30971823"):
        adapter.download("europepmc-core")


def test_unknown_dataset_id_rejected(tmp_path: Path) -> None:
    adapter = LiteratureAdapter(tmp_path)
    with pytest.raises(ValueError, match="europepmc-core"):
        adapter.download("europepmc-tumor")


# --- end-to-end: download + import on canned payloads -----------------------


@pytest.fixture
def core_snapshot(tmp_path: Path) -> tuple[Path, LiteratureAdapter, RoutingTransport]:
    transport = RoutingTransport(_core_corpus_handler)
    adapter = LiteratureAdapter(tmp_path, client=_fast_client(transport))
    raw_dir = adapter.download("europepmc-core")
    return raw_dir, adapter, transport


def test_download_stores_every_payload_with_sidecars(
    core_snapshot: tuple[Path, LiteratureAdapter, RoutingTransport],
) -> None:
    raw_dir, _adapter, transport = core_snapshot
    names = sorted(p.name for p in raw_dir.iterdir() if not p.name.endswith(".sha256"))
    assert names == [
        "core-p0001.json",
        "core-p0002.json",
        "fulltext",
        "idlist-p0001.json",
        "idlist-p0002.json",
        "manifest.json",
    ]
    for path in raw_dir.rglob("*"):
        if path.is_file() and not path.name.endswith(".sha256"):
            verify_payload(path)  # every payload has a valid sidecar
    # Only the sanctioned REST endpoints were touched — no scraping paths.
    assert all(url.startswith("https://www.ebi.ac.uk/europepmc/") for url in transport.requests)
    # The 404 full text was probed exactly once and never retried.
    chan_probes = [u for u in transport.requests if "PMC6580861" in u]
    assert len(chan_probes) == 1


def test_manifest_records_the_corpus_release_pin(
    core_snapshot: tuple[Path, LiteratureAdapter, RoutingTransport],
) -> None:
    raw_dir, _adapter, _transport = core_snapshot
    manifest = json.loads((raw_dir / "manifest.json").read_text())
    assert manifest["query"] == CORE_FAMILY.query
    assert manifest["synonym"] is False
    assert manifest["api_versions_observed"] == ["6.9"]
    assert manifest["probe_hit_count"] == 5
    assert manifest["unique_ids"] == 5
    assert manifest["dossier_reference_hits"] == 2166  # drift baseline, recorded
    assert manifest["known_positive"]["present"] is True
    assert manifest["corpus_release"].endswith("-1")
    assert manifest["full_text"] == {
        "attempted": 2,
        "retrieved": 1,
        "http_404_no_oa_fulltext": 1,
        "http_error": 0,
        "articles": {
            "PMC6580861": {"status": "http_404_no_oa_fulltext", "http_status": 404},
            "PMC1111": {
                "status": "retrieved",
                "http_status": 200,
                "path": "fulltext/PMC1111.xml",
                "sha256": manifest["full_text"]["articles"]["PMC1111"]["sha256"],
                "size_bytes": len(b"<article>fixture xml</article>"),
            },
        },
    }


def test_download_refuses_to_overwrite_existing_snapshot(
    core_snapshot: tuple[Path, LiteratureAdapter, RoutingTransport],
) -> None:
    _raw_dir, adapter, _transport = core_snapshot
    with pytest.raises(IngestStateError, match="never overwritten"):
        adapter.download("europepmc-core")


def test_import_builds_source_records_with_custody(
    core_snapshot: tuple[Path, LiteratureAdapter, RoutingTransport],
) -> None:
    raw_dir, adapter, _transport = core_snapshot
    result = adapter.import_data("europepmc-core")
    frame = read_parquet(result.output_paths[0])
    assert len(frame) == 5  # 7 core results: 1 duplicate kept once, 1 PAT excluded
    assert result.details["duplicates"] == 1
    assert result.details["excluded_patents"] == 1  # SRC:PAT disposition, recorded
    assert result.provenance.parameters["excluded_patent_ids"] == ["PAT:EP1234567"]
    by_id = {row["ext_id"]: row for row in frame.to_dict("records")}

    # Full-text status is a data field with the dossier's vocabulary.
    assert by_id["30971823"]["full_text_status"] == "http_404_no_oa_fulltext"
    assert by_id["30971823"]["full_text_http_status"] == 404
    assert by_id["1000001"]["full_text_status"] == "not_in_oa_subset"
    assert by_id["PPR900001"]["full_text_status"] == "not_in_oa_subset"
    assert by_id["1000002"]["full_text_status"] == "retrieved"
    assert by_id["1000002"]["full_text_sha256"] is not None
    assert by_id["1000003"]["full_text_status"] == "no_pmcid"

    # License three-way split enforced per record; null -> no redistribution.
    assert by_id["30971823"]["license_class"] == "no_redistribution"
    assert by_id["1000001"]["license_class"] == "internal_use_only"
    assert by_id["1000002"]["license_class"] == "redistributable_with_attribution"

    # Verbatim carriers and mechanical flags.
    assert by_id["1000001"]["has_retracted_pub_type"]
    assert list(by_id["PPR900001"]["pub_type_list"]) == ["Preprint"]
    assert by_id["30971823"]["source_url"] == "https://europepmc.org/article/MED/30971823"

    # Custody columns are populated on every row.
    for row in by_id.values():
        assert row["query_string"] == CORE_FAMILY.query
        assert row["raw_payload_sha256"]
        assert str(row["raw_payload_path"]).startswith("raw/literature/europepmc/core/")
        assert row["corpus_release"] == result.details["corpus_release"]

    # Parquet schema metadata carries the release pin.
    metadata = read_parquet_metadata(result.output_paths[0])
    assert metadata["lantern.query_family"] == "core"
    assert metadata["lantern.corpus_release"] == result.details["corpus_release"]
    assert metadata["lantern.query"] == CORE_FAMILY.query

    # Provenance: imported_artifact chains to the snapshot's source_dataset.
    source_record = result.details["source_record"]
    chain = ProvenanceChain([source_record, result.provenance])
    chain.validate()
    assert result.provenance.input_ids == [source_record.id]
    assert result.provenance.checksum_sha256 == sha256_file(result.output_paths[0])
    assert raw_dir == Path(source_record.parameters["raw_dir"])


def test_import_detects_tampered_core_page(
    core_snapshot: tuple[Path, LiteratureAdapter, RoutingTransport],
) -> None:
    raw_dir, adapter, _transport = core_snapshot
    page = raw_dir / "core-p0001.json"
    payload = json.loads(page.read_text())
    payload["resultList"]["result"][0]["title"] = "silently edited"
    page.write_text(json.dumps(payload))
    with pytest.raises(PayloadIntegrityError, match="does not match"):
        adapter.import_data("europepmc-core")


def test_import_without_snapshot_raises(tmp_path: Path) -> None:
    adapter = LiteratureAdapter(tmp_path)
    with pytest.raises(IngestStateError, match="run download first"):
        adapter.import_data("europepmc-core")


# --- drug-baseline family ---------------------------------------------------


def _drug_handler(url: str, data: bytes | None) -> HttpResponse:
    assert not url.endswith("/fullTextXML"), "drug-baseline must never probe full text"
    params = _params(url, data)
    if params["query"] == DRUG_UNRESTRICTED_QUERY:
        return HttpResponse(status=200, body=_search_body(10, [], None), url=url)
    results_by_type: dict[str, list[dict[str, Any]]] = {
        "idlist": [
            {"id": "39589774", "source": "MED"},
            {"id": "2000001", "source": "MED"},
        ],
        "core": [
            {
                "id": "39589774",
                "source": "MED",
                "pmid": "39589774",
                "title": "Fixture drug-layer control record",
                "isOpenAccess": "N",
                "inEPMC": "N",
            },
            {
                "id": "2000001",
                "source": "MED",
                "pmcid": "PMC2222",
                "title": "Fixture OA drug-layer record (no full-text pass)",
                "isOpenAccess": "Y",
                "inEPMC": "Y",
                "license": "cc by",
            },
        ],
    }
    if params["pageSize"] == "1":
        return HttpResponse(
            status=200, body=_search_body(2, [{"id": "x", "source": "MED"}], None), url=url
        )
    return HttpResponse(
        status=200, body=_search_body(2, results_by_type[params["resultType"]], None), url=url
    )


def test_drug_baseline_family_metadata_only(tmp_path: Path) -> None:
    transport = RoutingTransport(_drug_handler)
    adapter = LiteratureAdapter(tmp_path, client=_fast_client(transport))
    raw_dir = adapter.download("europepmc-drug-baseline")
    manifest = json.loads((raw_dir / "manifest.json").read_text())
    assert manifest["full_text"]["attempted"] == 0
    assert manifest["dossier_reference_hits"] is None  # no baseline for the restriction
    assert manifest["drug_unrestricted_hit_count"] == 10  # drift reference, recorded
    assert not any(url.endswith("/fullTextXML") for url in transport.requests)

    result = adapter.import_data("europepmc-drug-baseline")
    frame = read_parquet(result.output_paths[0])
    by_id = {row["ext_id"]: row for row in frame.to_dict("records")}
    # OA predicate true, but this family runs no full-text pass: recorded as such.
    assert by_id["2000001"]["full_text_status"] == "not_attempted"
    assert by_id["39589774"]["full_text_status"] == "not_in_oa_subset"
    assert read_parquet_metadata(result.output_paths[0])["lantern.query_family"] == "drug-baseline"


# --- frozen query contract --------------------------------------------------


def test_query_families_are_frozen_and_guarded() -> None:
    assert CORE_FAMILY.synonym is False  # synonym pinned explicitly (dossier §3.1)
    assert DRUG_BASELINE_FAMILY.synonym is False
    assert CORE_FAMILY.known_positive_ext_id == "30971823"  # Chan 2019
    assert DRUG_BASELINE_FAMILY.known_positive_ext_id == "39589774"  # Castro 2025
    assert CORE_FAMILY.fetch_full_text is True
    assert DRUG_BASELINE_FAMILY.fetch_full_text is False
    # Every baseline gene and alias appears verbatim in the drug query.
    for gene in BASELINE_GENES:
        assert f'"{gene}"' in DRUG_BASELINE_FAMILY.query
    # The TUMOR family is pre-flagged too loose and must not be ingestable.
    from lantern.datasets.literature.queries import (
        QUERY_FAMILIES,
        SEED_SUPPLEMENT_FAMILY,
        SEED_SUPPLEMENT_IDS,
    )

    assert set(QUERY_FAMILIES) == {"core", "drug-baseline", "seed-supplement"}
    assert "tumor" not in QUERY_FAMILIES
    # The seed supplement asks for exactly the ids it names, by identifier.
    for _source, ext_id in SEED_SUPPLEMENT_IDS:
        assert f'EXT_ID:"{ext_id}"' in SEED_SUPPLEMENT_FAMILY.query
    assert SEED_SUPPLEMENT_FAMILY.dossier_reference_hits == len(SEED_SUPPLEMENT_IDS)
    assert SEED_SUPPLEMENT_FAMILY.known_positive_ext_id in {
        ext_id for _source, ext_id in SEED_SUPPLEMENT_IDS
    }


# --- store bridge (M-L1 integration) ----------------------------------------


def test_bridge_exports_snapshot_through_store_api(
    core_snapshot: tuple[Path, LiteratureAdapter, RoutingTransport],
) -> None:
    from lantern.datasets.literature.bridge import export_snapshots_to_store
    from lantern.literature import LiteratureStore

    _raw_dir, adapter, _transport = core_snapshot
    chain = ProvenanceChain()
    export = export_snapshots_to_store(adapter, ["europepmc-core"], chain=chain)
    assert export.records_written == 5
    assert export.rejections == ()  # nothing silently dropped, nothing rejected
    assert export.sources_parquet.is_file()
    assert export.provenance.kind == "transformation"

    store = LiteratureStore(adapter.data_root, corpus_release=export.corpus_release)
    stored = {record.source_id: record for record in store.read_sources()}
    assert len(stored) == 5
    # Status vocabulary mapped, HTTP code preserved, inline text only when retrieved.
    assert stored["MED:30971823"].full_text_status == "unavailable"
    assert stored["MED:30971823"].full_text_http_status == 404
    assert stored["MED:30971823"].full_text is None
    assert stored["MED:1000002"].full_text_status == "retrieved"
    assert stored["MED:1000002"].full_text == "<article>fixture xml</article>"
    # Full-text byte custody survives the bridge: the XML keeps its own path
    # and sha256 on the record (the search page's checksum does not cover it).
    assert stored["MED:1000002"].full_text_path is not None
    assert stored["MED:1000002"].full_text_sha256 is not None
    ft_path = adapter.data_root / str(stored["MED:1000002"].full_text_path)
    assert sha256_file(ft_path) == stored["MED:1000002"].full_text_sha256
    assert stored["MED:30971823"].full_text_path is None  # nothing retrieved, no custody
    # Every retrieved full text gets its own imported_artifact provenance record.
    fulltext_records = [
        record
        for record in chain.records()
        if record.kind == "imported_artifact" and record.name.startswith("europepmc-fulltext-")
    ]
    assert len(fulltext_records) == 1
    assert fulltext_records[0].checksum_sha256 == stored["MED:1000002"].full_text_sha256
    assert stored["MED:1000003"].full_text_status == "not_attempted"  # OA but no PMCID
    assert stored["PPR:PPR900001"].full_text_status == "not_open_access"
    # Mechanical carriers survive: license grouping, retraction flag, custody.
    assert stored["MED:1000002"].license_class == "commercial_use_allowed"
    assert stored["MED:1000001"].license_class == "non_commercial_only"
    assert stored["MED:1000001"].is_retracted is True
    assert stored["MED:30971823"].license_class == "other_or_unknown"
    for record in stored.values():
        assert record.corpus_release == export.corpus_release
        assert record.raw_payload_sha256


def test_bridge_preserves_raw_carriers_from_real_api_shapes(tmp_path: Path) -> None:
    """meshHeadingList / chemicalList / fullTextUrlList survive the bridge.

    A shape-fidelity test, not a hand-built dict matching the parser's
    assumptions: the nested structures below mirror the REAL Europe PMC
    ``resultType=core`` shapes (container key wrapping an item-key list of
    dicts), which is exactly the shape the old lookup silently emptied on
    all 3,277 stored sources. Values are synthetic.
    """
    from datetime import UTC, datetime

    from lantern.datasets.literature.bridge import to_store_record
    from lantern.datasets.literature.records import record_from_core_result

    result = {
        "id": "77000001",
        "source": "MED",
        "pmid": "77000001",
        "title": "Fixture record with real-shaped nested carriers",
        "abstractText": "Synthetic fixture abstract, not literature evidence.",
        "meshHeadingList": {
            "meshHeading": [
                {"majorTopic_YN": "N", "descriptorName": "Synthetic Descriptor One"},
                {
                    "majorTopic_YN": "Y",
                    "descriptorName": "Synthetic Descriptor Two",
                    "meshQualifierList": {"meshQualifier": [{"qualifierName": "genetics"}]},
                },
            ]
        },
        "chemicalList": {
            "chemical": [
                {"name": "Synthetic Compound A", "registryNumber": "0"},
                {"name": "Synthetic Compound B", "registryNumber": "0"},
            ]
        },
        "fullTextUrlList": {
            "fullTextUrl": [
                {
                    "availability": "Subscription required",
                    "documentStyle": "doi",
                    "site": "DOI",
                    "url": "https://doi.org/10.0000/synthetic.77000001",
                }
            ]
        },
        "authorList": {"author": [{"fullName": "Fixture A"}, {"fullName": "Fixture B"}]},
    }
    record = record_from_core_result(
        result,
        retrieved_at=datetime(2026, 8, 17, tzinfo=UTC),
        query_family="core",
        query_string="fixture query",
        synonym=False,
        api_endpoint="https://example.invalid/search",
        api_version="6.9",
        raw_payload_path="raw/literature/europepmc/core/2026-08-17/core-p0001.json",
        raw_payload_sha256="0" * 64,
        corpus_release="2026-08-17-1",
    )
    stored = to_store_record(record, data_root=tmp_path)
    assert stored.mesh_heading_list == ("Synthetic Descriptor One", "Synthetic Descriptor Two")
    assert stored.chemical_list == ("Synthetic Compound A", "Synthetic Compound B")
    assert stored.full_text_url_list == ("https://doi.org/10.0000/synthetic.77000001",)
    assert stored.author_list == ("Fixture A", "Fixture B")


def test_bridge_refuses_full_text_that_fails_its_checksum(tmp_path: Path) -> None:
    """Inlined full text must hash to the adapter's recorded custody sha256."""
    from datetime import UTC, datetime

    from lantern.datasets.literature.bridge import to_store_record
    from lantern.datasets.literature.records import SourceRecord as AdapterSourceRecord

    xml_path = tmp_path / "raw" / "fulltext" / "PMC77000002.xml"
    xml_path.parent.mkdir(parents=True)
    xml_path.write_text("<article>fixture xml</article>", encoding="utf-8")
    base: dict[str, Any] = {
        "source": "MED",
        "ext_id": "77000002",
        "pmcid": "PMC77000002",
        "title": "Fixture OA record",
        "source_url": "https://europepmc.org/article/MED/77000002",
        "is_open_access": True,
        "in_epmc": True,
        "license": "cc by",
        "license_class": "redistributable_with_attribution",
        "full_text_status": "retrieved",
        "full_text_path": "raw/fulltext/PMC77000002.xml",
        "retrieved_at": datetime(2026, 8, 17, tzinfo=UTC),
        "query_family": "core",
        "query_string": "fixture query",
        "synonym": False,
        "api_endpoint": "https://example.invalid/search",
        "api_version": "6.9",
        "raw_payload_path": "raw/core-p0001.json",
        "raw_payload_sha256": "0" * 64,
        "corpus_release": "2026-08-17-1",
    }
    good = AdapterSourceRecord(**base, full_text_sha256=sha256_file(xml_path))
    stored = to_store_record(good, data_root=tmp_path)
    assert stored.full_text_sha256 == sha256_file(xml_path)
    assert stored.full_text_path == "raw/fulltext/PMC77000002.xml"

    tampered = AdapterSourceRecord(**base, full_text_sha256="f" * 64)
    with pytest.raises(ValueError, match="custody"):
        to_store_record(tampered, data_root=tmp_path)


def test_bridge_rejects_are_loud_not_silent(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from lantern.datasets.literature.bridge import to_store_record
    from lantern.datasets.literature.records import SourceRecord as AdapterSourceRecord

    titleless = AdapterSourceRecord(
        source="MED",
        ext_id="42",
        source_url="https://europepmc.org/article/MED/42",
        retrieved_at=datetime(2026, 8, 17, tzinfo=UTC),
        query_family="core",
        query_string="q",
        synonym=False,
        api_endpoint="https://example.invalid/search",
        api_version="6.9",
        raw_payload_path="raw/literature/europepmc/core/2026-08-17/core-p0001.json",
        raw_payload_sha256="0" * 64,
        corpus_release="2026-08-17-1",
    )
    with pytest.raises(ValueError, match="title"):
        to_store_record(titleless, data_root=tmp_path)


def test_bridge_deduplicates_cross_family_overlap_loudly(tmp_path: Path) -> None:
    from lantern.datasets.literature.bridge import export_snapshots_to_store

    transport = RoutingTransport(_drug_handler)
    adapter = LiteratureAdapter(tmp_path, client=_fast_client(transport))
    adapter.download("europepmc-drug-baseline")
    # The same family listed twice: every article overlaps; each is written
    # once and every overlapping source_id is reported, never silently merged.
    export = export_snapshots_to_store(
        adapter, ["europepmc-drug-baseline", "europepmc-drug-baseline"]
    )
    assert export.records_written == 2
    assert sorted(export.cross_family_overlap) == ["MED:2000001", "MED:39589774"]
