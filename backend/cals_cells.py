"""Read explicitly positioned CALS cells from a published JATS article."""

from dataclasses import dataclass
from xml.etree import ElementTree as ET

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException


CALS = "{http://docs.oasis-open.org/ns/oasis-exchange/table}"
MATH = "{http://www.w3.org/1998/Math/MathML}"


@dataclass(frozen=True)
class CalsCell:
    text: str
    column: int
    row: int
    source_id: str | None


@dataclass(frozen=True)
class CalsTable:
    table_id: str
    label: str
    caption: str
    headers: tuple[tuple[str, ...], ...]
    rows: dict[str, tuple[CalsCell, ...]]
    footnote: str = ""

    def cell(self, row_key: str, header_path: tuple[str, ...]) -> CalsCell | None:
        row = self.rows.get(row_key)
        if row is None or not header_path or header_path not in self.headers:
            return None
        return row[self.headers.index(header_path)]


def _text(element: ET.Element) -> str:
    return " ".join("".join(element.itertext()).split())


def _only(elements: list[ET.Element]) -> ET.Element:
    if len(elements) != 1:
        raise ValueError("Expected exactly one element")
    return elements[0]


def _columns(group: ET.Element) -> dict[str, int]:
    specs = group.findall(f"{CALS}colspec")
    width = int(group.attrib["cols"])
    columns = {spec.attrib["colname"]: int(spec.attrib["colnum"]) for spec in specs}
    if (
        not columns
        or not 1 <= width <= 64
        or len(columns) != len(specs)
        or len(columns) != width
        or "" in columns
        or set(columns.values()) != set(range(1, width + 1))
    ):
        raise ValueError("CALS column names and ordinals must be unique and complete")
    return columns


def _position_row(
    row: ET.Element, columns: dict[str, int], *, allow_header_spans: bool
) -> tuple[ET.Element, ...]:
    positioned: dict[int, ET.Element] = {}
    for entry in row:
        if (
            entry.tag != f"{CALS}entry"
            or entry.get("morerows", "0") != "0"
            or "spanname" in entry.attrib
        ):
            raise ValueError("Unsupported CALS row or span")
        span_refs = entry.attrib.keys() & {"namest", "nameend"}
        if "colname" in entry.attrib and not span_refs:
            first = last = columns[entry.attrib["colname"]]
        elif (
            allow_header_spans
            and "colname" not in entry.attrib
            and span_refs == {"namest", "nameend"}
        ):
            first = columns[entry.attrib["namest"]]
            last = columns[entry.attrib["nameend"]]
        else:
            raise ValueError("Missing or mixed CALS column references")
        if first > last:
            raise ValueError("Reversed CALS column span")
        for column in range(first, last + 1):
            if column in positioned:
                raise ValueError("Overlapping CALS column positions")
            positioned[column] = entry
    return tuple(positioned[column] for column in range(1, len(columns) + 1))


def _headers(head: list[ET.Element], columns: dict[str, int]) -> tuple[tuple[str, ...], ...]:
    if not 1 <= len(head) <= 8 or any(row.tag != f"{CALS}row" for row in head):
        raise ValueError("Missing or unsupported CALS header rows")
    tiers = [_position_row(row, columns, allow_header_spans=True) for row in head]
    headers = tuple(tuple(filter(None, map(_text, cells))) for cells in zip(*tiers))
    folded = [tuple(part.casefold() for part in path) for path in headers if path]
    if len(folded) != len(set(folded)):
        raise ValueError("Duplicate CALS header paths")
    return headers


def _source_id(entry: ET.Element) -> str | None:
    if entry.get("id"):
        return entry.get("id")
    formula_ids = [formula.attrib["id"] for formula in entry.iter(f"{MATH}math") if formula.get("id")]
    return formula_ids[0] if len(formula_ids) == 1 else None


def _rows(
    body: list[ET.Element], columns: dict[str, int], headers: tuple[tuple[str, ...], ...], *, first_row: int = 1,
) -> dict[str, tuple[CalsCell, ...]]:
    if not 1 <= len(body) <= 512:
        raise ValueError("Missing CALS data rows or too many rows")
    rows: dict[str, tuple[CalsCell, ...]] = {}
    seen_keys: set[str] = set()
    for row_number, row in enumerate(body, first_row):
        if row.tag != f"{CALS}row":
            raise ValueError("Unsupported CALS body row")
        entries = _position_row(row, columns, allow_header_spans=False)
        cells = tuple(
            CalsCell(_text(entry), column, row_number, _source_id(entry))
            for column, entry in enumerate(entries, 1)
        )
        row_key = cells[0].text
        if not row_key or row_key.casefold() in seen_keys:
            raise ValueError("Missing or duplicate CALS row key")
        if any(cell.text and not path for cell, path in zip(cells[1:], headers[1:])):
            raise ValueError("CALS value column lacks its header")
        rows[row_key] = cells
        seen_keys.add(row_key.casefold())
    return rows


def read_cals_table(
    xml_bytes: bytes, expected_doi: str, table_id: str, *, first_body_header: tuple[str, ...] = (),
) -> CalsTable | None:
    """Return a strict CALS table or ``None`` for ambiguous or unsupported layouts.

    Supported layouts use explicit columns and a single table group. The first
    column is the row key. Headers may span columns. Body and vertical spans
    require a separate reader. Missing data columns must be explicit blanks.
    A registered layout can supply the exact words of a header tier in the body.
    """
    if not expected_doi.strip() or not table_id.strip():
        return None
    try:
        article = ElementTree.fromstring(xml_bytes)
        if article.tag != "article":
            return None
        doi = _only(article.findall("./front/article-meta/article-id[@pub-id-type='doi']"))
        if _text(doi).casefold() != expected_doi.strip().casefold():
            return None
        wrap = _only([wrap for wrap in article.iter("table-wrap") if wrap.get("id") == table_id])
        label = _text(_only(wrap.findall("label")))
        caption = _text(_only(wrap.findall("caption")))
        table = _only(wrap.findall(f"{CALS}table"))
        group = _only(list(table))
        if not label or not caption or group.tag != f"{CALS}tgroup":
            return None
        if any(child.tag not in {f"{CALS}colspec", f"{CALS}thead", f"{CALS}tbody"} for child in group):
            return None
        columns = _columns(group)
        head = list(_only(group.findall(f"{CALS}thead")))
        body = list(_only(group.findall(f"{CALS}tbody")))
        if first_body_header:
            body_header, *body = body
            cells = _position_row(body_header, columns, allow_header_spans=False)
            if tuple(map(_text, cells)) != first_body_header:
                return None
            head.append(body_header)
        headers = _headers(head, columns)
        rows = _rows(body, columns, headers, first_row=2 if first_body_header else 1)
        footnote = " ".join(map(_text, wrap.findall("table-wrap-foot")))
        return CalsTable(table_id, label, caption, headers, rows, footnote)
    except (ET.ParseError, DefusedXmlException, KeyError, ValueError):
        return None
