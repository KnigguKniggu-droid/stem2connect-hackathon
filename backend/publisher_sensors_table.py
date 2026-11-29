"""Read the Ukraine field RMSE from the SHA-pinned Sensors version of record."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import re

import httpx
import pymupdf as fitz

from .fetcher import USER_AGENT, requested_dois_in
from .parser import PDF_LIMIT, VERIFIED_PDF_MIRRORS, _download


TABLE_KEY = "sensors-soil-table-5"
DOI = "10.3390/s26113291"
UNIT = "m³/m³"

_HEADERS = ("Field Test", "SSCL", "UCL", "SSCF", "1PC Min", "1PC Mean", "1PC Max", "n (1PC)", "VWCmin", "VWCmax")
_COLUMN_EDGES = (43, 105, 155, 200, 246, 298, 350, 402, 454, 506, 557)
_ROW_EDGES = (158, 176, 188, 199, 211, 223, 235, 247, 259)
_CELL_FORMATS = (r"0\.\d{3}",) * 6 + (r"[1-9]\d*", r"\d{1,2}\.\d", r"\d{1,2}\.\d")
_UKR_ROW = re.compile(r"UKR ([12])–([1-9]\d{0,2})")
_MEDIA_BOX = fitz.Rect(0, 0, 595.276, 841.89)


@dataclass(frozen=True)
class SensorsScope:
    depths: tuple[int, int]
    cells: dict[tuple[int, int], tuple[str, str]]


def parse_sensors_claim(query: str, operators: str) -> re.Match[str] | None:
    doi = re.escape(DOI)
    return re.fullmatch(
        rf"(?:in|according to) (?:doi\s*:?\s*|https?://doi\.org/)?{doi}, "
        r"(?:in table 5, )?(?:(?:is|was) )?(?:the )?(?:reported )?field "
        r"(?:rmse|root mean square error) (?:for|of) (?:the )?"
        r"(?:soil-specific laboratory calibration \(sscl\)|sscl(?: calibration)?) "
        rf"(?:was |is )?(?P<relation>{operators})\s*(?P<threshold>\d{{1,3}}(?:\.\d{{1,12}})?)\s*"
        r"(?:m³\s*/\s*m³|m3\s*/\s*m3) for (?:the )?(?:ukraine|ukr) profile (?P<profile>[12]) "
        r"at (?:a depth of )?(?P<depth>[1-9]\d{0,2})\s*cm[?.]?", query,
    )


def _text(page: fitz.Page, rect: tuple[int, int, int, int]) -> str:
    return " ".join(page.get_text("text", clip=fitz.Rect(rect)).split())


def _scope_depths(page: fitz.Page) -> tuple[int, int]:
    # The Ukraine methods paragraph states the scope, and the UKR row in Table 2 repeats it.
    prose = _text(page, (162, 681, 564, 737))
    depths = re.search(
        r"Ukraine \(UKR, Table 2\).*?installed at two depths, (0\.\d+) and (0\.\d+) m, "
        r"respectively, in two profiles with one sensor at each depth\.", prose,
    )
    depth_cells = re.fullmatch(r"(0\.\d+); (0\.\d+)", _text(page, (389, 276, 448, 290)))
    if (
        depths is None or depth_cells is None or _text(page, (67, 276, 93, 290)) != "UKR"
        or _text(page, (381, 158, 456, 186)) != "Sensor Depths (m)"
        or tuple(map(Decimal, depths.groups())) != tuple(map(Decimal, depth_cells.groups()))
    ):
        raise ValueError("The UKR depth scope could not be verified on PDF page 5")
    shallow, deep = (Decimal(value) * 100 for value in depths.groups())
    if not (0 < shallow < deep) or any(value != value.to_integral_value() for value in (shallow, deep)):
        raise ValueError("The UKR sensor depths are not distinct, whole centimeters")
    return int(shallow), int(deep)


def _cell_text(words: list[tuple], top: int, bottom: int, *, body_row: bool = False) -> tuple[str, ...]:
    columns: list[list[tuple[float, float, str]]] = [[] for _ in _HEADERS]
    for x0, y0, x1, y1, word, *_ in words:
        if not top <= (y0 + y1) / 2 < bottom:
            continue
        for column, (left, right) in enumerate(zip(_COLUMN_EDGES, _COLUMN_EDGES[1:])):
            if left <= x0 < x1 <= right:
                columns[column].append((round(y0), x0, word))
                break
        else:
            raise ValueError("A Table 5 word crossed a column boundary")
    baselines = {y for column in columns for y, _, _ in column}
    if body_row and (not baselines or max(baselines) - min(baselines) > 1):
        raise ValueError("The Table 5 cells did not align on one row")
    return tuple(" ".join(word for _, _, word in sorted(column)) for column in columns)


def _read_table(document: fitz.Document) -> SensorsScope:
    if len(document) != 16 or DOI not in requested_dois_in(document[0].get_text()):
        raise ValueError("The PDF does not identify the expected Sensors article")
    table_page, methods_page = document[11], document[4]
    for page in (table_page, methods_page):
        # Allow sub-point rounding across PyMuPDF releases while rejecting a shifted page frame.
        if page.rotation or any(abs(actual - pinned) > 0.1 for actual, pinned in zip(page.rect, _MEDIA_BOX)):
            raise ValueError("The Sensors PDF page frame does not match the pinned layout")
    depths = _scope_depths(methods_page)
    caption = _text(table_page, (162, 68, 562, 126))
    note = _text(table_page, (43, 263, 558, 313))
    words = table_page.get_text("words", clip=fitz.Rect(43, 130, 557, 259))
    if (
        not re.match(r"Table 5\. Root mean square error \(RMSE, m3/m3\) .*?field tests\.", caption)
        or not re.match(r"Note: SSCL = soil-specific calibration based on laboratory data;", note)
        or _cell_text(words, 130, 158) != _HEADERS
    ):
        raise ValueError("The Table 5 field RMSE caption, headers or method note changed")

    rows = [_cell_text(words, top, bottom, body_row=True) for top, bottom in zip(_ROW_EDGES, _ROW_EDGES[1:])]
    ukraine_rows = [f"UKR {profile}–{depth}" for depth in depths for profile in (1, 2)]
    expected_labels = ("GN2.1", "GN2.2", *ukraine_rows, "GN1", "TH")
    if tuple(row[0] for row in rows) != expected_labels or any(
        not all(re.fullmatch(pattern, cell) for pattern, cell in zip(_CELL_FORMATS, row[1:], strict=True))
        for row in rows
    ):
        raise ValueError("The expected Table 5 row labels or complete numeric cells could not be verified")
    sscl = _HEADERS.index("SSCL")
    cells = {}
    for row in rows:
        if match := _UKR_ROW.fullmatch(row[0]):
            cells[(int(match[1]), int(match[2]))] = (row[0], row[sscl])
    if cells.keys() != {(profile, depth) for profile in (1, 2) for depth in depths}:
        raise ValueError("Table 5 UKR measurements do not match the scope on PDF page 5")
    return SensorsScope(depths, cells)


def read_pinned_pdf(data: bytes) -> SensorsScope:
    _, sha256 = VERIFIED_PDF_MIRRORS[DOI]
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError("The Sensors PDF SHA-256 did not match the registered version of record")
    with fitz.open(stream=data, filetype="pdf") as document:
        return _read_table(document)


async def fetch_sensors_scope(on_review: Callable[[], None] | None) -> SensorsScope:
    mirror, _ = VERIFIED_PDF_MIRRORS[DOI]
    url = mirror["pdf_url"]
    async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=20, follow_redirects=False) as client:
        data, final_url = await _download(client, url, PDF_LIMIT)
    if final_url != url:
        raise ValueError("The exact Sensors PDF mirror redirected to an unregistered URL")
    if on_review is not None:
        on_review()
    return await asyncio.to_thread(read_pinned_pdf, data)
