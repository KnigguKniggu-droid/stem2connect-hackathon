"""Locate a named study's measured RMSE and its verified setting."""

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from .fetcher import normalize_doi, requested_dois_in
from .metric_period_scope import _METRIC, _UNIT
from .schemas import Evidence
from .scoped_units import convert_scoped_unit


_NUMBER = r"(?<![\d.])(?:\d+(?:\.\d+)?|\.\d+)"
_AMOUNT = rf"(?P<value>{_NUMBER})\s*(?P<unit>{_UNIT})"
_COMPARATORS = {
    "below": "<", "under": "<", "less than": "<", "<": "<",
    "at most": "<=", "no more than": "<=", "<=": "<=", "≤": "<=",
    "above": ">", "over": ">", "greater than": ">", ">": ">",
    "at least": ">=", "no less than": ">=", ">=": ">=", "≥": ">=",
}
_OPERATOR = "|".join(map(re.escape, _COMPARATORS))
_QUESTION = re.compile(
    rf"(?i:^did\s+(?P<subject>.{{2,100}}?)\s+"
    rf"(?:achieve|record|report|obtain|reach|show|have|yield|measure|produce)\s+"
    rf"(?:(?:an?|the)\s+)?{_METRIC}\s+(?:of\s+)?(?P<operator>{_OPERATOR}))\s+{_AMOUNT}"
    r"(?i:\s+(?:for|during|at|in|under|on)\s+)(?P<setting>[^?]{3,130})\??$",
)
_MEASUREMENT = re.compile(
    rf"{_METRIC}\s*(?:(?i:\(RMSE\))\s*|\)\s*)?(?:=\s*|(?i:\b(?:of|was|is|were|reached)\b)\s+){_AMOUNT}"
    r"(?!\s*(?:±|\+/-|–|—|\bto\b))",
)
_UNASSERTED = re.compile(
    r"\b(?:if|may|might|could|would|should|expected|hypothesi[sz]\w*|hypothetical|target|assum\w*|required|"
    r"projected|simulated to|unknown|unavailable|not|no|never|without)\b",
    re.I,
)
_CALENDAR_MAY = re.compile(r"(?i:\b(?:in|during|for)\s+)May\b")
_COMPOUND = re.compile(r"\b(?:either|or|versus|rather than|instead of|compared (?:to|with))\b", re.I)
_MEASUREMENT_CLAUSE_BREAK = re.compile(r";|\b(?:and|but|while|whereas|although)\b", re.IGNORECASE)
_ALTERNATIVE_READING = re.compile(rf"\s*(?:or|and|to|through|/|-)\s*{_AMOUNT}", re.IGNORECASE)
_NONRESULT_ROLE = re.compile(
    r"\b(?:as|was|is)\s+(?:(?:a|an|the|its)\s+)?(?:\w+\s+){0,2}(?:target|threshold|goal|benchmark)\b",
    re.IGNORECASE,
)
_DIRECT_ACTOR_PRELUDE = re.compile(
    r"\s*(?:meanwhile\s*,\s*)?(?:(?:at|in|under|on|during|for|based on)\s+[^,;.!?]+,\s*)?(?:the\s+)?",
    re.IGNORECASE,
)
_REPORT_ACTION = re.compile(
    r"^\s*(?:(?:model|method|algorithm|device|instrument|system|data|estimates?|measurements?|observations?)\s+)?"
    r"(?:achiev\w*|demonstrat\w*|giv\w*|measur\w*|observ\w*|obtain\w*|produc\w*|reach\w*|"
    r"record\w*|report\w*|show\w*|yield\w*)\b",
    re.IGNORECASE,
)
_BORROWED_READING = re.compile(
    r"[\x22\u201c\u201d]|\b[\w-]+['\u2019]s\b|\b(?:borrow\w*|cit(?:es?|ed|ing)|quot\w*|reus\w*|us(?:ing|ed)|based on)\b",
    re.IGNORECASE,
)
_SCOPE_USE = re.compile(r"\b(?:checklist|criteria|protocol|procedure|manual|guideline)s?\b", re.IGNORECASE)
_SCOPE_PREPOSITION = re.compile(r"\b(?:for|during|at|in|under|on)\b", re.IGNORECASE)
_ADDITIVE_PRELUDE = re.compile(r"^\s*in\s+addi(?:-\s*)?tion\s*,\s*", re.IGNORECASE)
_TRAILING_METRICS = re.compile(
    r"(?:\s*,\s*(?:and\s+)?(?:MAE|MAPE|SI|MaxAE|MSE|bias|RRSE)\s*(?:=|of\s+|was\s+)"
    rf"\s*[+\-−]?{_NUMBER}(?:\s*(?:{_UNIT}))?)*\s*\)?\s*",
    re.IGNORECASE,
)
_THRESHOLD = re.compile(r"\bthresholds?\b", re.I)
_UPPER_THRESHOLD = re.compile(r"\bupper\s+thresholds?\b", re.IGNORECASE)
_BELOW_BOUND = re.compile(
    r"(?:\b(?:below|under|less than|no more than|at most|up to)\b|[<\u2264]=?)"
    r"\s+(?:(?:the|that|this)\s+)?(?:threshold|cutoff|limit)\b",
    re.IGNORECASE,
)
_SETTING_BOUND = re.compile(
    rf"(?i:\s+(?:above|over)\s+(?:the\s+)?){_AMOUNT}"
    r"(?i:(?:\s+threshold)?)$",
)
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")
_CONTEXT_LINK = re.compile(r"\b(?:in|for|under)\s+(?:(?:this|these|the same)\s+)\w+", re.I)
_CONTEXT_SHIFT = re.compile(
    r"^(?:(?:at|during|under|for|in)\s+(?!(?:this|these|the same)\b)|"
    r"(?:an?\s+)?(?:another|new|second|separate|unrelated|independent)\b)",
    re.IGNORECASE,
)
_SUBJECT_SUFFIX = r"(?:data|estimates?|measurements?|observations?)"
_ALIAS_SHIFT = re.compile(r"\b(?:adjusted|calibrated|corrected|combined|filtered|simulated)\b", re.I)
_SITE_WORD = re.compile(r"[^\W_]+")
_TERM_ALIAS = {"precipitation": "rainfall", "extremely": "extreme"}
_FILLER = {"a", "an", "the", "and", "for", "of", "in", "on", "at", "by", "with", "during", "under"}
_QUALIFIERS = {"extreme"}
_LOOKBACK_WORDS = 176


@dataclass(frozen=True)
class NamedRmseRequest:
    doi: str
    unit: str
    operator: str
    threshold: Decimal
    subject: str
    setting: str


@dataclass(frozen=True)
class ScopedRmseMeasurement:
    evidence: Evidence
    value: Decimal
    unit: str
    condition: Evidence
    definition: Evidence | None = None


def named_rmse_request(hypothesis: str) -> NamedRmseRequest | None:
    """Recognize an explicit named study, subject, setting, and scalar RMSE threshold."""
    hypothesis = " ".join(unicodedata.normalize("NFKC", hypothesis).split())
    header, separator, question = hypothesis.partition(",")
    dois = requested_dois_in(hypothesis)
    if not separator or len(dois) != 1 or requested_dois_in(header) != dois:
        return None
    if not (match := _QUESTION.fullmatch(question.strip())):
        return None
    fields = match.groupdict()
    if _COMPOUND.search(fields["subject"] + " " + fields["setting"]):
        return None
    return NamedRmseRequest(
        dois[0], fields["unit"], _COMPARATORS[fields["operator"].lower()], Decimal(fields["value"]),
        fields["subject"], fields["setting"].strip().rstrip("."),
    )


def reports_rmse_in_unit(quote: str, unit: str) -> bool:
    """Check for one asserted, unit-matched reading in a result citation."""
    if not (matches := list(_MEASUREMENT.finditer(unicodedata.normalize("NFKC", quote)))):
        return False
    return len(matches) == 1 and matches[0]["unit"] == unit and not _UNASSERTED.search(_CALENDAR_MAY.sub("", quote))


def _affirmed_reading(sentence: str, reading: re.Match[str]) -> bool:
    tail = _MEASUREMENT_CLAUSE_BREAK.split(sentence[reading.end():], maxsplit=1)[0]
    return not (
        _ALTERNATIVE_READING.match(sentence[reading.end():])
        or _NONRESULT_ROLE.search(tail)
        or _UNASSERTED.search(_CALENDAR_MAY.sub("", sentence[:reading.start()]))
    )


def _terms(text: str) -> set[str]:
    text = re.sub(r"(\w)-\s+(\w)", r"\1\2", text)
    words = [word.casefold() for word in _SITE_WORD.findall(text)]
    return {_TERM_ALIAS.get(word, word) for word in words if word not in _FILLER}


def _subject_pattern(subject: str) -> str:
    # In the precipitation literature, weather radar may be shortened to radar.
    subject = re.sub(r"^(?:the|an?)\s+", "", subject.strip(), flags=re.IGNORECASE)
    return "".join(
        r"(?:weather\s+)?radar" if part.casefold() == "weather radar" else re.escape(part)
        for part in re.split(r"(?i)(\bweather radar\b)", subject.strip())
    ).replace(r"\ ", r"\s+")


def _span(text: str, start: int, end: int, *, minimum: int = 26) -> str:
    """Expand a proof to word boundaries without modifying the cited text."""
    words = list(re.finditer(r"\S+", text))
    left = next((i for i, word in enumerate(words) if word.end() > start), None)
    right = next((i for i, word in enumerate(words) if word.end() >= end), None)
    if left is None or right is None or right - left >= 25:
        return ""
    while words[right].end() - words[left].start() < minimum and right - left < 24:
        if right < len(words) - 1:
            right += 1
        elif left > 0:
            left -= 1
        else:
            break
    return text[words[left].start():words[right].end()].rstrip(",;")


def _direct_setting_quote(outcome: str, reading: re.Match[str], setting: str) -> str:
    phrase = re.escape(re.sub(r"^(?:the|an?)\s+", "", setting, flags=re.IGNORECASE))
    measured_clause = _MEASUREMENT_CLAUSE_BREAK.split(outcome[:reading.start()])[-1]
    # An adjunct directly after the result or its scalar-metric list must agree
    # with the requested setting before we use any earlier mention.
    tail = _SCOPE_PREPOSITION.search(outcome, reading.end())
    if tail and _TRAILING_METRICS.fullmatch(outcome[reading.end():tail.start()]):
        trailing_setting = outcome[tail.end():].strip().rstrip(".!?")
        if not re.fullmatch(rf"(?:the\s+)?{phrase}", trailing_setting, re.IGNORECASE):
            return ""
    else:
        tail = None
    scope = re.search(rf"\b{phrase}\b", measured_clause, re.IGNORECASE)
    if scope and not _SCOPE_USE.match(measured_clause[scope.end():].lstrip()):
        return _span(measured_clause, scope.start(), scope.end())
    before_reading = _ADDITIVE_PRELUDE.sub("", measured_clause)
    if tail and not _SCOPE_PREPOSITION.search(before_reading):
        return _span(outcome, tail.start(), len(outcome))
    return ""


def _setting_quote(previous: str, prefix: str, outcome: str, measurement: re.Match[str], request: NamedRmseRequest) -> str:
    setting = request.setting
    if not (bound := _SETTING_BOUND.search(setting)):
        return _direct_setting_quote(outcome, measurement, setting)
    setting_words = _terms(setting[:bound.start()])
    essential = setting_words - _QUALIFIERS
    if len(essential) < 2:
        return ""
    measured_clause = outcome[:measurement.start()]
    local = prefix + " " + measured_clause
    window = " ".join((previous + " " + prefix).split()[-_LOOKBACK_WORDS:]) + " " + measured_clause
    amount = re.compile(rf"(?P<value>{_NUMBER})\s*(?P<unit>{_UNIT})")
    positions = []
    for sentence in _SENTENCE.split(window):
        if _UPPER_THRESHOLD.search(sentence) and essential <= _terms(sentence):
            return ""
        for trigger in _THRESHOLD.finditer(sentence):
            for reading in amount.finditer(sentence, trigger.end()):
                if reading["unit"] != bound["unit"] or _UNASSERTED.search(_CALENDAR_MAY.sub("", sentence[:reading.end()])):
                    continue
                quote = _span(sentence, trigger.start(), reading.end())
                if not quote or essential - _terms(quote) or len(quote.split()) > 23:
                    continue
                positions.append((Decimal(reading["value"]), quote))
    if not positions or {value for value, _ in positions} != {Decimal(bound["value"])}:
        return ""
    quote = positions[-1][1]
    # An explicit opposite side of this cutoff defeats an otherwise matching scope.
    bridge = _SENTENCE.split(local.rsplit(quote, 1)[-1].strip())
    if any(_BELOW_BOUND.search(text) for text in bridge):
        return ""
    if quote in measured_clause and setting_words <= _terms(measured_clause):
        return quote
    # Require a same-verification reference before using a preceding scope statement.
    links = [index for index, text in enumerate(bridge) if _CONTEXT_LINK.search(text) and setting_words <= _terms(text)]
    if not links or any(_CONTEXT_SHIFT.search(text) for text in bridge[links[-1] + 1:]):
        return ""
    return quote


def _ambiguous_alias(alias: str, subject: str, pages: list[tuple[str | None, str]]) -> bool:
    head = re.escape(subject.split()[-1])
    surface = re.compile(rf"\b{head}(?:\s+{_SUBJECT_SUFFIX})?\s*$", re.I)
    declaration = re.compile(rf"(?:\b\S+\s+){{1,4}}\({re.escape(alias)}\)")
    for _, text in pages:
        for match in declaration.finditer(text):
            phrase = match.group().rsplit("(", 1)[0]
            if not surface.search(phrase) or _ALIAS_SHIFT.search(phrase):
                return True
    return False


def locate_scoped_rmse(
    document: dict,
    hypothesis: str,
    *,
    normalize: Callable[[str], str],
    cite: Callable[[str, str], Evidence | None],
) -> ScopedRmseMeasurement | None:
    """Return an exact same-study measurement with a separately citable setting."""
    request = named_rmse_request(hypothesis)
    if not request or normalize_doi(document.get("doi")) != request.doi:
        return None
    if document.get("fulltext_format") not in {"pdf", "publisher_jats"}:
        return None
    blocks_by_page = [
        (page.get("locator"), [normalize(block) for block in re.split(r"\n\s*\n", page.get("text", ""))])
        for page in document.get("pages", [])
    ]
    pages = [(locator, " ".join(blocks)) for locator, blocks in blocks_by_page]
    subject = _subject_pattern(request.subject)
    direct = re.compile(rf"\b{subject}\b", re.I)
    declared = re.compile(
        rf"(?i:\b{subject}(?:\s+{_SUBJECT_SUFFIX})?\s*)"
        r"\((?P<alias>[A-Z][A-Z0-9-]{1,11})\)",
    )
    aliases = {}
    found = {}
    for locator, blocks in blocks_by_page:
        text = " ".join(blocks)
        if not locator or not text or locator == "Abstract":
            continue
        for definition in declared.finditer(text):
            quote = _span(text, definition.start(), definition.end())
            if quote and (verified := cite(quote, locator)) and verified.verified and verified.paper_id == document.get("paper_id"):
                aliases.setdefault(definition["alias"], verified)
        alias, definition = next(iter(aliases.items())) if len(aliases) == 1 else (None, None)
        alias_use = re.compile(
            rf"(?i:\b(?:solely|exclusively|only)\s+on\s+){re.escape(alias)}"
            rf"(?=\s+(?i:{_SUBJECT_SUFFIX})\b)",
        ) if alias and not _ambiguous_alias(alias, request.subject, pages) else None
        for index, block in enumerate(blocks):
            previous = blocks[index - 1] if index else ""
            offset = 0
            for sentence in _SENTENCE.split(block):
                start = block.index(sentence, offset)
                offset = start + len(sentence)
                for reading in _MEASUREMENT.finditer(sentence):
                    unit = reading["unit"]
                    if (
                        convert_scoped_unit(request.threshold, request.unit, unit) is None
                        or not _affirmed_reading(sentence, reading)
                    ):
                        continue
                    prefix = sentence[:reading.start()]
                    explicit = direct.search(prefix)
                    if explicit and not _DIRECT_ACTOR_PRELUDE.fullmatch(prefix[:explicit.start()]):
                        continue
                    match = explicit or (alias_use.search(prefix) if alias_use else None)
                    if not match:
                        continue
                    connector = prefix[match.end():]
                    if (
                        len(connector.split()) > 12 or not _REPORT_ACTION.match(connector)
                        or _BORROWED_READING.search(connector) or _COMPOUND.search(connector)
                        or _MEASUREMENT_CLAUSE_BREAK.search(connector)
                    ):
                        continue
                    quote = _span(sentence, match.start(), reading.end())
                    if not quote or not reports_rmse_in_unit(quote, unit):
                        continue
                    condition = _setting_quote(previous, block[:start], sentence, reading, request)
                    if not condition or not (scope := cite(condition, locator)) or not scope.verified:
                        continue
                    if not (evidence := cite(quote, locator)) or not evidence.verified:
                        continue
                    if evidence.paper_id != document.get("paper_id") or scope.paper_id != evidence.paper_id or evidence.locator != scope.locator:
                        continue
                    found[(locator, quote)] = ScopedRmseMeasurement(
                        evidence, Decimal(reading["value"]), unit, scope, None if explicit else definition,
                    )
    return next(iter(found.values())) if len(found) == 1 else None
