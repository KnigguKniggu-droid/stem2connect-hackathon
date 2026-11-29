"""Convert OpenAIRE Graph v3 publication metadata into source records."""

from collections.abc import Callable
from datetime import date
from ipaddress import ip_address
import re
from urllib.parse import quote, unquote, urlsplit


_GRAPH_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}")
_MAX_PRODUCTS = 64
_MAX_INSTANCES = 40
_MAX_REPOSITORIES = 24
_MAX_PIDS = 64
_FILE_SUFFIXES = (".pdf", ".xml", ".zip", ".gz", ".tar", ".doc", ".docx")


def _items(value: object, limit: int) -> list:
    return value[:limit] if isinstance(value, list) else []


def _graph_id(value: object) -> str | None:
    return value if isinstance(value, str) and _GRAPH_ID.fullmatch(value) else None


def _metadata_text(value: object, limit: int, clean_text: Callable[[object], str]) -> str:
    return clean_text(value[:limit * 2])[:limit] if isinstance(value, str) else ""


def _pids(pids: object, scheme: str, normalize: Callable[[object], str | None]) -> set[str]:
    return {
        identifier
        for item in _items(pids, _MAX_PIDS)
        if (isinstance(item, dict) and isinstance(item.get("scheme"), str)
            and item["scheme"].casefold() == scheme and (identifier := normalize(item.get("value"))))
    }


def _year(value: object) -> int | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value).year
    except ValueError:
        return int(value) if re.fullmatch(r"[1-9][0-9]{3}", value) else None


def _repositories(product: dict, instances: list[dict], clean_text: Callable[[object], str]) -> list[dict]:
    candidates = _items(product.get("collectedFrom"), 64)
    candidates.extend(instance.get(field) for instance in instances for field in ("collectedFrom", "hostedBy"))
    sources = {}
    for candidate in candidates:
        if not isinstance(candidate, dict) or not (identifier := _graph_id(candidate.get("key"))):
            continue
        name = _metadata_text(candidate.get("value"), 160, clean_text)
        if name and name.casefold() != "unknown repository":
            sources.setdefault(identifier, {"id": identifier, "name": name})
        if len(sources) >= _MAX_REPOSITORIES:
            break
    return list(sources.values())


def _landing(instances: list[dict], link: Callable[[object], str | None]) -> str | None:
    for instance in instances:
        for candidate in _items(instance.get("urls"), 16):
            if not (target := link(candidate)):
                continue
            parts = urlsplit(target)
            host = (parts.hostname or "").rstrip(".").lower()
            path = unquote(parts.path).rstrip("/").lower()
            if ("." not in host or host in {"doi.org", "dx.doi.org"}
                    or host.endswith((".local", ".localhost", ".internal", ".invalid", ".test"))
                    or path.endswith((*_FILE_SUFFIXES, "/pdf", "/pdf-vor", "/download"))):
                continue
            try:
                ip_address(host)
            except ValueError:
                return target
    return None


def openaire_records(payload: object, limit: int, *, doi: str | None = None) -> list[dict]:
    """Return publication metadata and reject ambiguous product-level identities."""
    # The fetcher imports this adapter. Reuse its validators after it finishes loading.
    from .fetcher import clean_text, link, normalize_doi, normalize_pmc

    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise ValueError("OpenAIRE returned an unrecognized v3 search response")
    if type(limit) is not int or limit < 1:
        return []
    requested = normalize_doi(doi)
    if doi is not None and not requested:
        return []

    records = []
    for product in payload["results"][:_MAX_PRODUCTS]:
        if not isinstance(product, dict) or product.get("type") != "publication":
            continue
        pids = product.get("pids")
        if isinstance(pids, list) and len(pids) > _MAX_PIDS:
            continue
        title = _metadata_text(product.get("mainTitle"), 500, clean_text)
        identities = _pids(pids, "doi", normalize_doi)
        if not title or len(identities) > 1 or (requested and identities != {requested}):
            continue
        canonical = next(iter(identities), None)
        instances = [
            item for item in _items(product.get("instances"), _MAX_INSTANCES)
            if isinstance(item, dict) and not (_pids(item.get("pids"), "doi", normalize_doi) - identities)
        ]
        url = f"https://doi.org/{quote(canonical, safe='/')}" if canonical else _landing(instances, link)
        if not url:
            continue
        pmc = _pids(pids, "pmc", normalize_pmc) if canonical else set()
        descriptions = (_metadata_text(item, 3000, clean_text) for item in _items(product.get("descriptions"), 20))
        container = product.get("container")
        records.append({
            "title": title, "doi": canonical, "external_id": _graph_id(product.get("id")), "url": url,
            "abstract": next((description for description in descriptions if description), ""),
            "year": _year(product.get("publicationDate")), "pmc_id": next(iter(pmc)) if len(pmc) == 1 else None,
            "venue": _metadata_text(container.get("name"), 160, clean_text) if isinstance(container, dict) else "",
            "repositories": _repositories(product, instances, clean_text),
        })
        if len(records) == limit:
            break
    return records
