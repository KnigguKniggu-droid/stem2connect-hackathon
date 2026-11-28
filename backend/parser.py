"""Extract traceable evidence from paper files and repository text."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import socket
from ipaddress import ip_address
from pathlib import Path
from tempfile import NamedTemporaryFile
from textwrap import wrap
from urllib.parse import quote, unquote, urljoin, urlsplit

import httpx
import pymupdf as fitz
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from .fetcher import USER_AGENT, link, normalize_doi, normalize_pmc

PDF_LIMIT = 24 * 1024 * 1024
XML_LIMIT = 5 * 1024 * 1024
PAGE_LIMIT = 60
FIGURE_LIMIT = 8
PMC_BUCKET = "https://pmc-oa-opendata.s3.amazonaws.com/"
COPERNICUS_DOI = re.compile(
    r"10\.5194/([a-z][a-z0-9]{1,15})-([1-9][0-9]{0,3})-([1-9][0-9]{0,6})-((?:19|20)[0-9]{2})"
)
COPERNICUS_SECTION_ID = re.compile(r"Ch[0-9]+\.S[0-9]+(?:\.S+\d+)*")
PUBLISHER_CHUNK_LIMIT = 2500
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
    "pmc-oa-opendata.s3.amazonaws.com", "osti.gov", "nasa.gov",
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
    if not trusted and not host.endswith(ACADEMIC_SUFFIXES):
        raise ValueError("Full-text host is outside the supported repository list")
    addresses = await asyncio.get_running_loop().getaddrinfo(
        host, 443, type=socket.SOCK_STREAM,
    )
    if not addresses or any(not ip_address(result[4][0]).is_global for result in addresses):
        raise ValueError("Full-text host did not resolve to public addresses")


async def _download(client: httpx.AsyncClient, url: str, maximum: int) -> tuple[bytes, str]:
    async with asyncio.timeout(16):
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
                content_length = response.headers.get("content-length")
                if content_length and content_length.isdecimal() and int(content_length) > maximum:
                    raise ValueError("Full-text file exceeded the download limit")
                data = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=64 * 1024):
                    if len(data) + len(chunk) > maximum:
                        raise ValueError("Full-text file exceeded the download limit")
                    data.extend(chunk)
                return bytes(data), url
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


def parse_pdf(data: bytes, paper_id: str, source_url: str | None = None) -> dict:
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
    return {
        "pages": pages, "figures": figures, "fulltext_format": "pdf", "fulltext_url": source_url,
        "page_count": page_count, "pages_scanned": min(page_count, PAGE_LIMIT),
    }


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


async def _read_pmc_jats(client: httpx.AsyncClient, metadata: dict) -> dict:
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


async def load_paper(paper: dict) -> dict:
    """Prefer a located paper file, then repository text, then the abstract."""
    notes = []
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(9, connect=5), headers={"User-Agent": USER_AGENT},
        follow_redirects=False, trust_env=False,
    ) as client:
        doi = normalize_doi(paper.get("doi"))
        pmcid = normalize_pmc(paper.get("pmc_id"))
        metadata = {}
        if pmcid:
            try:
                metadata = await _pmc_assets(client, pmcid, doi)
            except (httpx.HTTPError, TimeoutError, OSError, ValueError, SyntaxError, DefusedXmlException):
                notes.append("PMC open-access record could not be retrieved.")

        pmc_pdf = _bucket_url(metadata.get("pdf_url"), metadata.get("version_id") or "")
        mirror, mirror_sha256 = VERIFIED_PDF_MIRRORS.get(doi, ({}, ""))
        mirror_pdf = mirror.get("pdf_url")
        candidates = list(dict.fromkeys(
            url for url in [pmc_pdf, paper.get("pdf_url"), *(paper.get("pdf_urls") or []), mirror_pdf]
            if isinstance(url, str)
        ))
        for url in candidates[:3]:
            try:
                data, final_url = await _download(client, url, PDF_LIMIT)
                from_mirror = mirror_pdf is not None and mirror_pdf in (url, final_url)
                if from_mirror and hashlib.sha256(data).hexdigest() != mirror_sha256:
                    notes.append("The institutional PDF did not match the verified publisher copy.")
                    continue
                parsed = await asyncio.to_thread(
                    parse_pdf, data, paper.get("paper_id") or paper["title"], final_url,
                )
            except (httpx.HTTPError, TimeoutError, OSError, ValueError, RuntimeError):
                continue
            if parsed["pages"]:
                if url == pmc_pdf and not parsed["figures"]:
                    try:
                        jats = await _read_pmc_jats(client, metadata)
                        parsed["figures"] = jats.get("figures", [])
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
                return document
        if candidates:
            notes.append("No candidate returned readable PDF pages from a supported repository.")

        if metadata.get("xml_url"):
            try:
                parsed = await _read_pmc_jats(client, metadata)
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
