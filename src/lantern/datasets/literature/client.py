"""Europe PMC REST client: rate-limited, fixture-testable, custody-friendly.

Design constraints come from the literature groundwork dossier
(``docs/research/0006-literature-subsystem-groundwork.md`` §3):

* **cursorMark is the only pagination** — ``page``/``pageNumber`` silently
  return identical ID lists, so :meth:`EuropePmcClient.search_pages` walks
  ``nextCursorMark`` exclusively.
* **Politeness**: single-threaded, hard concurrency 1, spaced to at most
  ~2.5 requests/second (the dossier's conservative <=3 req/s engineering
  choice — Europe PMC documents no numeric limit), with jittered exponential
  backoff on 429/5xx.
* **A 404 from ``fullTextXML`` is a result, not an error** — it is returned
  to the caller as the fact "no OA full text" and is never retried, and this
  client never falls back to scraping, browser automation, or any CF-bypass
  path (prohibited for literature acquisition; see ADR-0015).

The HTTP transport is injectable so tests run entirely on canned payloads —
no network in CI.
"""

from __future__ import annotations

import json
import random
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any, Final, Protocol

REST_BASE_URL: Final = "https://www.ebi.ac.uk/europepmc/webservices/rest"
ANNOTATIONS_BASE_URL: Final = "https://www.ebi.ac.uk/europepmc/annotations_api"

#: API version string the groundwork dossier measured in every response
#: (2026-08-17). A different observed version is recorded, never rejected.
EXPECTED_API_VERSION: Final = "6.9"

#: Conservative spacing: 0.4 s between request starts => <=2.5 req/s, under
#: the dossier's <=3 req/s ceiling. Not a documented server limit.
DEFAULT_MIN_INTERVAL_S: Final = 0.4

#: The Annotations API hard cap, verbatim from its error message: the
#: articleIds list parameter must contain between 1 and 8 values.
ANNOTATIONS_MAX_IDS: Final = 8

#: Statuses that are retried with backoff. 404 is deliberately NOT here.
_RETRY_STATUSES: Final = frozenset({429, 500, 502, 503, 504})

_USER_AGENT: Final = "lantern-literature-adapter (research; see project LANTERN)"
_TIMEOUT_S: Final = 120.0

#: GET query strings longer than this go through ``POST /searchPOST``
#: (measured: a 409-char boolean query returned HTTP 200 via searchPOST while
#: ``POST /search`` returns 405).
_GET_QUERY_LIMIT: Final = 900


class EuropePmcError(RuntimeError):
    """A Europe PMC request failed after retries, or returned an invalid body."""


@dataclass(frozen=True)
class HttpResponse:
    """One HTTP exchange result: final status, body bytes, requested URL."""

    status: int
    body: bytes
    url: str


class Transport(Protocol):
    """Minimal HTTP transport: one request in, one :class:`HttpResponse` out."""

    def request(
        self,
        url: str,
        *,
        data: bytes | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> HttpResponse:
        """Perform one HTTP request (GET, or POST when ``data`` is given)."""
        ...


class UrllibTransport:
    """Stdlib transport. Non-2xx statuses are returned, never raised."""

    def request(
        self,
        url: str,
        *,
        data: bytes | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> HttpResponse:
        """GET (or POST when ``data`` is given) ``url``; return the response."""
        merged = {"User-Agent": _USER_AGENT}
        if headers:
            merged.update(headers)
        request = urllib.request.Request(url, data=data, headers=merged)
        try:
            with urllib.request.urlopen(request, timeout=_TIMEOUT_S) as response:
                body: bytes = response.read()
                return HttpResponse(status=int(response.status), body=body, url=url)
        except urllib.error.HTTPError as exc:  # 4xx/5xx carry a readable body
            return HttpResponse(status=int(exc.code), body=exc.read(), url=url)


@dataclass(frozen=True)
class SearchPage:
    """One decoded page of ``/search`` results plus its verbatim payload."""

    query: str
    result_type: str
    page_size: int
    cursor_mark: str
    next_cursor_mark: str | None
    hit_count: int
    api_version: str | None
    results: tuple[dict[str, Any], ...]
    raw: bytes
    url: str
    #: HTTP status observed on the response this page was decoded from —
    #: recorded from the transport, never asserted by the caller.
    http_status: int = 200


@dataclass
class RequestLogEntry:
    """Custody trail for one performed request (recorded, never guessed)."""

    url: str
    status: int
    byte_count: int
    posted: bool = False


class EuropePmcClient:
    """Rate-limited Europe PMC REST client with an injectable transport.

    ``sleep``/``monotonic`` are injectable so throttling and backoff are unit
    testable without wall-clock time. The client is strictly sequential —
    there is deliberately no concurrency anywhere in it.
    """

    def __init__(
        self,
        transport: Transport | None = None,
        *,
        min_interval_s: float = DEFAULT_MIN_INTERVAL_S,
        max_retries: int = 4,
        backoff_base_s: float = 2.0,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        rng: random.Random | None = None,
    ) -> None:
        """Create a client; defaults follow the dossier's verified terms."""
        self._transport: Transport = transport if transport is not None else UrllibTransport()
        self._min_interval_s = min_interval_s
        self._max_retries = max_retries
        self._backoff_base_s = backoff_base_s
        self._sleep = sleep
        self._monotonic = monotonic
        self._rng = rng if rng is not None else random.Random()
        self._last_request_at: float | None = None
        self.request_log: list[RequestLogEntry] = []

    # -- low level ---------------------------------------------------------

    def _throttle(self) -> None:
        if self._last_request_at is not None:
            elapsed = self._monotonic() - self._last_request_at
            remaining = self._min_interval_s - elapsed
            if remaining > 0:
                self._sleep(remaining)
        self._last_request_at = self._monotonic()

    def _request(
        self,
        url: str,
        *,
        data: bytes | None = None,
        headers: Mapping[str, str] | None = None,
        retry_statuses: frozenset[int] = _RETRY_STATUSES,
    ) -> HttpResponse:
        """Perform one throttled request with jittered exponential backoff.

        Only ``retry_statuses`` are retried; anything else (404 included) is
        returned to the caller as data.
        """
        attempt = 0
        while True:
            self._throttle()
            response = self._transport.request(url, data=data, headers=headers)
            self.request_log.append(
                RequestLogEntry(
                    url=url,
                    status=response.status,
                    byte_count=len(response.body),
                    posted=data is not None,
                )
            )
            if response.status not in retry_statuses:
                return response
            if attempt >= self._max_retries:
                raise EuropePmcError(
                    f"Europe PMC request failed after {attempt + 1} attempts "
                    f"(last status {response.status}): {url}"
                )
            delay = self._backoff_base_s * (2**attempt) + self._rng.uniform(0.0, 1.0)
            self._sleep(delay)
            attempt += 1

    @property
    def request_count(self) -> int:
        """Number of HTTP requests performed (retries included)."""
        return len(self.request_log)

    # -- search ------------------------------------------------------------

    def search(
        self,
        query: str,
        *,
        result_type: str = "lite",
        page_size: int = 25,
        cursor_mark: str = "*",
        sort: str | None = None,
        synonym: bool = False,
    ) -> SearchPage:
        """Fetch one search page.

        ``synonym`` defaults to ``False`` and is always sent explicitly — the
        dossier measured that flipping it changes hit counts, so it must be
        pinned in provenance rather than left implicit. Long queries go
        through ``POST /searchPOST``; ``POST /search`` returns 405.
        """
        params: dict[str, str] = {
            "query": query,
            "format": "json",
            "resultType": result_type,
            "pageSize": str(page_size),
            "cursorMark": cursor_mark,
            "synonym": "true" if synonym else "false",
        }
        if sort is not None:
            params["sort"] = sort
        encoded = urllib.parse.urlencode(params)
        if len(query) > _GET_QUERY_LIMIT:
            url = f"{REST_BASE_URL}/searchPOST"
            response = self._request(
                url,
                data=encoded.encode("utf-8"),
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        else:
            url = f"{REST_BASE_URL}/search?{encoded}"
            response = self._request(url)
        if response.status != 200:
            raise EuropePmcError(
                f"Europe PMC search returned HTTP {response.status} for query {query!r}"
            )
        payload = _decode_json(response)
        hit_count = payload.get("hitCount")
        if not isinstance(hit_count, int):
            raise EuropePmcError(f"search response carries no integer hitCount: {response.url}")
        result_list = payload.get("resultList", {})
        results_raw = result_list.get("result", []) if isinstance(result_list, dict) else []
        results = tuple(item for item in results_raw if isinstance(item, dict))
        next_cursor = payload.get("nextCursorMark")
        version = payload.get("version")
        return SearchPage(
            query=query,
            result_type=result_type,
            page_size=page_size,
            cursor_mark=cursor_mark,
            next_cursor_mark=next_cursor if isinstance(next_cursor, str) else None,
            hit_count=hit_count,
            api_version=version if isinstance(version, str) else None,
            results=results,
            raw=response.body,
            url=response.url,
            http_status=response.status,
        )

    def search_pages(
        self,
        query: str,
        *,
        result_type: str,
        page_size: int,
        sort: str | None = None,
        synonym: bool = False,
    ) -> Iterator[SearchPage]:
        """Walk the full cursorMark chain, yielding each non-empty page.

        Stops when a page has no results, no ``nextCursorMark``, or a cursor
        repeats (the API signals exhaustion by returning the same cursor).
        """
        cursor = "*"
        while True:
            page = self.search(
                query,
                result_type=result_type,
                page_size=page_size,
                cursor_mark=cursor,
                sort=sort,
                synonym=synonym,
            )
            if page.results:
                yield page
            next_cursor = page.next_cursor_mark
            if not page.results or next_cursor is None or next_cursor == cursor:
                return
            cursor = next_cursor

    # -- full text ---------------------------------------------------------

    def full_text_xml(self, pmcid: str) -> HttpResponse:
        """Probe ``/rest/{pmcid}/fullTextXML``; 404 is returned, never retried.

        404 means "no OA full text" (measured: PMC6580861 despite
        ``isOpenAccess=Y``) and the caller records it as a data field. No
        fallback fetch path exists by design.
        """
        url = f"{REST_BASE_URL}/{pmcid}/fullTextXML"
        return self._request(url)

    # -- annotations -------------------------------------------------------

    def annotations(
        self,
        article_ids: list[str],
        *,
        annotation_type: str | None = None,
    ) -> HttpResponse:
        """Fetch annotations for up to 8 ``SOURCE:ID`` article ids (hard API cap)."""
        if not 1 <= len(article_ids) <= ANNOTATIONS_MAX_IDS:
            raise ValueError(
                f"the articleIds list must contain between 1 and {ANNOTATIONS_MAX_IDS} "
                f"values (got {len(article_ids)})"
            )
        params: dict[str, str] = {
            "articleIds": ",".join(article_ids),
            "format": "JSON",
        }
        if annotation_type is not None:
            params["type"] = annotation_type
        url = f"{ANNOTATIONS_BASE_URL}/annotationsByArticleIds?{urllib.parse.urlencode(params)}"
        return self._request(url)


def _decode_json(response: HttpResponse) -> dict[str, Any]:
    """Decode a JSON object body; raise :class:`EuropePmcError` otherwise."""
    try:
        payload = json.loads(response.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise EuropePmcError(f"invalid JSON from {response.url}: {exc}") from exc
    if not isinstance(payload, dict):
        raise EuropePmcError(f"expected a JSON object from {response.url}")
    return payload
