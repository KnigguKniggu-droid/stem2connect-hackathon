"""Bind the reported field and satellite soil-moisture errors in one HESS article."""

from dataclasses import dataclass
from decimal import Decimal
import re
import unicodedata

from .publisher_prose_types import PublisherResult, PublisherSpan, comparison_stance


DOI = "10.5194/hess-30-5999-2026"
ARTICLE = "https://hess.copernicus.org/articles/30/5999/2026/"
_LOCATOR_PREFIX = "Results › Soil-Moisture Estimation Performance › "
_NUMBER = r"(?:[0-9]{1,6}(?:\.[0-9]{1,9})?|\.[0-9]{1,9})"
_UNIT = r"m\^?3(?:\s*/\s*m\^?3|\s+[·⋅]?\s*m\^?[−-]3)\b"
_RANGE = rf"(?P<low>{_NUMBER})\s*(?:[–−-]|\bto\b)\s*(?P<high>{_NUMBER})\s*mm\b"
_MOISTURE = r"\bsoil[- ]\s*moisture\b"
_RMSE = r"(?:\brmse\b|\broot[- ]mean[- ]square[- ]error\b)"
_MODEL = r"multi[- ]objective (?:calibrated )?(?:model|calibration)"
_SUBJECT = (
    rf"(?:the )?(?:{_MODEL}(?:'s)? (?:(?P<phase>field[- ]scale|satellite|calibration[- ]scale) )?{_MOISTURE} {_RMSE}"
    rf"|{_MOISTURE} {_RMSE} (?:of|for) (?:the )?{_MODEL})"
)
_RELATIONS = {
    "less than or equal to": "<=", "greater than or equal to": ">=", "at most": "<=", "at least": ">=",
    "less than": "<", "below": "<", "under": "<", "greater than": ">", "above": ">", "over": ">",
    "equal to": "=", "<=": "<=", ">=": ">=", "≤": "<=", "≥": ">=", "<": "<", ">": ">", "=": "=",
}
_RELATION = "|".join(re.escape(item) for item in _RELATIONS)
_COMPARISON = rf"(?P<relation>{_RELATION})\s*(?P<threshold>[+−-]?{_NUMBER})\s*{_UNIT}"
_QUERY_AFTER = re.compile(rf"(?:was |is )?{_SUBJECT} (?:was |is )?{_COMPARISON} (?P<scope>.+)")
_QUERY_BEFORE = re.compile(rf"(?:was |is )?{_SUBJECT} (?P<scope>.+?) (?:was |is )?{_COMPARISON}")
_DOI_REF = rf"(?:doi\s*:?\s*)?(?:https?://(?:dx\.)?doi\.org/)?{re.escape(DOI)}"
_PREFIX = re.compile(rf"^(?:in|for|according to) (?:the paper (?:with|at) )?{_DOI_REF}\s*[:,]\s*")
_SUFFIX = re.compile(rf"\s*\({_DOI_REF}\)\s*$")
_TARGET = r"(?:when evaluated against|evaluated against|against|for|in|using|on) "
_FIELD_SCOPE = re.compile(
    rf"{_TARGET}(?:an? |the )?(?:separately evaluated )?(?:field[- ]scale )?(?:in[- ]situ )?"
    rf"{_RANGE} (?:field[- ]scale )?(?:in[- ]situ )?(?:{_MOISTURE} )?"
    r"(?:field )?(?:composite )?(?:measurements|layer|depth(?: interval)?|evaluation|composite)"
)
_SATELLITE_SCOPE = re.compile(
    rf"{_TARGET}(?:the )?(?:bias[- ]corrected downscaled|downscaled(?: and)? bias[- ]corrected) "
    rf"satellite(?: {_MOISTURE})? calibration target"
)
_FIELD_TARGET_SWITCH = re.compile(r"\bsatellite\b|\bcalibration target\b", re.I)
_SATELLITE_TARGET_SWITCH = re.compile(r"\bfield[- ]scale\b|\bin[- ]situ\b", re.I)
_DEPTH_MENTION = re.compile(_RANGE)
_MISSING = "This article comparison requires one explicit multi-objective soil-moisture RMSE threshold and one field depth or satellite target."
_UNVERIFIED = "The requested multi-objective soil-moisture RMSE could not be verified for this scope."


@dataclass(frozen=True)
class _Section:
    name: str
    anchor: str
    scope: re.Pattern[str]
    result: re.Pattern[str]


_FIELD = _Section(
    "Field-Scale Soil-Moisture-In-Situ Evaluation",
    "Ch1.S3.SS3.SSS2",
    re.compile(rf"Independent field-scale evaluation using in-situ {_MOISTURE} measurements \({_RANGE}\)", re.I),
    re.compile(
        rf"(?<=[.!?]) (?P<quote>The multi-objective calibrated model reduced RMSE from {_NUMBER} {_UNIT} "
        rf"in the streamflow calibration to (?P<value>{_NUMBER}) {_UNIT})(?= and reduced PBIAS\b)",
        re.I,
    ),
)
_SATELLITE = _Section(
    "Calibration-Scale Soil-Moisture (Satellite)",
    "Ch1.S3.SS3.SSS1",
    re.compile(rf"When evaluated against the bias[- ]corrected downscaled {_MOISTURE} calibration target\b", re.I),
    re.compile(
        rf"(?<=[.!?]) (?P<quote>The multi-objective calibration produced similar RMSE "
        rf"\((?P<value>{_NUMBER}) {_UNIT}\))(?= and R2\b)",
        re.I,
    ),
)


def should_route(hypothesis: str) -> bool:
    """Leave unrelated measures to the ordinary pathway."""
    return bool(re.search(_MOISTURE, hypothesis, re.I) and re.search(_RMSE, hypothesis, re.I))


def _depth(match: re.Match[str]) -> tuple[Decimal, Decimal]:
    return Decimal(match["low"]), Decimal(match["high"])


def _query(hypothesis: str) -> tuple[_Section, tuple[Decimal, Decimal] | None, str, Decimal] | None:
    text = " ".join(unicodedata.normalize("NFKC", hypothesis).replace("’", "'").casefold().split()).rstrip("?.")
    text = _SUFFIX.sub("", _PREFIX.sub("", text, count=1), count=1)
    match = _QUERY_AFTER.fullmatch(text) or _QUERY_BEFORE.fullmatch(text)
    if match is None:
        return None
    phase = (match["phase"] or "").replace("-", " ")
    relation = _RELATIONS[match["relation"]]
    threshold = Decimal(match["threshold"].replace("−", "-"))
    if field := _FIELD_SCOPE.fullmatch(match["scope"]):
        low, high = _depth(field)
        if low < high and phase in {"", "field scale"}:
            return _FIELD, (low, high), relation, threshold
    if _SATELLITE_SCOPE.fullmatch(match["scope"]) and phase in {"", "satellite", "calibration scale"}:
        return _SATELLITE, None, relation, threshold
    return None


def _scoped_paragraphs(document: dict, section: _Section):
    locator = _LOCATOR_PREFIX + section.name
    part = re.compile(rf"{re.escape(locator)}(?: · part [1-9][0-9]*)?")
    source_url = f"{ARTICLE}#{section.anchor}"
    for page in document.get("pages", []):
        if page.get("source_url") != source_url or not part.fullmatch(page.get("locator") or ""):
            continue
        for text in page.get("text", "").split("\n\n"):
            paragraph = " ".join(text.split())
            if scope := section.scope.match(paragraph):
                yield paragraph, scope, page["locator"]


def resolve(hypothesis: str, document: dict) -> PublisherResult:
    """Select one scoped threshold from the official, DOI-validated article prose."""
    query = _query(hypothesis)
    if query is None:
        return PublisherResult(_MISSING)
    if document.get("doi", DOI) != DOI:
        return PublisherResult(_UNVERIFIED)
    section, requested_depth, relation, threshold = query
    choices = list(_scoped_paragraphs(document, section))
    if len(choices) != 1:
        return PublisherResult(_UNVERIFIED)
    paragraph, scope, locator = choices[0]
    context = PublisherSpan(scope[0], locator, section.anchor)
    if requested_depth is not None:
        reported_depth = _depth(scope)
        start, end = reported_depth
        setting = f"the {start}–{end} mm in-situ field composite"
        if requested_depth != reported_depth:
            return PublisherResult(f"The verified field evaluation covers {setting}. It does not establish a separate result for the requested layer.", (context,))
    else:
        setting = "the bias-corrected downscaled satellite calibration target"
    results = list(section.result.finditer(paragraph, scope.end()))
    if len(results) != 1:
        return PublisherResult(_UNVERIFIED, (context,))
    result = results[0]
    preceding = paragraph[scope.end():result.start("quote")]
    target_switch = _FIELD_TARGET_SWITCH if section is _FIELD else _SATELLITE_TARGET_SWITCH
    if target_switch.search(preceding) or _DEPTH_MENTION.search(preceding):
        return PublisherResult(_UNVERIFIED, (context,))
    value = Decimal(result["value"])
    observed = PublisherSpan(result["quote"], locator, section.anchor)
    summary = f"The article reports a multi-objective soil-moisture RMSE of {value} m³/m³ for {setting}."
    return PublisherResult(summary, (observed, context), comparison_stance(value, relation, threshold))
