from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, PrivateAttr, model_serializer, model_validator


MATRIX_STATES = Literal["CONSENSUS", "CONTRADICTION", "CONFOUNDED", "SINGLE_STUDY", "UNTESTED"]
PAPER_FINDING_KINDS = Literal["CLAIM", "SETUP", "LIMITATION", "NEGATIVE_RESULT"]


class AnalyzeRequest(BaseModel):
    hypothesis: str = Field(min_length=8, max_length=4000)
    domain: str = Field(default="AI and computer systems", max_length=120)


class FigureAudit(BaseModel):
    paper_id: str = Field(max_length=300)
    figure_id: str = Field(max_length=160)
    predicted_class: str = Field(max_length=150)
    confidence: float = Field(ge=0, le=1)
    is_anomalous: bool


class SynthesizeRequest(BaseModel):
    query_id: str = Field(max_length=120)
    figure_audits: list[FigureAudit] = Field(max_length=80)


class BenchmarkRequest(BaseModel):
    query_id: str = Field(max_length=120)
    risk_ids: list[str] = Field(default_factory=list, max_length=30)


class SourceQueryReport(BaseModel):
    query: str
    state: str
    count: int = Field(default=0, ge=0)


class SourceReport(BaseModel):
    source: str
    state: str
    detail: str = ""
    queries: list[SourceQueryReport] = Field(default_factory=list)


class PaperSetup(BaseModel):
    hardware: str = ""
    precision: str = ""
    dataset_or_workload: str = ""
    model: str = ""
    metric: str = ""
    context_length: str = ""


class Evidence(BaseModel):
    paper_id: str
    source_badge: str
    stance: str = "CONTEXT"
    quote: str
    page: int | None = None
    locator: str = ""
    url: str = ""
    verified: bool = False
    citation_summary: str | None = Field(default=None, min_length=1, max_length=360)

    @model_validator(mode="after")
    def cited_summary_requires_an_exact_page(self):
        if self.citation_summary is None:
            return self
        if not self.citation_summary.strip() or self.quote or self.verified:
            raise ValueError("A cited summary must contain original text without a quote or exact-match flag.")
        if self.page is None or self.page < 1 or self.locator != f"PDF page {self.page}":
            raise ValueError("A cited summary must name its exact PDF page.")
        url = urlsplit(self.url)
        if (
            not self.url.startswith("https://") or not url.hostname or url.username or url.password
            or url.fragment != f"page={self.page}"
        ):
            raise ValueError("A cited summary must link directly to its exact HTTPS PDF page.")
        return self

    @model_serializer(mode="wrap")
    def omit_unused_summary(self, handler):
        result = handler(self)
        if self.citation_summary is None:
            result.pop("citation_summary", None)
        return result


class PaperFinding(BaseModel):
    _verified_latency_hypothesis: str | None = PrivateAttr(default=None)
    _verified_percentage_hypothesis: str | None = PrivateAttr(default=None)
    _verified_rmse_hypothesis: str | None = PrivateAttr(default=None)
    _verified_rmse_context: tuple[Evidence, ...] = PrivateAttr(default=())
    kind: PAPER_FINDING_KINDS
    summary: str
    evidence: Evidence


class Figure(BaseModel):
    figure_id: str
    image_url: str
    caption: str = ""
    page: int | None = None
    locator: str | None = None
    tm_audit: dict | None = None


class PaperSource(BaseModel):
    source: str
    external_id: str | None = None
    url: str | None = None
    pdf_url: str | None = None
    license: str | None = None
    institutions: list[str] = Field(default_factory=list)
    venue: str | None = None
    citation_count: int | None = Field(default=None, ge=0)


class Paper(BaseModel):
    paper_id: str
    title: str
    sources: list[str]
    source_provenance: list[PaperSource] = Field(default_factory=list)
    year: int | None = None
    url: str = ""
    pdf_url: str = ""
    doi: str = ""
    setup: PaperSetup = Field(default_factory=PaperSetup)
    setup_evidence: dict[str, Evidence] = Field(default_factory=dict)
    figures: list[Figure] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    findings: list[PaperFinding] = Field(default_factory=list)
    provenance: str = "metadata"


class MatrixRow(BaseModel):
    dimension: str
    status: MATRIX_STATES
    consensus_summary: str
    confounding_factor: str = ""
    visual_audit_note: str = ""
    evidence: list[Evidence] = Field(default_factory=list)

    @model_validator(mode="after")
    def distinct_sources_for_comparison(self):
        verified_papers = {item.paper_id for item in self.evidence if item.verified}
        if self.status in ("CONSENSUS", "CONTRADICTION") and len(verified_papers) < 2:
            self.status = "UNTESTED"
        if self.status == "SINGLE_STUDY":
            directions = {item.stance for item in self.evidence if item.verified and item.stance in ("SUPPORTS", "REFUTES")}
            if len(verified_papers) != 1 or len(directions) != 1:
                self.status = "UNTESTED"
        return self


class Risk(BaseModel):
    risk_id: str
    severity: Literal["HIGH", "MEDIUM", "LOW"]
    title: str
    description: str
    mitigation: str
    enabled_by_default: bool = False
    evidence: list[Evidence] = Field(default_factory=list)


class StarterCode(BaseModel):
    language: Literal["python"] = "python"
    filename: str
    base_code: str
    risk_patches: dict[str, str] = Field(default_factory=dict)
    benchmark_profile: Literal["quantization", "long-context", "generic"] | None = None


class AnalysisStats(BaseModel):
    papers_analyzed: int = 0
    institutes_queried: list[str] = Field(default_factory=list)
    contradictions_found: int = 0
    figures_audited: int = 0
    anomalous_figures_flagged: int = 0
    stage_seconds: dict[str, float] = Field(default_factory=dict)


class AnalysisResponse(BaseModel):
    query_id: str
    hypothesis: str
    domain: str
    mode: Literal["live", "preset", "mock"] = "live"
    stats: AnalysisStats
    papers: list[Paper]
    synthesis_matrix: list[MatrixRow]
    premortem_risks: list[Risk]
    starter_code: StarterCode
    source_reports: list[SourceReport] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
