"""Assemble and validate the live excerpt-selection contract for model training."""

from __future__ import annotations

import re

from ..pipeline import (
    FINDING_KINDS,
    STANCES,
    UNKNOWN_SETUP,
    _candidate_excerpts,
    _scored_pages,
    extraction_request,
    normalize,
)
from ..schemas import PaperSetup

def live_prompt(title: str, hypothesis: str, pages: list[dict]) -> dict:
    source = _scored_pages({"pages": pages}, hypothesis)
    return extraction_request(title, hypothesis, source, _candidate_excerpts(source, hypothesis))


def find_reference_id(quote: str, locator: str, prompt: dict) -> int:
    for excerpt in prompt["excerpts"]:
        if excerpt["locator"] == locator and normalize(quote) in excerpt["quote"]:
            return excerpt["excerpt_id"]
    raise ValueError("Live candidate ranking omitted the reference quote at the claimed locator")


def validate_passages(answer: object, prompt: dict) -> list[dict]:
    if not isinstance(answer, dict) or set(answer) != {"setup", "passages"}:
        raise ValueError("Expected setup and passages")
    if not isinstance(answer["setup"], dict) or set(answer["setup"]) - PaperSetup.model_fields.keys():
        raise ValueError("Setup must use the known setup fields")
    passages = answer["passages"]
    if not isinstance(passages, list) or len(passages) > 4:
        raise ValueError("Expected at most four selected passages")
    candidates = {excerpt["excerpt_id"]: excerpt for excerpt in prompt["excerpts"]}
    sources = {page["locator"]: normalize(page["text"]) for page in prompt["pages"]}
    for value in answer["setup"].values():
        if not isinstance(value, str):
            raise ValueError("Setup must contain only strings")
        value = normalize(value)
        if not value:
            continue
        if not 2 <= len(value) <= 110 or len(value.split()) > 12 or value.casefold() in UNKNOWN_SETUP:
            raise ValueError("Setup value is not a short source phrase")
        pattern = re.compile(r"(?<!\w)" + re.escape(value) + r"(?!\w)")
        if not any(pattern.search(source) for source in sources.values()):
            raise ValueError("A setup value has no literal source phrase")
    seen = set()
    result = []
    for item in passages:
        if not isinstance(item, dict) or set(item) != {"excerpt_id", "stance", "kind", "summary"}:
            raise ValueError("Expected excerpt_id, stance, kind, and summary")
        excerpt_id, stance, kind, summary = (item[key] for key in ("excerpt_id", "stance", "kind", "summary"))
        if type(excerpt_id) is not int or excerpt_id not in candidates or excerpt_id in seen:
            raise ValueError("Expected unique in-range integer excerpt IDs")
        if not isinstance(stance, str) or stance not in STANCES or not isinstance(kind, str) or kind not in FINDING_KINDS:
            raise ValueError("Invalid stance or finding kind")
        if not isinstance(summary, str) or not 1 <= len(normalize(summary)) <= 360:
            raise ValueError("Expected a short nonempty summary")
        excerpt = candidates[excerpt_id]
        if excerpt["quote"] not in sources.get(excerpt["locator"], ""):
            raise ValueError("Candidate is not grounded at the declared source locator")
        result.append({"excerpt_id": excerpt_id, "stance": stance, "kind": kind, "summary": normalize(summary)})
        seen.add(excerpt_id)
    return result
