"""Search public literature indexes and preserve the origin of each result."""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import time
import unicodedata
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from contextlib import contextmanager, nullcontext
from datetime import timezone
from email.utils import parsedate_to_datetime
from html import unescape
from threading import Lock
from urllib.parse import quote, unquote, urlsplit

import httpx
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from .additional_index_records import datacite_doi_records, datacite_records, europe_pmc_records
from .openaire_records import openaire_records


EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
OPENALEX_WORKS = "https://api.openalex.org/works"
OPENALEX_FIELDS = "id,doi,title,publication_year,abstract_inverted_index,best_oa_location,open_access,authorships"
CROSSREF_WORKS = "https://api.crossref.org/works"
OPENAIRE_PRODUCTS = "https://api.openaire.eu/graph/v3/research-products"
EUROPE_PMC_SEARCH = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
DATACITE_DOIS = "https://api.datacite.org/dois"
DATACITE_TEXT_TYPES = "conference-paper,dissertation,journal-article,preprint,report"
ADDITIONAL_INDEX_SECONDS = {"OpenAIRE": 8, "Europe PMC": 8, "DataCite": 8}
CROSSREF_LOOKUP_LIMIT = 2
CROSSREF_REQUEST_SECONDS = 3
CROSSREF_BACKOFF_SECONDS = 10
CORE_SEARCH_SECONDS = 12
CORE_REQUEST_SECONDS = 8
PROVIDER_BACKOFF_SECONDS = 30
DOI_IN_TEXT = re.compile(r"(?<![\w.])10\.\d{4,9}/[-._;()/:a-z0-9]+", re.I | re.ASCII)
ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV = "{http://arxiv.org/schemas/atom}"
TIMEOUT = httpx.Timeout(9, connect=5)
USER_AGENT = "VeritasLab/1.0 (research discovery)"
CORE_TEXT_LIMIT = 180_000
CORE_ACCESS_NOTICE = "not available for public api users"
DANGLING_JATS_CLOSE = re.compile(r"</jats:[a-zA-Z][a-zA-Z0-9_.-]*\s*\Z")
STOP_WORDS = {
    "a", "an", "and", "are", "by", "does", "for", "from", "how", "in",
    "is", "of", "on", "or", "that", "the", "to", "using", "what", "with",
}


def clean_text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    text = unescape(re.sub(r"</?[a-zA-Z][^>]*>", " ", value))
    # An index can truncate a serialized abstract just before the closing angle bracket.
    return " ".join(DANGLING_JATS_CLOSE.sub("", text).split())


def link(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 2_048 or not value:
        return None
    if "\\" in value or any(ord(character) < 33 for character in value):
        return None
    try:
        parts = urlsplit(value)
        if (
            parts.scheme == "https"
            and parts.hostname
            and not parts.username
            and not parts.password
            and "@" not in parts.netloc
            and parts.port in (None, 443)
        ):
            return value
    except ValueError:
        pass
    return None


def normalize_doi(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = unquote(value.strip()).lower()
    normalized = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", normalized)
    if re.fullmatch(r"10\.\d{4,9}/[!-~]+", normalized):
        return normalized
    return None


def requested_dois_in(text: str) -> tuple[str, ...]:
    """Find ordinary DOI identifiers in a research question."""
    found = {}
    for match in DOI_IN_TEXT.finditer(unquote(text)):
        identifier = match.group().rstrip(".,;:")
        while identifier.endswith(")") and identifier.count(")") > identifier.count("("):
            identifier = identifier[:-1].rstrip(".,;:")
        if doi := normalize_doi(identifier):
            found[doi] = None
    return tuple(found)


def normalize_title(title: str) -> str:
    return "".join(
        character for character in unicodedata.normalize("NFKC", title).casefold()
        if character.isalnum()
    )


def normalize_pmc(value: object) -> str | None:
    match = re.fullmatch(r"(?:PMC)?([1-9]\d{0,10})", str(value or ""), re.IGNORECASE)
    return f"PMC{match[1]}" if match else None


def arxiv_url(value: object, path: str = "pdf") -> str | None:
    if not isinstance(value, str):
        return None
    if re.fullmatch(r"(?:\d{4}\.\d{4,5}|[a-z.-]+/\d{7})(?:v[1-9]\d*)?", value):
        return f"https://arxiv.org/{path}/{value}"
    return None


def ncbi_parameters() -> dict:
    parameters = {"tool": "veritaslab"}
    if email := os.getenv("NCBI_EMAIL"):
        parameters["email"] = email
    if key := os.getenv("NCBI_API_KEY"):
        parameters["api_key"] = key
    return parameters


class _Pacer:
    """Reserve request start times across concurrent searches in this process."""

    def __init__(self, interval: float):
        self.interval = interval
        self.next_time = 0.0
        self.lock = Lock()

    async def wait(self) -> None:
        with self.lock:
            now = time.monotonic()
            start = max(now, self.next_time)
            self.next_time = start + self.interval
        if start > now:
            await asyncio.sleep(start - now)


def _retry_delay(value: str) -> float:
    value = value.strip()
    if re.fullmatch(r"[0-9]{1,9}", value):
        return max(1, int(value))
    try:
        retry_at = parsedate_to_datetime(value)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        return max(1, retry_at.timestamp() - time.time())
    except (TypeError, ValueError, OverflowError, OSError):
        return PROVIDER_BACKOFF_SECONDS


class _ProviderDeferred(Exception):
    pass


class _ProviderGate:
    """Share provider cooldown and admission across workers in this process."""

    def __init__(self, *, single_request: bool = False, hourly_limit: int = 0):
        self.single_request = single_request
        self.hourly_limit = hourly_limit
        self.admitted = deque()
        self.active = False
        self.retry_at = 0.0
        self.lock = Lock()

    @contextmanager
    def attempt(self):
        with self.lock:
            now = time.monotonic()
            if now < self.retry_at:
                raise _ProviderDeferred("Provider cooldown after an earlier HTTP 429")
            if self.single_request and self.active:
                raise _ProviderDeferred("Another provider request is still running")
            if self.hourly_limit:
                while self.admitted and self.admitted[0] <= now - 3600:
                    self.admitted.popleft()
                if len(self.admitted) >= self.hourly_limit:
                    raise _ProviderDeferred("Public API hourly request budget reached")
                self.admitted.append(now)
            if self.single_request:
                self.active = True
        try:
            yield
        except httpx.HTTPStatusError as error:
            if error.response.status_code == 429:
                retry_at = time.monotonic() + _retry_delay(error.response.headers.get("Retry-After", ""))
                with self.lock:
                    self.retry_at = max(self.retry_at, retry_at)
            raise
        finally:
            if self.single_request:
                with self.lock:
                    self.active = False


arxiv_pacer = _Pacer(3.1)
arxiv_connection = asyncio.Lock()
semantic_pacer = _Pacer(1.05)
ncbi_pacer = _Pacer(0.36)
crossref_pacer = _Pacer(0.25)
crossref_connection = Lock()
_crossref_retry_at = 0.0
_PROVIDER_GATES = {
    "Semantic Scholar": _ProviderGate(single_request=True), "CORE": _ProviderGate(),
    "OpenAIRE": _ProviderGate(single_request=True, hourly_limit=60),
    "Europe PMC": _ProviderGate(), "DataCite": _ProviderGate(),
}


def _record(title: object, **fields: object) -> dict:
    external_id = fields.get("external_id")
    return {
        **fields,
        "title": clean_text(title),
        "external_id": str(external_id) if type(external_id) in (str, int) else None,
        "doi": normalize_doi(fields.get("doi")),
        "url": link(fields.get("url")),
        "pdf_url": link(fields.get("pdf_url")),
        "pmc_id": normalize_pmc(fields.get("pmc_id")),
        "abstract": clean_text(fields.get("abstract")),
        "license": clean_text(fields.get("license")) or None,
    }


async def _get(client: httpx.AsyncClient, url: str, **kwargs) -> httpx.Response:
    response = await client.get(url, **kwargs)
    response.raise_for_status()
    return response


def _openalex_abstract(index: object) -> str:
    if not isinstance(index, dict):
        return ""
    positions = sorted(
        (position, word)
        for word, offsets in index.items()
        if isinstance(word, str) and isinstance(offsets, list)
        for position in offsets
        if isinstance(position, int)
    )
    return " ".join(word for _, word in positions)


def _openalex_institutions(authorships: object) -> list[str]:
    if not isinstance(authorships, list):
        return []
    names = []
    for authorship in authorships:
        institutions = authorship.get("institutions") if isinstance(authorship, dict) else None
        if not isinstance(institutions, list):
            continue
        for institution in institutions:
            if isinstance(institution, dict):
                name = clean_text(institution.get("display_name"))
                if name:
                    names.append(name)
    return list(dict.fromkeys(names))


def _openalex_headers() -> dict:
    key = os.getenv("OPENALEX_API_KEY")
    return {"Authorization": f"Bearer {key}"} if key else {}


def _openalex_record(item: dict) -> dict:
    location = item.get("best_oa_location") or {}
    return _record(
        item.get("title"), external_id=item.get("id"), doi=item.get("doi"),
        year=item.get("publication_year"),
        abstract=_openalex_abstract(item.get("abstract_inverted_index")),
        pdf_url=location.get("pdf_url"),
        url=location.get("landing_page_url") or item.get("doi") or item.get("id"),
        license=location.get("license"), institutions=_openalex_institutions(item.get("authorships")),
    )


async def _openalex(client: httpx.AsyncClient, query: str, limit: int) -> list[dict]:
    response = await _get(
        client, OPENALEX_WORKS, headers=_openalex_headers(),
        params={
            "search": query, "filter": "is_oa:true", "per-page": limit,
            "select": OPENALEX_FIELDS,
        },
    )
    return [_openalex_record(item) for item in response.json()["results"]]


async def _openalex_doi(client: httpx.AsyncClient, doi: str, _limit: int) -> list[dict]:
    response = await client.get(
        f"{OPENALEX_WORKS}/doi:{quote(doi, safe='')}", headers=_openalex_headers(),
        params={"select": OPENALEX_FIELDS + ",locations"},
    )
    if response.status_code == 404:
        return []
    response.raise_for_status()
    item = response.json()
    if not isinstance(item, dict):
        raise ValueError("Expected an OpenAlex work")
    canonical = normalize_doi(item.get("doi"))
    locations = [item.get("best_oa_location"), *(item.get("locations") or [])]
    exact_locations = [
        location for location in locations if isinstance(location, dict)
        and (normalize_doi(location.get("doi")) or normalize_doi(location.get("landing_page_url"))) == doi
    ]
    if canonical != doi and not exact_locations:
        return []

    # A merged work can carry multiple editions. Use open files only from
    # locations that explicitly identify the requested DOI.
    location = next((row for row in exact_locations if row.get("is_oa") is True and link(row.get("pdf_url"))), None)
    source_url = f"https://doi.org/{quote(doi, safe='/')}"
    record = _openalex_record({
        **item,
        "doi": source_url,
        "best_oa_location": {**(location or {}), "landing_page_url": source_url},
    })
    if canonical != doi:
        record.update(abstract="", year=None)
    else:
        # An institutional copy can use a repository handle instead of a DOI.
        # Require the canonical work here and verify the downloaded DOI in the parser.
        for row in locations:
            if not isinstance(row, dict) or row.get("is_oa") is not True or row.get("version") != "publishedVersion":
                continue
            identified_dois = {normalize_doi(row.get(key)) for key in ("doi", "landing_page_url")}
            if identified_dois - {None, doi}:
                continue
            source = row.get("source")
            pdf_url, landing = link(row.get("pdf_url")), link(row.get("landing_page_url"))
            if not pdf_url or pdf_url == record["pdf_url"] or not landing:
                continue
            if not isinstance(source, dict) or source.get("type") != "repository":
                continue
            name, source_id = clean_text(source.get("display_name"))[:240], link(source.get("id"))
            if name and source_id and len(source_id) <= 180:
                record["repository_pdf"] = {
                    "doi": doi, "source": name, "url": landing, "pdf_url": pdf_url,
                    "license": clean_text(row.get("license")) or None,
                    "repositories": [{"id": source_id, "name": name}],
                }
                break
    return [record]


async def _crossref_doi(client: httpx.AsyncClient, doi: str, _limit: int) -> list[dict]:
    global _crossref_retry_at
    await crossref_pacer.wait()
    async with asyncio.timeout(CROSSREF_REQUEST_SECONDS):
        response = await client.get(
            f"{CROSSREF_WORKS}/{quote(doi, safe='')}",
            timeout=httpx.Timeout(CROSSREF_REQUEST_SECONDS, connect=1.5),
        )
    if response.status_code == 404:
        return []
    if response.status_code == 429:
        header = response.headers.get("Retry-After", "")
        retry_after = int(header) if re.fullmatch(r"[0-9]{1,9}", header) else CROSSREF_BACKOFF_SECONDS
        _crossref_retry_at = time.monotonic() + max(CROSSREF_BACKOFF_SECONDS, retry_after)
    response.raise_for_status()
    payload = response.json()
    work = payload.get("message") if isinstance(payload, dict) else None
    if not isinstance(work, dict) or normalize_doi(work.get("DOI")) != doi:
        raise ValueError("Crossref returned a different or malformed DOI")
    titles = work.get("title")
    title = titles[0] if isinstance(titles, list) and titles else None
    # The DOI resolver is the sole link. Deposited link fields do not establish full-text access.
    url = f"https://doi.org/{quote(doi, safe='/')}"
    record = _record(title, doi=doi, external_id=doi, url=url, abstract=work.get("abstract"))
    if not normalize_title(record["title"]):
        raise ValueError("Crossref returned a malformed title")
    return [record]


async def _pmc(client: httpx.AsyncClient, query: str, limit: int) -> list[dict]:
    await ncbi_pacer.wait()
    response = await _get(
        client, f"{EUTILS}/esearch.fcgi",
        params={
            **ncbi_parameters(), "db": "pmc", "retmode": "json", "retmax": limit,
            "term": f"({query}) AND open access[filter]", "sort": "relevance",
        },
    )
    ids = response.json()["esearchresult"]["idlist"]
    if not ids:
        return []
    await ncbi_pacer.wait()
    response = await _get(
        client, f"{EUTILS}/esummary.fcgi",
        params={
            **ncbi_parameters(), "db": "pmc", "retmode": "json", "id": ",".join(ids),
        },
    )
    summaries = response.json()["result"]
    result = []
    for uid in ids:
        item = summaries.get(uid) or {}
        identifiers = {
            identifier.get("idtype"): identifier.get("value")
            for identifier in item.get("articleids", [])
        }
        pmcid = normalize_pmc(identifiers.get("pmcid") or uid)
        year = re.match(r"\d{4}", item.get("pubdate") or "")
        result.append(_record(
            item.get("title"), doi=identifiers.get("doi"), external_id=pmcid,
            pmc_id=pmcid, year=int(year[0]) if year else None,
            url=f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/" if pmcid else None,
            pmc_open_access=True,
        ))
    return result


async def _core(client: httpx.AsyncClient, query: str, limit: int) -> list[dict]:
    key = os.getenv("CORE_API_KEY")
    response = await _get(
        client, "https://api.core.ac.uk/v3/search/works/",
        params={"q": query, "limit": limit},
        headers={"Authorization": f"Bearer {key}"} if key else {},
    )
    result = []
    for item in response.json()["results"]:
        identifier = item.get("id")
        pdf_url = item.get("downloadUrl")
        record_url = (
            f"https://core.ac.uk/works/{identifier}" if re.fullmatch(r"[1-9]\d*", str(identifier)) else None
        )
        abstract = clean_text(item.get("abstract"))
        body = item.get("fullText")
        fulltext = " ".join(body[:CORE_TEXT_LIMIT].split()) if isinstance(body, str) else ""
        if isinstance(body, str) and len(body) > CORE_TEXT_LIMIT:
            fulltext = fulltext.rpartition(" ")[0]
        normalized_body = fulltext.casefold()
        body_without_heading = re.sub(r"^abstract(?:\s*:\s*|\s+)", "", normalized_body)
        access_notice = normalized_body.removeprefix("full text is ").rstrip(".") == CORE_ACCESS_NOTICE
        core_text = (
            {"url": record_url, "text": fulltext}
            if record_url and fulltext and body_without_heading != abstract.casefold() and not access_notice
            else None
        )
        result.append(_record(
            item.get("title"), doi=item.get("doi"), external_id=identifier,
            year=item.get("yearPublished"), abstract=item.get("abstract"),
            url=record_url or pdf_url, pdf_url=pdf_url, core_text=core_text,
        ))
    return result


async def _semantic_scholar(client: httpx.AsyncClient, query: str, limit: int) -> list[dict]:
    await semantic_pacer.wait()
    key = os.getenv("SEMANTIC_SCHOLAR_API_KEY")
    response = await _get(
        client, "https://api.semanticscholar.org/graph/v1/paper/search",
        headers={"x-api-key": key} if key else {},
        params={
            "query": query, "limit": limit,
            "fields": "paperId,title,url,abstract,year,externalIds,openAccessPdf,venue,citationCount",
        },
    )
    result = []
    for item in response.json().get("data", []):
        identifiers = item.get("externalIds") or {}
        pdf = item.get("openAccessPdf") or {}
        citation_count = item.get("citationCount")
        result.append(_record(
            item.get("title"), doi=identifiers.get("DOI"), external_id=item.get("paperId"),
            year=item.get("year"), url=item.get("url"), abstract=item.get("abstract"),
            pdf_url=arxiv_url(identifiers.get("ArXiv")) or pdf.get("url"),
            pmc_id=identifiers.get("PubMedCentral"), license=pdf.get("license"),
            venue=clean_text(item.get("venue")) or None,
            citation_count=citation_count if type(citation_count) is int and citation_count >= 0 else None,
        ))
    return result


async def _arxiv(client: httpx.AsyncClient, query: str, limit: int) -> list[dict]:
    terms = list(dict.fromkeys(
        term for term in re.findall(r"[\w-]+", query.casefold())
        if term not in STOP_WORDS
    ))[:8]
    if not terms:
        return []
    async with arxiv_connection:
        await arxiv_pacer.wait()
        response = await _get(
            client, "https://export.arxiv.org/api/query",
            params={
                "search_query": " AND ".join(f'all:"{term}"' for term in terms),
                "start": 0, "max_results": limit, "sortBy": "relevance",
            },
        )
    atom = ElementTree.fromstring(response.content)
    result = []
    for item in atom.findall(f"{ATOM}entry"):
        url = (item.findtext(f"{ATOM}id") or "").replace("http://", "https://", 1)
        argument = url.partition("/abs/")[2]
        if not arxiv_url(argument, "abs"):
            continue
        published = item.findtext(f"{ATOM}published") or ""
        doi = item.findtext(f"{ARXIV}doi") or "10.48550/arxiv." + re.sub(r"v[1-9]\d*$", "", argument)
        result.append(_record(
            item.findtext(f"{ATOM}title"), external_id=argument, year=published[:4],
            doi=doi,
            url=url, pdf_url=arxiv_url(argument), abstract=item.findtext(f"{ATOM}summary"),
        ))
    return result


Adapter = Callable[[httpx.AsyncClient, str, int], Awaitable[list[dict]]]
async def _openaire(client: httpx.AsyncClient, query: str, limit: int) -> list[dict]:
    response = await _get(client, OPENAIRE_PRODUCTS, params={"search": query, "type": "publication", "pageSize": limit})
    return [_record(**fields) for fields in openaire_records(response.json(), limit)]


async def _openaire_doi(client: httpx.AsyncClient, doi: str, _limit: int) -> list[dict]:
    response = await _get(client, OPENAIRE_PRODUCTS, params={"pid": doi, "type": "publication", "pageSize": 3})
    return [_record(**fields) for fields in openaire_records(response.json(), 1, doi=doi)]


async def _europe_pmc(client: httpx.AsyncClient, query: str, limit: int) -> list[dict]:
    response = await _get(client, EUROPE_PMC_SEARCH, params={
        "query": query, "resultType": "core", "format": "json", "pageSize": limit,
    })
    return [_record(**fields) for fields in europe_pmc_records(response.json(), limit)]


async def _datacite(client: httpx.AsyncClient, query: str, limit: int) -> list[dict]:
    keywords = " ".join(re.findall(r"\w+", query.casefold()))
    if not keywords:
        return []
    response = await _get(client, DATACITE_DOIS, params={
        "query": f"titles.title:({keywords}) OR descriptions.description:({keywords})",
        "resource-type-id": DATACITE_TEXT_TYPES, "page[size]": limit,
    })
    return [_record(**fields) for fields in datacite_records(response.json(), limit)]


async def _datacite_doi(client: httpx.AsyncClient, doi: str, _limit: int) -> list[dict]:
    response = await client.get(f"{DATACITE_DOIS}/{quote(doi, safe='/')}")
    if response.status_code == 404:
        return []
    response.raise_for_status()
    return [_record(**fields) for fields in datacite_doi_records(response.json(), doi)]


ADAPTERS: tuple[tuple[str, Adapter], ...] = (
    ("OpenAlex", _openalex),
    ("NIH/PMC", _pmc),
    ("CORE", _core),
    ("Semantic Scholar", _semantic_scholar),
    ("arXiv", _arxiv),
    ("OpenAIRE", _openaire),
    ("Europe PMC", _europe_pmc),
    ("DataCite", _datacite),
)


def failure_state(error: BaseException) -> tuple[str, str]:
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        return {
            401: ("auth_required", "HTTP 401 from provider"),
            403: ("unavailable", "HTTP 403 from provider"),
            429: ("rate_limited", "HTTP 429 from provider"),
        }.get(status, ("unavailable", f"HTTP {status} from provider"))
    if isinstance(error, (httpx.TimeoutException, TimeoutError)):
        return "unavailable", "Provider request timed out"
    if isinstance(error, httpx.RequestError):
        return "unavailable", "Could not reach provider"
    return "unavailable", "Provider returned an unrecognized response"


async def _search_provider(
    client: httpx.AsyncClient, source: str, adapter: Adapter, queries: list[str], limit: int,
    *, report_skipped: bool = True,
) -> tuple[list[dict], dict]:
    matches, errors, outcomes = [], [], []
    gate = _PROVIDER_GATES.get(source)
    clock = asyncio.get_running_loop().time
    duration = CORE_SEARCH_SECONDS if source == "CORE" else ADDITIONAL_INDEX_SECONDS.get(source)
    attempt_limit = CORE_REQUEST_SECONDS if source == "CORE" else duration or 14
    deadline = clock() + duration if duration is not None else None
    for index, query in enumerate(queries):
        try:
            budget = attempt_limit if deadline is None else min(attempt_limit, deadline - clock())
            if budget <= 0:
                raise _ProviderDeferred("Provider search time budget exhausted")
            with gate.attempt() if gate else nullcontext():
                async with asyncio.timeout(budget):
                    batch = await adapter(client, query, limit)
        except _ProviderDeferred as error:
            state, detail = "deferred", str(error)
        except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError,
                SyntaxError, DefusedXmlException) as error:
            state, detail = failure_state(error)
        else:
            records = [paper for paper in batch if normalize_title(paper["title"])]
            matches.extend({
                **paper, "source": source, "matched_query": query, "rank": rank,
            } for rank, paper in enumerate(records, 1))
            outcomes.append({"query": query, "state": "ok" if records else "no_results", "count": len(records)})
            continue
        errors.append((state, detail))
        outcome = {"query": query, "state": state, "count": 0}
        if report_skipped:
            outcome["detail"] = detail
        outcomes.append(outcome)
        if state in {"rate_limited", "deferred"}:
            if report_skipped:
                remaining = queries[index + 1:]
                reason = "Remaining queries skipped after HTTP 429" if state == "rate_limited" else detail
                outcomes.extend({"query": pending, "state": "deferred", "count": 0, "detail": reason}
                                for pending in remaining)
                errors.extend([("deferred", reason)] * len(remaining))
            break
    if errors and len(errors) == len(outcomes):
        state = next((failure for failure, _ in errors if failure != "deferred"), "deferred")
    elif errors:
        state = "partial"
    else:
        state = "ok" if matches else "no_results"
    detail = f"{len(outcomes) - len(errors)}/{len(outcomes)} queries completed, {len(matches)} records"
    if errors:
        detail += ". " + ". ".join(dict.fromkeys(reason for _, reason in errors))
    return matches, {"source": source, "state": state, "detail": detail, "queries": outcomes}


async def _crossref_fallback(client: httpx.AsyncClient, missing: list[str]) -> tuple[list[dict], dict | None]:
    # Keep the public pool to one in-flight lookup without queueing concurrent analyses.
    if not missing or not crossref_connection.acquire(blocking=False):
        return [], None
    try:
        if time.monotonic() < _crossref_retry_at:
            return [], None
        return await _search_provider(
            client, "Crossref", _crossref_doi, missing[:CROSSREF_LOOKUP_LIMIT], 1, report_skipped=False,
        )
    finally:
        crossref_connection.release()


def deduplicate(records: list[dict], limit: int, *, requested_dois: tuple[str, ...] = ()) -> list[dict]:
    requested_order = {doi: index for index, doi in enumerate(requested_dois)}
    title_dois = defaultdict(set)
    groups = defaultdict(list)
    for record in records:
        if record["doi"]:
            title_dois[normalize_title(record["title"])].add(record["doi"])
    for record in records:
        title = normalize_title(record["title"])
        doi = record["doi"]
        aliases = title_dois[title]
        published = {candidate for candidate in aliases if not candidate.startswith("10.48550/arxiv.")}
        if doi and doi.startswith("10.48550/arxiv.") and len(published) == 1 and doi not in requested_order:
            doi = next(iter(published))
        if not doi and (len(aliases) == 1 or len(published) == 1):
            doi = next(iter(published or aliases))
        # Keep distinct DOI records separate even if they share a common title.
        identity = f"doi:{doi}" if doi else f"title:{title}"
        groups[identity].append(record)

    result = []
    for identity, group in groups.items():
        doi = identity[4:] if identity.startswith("doi:") else None
        materials = [item for item in group if item["doi"] == doi] if doi in requested_order else group
        source_records = {}
        for item in group:
            key = item["source"], item.get("external_id"), item.get("url")
            provenance = source_records.setdefault(key, {
                "source": item["source"], "external_id": item.get("external_id"),
                "url": item.get("url"), "pdf_url": item.get("pdf_url"),
                "license": item.get("license"),
                "institutions": [], "venue": None, "citation_count": None,
            })
            if institutions := item.get("institutions"):
                provenance["institutions"] = list(dict.fromkeys(provenance["institutions"] + institutions))
            if repositories := item.get("repositories"):
                distinct = {entry["id"]: entry for entry in provenance.get("repositories", [])}
                for entry in repositories:
                    distinct.setdefault(entry["id"], entry)
                provenance["repositories"] = list(distinct.values())[:16]
            if provenance["venue"] is None:
                provenance["venue"] = item.get("venue")
            if provenance["citation_count"] is None:
                provenance["citation_count"] = item.get("citation_count")
        pdf_urls = list(dict.fromkeys(item["pdf_url"] for item in materials if item.get("pdf_url")))
        pmc_records = [item for item in materials if item.get("pmc_id")]
        pmc = next((item for item in pmc_records if item.get("pmc_open_access")), None)
        pmc = pmc or next(iter(pmc_records), {})
        rank_by_query = {}
        for item in group:
            key = item["source"], item["matched_query"]
            rank_by_query[key] = min(item["rank"], rank_by_query.get(key, item["rank"]))
        score = sum(1 / (15 + rank) for rank in rank_by_query.values())
        year = next((int(str(item["year"])) for item in materials if re.fullmatch(
            r"\d{4}", str(item.get("year") or "")
        )), None)
        # A title alias can add discovery provenance, but it cannot promote another work's text.
        core_text = next((
            item["core_text"] for item in materials if item.get("core_text")
            and (item["doi"] == doi if doi else item["url"] == group[0]["url"])
        ), None)
        repository_pdf = next((
            item["repository_pdf"] for item in materials
            if item.get("repository_pdf") and item["doi"] == doi and doi in requested_order
        ), None)
        result.append((score, {
            "paper_id": f"paper-{hashlib.sha256(identity.encode()).hexdigest()[:20]}",
            "title": materials[0]["title"], "doi": doi,
            "related_dois": list(dict.fromkeys(item["doi"] for item in group if item["doi"])),
            "url": next((item["url"] for item in materials if item.get("url")), None),
            "pdf_url": pdf_urls[0] if pdf_urls else None, "pdf_urls": pdf_urls,
            "pmc_id": pmc.get("pmc_id"), "pmc_open_access": bool(pmc.get("pmc_open_access")),
            "abstract": max((item.get("abstract") or "" for item in materials), key=len),
            "core_text": core_text,
            "year": year,
            "sources": list(dict.fromkeys(item["source"] for item in group)),
            "source_provenance": list(source_records.values()),
            "matched_queries": list(dict.fromkeys(item["matched_query"] for item in group)),
            "license": next((item["license"] for item in materials if item.get("license")), None),
            **({"repository_pdf": repository_pdf} if repository_pdf else {}),
        }))
    result.sort(key=lambda ranked: (
        requested_order.get(ranked[1]["doi"], len(requested_order)), -ranked[0], ranked[1]["paper_id"],
    ))
    ranked = [paper for _, paper in result]
    selected = ranked[:limit]
    if not requested_order and len(selected) >= 4 and len(ranked) > limit:
        if not any(_added_index_candidate(paper) for paper in selected):
            independent = next((paper for paper in ranked[limit:] if _added_index_candidate(paper)), None)
            if independent is not None:
                selected[-1] = independent
    return selected


def _added_index_candidate(paper: dict) -> bool:
    if not (paper["doi"] and set(paper["sources"]).issubset(ADDITIONAL_INDEX_SECONDS)
            and (paper["abstract"] or paper["pdf_url"] or paper["pmc_id"])):
        return False
    title_words = set(re.findall(r"\w+", paper["title"].casefold()))
    for query in paper["matched_queries"]:
        terms = {term for term in re.findall(r"\w+", query.casefold()) if len(term) >= 3 and term not in STOP_WORDS}
        if len(terms & title_words) >= max(2, (len(terms) + 1) // 2):
            return True
    return False


async def search_papers(
    queries: list[str], limit: int = 10, *, requested_dois: tuple[str, ...] = (),
) -> tuple[list[dict], list[dict]]:
    keywords = list(dict.fromkeys(" ".join(query.split())[:320] for query in queries if query.strip()))[:2]
    if not keywords and not requested_dois:
        return [], [{"source": source, "state": "no_results", "detail": "No query supplied"}
                    for source, _ in ADAPTERS]
    limit = min(max(limit, 1), 20)
    per_query = min(8, limit)
    requested_dois = requested_dois[:limit]
    async with httpx.AsyncClient(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
        gate = asyncio.Semaphore(4)

        async def exact_work(doi: str):
            async with gate:
                return await _search_provider(client, "OpenAlex", _openalex_doi, [doi], 1)

        responses = await asyncio.gather(
            *(_search_provider(client, source, adapter, keywords[:1] if source in ADDITIONAL_INDEX_SECONDS else keywords, per_query)
              for source, adapter in ADAPTERS),
            *(exact_work(doi) for doi in requested_dois),
        )
        ordinary, exact = responses[:len(ADAPTERS)], responses[len(ADAPTERS):]
        records = [item for matches, _ in [*exact, *ordinary] for item in matches]
        found_dois = {item["doi"] for item in records}
        missing = [doi for doi in dict.fromkeys(requested_dois) if doi not in found_dois]
        fallback, fallback_report = await _crossref_fallback(client, missing)
        found_dois.update(item["doi"] for item in fallback)
        additional = []
        enabled = {source for source, _ in ADAPTERS}
        # Prefer the DOI registries. OpenAIRE can resolve a final gap in their records.
        for source, adapter, maximum in (("DataCite", _datacite_doi, 2), ("OpenAIRE", _openaire_doi, 1)):
            unresolved = [doi for doi in missing if doi not in found_dois][:maximum]
            if source in enabled and unresolved:
                new, status = await _search_provider(client, source, adapter, unresolved, 1)
                additional.append(status)
                fallback.extend(new)
                found_dois.update(item["doi"] for item in new)
    reports = [status for _, status in ordinary]
    if exact:
        report = next(status for status in reports if status["source"] == "OpenAlex")
        outcomes = [*report["queries"], *(status["queries"][0] for _, status in exact)]
        failures = [item["state"] for item in outcomes if item["state"] not in ("ok", "no_results")]
        if failures:
            report["state"] = failures[0] if len(failures) == len(outcomes) else "partial"
        else:
            report["state"] = "ok" if any(item["count"] for item in outcomes) else "no_results"
        report["queries"] = outcomes
        matched = sum(len(matches) for matches, _ in exact)
        report["detail"] += f". Exact DOI lookup matched {matched}/{len(exact)}."
    if fallback_report is not None:
        reports.append(fallback_report)
    for status in additional:
        report = next(item for item in reports if item["source"] == status["source"])
        outcomes = [*report["queries"], *status["queries"]]
        failures = [query["state"] for query in outcomes if query["state"] not in ("ok", "no_results")]
        if not failures:
            report["state"] = "ok" if any(query["count"] for query in outcomes) else "no_results"
        elif len(failures) < len(outcomes):
            report["state"] = "partial"
        else:
            report["state"] = next((state for state in failures if state != "deferred"), "deferred")
        report["queries"] = outcomes
        report["detail"] = (f"{report['detail']}. Exact DOI lookup: {status['detail']}."
                            if len(outcomes) > len(status["queries"]) else status["detail"])
    return deduplicate([*records, *fallback], limit, requested_dois=requested_dois), reports
