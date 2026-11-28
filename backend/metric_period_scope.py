"""Prefer one measured monthly RMSE excerpt without deciding its scientific stance."""

import re
import unicodedata
from collections import defaultdict

from .fetcher import DOI_IN_TEXT, normalize_doi, requested_dois_in


_MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
_MONTH_NAME = re.compile(rf"\b{_MONTH}\b")
_PERIOD = rf"(?i:\b(?:in|during|for|throughout)\s+(?:the month of\s+)?)(?P<month>{_MONTH})\b(?:\s+(?P<year>[12]\d{{3}})\b)?"
_MONTH_PERIOD = re.compile(_PERIOD)
_METRIC = r"(?i:\b(?:RMSE|root[- ]mean[- ]squared? error)\b)"
_METRIC_WORD = re.compile(_METRIC)
_UNIT = (
    r"(?:m/s|km/h|mg/L|g/L|mm|cm|km|μm|m|ns|μs|ms|s|min|h|°C|°F|K|Pa|kPa|hPa|MPa|dB|%)"
    r"(?![\w°%]|\s*(?:[/^·*−]|-\d|(?i:\bper\b)))"
)
_AMOUNT = rf"(?<![\d.])(?:\d+(?:\.\d+)?|\.\d+)\s*(?P<unit>{_UNIT})"
_LIMIT = re.compile(
    rf"(?:(?i:\b(?:below|under|above|over|less than|greater than|at most|at least|no more than|no less than)\b)|[<>]=?|[≤≥])"
    rf"\s*{_AMOUNT}"
)
_QUESTION_LEAD = re.compile(
    rf"{_METRIC}(?:\s+{_PERIOD})?\s*(?:(?i:be|is|was|were|stay(?:ed)?|remain(?:ed)?|fall|fell)\s*)?$"
)
_QUESTION_TAIL = re.compile(rf"^\s+(?:(?i:of)\s+)?{_METRIC}")
_MEASUREMENT = re.compile(
    rf"{_METRIC}(?:\s+{_PERIOD})?\s*(?:=|(?i:\b(?:of|was|is|were|equal(?:s|l?ed)?(?:\s+to)?)\b))\s*{_AMOUNT}"
)
_UNASSERTED = re.compile(
    r"\b(?:if|unless|assuming|may|might|could|would|will|should|must|estimated to|expected|forecast\w*|projected|"
    r"hypothetical|target\w*|required|threshold|criteri(?:on|a)|goal|unmeasured|unavailable|unknown|not|no|never|without)"
    r"\b|n['’]t\b|\b(?:another|earlier|prior|previous|external)\s+(?:paper|study|experiment|dataset)\b",
    re.I,
)
_CAN = re.compile(r"\bcan\b", re.I)
_CONTRAST = re.compile(r"\b(?:but|while|whereas|although|except|compared|rather than|respectively)\b", re.I)
_WITH_MEASUREMENT = re.compile(r",?\s+(?i:with)(?:\s+(?i:an?|the))?\s+")
_LEADING_MONTH_CLAUSE = re.compile(r"(?:,\s+|\s+)[^,;:.!?\d]{0,75}")
_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")
_MAX_QUOTE_WORDS = 25


def _normalize(text: str) -> str:
    # Match the exact-quote verifier's whitespace and Unicode normalization.
    return " ".join(unicodedata.normalize("NFKC", text).replace("\u00ad", "").split())


def _month_period(text: str) -> re.Match[str] | None:
    periods = list(_MONTH_PERIOD.finditer(text))
    return periods[0] if len(periods) == 1 and len(_MONTH_NAME.findall(text)) == 1 else None


def _same_measured_period(sentence: str, period: re.Match[str], measurement: re.Match[str]) -> bool:
    if measurement.start() <= period.start() and period.end() <= measurement.end():
        return True
    if measurement.end() <= period.start():
        return sentence[measurement.end():period.start()].isspace()
    if period.end() <= measurement.start():
        bridge = sentence[period.end():measurement.start()]
        return bool(_WITH_MEASUREMENT.fullmatch(bridge) or (
            period.start() == 0 and _LEADING_MONTH_CLAUSE.fullmatch(bridge) and not _CONTRAST.search(bridge)
        ))
    return False


def _citable_span(sentence: str, measurement: re.Match[str], period: re.Match[str]) -> str:
    if len(sentence.split()) <= _MAX_QUOTE_WORDS:
        return sentence
    end = max(measurement.end(), period.end())
    if (comma := sentence.find(",", end)) != -1:
        prefix = sentence[:comma].rstrip()
        if len(prefix.split()) <= _MAX_QUOTE_WORDS:
            return prefix
    lower = min(measurement.start(), period.start())
    words = list(re.finditer(r"\S+", sentence))
    end_word = next(index for index, word in enumerate(words) if word.end() >= end)
    start_word = max(0, end_word + 1 - _MAX_QUOTE_WORDS)
    return sentence[words[start_word].start():words[end_word].end()] if words[start_word].start() <= lower else ""


def _matching_sentence(sentence: str, requested_period: re.Match[str], unit: str) -> str:
    period = _month_period(sentence)
    measurements = list(_MEASUREMENT.finditer(sentence))
    if not period or len(measurements) != 1 or period.group("month") != requested_period.group("month"):
        return ""
    if requested_period.group("year") and period.group("year") != requested_period.group("year"):
        return ""
    measurement = measurements[0]
    if measurement.group("unit") != unit or len(re.findall(_AMOUNT, sentence)) != 1 or len(_METRIC_WORD.findall(sentence)) != 1:
        return ""
    if not _same_measured_period(sentence, period, measurement):
        return ""
    without_calendar = sentence[:period.start("month")] + sentence[period.end("month"):]
    if _UNASSERTED.search(without_calendar) or _CAN.search(sentence[:measurement.end()]):
        return ""
    return _citable_span(sentence, measurement, period)


def prefer_named_rmse_month(hypothesis: str, document: dict, selected_pages: list[dict]) -> tuple[str, str] | None:
    """Return one citable (quote, locator) on the selected source pages, or abstain.

    The helper recognizes an explicit DOI, a single month, and a reported RMSE in
    the same units as the question. Subject assignments outside the sentence,
    such as site or dataset, remain the caller's responsibility.
    """
    hypothesis = _normalize(hypothesis)
    requested = requested_dois_in(hypothesis)
    question = DOI_IN_TEXT.sub(" ", hypothesis)
    month = _month_period(question)
    thresholds = list(_LIMIT.finditer(question))
    if len(requested) != 1 or normalize_doi(document.get("doi")) != requested[0] or not month or len(thresholds) != 1:
        return None
    threshold = thresholds[0]
    if len(_METRIC_WORD.findall(question)) != 1 or not (
        _QUESTION_LEAD.search(question[:threshold.start()]) or _QUESTION_TAIL.match(question[threshold.end():])
    ):
        return None

    selected = defaultdict(set)
    for page in selected_pages:
        if page.get("locator"):
            selected[page["locator"]].add(_normalize(page["text"]))
    matches = set()
    for page in document.get("pages", []):
        locator = page.get("locator") or (f"PDF page {page['page']}" if page.get("page") else "Abstract")
        if locator not in selected:
            continue
        for sentence in _SENTENCE_BOUNDARY.split(_normalize(page.get("text", ""))):
            if sentence and any(sentence in text for text in selected[locator]):
                quote = _matching_sentence(sentence, month, threshold.group("unit"))
                if len(quote) >= 26:
                    matches.add((quote, locator))
    return next(iter(matches)) if len(matches) == 1 else None
