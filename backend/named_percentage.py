"""Verify a narrowly scoped percentage directly against a named full text."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from .fetcher import normalize_doi, requested_dois_in
from .schemas import Evidence
from .scoped_units import convert_scoped_unit


class _Relation(StrEnum):
    BELOW = "below"
    AT_MOST = "at most"
    EQUAL = "exactly"
    AT_LEAST = "at least"
    ABOVE = "above"
    APPROXIMATE = "about"


_RELATIONS = {
    "<": _Relation.BELOW, "below": _Relation.BELOW, "under": _Relation.BELOW,
    "less than": _Relation.BELOW,
    "<=": _Relation.AT_MOST, "≤": _Relation.AT_MOST, "at most": _Relation.AT_MOST,
    "no more than": _Relation.AT_MOST, "no greater than": _Relation.AT_MOST,
    "==": _Relation.EQUAL, "=": _Relation.EQUAL, "exactly": _Relation.EQUAL,
    "equal to": _Relation.EQUAL,
    ">=": _Relation.AT_LEAST, "≥": _Relation.AT_LEAST, "at least": _Relation.AT_LEAST,
    "no less than": _Relation.AT_LEAST,
    ">": _Relation.ABOVE, "above": _Relation.ABOVE, "over": _Relation.ABOVE,
    "more than": _Relation.ABOVE, "greater than": _Relation.ABOVE,
}
_SOURCE_RELATIONS = {
    **{name: relation for name, relation in _RELATIONS.items() if name.isalpha() or " " in name},
    "": _Relation.EQUAL,
    "about": _Relation.APPROXIMATE,
    "approximately": _Relation.APPROXIMATE,
    "roughly": _Relation.APPROXIMATE,
}
_OPERATORS = "|".join(re.escape(name) for name in sorted(_RELATIONS, key=len, reverse=True))
_SOURCE_BOUNDS = "|".join(re.escape(name) for name in sorted(_SOURCE_RELATIONS, key=len, reverse=True) if name)
_SIGNED_PERCENTAGE_NUMBER = r"[+\-−]?(?:\d{1,12}(?:\.\d{1,9})?|\.\d{1,9})"
_SCOPED_NUMBER = r"[+\-−]?(?:\d+(?:\.\d+)?|\.\d+)"
_SYMBOL = r"[A-Za-zα-ω][A-Za-z0-9_α-ω]{0,19}"
_NUMBER_END = r"(?=$|[\s,;:!?)\]]|\.(?![\w.]))"
_UNIT = r"μm|mm|cm|km|m|ms|s|kg|Hz|hz"
_NAMED_STUDY = r"in\s+(?:the\s+)?study\s+(?P<doi>\S+?)"
_THRESHOLD = rf"(?P<op>{_OPERATORS})\s*(?P<value>{_SIGNED_PERCENTAGE_NUMBER})\s*(?:%|percent)"
_QUESTION = re.compile(
    rf"{_NAMED_STUDY}\s*,\s+(?:is|was)\s+the\s+"
    rf"(?P<subject>[^;?]{{5,165}}?)\s+{_THRESHOLD}\s*[?.!]?",
    re.IGNORECASE,
)
_CLAIM_PREFIX = re.compile(r"^(?:hypothesis:|(?:draft )?abstract:)\s+", re.I)
_HYPOTHESIS_PREFIX = re.compile(r"^we (?:also )?hypothesize that\s+", re.I)
_LEADING_STUDY = re.compile(rf"{_NAMED_STUDY}(?:\s*,\s*|\s+)(?P<body>.+?)\s*[?.!]?", re.I)
_TRAILING_STUDY = re.compile(rf"(?P<body>.+?)\s+{_NAMED_STUDY}\s*[?.!]?", re.I)
_SUBJECT = r"(?P<subject>[^,;:!?]{5,165}?)"
_REWORDED_CLAIM = re.compile(
    rf"(?P<clause>.+?)\s+{_THRESHOLD}",
    re.IGNORECASE,
)
_CLAUSE_FORMS = (
    re.compile(rf"(?:is|was)\s+the\s+{_SUBJECT}", re.I),
    re.compile(rf"the\s+{_SUBJECT}\s+(?:is|was)", re.I),
)
_FALL_QUESTION = re.compile(rf"did\s+the\s+{_SUBJECT}\s+fall", re.I)
_TARGET = r"(?P<target>[^,;:!?]{5,75})"
_METHOD_RESULT = (
    r"(?P<method>[a-z]+(?: [a-z]+){0,5})\s+"
    rf"at\s+(?P<setting>{_SYMBOL}\s*=\s*{_SCOPED_NUMBER})\s+"
    r"(?:gave|yielded)\s+(?:a|the)\s+(?P<metric>[a-z]+(?: [a-z]+){0,3})"
)
_FRONTED_TARGET = re.compile(rf"for\s+{_TARGET},\s+{_METHOD_RESULT}", re.I)
_TRAILING_TARGET = re.compile(rf"{_METHOD_RESULT}\s+{_THRESHOLD}\s+for\s+{_TARGET}", re.I)
_DETECTION_FOR = re.compile(r"^(?:detection probability|probability of detection) for ", re.I)
_REWORDED_CLAUSE_BREAK = re.compile(
    r"[,;:!?()\[\]\"“”]|\.(?!\d)|n['’]t\b|"
    r"\b(?:is|are|was|were|has|have|had|did|does|gave|yielded|fall|before|after|"
    r"because|since|than|compared|caus\w*|effect|led|leads?|show\w*|prov\w*|report\w*|"
    r"conclud\w*|summari[sz]\w*|suggest\w*|that|which)\b",
    re.IGNORECASE,
)
_QUERY_METHOD = re.compile(r"\busing ([a-z]+(?: +[a-z]+){0,5}) at \b")
_QUERY_ASSIGNMENT = re.compile(
    rf"(?<![\w.])(?P<parameter>{_SYMBOL})\s*=\s*(?P<value>{_SCOPED_NUMBER}){_NUMBER_END}",
    re.IGNORECASE,
)
_SOURCE_ASSIGNMENT = re.compile(
    rf"(?<![\w.])(?P<parameter>{_SYMBOL})\s*(?:=|equals\s+|value\s+of\s+|set\s+to\s+)"
    rf"\s*(?P<value>{_SCOPED_NUMBER}){_NUMBER_END}",
    re.IGNORECASE,
)
_PHYSICAL = re.compile(rf"(?<![\w.])(?P<value>{_SCOPED_NUMBER})\s*(?P<unit>{_UNIT})\b")
_SCALE = re.compile(
    rf"(?<![\w.])(?P<entity>[A-Za-z][A-Za-z0-9._-]{{0,20}}?)[ -]"
    rf"(?P<value>{_SCOPED_NUMBER})(?P<unit>[bBmMkK])\b"
)
_AMBIGUOUS = re.compile(
    r"\b(?:would|could|should|may|might|if|hypothetical|assume|assuming|expected|not|never|"
    r"without|either|or|whereas|while|but|however|respectively|versus|instead)\b|[±~≈]|\bvs\."
    r"|\bno\b(?!\s+(?:more|less|greater)\s+than\b)",
    re.IGNORECASE,
)
_SUBJECT_AMBIGUITY = re.compile(r"\b(?:and|approximately|roughly|about|around)\b|\.(?=\s+[A-Z])", re.IGNORECASE)
_RANGE = re.compile(
    rf"(?<![\w.]){_SCOPED_NUMBER}\s*(?:%|{_UNIT}\b)?\s*(?:to\s+|[-–—]\s*)"
    rf"{_SCOPED_NUMBER}(?=\s|%|[A-Za-z]|$)",
    re.IGNORECASE,
)
_DIGITS = re.compile(r"\d+")
_WORDS = re.compile(r"[a-z][a-z0-9-]*", re.IGNORECASE)
_PERCENTAGE = re.compile(rf"(?<![\w.])(?P<value>{_SCOPED_NUMBER})\s*(?:%|percent\b)", re.IGNORECASE)
_OBSERVED = re.compile(
    rf"\b(?P<predicate>is|was|were|reached|attained|achieved|achieves|saving|saved|yielded|yielding)\s+"
    rf"(?:(?P<bound>{_SOURCE_BOUNDS})\s+)?(?P<value>{_SIGNED_PERCENTAGE_NUMBER})\s*(?:%|percent\b)",
    re.IGNORECASE,
)
_METRIC_HEAD = re.compile(r"\s+(?:of|for|using|under|on|with|at|in|when)\s+", re.IGNORECASE)
_METRIC_TAIL = re.compile(r"^(?:of|for|at|in|under|with|using|on|when)\b", re.IGNORECASE)
_CLAUSE_BREAK = re.compile(
    r"[,;:]|\b(?:is|was|are|were|show(?:ed|s)?|suggest(?:ed|s)?|reports?|reported)\b",
    re.IGNORECASE,
)
_COMMON_METRICS = {
    "accuracy", "precision", "recall", "sensitivity", "specificity",
    "probability", "error", "rmse", "mse", "bias",
}
_FRONTED_OUTCOME = {"saving", "yielding"}
_CONNECTORS = {"of", "for", "the", "at", "on", "to", "by", "in", "with", "under", "when", "using"}
_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")
_NON_FULLTEXT = re.compile(r"^(?:abstract|metadata)(?:\b|$)", re.IGNORECASE)
_EMBEDDED_ABSTRACT = re.compile(r"^\s*abstract\s*(?:[.:–—-]|$)", re.IGNORECASE | re.MULTILINE)
_COMPOUND_SOURCE = re.compile(r";|\band\b", re.IGNORECASE)
_SCOPE_TAIL = re.compile(r"^(?:at|for|under|with)\s+", re.IGNORECASE)
_DIMENSION_PREPOSITION = re.compile(r"\b(?:at|for|under|with|in)\s+(?:(?:a|an|the)\s+)?$", re.IGNORECASE)
_DIMENSION = r"width|height|length|depth|diameter|thickness|distance|separation|duration|size|mass|frequency"
_TARGET_STOP = _CONNECTORS | {"is", "are", "was", "were", "measure", "measures", "measuring"}
WIDTH_ERROR_METRIC = ("mean", "width", "estimation", "error")


@dataclass(frozen=True)
class PercentageProof:
    evidence: Evidence
    stance: Literal["SUPPORTS", "REFUTES"]
    summary: str


@dataclass(frozen=True)
class _Scope:
    parameter: tuple[str, Decimal]
    condition: tuple[str, str, str, Decimal]
    metric: tuple[str, ...]
    qualifiers: frozenset[str]
    physical_target: tuple[str, ...]
    method: str


@dataclass(frozen=True)
class _Endpoint:
    value: Decimal
    closed: bool


@dataclass(frozen=True)
class _Interval:
    lower: _Endpoint | None
    upper: _Endpoint | None

    def contains(self, other: "_Interval") -> bool:
        return (
            _contains_endpoint(self.lower, other.lower, lower=True)
            and _contains_endpoint(self.upper, other.upper, lower=False)
        )

    def disjoint(self, other: "_Interval") -> bool:
        return _ends_before(self.upper, other.lower) or _ends_before(other.upper, self.lower)


@dataclass(frozen=True)
class _Percentage:
    value: Decimal
    relation: _Relation

    def interval(self) -> _Interval | None:
        if self.relation == _Relation.APPROXIMATE:
            return None
        closed = self.relation in {_Relation.AT_LEAST, _Relation.AT_MOST, _Relation.EQUAL}
        bound = _Endpoint(self.value, closed)
        if self.relation in {_Relation.AT_LEAST, _Relation.ABOVE}:
            return _Interval(bound, None)
        if self.relation in {_Relation.AT_MOST, _Relation.BELOW}:
            return _Interval(None, bound)
        return _Interval(bound, bound)

    def describe(self) -> str:
        return f"{self.relation} {self.value:f}%"


@dataclass(frozen=True)
class NamedPercentageRequest:
    doi: str
    scope: _Scope
    threshold: _Percentage


def _contains_endpoint(outer: _Endpoint | None, inner: _Endpoint | None, *, lower: bool) -> bool:
    if outer is None:
        return True
    if inner is None:
        return False
    if inner.value == outer.value:
        return outer.closed or not inner.closed
    return inner.value > outer.value if lower else inner.value < outer.value


def _ends_before(upper: _Endpoint | None, lower: _Endpoint | None) -> bool:
    if upper is None or lower is None:
        return False
    return upper.value < lower.value or (
        upper.value == lower.value and not (upper.closed and lower.closed)
    )


def citation_identity(evidence: Evidence) -> tuple[str, str, int | None, str, str]:
    return (evidence.paper_id, evidence.quote, evidence.page, evidence.locator, evidence.url)


def _decimal(value: str) -> Decimal:
    return Decimal(value.replace("−", "-"))


def _parameter(match: re.Match) -> tuple[str, Decimal]:
    return match["parameter"].casefold(), _decimal(match["value"])


def _condition(match: re.Match) -> tuple[str, str, str, Decimal]:
    entity = match.groupdict().get("entity", "").casefold()
    unit, value = match["unit"].casefold(), _decimal(match["value"])
    if entity:
        return "scale", entity, unit, value
    meters = convert_scoped_unit(value, unit, "m")
    return ("unit", "", "m", meters) if meters is not None else ("unit", "", unit, value)


def _scope_matches(text: str, assignment: re.Pattern) -> tuple[re.Match, re.Match] | None:
    parameters = list(assignment.finditer(text))
    conditions = [*_PHYSICAL.finditer(text), *_SCALE.finditer(text)]
    if len(parameters) != 1 or len(conditions) != 1:
        return None
    parameter, condition = parameters[0], conditions[0]
    if parameter.start() < condition.end() and condition.start() < parameter.end():
        return None
    return parameter, condition


def _physical_target(text: str) -> tuple[str, ...]:
    prefix = re.match(r"(?:\s+[a-z][a-z-]*){1,4}", text, re.IGNORECASE)
    if not prefix:
        return ()
    target = []
    for word in prefix.group().casefold().split():
        if word in _TARGET_STOP:
            break
        target.append(word)
    return tuple(target)


def _matches_physical_target(text: str, condition: re.Match, target: tuple[str, ...]) -> bool:
    before = text[:condition.start()]
    if not target:
        return bool(_DIMENSION_PREPOSITION.search(before))
    if _physical_target(text[condition.end():]) in (target, target[-1:]):
        return True
    noun = re.escape(target[-1])
    return bool(re.search(
        rf"\b{noun}\s+(?:(?:(?:that\s+)?(?:has|have)|with)\s+(?:a|an|the)\s+"
        rf"(?:{_DIMENSION})\s+of|(?:that\s+)?(?:is|are|measures?|measuring))\s+$",
        before, re.IGNORECASE,
    ))


def _scope(subject: str) -> _Scope | None:
    if _AMBIGUOUS.search(subject) or _SUBJECT_AMBIGUITY.search(subject) or _PERCENTAGE.search(subject):
        return None
    if _RANGE.search(subject) or not (matches := _scope_matches(subject, _QUERY_ASSIGNMENT)):
        return None
    metric_head = _METRIC_HEAD.split(subject, maxsplit=1)[0]
    metric = tuple(_WORDS.findall(metric_head.casefold()))
    if not 1 <= len(metric) <= 4 or _DIGITS.search(metric_head):
        return None
    parameter, condition = matches
    other = subject[len(metric_head):]
    for item in matches:
        other = other.replace(item.group(), " ", 1)
    if _DIGITS.search(other):
        return None
    words = frozenset(_WORDS.findall(other.casefold()))
    condition_value = _condition(condition)
    target = _physical_target(subject[condition.end():]) if condition_value[0] == "unit" else ()
    method = _QUERY_METHOD.search(subject.casefold())
    return _Scope(_parameter(parameter), condition_value, metric, words - _CONNECTORS, target,
                  method[1] if method else "")


def _scoped_tail(text: str) -> bool:
    tail = text.strip().rstrip(".!").strip()
    if not tail:
        return True
    connector = _SCOPE_TAIL.match(tail)
    return bool(connector) and any(
        pattern.fullmatch(tail[connector.end():])
        for pattern in (_SOURCE_ASSIGNMENT, _PHYSICAL, _SCALE)
    )


def _matches_metric(text: str, measured: re.Match, metric: tuple[str, ...]) -> bool:
    predicate = measured["predicate"].casefold()
    if predicate in _FRONTED_OUTCOME:
        if len(metric) < 2 or metric[-1] != predicate:
            return False
        expected_object = r"\s+".join(re.escape(word) + "s?" for word in metric[:-1])
        suffix = text[measured.end():]
        object_match = re.match(rf"\s+of\s+(?:the\s+)?{expected_object}\b", suffix, re.IGNORECASE)
        return bool(object_match) and _scoped_tail(suffix[object_match.end():])

    subject = text[max(0, measured.start() - 112):measured.start()]
    expected_metric = r"\s+".join(re.escape(word) + "s?" for word in metric)
    mentions = list(re.finditer(rf"\b{expected_metric}\b", subject, re.IGNORECASE))
    if not mentions or not _scoped_tail(text[measured.end():]):
        return False
    after_metric = subject[mentions[-1].end():].strip()
    if not after_metric:
        return True
    conflicting_metrics = _COMMON_METRICS.intersection(_WORDS.findall(after_metric.casefold()))
    return (
        bool(_METRIC_TAIL.match(after_metric)) and not _CLAUSE_BREAK.search(after_metric)
        and not conflicting_metrics.difference(metric)
    )


def _reported(text: str, scope: _Scope, title: str) -> _Percentage | None:
    if not 7 <= len(text.split()) <= 25 or _AMBIGUOUS.search(text) or _RANGE.search(text):
        return None
    if not text.endswith((".", "!")) or _COMPOUND_SOURCE.search(text):
        return None
    measurements = list(_OBSERVED.finditer(text))
    percentages = list(_PERCENTAGE.finditer(text))
    if len(measurements) != 1 or len(percentages) != 1:
        return None
    if not (matches := _scope_matches(text, _SOURCE_ASSIGNMENT)):
        return None
    parameter, condition = matches
    if _parameter(parameter) != scope.parameter or _condition(condition) != scope.condition:
        return None
    if scope.condition[0] == "unit" and not _matches_physical_target(text, condition, scope.physical_target):
        return None
    if scope.qualifiers.difference(_WORDS.findall(f"{text} {title}".casefold())):
        return None
    measured = measurements[0]
    if measured.span("value") != percentages[0].span("value") or not _matches_metric(text, measured, scope.metric):
        return None
    value = _decimal(measured["value"])
    if scope.metric == WIDTH_ERROR_METRIC or 0 <= value <= 100:
        return _Percentage(value, _SOURCE_RELATIONS[(measured["bound"] or "").casefold()])
    return None


def _rewrite_percentage_claim(query: str) -> str:
    """Recognize alternate word order for one explicit threshold claim."""
    text = _HYPOTHESIS_PREFIX.sub("", _CLAIM_PREFIX.sub("", query, count=1), count=1)
    study = _LEADING_STUDY.fullmatch(text) or _TRAILING_STUDY.fullmatch(text)
    if not study:
        return ""
    body = _HYPOTHESIS_PREFIX.sub("", study["body"], count=1)
    trailing = _TRAILING_TARGET.fullmatch(body)
    if not (claim := trailing or _REWORDED_CLAIM.fullmatch(body)):
        return ""
    if located := trailing or _FRONTED_TARGET.fullmatch(claim["clause"]):
        subject = f"{located['metric']} for {located['target']} using {located['method']} at {located['setting']}"
    else:
        clause = claim["clause"]
        parsed = next((match for pattern in _CLAUSE_FORMS if (match := pattern.fullmatch(clause))), None)
        if not parsed and claim["op"].casefold() == "below":
            parsed = _FALL_QUESTION.fullmatch(clause)
        if not parsed:
            return ""
        subject = parsed["subject"]
    if _REWORDED_CLAUSE_BREAK.search(subject):
        return ""
    subject = _DETECTION_FOR.sub("probability of detecting ", subject, count=1)
    return f"In study {study['doi']}, was the {subject} {claim['op']} {claim['value']} percent?"


def named_percentage_request(
    hypothesis: str, *, normalize: Callable[[str], str],
) -> NamedPercentageRequest | None:
    query = normalize(hypothesis)
    claim = _QUESTION.fullmatch(query) or _QUESTION.fullmatch(_rewrite_percentage_claim(query))
    if not claim or not (doi := normalize_doi(claim["doi"])) or requested_dois_in(query) != (doi,):
        return None
    scope = _scope(claim["subject"])
    limit = _decimal(claim["value"])
    if scope is None or (scope.metric != WIDTH_ERROR_METRIC and not 0 <= limit <= 100):
        return None
    return NamedPercentageRequest(doi, scope, _Percentage(limit, _RELATIONS[claim["op"].casefold()]))


def verify_named_percentage(
    document: dict,
    hypothesis: str,
    *,
    normalize: Callable[[str], str],
    cite: Callable[[str, str], Evidence | None],
) -> PercentageProof | None:
    """Use one unambiguous result and its exact source location to prove a direction."""
    if document.get("fulltext_format") not in {"pdf", "publisher_jats"}:
        return None
    page_count, pages_scanned = document.get("page_count"), document.get("pages_scanned")
    if page_count is not None and pages_scanned is not None and pages_scanned < page_count:
        return None
    request = named_percentage_request(hypothesis, normalize=normalize)
    if not request or request.doi != normalize_doi(document.get("doi")):
        return None
    requested = request.threshold
    title = normalize(document.get("title") or "")
    match: tuple[_Percentage, str, str, int | None] | None = None
    for page in document.get("pages", []):
        locator = page.get("locator") or ""
        if not locator or _NON_FULLTEXT.match(locator) or _NON_FULLTEXT.match(page.get("section") or ""):
            continue
        text = page.get("text") or ""
        if page.get("page") == 1 and _EMBEDDED_ABSTRACT.search(text):
            continue
        for paragraph in re.split(r"\n(?:\s*\n)+", text):
            for sentence in _SENTENCE_BOUNDARY.split(normalize(paragraph)):
                if reported := _reported(sentence, request.scope, title):
                    if match is not None:
                        return None
                    match = reported, sentence, locator, page.get("page")
    if match is None:
        return None

    reported, sentence, locator, page_number = match
    given = reported.interval()
    target = requested.interval()
    if given is None or target is None:
        return None
    if target.contains(given):
        stance = "SUPPORTS"
        conclusion = f"This satisfies the requested condition of {requested.describe()}."
    elif target.disjoint(given):
        stance = "REFUTES"
        conclusion = f"This rules out the requested condition of {requested.describe()}."
    else:
        return None

    evidence = cite(sentence, locator)
    if (
        evidence is None or not evidence.verified or not evidence.url.startswith("https://")
        or evidence.quote != sentence or evidence.paper_id != document.get("paper_id")
        or evidence.locator != locator or evidence.page != page_number
    ):
        return None
    summary = f"The cited result reports {reported.describe()} for these study conditions. {conclusion}"
    return PercentageProof(evidence, stance, summary)
