"""Resolve explicitly named findings in two supported publisher articles."""

from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter
import uuid
from xml.etree.ElementTree import ParseError

import httpx

from . import publisher_hess_prose, publisher_wes_prose
from .benchmarks import starter_for
from .fetcher import requested_dois_in
from .parser import parse_jats
from .publisher_prose_types import PublisherResult
from .publisher_table import _fetch_table_xml
from .schemas import AnalysisResponse, AnalysisStats, Evidence, MatrixRow, Paper, PaperFinding, SourceReport


DIMENSION = "Reported result under the requested conditions"
VERIFIED_METHOD = "verified publisher result comparison"
OPEN_METHOD = "requested publisher result unresolved"


@dataclass(frozen=True)
class PublisherArticle:
    doi: str
    title: str
    journal: str
    year: int
    article: str
    xml: str
    should_route: Callable[[str], bool]
    resolve: Callable[[str, dict], PublisherResult]


WES = PublisherArticle(
    "10.5194/wes-10-1943-2025",
    "Wind turbine wake detection and characterisation utilising blade loads and SCADA data: a generalised approach",
    "Wind Energy Science", 2025, "https://wes.copernicus.org/articles/10/1943/2025/",
    "https://wes.copernicus.org/articles/10/1943/2025/wes-10-1943-2025.xml",
    publisher_wes_prose.should_route, publisher_wes_prose.resolve,
)
HESS = PublisherArticle(
    "10.5194/hess-30-5999-2026",
    "Calibration using downscaled and bias-corrected satellite soil-moisture data can improve watershed model representation of soil-moisture variability",
    "Hydrology and Earth System Sciences", 2026, "https://hess.copernicus.org/articles/30/5999/2026/",
    "https://hess.copernicus.org/articles/30/5999/2026/hess-30-5999-2026.xml",
    publisher_hess_prose.should_route, publisher_hess_prose.resolve,
)
ARTICLES = {source.doi: source for source in (WES, HESS)}


def publisher_prose_intent(hypothesis: str) -> PublisherArticle | None:
    dois = requested_dois_in(hypothesis)
    source = ARTICLES.get(dois[0]) if len(dois) == 1 else None
    return source if source and source.should_route(hypothesis) else None


def _paper(source: PublisherArticle, *, parsed: bool = False) -> Paper:
    return Paper(
        paper_id=f"doi:{source.doi}", doi=source.doi, title=source.title, year=source.year,
        sources=[source.journal], url=source.article, provenance="publisher_jats" if parsed else "metadata",
    )


def _open_row(summary: str, evidence: list[Evidence] | None = None) -> MatrixRow:
    return MatrixRow(dimension=DIMENSION, status="UNTESTED", consensus_summary=summary, evidence=evidence or [])


async def analyze_publisher_prose(
    hypothesis: str, domain: str, source: PublisherArticle, on_stage: Callable[[str], None],
    *, cite: Callable[[dict, str, str, str], Evidence | None],
) -> AnalysisResponse:
    started = perf_counter()
    on_stage("literature_search")
    data = None
    try:
        data = await _fetch_table_xml(source.xml)
    except (httpx.HTTPError, TimeoutError, OSError, ValueError):
        pass
    fetched = perf_counter()

    document = None
    if data:
        on_stage("paper_review")
        try:
            parsed = parse_jats(data, source_url=source.article, publisher_doi=source.doi)
            if parsed["has_body"]:
                document = parsed
        except (ParseError, ValueError):
            pass
    paper = _paper(source, parsed=document is not None)
    result = PublisherResult("The exact publisher article could not be verified.")
    if document is not None:
        document.update(paper_id=paper.paper_id, doi=paper.doi, sources=paper.sources, title=paper.title, url=paper.url)
        result = source.resolve(hypothesis, document)
        if result.stance and not result.excerpts:
            result = PublisherResult("The publisher passage could not be cited with all required source details.")

    evidence = []
    for index, span in enumerate(result.excerpts):
        stance = result.stance if index == 0 and result.stance else "CONTEXT"
        item = cite(document, span.quote, span.locator, stance)
        if not item or not item.verified or item.url != f"{source.article}#{span.anchor}":
            result = PublisherResult("The publisher passage could not be cited with all required source details.")
            evidence.clear()
            break
        evidence.append(item)

    reviewed = perf_counter()
    on_stage("cross_paper_synthesis")
    paper.evidence = evidence
    if result.stance and evidence:
        paper.findings = [PaperFinding(kind="CLAIM", summary=result.summary, evidence=evidence[0])]
        row = MatrixRow(dimension=DIMENSION, status="SINGLE_STUDY", consensus_summary=result.summary, evidence=evidence)
        method = VERIFIED_METHOD
    else:
        row = _open_row(result.summary, evidence)
        method = OPEN_METHOD
    finished = perf_counter()
    report = SourceReport(
        source=source.journal, state="ok" if document is not None else "unavailable",
        detail=("Checked the original publisher XML for " if document is not None else "Could not verify the original publisher XML for ")
        + source.doi + ".",
    )
    return AnalysisResponse(
        query_id=uuid.uuid4().hex, hypothesis=hypothesis, domain=domain, papers=[paper],
        synthesis_matrix=[row], premortem_risks=[], starter_code=starter_for(hypothesis, {}), source_reports=[report],
        warnings=[f"Extraction: scoped publisher article review. Synthesis: {method}."],
        stats=AnalysisStats(
            papers_analyzed=int(bool(evidence)), paper_candidates=1, institutes_queried=[source.journal],
            stage_seconds={
                "literature_search": round(fetched - started, 3),
                "paper_review": round(reviewed - fetched, 3),
                "cross_paper_synthesis": round(finished - reviewed, 3),
                "total": round(finished - started, 3),
            },
        ),
    )


def reopen_publisher_prose(result: AnalysisResponse, source: PublisherArticle) -> None:
    """Discard older unscoped model directions for the same exact request."""
    methods = {
        f"Extraction: scoped publisher article review. Synthesis: {method}."
        for method in (OPEN_METHOD, VERIFIED_METHOD)
    }
    if methods.intersection(result.warnings) and len(result.synthesis_matrix) == len(result.papers) == 1:
        row, = result.synthesis_matrix
        paper, = result.papers
        if row.dimension == DIMENSION and paper.doi == source.doi and row.evidence == paper.evidence:
            directions = [item for item in row.evidence if item.stance in {"SUPPORTS", "REFUTES"}]
            if row.status == "UNTESTED" and not (directions or paper.findings):
                return
            if row.status == "SINGLE_STUDY" and len(directions) == len(paper.findings) == 1:
                item, = directions
                if item.verified and item.url.startswith(source.article + "#") and paper.findings[0].evidence == item:
                    return

    result.papers = [_paper(source)]
    result.synthesis_matrix = [_open_row("Run a new search to verify the outcome in the exact publisher article.")]
    result.premortem_risks = []
    result.starter_code = starter_for(result.hypothesis, {})
    result.source_reports = []
    result.stats = AnalysisStats(papers_analyzed=0, paper_candidates=1)
    result.warnings = [f"Extraction: saved result requires a new search. Synthesis: {OPEN_METHOD}."]
