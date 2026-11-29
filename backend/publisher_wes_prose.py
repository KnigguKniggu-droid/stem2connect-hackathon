"""Bind the published wake-tracking RMSE pairs to their turbulence conditions."""

from dataclasses import dataclass
from decimal import Decimal
import re

from .publisher_prose_types import PublisherResult, PublisherSpan, comparison_stance


DOI = "10.5194/wes-10-1943-2025"
ARTICLE = "https://wes.copernicus.org/articles/10/1943/2025/"
CONCLUSIONS = "Ch1.S5"
LIMITATIONS = "Ch1.S4.SS4"

NUMBER = r"[+−-]?(?:[0-9]{1,12}(?:\.[0-9]{1,12})?|\.[0-9]{1,12})"
OUTCOME = r"wake (?:cent(?:re|er) tracking|lateral[- ]border tracking)"
ERROR_METRIC = r"(?:RMSE|root[- ]mean[- ]square(?:d)? error)"
OUTCOME_WORDS = re.compile(rf"\b{OUTCOME}\b", re.I)
ERROR_WORDS = re.compile(rf"\b{ERROR_METRIC}\b", re.I)
TURBULENCE = r"(?:ambient )?(?:turbulence intensity|TI)"
DOI_PREFIX = re.compile(
    rf"^(?:in|according to|from|for) (?:the (?:study|paper|article) )?"
    rf"(?:DOI(?:\s*:\s*|\s+))?(?:https?://(?:dx\.)?doi\.org/)?{re.escape(DOI)}"
    r"(?:\s*[,;:]\s*|\s+)",
    re.I,
)

RELATIONS = {
    "<": "<", "below": "<", "under": "<", "less than": "<",
    "<=": "<=", "≤": "<=", "at most": "<=", "no more than": "<=", "less than or equal to": "<=",
    ">": ">", "above": ">", "over": ">", "greater than": ">", "more than": ">",
    ">=": ">=", "≥": ">=", "at least": ">=", "greater than or equal to": ">=",
    "=": "=", "==": "=", "equal to": "=", "exactly": "=",
}
COMPARISON = "|".join(re.escape(op) for op in sorted(RELATIONS, key=len, reverse=True))
REPORT_QUERY = (
    rf"(?P<outcome>(?:the )?(?:reported )?(?:average )?"
    rf"(?:{ERROR_METRIC} (?:of|for) {OUTCOME}|{OUTCOME}(?:['’]s)? (?:average )?{ERROR_METRIC}))"
)
THRESHOLD = rf"(?:is |was |to be )?(?P<op>{COMPARISON})\s*(?P<threshold>{NUMBER})\s*(?:rotor[- ]diameters?|(?-i:D))"
CONDITION = (
    rf"(?:at|for|under|with) (?:(?P<ti_first>{NUMBER})\s*(?:%|percent) {TURBULENCE}"
    rf"|(?:an? )?{TURBULENCE} (?:of )?(?P<ti_last>{NUMBER})\s*(?:%|percent))"
)
QUESTION_LEAD = r"(?:(?:is|was|does (?:the (?:study|paper|article) )?report(?: that)?)\s+)?"
QUESTIONS = tuple(re.compile(f"^{pattern}$", re.I) for pattern in (
    rf"{QUESTION_LEAD}{REPORT_QUERY} {THRESHOLD} {CONDITION}",
    rf"{QUESTION_LEAD}{REPORT_QUERY} {CONDITION} {THRESHOLD}",
    rf"{CONDITION},? {QUESTION_LEAD}{REPORT_QUERY} {THRESHOLD}",
))

ORDERED_REPORT = re.compile(
    rf"\b(?P<metric>{OUTCOME}) reports an average RMSE of "
    rf"(?P<first>{NUMBER}) and (?P<second>{NUMBER}) D for "
    r"(?:Iamb|ambient turbulence intensity) of "
    rf"(?P<first_ti>{NUMBER})\s*% and (?P<second_ti>{NUMBER})\s*%, respectively(?=[.;]|$)",
    re.I,
)
YAW_EXCLUSION = re.compile(r"\bturbine yaw offsets are also not considered in this work\.", re.I)


@dataclass(frozen=True)
class ThresholdQuestion:
    metric: str
    intensity: Decimal
    relation: str
    threshold: Decimal


def should_route(hypothesis: str) -> bool:
    """Keep extra qualifiers on the named path so they cannot become a guess."""
    text = " ".join(hypothesis.split())
    return bool(OUTCOME_WORDS.search(text) and ERROR_WORDS.search(text))


def _decimal(token: str) -> Decimal:
    return Decimal(token.replace("−", "-"))


def _metric(token: str) -> str:
    return token.casefold().replace("center", "centre").replace("lateral-border", "lateral border")


def _question(hypothesis: str) -> ThresholdQuestion | None:
    text = DOI_PREFIX.sub("", " ".join(hypothesis.split()), count=1).rstrip("?. ")
    for pattern in QUESTIONS:
        if not (match := pattern.fullmatch(text)):
            continue
        intensity = _decimal(match["ti_first"] or match["ti_last"])
        if not 0 <= intensity <= 100:
            return None
        metric = OUTCOME_WORDS.search(match["outcome"])
        assert metric is not None
        return ThresholdQuestion(_metric(metric[0]), intensity, RELATIONS[match["op"].casefold()], _decimal(match["threshold"]))
    return None


def _extract_spans(document: dict, anchor: str, pattern: re.Pattern[str]):
    for page in document.get("pages", ()):
        if page.get("source_url") != f"{ARTICLE}#{anchor}" or not page.get("locator"):
            continue
        for match in pattern.finditer(" ".join(page["text"].split())):
            quote = match[0]
            if len(quote) >= 26 and len(quote.split()) <= 25:
                yield match, PublisherSpan(quote, page["locator"], anchor)


def resolve(hypothesis: str, document: dict) -> PublisherResult:
    """Read one average RMSE and one explicitly paired percentage from Conclusions."""
    if re.search(r"\byaw\b", hypothesis, re.I):
        limits = [span for _, span in _extract_spans(document, LIMITATIONS, YAW_EXCLUSION)]
        if len(limits) == 1:
            return PublisherResult("The article excludes turbine yaw offsets. The requested comparison remains unresolved.", tuple(limits))
        return PublisherResult("The ordered report does not verify a turbine yaw condition.")

    if not (question := _question(hypothesis)):
        return PublisherResult("Use one wake-tracking metric, one ambient turbulence percentage, and one threshold in rotor diameters.")

    reports = [(match, span) for match, span in _extract_spans(document, CONCLUSIONS, ORDERED_REPORT)
               if _metric(match["metric"]) == question.metric]
    if len(reports) != 1:
        return PublisherResult("The publisher's Conclusions do not provide one verifiable ordered report for this metric.")

    match, citation = reports[0]
    pair = (_decimal(match["first_ti"]), _decimal(match["second_ti"]))
    values = (_decimal(match["first"]), _decimal(match["second"]))
    if pair[0] == pair[1] or any(not 0 <= condition <= 100 for condition in pair) or any(value < 0 for value in values):
        return PublisherResult("The published values could not be bound uniquely to valid turbulence conditions.")

    if question.intensity not in pair:
        return PublisherResult("The ordered report does not give an average RMSE at the requested turbulence intensity.", (citation,))

    observed = values[pair.index(question.intensity)]
    stance = comparison_stance(observed, question.relation, question.threshold)
    summary = (
        f"The article reports an average {question.metric} RMSE of {observed} rotor diameters at "
        f"{question.intensity}% ambient turbulence intensity. This {stance.lower()} the comparison "
        f"{question.relation} {question.threshold} rotor diameters."
    )
    return PublisherResult(summary, (citation,), stance)
