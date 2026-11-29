"""Recognize an explicit arXiv edition independently of its canonical DOI."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from urllib.parse import unquote

_MONTH = "(?:0[1-9]|1[0-2])"
_MODERN = rf"[0-9]{{2}}{_MONTH}\.[0-9]{{4,5}}"
_ARCHIVE = "[a-z][a-z0-9-]*"
_LEGACY_NUMBER = rf"[0-9]{{2}}{_MONTH}[0-9]{{3}}"
_VERSION = "v(?P<version>[1-9][0-9]*)"
_INPUT_PIN = rf"(?P<identifier>{_MODERN}|{_ARCHIVE}(?:\.[a-z]{{2}})?/{_LEGACY_NUMBER}){_VERSION}"
ARXIV_PIN = re.compile(rf"(?:{_MODERN}|{_ARCHIVE}/{_LEGACY_NUMBER})v[1-9][0-9]*")
_REFERENCE = re.compile(
    rf"(?<![\w./@-])(?:arxiv:\s*|10\.48550/arxiv\.|"
    rf"https?://(?:(?:www|export)\.)?arxiv\.org/(?:abs|pdf|html)/|"
    rf"https?://(?:dx\.)?doi\.org/10\.48550/arxiv\.){_INPUT_PIN}"
    r"(?:\.pdf)?(?![\w/-]|\.[\w.])",
    re.IGNORECASE | re.ASCII,
)


@dataclass(frozen=True)
class ArxivEdition:
    identifier: str
    version: int

    def __post_init__(self):
        if type(self.version) is not int or not ARXIV_PIN.fullmatch(self.pin):
            raise ValueError("An arXiv edition requires a canonical name and positive version")

    @property
    def pin(self) -> str:
        return f"{self.identifier}v{self.version}"

    @property
    def doi(self) -> str:
        return f"10.48550/arxiv.{self.identifier}"

    @property
    def abstract_url(self) -> str:
        return f"https://arxiv.org/abs/{self.pin}"

    @property
    def pdf_url(self) -> str:
        return f"https://arxiv.org/pdf/{self.pin}"

    @property
    def html_url(self) -> str:
        return f"https://arxiv.org/html/{self.pin}"


def arxiv_editions(text: str) -> tuple[ArxivEdition, ...]:
    """Return distinct explicit editions in order of first occurrence."""
    editions: dict[ArxivEdition, None] = {}
    for match in _REFERENCE.finditer(unquote(text)):
        identifier = match["identifier"].lower()
        if "/" in identifier:
            archive, number = identifier.split("/", 1)
            identifier = f"{archive.split('.', 1)[0]}/{number}"
        try:
            editions[ArxivEdition(identifier, int(match["version"]))] = None
        except ValueError:
            continue
    return tuple(editions)


def arxiv_metadata(edition: ArxivEdition) -> dict:
    """Build the direct lookup row without assuming the edition is retrievable."""
    paper_key = hashlib.sha256(f"doi:{edition.doi}".encode()).hexdigest()[:20]
    return {
        "paper_id": f"paper-{paper_key}", "doi": edition.doi, "title": f"arXiv:{edition.pin}",
        "url": edition.abstract_url, "sources": ["arXiv"],
    }
