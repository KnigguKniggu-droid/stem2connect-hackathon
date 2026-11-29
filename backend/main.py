import asyncio
from contextlib import asynccontextmanager
import json
import os
import re
import uuid
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from . import ablation
from .analysis_jobs import AnalysisJobs, AnalysisJobSnapshot
from .arxiv_edition import arxiv_editions
from .arxiv_review import reopen_versioned_arxiv
from .benchmarks import run_preview, starter_for
from .datasets import dataset_catalog, search_datasets
from .draft_claims import draft_claims
from .method_transfer import (
    TRANSFER_CONTEXT, TRANSFER_OPEN_METHOD, has_method_result, has_transfer_result, method_transfer_context,
    qualify_method_row, requested_method_transfer,
)
from .model_client import ModelAvailability, ModelUnavailable, model_readiness
from .named_percentage import named_percentage_request
from .pipeline import (
    NO_COMPARISON_ROWS, OPEN_PERCENTAGE_METHOD, VERIFIED_PERCENTAGE_METHOD, analyze, normalize,
    open_percentage_papers, open_percentage_row, synthesize,
)
from .publisher_prose_review import publisher_prose_intent, reopen_publisher_prose
from .publisher_review import reopen_publisher_table
from .publisher_table import publisher_table_intent
from .rmse_pdf_retrieval import named_rmse_request
from .rmse_review import (
    OPEN_RMSE_METHOD, VERIFIED_RMSE_METHOD, cached_rmse_needs_review, label_cached_rmse, qualify_rmse_paper,
    reopen_cached_rmse,
)
from .schemas import (
    AnalysisResponse, AnalyzeRequest, BenchmarkRequest, DraftClaimsRequest, DraftClaimsResponse, Figure,
    SynthesizeRequest,
)


HERE = Path(__file__).resolve().parent
load_dotenv(HERE.parent / ".env")
RUNTIME = Path(os.environ.get("VERITASLAB_RUNTIME_DIR", HERE / "runtime"))
CACHE = RUNTIME / "analyses"
STATIC = HERE / "static"
PRESETS = HERE / "presets"
CACHE.mkdir(parents=True, exist_ok=True)
STATIC.mkdir(parents=True, exist_ok=True)

PRESET_INFO = json.loads((HERE.parent / "shared" / "presets.json").read_text(encoding="utf-8"))
PRESET_IDS = {item["id"] for item in PRESET_INFO}
PLOT_AUDIT_POLICY = json.loads((HERE.parent / "shared" / "plot-audit.json").read_text(encoding="utf-8"))
PLOT_ADVISORY_PREFIX = "Browser plot suggestions for review: "
ANALYSIS_ID = re.compile(r"^[a-f0-9]{32}$")

def _new_analysis_jobs() -> AnalysisJobs:
    return AnalysisJobs(
        lambda: CACHE, lambda result: save(result),
        lambda hypothesis, domain, on_stage: analyze(hypothesis, domain, on_stage=on_stage),
    )


@asynccontextmanager
async def _lifespan(application: FastAPI):
    jobs = _new_analysis_jobs()
    application.state.analysis_jobs = jobs
    try:
        yield
    finally:
        await jobs.close()


app = FastAPI(title="STEM2Connect AI Hackathon research workbench", version="0.1.0", lifespan=_lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip() for origin in os.environ.get(
            "FRONTEND_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
        ).split(",") if origin.strip()
    ],
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type"],
)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.include_router(ablation.router)


def save(analysis: AnalysisResponse) -> None:
    temporary = CACHE / f".{uuid.uuid4().hex}.tmp"
    temporary.write_text(analysis.model_dump_json(), encoding="utf-8")
    temporary.replace(CACHE / f"{analysis.query_id}.json")


def load_preset(preset_id: str) -> AnalysisResponse:
    if preset_id not in PRESET_IDS:
        raise HTTPException(status_code=404, detail="Unknown preset.")
    try:
        return AnalysisResponse.model_validate_json(
            (PRESETS / f"{preset_id}.json").read_text(encoding="utf-8")
        )
    except (OSError, ValidationError) as error:
        raise HTTPException(status_code=503, detail="The evidence preset is unavailable.") from error


def load_analysis(query_id: str) -> AnalysisResponse:
    if query_id.startswith("preset-"):
        return load_preset(query_id.removeprefix("preset-"))
    if not ANALYSIS_ID.fullmatch(query_id):
        raise HTTPException(status_code=404, detail="Analysis not found.")
    try:
        analysis = AnalysisResponse.model_validate_json((CACHE / f"{query_id}.json").read_text(encoding="utf-8"))
    except (OSError, ValidationError) as error:
        raise HTTPException(status_code=404, detail="Analysis not found.") from error

    # Older PDF analyses could store one rendered figure under several captions.
    for paper in analysis.papers:
        figures: dict[tuple[str, int | None, str], Figure] = {}
        for figure in paper.figures:
            key = (figure.figure_id, figure.page, figure.image_url)
            first = figures.setdefault(key, figure)
            if first.tm_audit is None and figure.tm_audit is not None:
                first.tm_audit = figure.tm_audit
        paper.figures = list(figures.values())
    analysis = _reopen_analysis_evidence(analysis)
    _apply_figure_advisories(analysis, _figure_audits(analysis))
    return analysis


def _reopen_analysis_evidence(analysis: AnalysisResponse) -> AnalysisResponse:
    if reopen_versioned_arxiv(analysis):
        return analysis
    if analysis.mode == "live" and (table_key := publisher_table_intent(analysis.hypothesis)):
        reopen_publisher_table(analysis, table_key)
        return analysis
    if analysis.mode == "live" and (article := publisher_prose_intent(analysis.hypothesis)):
        reopen_publisher_prose(analysis, article)
        return analysis
    if analysis.mode == "live" and not named_rmse_request(analysis.hypothesis):
        if percentage := named_percentage_request(analysis.hypothesis, normalize=normalize):
            _reopen_saved_percentage(analysis, percentage.doi)
            return analysis
    method = requested_method_transfer(analysis.hypothesis) if analysis.mode == "live" else ""
    if not method:
        return analysis
    for paper in analysis.papers:
        paper.evidence = [method_transfer_context(item, method) for item in paper.evidence]
        for finding in paper.findings:
            checked = method_transfer_context(finding.evidence, method)
            if checked is not finding.evidence:
                finding.evidence = checked
                finding.summary = TRANSFER_CONTEXT
    analysis.synthesis_matrix = [qualify_method_row(row, method) for row in analysis.synthesis_matrix]
    has_result = has_transfer_result(analysis.papers, method)
    if not has_result:
        analysis.premortem_risks = []
        analysis.starter_code = starter_for(analysis.hypothesis, {})
    else:
        analysis.premortem_risks = [
            risk.model_copy(update={"evidence": [method_transfer_context(item, method) for item in risk.evidence]})
            for risk in analysis.premortem_risks if has_method_result(risk.evidence, method)
        ]
        risk_ids = {risk.risk_id for risk in analysis.premortem_risks}
        analysis.starter_code.risk_patches = {
            key: patch for key, patch in analysis.starter_code.risk_patches.items() if key in risk_ids
        }
    analysis.stats.contradictions_found = sum(row.status == "CONTRADICTION" for row in analysis.synthesis_matrix)
    if has_result:
        return analysis
    if warning := _synthesis_warning(analysis):
        index, prefix, _ = warning
        analysis.warnings[index] = f"{prefix}{TRANSFER_OPEN_METHOD}."
    else:
        analysis.warnings.append(f"Extraction: details unavailable in the saved result. Synthesis: {TRANSFER_OPEN_METHOD}.")
    return analysis


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "presets": [item["id"] for item in PRESET_INFO if (PRESETS / f"{item['id']}.json").is_file()],
    }


@app.get("/api/model-readiness")
async def readiness(response: Response) -> dict[str, ModelAvailability]:
    response.headers["Cache-Control"] = "no-store"
    return await model_readiness()


@app.get("/api/presets")
async def presets():
    return {"presets": PRESET_INFO}


@app.get("/api/presets/{preset_id}", response_model=AnalysisResponse)
async def preset(preset_id: str):
    return load_preset(preset_id)


@app.get("/api/datasets")
async def datasets(q: str = Query(default="", max_length=140)):
    return await search_datasets(q.strip()) if q.strip() else dataset_catalog()


@app.post("/api/draft/claims", response_model=DraftClaimsResponse)
async def review_draft(request: DraftClaimsRequest):
    if len(request.draft.strip()) < 8:
        raise HTTPException(status_code=422, detail="Enter a draft with at least eight characters.")
    return DraftClaimsResponse(claims=draft_claims(request.draft))


async def wait_for_disconnect(request: Request) -> None:
    # FastAPI has consumed the body before invoking analyze_hypothesis.
    while (await request.receive())["type"] != "http.disconnect":
        pass


@app.post("/api/analyze", response_model=AnalysisResponse)
async def analyze_hypothesis(request: AnalyzeRequest, client: Request):
    hypothesis = request.hypothesis.strip()
    if len(hypothesis) < 8:
        raise HTTPException(status_code=422, detail="Enter a research question or hypothesis.")
    work = asyncio.create_task(analyze(hypothesis, request.domain.strip()))
    disconnected = asyncio.create_task(wait_for_disconnect(client))
    try:
        completed, _ = await asyncio.wait((work, disconnected), return_when=asyncio.FIRST_COMPLETED)
        if disconnected in completed:
            disconnected.result()
            raise HTTPException(status_code=499, detail="The client disconnected.")
        result = work.result()
    finally:
        work.cancel()
        disconnected.cancel()
        await asyncio.gather(work, disconnected, return_exceptions=True)
    save(result)
    return result


@app.put("/api/analysis-jobs/{job_id}", status_code=202, response_model_exclude_none=True)
async def start_analysis_job(job_id: str, body: AnalyzeRequest, request: Request, response: Response) -> AnalysisJobSnapshot:
    hypothesis = body.hypothesis.strip()
    if len(hypothesis) < 8:
        raise HTTPException(
            status_code=422, detail="Enter a research question or hypothesis.", headers={"Cache-Control": "no-store"},
        )
    response.headers["Cache-Control"] = "no-store"
    return request.app.state.analysis_jobs.start(job_id, hypothesis, body.domain.strip())


@app.get("/api/analysis-jobs/{job_id}", response_model_exclude_none=True)
async def analysis_job_status(job_id: str, request: Request, response: Response) -> AnalysisJobSnapshot:
    response.headers["Cache-Control"] = "no-store"
    return request.app.state.analysis_jobs.snapshot(job_id)


@app.delete("/api/analysis-jobs/{job_id}", response_model_exclude_none=True)
async def cancel_analysis_job(job_id: str, request: Request, response: Response) -> AnalysisJobSnapshot:
    response.headers["Cache-Control"] = "no-store"
    return request.app.state.analysis_jobs.cancel(job_id)


@app.get("/api/analysis-jobs/{job_id}/result")
async def analysis_job_result(job_id: str, request: Request, response: Response) -> AnalysisResponse:
    snapshot = request.app.state.analysis_jobs.snapshot(job_id)
    response.headers["Cache-Control"] = "no-store"
    if snapshot.status != "completed":
        raise HTTPException(
            status_code=409, detail="Analysis job result is not available.", headers={"Cache-Control": "no-store"},
        )
    try:
        return load_analysis(job_id)
    except HTTPException as error:
        error.headers = {**(error.headers or {}), "Cache-Control": "no-store"}
        raise


def _attach_figure_audits(result: AnalysisResponse, request: SynthesizeRequest) -> list[tuple[str, dict]]:
    by_figure = {(flag.paper_id, flag.figure_id): flag for flag in request.figure_audits}
    for paper in result.papers:
        for figure in paper.figures:
            flag = by_figure.get((paper.paper_id, figure.figure_id))
            if flag:
                figure.tm_audit = flag.model_dump(exclude={"paper_id", "figure_id"})
    return _figure_audits(result)


def _figure_audits(result: AnalysisResponse) -> list[tuple[str, dict]]:
    return [(paper.paper_id, figure.tm_audit) for paper in result.papers for figure in paper.figures if figure.tm_audit]


def _apply_figure_advisories(result: AnalysisResponse, audits: list[tuple[str, dict]]) -> None:
    if not audits:
        return
    suggestions = []
    flag_count = 0
    audited_papers = set()
    for paper_id, audit in audits:
        audited_papers.add(paper_id)
        label, confidence = audit.get("predicted_class"), audit.get("confidence")
        confident = (
            isinstance(label, str) and bool(label.strip())
            and type(confidence) in (int, float) and PLOT_AUDIT_POLICY["flag_threshold"] <= confidence <= 1
        )
        if confident:
            suggestions.append((paper_id, f"{label} ({confidence:.0%})"))
        flagged = confident and label.strip() != PLOT_AUDIT_POLICY["clean_class"] and audit.get("is_anomalous") is True
        audit["is_anomalous"] = flagged
        flag_count += flagged
    result.stats.figures_audited = len(audits)
    result.stats.anomalous_figures_flagged = flag_count
    for row in result.synthesis_matrix:
        if row.visual_audit_note and not row.visual_audit_note.startswith(PLOT_ADVISORY_PREFIX):
            continue
        related = {entry.paper_id for entry in row.evidence}
        if not related.isdisjoint(audited_papers):
            hints = [hint for paper_id, hint in suggestions if paper_id in related]
            row.visual_audit_note = PLOT_ADVISORY_PREFIX + "; ".join(hints[:3]) if hints else ""


def _fallback_method(method: str) -> bool:
    return method in ("deterministic fallback", "insufficient evidence") or method.endswith(f"({NO_COMPARISON_ROWS})")


def _synthesis_warning(result: AnalysisResponse) -> tuple[int, str, str] | None:
    for index, warning in enumerate(result.warnings):
        extraction, marker, method = warning.partition(" Synthesis: ")
        if warning.startswith("Extraction: ") and marker:
            return index, extraction + marker, method.removesuffix(".")
    return None


def _reopen_saved_percentage(result: AnalysisResponse, doi: str) -> None:
    warning = _synthesis_warning(result)
    if warning and warning[2] in (VERIFIED_PERCENTAGE_METHOD, OPEN_PERCENTAGE_METHOD):
        return
    result.papers = open_percentage_papers(result.papers)
    result.synthesis_matrix = [open_percentage_row(result.papers, doi)]
    result.premortem_risks = []
    result.starter_code = starter_for(result.hypothesis, {})
    result.stats.contradictions_found = 0
    if warning:
        index, prefix, _ = warning
        result.warnings[index] = f"{prefix}{OPEN_PERCENTAGE_METHOD}."
    else:
        result.warnings.append(f"Extraction: details unavailable in the saved result. Synthesis: {OPEN_PERCENTAGE_METHOD}.")


@app.post("/api/synthesize", response_model=AnalysisResponse)
async def synthesize_figures(request: SynthesizeRequest):
    result = load_analysis(request.query_id)
    if result.mode == "live" and not arxiv_editions(result.hypothesis) and (
        publisher_table_intent(result.hypothesis) or publisher_prose_intent(result.hypothesis)
    ):
        return result
    audits = _attach_figure_audits(result, request)
    warning = _synthesis_warning(result)

    edition_scoped = result.mode == "live" and bool(arxiv_editions(result.hypothesis))
    rmse_request = named_rmse_request(result.hypothesis) if result.mode == "live" and not edition_scoped else None
    if rmse_request and cached_rmse_needs_review(warning[2] if warning else None):
        result.papers = [qualify_rmse_paper(paper, result.hypothesis, rmse_request, None) for paper in result.papers]
        result.synthesis_matrix = [reopen_cached_rmse(result.papers, result.synthesis_matrix, rmse_request)]
        result.premortem_risks = []
        result.starter_code = starter_for(result.hypothesis, {})
        result.stats.contradictions_found = 0
        if warning:
            index, prefix, _ = warning
            result.warnings[index] = f"{prefix}{OPEN_RMSE_METHOD}."
        else:
            result.warnings.append(f"Extraction: details unavailable in the saved result. Synthesis: {OPEN_RMSE_METHOD}.")
    elif rmse_request and warning and warning[2] == VERIFIED_RMSE_METHOD:
        result.synthesis_matrix = label_cached_rmse(result.papers, result.synthesis_matrix, rmse_request)
    elif (
        audits and result.mode == "live" and not edition_scoped and warning and _fallback_method(warning[2])
        and any(item.verified for paper in result.papers for item in paper.evidence)
    ):
        source_papers = [paper.model_copy(deep=True) for paper in result.papers]
        for paper in source_papers:
            for figure in paper.figures:
                figure.tm_audit = None
        try:
            retry = await synthesize(result.hypothesis, source_papers)
        except ModelUnavailable:
            retry = None

        # Other refreshes may have persisted audits or recovered the analysis during the retry.
        result = load_analysis(request.query_id)
        audits = _attach_figure_audits(result, request)
        warning = _synthesis_warning(result)
        if retry and warning and _fallback_method(warning[2]):
            rows, risks, controls, method = retry
            if not _fallback_method(method) and any(item.verified for row in rows for item in row.evidence):
                result.synthesis_matrix = rows
                result.premortem_risks = risks
                result.starter_code = starter_for(result.hypothesis, controls)
                result.stats.contradictions_found = sum(row.status == "CONTRADICTION" for row in rows)
                index, prefix, _ = warning
                result.warnings[index] = f"{prefix}{method}."

    _apply_figure_advisories(result, audits)
    if result.mode == "live":
        save(result)
    return result


@app.post("/api/benchmark")
async def benchmark(request: BenchmarkRequest):
    result = load_analysis(request.query_id)
    selected = [
        result.starter_code.risk_patches[risk] for risk in dict.fromkeys(request.risk_ids)
        if risk in result.starter_code.risk_patches
    ]
    rows, notes = await asyncio.to_thread(run_preview, result.hypothesis, selected)
    return {"results": rows, "notes": notes}
