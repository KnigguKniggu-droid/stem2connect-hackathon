"""Verify named percentage results from a JATS article's original table cells."""

import operator
import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from typing import Literal
from xml.etree import ElementTree

from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException

from .fetcher import normalize_doi
from .named_percentage import WIDTH_ERROR_METRIC, NamedPercentageRequest, named_percentage_request
from .scoped_units import convert_scoped_unit


_COMPARISONS = {
    "below": operator.lt, "at most": operator.le, "exactly": operator.eq,
    "at least": operator.ge, "above": operator.gt,
}
_MEASUREMENT = re.compile(r"(?P<symbol>[a-z])\s*\((?P<unit>[a-zμ]+)\)", re.I)
_PARAMETER = re.compile(r"(?P<symbol>[a-z])\s*=\s*(?P<value>[+-]?[0-9]{1,12}(?:\.[0-9]{1,12})?)", re.I)
_COUNT = re.compile(r"[0-9]{1,12}")
_ROW_NUMBER = re.compile(r"[0-9]{1,12}(?:\.[0-9]{1,12})?")
_SIGNED_CELL = re.compile(r"[+\-−]?[0-9]{1,12}(?:\.[0-9]{1,12})?")
_WIDTH_HEADER = re.compile(r"(?P<target>[a-z][a-z -]*) width \((?P<unit>[a-zμ]+)\)", re.I)
_WIDTH_SECTION = re.compile(r"(?:[0-9.]+\s+)?width (?:calculation|estimation)", re.I)
_DIMENSION = re.compile(r"(?P<target>[a-z][a-z -]*) (?:width|height|length|diameter|thickness|depth)")
_ELEMENT_ID = re.compile(r"[A-Za-z][A-Za-z0-9._-]{0,120}")
_MATH = "{http://www.w3.org/1998/Math/MathML}"


@dataclass(frozen=True)
class ComputedPercentageTableProof:
    doi: str
    pmcid: str
    version: str
    table_id: str
    locator: str
    url: str
    row_header: str
    row_value: str
    column_header: str
    denominator_header: str
    hits: int
    measurements: int
    stance: Literal["SUPPORTS", "REFUTES"]
    evidence_type: Literal["computed_from_table"] = "computed_from_table"

    @property
    def percentage(self) -> Fraction:
        return Fraction(100 * self.hits, self.measurements)


@dataclass(frozen=True)
class ReportedPercentageTableProof:
    doi: str
    pmcid: str
    version: str
    table_id: str
    locator: str
    url: str
    row_header: str
    row_value: str
    column_header: str
    metric_header: str
    value: str
    unit: Literal["%"]
    stance: Literal["SUPPORTS", "REFUTES"]


def _has_length_scope(request: NamedPercentageRequest) -> bool:
    scope = request.scope
    return scope.condition[0] == "unit" and scope.condition[2] == "m" and bool(scope.physical_target)


def supports_detection_table(request: NamedPercentageRequest) -> bool:
    scope = request.scope
    return _has_length_scope(request) and (
        scope.metric == ("detection", "probability")
        or (scope.metric == ("probability",) and "detecting" in scope.qualifiers)
    )


def supports_percentage_table(request: NamedPercentageRequest) -> bool:
    return supports_detection_table(request) or (_has_length_scope(request) and request.scope.metric == WIDTH_ERROR_METRIC)


def _content(node: ElementTree.Element, normalize: Callable[[str], str]) -> str:
    # JATS <break/> may sit between two words without surrounding whitespace.
    parts = [node.text or ""]
    for child in node:
        parts.append(" " if child.tag == "break" else _content(child, normalize))
        parts.append(child.tail or "")
    return normalize("".join(parts))


def _article_id(article: ElementTree.Element, kind: str) -> str:
    ids = {
        (node.text or "").strip() for node in article.findall("./front/article-meta/article-id")
        if node.get("pub-id-type", "").casefold() == kind
    }
    return next(iter(ids)) if len(ids) == 1 else ""


def _singular_words(words: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(word[:-1] if word.endswith("s") and not word.endswith("ss") else word for word in words)


def _row_scope(
    article: ElementTree.Element, section: ElementTree.Element, request: NamedPercentageRequest,
    dimension: str, normalize: Callable[[str], str],
) -> bool:
    scope = request.scope
    measurement = _DIMENSION.fullmatch(dimension)
    if not measurement or not scope.physical_target:
        return False
    target = _singular_words(scope.physical_target)
    if _singular_words(tuple(measurement["target"].split())) != target[-1:]:
        return False
    heading = article.find("./front/article-meta/title-group/article-title")
    if len(target) > 1:
        if heading is None:
            return False
        heading_words = _singular_words(tuple(re.findall(r"[a-z]+", _content(heading, normalize).casefold())))
        if not any(heading_words[i:i + len(target)] == target for i in range(len(heading_words))):
            return False
    method = scope.method
    method_words = set(method.split())
    if scope.qualifiers - set(scope.physical_target) - {"detecting"} != method_words:
        return False
    if not method:
        return True
    body = article.find("./body")
    if body is None:
        return False
    phrase = re.escape(method)
    symbol = re.escape(scope.parameter[0])
    names = {method}
    for paragraph in body.iter("p"):
        matches = re.finditer(rf"\b{phrase}\s*\(([A-Za-z][A-Za-z0-9]{{1,9}})\)", _content(paragraph, normalize), re.I)
        names.update(match[1].casefold() for match in matches)
    match_method = "|".join(re.escape(name) for name in sorted(names))
    return any(
        re.search(rf"\bvalues? of {symbol} (?:are|were) used for the (?:{match_method}) calculation\b",
                  _content(paragraph, normalize).casefold())
        for paragraph in section.findall("./p")
    )


def _defines_detection_rate(section: ElementTree.Element, normalize: Callable[[str], str]) -> bool:
    heading = section.find("title")
    if heading is None or not re.fullmatch(
        r"(?:[0-9.]+\s+)?(?:probability of detection|detection probability)", _content(heading, normalize), re.I,
    ) or len(section.findall("./p/disp-formula")) != 1:
        return False
    definitions = []
    for row in section.findall(f"./p/disp-formula/{_MATH}math//{_MATH}mrow"):
        if len(row) < 3 or row[-1].tag != f"{_MATH}mfrac" or len(row[-1]) != 2:
            continue
        lhs = "".join("".join(node.itertext()).strip() for node in row[:-1]).casefold()
        if lhs == "pod=":
            definitions.append(tuple("".join(child.itertext()).strip().casefold() for child in row[-1]))
    return definitions == [("hit", "hit+miss")]


def _ordinary_cells(cells: list[ElementTree.Element], tag: str) -> bool:
    return all(cell.tag == tag and cell.get("rowspan", "1") == "1" and cell.get("colspan", "1") == "1" for cell in cells)


def _parameter_column(headers: list[str], symbol: str, target: Decimal) -> int | None:
    parameters = [_PARAMETER.fullmatch(text) for text in headers]
    if any(not match or match["symbol"].casefold() != symbol for match in parameters):
        return None
    values = [Decimal(match["value"]) for match in parameters]
    return values.index(target) if len(set(values)) == len(values) and target in values else None


def _table_counts(
    table: ElementTree.Element, article: ElementTree.Element, section: ElementTree.Element,
    reference: str, request: NamedPercentageRequest, normalize: Callable[[str], str],
) -> tuple[tuple[str, str, str, str], int, int] | None:
    heads = table.findall("./thead/tr")
    if len(heads) != 2:
        return None
    groups, columns = list(heads[0]), list(heads[1])
    if len(groups) != 3 or len(columns) < 3 or not _ordinary_cells(groups[:2] + columns, "th"):
        return None
    hit_group = groups[2]
    if hit_group.tag != "th" or hit_group.get("rowspan", "1") != "1" or hit_group.get("colspan") != str(len(columns) - 2):
        return None
    dimension, total_head, hit_head = (_content(cell, normalize).casefold() for cell in groups)
    width_header, count_header, *parameter_headers = (_content(cell, normalize) for cell in columns)
    scope = request.scope
    symbol, parameter_value = scope.parameter
    width = _MEASUREMENT.fullmatch(width_header)
    count_symbol = count_header.casefold()
    if (
        not width or not re.fullmatch("[a-z]", count_symbol)
        or total_head != "number of measurements" or hit_head != f"number of hits for different {symbol} values"
        or not _row_scope(article, section, request, dimension, normalize)
    ):
        return None
    target_width = convert_scoped_unit(scope.condition[3], scope.condition[2], width["unit"].casefold())
    if target_width is None:
        return None
    row_symbol = width["symbol"].casefold()
    definition = (
        f"where {row_symbol} corresponds to the actual {dimension}, "
        f"and {count_symbol} is the number of measurements performed for the corresponding {dimension}."
    )
    if definition not in reference:
        return None
    column = _parameter_column(parameter_headers, symbol, parameter_value)
    if column is None:
        return None
    bodies = table.findall("./tbody")
    if len(bodies) != 1 or any(row.tag != "tr" for row in bodies[0]):
        return None
    match = None
    for row in bodies[0]:
        cells = list(row)
        if len(cells) != len(columns) or not _ordinary_cells(cells, "td"):
            return None
        measure, total, *hit_cells = (_content(cell, normalize) for cell in cells)
        if not _ROW_NUMBER.fullmatch(measure) or not all(_COUNT.fullmatch(cell) for cell in (total, *hit_cells)):
            return None
        denominator, numerator = int(total), int(hit_cells[column])
        if not denominator or any(int(cell) > denominator for cell in hit_cells):
            return None
        if Decimal(measure) == target_width:
            if match is not None:
                return None
            match = ((width_header, measure, parameter_headers[column], count_header), numerator, denominator)
    return match


def _width_error_cell(
    table: ElementTree.Element, article: ElementTree.Element, section: ElementTree.Element,
    reference: str, label: str, request: NamedPercentageRequest, normalize: Callable[[str], str],
) -> tuple[str, str, str, str, str] | None:
    title = section.find("title")
    heads = table.findall("./thead/tr")
    if title is None or not _WIDTH_SECTION.fullmatch(_content(title, normalize)) or len(heads) != 2:
        return None
    groups, settings = list(heads[0]), list(heads[1])
    if len(groups) != 3 or not settings or not _ordinary_cells(settings, "th"):
        return None
    length, pixels, outcome = groups
    if (
        any(cell.tag != "th" or cell.get("rowspan") != "2" or cell.get("colspan", "1") != "1"
            for cell in (length, pixels))
        or outcome.tag != "th" or outcome.get("rowspan", "1") != "1"
        or outcome.get("colspan", "1") != str(len(settings))
    ):
        return None
    row_header, pixel_header, metric_header = (_content(cell, normalize) for cell in groups)
    width = _WIDTH_HEADER.fullmatch(row_header)
    if width is None or metric_header.casefold() != "mean error (%)":
        return None
    target = width["target"].casefold()
    dimension = f"{target} width"
    if pixel_header.casefold() != f"{dimension} (pixels)" or not _row_scope(article, section, request, dimension, normalize):
        return None
    scope = request.scope
    symbol, parameter = scope.parameter
    measured = convert_scoped_unit(scope.condition[3], scope.condition[2], width["unit"].casefold())
    parameter_headers = [_content(cell, normalize) for cell in settings]
    column = _parameter_column(parameter_headers, symbol, parameter)
    if measured is None or column is None:
        return None
    # The reference must bind the error to actual versus estimated widths and group means by both axes.
    comparison = r"\bactual (?:values of width|width values) (?:were|are) compared (?:with|to) the estimations\b"
    mean = (
        rf"\berror (?:was|is) calculated for each case and (?:the )?mean values (?:were|are) determined "
        rf"for each {re.escape(target)} (?:size|width) and each {re.escape(symbol)} value; "
        rf"these are presented in {re.escape(label.casefold())}\b"
    )
    if not re.search(comparison, reference) or not re.search(mean, reference):
        return None
    bodies = table.findall("./tbody")
    if len(bodies) != 1 or any(row.tag != "tr" for row in bodies[0]):
        return None
    matches = []
    for row in bodies[0]:
        cells = list(row)
        if len(cells) != len(settings) + 2 or not _ordinary_cells(cells, "td"):
            return None
        width_value, pixel_value, *percentages = (_content(cell, normalize) for cell in cells)
        if (
            not _ROW_NUMBER.fullmatch(width_value) or not _COUNT.fullmatch(pixel_value)
            or not all(_SIGNED_CELL.fullmatch(value) for value in percentages)
        ):
            return None
        if Decimal(width_value) == measured:
            matches.append((row_header, width_value, parameter_headers[column], metric_header, percentages[column]))
    return matches[0] if len(matches) == 1 else None


def prove_named_percentage_table(
    data: bytes, hypothesis: str, *, normalize: Callable[[str], str],
) -> ComputedPercentageTableProof | ReportedPercentageTableProof | None:
    """Match a single DOI, definition, parameter column and measurement row."""
    request = named_percentage_request(hypothesis, normalize=normalize)
    if not request or not supports_percentage_table(request):
        return None
    detection = supports_detection_table(request)
    try:
        article = fromstring(data)
    except (ElementTree.ParseError, DefusedXmlException):
        return None
    pmcid = _article_id(article, "pmcid")
    version = _article_id(article, "pmcid-ver")
    if (
        article.tag != "article" or normalize_doi(_article_id(article, "doi")) != request.doi
        or not re.fullmatch(r"PMC[1-9][0-9]+", pmcid) or not re.fullmatch(rf"{pmcid}\.[1-9][0-9]*", version)
    ):
        return None
    matches = []
    wrappers = article.findall("./floats-group/table-wrap") + article.findall("./body//table-wrap")
    ids = [wrapper.get("id", "") for wrapper in wrappers]
    for wrapper, table_id in zip(wrappers, ids, strict=True):
        tables = wrapper.findall("./table")
        label = wrapper.findtext("label", "").strip()
        if (
            len(tables) != 1 or ids.count(table_id) != 1 or not _ELEMENT_ID.fullmatch(table_id)
            or not re.fullmatch(r"Table [1-9][0-9]*", label, re.I)
        ):
            continue
        references = [
            (section, _content(paragraph, normalize).casefold()) for section in article.findall("./body//sec")
            for paragraph in section.findall("./p")
            if any(
                ref.get("ref-type") == "table" and ref.get("rid") == table_id
                and (detection or _content(ref, normalize).casefold() == label.casefold())
                for ref in paragraph.iter("xref")
            )
        ]
        sections = {section for section, _ in references}
        if len(sections) != 1:
            continue
        section = sections.pop()
        if detection and not _defines_detection_rate(section, normalize):
            continue
        for _, reference in references:
            relation = _COMPARISONS[request.threshold.relation.value]
            url = f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/#{table_id}"
            if not detection:
                cells = _width_error_cell(tables[0], article, section, reference, label, request, normalize)
                if cells is not None:
                    row_header, row_value, column_header, metric_header, raw = cells
                    value = Decimal(raw.replace("−", "-"))
                    stance = "SUPPORTS" if relation(value, request.threshold.value) else "REFUTES"
                    locator = f"{_content(section.find('title'), normalize)} › {label}"
                    matches.append(ReportedPercentageTableProof(
                        request.doi, pmcid, version, table_id, locator, url,
                        row_header, row_value, column_header, metric_header, raw, "%", stance,
                    ))
                continue
            counts = _table_counts(tables[0], article, section, reference, request, normalize)
            if counts is None:
                continue
            headers, hits, measurements = counts
            stance = "SUPPORTS" if relation(Fraction(100 * hits, measurements), Fraction(request.threshold.value)) else "REFUTES"
            locator = f"{_content(section.find('title'), normalize)} › {label}"
            matches.append(ComputedPercentageTableProof(
                request.doi, pmcid, version, table_id, locator, url, *headers, hits, measurements, stance,
            ))
    return matches[0] if len(matches) == 1 else None
