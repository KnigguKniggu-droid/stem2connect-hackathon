"""Search the four dataset catalogs linked from the hackathon Resources page."""

from __future__ import annotations

import asyncio
import os
import re
from collections.abc import Awaitable, Callable
from urllib.parse import quote, urlencode

import httpx

from .fetcher import STOP_WORDS, USER_AGENT, clean_text, failure_state, link

DATA_GOV_API = "https://api.gsa.gov/technology/datagov/v4/search"
DATA_GOV_PUBLIC_SEARCH = "https://catalog.data.gov/search"
GHO_API = "https://ghoapi.azureedge.net/api"
NASA_SEARCH = "https://cmr.earthdata.nasa.gov/search/collections"
NASA_ALTERNATE_DELAY = 1.0
RESOURCES = "https://stem2connect-online-hackathon.devpost.com/resources"
LIMIT = 5
PROVIDER_ERRORS = (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError)
WHO_WORD = re.compile(r"[a-z0-9]{3,}")
CATALOGS = (
    ("Kaggle", "Kaggle Datasets", "https://www.kaggle.com/datasets",
     "Public user-published datasets. Check the license and contents of each dataset.",
     "https://www.kaggle.com/docs/api"),
    ("Data.gov", "Data.gov Catalog", "https://catalog.data.gov/dataset/",
     "Public catalog metadata from participating US government bodies.",
     "https://resources.data.gov/catalog-api/"),
    ("WHO GHO", "WHO Global Health Observatory", "https://www.who.int/data/gho",
     "Public aggregated population indicators and country-level time series.",
     "https://www.who.int/data/gho/info/gho-odata-api"),
    ("NASA Earthdata", "NASA Earthdata Search", "https://search.earthdata.nasa.gov/search",
     "Earth observations and geoscience collection metadata. Files may require Earthdata Login.",
     "https://cmr.earthdata.nasa.gov/search/site/docs/search/api.html"),
)


def _dataset(provider: str, title: object, url: object, description: object, kind: str) -> dict | None:
    name, target = clean_text(title), link(url)
    if not name or not target:
        return None
    return {
        "provider": provider, "title": name, "url": target,
        "description": clean_text(description)[:420], "kind": kind,
    }


def dataset_catalog() -> dict:
    return {
        "datasets": [_dataset(provider, title, url, description, "catalog") for
                     provider, title, url, description, _ in CATALOGS],
        "sources": [{
            "source": provider, "state": "catalog",
            "detail": "Official catalog link. A live query has not been run.",
        } for provider, *_ in CATALOGS],
        "readme_links": [
            {"title": "STEM2Connect Devpost Resources", "url": RESOURCES},
            *({"title": f"{provider} API documentation", "url": docs}
              for provider, _, _, _, docs in CATALOGS),
        ],
    }


async def _json(client: httpx.AsyncClient, url: str, **kwargs) -> dict | list:
    response = await client.get(url, **kwargs)
    response.raise_for_status()
    return response.json()


async def _kaggle(client: httpx.AsyncClient, query: str) -> list[dict | None]:
    rows = await _json(client, "https://www.kaggle.com/api/v1/datasets/list", params={
        "search": query, "page": 1,
    })
    if not isinstance(rows, list):
        raise ValueError("Kaggle did not return a dataset list")
    return [
        _dataset(
            "Kaggle", row.get("title") or row.get("titleNullable"),
            row.get("url") or row.get("urlNullable"),
            row.get("subtitle") or row.get("subtitleNullable"), "result",
        )
        for row in rows[:LIMIT]
    ]


async def _data_gov(client: httpx.AsyncClient, query: str) -> list[dict | None]:
    key = (os.getenv("DATA_GOV_API_KEY") or "").strip()
    url = DATA_GOV_API if key else DATA_GOV_PUBLIC_SEARCH
    headers = {"X-Api-Key": key} if key else {"Accept": "application/json"}
    rows = (await _json(
        client, url, headers=headers, params={"q": query, "per_page": LIMIT, "access_level": "public"},
    ))["results"]
    return [
        _dataset(
            "Data.gov", row.get("title"),
            "https://catalog.data.gov/dataset/" + quote(row["slug"], safe=""),
            row.get("description") or (row.get("dcat") or {}).get("description"), "result",
        )
        for row in rows
        if row.get("access_level") == "public" and isinstance(row.get("slug"), str)
    ]


def _who_filters(terms: list[str]) -> list[str]:
    conditions = [f"contains(tolower(IndicatorName),'{term}')" for term in terms]
    if len(conditions) == 1:
        return conditions

    def pairs(group: list[str]) -> list[str]:
        return [
            f"({condition} and ({' or '.join(group[index + 1:])}))"
            for index, condition in enumerate(group[:-1])
        ]

    if len(conditions) <= 4:
        return [" or ".join(pairs(conditions))]
    # WHO limits an OData filter to 100 nodes. Split cross-group and within-group pairs.
    midpoint = len(conditions) // 2
    left, right = conditions[:midpoint], conditions[midpoint:]
    return [
        f"({' or '.join(left)}) and ({' or '.join(right)})",
        " or ".join(pairs(left) + pairs(right)),
    ]


async def _who(client: httpx.AsyncClient, query: str) -> list[dict | None]:
    terms = list(dict.fromkeys(
        token for token in WHO_WORD.findall(query.casefold()) if token not in STOP_WORDS
    ))[:6]
    if not terms:
        return []
    batches = await asyncio.gather(*(
        _json(client, f"{GHO_API}/Indicator", params={
            "$filter": f"Language eq 'EN' and ({expression})", "$top": LIMIT * 4,
        })
        for expression in _who_filters(terms)
    ))
    rows = []
    for batch in batches:
        indicators = batch["value"]
        if not isinstance(indicators, list) or any(not isinstance(row, dict) for row in indicators):
            raise ValueError("WHO did not return an indicator list")
        rows.extend(indicators)
    minimum_matches = min(2, len(terms))
    query_words = set(terms)
    matches = {}
    for row in rows:
        name, code = clean_text(row.get("IndicatorName")), row.get("IndicatorCode")
        matched = len(query_words.intersection(WHO_WORD.findall(name.casefold())))
        if matched < minimum_matches or not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_]+", code):
            continue
        entry = _dataset(
            "WHO GHO", name, f"{GHO_API}/{quote(code, safe='')}",
            "Public Global Health Observatory population indicator.", "result",
        )
        if entry:
            matches[code] = (matched, entry)
    ranked = sorted(matches.values(), key=lambda match: match[0], reverse=True)
    return [entry for _, entry in ranked[:LIMIT]]


async def _nasa_collections(client: httpx.AsyncClient, query: str, *, compact: bool) -> list[dict | None]:
    extension = "json" if compact else "umm_json"
    payload = await _json(
        client, f"{NASA_SEARCH}.{extension}", params={"keyword": query, "page_size": LIMIT},
        headers={"Client-Id": "veritaslab"},
    )
    rows = payload["feed"]["entry"] if compact else payload["items"]
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("Earthdata did not return a collection list")
    results = []
    for row in rows[:LIMIT]:
        if compact:
            concept_id = row.get("id")
            title = row.get("title") or row.get("dataset_id")
            description = row.get("summary")
        else:
            collection, metadata = row.get("umm"), row.get("meta")
            if not isinstance(collection, dict) or not isinstance(metadata, dict):
                continue
            concept_id = metadata.get("concept-id")
            title = collection.get("EntryTitle")
            description = collection.get("Abstract")
        if not isinstance(concept_id, str) or not concept_id:
            continue
        results.append(_dataset(
            "NASA Earthdata", title,
            "https://search.earthdata.nasa.gov/search/granules?" + urlencode({"p": concept_id}),
            description, "result",
        ))
    if rows and not any(results):
        raise ValueError("Earthdata collections have no usable identifiers or titles")
    return results


def _nasa_request_rejected(error: Exception) -> bool:
    return isinstance(error, httpx.HTTPStatusError) and 400 <= error.response.status_code < 500


async def _nasa(client: httpx.AsyncClient, query: str) -> list[dict | None]:
    primary = asyncio.create_task(_nasa_collections(client, query, compact=False))
    attempts = [primary]
    try:
        try:
            return await asyncio.wait_for(asyncio.shield(primary), NASA_ALTERNATE_DELAY)
        except PROVIDER_ERRORS as error:
            if _nasa_request_rejected(error):
                raise

        # Both formats are official collection searches. Keep the first
        # request active while the compact response has a chance to arrive.
        attempts.append(asyncio.create_task(_nasa_collections(client, query, compact=True)))
        failures = []
        for finished in asyncio.as_completed(attempts):
            try:
                return await finished
            except PROVIDER_ERRORS as error:
                if _nasa_request_rejected(error):
                    raise
                failures.append(error)
        raise failures[0]
    finally:
        for attempt in attempts:
            attempt.cancel()
        await asyncio.gather(*attempts, return_exceptions=True)


DatasetSearch = Callable[[httpx.AsyncClient, str], Awaitable[list[dict | None]]]
ADAPTERS: tuple[DatasetSearch, ...] = (_kaggle, _data_gov, _who, _nasa)


async def _search(
    client: httpx.AsyncClient, query: str, provider: str, search: DatasetSearch, catalog: dict,
) -> tuple[list[dict], dict]:
    try:
        async with asyncio.timeout(9):
            rows = [item for item in await search(client, query) if item]
    except PROVIDER_ERRORS as error:
        state, detail = failure_state(error)
        return [catalog], {
            "source": provider, "state": state, "detail": detail + ". Official catalog link shown.",
        }
    if not rows:
        return [catalog], {
            "source": provider, "state": "no_results",
            "detail": "No matching public catalog records returned. Official catalog link shown.",
        }
    distinct = list({row["url"]: row for row in rows}.values())
    return distinct, {"source": provider, "state": "ok", "detail": f"{len(distinct)} catalog results"}


async def search_datasets(query: str) -> dict:
    result = dataset_catalog()
    query = " ".join(query.split())[:180]
    if not query:
        return result
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(7, connect=4), headers={"User-Agent": USER_AGENT},
    ) as client:
        batches = await asyncio.gather(*(
            _search(client, query, row["provider"], adapter, row)
            for adapter, row in zip(ADAPTERS, result["datasets"], strict=True)
        ))
    return {
        "datasets": [item for rows, _ in batches for item in rows],
        "sources": [status for _, status in batches],
        "readme_links": result["readme_links"],
    }
