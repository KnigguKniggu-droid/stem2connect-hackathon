import re

from .arxiv_edition import ArxivEdition, arxiv_editions, arxiv_metadata
from .arxiv_table import ArxivTableResult, arxiv_table_request
from .benchmarks import starter_for
from .fetcher import normalize_doi, requested_dois_in
from .schemas import AnalysisResponse, Evidence, MatrixRow, Paper, PaperFinding, TableMeasurement


ARXIV_TABLE_METHOD = "exact arXiv edition and table cell checked"
ARXIV_OPEN_METHOD = "requested arXiv evidence unresolved"
VERSION_NOTICE = "The requested arXiv edition could not be verified. Its result remains unresolved."
TABLE_NOTICE = "The exact measurement for the requested table, row, column and metric could not be verified in this edition."
SCOPE_NOTICE = "Review one explicitly versioned arXiv study per claim to keep the evidence tied to its source."
TABLE_MENTION = re.compile(r"\b(?:tables?|tab\.)\s+(?:[A-Za-z][.-]?)?\d+\b", re.I)


def arxiv_target(hypothesis: str) -> tuple[tuple[ArxivEdition, ...], ArxivEdition | None]:
    editions = arxiv_editions(hypothesis)
    if len(editions) != 1:
        return editions, None
    edition = editions[0]
    accepted = {edition.doi, f"{edition.doi}v{edition.version}"}
    if any(doi not in accepted for doi in requested_dois_in(hypothesis)):
        return editions, None
    return editions, edition


def asks_for_arxiv_table(hypothesis: str) -> bool:
    return TABLE_MENTION.search(hypothesis) is not None


def paper_matches_edition(paper: Paper, edition: ArxivEdition) -> bool:
    return normalize_doi(paper.doi) == edition.doi and paper.arxiv_version == edition.pin


def _explain_measurement(evidence: Evidence) -> str:
    measurement = evidence.table_measurement
    if measurement is None:
        raise ValueError("A versioned table result requires a table measurement.")
    direction = "supports" if evidence.stance == "SUPPORTS" else "refutes"
    return (
        f"{evidence.locator} reports {measurement.value}% for {measurement.row_value} in the "
        f"{measurement.column_header} column ({measurement.metric_header}). "
        f"This {direction} the stated percentage comparison."
    )


def arxiv_table_finding(paper: Paper, edition: ArxivEdition, result: ArxivTableResult) -> PaperFinding:
    evidence = Evidence(
        paper_id=paper.paper_id, source_badge="arXiv versioned table", stance=result.stance,
        quote="", locator=result.locator, url=f"{edition.html_url}#{result.table_anchor}",
        table_measurement=TableMeasurement(
            value=result.value, unit="%", metric_header=result.metric_header,
            row_header=result.row_header, row_value=result.row_value, column_header=result.column_header,
            arxiv_version=edition.pin,
        ),
    )
    return PaperFinding(kind="CLAIM", summary=_explain_measurement(evidence), evidence=evidence)


def arxiv_table_row(evidence: Evidence) -> MatrixRow:
    return MatrixRow(
        dimension="Reported value in the requested arXiv table", status="SINGLE_STUDY",
        consensus_summary=_explain_measurement(evidence), evidence=[evidence],
    )


def arxiv_open_row(reason: str) -> MatrixRow:
    return MatrixRow(dimension="Evidence for the requested arXiv edition", status="UNTESTED", consensus_summary=reason)


def reopen_versioned_arxiv(analysis: AnalysisResponse) -> bool:
    if analysis.mode != "live":
        return False
    editions, edition = arxiv_target(analysis.hypothesis)
    if not editions:
        return False

    paper = next((paper for paper in analysis.papers if edition and paper_matches_edition(paper, edition)), None)
    table = asks_for_arxiv_table(analysis.hypothesis)
    if paper and len(analysis.papers) == 1 and not table:
        return True
    if paper and table and (request := arxiv_table_request(analysis.hypothesis)):
        matches = []
        for item in paper.evidence:
            cell = item.table_measurement
            if cell and cell.arxiv_version == edition.pin and item.paper_id == paper.paper_id and request.matches_cell(
                locator=item.locator, row_header=cell.row_header, row_value=cell.row_value,
                column_header=cell.column_header, metric_header=cell.metric_header, value=cell.value,
                stance=item.stance,
            ):
                matches.append(item)
        if len(matches) == 1:
            evidence = matches[0]
            paper.evidence = [evidence]
            paper.findings = [PaperFinding(kind="CLAIM", summary=_explain_measurement(evidence), evidence=evidence)]
            analysis.papers = [paper]
            analysis.synthesis_matrix = [arxiv_table_row(evidence)]
            analysis.premortem_risks = []
            analysis.starter_code = starter_for(analysis.hypothesis, {})
            analysis.stats.papers_analyzed = 1
            analysis.stats.contradictions_found = 0
            return True

    if paper:
        paper.evidence = []
        paper.findings = []
        paper.setup_evidence = {}
        analysis.papers = [paper]
    elif edition:
        analysis.papers = [Paper.model_validate(arxiv_metadata(edition))]
    else:
        analysis.papers = []
    reason = TABLE_NOTICE if paper and table else VERSION_NOTICE if edition else SCOPE_NOTICE
    analysis.synthesis_matrix = [arxiv_open_row(reason)]
    analysis.premortem_risks = []
    analysis.starter_code = starter_for(analysis.hypothesis, {})
    analysis.stats.papers_analyzed = 0
    analysis.stats.contradictions_found = 0
    # Discard a legacy verdict without claiming this request just fetched an edition.
    if not any(ARXIV_OPEN_METHOD in warning for warning in analysis.warnings):
        analysis.warnings = [f"Extraction: saved evidence could not be rebound. Synthesis: {ARXIV_OPEN_METHOD}."]
        analysis.source_reports = []
        analysis.stats.institutes_queried = []
        analysis.stats.paper_candidates = len(analysis.papers)
    return True
