import re
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, Field, PrivateAttr, model_serializer, model_validator

from .arxiv_edition import ARXIV_PIN
from .publisher_catalog import PUBLISHER_TABLES


MATRIX_STATES = Literal["CONSENSUS", "CONTRADICTION", "CONFOUNDED", "SINGLE_STUDY", "UNTESTED"]
PAPER_FINDING_KINDS = Literal["CLAIM", "SETUP", "LIMITATION", "NEGATIVE_RESULT"]
ARXIV_TABLE_ANCHOR = re.compile(r"(?:(?:S{1,3}x?|A)[1-9][0-9]*\.){0,8}T([1-9][0-9]*)")


def _canonical_arxiv_version(value: str) -> str:
    if not ARXIV_PIN.fullmatch(value):
        raise ValueError("An arXiv version must be a canonical identifier with a version suffix.")
    return value


ArxivVersion = Annotated[str, Field(max_length=64), AfterValidator(_canonical_arxiv_version)]


class AnalyzeRequest(BaseModel):
    hypothesis: str = Field(min_length=8, max_length=4000)
    domain: str = Field(default="AI and computer systems", max_length=120)


class DraftClaimsRequest(BaseModel):
    draft: str = Field(min_length=8, max_length=4000)


class DraftClaim(BaseModel):
    id: str
    start: int
    end: int
    text: str
    issue: str | None = None


class DraftClaimsResponse(BaseModel):
    offset_encoding: Literal["unicode_code_points"] = "unicode_code_points"
    claims: list[DraftClaim]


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
    detail: str | None = None

    @model_serializer(mode="wrap")
    def omit_unused_detail(self, handler):
        result = handler(self)
        if self.detail is None:
            result.pop("detail", None)
        return result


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


class TableComputation(BaseModel):
    hits: int = Field(strict=True, ge=0, le=999_999_999_999)
    measurements: int = Field(strict=True, gt=0, le=999_999_999_999)
    row_header: str = Field(min_length=1, max_length=120)
    row_value: str = Field(min_length=1, max_length=120)
    column_header: str = Field(min_length=1, max_length=120)
    denominator_header: str = Field(min_length=1, max_length=120)

    @model_validator(mode="after")
    def validate_table_cells(self):
        if self.hits > self.measurements:
            raise ValueError("A table computation cannot have more hits than measurements.")
        if not all(value.strip() for value in (self.row_header, self.row_value, self.column_header, self.denominator_header)):
            raise ValueError("A table computation requires nonempty cell labels and a row value.")
        return self


class TableMeasurement(BaseModel):
    value: str = Field(pattern=r"^[+\-−]?[0-9]{1,12}(?:\.[0-9]{1,12})?$")
    unit: Literal["%", "m/s", "°", "ppm", "m³/m³"]
    metric_header: str = Field(min_length=1, max_length=120)
    row_header: str = Field(min_length=1, max_length=120)
    row_value: str = Field(min_length=1, max_length=120)
    column_header: str = Field(min_length=1, max_length=120)
    arxiv_version: ArxivVersion | None = None
    publisher_table: str | None = None
    ci95_half_width: str | None = Field(default=None, pattern=r"^[0-9]{1,12}(?:\.[0-9]{1,12})?$")
    standard_deviation: str | None = Field(default=None, pattern=r"^[0-9]{1,12}(?:\.[0-9]{1,12})?$")

    @model_validator(mode="after")
    def validate_table_cells(self):
        if not all(value.strip() for value in (self.metric_header, self.row_header, self.row_value, self.column_header)):
            raise ValueError("A table measurement requires nonempty cell labels and a row value.")
        if self.publisher_table is None:
            if self.unit != "%" or self.ci95_half_width is not None or self.standard_deviation is not None:
                raise ValueError("Only a publisher table measurement can include an additional unit or uncertainty.")
        else:
            source = PUBLISHER_TABLES.get(self.publisher_table)
            if source is None or self.unit not in source["units"] or self.arxiv_version is not None:
                raise ValueError("A publisher table measurement requires its catalog unit and cannot specify an arXiv version.")
            if source.get("standard_deviation"):
                if self.standard_deviation is None or self.ci95_half_width is not None:
                    raise ValueError("This publisher table requires a separate standard deviation.")
            elif self.standard_deviation is not None:
                raise ValueError("This publisher table does not specify a separate standard deviation.")
        return self

    @model_serializer(mode="wrap")
    def omit_unused_table_fields(self, handler):
        result = handler(self)
        for field in ("arxiv_version", "publisher_table", "ci95_half_width", "standard_deviation"):
            if getattr(self, field) is None:
                result.pop(field, None)
        return result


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
    table_computation: TableComputation | None = None
    table_measurement: TableMeasurement | None = None

    @model_validator(mode="after")
    def table_evidence_requires_an_exact_table(self):
        if self.table_computation is None and self.table_measurement is None:
            return self
        if self.table_computation is not None and self.table_measurement is not None:
            raise ValueError("One evidence item must describe one table result.")
        if self.quote or self.verified or self.citation_summary is not None or self.page is not None:
            raise ValueError("A table result must be separate from a source quote or a PDF summary.")
        publisher_table = self.table_measurement.publisher_table if self.table_measurement else None
        if publisher_table is not None:
            source = PUBLISHER_TABLES.get(publisher_table)
            if (
                source is None or self.url != source["url"] or self.locator != source["label"]
                or self.paper_id != f'doi:{source["doi"]}'
            ):
                raise ValueError("A publisher table measurement must cite the exact registered paper and table.")
            return self
        url = urlsplit(self.url)
        arxiv_version = self.table_measurement.arxiv_version if self.table_measurement else None
        if arxiv_version is not None:
            anchor = ARXIV_TABLE_ANCHOR.fullmatch(url.fragment)
            locator = re.search(r"(?:^|\S › )Table ([1-9][0-9]*)\Z", self.locator, re.I)
            if (
                len(url.fragment) > 120 or not anchor or not locator or anchor[1] != locator[1]
                or self.url != f"https://arxiv.org/html/{arxiv_version}#{url.fragment}"
            ):
                raise ValueError("An arXiv table measurement must cite the exact version and table.")
            return self
        if (
            url.scheme != "https" or url.netloc != "pmc.ncbi.nlm.nih.gov" or url.query
            or not re.fullmatch(r"/articles/PMC[1-9][0-9]+/", url.path)
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9._-]{0,120}", url.fragment)
            or not re.search(r"\S › Table [1-9][0-9]*$", self.locator, re.I)
        ):
            raise ValueError("A table result must cite the exact PMC table and section.")
        return self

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
    def omit_unused_citation_fields(self, handler):
        result = handler(self)
        if self.citation_summary is None:
            result.pop("citation_summary", None)
        if self.table_computation is None:
            result.pop("table_computation", None)
        if self.table_measurement is None:
            result.pop("table_measurement", None)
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


class RepositorySource(BaseModel):
    id: str = Field(min_length=1, max_length=180)
    name: str = Field(min_length=1, max_length=240)


class PaperSource(BaseModel):
    source: str
    external_id: str | None = None
    url: str | None = None
    pdf_url: str | None = None
    license: str | None = None
    institutions: list[str] = Field(default_factory=list)
    venue: str | None = None
    citation_count: int | None = Field(default=None, ge=0)
    repositories: list[RepositorySource] = Field(default_factory=list)

    @model_serializer(mode="wrap")
    def omit_unused_repositories(self, handler):
        result = handler(self)
        if not self.repositories:
            result.pop("repositories", None)
        return result


class Paper(BaseModel):
    paper_id: str
    title: str
    sources: list[str]
    source_provenance: list[PaperSource] = Field(default_factory=list)
    year: int | None = None
    url: str = ""
    pdf_url: str = ""
    doi: str = ""
    arxiv_version: ArxivVersion | None = None
    setup: PaperSetup = Field(default_factory=PaperSetup)
    setup_evidence: dict[str, Evidence] = Field(default_factory=dict)
    figures: list[Figure] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    findings: list[PaperFinding] = Field(default_factory=list)
    provenance: str = "metadata"

    @model_serializer(mode="wrap")
    def omit_unversioned_arxiv_field(self, handler):
        result = handler(self)
        if self.arxiv_version is None:
            result.pop("arxiv_version", None)
        return result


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
            grounded = [
                item for item in self.evidence
                if item.verified or item.table_computation is not None or item.table_measurement is not None
            ]
            directions = {item.stance for item in grounded if item.stance in ("SUPPORTS", "REFUTES")}
            if len({item.paper_id for item in grounded}) != 1 or len(directions) != 1:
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
    papers_analyzed: int | None = Field(default=None, ge=0)
    paper_candidates: int | None = Field(default=None, ge=0)
    institutes_queried: list[str] = Field(default_factory=list)
    contradictions_found: int = 0
    figures_audited: int = 0
    anomalous_figures_flagged: int = 0
    stage_seconds: dict[str, float] = Field(default_factory=dict)

    @model_serializer(mode="wrap")
    def omit_unknown_counts(self, handler):
        result = handler(self)
        if self.papers_analyzed is None:
            result.pop("papers_analyzed", None)
        if self.paper_candidates is None:
            result.pop("paper_candidates", None)
        return result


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
