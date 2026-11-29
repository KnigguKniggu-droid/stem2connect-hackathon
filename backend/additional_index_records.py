"""Translate Europe PMC and DataCite JSON into discovery record fields."""

import re
from urllib.parse import quote, unquote, urlsplit


_DOI = re.compile(r"10\.\d{4,9}/[!-~]{1,1010}", re.ASCII)
_EUROPE_SOURCE = re.compile(r"[A-Z][A-Z0-9]{1,7}")
_EUROPE_ARTICLE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,119}")
_PMCID = re.compile(r"PMC[1-9]\d{0,10}", re.ASCII | re.I)
_REPOSITORY_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_PUBLICATION_TYPES = {"journalarticle", "conferencepaper", "conferenceproceeding", "preprint", "dissertation", "report"}
_LEGACY_TEXT_TYPES = _PUBLICATION_TYPES | {
    "article", "articlejournal", "researcharticle", "conferenceproceedings", "inproceedings",
    "thesis", "doctoralthesis", "doctoraldissertation", "mastersthesis", "technicalreport", "researchreport", "workingpaper",
}


def _object(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _entries(value: object, maximum: int = 100) -> list:
    return value[:maximum] if isinstance(value, list) else []


def _text(value: object, maximum: int) -> str:
    return value.strip()[:maximum] if isinstance(value, str) else ""


def _year(value: object) -> int | None:
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}", value):
        value = int(value)
    return value if type(value) is int and 1000 <= value <= 9999 else None


def _doi(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 1050:
        return None
    identifier = unquote(value.strip()).lower()
    identifier = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", identifier)
    return identifier if _DOI.fullmatch(identifier) else None


def _https(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 2048 or "\\" in value or any(ord(char) < 33 for char in value):
        return None
    try:
        parts = urlsplit(value)
        if parts.scheme == "https" and parts.hostname and "@" not in parts.netloc and parts.port in (None, 443):
            return value
    except ValueError:
        pass
    return None


def _result_limit(limit: int) -> int:
    return min(20, max(0, limit)) if type(limit) is int else 0


def _europe_pdf(item: dict) -> str | None:
    if item.get("isOpenAccess") != "Y":
        return None
    urls = _object(item.get("fullTextUrlList")).get("fullTextUrl")
    for raw in _entries(urls, 24):
        link = _object(raw)
        if link.get("availabilityCode") == "OA" and _text(link.get("documentStyle"), 12).lower() == "pdf":
            if url := _https(link.get("url")):
                return url
    return None


def europe_pmc_records(payload: object, limit: int) -> list[dict]:
    results = _object(_object(payload).get("resultList")).get("result")
    if not isinstance(results, list):
        raise ValueError("Europe PMC returned an unrecognized result list")
    limit = _result_limit(limit)
    rows = []
    for raw in _entries(results):
        if len(rows) >= limit:
            break
        item = _object(raw)
        title = _text(item.get("title"), 500)
        source, article_id = item.get("source"), item.get("id")
        if (
            not title or not isinstance(source, str) or not _EUROPE_SOURCE.fullmatch(source)
            or not isinstance(article_id, str) or not _EUROPE_ARTICLE_ID.fullmatch(article_id)
        ):
            continue
        pmcid = item.get("pmcid")
        journal = _object(_object(item.get("journalInfo")).get("journal"))
        rows.append({
            "title": title, "doi": _doi(item.get("doi")), "external_id": f"{source}:{article_id}",
            "url": f"https://europepmc.org/article/{source}/{quote(article_id, safe='')}",
            "pmc_id": pmcid.upper() if isinstance(pmcid, str) and _PMCID.fullmatch(pmcid) else None,
            "pdf_url": _europe_pdf(item), "abstract": _text(item.get("abstractText"), 24000),
            "year": _year(item.get("pubYear")), "venue": _text(journal.get("title"), 250) or None,
        })
    return rows


def _publication(types: object) -> bool:
    types = _object(types)
    general = _text(types.get("resourceTypeGeneral"), 50).lower()
    if general in _PUBLICATION_TYPES:
        return True
    specific = re.sub(r"[^a-z]", "", _text(types.get("resourceType"), 80).lower())
    return general == "text" and specific in _LEGACY_TEXT_TYPES


def _repository_names(payload: object) -> dict[str, str]:
    names = {}
    for raw in _entries(_object(payload).get("included")):
        item = _object(raw)
        identifier = item.get("id")
        name = _text(_object(item.get("attributes")).get("name"), 250)
        if item.get("type") == "clients" and isinstance(identifier, str) and _REPOSITORY_ID.fullmatch(identifier) and name:
            names.setdefault(identifier, name)
    return names


def _datacite_record(raw: object, repositories: dict[str, str], *, publications_only: bool) -> dict | None:
    item = _object(raw)
    attrs = _object(item.get("attributes"))
    identifier = _doi(item.get("id"))
    if item.get("type") != "dois" or identifier is None or _doi(attrs.get("doi")) != identifier:
        return None
    publication = _publication(attrs.get("types"))
    if publications_only and not publication:
        return None
    titles = (_text(_object(entry).get("title"), 500) for entry in _entries(attrs.get("titles"), 20))
    title = next((candidate for candidate in titles if candidate), "")
    if not title:
        return None
    abstracts = (
        _text(_object(entry).get("description"), 24000) for entry in _entries(attrs.get("descriptions"), 30)
        if _object(entry).get("descriptionType") == "Abstract"
    )
    client = _object(_object(_object(item.get("relationships")).get("client")).get("data"))
    repo = client.get("id")
    origin = (
        [{"id": repo, "name": repositories.get(repo, repo)}]
        if client.get("type") == "clients" and isinstance(repo, str) and _REPOSITORY_ID.fullmatch(repo) else []
    )
    return {
        "title": title, "doi": identifier, "external_id": identifier,
        "url": _https(attrs.get("url")) or f"https://doi.org/{quote(identifier, safe='/')}",
        "pdf_url": None, "abstract": next((abstract for abstract in abstracts if abstract), "") if publication else "",
        "year": _year(attrs.get("publicationYear")), "repositories": origin,
        "venue": _text(_object(attrs.get("container")).get("title"), 250) or None,
    }


def datacite_records(payload: object, limit: int) -> list[dict]:
    results = _object(payload).get("data")
    if not isinstance(results, list):
        raise ValueError("DataCite returned an unrecognized result list")
    limit = _result_limit(limit)
    repositories = _repository_names(payload)
    rows = []
    for item in _entries(results):
        if len(rows) >= limit:
            break
        if record := _datacite_record(item, repositories, publications_only=True):
            rows.append(record)
    return rows


def datacite_doi_records(payload: object, doi: str) -> list[dict]:
    record = _datacite_record(_object(payload).get("data"), _repository_names(payload), publications_only=False)
    if record is None or record["doi"] != _doi(doi):
        raise ValueError("DataCite returned a different or malformed DOI record")
    return [record]
