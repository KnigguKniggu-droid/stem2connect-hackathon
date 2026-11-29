"""Extract traceable evidence from paper files and repository text."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import socket
from dataclasses import dataclass, replace
from html.parser import HTMLParser
from ipaddress import ip_address
from pathlib import Path
from tempfile import NamedTemporaryFile
from textwrap import wrap
from urllib.parse import quote, unquote, urljoin, urlsplit

import httpx
import pymupdf as fitz
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from .arxiv_edition import ArxivEdition, arxiv_editions
from .fetcher import USER_AGENT, link, normalize_doi, normalize_pmc, requested_dois_in

PDF_LIMIT = 24 * 1024 * 1024
XML_LIMIT = 5 * 1024 * 1024
ARXIV_HTML_LIMIT = 12 * 1024 * 1024
PAGE_LIMIT = 60
FIGURE_LIMIT = 8
PMC_BUCKET = "https://pmc-oa-opendata.s3.amazonaws.com/"
PMC_ID_CONVERTER = "https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/"
PMC_ID_RESPONSE_LIMIT = 64 * 1024
COPERNICUS_DOI = re.compile(
    r"10\.5194/([a-z][a-z0-9]{1,15})-([1-9][0-9]{0,3})-([1-9][0-9]{0,6})-((?:19|20)[0-9]{2})"
)
COPERNICUS_SECTION_ID = re.compile(r"Ch[0-9]+\.S[0-9]+(?:\.S+\d+)*")
PUBLISHER_CHUNK_LIMIT = 2500
MDPI_CONCRETE_DOI = "10.3390/mca30060128"
MDPI_CONCRETE_PDF = "https://mdpi-res.com/d_attachment/mca/mca-30-00128/article_deploy/mca-30-00128.pdf"
SENSORS_SOIL_PDF = "https://zenodo.org/records/20643048/files/sensors-26-03291.pdf?download=1"
VERIFIED_PDF_MIRRORS = {
    # Enlighten identifies this as the published version of the exact ACL DOI.
    "10.18653/v1/2025.findings-emnlp.538": (
        {
            "source": "University of Glasgow Enlighten",
            "url": "https://eprints.gla.ac.uk/363276/",
            "pdf_url": "https://eprints.gla.ac.uk/363276/1/363276.pdf",
            "license": "cc-by",
        },
        "7c0c9af0d69d96d359ec667a28a27d33f91f9026bf33dc3cb68a14fb6c1dd1c0",
    ),
    # MDPI's 27 November 2025 version of record. The DOI is on PDF page 1.
    MDPI_CONCRETE_DOI: (
        {
            "source": "MDPI version of record",
            "url": "https://www.mdpi.com/2297-8747/30/6/128/notes",
            "pdf_url": MDPI_CONCRETE_PDF,
            "license": "cc-by",
        },
        "bb723889fd85d60a136fc3a323e7e9c318264f95151b7a8c5c86e5cd1b1e200f",
    ),
    "10.3390/w9120988": (
        {
            "source": "MDPI version of record",
            "url": "https://www.mdpi.com/2073-4441/9/12/988",
            "pdf_url": "https://mdpi-res.com/d_attachment/water/water-09-00988/article_deploy/water-09-00988.pdf",
            "license": "cc-by",
        },
        "e55d3228278cb44530232266a5d274bb3d61a1afdf9817d50ebdaf66dcdbacf3",
    ),
    "10.3390/land11060951": (
        {
            "source": "MDPI version of record",
            "url": "https://www.mdpi.com/2073-445X/11/6/951",
            "pdf_url": "https://mdpi-res.com/d_attachment/land/land-11-00951/article_deploy/land-11-00951.pdf",
            "license": "cc-by",
        },
        "3d15ab75bd6f3fef98a3bdcdea34b374acf64d97437a235a422fc2156ca611c9",
    ),
    # The author-deposited v1 PDF identifies the exact Sensors DOI on page 1.
    "10.3390/s26113291": (
        {
            "source": "Zenodo (Sensors version of record)",
            "url": "https://zenodo.org/records/20643048",
            "pdf_url": SENSORS_SOIL_PDF,
            "license": "cc-by",
        },
        "b4027dc18258c52d063ae751fb3e69cce5b80b24aae22afc53c62a727a65d1dc",
    ),
}
# These hosts are accepted only for the exact registered PDF URLs.
PINNED_PUBLISHER_PDFS = {
    record["pdf_url"]: doi for doi, (record, _) in VERIFIED_PDF_MIRRORS.items()
    if urlsplit(record["pdf_url"]).hostname in {"mdpi-res.com", "zenodo.org"}
}
S3_NS = "{http://s3.amazonaws.com/doc/2006-03-01/}"
XLINK_HREF = "{http://www.w3.org/1999/xlink}href"
FIGURE_DIR = Path(os.getenv("VERITAS_FIGURE_DIR", Path(__file__).resolve().parent / "static" / "figures"))
TRUSTED_REPOSITORIES = (
    "arxiv.org", "openalex.org", "core.ac.uk", "semanticscholar.org",
    "aclweb.org", "aclanthology.org", "openreview.net", "jmlr.org",
    "thecvf.com", "proceedings.mlr.press", "proceedings.neurips.cc", "nips.cc",
    "joss.theoj.org", "scipy.org", "frontiersin.org", "plos.org",
    "mdpi.com", "nature.com", "science.org", "springer.com", "springernature.com",
    "elsevier.com", "sciencedirect.com", "cell.com", "ieee.org", "acm.org",
    "tandfonline.com", "wiley.com", "iop.org", "copernicus.org",
    "pmc-oa-opendata.s3.amazonaws.com", "osti.gov", "nasa.gov", "lirias.kuleuven.be",
)
ACADEMIC_SUFFIXES = (".edu", ".ac.uk", ".edu.au", ".ac.nz", ".edu.ca", ".ac.jp")
REFERENCES = re.compile(r"(?i)^\s*(?:(?:[IVX]+|\d+)[.)]?\s+)?(?:references|bibliography|works cited)\s*:?\s*$")
APPENDIX = re.compile(r"(?i)^\s*(?:appendix(?:\s+[a-z\d][.:]?)?(?:\s+.{1,75})?|supplement(?:ary (?:material|information|methods))?)\s*$")
APPENDIX_LETTER = r"[A-Z](?:\.\d+)*"
LETTERED_MARKER = re.compile(rf"^{APPENDIX_LETTER}[.):]?$")
LETTERED_HEADING = re.compile(rf"^(?P<letter>{APPENDIX_LETTER})(?:[.):]\s+|\s{{2,}}|\t)(?P<title>.+)$")
HEADING_TITLE = re.compile(r"^[A-Z][^!?]{1,85}[^.!?]$")
RUNNING_AUTHOR = re.compile(r"\bet al\.\s*:", re.I)
SECTION = re.compile(
    r"(?i)^\s*(?:[\d.]+\s+)?(abstract|introduction|background|related work|"
    r"(?:experimental |materials and )?methods|(?:experimental )?setup|results|"
    r"evaluation|experiments|discussion|limitations|conclusions?|appendix(?: [a-z\d])?)\s*:?\s*$"
)
CAPTION = re.compile(r"(?i)^\s*(?:figure|fig\.)\s+([a-z]?\d+(?:[.-]\d+)*)(?=$|[.\s:])")


def _spaces(text: str) -> str:
    return " ".join(text.split())


async def _assert_public(url: str) -> None:
    candidate = link(url)
    if not candidate:
        raise ValueError("Full text requires a public HTTPS URL")
    host = urlsplit(candidate).hostname or ""
    trusted = any(host == domain or host.endswith("." + domain) for domain in TRUSTED_REPOSITORIES)
    if not trusted and not host.endswith(ACADEMIC_SUFFIXES) and candidate not in PINNED_PUBLISHER_PDFS:
        raise ValueError("Full-text host is outside the supported repository list")
    addresses = await asyncio.get_running_loop().getaddrinfo(
        host, 443, type=socket.SOCK_STREAM,
    )
    if not addresses or any(not ip_address(result[4][0]).is_global for result in addresses):
        raise ValueError("Full-text host did not resolve to public addresses")


async def _bounded_body(response: httpx.Response, maximum: int) -> bytes:
    content_length = response.headers.get("content-length")
    if content_length and content_length.isdecimal() and int(content_length) > maximum:
        raise ValueError("Full-text file exceeded the download limit")
    data = bytearray()
    async for chunk in response.aiter_bytes(chunk_size=64 * 1024):
        if len(data) + len(chunk) > maximum:
            raise ValueError("Full-text file exceeded the download limit")
        data.extend(chunk)
    return bytes(data)


async def _download(client: httpx.AsyncClient, url: str, maximum: int) -> tuple[bytes, str]:
    # The exact 13 MB Sensors mirror exceeded the standard transfer budget in the live replay.
    async with asyncio.timeout(30 if url == SENSORS_SOIL_PDF else 16):
        for _ in range(4):
            await _assert_public(url)
            async with client.stream("GET", url) as response:
                if response.is_redirect:
                    location = response.headers.get("location")
                    if not location:
                        raise ValueError("Full-text redirect lacked a destination")
                    url = urljoin(url, location)
                    continue
                response.raise_for_status()
                return await _bounded_body(response, maximum), url
    raise ValueError("Full-text redirect limit reached")


def _figure_candidates(page) -> list:
    rectangles = [
        fitz.Rect(image["bbox"])
        for image in page.get_image_info()
        if image["width"] >= 250 and image["height"] >= 80
    ]
    if hasattr(page, "cluster_drawings"):
        rectangles.extend(page.cluster_drawings(x_tolerance=7, y_tolerance=7))
    return [
        rect for rect in rectangles
        if 85 <= rect.width <= 0.97 * page.rect.width
        and 30 <= rect.height <= 0.70 * page.rect.height
    ]


def _figure_for_caption(page, caption_rect, candidates: list):
    def horizontal_overlap(rect) -> float:
        shared = min(rect.x1, caption_rect.x1) - max(rect.x0, caption_rect.x0)
        return shared / min(rect.width, caption_rect.width) if shared > 0 else 0.0

    nearby = [
        rect for rect in candidates
        if -5 <= caption_rect.y0 - rect.y1 <= 120 and horizontal_overlap(rect) >= 0.45
    ]
    if not nearby:
        return None
    chosen = min(nearby, key=lambda rect: (abs(caption_rect.y0 - rect.y1), -rect.get_area()))
    # A few extra points preserve axes and ticks outside the drawn plot outline.
    return fitz.Rect(chosen.x0 - 7, chosen.y0 - 8, chosen.x1 + 7, chosen.y1 + 5) & page.rect


def _write_image(data: bytes, label: str, extension: str) -> str:
    name = f"{label}-{hashlib.sha256(data).hexdigest()[:12]}{extension}"
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    # Content-addressed names let simultaneous readers and analyses use the same asset.
    path = FIGURE_DIR / name
    if not path.exists():
        with NamedTemporaryFile(dir=FIGURE_DIR, suffix=".tmp", delete=False) as temporary:
            temporary.write(data)
        try:
            os.replace(temporary.name, path)
        finally:
            Path(temporary.name).unlink(missing_ok=True)
    return f"/static/figures/{name}"


def _write_crop(page, region, paper_key: str, page_number: int, label: str) -> str:
    pixmap = page.get_pixmap(dpi=150, clip=region, alpha=False)
    return _write_image(pixmap.tobytes("png"), f"{paper_key}-p{page_number}-fig-{label}", ".png")


def _bold_line(line: dict) -> str:
    spans = [span for span in line["spans"] if span["text"].strip()]
    if line["dir"][0] < 0.99 or any(not span["flags"] & fitz.TEXT_FONT_BOLD for span in spans):
        return ""
    return "".join(span["text"] for span in line["spans"]).strip()


def _heading_title(text: str, line: dict, remainder: list[dict]) -> str:
    title = _spaces(text)
    x = line["bbox"][0]
    baseline = line["spans"][0]["origin"][1]
    font_size = line["spans"][0]["size"]
    for continuation in remainder:
        next_text = _spaces(_bold_line(continuation))
        if not next_text or abs(continuation["bbox"][0] - x) > font_size * 0.25:
            break
        next_baseline = continuation["spans"][0]["origin"][1]
        if not 0 < next_baseline - baseline <= font_size * 1.6 or len(title) + len(next_text) >= 87:
            break
        title += f" {next_text}"
        baseline = next_baseline
    return title


def _lettered_appendix_heading(block: dict) -> str | None:
    lines = block["lines"]
    if not lines or not (first := _bold_line(lines[0])):
        return None
    first_span = lines[0]["spans"][0]
    baseline = first_span["origin"][1]
    size = first_span["size"]
    for line in lines[1:]:
        if not "".join(span["text"] for span in line["spans"]).strip().isdecimal():
            continue
        gap = max(line["bbox"][0] - lines[0]["bbox"][2], lines[0]["bbox"][0] - line["bbox"][2])
        if gap > size * 8 and abs(line["spans"][0]["origin"][1] - baseline) <= size * 0.25:
            return None
    if combined := LETTERED_HEADING.fullmatch(first):
        title = _heading_title(combined["title"], lines[0], lines[1:])
        if HEADING_TITLE.fullmatch(title) and not RUNNING_AUTHOR.search(title):
            return f"{first[:combined.start('title')].strip()} {title}"
        return None
    if not LETTERED_MARKER.fullmatch(first) or len(lines) < 2:
        return None
    marker, title_line = lines[:2]
    title_text = _bold_line(title_line)
    if not title_text:
        return None
    # Two-column PDFs may split the letter and title into separate lines in the same block.
    same_baseline = abs(baseline - title_line["spans"][0]["origin"][1]) <= size * 0.25
    title_gap = title_line["bbox"][0] - marker["bbox"][2]
    title = _heading_title(title_text, title_line, lines[2:])
    if same_baseline and 0 <= title_gap <= size * 3 and HEADING_TITLE.fullmatch(title) and not RUNNING_AUTHOR.search(title):
        return f"{first} {title}"
    return None


def _arxiv_pdf_editions(page) -> tuple[ArxivEdition, ...]:
    flags = fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES
    stamps = []
    for block in page.get_text("dict", flags=flags)["blocks"]:
        for line in block.get("lines", []):
            if abs(line["dir"][0]) > 0.1 or line["bbox"][2] > page.rect.width * 0.12:
                continue
            text = _spaces("".join(span["text"] for span in line["spans"]))
            if text.lower().startswith("arxiv:"):
                stamps.extend(arxiv_editions(text.split("[", 1)[0]))
    return tuple(dict.fromkeys(stamps))


def parse_pdf(
    data: bytes, paper_id: str, source_url: str | None = None, *, arxiv_edition: ArxivEdition | None = None,
    expected_doi: str | None = None,
) -> dict:
    if not data.lstrip().startswith(b"%PDF-"):
        raise ValueError("Repository did not return a PDF")
    paper_key = hashlib.sha256(paper_id.encode()).hexdigest()[:16]
    pages, figures = [], []
    current_section = None
    skipping_references = False
    lettered_appendices = False
    with fitz.open(stream=data, filetype="pdf") as document:
        page_count = len(document)
        if document.needs_pass:
            raise ValueError("The returned PDF is encrypted")
        if arxiv_edition is not None and (not page_count or _arxiv_pdf_editions(document[0]) != (arxiv_edition,)):
            raise ValueError("The first-page arXiv stamp did not identify the requested edition")
        if expected_doi is not None:
            printed_dois = requested_dois_in(document[0].get_text()) if page_count else ()
            if not printed_dois or printed_dois[0] != expected_doi:
                raise ValueError("The first-page DOI did not identify the requested article")
        for page in document[:PAGE_LIMIT]:
            page_number = page.number + 1
            blocks = page.get_text("blocks")
            styled_blocks = None
            kept, captions = [], []
            page_sections = []
            for block in blocks:
                if block[6] != 0:
                    continue
                lines = block[4].splitlines()
                heading = None
                if lines and (skipping_references or lettered_appendices):
                    first = lines[0].strip()
                    if LETTERED_MARKER.fullmatch(first) or LETTERED_HEADING.fullmatch(first):
                        if styled_blocks is None:
                            flags = fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES
                            styled_blocks = {
                                item["number"]: item for item in page.get_text("dict", flags=flags)["blocks"] if item["type"] == 0
                            }
                        if styled := styled_blocks.get(block[5]):
                            heading = _lettered_appendix_heading(styled)
                selected = []
                for index, line in enumerate(lines):
                    if REFERENCES.fullmatch(line):
                        skipping_references = True
                        lettered_appendices = False
                        continue
                    if index == 0 and heading:
                        skipping_references = False
                        lettered_appendices = True
                        current_section = heading
                    elif skipping_references:
                        if not APPENDIX.fullmatch(line):
                            continue
                        skipping_references = False
                        current_section = _spaces(line)
                    if section := SECTION.fullmatch(line):
                        current_section = section[1]
                    if current_section and current_section not in page_sections:
                        page_sections.append(current_section)
                    selected.append(line)
                text = "\n".join(selected).strip()
                if not text:
                    continue
                kept.append(text)
                if match := CAPTION.match(text):
                    captions.append((match[1].lower(), _spaces(text), fitz.Rect(block[:4])))
            if kept:
                pages.append({
                    "page": page_number, "locator": f"PDF page {page_number}",
                    "text": "\n\n".join(kept), "section": " / ".join(page_sections) or None,
                })
            if captions and len(figures) < FIGURE_LIMIT:
                candidates = _figure_candidates(page)
                rendered_labels: set[str] = set()
                for label, caption, rectangle in captions:
                    if len(figures) == FIGURE_LIMIT:
                        break
                    if label in rendered_labels:
                        continue
                    region = _figure_for_caption(page, rectangle, candidates)
                    if region is None:
                        continue
                    try:
                        asset = _write_crop(page, region, paper_key, page_number, label)
                    except (OSError, RuntimeError, ValueError):
                        continue
                    figures.append({
                        "figure_id": f"{paper_key}-p{page_number}-fig-{label}", "caption": caption,
                        "image_url": asset, "page": page_number, "locator": f"PDF page {page_number}",
                        "source_url": source_url,
                    })
                    # A repeated caption may provide the first successful crop.
                    rendered_labels.add(label)
        title = _spaces((document.metadata or {}).get("title") or "") if arxiv_edition is not None else ""
    result = {
        "pages": pages, "figures": figures, "fulltext_format": "pdf", "fulltext_url": source_url,
        "page_count": page_count, "pages_scanned": min(page_count, PAGE_LIMIT),
    }
    if title:
        result["title"] = title[:400]
    return result


def _node_text(node) -> str:
    return _spaces("".join(node.itertext()))


def _publisher_pages(parts: list[str], section: str | None, locator: str, source_url: str) -> list[dict]:
    chunks = []
    current = ""
    for part in (part for part in parts if part):
        blocks = [part] if len(part) <= PUBLISHER_CHUNK_LIMIT else wrap(
            part, width=PUBLISHER_CHUNK_LIMIT, break_long_words=False, break_on_hyphens=False,
        )
        for block in blocks:
            if current and len(current) + 2 + len(block) > PUBLISHER_CHUNK_LIMIT:
                chunks.append(current)
                current = ""
            current = f"{current}\n\n{block}" if current else block
    if current:
        chunks.append(current)
    return [
        {
            "page": None, "text": text, "section": section, "source_url": source_url,
            "locator": f"{locator} · part {number}" if len(chunks) > 1 else locator,
        }
        for number, text in enumerate(chunks, 1)
    ]


def _publisher_table(node, section: str | None, locator: str, source_url: str) -> list[dict]:
    label_node = node.find("label")
    label = _node_text(label_node) if label_node is not None else ""
    if not label:
        return []
    caption = node.find("caption")
    parts = [_node_text(caption)] if caption is not None else []
    for row in node.iter():
        if row.tag in {"tr", "row"}:
            parts.append(" ".join(_node_text(cell) for cell in row if cell.tag in {"th", "td", "entry"}))
    if not any(part.strip() for part in parts):
        return []
    return _publisher_pages([label, *parts], section, f"{locator} › {label}", source_url)


def _jats_sections(node, parent: tuple[str, ...] = (), *, publisher_url: str | None = None) -> list[dict]:
    if node.tag == "sec" and (
        node.get("sec-type", "").casefold() in {"references", "bibliography"}
        or REFERENCES.fullmatch(node.findtext("title") or "")
    ):
        return []
    heading = node.find("title")
    title = _node_text(heading) if heading is not None else None
    sections = parent + ((title,) if title else ())
    locator = " › ".join(sections) if sections else "Article body"
    section = sections[-1] if sections else None
    parts = [
        _node_text(child) for child in node
        if child.tag in {"p", "disp-quote", "list", "def-list"}
    ]
    source_url = publisher_url
    if publisher_url:
        section_id = node.get("id", "")
        if node.tag == "sec" and COPERNICUS_SECTION_ID.fullmatch(section_id):
            source_url = f"{publisher_url}#{section_id}"
        result = _publisher_pages(parts, section, locator, source_url)
    else:
        result = [{
            "page": None, "text": "\n\n".join(part for part in parts if part),
            "section": section, "locator": locator,
        }] if any(parts) else []
    for child in node:
        if child.tag in {"sec", "app", "app-group", "boxed-text"}:
            result.extend(_jats_sections(child, sections, publisher_url=publisher_url))
        elif source_url and child.tag == "table-wrap":
            result.extend(_publisher_table(child, section, locator, source_url))
    return result


def parse_jats(
    data: bytes, media: dict[str, str] | None = None, source_url: str | None = None,
    *, publisher_doi: str | None = None,
) -> dict:
    root = ElementTree.fromstring(data)
    for node in root.iter():
        if isinstance(node.tag, str):
            node.tag = node.tag.rpartition("}")[2]
    article = root if root.tag == "article" else root.find(".//article")
    if article is None:
        raise ValueError("The PMC response lacked a JATS article")
    if publisher_doi:
        article_ids = {
            normalize_doi(item.text) for item in article.findall("./front/article-meta/article-id")
            if item.get("pub-id-type", "").casefold() == "doi"
        }
        if article is not root or article_ids != {publisher_doi}:
            raise ValueError("The publisher XML did not identify the requested article DOI")
    publisher_url = source_url if publisher_doi else None
    abstract = article.find("./front/article-meta/abstract")
    body = article.find("body")
    pages = _jats_sections(body, publisher_url=publisher_url) if body is not None else []
    has_publisher_body = bool(pages)
    for appendix in article.findall("./back/app-group"):
        pages.extend(_jats_sections(appendix, ("Appendix",), publisher_url=publisher_url))
    if abstract is not None:
        text = "\n\n".join(_node_text(p) for p in abstract.iter("p")) or _node_text(abstract)
        if text:
            page = {"page": None, "text": text, "locator": "Abstract", "section": "Abstract"}
            if publisher_url:
                page["source_url"] = publisher_url
            pages.insert(0, page)
    figures = []
    media = media or {}
    if body is not None:
        for figure in body.iter("fig"):
            caption = figure.find("caption")
            graphic = figure.find("graphic")
            if caption is None or graphic is None:
                continue
            key = (graphic.get(XLINK_HREF) or graphic.get("href") or "").rsplit("/", 1)[-1]
            image_url = media.get(key) or media.get(Path(key).stem)
            if not image_url:
                continue
            label = _spaces(figure.findtext("label") or figure.get("id") or "")
            if not label:
                continue
            figures.append({
                "figure_id": figure.get("id") or label, "caption": _node_text(caption),
                "image_url": image_url, "page": None, "locator": label, "source_url": source_url,
            })
    return {
        "pages": pages, "figures": figures[:FIGURE_LIMIT],
        "fulltext_format": "publisher_jats" if publisher_doi else "jats",
        "fulltext_url": source_url,
        "has_body": has_publisher_body if publisher_doi else any(row["locator"] != "Abstract" for row in pages),
    }


def _bucket_url(value: object, version: str) -> str | None:
    if not isinstance(value, str):
        return None
    parts = urlsplit(value)
    name = unquote(parts.path).rsplit("/", 1)[-1]
    if (
        parts.scheme == "s3" and parts.netloc == "pmc-oa-opendata"
        and unquote(parts.path) == f"/{version}/{name}"
        and name and name not in {".", ".."}
    ):
        return f"{PMC_BUCKET}{version}/{quote(name, safe='')}"
    return None


async def _resolve_pmcid(client: httpx.AsyncClient, doi: str) -> str | None:
    """Look up one catalog DOI without accepting any asset URLs from the converter."""
    if "," in doi:
        return None
    parameters = {"ids": doi, "idtype": "doi", "format": "json", "tool": "stem2connect"}
    if email := os.getenv("NCBI_EMAIL", "").strip():
        parameters["email"] = email
    try:
        async with asyncio.timeout(5):
            async with client.stream(
                "GET", PMC_ID_CONVERTER, params=parameters, follow_redirects=False,
            ) as response:
                response.raise_for_status()
                result = json.loads(await _bounded_body(response, PMC_ID_RESPONSE_LIMIT))
    except (httpx.HTTPError, TimeoutError, OSError, ValueError, RecursionError):
        return None
    if not isinstance(result, dict) or result.get("status") != "ok":
        return None
    records = result.get("records")
    if not isinstance(records, list) or len(records) != 1 or not isinstance(records[0], dict):
        return None
    record = records[0]
    requested = record.get("requested-id", doi)
    if (
        normalize_doi(record.get("doi")) != doi or normalize_doi(requested) != doi
        or record.get("status") not in (None, "ok") or record.get("errmsg")
    ):
        return None
    live = record.get("live", True)
    if live is not True and not (isinstance(live, str) and live.casefold() == "true"):
        return None
    pmcid = record.get("pmcid")
    return pmcid if isinstance(pmcid, str) and re.fullmatch(r"PMC[1-9][0-9]{0,10}", pmcid) else None


async def _pmc_assets(client: httpx.AsyncClient, pmcid: str, doi: str | None) -> dict:
    data, _ = await _download(
        client, f"{PMC_BUCKET}?list-type=2&prefix={pmcid}.&delimiter=%2F&max-keys=20", XML_LIMIT,
    )
    prefixes = ElementTree.fromstring(data).findall(f"{S3_NS}CommonPrefixes/{S3_NS}Prefix")
    versions = [
        prefix.text.rstrip("/") for prefix in prefixes
        if prefix.text and re.fullmatch(rf"{pmcid}\.\d+/", prefix.text)
    ]
    if not versions:
        return {}
    versions.sort(key=lambda version: int(version.rsplit(".", 1)[1]), reverse=True)
    versions = versions[:4]

    async def metadata(version: str) -> dict:
        data, _ = await _download(client, f"{PMC_BUCKET}{version}/{version}.json", 128 * 1024)
        return {**json.loads(data), "version_id": version}

    results = await asyncio.gather(*(metadata(version) for version in versions), return_exceptions=True)
    public = [
        item for item in results
        if isinstance(item, dict) and item.get("is_pmc_openaccess") is True
        and item.get("pmcid") == pmcid and (not doi or normalize_doi(item.get("doi")) == doi)
    ]
    return next((item for item in public if not item.get("is_manuscript")), next(iter(public), {}))


@dataclass(frozen=True)
class PmcTableSource:
    pmcid: str
    version: str
    doi: str
    xml_url: str
    data: bytes | None = None


def _pmc_table_source(metadata: dict, pmcid: str | None, doi: str | None) -> PmcTableSource | None:
    version = metadata.get("version_id", "")
    if (
        not pmcid or not doi or metadata.get("pmcid") != pmcid or normalize_doi(metadata.get("doi")) != doi
        or metadata.get("is_pmc_openaccess") is not True or metadata.get("is_manuscript") is True
        or not isinstance(version, str) or not re.fullmatch(rf"{pmcid}\.[1-9][0-9]*", version)
    ):
        return None
    xml_url = _bucket_url(metadata.get("xml_url"), version)
    return PmcTableSource(pmcid, version, doi, xml_url) if xml_url else None


async def load_pmc_table_bytes(source: PmcTableSource) -> bytes | None:
    if source.data is not None:
        return source.data
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(9, connect=5), headers={"User-Agent": USER_AGENT},
            follow_redirects=False, trust_env=False,
        ) as client:
            data, final_url = await _download(client, source.xml_url, XML_LIMIT)
    except (httpx.HTTPError, TimeoutError, OSError, ValueError):
        return None
    return data if final_url == source.xml_url else None


async def _read_pmc_jats(
    client: httpx.AsyncClient, metadata: dict, *, table_source: PmcTableSource | None = None,
) -> dict:
    version = metadata.get("version_id") or ""
    xml = _bucket_url(metadata.get("xml_url"), version)
    if not xml:
        return {}
    data, final_url = await _download(client, xml, XML_LIMIT)
    media = {}
    for value in metadata.get("media_urls") or []:
        asset = _bucket_url(value, version)
        if not asset:
            continue
        name = unquote(urlsplit(asset).path.rsplit("/", 1)[-1])
        if Path(name).suffix.lower() not in {".jpg", ".jpeg", ".png", ".gif", ".webp"}:
            continue
        media[name] = asset
        media.setdefault(Path(name).stem, asset)
    parsed = parse_jats(data, media, final_url)
    if table_source and final_url == table_source.xml_url:
        parsed["pmc_table_source"] = replace(table_source, data=data)

    async def proxy_figure(figure: dict) -> dict | None:
        # The official PMC bucket's binary downloads do not expose browser CORS.
        # Serve verified image bytes through the app's own same-origin figure route.
        source_url = figure["image_url"]
        try:
            image, _ = await _download(client, source_url, 4 * 1024 * 1024)
            if image.startswith(b"\x89PNG\r\n\x1a\n"):
                extension = ".png"
            elif image.startswith(b"\xff\xd8\xff"):
                extension = ".jpg"
            elif image.startswith((b"GIF87a", b"GIF89a")):
                extension = ".gif"
            elif image.startswith(b"RIFF") and image[8:12] == b"WEBP":
                extension = ".webp"
            else:
                return None
            key = hashlib.sha256(source_url.encode()).hexdigest()[:16]
            path = _write_image(image, key, extension)
        except (httpx.HTTPError, TimeoutError, OSError, ValueError):
            return None
        return {
            **figure, "figure_id": f"pmc-{key}", "image_url": path,
            "image_source_url": source_url, "license": metadata.get("license_code"),
        }

    figures = await asyncio.gather(*(proxy_figure(figure) for figure in parsed["figures"]))
    return {**parsed, "figures": [figure for figure in figures if figure]}


async def _read_copernicus_jats(client: httpx.AsyncClient, match: re.Match[str]) -> dict:
    journal, volume, first_page, year = match.groups()
    article = f"https://{journal}.copernicus.org/articles/{volume}/{first_page}/{year}/"
    xml = f"{article}{journal}-{volume}-{first_page}-{year}.xml"
    data, final_url = await _download(client, xml, XML_LIMIT)
    if final_url != xml:
        raise ValueError("The publisher XML redirected from the official article path")
    return parse_jats(data, source_url=article, publisher_doi=match.group())


class _ArxivHtmlHeader(HTMLParser):
    """Read the version in arXiv's site header and the converted article title."""

    def __init__(self):
        super().__init__()
        self.watermarks: list[str] = []
        self.title: list[str] = []
        self.html_title: list[str] = []
        self.in_article = False
        self.in_watermark = False
        self.in_title = False
        self.in_html_title = False

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "article":
            self.in_article = True
        if tag == "div" and not self.in_article and fields.get("id") == "watermark-tr":
            self.in_watermark = True
            self.watermarks.append("")
        if tag == "h1" and self.in_article and "ltx_title_document" in (fields.get("class") or "").split():
            self.in_title = not self.title
        if tag == "br" and self.in_title:
            self.title.append(" ")
        if tag == "title" and not self.in_article:
            self.in_html_title = True

    def handle_endtag(self, tag):
        if tag == "div":
            self.in_watermark = False
        if tag == "h1":
            self.in_title = False
        if tag == "title":
            self.in_html_title = False

    def handle_data(self, data):
        if self.in_watermark:
            self.watermarks[-1] += data
        if self.in_title:
            self.title.append(data)
        if self.in_html_title:
            self.html_title.append(data)


def _arxiv_html_title(html: str, edition: ArxivEdition) -> str:
    header = _ArxivHtmlHeader()
    header.feed(html[:256 * 1024])
    stamps = [_spaces(text).split("[", 1)[0] for text in header.watermarks]
    if (not header.in_article or len(stamps) != 1 or not stamps[0].lower().startswith("arxiv:")
            or arxiv_editions(stamps[0]) != (edition,)):
        raise ValueError("The arXiv HTML header did not identify the requested edition")
    return _spaces("".join(header.title or header.html_title))[:400]


async def _download_arxiv(client: httpx.AsyncClient, url: str, maximum: int) -> bytes:
    # The caller generated this URL from an ArxivEdition. A redirect may resolve to the latest edition.
    async with asyncio.timeout(12):
        await _assert_public(url)
        async with client.stream("GET", url, follow_redirects=False) as response:
            if response.is_redirect or str(response.url) != url:
                raise ValueError("The requested arXiv source redirected from its exact official URL")
            response.raise_for_status()
            return await _bounded_body(response, maximum)


async def _arxiv_pdf(client: httpx.AsyncClient, edition: ArxivEdition, paper_key: str) -> dict:
    try:
        data = await _download_arxiv(client, edition.pdf_url, PDF_LIMIT)
        parsed = await asyncio.to_thread(parse_pdf, data, paper_key, edition.pdf_url, arxiv_edition=edition)
    except (httpx.HTTPError, TimeoutError, OSError, ValueError, RuntimeError):
        return {}
    return {**parsed, "pdf_url": edition.pdf_url} if parsed["pages"] else {}


async def _arxiv_html(client: httpx.AsyncClient, edition: ArxivEdition) -> dict:
    try:
        data = await _download_arxiv(client, edition.html_url, ARXIV_HTML_LIMIT)
        html = data.decode("utf-8")
        title = await asyncio.to_thread(_arxiv_html_title, html, edition)
    except (httpx.HTTPError, TimeoutError, OSError, ValueError, RuntimeError):
        return {}
    return {"arxiv_table_html": html, "arxiv_table_url": edition.html_url, "title": title}


async def _load_arxiv_edition(paper: dict, edition: ArxivEdition, retain_tables: bool) -> dict:
    doi_matches = normalize_doi(paper.get("doi")) == edition.doi
    document = {
        "paper_id": paper["paper_id"], "title": paper["title"], "doi": paper.get("doi"),
        "sources": list(paper.get("sources", [])),
        "year": paper.get("year"), "url": edition.abstract_url if doi_matches else None,
        "pages": [], "figures": [], "provenance": "metadata",
    }
    if not doi_matches:
        return {**document, "retrieval_notes": ["The match did not identify the requested arXiv paper."]}

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(9, connect=5), headers={"User-Agent": USER_AGENT},
        follow_redirects=False, trust_env=False,
    ) as client:
        if retain_tables:
            pdf, html = await asyncio.gather(
                _arxiv_pdf(client, edition, document["paper_id"]), _arxiv_html(client, edition),
            )
        else:
            pdf = await _arxiv_pdf(client, edition, document["paper_id"])
            html = {}
    if not pdf and not html:
        return {**document, "retrieval_notes": ["No available full text verified the requested arXiv edition."]}

    title = html.get("title") or pdf.get("title") or document["title"]
    source = {"source": "arXiv", "external_id": edition.pin, "url": edition.abstract_url}
    if pdf:
        source["pdf_url"] = edition.pdf_url
    result = {
        **document, **pdf, **html, "title": title, "source_provenance": [source],
        "provenance": "fulltext", "arxiv_version": edition.pin,
        "sources": list(dict.fromkeys([*document["sources"], "arXiv"])),
    }
    if not pdf:
        result.update(fulltext_format="arxiv_html", fulltext_url=edition.html_url)
    return result


async def load_paper(
    paper: dict, *, scoped_doi: str | None = None, retain_pmc_table_source: bool = False,
    arxiv_edition: ArxivEdition | None = None, retain_arxiv_table_source: bool = False,
) -> dict:
    """Prefer a located paper file, then repository text, then the abstract."""
    if arxiv_edition is not None:
        return await _load_arxiv_edition(paper, arxiv_edition, retain_arxiv_table_source)
    notes = []
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(9, connect=5), headers={"User-Agent": USER_AGENT},
        follow_redirects=False, trust_env=False,
    ) as client:
        doi = normalize_doi(paper.get("doi"))
        pmcid = normalize_pmc(paper.get("pmc_id"))
        if not pmcid and doi and doi == scoped_doi:
            pmcid = await _resolve_pmcid(client, doi)
        metadata = {}
        if pmcid:
            try:
                metadata = await _pmc_assets(client, pmcid, doi)
            except (httpx.HTTPError, TimeoutError, OSError, ValueError, SyntaxError, DefusedXmlException):
                notes.append("PMC open-access record could not be retrieved.")

        table_source = _pmc_table_source(metadata, pmcid, doi) if retain_pmc_table_source else None
        pmc_pdf = _bucket_url(metadata.get("pdf_url"), metadata.get("version_id") or "")
        mirror, mirror_sha256 = VERIFIED_PDF_MIRRORS.get(doi, ({}, ""))
        mirror_pdf = mirror.get("pdf_url")
        repository = paper.get("repository_pdf") or {}
        repository_pdf = repository.get("pdf_url") if doi and repository.get("doi") == doi else None
        candidates = list(dict.fromkeys(
            url for url in [pmc_pdf, paper.get("pdf_url"), *(paper.get("pdf_urls") or [])]
            if isinstance(url, str) and (url not in PINNED_PUBLISHER_PDFS or PINNED_PUBLISHER_PDFS[url] == doi)
        ))
        if repository_pdf and repository_pdf not in candidates[:3]:
            candidates = candidates[:2] + [repository_pdf]
        if mirror_pdf and mirror_pdf not in candidates[:3]:
            if mirror_pdf in PINNED_PUBLISHER_PDFS:
                candidates = candidates[:2]
            candidates.append(mirror_pdf)
        for url in candidates[:3]:
            from_repository = repository_pdf is not None and url == repository_pdf
            try:
                data, final_url = await _download(client, url, PDF_LIMIT)
                from_repository = from_repository or final_url == repository_pdf
                publisher_doi = PINNED_PUBLISHER_PDFS.get(url) or PINNED_PUBLISHER_PDFS.get(final_url)
                if publisher_doi and (publisher_doi != doi or final_url != mirror_pdf):
                    notes.append("The publisher PDF did not match the requested article and version.")
                    continue
                from_mirror = mirror_pdf is not None and mirror_pdf in (url, final_url)
                if from_mirror and hashlib.sha256(data).hexdigest() != mirror_sha256:
                    notes.append(
                        "The publisher PDF did not match the verified version of record."
                        if publisher_doi else
                        "The institutional PDF did not match the verified publisher copy."
                    )
                    continue
                parsed = await asyncio.to_thread(
                    parse_pdf, data, paper.get("paper_id") or paper["title"], final_url,
                    **({"expected_doi": doi} if from_repository else {}),
                )
            except (httpx.HTTPError, TimeoutError, OSError, ValueError, RuntimeError):
                if from_repository:
                    notes.append("The repository PDF could not be verified for the requested DOI.")
                continue
            if parsed["pages"]:
                if table_source:
                    parsed = {**parsed, "pmc_table_source": table_source}
                if url == pmc_pdf and not parsed["figures"]:
                    try:
                        jats = await _read_pmc_jats(client, metadata, table_source=table_source)
                        parsed["figures"] = jats.get("figures", [])
                        if "pmc_table_source" in jats:
                            parsed["pmc_table_source"] = jats["pmc_table_source"]
                    except (httpx.HTTPError, TimeoutError, OSError, ValueError, SyntaxError, DefusedXmlException):
                        pass
                license_code = metadata.get("license_code") if url == pmc_pdf else next((
                    record["license"] for record in paper.get("source_provenance", [])
                    if record.get("pdf_url") == url and record.get("license")
                ), None)
                document = {
                    **paper, **parsed, "pdf_url": final_url, "provenance": "fulltext",
                    "license": license_code,
                }
                if from_mirror:
                    document["license"] = mirror["license"]
                    document["source_provenance"] = [
                        *paper.get("source_provenance", []), {**mirror, "pdf_url": final_url},
                    ]
                    if publisher_doi:
                        document["sources"] = list(dict.fromkeys([*paper.get("sources", []), mirror["source"]]))
                elif from_repository:
                    document["license"] = repository.get("license")
                    record = {key: value for key, value in repository.items() if key != "doi"}
                    document["source_provenance"] = [
                        *paper.get("source_provenance", []), {**record, "pdf_url": final_url},
                    ]
                    document["sources"] = list(dict.fromkeys([*paper.get("sources", []), repository["source"]]))
                return document
        if candidates:
            notes.append("No candidate returned readable PDF pages from a supported repository.")

        if metadata.get("xml_url"):
            try:
                parsed = await _read_pmc_jats(client, metadata, table_source=table_source)
                if parsed.get("has_body"):
                    return {**paper, **parsed, "provenance": "fulltext", "license": metadata.get("license_code")}
                if parsed.get("pages") and not paper.get("abstract"):
                    paper = {**paper, "abstract": parsed["pages"][0]["text"]}
            except (httpx.HTTPError, TimeoutError, OSError, ValueError, SyntaxError, DefusedXmlException):
                notes.append("The PMC JATS full text could not be read.")

        if doi and (match := COPERNICUS_DOI.fullmatch(doi)):
            try:
                parsed = await _read_copernicus_jats(client, match)
                if parsed["has_body"]:
                    source = {"source": "Copernicus Publications", "external_id": doi, "url": parsed["fulltext_url"]}
                    return {
                        **paper, **parsed, "url": parsed["fulltext_url"], "provenance": "fulltext",
                        "sources": list(dict.fromkeys([*paper.get("sources", []), source["source"]])),
                        "source_provenance": [*paper.get("source_provenance", []), source],
                    }
            except (httpx.HTTPError, TimeoutError, OSError, ValueError, SyntaxError, DefusedXmlException):
                notes.append("The publisher XML full text could not be verified.")

    if core_text := paper.get("core_text"):
        # These chunks locate wording in the CORE record, which supplies no page numbers.
        pages = [{
            "page": None, "text": part, "locator": f"CORE text · part {index}", "source_url": core_text["url"],
        } for index, part in enumerate(wrap(core_text["text"], width=2600, break_on_hyphens=False), 1)]
        return {
            **paper, "pages": pages, "figures": [], "provenance": "fulltext", "fulltext_format": "core_text",
            "fulltext_url": core_text["url"],
        }

    abstract = paper.get("abstract")
    return {
        **paper, "provenance": "abstract" if abstract else "metadata",
        "pages": [{
            "page": None, "text": abstract, "section": "Abstract", "locator": "Abstract",
        }] if abstract else [],
        "figures": [], "retrieval_notes": notes or ["No permitted public full-text copy was found."],
    }
