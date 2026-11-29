"""Bind explicit long-context mean-accuracy claims to original HTML table cells."""

import operator
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal
from html.parser import HTMLParser
from typing import Literal


_BENCHMARK = r"[A-Za-z][A-Za-z0-9_-]{0,63}"
_CONTEXT = r"[1-9][0-9]{0,5}\s*[km]"
_NUMBER = r"[0-9]{1,3}(?:\.[0-9]{1,12})?"
_COMPARISONS = {
    "<": (operator.lt, ("below", "less than", "lower than", "under")),
    "<=": (operator.le, ("at most", "no more than", "less than or equal to", "≤")),
    "=": (operator.eq, ("equal to", "exactly")),
    ">=": (operator.ge, ("at least", "no less than", "greater than or equal to", "≥")),
    ">": (operator.gt, ("greater than", "higher than", "above", "exceed", "exceeds")),
}
_OPERATOR = {name: symbol for symbol, (_, aliases) in _COMPARISONS.items() for name in (symbol, *aliases)}
_OPERATORS = "|".join(map(re.escape, sorted(_OPERATOR, key=len, reverse=True)))
_REFERENCE = r"(?:arxiv\s*:\s*|https://arxiv\.org/(?:abs|pdf|html)/|(?:doi\s*:?\s+|https://doi\.org/)?10\.48550/arxiv\.)[\w./-]{1,90}"
_CLAIM = re.compile(
    rf"(?:in|according to) table (?P<table>[1-9][0-9]{{0,5}}) of (?P<benchmark>{_BENCHMARK})"
    rf"(?:\s*\({_REFERENCE}(?:\s*[,;]\s*{_REFERENCE}){{0,2}}\))?\s*,\s*"
    rf"(?:(?P<question>is|was|did) )?(?P<model>[\w][\w .+/()\-:]{{0,118}}?)'s (?:mean|average) accuracy"
    rf" (?:across|over) (?:(?:all|the) )?(?P<task_count>[1-9][0-9]{{0,4}}) (?P<task_benchmark>{_BENCHMARK}) tasks"
    rf" at (?:a context length of )?(?P<context>{_CONTEXT}) tokens?\s*"
    rf"(?:(?P<verb>is|was) )?(?P<comparison>{_OPERATORS})\s*(?P<threshold>{_NUMBER})\s*(?:%|percent)[.?]?",
    re.IGNORECASE,
)
_METRIC = r"(?:Long Context Performance|Mean Accuracy|Average Accuracy)\s*\(%\)"
_CAPTION = re.compile(
    rf"Table (?P<table>[1-9][0-9]{{0,5}})\s*[:.]\s*(?P<metric>{_METRIC})"
    rf"(?: of (?:the )?selected models)?(?: evaluated at (?:context )?lengths? from {_CONTEXT} to {_CONTEXT})?\.\s*"
    rf"Each score is computed by averaging accuracy of (?:the )?(?P<task_count>[1-9][0-9]{{0,4}}) tasks in (?P<benchmark>{_BENCHMARK})\.",
    re.IGNORECASE,
)
_METRIC_HEADER = re.compile(_METRIC, re.IGNORECASE)
_CONTEXT_HEADER = re.compile(rf"(?P<context>{_CONTEXT})(?: tokens?)?", re.IGNORECASE)
_PERCENTAGE = re.compile(_NUMBER)
_TABLE_ANCHOR = re.compile(r"(?:(?:S{1,3}x?|A)[1-9][0-9]*\.){0,8}T(?P<table>[1-9][0-9]{0,5})")
_SPAN_SIZE = re.compile(r"[1-9][0-9]?")
_VOID_TAGS = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})
_TEXT_BREAKS = frozenset({"br", "div", "p", "table", "thead", "tbody", "tr", "th", "td"})
_HIDDEN_STYLE = re.compile(r"(?:\bdisplay\s*:\s*none|\bvisibility\s*:\s*hidden)\b", re.IGNORECASE)
_PUNCTUATION = str.maketrans({"’": "'", "‘": "'", "–": "-", "−": "-", "‑": "-"})
_ROW_HEADERS = {"model", "models"}
_MAX_HTML_LENGTH = 8_000_000
_MAX_FIGURE_NODES = 10_000
_MAX_FIGURE_DEPTH = 64
_MAX_COLUMNS = 64

TableStance = Literal["SUPPORTS", "REFUTES"]


def _space(text: str) -> str:
    return " ".join(text.split())


def _scope(text: str) -> str:
    return _space(unicodedata.normalize("NFKC", text).translate(_PUNCTUATION)).casefold()


def _context(text: str) -> str:
    match = _CONTEXT_HEADER.fullmatch(text)
    return "".join(match["context"].casefold().split()) if match else ""


def _percent(value: str) -> Decimal | None:
    if not _PERCENTAGE.fullmatch(value):
        return None
    number = Decimal(value)
    return number if Decimal(0) <= number <= Decimal(100) else None


@dataclass(frozen=True)
class ArxivTableRequest:
    table_number: int
    model: str
    context_length: str
    benchmark: str
    task_count: int
    comparison: str
    threshold: Decimal

    def compare(self, value: Decimal) -> TableStance:
        comparison, _ = _COMPARISONS[self.comparison]
        return "SUPPORTS" if comparison(value, self.threshold) else "REFUTES"

    def matches_cell(
        self, *, locator: str, row_header: str, row_value: str, column_header: str,
        metric_header: str, value: str, stance: str,
    ) -> bool:
        number = _percent(value)
        return (
            locator == f"Table {self.table_number}" and _scope(row_header) in _ROW_HEADERS
            and _scope(row_value) == self.model and _context(column_header) == self.context_length
            and _METRIC_HEADER.fullmatch(metric_header) is not None
            and number is not None and stance == self.compare(number)
        )


@dataclass(frozen=True)
class ArxivTableResult:
    table_anchor: str
    value: str
    metric_header: str
    row_header: str
    row_value: str
    column_header: str
    locator: str
    stance: TableStance


def arxiv_table_request(hypothesis: str) -> ArxivTableRequest | None:
    match = _CLAIM.fullmatch(_space(unicodedata.normalize("NFKC", hypothesis).translate(_PUNCTUATION)))
    if not match or match["benchmark"].casefold() != match["task_benchmark"].casefold():
        return None
    comparison = match["comparison"].casefold()
    if match["question"] and match["verb"]:
        return None
    if not (match["question"] or match["verb"] or comparison in {"exceeds", "<", "<=", "≤", "=", ">=", "≥", ">"}):
        return None
    if match["question"] and match["question"].casefold() == "did" and comparison != "exceed":
        return None
    if comparison == "exceed" and not (match["question"] and match["question"].casefold() == "did"):
        return None
    threshold = _percent(match["threshold"])
    if threshold is None:
        return None
    return ArxivTableRequest(
        table_number=int(match["table"]), model=_scope(match["model"]), context_length=_context(match["context"]),
        benchmark=match["benchmark"].casefold(), task_count=int(match["task_count"]),
        comparison=_OPERATOR[comparison], threshold=threshold,
    )


@dataclass(slots=True)
class _Node:
    tag: str
    attrs: dict[str, str | None]
    parts: list["_Node | str"] = field(default_factory=list)

    @property
    def children(self) -> list["_Node"]:
        return [part for part in self.parts if isinstance(part, _Node)]


class _FigureParser(HTMLParser):
    """Keep only the requested LaTeXML figure; retain cell nesting and spans."""

    def __init__(self, table_number: int):
        super().__init__(convert_charrefs=True)
        self.table_number = table_number
        self.figure: _Node | None = None
        self.stack: list[_Node] = []
        self.anchors_seen = 0
        self.nodes = 0
        self.valid = True

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if not self.valid:
            return
        values = dict(attrs)
        if self.stack and len(values) != len(attrs):
            self.valid = False
            return
        for key, value in attrs:
            if key != "id" or not value or len(value) > 120:
                continue
            match = _TABLE_ANCHOR.fullmatch(value)
            if match and int(match["table"]) == self.table_number:
                self.anchors_seen += 1
                if self.anchors_seen > 1:
                    self.valid = False
                    return
                if (
                    tag == "figure" and not self.stack and len(values) == len(attrs)
                    and "ltx_table" in (values.get("class") or "").split()
                ):
                    self.figure = _Node(tag, values)
                    self.stack.append(self.figure)
                    return
        if self.stack:
            self.nodes += 1
            if self.nodes > _MAX_FIGURE_NODES or len(self.stack) >= _MAX_FIGURE_DEPTH:
                self.valid = False
                return
            node = _Node(tag, values)
            self.stack[-1].parts.append(node)
            if tag not in _VOID_TAGS:
                self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in _VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if self.valid and self.stack:
            if self.stack[-1].tag != tag:
                self.valid = False
            else:
                self.stack.pop()

    def handle_data(self, data: str) -> None:
        if self.valid and self.stack:
            self.stack[-1].parts.append(data)


def _node_text(node: _Node) -> str:
    content = "".join(_node_text(part) if isinstance(part, _Node) else part for part in node.parts)
    return f" {content} " if node.tag in _TEXT_BREAKS else content


def _label(node: _Node) -> str:
    return _space(_node_text(node))


def _outer_tables(node: _Node, visible: bool = True) -> list[tuple[_Node, bool]]:
    visible = visible and _visible_node(node)
    if node.tag == "table":
        return [(node, visible)]
    return [table for child in node.children for table in _outer_tables(child, visible)]


def _visible_node(node: _Node) -> bool:
    return (
        node.tag not in {"script", "style", "template"} and "hidden" not in node.attrs
        and node.attrs.get("aria-hidden") != "true" and not _HIDDEN_STYLE.search(node.attrs.get("style") or "")
    )


def _visible_cell(node: _Node) -> bool:
    return (
        node.tag != "table" and _visible_node(node)
        and all(_visible_cell(child) for child in node.children)
    )


def _align_row(row: _Node, width: int) -> list[_Node] | None:
    cells = []
    for cell in row.children:
        span = cell.attrs.get("colspan", "1")
        if (
            cell.tag not in {"th", "td"} or cell.attrs.get("rowspan", "1") != "1"
            or not span or not _SPAN_SIZE.fullmatch(span) or len(cells) + int(span) > width
        ):
            return None
        cells.extend([cell] * int(span))
    return cells if len(cells) == width else None


def _exact_cell(cells: list[_Node], index: int) -> bool:
    cell = cells[index]
    return sum(candidate is cell for candidate in cells) == 1 and _visible_cell(cell)


def _table_result(table: _Node, request: ArxivTableRequest, anchor: str, metric: str) -> ArxivTableResult | None:
    heads = [node for node in table.children if node.tag == "thead"]
    bodies = [node for node in table.children if node.tag == "tbody"]
    if len(heads) != 1 or not bodies or any(node.tag not in {"thead", "tbody", "colgroup"} for node in table.children):
        return None
    sections = [*heads, *bodies]
    if not all(_visible_node(section) for section in sections):
        return None
    header_rows, *body_rows = [section.children for section in sections]
    if not header_rows or not all(row.tag == "tr" and _visible_node(row) for rows in (header_rows, *body_rows) for row in rows):
        return None
    headings = header_rows[0].children
    if not 1 <= len(headings) <= _MAX_COLUMNS or any(
        cell.tag != "th" or cell.attrs.get("rowspan", "1") != "1" or cell.attrs.get("colspan", "1") != "1"
        for cell in headings
    ):
        return None
    labels = [_label(cell) for cell in headings]
    model_columns = [index for index, label in enumerate(labels) if _scope(label) in _ROW_HEADERS]
    contexts = {index: context for index, label in enumerate(labels) if (context := _context(label))}
    score_columns = [index for index, context in contexts.items() if context == request.context_length]
    if len(model_columns) != 1 or len(score_columns) != 1 or len(set(contexts.values())) != len(contexts):
        return None
    model_index, score_index = model_columns[0], score_columns[0]
    if not (_visible_cell(headings[model_index]) and _visible_cell(headings[score_index])):
        return None
    reference_rows = [_align_row(row, len(headings)) for row in header_rows[1:]]
    # LaTeXML can group a numeric reference row inside the header section.
    # A textual grouping row adds metric semantics this verifier cannot recover.
    for reference in reference_rows:
        if reference is None:
            return None
        scores = [_label(reference[index]) for index in contexts if _label(reference[index])]
        if (
            not scores or any(_percent(score) is None for score in scores)
            or _scope(_label(reference[model_index])) == request.model
        ):
            return None
    matching = []
    for raw in (row for group in body_rows for row in group):
        row = _align_row(raw, len(headings))
        if row is None or not _exact_cell(row, model_index) or not _label(row[model_index]):
            return None
        if _scope(_label(row[model_index])) == request.model:
            matching.append(row)
    if len(matching) != 1 or not _exact_cell(matching[0], score_index):
        return None
    cell = _label(matching[0][score_index])
    score = _percent(cell)
    if score is None:
        return None
    return ArxivTableResult(
        table_anchor=anchor, value=cell, metric_header=metric, row_header=labels[model_index],
        row_value=_label(matching[0][model_index]), column_header=labels[score_index],
        locator=f"Table {request.table_number}", stance=request.compare(score),
    )


def arxiv_table_result(html: str, request: ArxivTableRequest) -> ArxivTableResult | None:
    if not html or len(html) > _MAX_HTML_LENGTH:
        return None
    parser = _FigureParser(request.table_number)
    try:
        parser.feed(html)
        parser.close()
    except (ValueError, AssertionError):
        return None
    figure = parser.figure
    if not parser.valid or parser.stack or parser.anchors_seen != 1 or figure is None:
        return None
    anchor = figure.attrs.get("id")
    captions = [node for node in figure.children if node.tag == "figcaption"]
    tables = _outer_tables(figure)
    if not anchor or len(captions) != 1 or not _visible_cell(captions[0]) or len(tables) != 1 or not tables[0][1]:
        return None
    caption = _CAPTION.match(_label(captions[0]))
    if not caption or (
        int(caption["table"]) != request.table_number or int(caption["task_count"]) != request.task_count
        or caption["benchmark"].casefold() != request.benchmark
    ):
        return None
    return _table_result(tables[0][0], request, anchor, caption["metric"])
