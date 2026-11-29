"""Return a Workbench result for a named and explicitly scoped publisher table."""

from collections.abc import Callable
from time import perf_counter
import uuid

from .benchmarks import starter_for
from .publisher_catalog import PUBLISHER_TABLES
from .publisher_table import resolve_publisher_claim
from .schemas import AnalysisResponse, AnalysisStats, Evidence, MatrixRow, Paper, PaperFinding, SourceReport


DIMENSION = "Reported table comparison"
VERIFIED_METHOD = "verified publisher table comparison"
OPEN_METHOD = "requested publisher table result unresolved"


def _paper(table_key: str, *, has_verified_table: bool = False) -> Paper:
    table = PUBLISHER_TABLES[table_key]
    return Paper(
        paper_id=f"doi:{table['doi']}", doi=table["doi"], title=table["title"], year=table["year"],
        sources=[table["source"]], url=table.get("article_url", table["url"].split("#", 1)[0]),
        provenance=table.get("provenance", "publisher_jats") if has_verified_table else "metadata",
    )


def _row(summary: str, evidence: Evidence | None = None) -> MatrixRow:
    return MatrixRow(
        dimension=DIMENSION, status="SINGLE_STUDY" if evidence else "UNTESTED",
        consensus_summary=summary, evidence=[evidence] if evidence else [],
    )


async def analyze_publisher_table(
    hypothesis: str, domain: str, table_key: str, on_stage: Callable[[str], None],
) -> AnalysisResponse:
    started = perf_counter()
    reviewed_start = None

    def on_review() -> None:
        nonlocal reviewed_start
        reviewed_start = perf_counter()
        on_stage("paper_review")

    on_stage("literature_search")
    result = await resolve_publisher_claim(table_key, hypothesis, on_review=on_review)
    reviewed_end = perf_counter()
    on_stage("cross_paper_synthesis")
    table = PUBLISHER_TABLES[table_key]
    has_measurement = result.state == "verified" and result.measurement is not None and result.stance is not None
    paper = _paper(table_key, has_verified_table=has_measurement)
    evidence = None
    if has_measurement:
        evidence = Evidence(
            paper_id=paper.paper_id, source_badge=table["source"], stance=result.stance,
            locator=table["label"], url=table["url"], quote="", table_measurement=result.measurement,
        )
        paper.evidence = [evidence]
        paper.findings = [PaperFinding(kind="CLAIM", summary=result.detail, evidence=evidence)]

    reports = []
    if reviewed_start is not None or result.state == "unavailable":
        source_label = f"{table['doi']} and {table['label']}"
        source_format = table.get("source_format", "XML")
        source_detail = f"Checked the publisher {source_format} for {source_label}."
        if result.state == "unavailable":
            source_detail = f"Could not verify the publisher {source_format} for {source_label}."
        reports = [SourceReport(
            source=table["source"], state="unavailable" if result.state == "unavailable" else "ok",
            detail=source_detail,
        )]
    finished = perf_counter()
    fetched = reviewed_start if reviewed_start is not None else reviewed_end
    method = VERIFIED_METHOD if evidence else OPEN_METHOD
    return AnalysisResponse(
        query_id=uuid.uuid4().hex, hypothesis=hypothesis, domain=domain, papers=[paper],
        synthesis_matrix=[_row(result.detail, evidence)], premortem_risks=[],
        starter_code=starter_for(hypothesis, {}), source_reports=reports,
        warnings=[f"Extraction: scoped publisher table review. Synthesis: {method}."],
        stats=AnalysisStats(
            papers_analyzed=int(evidence is not None), paper_candidates=1,
            institutes_queried=[report.source for report in reports],
            stage_seconds={
                "literature_search": round(fetched - started, 3),
                "paper_review": round(reviewed_end - fetched, 3),
                "cross_paper_synthesis": round(finished - reviewed_end, 3),
                "total": round(finished - started, 3),
            },
        ),
    )


def reopen_publisher_table(result: AnalysisResponse, table_key: str) -> None:
    """Remove directions saved before this table had a scoped evidence path."""
    if len(result.synthesis_matrix) == 1 and len(result.papers) == 1:
        row, = result.synthesis_matrix
        paper, = result.papers
        if row.dimension == DIMENSION and paper.doi == PUBLISHER_TABLES[table_key]["doi"]:
            if row.status == "UNTESTED" and not (row.evidence or paper.evidence or paper.findings):
                return
            if row.status == "SINGLE_STUDY" and len(row.evidence) == 1:
                item, = row.evidence
                if (
                    item.table_measurement and item.table_measurement.publisher_table == table_key
                    and paper.evidence == [item] and len(paper.findings) == 1 and paper.findings[0].evidence == item
                ):
                    return

    result.papers = [_paper(table_key)]
    result.synthesis_matrix = [_row("Run a new search to verify the requested condition in the publisher table.")]
    result.premortem_risks = []
    result.starter_code = starter_for(result.hypothesis, {})
    result.source_reports = []
    result.stats = AnalysisStats(papers_analyzed=0, paper_candidates=1)
    result.warnings = [f"Extraction: saved result requires a new search. Synthesis: {OPEN_METHOD}."]
