import asyncio
import json
import os
import re
import unicodedata
import uuid
from collections.abc import Callable
from time import perf_counter

from .arxiv_edition import ArxivEdition, arxiv_metadata
from .arxiv_review import (
    ARXIV_OPEN_METHOD, ARXIV_TABLE_METHOD, SCOPE_NOTICE, TABLE_NOTICE, VERSION_NOTICE, arxiv_open_row,
    arxiv_table_finding, arxiv_table_row, arxiv_target, asks_for_arxiv_table,
)
from .arxiv_table import arxiv_table_request, arxiv_table_result
from .benchmarks import PROFILES, starter_for, workload
from .evidence_scope import (
    qualify_caption_outcome, qualify_context_only_consensus, qualify_joint_paper_attribution, qualify_single_paper_conflict,
)
from .fetcher import normalize_doi, requested_dois_in, search_papers
from .irrigation_scope import qualify_irrigation_scope
from .method_transfer import (
    TRANSFER_OPEN_METHOD, has_method_result, has_transfer_result, method_transfer_context, qualify_method_row,
    reopen_method_row, requested_method_transfer,
)
from .metric_period_scope import prefer_named_rmse_month
from .model_client import ModelUnavailable, json_response
from .named_percentage import PercentageProof, citation_identity, named_percentage_request, verify_named_percentage
from .numeric_latency import compare_latency, latency_threshold, qualify_latency_row
from .parser import PmcTableSource, load_paper, load_pmc_table_bytes
from .publisher_prose_review import analyze_publisher_prose, publisher_prose_intent
from .publisher_review import analyze_publisher_table
from .publisher_table import publisher_table_intent
from .quantization_scope import (
    correct_context_length, note_cache_precision, qualify_cache_precision, qualify_fp4_cache_scope, qualify_weight_scope,
    qualify_weight_findings,
)
from .rmse_pdf_retrieval import locate_scoped_rmse, named_rmse_request
from .rmse_review import qualify_rmse_paper, synthesize_rmse
from .schemas import (
    AnalysisResponse, AnalysisStats, Evidence, MatrixRow,
    Paper, PaperFinding, PaperSetup, Risk, TableComputation, TableMeasurement,
)
from .structured_percentage_table import ReportedPercentageTableProof, prove_named_percentage_table, supports_percentage_table


WORD = re.compile(r"[a-z0-9][a-z0-9-]{2,}", re.I)
SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")
REQUESTED_COMPARISON = re.compile(
    r"(?:\b\d+(?:\.\d+)?%\s+of\s+|\b(?:compared (?:with|to)|relative to|versus)\s+)"
    r"(?:the\s+)?(?P<reference>[^?.,;]{2,65}?)"
    r"(?=\s+(?:maintain\w*|preserv\w*|retain\w*|sustain\w*|improv\w*|reduc\w*)\b|[?,;.]|$)",
    re.I,
)
REQUESTED_METRIC = re.compile(
    r"\b(?:maintain\w*|preserv\w*|retain\w*|sustain\w*|improv\w*|reduc\w*)\s+"
    r"(?P<metric>[a-z][\w-]*(?:\s+[a-z][\w-]*){0,5}?)"
    r"(?=\s+(?:at|under|when|while|compared|relative|versus|on|in|for)\b|[?,;.]|$)",
    re.I,
)
OBSERVED_RESULT = re.compile(r"\b(?:resulted in|led to|produced|observed|showed|measured|recorded)\b", re.I)
QUANTIFIED_COMPARISON = re.compile(
    r"(?<![\w.,])\d+(?:\.\d+)?(?:\s*[-–]\s*\d+(?:\.\d+)?)?%\s+"
    r"(?:reduction|decrease|loss|gain|increase|improvement)\s+in\s+"
    r"(?P<metric>[a-z][\w-]*(?:\s+[a-z][\w-]*){0,3}?)\s+"
    r"(?:compared (?:to|with)|relative to|versus)\s+(?:the\s+)?(?P<reference>[^,.;?!]{2,75})",
    re.I,
)
CAPTION_INTRO = re.compile(r"\b(?:figure|table)\s+\d+\s+(?:illustrates?|depicts?|summari[sz]es?|presents?|plots?)\b", re.I)
UNASSERTED_RESULT = re.compile(
    r"\b(?:might|may|could|would|predicted|hypothetical|expected|not|no|never|without|whether)\b"
    r"|\b(?:did|does|was|were)n['’]t\b",
    re.I,
)
DURATION_QUESTION = re.compile(
    r"(?P<claimed_period>\b(?:throughout|over|across|for)\s+(?:an?\s+|the\s+)?(?:full\s+|entire\s+)?"
    r"(?:\d+(?:[ -]hours?\b)|(?:day|daylight hours)\b))"
    r"|\b(?:how long|what (?:hours|time (?:range|window)))\b",
    re.I,
)
RECORDING = re.compile(r"\b(?:record\w*|measur\w*|sampl\w*|monitor\w*|collect\w*)\b", re.I)
CLOCK = r"(?:[01]?\d|2[0-3]):[0-5]\d"
REPORTED_WINDOW = re.compile(
    rf"\b(?:recorded|measured|sampled|monitored|collected)(?: continuously)? from {CLOCK} (?:to|until) {CLOCK}\b",
    re.I,
)
OTHER_DURATION_REPORT = re.compile(
    r"\b(?:for\s+(?:a\s+total\s+of\s+)?\d+(?:\.\d+)?[ -]hours?|"
    r"all day|throughout the (?:day|night)|around the clock|(?:full|entire) (?:24[ -]hour )?day)\b",
    re.I,
)
COMPOUND_QUESTION = re.compile(r"\b(?:and|or)\s+(?:did|does|was|were|is|are|can|could|how|whether|what)\b", re.I)
DURATION_WORDS = {
    "the", "did", "was", "were", "and", "outdoor", "experiment", "experiments", "study",
    "what", "time", "window", "range", "over", "across", "throughout", "from", "for", "full",
    "complete", "entire", "day", "daylight", "hours", "long", "how", "data",
}
DESIGN_WORDS = {"result", "retrieval", "benchmark", "limitation", "evaluate", "degrade", "accuracy", "test", "compare"}
FINDING_KINDS = {"CLAIM", "SETUP", "LIMITATION", "NEGATIVE_RESULT"}
STANCES = {"SUPPORTS", "REFUTES", "LIMITATION", "CONTEXT"}
UNKNOWN_SETUP = {"unknown", "not applicable", "not reported", "not stated", "none", "n/a"}
TOKEN_COUNT_SETUP = re.compile(r"\d+(?:[.,]\d+)*(?:\s?[km])?[-\s‐‑–]+tokens?", re.I)
MATRIX_RESERVED_HEADINGS = {
    "dimension", "status", "evidence_status", "summary", "consensus_summary", "confounder",
    "confounding_factor", "conditions_matched", "evidence_indexes", "consensus", "contradiction",
    "confounded", "untested",
}
NO_COMPARISON_ROWS = "no source-backed comparison rows"
VERIFIED_PERCENTAGE_METHOD = "verified percentage threshold"
OPEN_PERCENTAGE_METHOD = "named percentage threshold remains open"
PERCENTAGE_DIMENSION = "Percentage threshold in the named study"
DEFAULT_PAPER_LIMIT = 9
DEFAULT_EXTRACT_CONCURRENCY = 3
SYNTHESIS_EVIDENCE_LIMIT = 6
EXTRACTOR_PAGE_TEXT_LIMIT = 2700
BATTERY_TOPIC = re.compile(r"\b(?:batter(?:y|ies)|electrolytes?)\b", re.I)
BATTERY_ELEMENTS = {
    "sodium": re.compile(r"\b(?:(?i:sodium)\b|Na(?=\b|\d|[A-Z]))"),
    "lithium": re.compile(r"\b(?:(?i:lithium)\b|Li(?=\b|\d|[A-Z]))"),
}
CURRENT_DENSITY = re.compile(r"\bcurrent densit(?:y|ies)\b", re.I)
DENDRITES = re.compile(r"\bdendrit\w*\b", re.I)
SULFIDE = re.compile(r"\bsul(?:f|ph)ides?\b", re.I)
OTHER_ELECTROLYTE = re.compile(r"\b(?:NASICON|oxide|polymer)\b", re.I)
DENDRITES_UNMEASURED = re.compile(
    r"\b(?:not|never|without)\s+(?:directly\s+)?(?:measur\w*|assess\w*|quantif\w*|monitor\w*)\b[^.?!]{0,48}\bdendrit\w*"
    r"|\bdendrit\w*[^.?!]{0,48}\b(?:was|were)\s+(?:not|never)\s+(?:directly\s+)?(?:measur\w*|assess\w*|quantif\w*|monitor\w*)\b",
    re.I,
)
TENTATIVE_EFFECT = re.compile(r"\b(?:can|could|may|might)\b[^.?!]{0,70}\bdendrit\w*", re.I)
PERPLEXITY_MENTION = re.compile(r"\b(?:perplexity|ppl)\b", re.I)
EXPLICIT_PERPLEXITY = re.compile(r"\b(?:perplexity|\d+(?:\.\d+)?\s+ppl)\b", re.I)
RECONSTRUCTION_ERROR = re.compile(r"\breconstruction errors?\b", re.I)
DIRECT_CONTRADICTION = re.compile(
    r"\b(?:this|that|the (?:result|finding|study)|these (?:results|findings)) directly contradicts?\b", re.I,
)
INPUT_LENGTH_COMPARISON = re.compile(
    r"\b(?:as|when) inputs? (?:grew|grows?|became|becomes?) longer\b"
    r"|\b(?:input|context|sequence) lengths? (?:increases?|decreases?|changes?|varies|vary)\b"
    r"|\b(?:vs\.?|versus|than|compared to)\s+(?:shorter|longer) inputs?\b", re.I,
)
LENGTH_OUTCOME = re.compile(r"\b(?:performance|accuracy|scores?|recall|error rates?)\b", re.I)
POSITION_OR_TRUNCATION = re.compile(
    r"\b(?:positions?|placement|placed|location|located|truncat\w*|beginning|middle)\b"
    r"|\b(?:start|end) of (?:the )?(?:input|context|prompt)\b", re.I,
)
ANSWER_POSITION_CAPTION = re.compile(
    r"^figure\s+\d+\s*:\s*performance as a function of (?:the )?answer position\b", re.I,
)
CAPTION_LENGTH_AXIS = re.compile(
    r"\b(?:input|context|sequence|prompt)[ -]+(?:lengths?|token counts?)\b|\blength ablation\b"
    r"|\b(?:shorter|longer)[ -]+(?:inputs?|contexts?|sequences?|prompts?)\b"
    r"|\binputs? of different lengths\b|\bnumber of input tokens\b", re.I,
)


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).replace("\u00ad", "")
    return re.sub(r"\s+", " ", value).strip()


def _locator(page: dict) -> str:
    return str(page.get("locator") or (f"PDF page {page['page']}" if page.get("page") else "Abstract"))


def cite_quote(document: dict, quote: str, locator: str = "", stance: str = "CONTEXT") -> Evidence | None:
    quote = normalize(quote)
    if len(quote) < 26 or len(quote.split()) > 25:
        return None
    pages = document.get("pages", [])
    if locator:
        label = normalize(locator).casefold()
        pages = [page for page in pages if normalize(_locator(page)).casefold() == label]
    stance = stance.strip().upper()
    for page in pages:
        match = re.search(re.escape(quote), normalize(page.get("text", "")), flags=re.I)
        if match is None:
            continue
        base_url = document.get("pdf_url") if page.get("page") else page.get("source_url")
        base_url = base_url or document.get("url", "")
        anchor = f"#page={page['page']}" if page.get("page") and base_url else ""
        return Evidence(
            paper_id=document["paper_id"],
            source_badge=" + ".join(document["sources"]),
            stance=stance if stance in STANCES else "CONTEXT",
            quote=match.group(0),
            page=page.get("page"),
            locator=_locator(page),
            url=f"{base_url}{anchor}",
            verified=True,
        )
    return None


def _scored_pages(
    document: dict, hypothesis: str, *, text_limit: int | None = EXTRACTOR_PAGE_TEXT_LIMIT,
) -> list[dict]:
    target = set(WORD.findall(hypothesis.casefold())) | DESIGN_WORDS

    def score(page: dict) -> int:
        page_words = set(WORD.findall(page.get("text", "").casefold()))
        return len(target & page_words)

    pages = document.get("pages", [])
    chosen = ([pages[0]] if pages else []) + [
        page for page in sorted(pages[1:], key=score, reverse=True)[:5]
    ]
    return [{
        "locator": _locator(page),
        "text": normalize(page["text"])[:text_limit],
    } for page in chosen if page.get("text")]


def _ranked_page_excerpts(page: dict, target: set[str]) -> list[tuple[int, str, str]]:
    candidates = []
    for sentence in SENTENCE_BOUNDARY.split(page["text"]):
        words = sentence.split()
        for offset in range(0, len(words), 22):
            end = min(offset + 22, len(words))
            start = min(offset, max(0, end - 10))
            quote = " ".join(words[start:end])
            if end - start >= 7 and len(quote) >= 26:
                score = len(target & set(WORD.findall(quote.casefold())))
                candidates.append((score, quote, page["locator"]))
    return sorted(candidates, key=lambda entry: entry[0], reverse=True)[:4]


def _candidate_excerpts(
    pages: list[dict], hypothesis: str, *, full_pages: list[dict] | None = None,
) -> list[dict]:
    target = set(WORD.findall(hypothesis.casefold())) | DESIGN_WORDS
    ranked = []
    for index, page in enumerate(pages):
        prefix = _ranked_page_excerpts(page, target)
        if full_pages is None or index == 0 or len(full_pages[index]["text"]) <= len(page["text"]):
            ranked.extend(prefix)
            continue
        later = [entry for entry in _ranked_page_excerpts(full_pages[index], target) if entry[1] not in page["text"]]
        # Keep the two strongest prefix excerpts. The other slots can hold stronger full-page excerpts.
        ranked.extend(prefix[:2])
        ranked.extend(sorted(prefix[2:] + later, key=lambda entry: entry[0], reverse=True)[:2])
    excerpts = []
    seen = set()
    for _, quote, locator in sorted(ranked, key=lambda entry: entry[0], reverse=True):
        if quote.casefold() in seen:
            continue
        seen.add(quote.casefold())
        excerpts.append({"excerpt_id": len(excerpts) + 1, "quote": quote, "locator": locator})
    return excerpts


def _prefer_requested_outcome(document: dict, hypothesis: str, pages: list[dict], excerpts: list[dict]) -> list[dict]:
    if document.get("doi") not in requested_dois_in(hypothesis):
        return excerpts
    requested = REQUESTED_COMPARISON.search(hypothesis)
    metrics = list(REQUESTED_METRIC.finditer(hypothesis))
    if not requested or len(metrics) != 1:
        return excerpts
    baseline = WORD.findall(requested["reference"].casefold())
    metric = WORD.findall(metrics[0]["metric"].casefold())
    if len(baseline) < 2 or not metric or {"and", "or"}.intersection(metrics[0]["metric"].casefold().split()):
        return excerpts

    # A measured comparison can displace a caption introduction on that page.
    # Keep every other citation slot and the leading two candidates unchanged.
    replaceable = {
        excerpt["locator"]: index for index, excerpt in enumerate(excerpts)
        if index >= 2 and CAPTION_INTRO.search(excerpt["quote"])
        and "%" not in excerpt["quote"] and not OBSERVED_RESULT.search(excerpt["quote"])
    }
    wanted = set(WORD.findall(hypothesis.casefold()))
    alternatives = []
    for page in pages[1:]:
        index = replaceable.get(page["locator"])
        if index is None:
            continue
        for sentence in SENTENCE_BOUNDARY.split(page["text"]):
            effect = QUANTIFIED_COMPARISON.search(sentence)
            if not effect or UNASSERTED_RESULT.search(sentence) or not OBSERVED_RESULT.search(sentence[:effect.start()]):
                continue
            measured = WORD.findall(effect["metric"].casefold())
            reference = WORD.findall(effect["reference"].casefold())
            shared = set(reference).intersection(baseline)
            if not measured or metric[-len(measured):] != measured or reference[:1] != baseline[:1] or len(shared) < 2:
                continue
            quote = sentence[:effect.end()].strip()
            if not 7 <= len(quote.split()) <= 22 or any(effect[0] in excerpt["quote"] for excerpt in excerpts):
                continue
            if cite_quote(document, quote, page["locator"]):
                alternatives.append((len(shared), len(wanted.intersection(WORD.findall(quote.casefold()))), index, quote))
    if not alternatives:
        return excerpts
    _, _, index, quote = max(alternatives, key=lambda entry: entry[:2])
    return [*excerpts[:index], {**excerpts[index], "quote": quote}, *excerpts[index + 1:]]


def _observation_terms(hypothesis: str) -> set[str]:
    if not DURATION_QUESTION.search(hypothesis) or not RECORDING.search(hypothesis) or COMPOUND_QUESTION.search(hypothesis):
        return set()
    terms = set(WORD.findall(hypothesis.casefold())) - DURATION_WORDS
    terms = {word for word in terms if not RECORDING.fullmatch(word) and not word[0].isdigit()}
    return terms if len(terms) >= 2 else set()


def _prefer_observation_window(
    document: dict, hypothesis: str, pages: list[dict], excerpts: list[dict],
) -> list[dict]:
    terms = _observation_terms(hypothesis)
    if not terms:
        return excerpts

    def relevance(text: str) -> int:
        return len(terms.intersection(WORD.findall(text.casefold())))

    choices = []
    for page in pages:
        locator = page["locator"]
        eligible = [index for index, excerpt in enumerate(excerpts[2:], 2)
                    if excerpt["locator"] == locator and not REPORTED_WINDOW.search(excerpt["quote"])]
        if not eligible:
            continue
        weakest = min(eligible, key=lambda index: (relevance(excerpts[index]["quote"]), -index))
        for sentence in SENTENCE_BOUNDARY.split(page["text"]):
            for match in REPORTED_WINDOW.finditer(sentence):
                subject = " ".join(sentence[:match.start()].split()[-5:])
                scope = " ".join(sentence[match.end():].split()[:7])
                quote = normalize(f"{subject} {match[0]} {scope}")
                score = relevance(subject)
                if score < 2 or score <= relevance(excerpts[weakest]["quote"]) or UNASSERTED_RESULT.search(quote):
                    continue
                if any(entry["locator"] == locator and match[0] in entry["quote"] for entry in excerpts):
                    continue
                if cite_quote(document, quote, locator):
                    choices.append((score, weakest, quote))
    if not choices:
        return excerpts
    _, index, quote = max(choices, key=lambda item: item[0])
    return [*excerpts[:index], {**excerpts[index], "quote": quote}, *excerpts[index + 1:]]


def _fallback_evidence(document: dict, excerpts: list[dict]) -> list[Evidence]:
    evidence = []
    for excerpt in excerpts:
        source = cite_quote(document, excerpt["quote"], excerpt["locator"])
        if source:
            evidence.append(source)
        if len(evidence) == 2:
            break
    return evidence


def _ground_setup(document: dict, setup: object, excerpts: list[dict]) -> tuple[PaperSetup, dict[str, Evidence]]:
    values, sources = {}, {}
    if not isinstance(setup, dict):
        return PaperSetup(), sources
    for field in PaperSetup.model_fields:
        raw = setup.get(field)
        if not isinstance(raw, str):
            continue
        value = normalize(raw)
        if not 2 <= len(value) <= 110 or len(value.split()) > 12 or value.casefold() in UNKNOWN_SETUP:
            continue
        if field == "precision" and TOKEN_COUNT_SETUP.fullmatch(value):
            continue
        pattern = re.compile(r"(?<!\w)" + re.escape(value) + r"(?!\w)", re.I)
        for page in excerpts:
            text = page["text"]
            match = pattern.search(text)
            if not match:
                continue
            preceding = list(re.finditer(r"\S+", text[:match.start()]))
            following = list(re.finditer(r"\S+", text[match.end():]))
            start = preceding[max(0, len(preceding) - 5)].start() if preceding else match.start()
            end = match.end() + following[min(6, len(following)) - 1].end() if following else match.end()
            source = cite_quote(document, text[start:end], page["locator"])
            if source:
                values[field] = match.group()
                sources[field] = source
                break
    return PaperSetup(**values), sources


def _density_dendrite_claim(hypothesis: str) -> bool:
    return all(pattern.search(hypothesis) for pattern in (BATTERY_TOPIC, CURRENT_DENSITY, DENDRITES))


def _evidence_stance(label: str, hypothesis: str, title: str, quote: str) -> str:
    if label not in ("SUPPORTS", "REFUTES"):
        return label
    period = DURATION_QUESTION.search(hypothesis)
    if period and period["claimed_period"] and (terms := _observation_terms(hypothesis)):
        has_period = REPORTED_WINDOW.search(quote) or (RECORDING.search(quote) and OTHER_DURATION_REPORT.search(quote))
        if not has_period or len(terms.intersection(WORD.findall(quote.casefold()))) < 2:
            return "CONTEXT"
    if not BATTERY_TOPIC.search(hypothesis):
        return label

    target = {element for element, pattern in BATTERY_ELEMENTS.items() if pattern.search(hypothesis)}
    if len(target) == 1:
        measured = {element for element, pattern in BATTERY_ELEMENTS.items() if pattern.search(quote)}
        if not measured:
            measured = {element for element, pattern in BATTERY_ELEMENTS.items() if pattern.search(title)}
        if measured and target.isdisjoint(measured):
            return "CONTEXT"

    source_scope = quote if SULFIDE.search(quote) or OTHER_ELECTROLYTE.search(quote) else title
    if SULFIDE.search(hypothesis) and OTHER_ELECTROLYTE.search(source_scope) and not SULFIDE.search(source_scope):
        return "CONTEXT"

    if _density_dendrite_claim(hypothesis):
        recorded_effect = CURRENT_DENSITY.search(quote) and DENDRITES.search(quote) and not DENDRITES_UNMEASURED.search(quote)
        named_material = len(target) != 1 or measured
        matching_electrolyte = not SULFIDE.search(hypothesis) or SULFIDE.search(source_scope)
        if not (recorded_effect and named_material and matching_electrolyte):
            return "LIMITATION"
        if TENTATIVE_EFFECT.search(quote):
            return "CONTEXT"
    return label


def _answer_position_context(hypothesis: str, document: dict, source: Evidence) -> bool:
    if (
        not source.verified or source.page is None or source.stance not in ("SUPPORTS", "REFUTES")
        or not INPUT_LENGTH_COMPARISON.search(hypothesis) or not LENGTH_OUTCOME.search(hypothesis)
        or POSITION_OR_TRUNCATION.search(hypothesis) or workload(hypothesis) == "quantization"
    ):
        return False

    # One PDF page can contain multiple experiments. Require the quote to belong
    # to one unambiguous source block at the exact locator already verified.
    quote = re.compile(re.escape(source.quote), re.I)
    locator = normalize(source.locator).casefold()
    owner = None
    for page in document.get("pages", []):
        if page.get("page") != source.page or normalize(_locator(page)).casefold() != locator:
            continue
        for raw in page.get("text", "").split("\n\n"):
            block = normalize(raw)
            if match := quote.search(block):
                if owner is not None or quote.search(block, match.end()):
                    return False
                owner = block
    return bool(owner and ANSWER_POSITION_CAPTION.match(owner) and not CAPTION_LENGTH_AXIS.search(owner))


def _ground_passages(
    document: dict, passages: object, excerpts: list[dict], hypothesis: str = "",
    *, observed_rmse_excerpt_id: int | None = None,
) -> tuple[list[Evidence], list[PaperFinding]]:
    evidence, findings = [], []
    if not isinstance(passages, list):
        return evidence, findings
    _, trailing_doi = latency_threshold(normalize(hypothesis))
    selected = []
    for item in passages[:5]:
        if not isinstance(item, dict):
            continue
        excerpt_id = item.get("excerpt_id")
        if type(excerpt_id) is not int or not 1 <= excerpt_id <= len(excerpts):
            continue
        excerpt = excerpts[excerpt_id - 1]
        proposed_stance = str(item.get("stance") or "CONTEXT").strip().upper()
        stance = _evidence_stance(proposed_stance, hypothesis, document.get("title", ""), excerpt["quote"])
        source = cite_quote(document, excerpt["quote"], excerpt["locator"], stance)
        if source is None or any(entry.quote == source.quote for entry, _, _ in selected):
            continue
        selected.append((source, proposed_stance, item))
    companions = [source for source, _, _ in selected]
    method_scope = requested_method_transfer(hypothesis)
    for source, proposed_stance, item in selected:
        stance = source.stance
        comparison = compare_latency(hypothesis, source, document, normalize, companions)
        if comparison:
            stance = comparison.stance
            source = source.model_copy(update={"stance": stance})
        if (
            (trailing_doi and not comparison and stance in ("SUPPORTS", "REFUTES"))
            or (observed_rmse_excerpt_id is not None and item["excerpt_id"] != observed_rmse_excerpt_id
                and stance in ("SUPPORTS", "REFUTES"))
            or _answer_position_context(hypothesis, document, source)
        ):
            stance = "CONTEXT"
            source = source.model_copy(update={"stance": stance})
        if method_scope:
            source = method_transfer_context(source, method_scope)
            stance = source.stance
        evidence.append(source)
        kind, summary = item.get("kind"), item.get("summary")
        if comparison and stance == comparison.stance:
            finding = PaperFinding(kind="CLAIM", summary=comparison.summary, evidence=source)
            finding._verified_latency_hypothesis = hypothesis
            findings.append(finding)
        elif isinstance(kind, str) and kind in FINDING_KINDS and isinstance(summary, str) and summary.strip():
            if item["excerpt_id"] == observed_rmse_excerpt_id:
                summary = "The cited passage reports the RMSE for the requested month."
            elif stance != proposed_stance:
                summary = ("This excerpt provides scientific context for the hypothesis." if stance == "CONTEXT"
                           else "The relationship in the hypothesis remains untested in this excerpt.")
            findings.append(PaperFinding(kind=kind, summary=normalize(summary)[:360], evidence=source))
    return evidence, findings


def _paper(document: dict, evidence: list[Evidence], setup: PaperSetup | None = None, *,
           setup_evidence: dict[str, Evidence] | None = None,
           findings: list[PaperFinding] | None = None) -> Paper:
    return Paper(
        paper_id=document["paper_id"], title=document["title"], sources=document["sources"],
        source_provenance=document.get("source_provenance", []),
        year=document.get("year"), url=document.get("url") or "", pdf_url=document.get("pdf_url") or "",
        doi=document.get("doi") or "", provenance=document.get("fulltext_format") or document.get("provenance") or "metadata",
        arxiv_version=document.get("arxiv_version"),
        figures=document.get("figures", []), setup=setup or PaperSetup(), evidence=evidence,
        findings=findings or [], setup_evidence=setup_evidence or {},
    )


def extraction_request(title: str, hypothesis: str, pages: list[dict], excerpts: list[dict]) -> dict:
    instruction = (
        "Extract the paper's experimental setup and select evidence relevant to the hypothesis. "
        "Return JSON with setup {hardware,precision,dataset_or_workload,model,metric,context_length} "
        "and passages [{excerpt_id,stance,kind,summary}]. For each setup field, copy one short phrase directly from pages, "
        "or use an empty string for unknown fields. Select up to 4 passages by their integer excerpt_id. "
        "Kind is CLAIM, SETUP, LIMITATION, or NEGATIVE_RESULT. Use NEGATIVE_RESULT for an observed failure or worse baseline. "
        "Summary is a short plain-language explanation limited to what the selected excerpt establishes. "
        "Stance is SUPPORTS, REFUTES, LIMITATION, or CONTEXT in relation to the hypothesis. "
        "Only use SUPPORTS or REFUTES if the experiment directly evaluates the hypothesis's intervention and outcome "
        "in the specified system. Use CONTEXT for analogies or studies of different systems, and LIMITATION for "
        "relevant missing measurements or conditions. A different outcome cannot test the stated outcome. "
        "Use SUPPORTS when the reported outcome follows the direction in the hypothesis and REFUTES when it runs "
        "in the opposite direction or reports an experimentally measured absence of the predicted effect. "
        "Skip excerpts that do not state a meaningful finding, method, or limitation."
    )
    if _observation_terms(hypothesis):
        instruction += (
            " For a hypothesis about how long data were recorded, cite a matched observation period in the source. "
            "If the study reports a complete recording window shorter than the claimed period, it refutes the claimed coverage. "
            "A subinterval of a longer experiment provides context when total coverage is unspecified. "
            "A time-of-day peak, a sampling interval, and a difference in the measured outcome cannot establish overall coverage. "
            "Mark those excerpts CONTEXT or omit them."
        )
    return {
        "instruction": instruction, "hypothesis": hypothesis,
        "title": title, "pages": pages, "excerpts": excerpts,
    }


def _retain_scoped_rmse(excerpts: list[dict], evidence: Evidence) -> int:
    for item in excerpts:
        if item["quote"] == evidence.quote and item["locator"] == evidence.locator:
            return item["excerpt_id"]
    for index in range(len(excerpts) - 1, 1, -1):
        if excerpts[index]["locator"] == evidence.locator:
            excerpt_id = excerpts[index]["excerpt_id"]
            excerpts[index] = {"excerpt_id": excerpt_id, "quote": evidence.quote, "locator": evidence.locator}
            return excerpt_id
    excerpt_id = min(len(excerpts) + 1, 24)
    entry = {"excerpt_id": excerpt_id, "quote": evidence.quote, "locator": evidence.locator}
    if excerpt_id <= len(excerpts):
        excerpts[excerpt_id - 1] = entry
    else:
        excerpts.append(entry)
    return excerpt_id


def _percentage_context(paper: Paper, confirmed: Evidence | None = None) -> Paper:
    def is_related(item: Evidence) -> bool:
        return confirmed is None or citation_identity(item) != citation_identity(confirmed)

    return paper.model_copy(update={
        "evidence": [_percentage_excerpt_context(item) for item in paper.evidence if is_related(item)],
        "findings": [
            item.model_copy(update={
                "evidence": _percentage_excerpt_context(item.evidence),
                "summary": "The cited passage provides related context for the requested measurement.",
            })
            for item in paper.findings if is_related(item.evidence)
        ],
    })


def _percentage_excerpt_context(item: Evidence) -> Evidence:
    return item if item.stance == "CONTEXT" else item.model_copy(update={"stance": "CONTEXT"})


def open_percentage_papers(papers: list[Paper]) -> list[Paper]:
    return [paper.model_copy(update={
        "evidence": [_percentage_excerpt_context(item) for item in paper.evidence if item.verified],
        "findings": [],
    }) for paper in papers]


def open_percentage_row(papers: list[Paper], doi: str) -> MatrixRow:
    named = [paper for paper in papers if normalize_doi(paper.doi) == doi]
    context = [_percentage_excerpt_context(item) for paper in (named or papers) for item in paper.evidence
               if item.verified][:5]
    return MatrixRow(
        dimension=PERCENTAGE_DIMENSION,
        status="UNTESTED",
        consensus_summary="The retrieved excerpts leave the requested percentage threshold unresolved at the stated study conditions.",
        evidence=context,
    )


def _with_verified_percentage(paper: Paper, hypothesis: str, proof: PercentageProof | None) -> Paper:
    if proof is None:
        return paper
    evidence = proof.evidence.model_copy(update={"stance": proof.stance})
    contextual = _percentage_context(paper, evidence)
    finding = PaperFinding(kind="CLAIM", summary=proof.summary, evidence=evidence)
    finding._verified_percentage_hypothesis = hypothesis
    return contextual.model_copy(update={
        "evidence": [evidence, *contextual.evidence],
        "findings": [finding, *contextual.findings],
    })


async def _table_percentage_proof(document: dict, hypothesis: str) -> PercentageProof | None:
    source = document.get("pmc_table_source")
    if not isinstance(source, PmcTableSource) or normalize_doi(document.get("doi")) != source.doi:
        return None
    request = named_percentage_request(hypothesis, normalize=normalize)
    if request is None or request.doi != source.doi or not supports_percentage_table(request):
        return None
    data = await load_pmc_table_bytes(source)
    if not data:
        return None
    result = await asyncio.to_thread(prove_named_percentage_table, data, hypothesis, normalize=normalize)
    if result is None or (result.doi, result.pmcid, result.version) != (source.doi, source.pmcid, source.version):
        return None
    direction = "supports" if result.stance == "SUPPORTS" else "refutes"
    if isinstance(result, ReportedPercentageTableProof):
        measurement = TableMeasurement(
            value=result.value, unit=result.unit, metric_header=result.metric_header,
            row_header=result.row_header, row_value=result.row_value, column_header=result.column_header,
        )
        evidence = Evidence(
            paper_id=document["paper_id"], source_badge="PMC open-access table", stance=result.stance,
            quote="", locator=result.locator, url=result.url, table_measurement=measurement,
        )
        summary = (
            f"The table reports a mean width estimation error of {result.value}{result.unit} at "
            f"{result.column_header} and {result.row_header} = {result.row_value}. "
            f"The reported value {direction} the requested condition of {request.threshold.describe()}."
        )
        return PercentageProof(evidence, result.stance, summary)
    computation = TableComputation(
        hits=result.hits, measurements=result.measurements, row_header=result.row_header,
        row_value=result.row_value, column_header=result.column_header, denominator_header=result.denominator_header,
    )
    evidence = Evidence(
        paper_id=document["paper_id"], source_badge="PMC open-access table", stance=result.stance,
        quote="", locator=result.locator, url=result.url, table_computation=computation,
    )
    summary = (
        f"The table gives {result.hits} detections in {result.measurements} measurements at {result.column_header} "
        f"and {result.row_header} = {result.row_value}. The computed rate is about {float(result.percentage):.1f}%. "
        f"The exact ratio {direction} the requested condition of {request.threshold.describe()}."
    )
    return PercentageProof(evidence, result.stance, summary)


async def _extract(document: dict, hypothesis: str, gate: asyncio.Semaphore) -> tuple[Paper, str]:
    full_pages = _scored_pages(document, hypothesis, text_limit=None)
    if not full_pages:
        return _paper(document, []), "metadata only"
    rmse_request = named_rmse_request(hypothesis)
    measurement = None
    proof = None
    if not rmse_request:
        proof = verify_named_percentage(
            document, hypothesis, normalize=normalize,
            cite=lambda quote, locator: cite_quote(document, quote, locator),
        )
        if proof is None:
            proof = await _table_percentage_proof(document, hypothesis)
    if rmse_request and normalize_doi(document.get("doi")) == rmse_request.doi:
        measurement = locate_scoped_rmse(
            document, hypothesis, normalize=normalize, cite=lambda quote, locator: cite_quote(document, quote, locator),
        )
        if measurement and all(page["locator"] != measurement.evidence.locator for page in full_pages):
            for page in document.get("pages", []):
                if _locator(page) == measurement.evidence.locator:
                    entry = {"locator": _locator(page), "text": normalize(page["text"])}
                    full_pages = [*full_pages[:5], entry]
                    break
    source = [{**page, "text": page["text"][:EXTRACTOR_PAGE_TEXT_LIMIT]} for page in full_pages]
    excerpts = _candidate_excerpts(source, hypothesis, full_pages=full_pages)
    excerpts = _prefer_requested_outcome(document, hypothesis, source, excerpts)
    excerpts = _prefer_observation_window(document, hypothesis, full_pages, excerpts)
    measured_excerpt_id = None
    if preferred := prefer_named_rmse_month(hypothesis, document, full_pages):
        quote, locator = preferred
        if cite_quote(document, quote, locator):
            retained = next((item for item in excerpts if item["locator"] == locator and item["quote"] == quote), None)
            if retained:
                measured_excerpt_id = retained["excerpt_id"]
            else:
                for index in range(len(excerpts) - 1, 1, -1):
                    if excerpts[index]["locator"] == locator:
                        excerpts[index] = {**excerpts[index], "quote": quote}
                        measured_excerpt_id = excerpts[index]["excerpt_id"]
                        break
    request = extraction_request(document["title"], hypothesis, source, excerpts)
    if measurement:
        request["scoped_rmse_excerpt_id"] = _retain_scoped_rmse(excerpts, measurement.evidence)
        request["instruction"] += (
            " The scoped_rmse_excerpt_id identifies an explicit reported RMSE in the units of the question. "
            "Other metrics such as bias or correlation provide context only."
        )
    if measured_excerpt_id is not None:
        request["observed_rmse_excerpt_id"] = measured_excerpt_id
        request["instruction"] += (
            " The observed_rmse_excerpt_id directly reports the requested metric, unit, and calendar month. "
            "Assess the site and measurement subject in the corresponding source section before assigning direction. "
            "An all-season RMSE or another quantity such as depth trueness or precision is context for this question."
        )
    async with gate:
        try:
            output, model = await json_response("extractor", json.dumps(request, ensure_ascii=False))
        except ModelUnavailable:
            paper = _paper(document, _fallback_evidence(document, excerpts))
            if rmse_request:
                paper = qualify_rmse_paper(paper, hypothesis, rmse_request, measurement)
            return _with_verified_percentage(paper, hypothesis, proof), "deterministic fallback"

    evidence, findings = _ground_passages(
        document, output.get("passages"), excerpts, hypothesis, observed_rmse_excerpt_id=measured_excerpt_id,
    )
    setup, setup_evidence = _ground_setup(document, output.get("setup"), source)
    if not evidence:
        model += " (source-excerpt fallback)"
    paper = _paper(
        document, evidence or _fallback_evidence(document, excerpts), setup,
        setup_evidence=setup_evidence, findings=findings,
    )
    if rmse_request:
        paper = qualify_rmse_paper(paper, hypothesis, rmse_request, measurement)
    return _with_verified_percentage(paper, hypothesis, proof), model


def _query_text(hypothesis: str) -> str:
    short = re.split(r"[.!?](?=\s|$)|\n", hypothesis.strip(), maxsplit=1)[0]
    return " ".join(short.split()[:18])[:200] or hypothesis[:180]


async def _queries(hypothesis: str, domain: str) -> tuple[list[str], str]:
    try:
        data, model = await json_response("synthesizer", json.dumps({
            "instruction": "Return JSON with baseline and adversarial, two short plain-language literature search queries. "
            "Use keywords, not boolean operators. The first seeks direct results. The second seeks limitations, negative evidence, or ablations. "
            "Do not introduce an unrelated experimental technique. Use 5 to 10 words each.",
            "hypothesis": hypothesis, "domain": domain,
        }, ensure_ascii=False))
        baseline = str(data.get("baseline") or "").strip()[:200]
        adversarial = str(data.get("adversarial") or "").strip()[:200]
        if baseline and adversarial and baseline.casefold() != adversarial.casefold():
            return [baseline, adversarial], model
    except ModelUnavailable:
        pass
    base = _query_text(hypothesis)
    return [base, f"{base[:156]} limitations ablation"], "keyword expansion"


def _evidence_indexes(indexes: object, pool: list[Evidence]) -> list[Evidence]:
    chosen = []
    if isinstance(indexes, list):
        for index in indexes[:SYNTHESIS_EVIDENCE_LIMIT]:
            if type(index) is int and 0 <= index < len(pool) and pool[index] not in chosen:
                chosen.append(pool[index])
    return chosen


def _coalesce_doi_latency_rows(hypothesis: str, rows: list[MatrixRow]) -> list[MatrixRow]:
    claim, trailing_doi = latency_threshold(normalize(hypothesis))
    if not claim or not trailing_doi:
        return rows
    dimension = f"{claim['metric']} threshold"
    result = []
    positions = {}
    for row in rows:
        if row.dimension != dimension:
            result.append(row)
            continue
        display = (row.status, row.consensus_summary, row.confounding_factor, row.visual_audit_note)
        if display not in positions:
            positions[display] = len(result)
            result.append(row)
            continue
        index = positions[display]
        previous = result[index]
        evidence = list(previous.evidence)
        for entry in row.evidence:
            if entry not in evidence:
                evidence.append(entry)
        result[index] = previous.model_copy(update={"evidence": evidence[:SYNTHESIS_EVIDENCE_LIMIT]})
    return result


def _opposing_papers(evidence: list[Evidence]) -> bool:
    supports = {entry.paper_id for entry in evidence if entry.verified and entry.stance == "SUPPORTS"}
    refutes = {entry.paper_id for entry in evidence if entry.verified and entry.stance == "REFUTES"}
    return any(left != right for left in supports for right in refutes)


def _direct_comparison_supported(status: str, evidence: list[Evidence]) -> bool:
    supports = {entry.paper_id for entry in evidence if entry.stance == "SUPPORTS"}
    refutes = {entry.paper_id for entry in evidence if entry.stance == "REFUTES"}
    if status == "CONSENSUS":
        return (len(supports) >= 2 and not refutes) or (len(refutes) >= 2 and not supports)
    if status == "CONTRADICTION":
        return _opposing_papers(evidence)
    return status == "CONFOUNDED" and len(supports | refutes) >= 2


def _quantization_outcome(text: str) -> str | None:
    reconstruction = RECONSTRUCTION_ERROR.search(text)
    if reconstruction:
        return None if PERPLEXITY_MENTION.search(text) else "reconstruction error"
    return "perplexity" if EXPLICIT_PERPLEXITY.search(text) else None


def _quantization_scope_correction(
    evidence: list[Evidence], proposed_status: str, status: str, heading: str, summary: str,
) -> tuple[str, str, str] | None:
    if proposed_status != "CONTRADICTION" and not (
        status == "CONFOUNDED" and DIRECT_CONTRADICTION.search(summary)
    ):
        return None
    # Use the cited passages. A paper-level metric may describe a different experiment.
    outcomes = [(item, _quantization_outcome(item.quote)) for item in evidence if item.verified]
    if proposed_status == "CONTRADICTION":
        pairs = [
            (left_outcome, right_outcome)
            for left, left_outcome in outcomes if left.stance == "SUPPORTS"
            for right, right_outcome in outcomes if right.stance == "REFUTES" and left.paper_id != right.paper_id
        ]
        if pairs and all(left and right and left != right for left, right in pairs):
            return (
                "Perplexity and reconstruction error",
                "The opposing excerpts refer to different outcomes. A direct contradiction requires opposing results "
                "for the same outcome.",
                "The cited outcomes are perplexity and reconstruction error.",
            )
    if status != "CONFOUNDED":
        return None
    claimed = _quantization_outcome(heading)
    cited = {outcome for _, outcome in outcomes}
    observed = next(iter(cited)) if len(cited) == 1 else None
    if claimed and observed and claimed != observed:
        return (
            f"{observed.capitalize()} in the cited evidence",
            f"The cited evidence refers to {observed}. Assessing {claimed} requires an excerpt addressing that outcome.",
            "The cited outcome differs from the proposed outcome.",
        )
    return None


def _qualify_requested_study_scope(
    row: MatrixRow, named_paper_ids: set[str] | None, scope_summary: str | None = None,
) -> MatrixRow:
    if (
        named_paper_ids is None
        or not row.evidence
        or any(item.verified and item.paper_id in named_paper_ids for item in row.evidence)
    ):
        return row
    return row.model_copy(update={
        "dimension": "Related evidence for the requested study",
        "status": "UNTESTED",
        "consensus_summary": scope_summary or (
            "These excerpts describe related studies. The requested result remains open in the available text."
        ),
        "confounding_factor": "",
        "evidence": [
            item.model_copy(update={"stance": "CONTEXT"})
            if item.stance in {"SUPPORTS", "REFUTES"} else item
            for item in row.evidence
        ],
    })


def _fallback_matrix(papers: list[Paper], named_paper_ids: set[str] | None) -> list[MatrixRow]:
    evidence = []
    for paper in papers[:5]:
        first = next((item for item in paper.evidence if item.table_computation is None and item.table_measurement is None), None)
        if first is not None:
            evidence.append(first)
    row = MatrixRow(
        dimension="What the available sources establish",
        status="UNTESTED",
        consensus_summary=(
            "Source excerpts are available. The methods still need to be compared before these studies "
            "can support a shared conclusion." if evidence else
            "No usable source excerpts were retrieved for this query."
        ),
        evidence=evidence,
    )
    return [_qualify_requested_study_scope(qualify_caption_outcome(row), named_paper_ids)]


def _row_heading(dimension: object, summary: object) -> str:
    for value, summarize in ((dimension, False), (summary, True)):
        if not isinstance(value, str):
            continue
        heading = normalize(value)
        if summarize:
            heading = SENTENCE_BOUNDARY.split(heading, maxsplit=1)[0].rstrip(".")
        key = re.sub(r"[\s-]+", "_", heading.strip("`'\".").casefold())
        if not heading or key in MATRIX_RESERVED_HEADINGS:
            continue
        if len(heading) > 180:
            return heading[:179].rsplit(" ", maxsplit=1)[0] + "…"
        return heading
    return "Study comparison"


def _limited_requested_dois(requested: tuple[str, ...], papers: list[Paper]) -> dict[str, str]:
    return {
        paper.doi: paper.provenance
        for paper in papers
        if paper.doi in requested and paper.provenance in {"abstract", "metadata"}
    }


def _verified_percentage_finding(
    hypothesis: str, papers: list[Paper], doi: str,
) -> PaperFinding | None:
    confirmed = [
        item for paper in papers if normalize_doi(paper.doi) == doi
        for item in paper.findings
        if item._verified_percentage_hypothesis == hypothesis
        and (item.evidence.verified or item.evidence.table_computation is not None or item.evidence.table_measurement is not None)
        and item.evidence.paper_id == paper.paper_id
        and item.evidence.stance in {"SUPPORTS", "REFUTES"} and item.evidence in paper.evidence
    ]
    return confirmed[0] if len(confirmed) == 1 else None


async def synthesize(hypothesis: str, papers: list[Paper]) -> tuple[list[MatrixRow], list[Risk], dict[str, str], str]:
    if request := named_rmse_request(hypothesis):
        return synthesize_rmse(hypothesis, papers, request)
    percentage = named_percentage_request(hypothesis, normalize=normalize)
    if percentage:
        finding = _verified_percentage_finding(hypothesis, papers, percentage.doi)
        if finding is None:
            return [open_percentage_row(papers, percentage.doi)], [], {}, OPEN_PERCENTAGE_METHOD
        row = MatrixRow(
            dimension=PERCENTAGE_DIMENSION, status="SINGLE_STUDY",
            consensus_summary=finding.summary, evidence=[finding.evidence],
        )
        risk = Risk(
            risk_id="RISK_01", severity="MEDIUM", title="Match the reported study conditions",
            description="The cited threshold result applies to the conditions specified in the study.",
            mitigation="Record the named parameter, the other study condition, and the measured percentage in each follow-up run.",
            evidence=[finding.evidence.model_copy(update={"stance": "CONTEXT"})],
        )
        return [row], [risk], {}, VERIFIED_PERCENTAGE_METHOD

    method = requested_method_transfer(hypothesis)
    if method and not has_transfer_result(papers, method):
        return [reopen_method_row(row, method) for row in _fallback_matrix(papers, None)], [], {}, TRANSFER_OPEN_METHOD
    papers_by_id = {paper.paper_id: paper for paper in papers}
    paper_titles = {paper.paper_id: paper.title for paper in papers}
    requested = requested_dois_in(hypothesis)
    named_paper_ids = None
    if len(requested) == 1:
        named_paper_ids = {paper.paper_id for paper in papers if normalize_doi(paper.doi) == requested[0]}
    pool = []
    for entry in [entry for paper in papers for entry in paper.evidence if entry.verified][:24]:
        stance = _evidence_stance(entry.stance, hypothesis, paper_titles.get(entry.paper_id, ""), entry.quote)
        pool.append(entry if stance == entry.stance else entry.model_copy(update={"stance": stance}))
    density_claim = _density_dendrite_claim(hypothesis)
    profile = workload(hypothesis)
    # A generic synthetic template cannot apply controls to a domain-specific experiment.
    allowed = sorted(PROFILES[profile]) if profile != "generic" else []
    if not pool:
        return _fallback_matrix(papers, named_paper_ids), [], {}, "insufficient evidence"
    finding_kinds = {
        (finding.evidence.paper_id, finding.evidence.locator, finding.evidence.quote): finding.kind
        for paper in papers for finding in paper.findings
    }
    confirmed_latency = {
        (finding.evidence.paper_id, finding.evidence.locator, finding.evidence.quote): finding.summary
        for paper in papers for finding in paper.findings
        if finding._verified_latency_hypothesis == hypothesis
    }
    request = {
        "instruction": (
            "Compare the exact evidence provided for the hypothesis. Return JSON with rows and risks. "
            "Each row must have dimension, status, summary, confounder, conditions_matched, evidence_indexes. "
            "Name the specific phenomenon or measurement in each row's dimension using the supplied hypothesis and excerpts. "
            "Use a short distinct heading for each row. Do not use JSON field names or status values. "
            "Use CONSENSUS for corroboration across comparable studies; use CONTRADICTION only when comparable studies "
            "make opposing claims, CONFOUNDED for different conditions or metrics, UNTESTED for gaps limited to the retrieved papers. "
            "Do not infer that a setup difference caused a result. Evidence from a different material, system, or outcome "
            "can explain a confound or a gap, but cannot directly support or refute the hypothesis. "
            "A reported observation in the hypothesis's predicted direction supports it. The opposite direction can refute it. "
            "Describe missing tests within the supplied sources, not the whole literature. Every substantive row needs evidence indexes. "
            "Each risk has severity HIGH/MEDIUM/LOW, title, description, mitigation, control, evidence_indexes. "
            "Choose control from allowed_controls only when the mitigation is the same operation, or use an empty string. "
            "An empty allowed_controls list means the starter is illustrative. In that case, leave all controls empty. "
            "Use paper metadata as context; cite only supplied indexed excerpts. No new citations or code. "
            "Figure flags are advisory visual classifications, not evidence of a paper's result."
        ),
        "hypothesis": hypothesis,
        "allowed_controls": allowed,
        "papers": [{
            "id": paper.paper_id, "title": paper.title, "setup": paper.setup.model_dump(),
            "figure_flags": [figure.tm_audit for figure in paper.figures if figure.tm_audit],
        } for paper in papers],
        "evidence": [{
            "index": i, "kind": finding_kinds.get((item.paper_id, item.locator, item.quote)),
            **item.model_dump(),
        } for i, item in enumerate(pool)],
    }
    limited_dois = _limited_requested_dois(requested, papers)
    _, requested_latency_doi = latency_threshold(normalize(hypothesis))
    if requested:
        request["requested_dois"] = requested
        request["requested_paper_ids"] = {paper.doi: paper.paper_id for paper in papers if paper.doi in requested}
        request["instruction"] += (
            " Attribute a result to a requested DOI only when the selected excerpt belongs to its matching paper ID. "
            "Use other papers as context for claims about a named work. If the named work is missing, leave its result unresolved."
        )
        if limited_dois:
            request["limited_source_coverage"] = limited_dois
            request["instruction"] += (
                " For an abstract-only or metadata-only requested study, say when the available text does not establish "
                "a matching result. Do not infer that the full study did not report or test something."
            )
    try:
        value, model = await json_response("synthesizer", json.dumps(request, ensure_ascii=False))
    except ModelUnavailable:
        return _fallback_matrix(papers, named_paper_ids), [], {}, "deterministic fallback"

    row_drafts = value.get("rows")
    rows = []
    for item in row_drafts if isinstance(row_drafts, list) else []:
        if not isinstance(item, dict):
            continue
        status = str(item.get("status") or "UNTESTED").upper()
        evidence = _evidence_indexes(item.get("evidence_indexes"), pool)
        if not evidence:
            continue
        if status not in ("CONSENSUS", "CONTRADICTION", "CONFOUNDED", "UNTESTED"):
            status = "UNTESTED"
        proposed_status = status
        comparable = status not in ("CONSENSUS", "CONTRADICTION") or item.get("conditions_matched") is True
        if not comparable:
            status = "CONFOUNDED"
        if status == "CONTRADICTION" and not _opposing_papers(evidence):
            status = "CONFOUNDED"
        summary = str(item.get("summary") or "Comparison pending.")[:1000]
        confounder = str(item.get("confounder") or "")[:750]
        heading = _row_heading(item.get("dimension"), summary)
        if density_claim and (not comparable or not _direct_comparison_supported(proposed_status, evidence)):
            if status != "CONFOUNDED":
                status = "UNTESTED"
            title = paper_titles.get(evidence[0].paper_id)
            heading = _row_heading(f"Related evidence · {title}" if title else "Scope of the cited evidence", "")
            summary = "The cited excerpts provide context. Direct comparison of dendrite formation remains unconfirmed here."
            confounder = ""
        elif profile == "quantization":
            correction = _quantization_scope_correction(evidence, proposed_status, status, heading, summary)
            if correction is None and status == "CONFOUNDED":
                correction = correct_context_length(evidence, heading, summary)
            if correction:
                status = "CONFOUNDED"
                heading, summary, confounder = correction
        row = MatrixRow(
            dimension=heading,
            status=status,
            consensus_summary=summary,
            confounding_factor=confounder,
            evidence=evidence,
        )
        if profile == "quantization":
            row = qualify_weight_scope(hypothesis, row, papers_by_id)
            row = qualify_cache_precision(hypothesis, row, papers_by_id)
            row = qualify_fp4_cache_scope(hypothesis, row, papers_by_id)
        row = qualify_irrigation_scope(hypothesis, row, papers_by_id)
        qualified = qualify_single_paper_conflict(row)
        if qualified is not row and profile == "quantization":
            qualified = note_cache_precision(qualified)
        qualified = qualify_joint_paper_attribution(qualified, papers)
        qualified = qualify_caption_outcome(qualified)
        qualified = qualify_context_only_consensus(qualified)
        latency_row = qualify_latency_row(hypothesis, qualified, confirmed_latency, normalize, papers_by_id)
        # Keep the numeric review's narrower unresolved explanation when it checked this DOI.
        scope_summary = (
            latency_row.consensus_summary
            if latency_row is not qualified and requested_latency_doi and not limited_dois else None
        )
        row = _qualify_requested_study_scope(latency_row, named_paper_ids, scope_summary)
        rows.append(qualify_method_row(row, method) if method else row)
        if len(rows) == 8:
            break

    risk_drafts = value.get("risks")
    risks, controls = [], {}
    for item in risk_drafts if isinstance(risk_drafts, list) else []:
        if not isinstance(item, dict) or not item.get("title"):
            continue
        evidence = _evidence_indexes(item.get("evidence_indexes"), pool)
        if not evidence or (method and not has_method_result(evidence, method)):
            continue
        if method:
            evidence = [method_transfer_context(entry, method) for entry in evidence]
        risk_id = f"RISK_{len(risks)+1:02d}"
        control = str(item.get("control") or "")
        if control in allowed:
            controls[risk_id] = control
        severity = str(item.get("severity") or "MEDIUM").upper()
        if severity not in ("HIGH", "MEDIUM", "LOW"):
            severity = "MEDIUM"
        risks.append(Risk(
            risk_id=risk_id, severity=severity, title=str(item["title"])[:170],
            description=str(item.get("description") or "")[:800],
            mitigation=str(item.get("mitigation") or "")[:800],
            enabled_by_default=control in allowed, evidence=evidence,
        ))
        if len(risks) == 6:
            break
    risks.sort(key=lambda item: ("HIGH", "MEDIUM", "LOW").index(item.severity))
    if not rows:
        return _fallback_matrix(papers, named_paper_ids), risks, controls, f"{model} ({NO_COMPARISON_ROWS})"
    return _coalesce_doi_latency_rows(hypothesis, rows), risks, controls, model


def _review_setting(name: str, default: int, upper: int) -> int:
    try:
        value = int(os.getenv(name, ""))
    except ValueError:
        return default
    return value if 1 <= value <= upper else default


def _ignore_progress(_stage: str) -> None:
    pass


async def _analyze_versioned_arxiv(
    hypothesis: str, domain: str, edition: ArxivEdition | None, on_stage: Callable[[str], None],
) -> AnalysisResponse:
    started = perf_counter()
    papers = []
    rows = [arxiv_open_row(SCOPE_NOTICE)]
    reports = []
    risks = []
    controls = {}
    extraction = "no versioned source reviewed"
    synthesis = ARXIV_OPEN_METHOD
    retrieved = reviewed = started

    if edition:
        table = asks_for_arxiv_table(hypothesis)
        request = arxiv_table_request(hypothesis) if table else None
        on_stage("literature_search")
        document = await load_paper(
            arxiv_metadata(edition), arxiv_edition=edition, retain_arxiv_table_source=request is not None,
        )
        retrieved = perf_counter()
        bound = document.get("arxiv_version") == edition.pin and normalize_doi(document.get("doi")) == edition.doi
        report = {
            "source": "arXiv", "state": "ok" if bound else "unavailable",
            "detail": f"arXiv:{edition.pin} retrieved directly." if bound else f"The exact arXiv:{edition.pin} source could not be verified.",
        }
        reports = [report]
        paper = _paper(document if bound else arxiv_metadata(edition), [])
        if not bound:
            rows = [arxiv_open_row(VERSION_NOTICE)]
            reviewed = perf_counter()
        elif table:
            on_stage("paper_review")
            html = document.get("arxiv_table_html")
            source_url = document.get("arxiv_table_url")
            result = await asyncio.to_thread(arxiv_table_result, html, request) if (
                request and isinstance(html, str) and source_url == edition.html_url
            ) else None
            reviewed = perf_counter()
            on_stage("cross_paper_synthesis")
            if result:
                finding = arxiv_table_finding(paper, edition, result)
                paper.evidence = [finding.evidence]
                paper.findings = [finding]
                rows = [arxiv_table_row(finding.evidence)]
                extraction = "versioned arXiv HTML"
                synthesis = ARXIV_TABLE_METHOD
            else:
                rows = [arxiv_open_row(TABLE_NOTICE)]
                extraction = "requested edition retrieved"
        else:
            on_stage("paper_review")
            paper, extraction = await _extract(document, hypothesis, asyncio.Semaphore(1))
            reviewed = perf_counter()
            on_stage("cross_paper_synthesis")
            rows, risks, controls, synthesis = await synthesize(hypothesis, [paper])
        papers = [paper]

    finished = perf_counter()
    return AnalysisResponse(
        query_id=uuid.uuid4().hex, hypothesis=hypothesis, domain=domain, papers=papers,
        synthesis_matrix=rows, premortem_risks=risks, starter_code=starter_for(hypothesis, controls),
        source_reports=reports, warnings=[f"Extraction: {extraction}. Synthesis: {synthesis}."],
        stats=AnalysisStats(
            papers_analyzed=sum(bool(paper.evidence) for paper in papers), paper_candidates=len(papers),
            institutes_queried=[report["source"] for report in reports],
            contradictions_found=sum(row.status == "CONTRADICTION" for row in rows),
            stage_seconds={
                "literature_search": round(retrieved - started, 3),
                "paper_review": round(reviewed - retrieved, 3),
                "cross_paper_synthesis": round(finished - reviewed, 3),
                "total": round(finished - started, 3),
            },
        ),
    )


async def analyze(
    hypothesis: str, domain: str, *, on_stage: Callable[[str], None] = _ignore_progress,
) -> AnalysisResponse:
    editions, edition = arxiv_target(hypothesis)
    if editions:
        return await _analyze_versioned_arxiv(hypothesis, domain, edition, on_stage)
    if table_key := publisher_table_intent(hypothesis):
        return await analyze_publisher_table(hypothesis, domain, table_key, on_stage)
    if scoped_article := publisher_prose_intent(hypothesis):
        return await analyze_publisher_prose(hypothesis, domain, scoped_article, on_stage, cite=cite_quote)
    paper_limit = _review_setting("LIVE_PAPER_LIMIT", DEFAULT_PAPER_LIMIT, 12)
    concurrency = _review_setting("LIVE_EXTRACT_CONCURRENCY", DEFAULT_EXTRACT_CONCURRENCY, 4)
    query_id = uuid.uuid4().hex
    started = perf_counter()
    on_stage("query_expansion")
    queries, expansion = await _queries(hypothesis, domain)
    expanded_at = perf_counter()
    # Lowering the review cap must not narrow the results requested from each provider.
    requested_dois = requested_dois_in(hypothesis)[:paper_limit]
    exact = {"requested_dois": requested_dois} if requested_dois else {}
    on_stage("literature_search")
    found, reports = await search_papers(queries, limit=max(DEFAULT_PAPER_LIMIT, paper_limit), **exact)
    searched_at = perf_counter()
    parser_gate = asyncio.Semaphore(4)
    model_gate = asyncio.Semaphore(concurrency)
    percentage = named_percentage_request(hypothesis, normalize=normalize)
    scoped = named_rmse_request(hypothesis) or percentage
    retain_table_source = percentage is not None and supports_percentage_table(percentage)

    async def review_paper(paper: dict) -> tuple[Paper, str]:
        async with parser_gate:
            try:
                if scoped and normalize_doi(paper.get("doi")) == scoped.doi:
                    document = await load_paper(
                        paper, scoped_doi=scoped.doi, retain_pmc_table_source=retain_table_source,
                    )
                else:
                    document = await load_paper(paper)
            except (OSError, ValueError, TimeoutError):
                document = {**paper, "pages": [], "figures": [], "provenance": "metadata"}
        return await _extract(document, hypothesis, model_gate)

    on_stage("paper_review")
    extraction = await asyncio.gather(*(review_paper(paper) for paper in found[:paper_limit]))
    reviewed_at = perf_counter()
    papers = [paper for paper, _ in extraction]
    on_stage("cross_paper_synthesis")
    rows, risks, controls, synthesizer = await synthesize(hypothesis, papers)
    if synthesizer == VERIFIED_PERCENTAGE_METHOD:
        confirmed_paper_id = rows[0].evidence[0].paper_id
        papers = [paper if paper.paper_id == confirmed_paper_id else _percentage_context(paper) for paper in papers]
    elif synthesizer == OPEN_PERCENTAGE_METHOD:
        papers = open_percentage_papers(papers)
    else:
        papers = [qualify_weight_findings(hypothesis, paper) for paper in papers]
    synthesized_at = perf_counter()
    extractor_models = sorted({model for _, model in extraction})
    warnings = [
        f"Search queries ({expansion}): {queries[0]} | {queries[1]}",
        f"Extraction: {', '.join(extractor_models) or 'no source text'}. Synthesis: {synthesizer}.",
    ]
    if missing_dois := [doi for doi in requested_dois if not any(paper.doi == doi for paper in papers)]:
        warnings.append(f"The search left these requested DOIs unresolved. {', '.join(missing_dois)}.")
    for doi, source in _limited_requested_dois(requested_dois, papers).items():
        warnings.append(f"Requested study {doi} · {source} only. Coverage is limited to the retrieved text.")
    if any(paper.provenance != "pdf" for paper in papers):
        warnings.append("Some results use abstracts, repository text, XML, or metadata. Source locators identify what was available.")
    return AnalysisResponse(
        query_id=query_id, hypothesis=hypothesis, domain=domain, papers=papers,
        synthesis_matrix=rows, premortem_risks=risks, starter_code=starter_for(hypothesis, controls),
        source_reports=reports, warnings=warnings,
        stats=AnalysisStats(
            papers_analyzed=len([paper for paper in papers if paper.evidence]),
            paper_candidates=len(found),
            institutes_queried=[report["source"] for report in reports],
            contradictions_found=sum(row.status == "CONTRADICTION" for row in rows),
            stage_seconds={
                "query_expansion": round(expanded_at - started, 3),
                "literature_search": round(searched_at - expanded_at, 3),
                "paper_review": round(reviewed_at - searched_at, 3),
                "cross_paper_synthesis": round(synthesized_at - reviewed_at, 3),
                "total": round(synthesized_at - started, 3),
            },
        ),
    )
