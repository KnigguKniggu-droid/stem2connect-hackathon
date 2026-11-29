"""Build a named-study RMSE decision from a verified result and its conditions."""

from decimal import Decimal, localcontext
from operator import ge, gt, le, lt

from .fetcher import normalize_doi
from .rmse_pdf_retrieval import NamedRmseRequest, ScopedRmseMeasurement
from .schemas import Evidence, MatrixRow, Paper, PaperFinding, Risk
from .scoped_units import convert_scoped_unit

# Change these tags when the checks required to trust a saved comparison change.
VERIFIED_RMSE_METHOD = "verified named RMSE comparison (scope v2)"
OPEN_RMSE_METHOD = "named RMSE remains open (scope v2)"
_RELATIONS = {"<": (lt, "below"), "<=": (le, "at most"), ">": (gt, "above"), ">=": (ge, "at least")}
RMSE_DIMENSION = "RMSE threshold in the named study"


def _context(evidence: Evidence) -> Evidence:
    return evidence if evidence.stance == "CONTEXT" else evidence.model_copy(update={"stance": "CONTEXT"})


def _key(evidence: Evidence) -> tuple[str, str, str, str]:
    return evidence.paper_id, evidence.locator, evidence.quote, evidence.url


def _decision(request: NamedRmseRequest, value: Decimal, unit: str) -> tuple[str, str] | None:
    relation = _RELATIONS.get(request.operator)
    cutoff = convert_scoped_unit(request.threshold, request.unit, unit)
    if relation is None or cutoff is None:
        return None
    compare, phrase = relation
    # Check the rounding interval in the original unit used by the source.
    with localcontext() as context:
        context.prec = max(context.prec, len(value.as_tuple().digits) + 1)
        half_digit = Decimal("0.5").scaleb(value.as_tuple().exponent)
        lower = compare(max(Decimal(0), value - half_digit), cutoff)
        upper = compare(value + half_digit, cutoff)
    if lower != upper:
        return None
    direction = "SUPPORTS" if lower else "REFUTES"
    result = f"The study reports {value:f} {unit} RMSE for the cited conditions."
    outcome = "satisfies" if lower else "rules out"
    conclusion = f"The reported value {outcome} an RMSE {phrase} {request.threshold:f} {request.unit}."
    return direction, f"{result} {conclusion}"


def qualify_rmse_paper(
    paper: Paper, hypothesis: str, request: NamedRmseRequest, measurement: ScopedRmseMeasurement | None,
) -> Paper:
    retained = [_context(item) for item in paper.evidence]
    findings = [item.model_copy(update={
        "evidence": _context(item.evidence),
        "summary": "The cited passage provides context for the requested RMSE comparison.",
    }) for item in paper.findings]
    if normalize_doi(paper.doi) != request.doi or measurement is None:
        return paper.model_copy(update={"evidence": retained, "findings": findings})

    source, condition = _context(measurement.evidence), measurement.condition
    if not source.verified or source.paper_id != paper.paper_id:
        return paper.model_copy(update={"evidence": retained, "findings": findings})
    sources = [source]
    context = tuple(_context(item) for item in (condition, measurement.definition) if item is not None)
    if condition and all(item.verified and item.paper_id == paper.paper_id for item in context):
        used = {_key(source)}
        for item in context:
            if _key(item) not in used:
                sources.append(item)
                used.add(_key(item))
        if decision := _decision(request, measurement.value, measurement.unit):
            stance, summary = decision
            sources[0] = source.model_copy(update={"stance": stance})
            finding = PaperFinding(kind="CLAIM", summary=summary, evidence=sources[0])
            finding._verified_rmse_hypothesis = hypothesis
            finding._verified_rmse_context = context
            findings.insert(0, finding)
    found_keys = {_key(item) for item in sources}
    sources.extend(item for item in retained if _key(item) not in found_keys)
    findings = [item for item in findings if item._verified_rmse_hypothesis == hypothesis or _key(item.evidence) not in found_keys]
    return paper.model_copy(update={"evidence": sources, "findings": findings})


def synthesize_rmse(
    hypothesis: str, papers: list[Paper], request: NamedRmseRequest,
) -> tuple[list[MatrixRow], list[Risk], dict[str, str], str]:
    named = [paper for paper in papers if normalize_doi(paper.doi) == request.doi]
    trusted = [
        finding for paper in named for finding in paper.findings
        if finding._verified_rmse_hypothesis == hypothesis
        and finding.evidence.verified and finding.evidence.paper_id == paper.paper_id
        and finding.evidence in paper.evidence and finding._verified_rmse_context
        and {_key(item) for item in finding._verified_rmse_context}.issubset({_key(item) for item in paper.evidence})
    ]
    if len(trusted) == 1:
        finding = trusted[0]
        others = {_key(item): item for item in finding._verified_rmse_context if _key(item) != _key(finding.evidence)}
        citations = [finding.evidence, *others.values()]
        row = MatrixRow(dimension=RMSE_DIMENSION, status="SINGLE_STUDY",
                        consensus_summary=finding.summary, evidence=citations)
        risk = Risk(risk_id="RISK_01", severity="MEDIUM", title="Match the reported measurement conditions",
                    description="Changing the measurement conditions can change the result.",
                    mitigation="Record the measurement method, settings, and RMSE units for each follow-up run.",
                    evidence=[_context(item) for item in citations])
        return [row], [risk], {}, VERIFIED_RMSE_METHOD

    context = [_context(item) for paper in (named or papers) for item in paper.evidence if item.verified][:5]
    row = MatrixRow(dimension=RMSE_DIMENSION, status="UNTESTED", evidence=context,
                    consensus_summary="The retrieved excerpts leave the requested RMSE threshold comparison unresolved.")
    return [row], [], {}, OPEN_RMSE_METHOD


def cached_rmse_needs_review(method: str | None) -> bool:
    # A saved excerpt can preserve the number and its units while omitting its measurement conditions.
    return method not in (VERIFIED_RMSE_METHOD, OPEN_RMSE_METHOD)


def label_cached_rmse(papers: list[Paper], rows: list[MatrixRow], request: NamedRmseRequest) -> list[MatrixRow]:
    if len(rows) != 1 or rows[0].status != "UNTESTED" or rows[0].dimension != RMSE_DIMENSION:
        return rows
    row = rows[0]
    for paper in papers:
        if normalize_doi(paper.doi) != request.doi:
            continue
        if any(
            finding.kind == "CLAIM" and finding.summary == row.consensus_summary
            and finding.evidence.verified and finding.evidence.paper_id == paper.paper_id
            and finding.evidence.stance in ("SUPPORTS", "REFUTES")
            and finding.evidence in row.evidence and finding.evidence in paper.evidence
            for finding in paper.findings
        ):
            return [MatrixRow.model_validate({**row.model_dump(), "status": "SINGLE_STUDY"})]
    return rows


def reopen_cached_rmse(papers: list[Paper], rows: list[MatrixRow], request: NamedRmseRequest) -> MatrixRow:
    # Older caches can contain citations attached to the matrix but absent from the paper's excerpts.
    citations = {_key(item): _context(item) for row in rows for item in row.evidence}
    if not citations:
        named = [paper for paper in papers if normalize_doi(paper.doi) == request.doi]
        context = [_context(item) for paper in (named or papers) for item in paper.evidence if item.verified][:5]
    else:
        context = list(citations.values())
    return MatrixRow(
        dimension=RMSE_DIMENSION, status="UNTESTED", evidence=context,
        consensus_summary=(
            "The saved excerpts leave the requested RMSE threshold comparison unresolved. "
            "Run a fresh analysis to check the measurement conditions in the full source."
        ),
    )
