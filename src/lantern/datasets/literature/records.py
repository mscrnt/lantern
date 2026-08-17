"""SourceRecord: verbatim Europe PMC metadata plus custody fields.

This is the dossier's record type (a) — "verbatim from the API, nothing
interpreted" (``docs/research/0006-literature-subsystem-groundwork.md``
§4.1). Field values are copied from the ``resultType=core`` payload or left
``None``; nothing is summarized, normalized, or inferred here. Claims,
evidence cards, and stance records are separate, higher layers (M-L1/M-L3+)
and never share this model.

The M-L1 store (``lantern.literature``) is being built in parallel; this
module implements the dossier model spec directly so the adapter's Parquet
output already carries every custody field the store requires. Integration
friction, if any, is recorded at integration time — not papered over.

License classing implements the PMC three-way split verbatim ("Commercial Use
Allowed" / "Non-Commercial Use Only" / "Other"): a null or unrecognized
license defaults to **no redistribution** (34/200 sampled records had a null
license — dossier §3.4).
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Final, Literal

from pydantic import BaseModel, ConfigDict

#: Export gate classes derived from the per-article machine-readable license.
LicenseClass = Literal[
    "redistributable_with_attribution",  # CC0, CC BY, CC BY-SA, CC BY-ND
    "internal_use_only",  # CC BY-NC, CC BY-NC-SA, CC BY-NC-ND
    "no_redistribution",  # null, custom, or unrecognized license
]

#: Full-text availability is a data field, never a failure (dossier §3.6).
FullTextStatus = Literal[
    "retrieved",  # 200; XML stored with sha256 custody
    "not_in_oa_subset",  # OPEN_ACCESS:y AND IN_EPMC:y predicate false; never attempted
    "no_pmcid",  # predicate true but no PMCID to probe with
    "not_attempted",  # predicate true but the family runs no full-text pass
    "http_404_no_oa_fulltext",  # 404: the fact "no OA full text", recorded verbatim
    "http_error",  # other status; code recorded in full_text_http_status
]

_COMMERCIAL_ALLOWED: Final = frozenset({"cc0", "cc by", "cc by-sa", "cc by-nd", "cc-by"})
_NON_COMMERCIAL: Final = frozenset({"cc by-nc", "cc by-nc-sa", "cc by-nc-nd"})


def classify_license(license_string: str | None) -> LicenseClass:
    """Map a Europe PMC per-article license string onto the PMC three-way split.

    Unknown and ``None`` licenses are conservatively ``no_redistribution`` —
    "unknown = no redistribution" is the dossier's explicit default.
    """
    if license_string is None:
        return "no_redistribution"
    normalized = " ".join(license_string.strip().lower().split())
    if normalized in _COMMERCIAL_ALLOWED:
        return "redistributable_with_attribution"
    if normalized in _NON_COMMERCIAL:
        return "internal_use_only"
    return "no_redistribution"


class SourceRecord(BaseModel):
    """One literature source, verbatim from Europe PMC, with full custody.

    Maps 1:1 onto the CLAUDE.md Literature Agent field set (title, authors,
    journal, date, DOI, PMID, abstract, source URL) plus the non-negotiable
    custody fields (retrieval time, query, endpoint, raw payload path and
    sha256, corpus release). ``cited_by_count`` is recorded and is never a
    ranking signal.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    # identity (verbatim)
    source: str  # MED | PMC | PPR | PAT | ...
    ext_id: str
    pmid: str | None = None
    pmcid: str | None = None
    doi: str | None = None

    # bibliographic fields (verbatim)
    title: str | None = None
    author_string: str | None = None
    author_list_json: str | None = None
    journal_title: str | None = None
    first_publication_date: str | None = None
    pub_year: str | None = None
    abstract_text: str | None = None
    source_url: str  # https://europepmc.org/article/{source}/{ext_id}

    # raw carriers (verbatim; JSON-encoded where nested)
    pub_type_list: list[str] = []
    is_open_access: bool = False
    in_epmc: bool = False
    license: str | None = None
    license_class: LicenseClass = "no_redistribution"
    cited_by_count: int | None = None  # recorded, never used as a ranking signal
    has_retracted_pub_type: bool = False  # mechanical: "Retracted Publication" in pubTypeList
    mesh_heading_list_json: str | None = None
    chemical_list_json: str | None = None
    keyword_list_json: str | None = None
    full_text_url_list_json: str | None = None

    # full-text custody
    full_text_status: FullTextStatus = "not_in_oa_subset"
    full_text_http_status: int | None = None
    full_text_path: str | None = None
    full_text_sha256: str | None = None

    # retrieval custody (non-negotiable)
    retrieved_at: datetime
    query_family: str
    query_string: str
    synonym: bool
    api_endpoint: str
    api_version: str | None
    raw_payload_path: str
    raw_payload_sha256: str
    corpus_release: str


def _string_or_none(value: Any) -> str | None:
    return value if isinstance(value, str) and value != "" else None


def _flag(value: Any) -> bool:
    return isinstance(value, str) and value.upper() == "Y"


def _json_or_none(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, sort_keys=True)


def _pub_types(result: dict[str, Any]) -> list[str]:
    pub_type_list = result.get("pubTypeList")
    if not isinstance(pub_type_list, dict):
        return []
    raw = pub_type_list.get("pubType", [])
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, str)]
    return []


def record_from_core_result(
    result: dict[str, Any],
    *,
    retrieved_at: datetime,
    query_family: str,
    query_string: str,
    synonym: bool,
    api_endpoint: str,
    api_version: str | None,
    raw_payload_path: str,
    raw_payload_sha256: str,
    corpus_release: str,
) -> SourceRecord:
    """Build a :class:`SourceRecord` from one ``resultType=core`` result dict.

    Values are copied verbatim; absent fields stay ``None``/empty. Raises
    ``ValueError`` when the result lacks the ``id``/``source`` identity pair —
    an unidentifiable record cannot enter custody.
    """
    ext_id = _string_or_none(result.get("id"))
    source = _string_or_none(result.get("source"))
    if ext_id is None or source is None:
        raise ValueError("Europe PMC core result lacks the id/source identity pair")
    journal_info = result.get("journalInfo")
    journal_title: str | None = None
    if isinstance(journal_info, dict):
        journal = journal_info.get("journal")
        if isinstance(journal, dict):
            journal_title = _string_or_none(journal.get("title"))
    license_string = _string_or_none(result.get("license"))
    pub_types = _pub_types(result)
    cited_by = result.get("citedByCount")
    return SourceRecord(
        source=source,
        ext_id=ext_id,
        pmid=_string_or_none(result.get("pmid")),
        pmcid=_string_or_none(result.get("pmcid")),
        doi=_string_or_none(result.get("doi")),
        title=_string_or_none(result.get("title")),
        author_string=_string_or_none(result.get("authorString")),
        author_list_json=_json_or_none(result.get("authorList")),
        journal_title=journal_title,
        first_publication_date=_string_or_none(result.get("firstPublicationDate")),
        pub_year=_string_or_none(result.get("pubYear")),
        abstract_text=_string_or_none(result.get("abstractText")),
        source_url=f"https://europepmc.org/article/{source}/{ext_id}",
        pub_type_list=pub_types,
        is_open_access=_flag(result.get("isOpenAccess")),
        in_epmc=_flag(result.get("inEPMC")),
        license=license_string,
        license_class=classify_license(license_string),
        cited_by_count=cited_by if isinstance(cited_by, int) else None,
        has_retracted_pub_type=any(p.lower() == "retracted publication" for p in pub_types),
        mesh_heading_list_json=_json_or_none(result.get("meshHeadingList")),
        chemical_list_json=_json_or_none(result.get("chemicalList")),
        keyword_list_json=_json_or_none(result.get("keywordList")),
        full_text_url_list_json=_json_or_none(result.get("fullTextUrlList")),
        retrieved_at=retrieved_at,
        query_family=query_family,
        query_string=query_string,
        synonym=synonym,
        api_endpoint=api_endpoint,
        api_version=api_version,
        raw_payload_path=raw_payload_path,
        raw_payload_sha256=raw_payload_sha256,
        corpus_release=corpus_release,
    )
