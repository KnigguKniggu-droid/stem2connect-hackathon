"""Resolve explicit latency thresholds using a single verified measurement."""

from dataclasses import dataclass
from decimal import Decimal
import operator
import re

from .fetcher import normalize_doi, requested_dois_in
from .schemas import MatrixRow, Paper

NUMBER = r"(?:\d{1,9}(?:\.\d{1,9})?|\.\d{1,9})"
UNIT = r"(?:milliseconds?|msecs?|ms|microseconds?|µs|μs|us|seconds?|secs?|s)"
PERCENTILE = r"(?:p\s*(?:100|\d{1,2}(?:\.\d+)?)|\d{1,3}(?:\.\d+)?(?:st|nd|rd|th)[ ‑–-]+percentile)"
METRIC = rf"{PERCENTILE}\s+(?:(?:end[- ]to[- ]end|answer|response|request|query|per[- ]command)\s+)?(?:latency|TTFT|TPOT)"
OPERATORS = (
    (r"<=|≤|at most|no more than|no greater than", operator.le, "at most", "above"),
    (r">=|≥|at least|no less than", operator.ge, "at least", "below"),
    (r"<|below|under|less than|lower than", operator.lt, "below", "at least"),
    (r">|above|over|more than|greater than|higher than|exceed(?:ed|s)?", operator.gt, "above", "at most"),
    (r"==|=|equal to|exactly", operator.eq, "equal to", "different from"),
)
THRESHOLD = re.compile(
    rf"(?:(?P<scope>(?:in|under|on|during|for)\s+[^,?!]{{1,145}}),\s*)?"
    rf"(?:(?:is|was|were|did)\s+)?(?:the\s+)?(?:(?P<subject>[\w.-]+)['’]s\s+|(?P<refers_to_owner>its)\s+)?"
    rf"(?P<metric>{METRIC})\s+(?:(?:was|is|were|measure(?:d|s)?)\s+)?"
    rf"(?P<op>{'|'.join(option[0] for option in OPERATORS)})\s*(?P<value>{NUMBER})\s*(?P<unit>{UNIT})\s*[.!?]?",
    re.I,
)
TRAILING_DOI = re.compile(r"(?P<question>.+?)\s+DOI(?:\s*:\s*|\s+)(?P<identifier>\S+)", re.I)
SOURCE_VALUE = re.compile(
    rf"(?P<metric>\b{METRIC})\s*(?:\(\s*(?P<column_unit>{UNIT})\s*\)\s*)?(?::|=|\bwas\b|\bis\b|\bof\b)?\s*"
    rf"(?P<value>{NUMBER})(?![\d.]|,\s*\d|[eE][+-]?\d)(?:\s*(?P<unit>{UNIT})(?!\w))?",
    re.I,
)
TABLE_UNIT = re.compile(rf"^Metric\s+Values?\s*\(\s*(?P<unit>{UNIT})\s*\)(?=\s|$)", re.I)
TABLE_CAPTION = re.compile(r"^Table\s+\w+(?:[.:]\s+|\s+)", re.I)
METHOD_HEADER = re.compile(r"^Method(?P<columns>(?:\s+(?:Mean|Median|P\d{1,3}|Peak)\s*\([A-Za-zµμ]+\))+)\s+", re.I)
METHOD_COLUMN = re.compile(r"(?P<label>Mean|Median|P\d{1,3}|Peak)\s*\((?P<unit>[A-Za-zµμ]+)\)", re.I)
VECTOR_HEADER = re.compile(r"^Metric\s+(?P<columns>(?:[\w.+-]+\s+){1,15}[\w.+-]+)$", re.I)
NEXT_NUMBER = re.compile(rf"\s+{NUMBER}(?![\d.])")
NOT_MEASURED = re.compile(
    r"\b(?:target(?:ed|s)?|budget|SLO|objective|planned|expected|predicted|hypothetical|simulated value|was not measured)\b",
    re.I,
)
RANGE_TAIL = re.compile(r"\s*(?:[–—\-/±%~]|to\s+\d|or\s+\d|(?:approximately|roughly|circa)\b)", re.I)
OTHER_TIME_UNITS = re.compile(r"\s*(?:ns|nsec|nanoseconds?|min|minutes?|hrs?|hours?)\b", re.I)
COMPARE_TAIL = re.compile(r"\s*,?\s*(?:versus|vs\.?|compared\s+(?:with|to))\b", re.I)
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")
NEW_SETTING = re.compile(r"^(?:in|during|under|on|for|with|separately)\b", re.I)
MEASUREMENT_SETUP = re.compile(r"^(?:we\s+(?:(?:also|then)\s+)?(?:measured|evaluated)|both\s+(?:systems|methods|models)\s+used)\b", re.I)
LIVE_CONDITION = re.compile(r"\b(?:production|live)\b", re.I)
REPLAY = re.compile(r"\b(?:simulat\w*|replay\w*|synthetic)\b", re.I)
WORDS = re.compile(r"[a-z0-9]+")
PAPER_OWNER = re.compile(r"(?<![\w/])(?P<name>[\w./-]+)['’]s\b", re.I)
SCOPE_WORDS = {"in", "under", "on", "during", "for", "the", "a", "an", "of", "using", "with", "test", "tested",
               "experiment", "experiments", "benchmark", "benchmarks", "study", "configuration", "same", "comparison"}
COUNT_WORDS = {"one": "1", "single": "1", "two": "2", "three": "3", "four": "4", "eight": "8"}


@dataclass(frozen=True)
class Duration:
    value: Decimal
    unit: str

    @classmethod
    def from_text(cls, value: str, unit: str):
        unit = unit.casefold()
        if unit.startswith(("us", "µ", "μ", "micro")):
            canonical = "µs"
        elif unit.startswith(("ms", "mill")):
            canonical = "ms"
        else:
            canonical = "s"
        return cls(Decimal(value), canonical)

    @property
    def seconds(self):
        return self.value.scaleb({"s": 0, "ms": -3, "µs": -6}[self.unit])

    def __str__(self):
        return f"{self.value:f} {self.unit}"


@dataclass(frozen=True)
class Comparison:
    stance: str
    summary: str


def _terms(value: str) -> set[str]:
    return {COUNT_WORDS.get(word, word) for word in WORDS.findall(value.casefold())}


def latency_threshold(text: str) -> tuple[re.Match | None, str | None]:
    """Read a threshold claim and its optional explicit trailing DOI."""
    if claim := THRESHOLD.fullmatch(text):
        return claim, None
    if (tail := TRAILING_DOI.fullmatch(text)) and not requested_dois_in(tail["question"]):
        identifier = tail["identifier"]
        doi = normalize_doi(identifier.rstrip(".,;:"))
        if doi and requested_dois_in(identifier) == (doi,) and (claim := THRESHOLD.fullmatch(tail["question"])):
            return claim, doi
    return None, None


def _metric_key(value: str) -> tuple[Decimal, str]:
    percentile = re.search(r"\d+(?:\.\d+)?", value)
    family = re.sub(rf"^{PERCENTILE}\s+", "", value, flags=re.I)
    family = " ".join(family.casefold().replace("-", " ").split())
    return Decimal(percentile[0]), family


def _owning_block(source, document: dict, selected: str, normalize) -> tuple[int, list[str]] | None:
    owners = []
    for page in document.get("pages", []):
        if page.get("page") != source.page or normalize(page.get("locator") or "").casefold() != source.locator.casefold():
            continue
        blocks = [normalize(block) for block in page["text"].split("\n\n")]
        for index, block in enumerate(blocks):
            if block.count(selected) == 1:
                owners.append((index, blocks))
            elif selected in block:
                return None
    return owners[0] if len(owners) == 1 else None


def _nearby_table_text(index: int, blocks: list[str]) -> str:
    adjacent = blocks[max(0, index - 1):index] + blocks[index + 1:index + 2]
    return " ".join(text for text in adjacent if TABLE_CAPTION.match(text) or text.startswith("Metrics:"))[:560]


def _prose_context(block: str, offset: int) -> tuple[str, str]:
    """Keep scope on the containing measurement and explicit setup in its paragraph."""
    starts = [0, *(match.end() for match in SENTENCE.finditer(block)), len(block)]
    preceding = []
    for start, end in zip(starts, starts[1:]):
        sentence = block[start:end].strip()
        if start <= offset < end:
            if NEW_SETTING.match(sentence):
                return sentence, sentence
            setup = [text for finish, text in preceding if offset - finish <= 390 and MEASUREMENT_SETUP.match(text)]
            return sentence, " ".join([*setup, sentence])
        preceding.append((end, sentence))
    return block, block


def _measured_method_row(quote: str, subject: str, key: tuple[Decimal, str]) -> tuple[Duration, str] | None:
    header = METHOD_HEADER.match(quote)
    if not header or not subject:
        return None
    columns = list(METHOD_COLUMN.finditer(header["columns"]))
    positions = [index for index, column in enumerate(columns) if column["label"].casefold() == f"p{key[0]:f}"]
    if len(positions) != 1:
        return None
    rows = quote[header.end():]
    row = re.compile(rf"(?P<subject>[\w.+-]+)(?P<values>(?:\s+{NUMBER}){{{len(columns)}}})(?:\s+|$)")
    matched = [entry for entry in row.finditer(rows) if entry["subject"].casefold() == subject.casefold()]
    if len(matched) != 1 or " ".join(piece[0].strip() for piece in row.finditer(rows)) != rows.strip():
        return None
    index = positions[0]
    unit = columns[index]["unit"]
    if not re.fullmatch(UNIT, unit, re.I):
        return None
    return Duration.from_text(matched[0]["values"].split()[index], unit), rows


def _column_value(subject: str, value: re.Match, tail: str, source, companions, block: str) -> Duration | None:
    if not subject or not value["column_unit"] or not re.fullmatch(rf"(?:\s+{NUMBER})+\s*", tail):
        return None
    candidates = [entry.quote for entry in companions if entry.verified and entry.paper_id == source.paper_id
                  and entry.locator == source.locator and block.startswith(entry.quote) and VECTOR_HEADER.fullmatch(entry.quote)]
    if len(set(candidates)) != 1:
        return None
    columns = VECTOR_HEADER.fullmatch(candidates[0])["columns"].casefold().split()
    values = [value["value"], *tail.split()]
    if len(values) != len(columns) or columns.count(subject.casefold()) != 1:
        return None
    return Duration.from_text(values[columns.index(subject.casefold())], value["column_unit"])


def _read_observation(key, subject, source, document, normalize, companions) -> tuple[Duration, str, str] | None:
    quote = source.quote
    if NOT_MEASURED.search(quote):
        return None
    if method := _measured_method_row(quote, subject, key):
        duration, rows = method
        owner = _owning_block(source, document, rows.strip(), normalize)
        if owner:
            nearby = _nearby_table_text(*owner)
            return None if NOT_MEASURED.search(nearby) else (duration, f"{quote} {nearby}", "latency")
        return None

    matches = [item for item in SOURCE_VALUE.finditer(quote) if _metric_key(item["metric"])[0] == key[0]]
    if len(matches) != 1:
        return None
    observed = matches[0]
    family = _metric_key(observed["metric"])[1]
    head, tail = quote[:observed.start()], quote[observed.end():]
    if RANGE_TAIL.match(tail) or (not observed["unit"] and OTHER_TIME_UNITS.match(tail)):
        return None
    header = TABLE_UNIT.match(quote)
    units = [unit for unit in (observed["unit"], observed["column_unit"], header["unit"] if header else None) if unit]
    if len({Duration.from_text("1", unit).unit for unit in units}) != 1:
        return None
    owner = _owning_block(source, document, observed[0], normalize)
    context = quote
    if owner:
        index, blocks = owner
        block = blocks[index]
        at = block.index(observed[0])
        nearby = _nearby_table_text(index, blocks)
        if NOT_MEASURED.search(nearby):
            return None
        vector = NEXT_NUMBER.match(tail)
        if vector or header:
            context = f"{quote} {nearby}"
        else:
            sentence, context = _prose_context(block, at)
            if NOT_MEASURED.search(sentence):
                return None
        if vector:
            actual = _column_value(subject, observed, tail, source, companions, block)
            return (actual, context, family) if actual else None
    elif NEXT_NUMBER.match(tail):
        return None

    if subject and not re.search(rf"\b{re.escape(subject)}['’]s\s*$", head, re.I):
        return None
    if COMPARE_TAIL.match(tail) and not subject:
        return None
    return Duration.from_text(observed["value"], units[0]), context, family


def compare_latency(hypothesis: str, source, document: dict, normalize, companions=()) -> Comparison | None:
    if not source.verified or source.stance not in ("SUPPORTS", "REFUTES"):
        return None
    claim, trailing_doi = latency_threshold(normalize(hypothesis))
    if not claim or (trailing_doi and normalize_doi(document.get("doi")) != trailing_doi):
        return None
    scope = claim["scope"] or ""
    doi = requested_dois_in(scope)
    if doi and doi != (document.get("doi"),):
        return None
    owner = PAPER_OWNER.search(scope)
    if owner and owner["name"].casefold() not in doi and not _terms(owner["name"]) <= _terms(document.get("title", "")):
        return None
    subject = claim["subject"]
    if claim["refers_to_owner"]:
        if not owner or owner["name"].casefold() in doi:
            return None
        subject = owner["name"]
    if owner:
        scope = scope[:owner.start()] + scope[owner.end():]
    if doi:
        scope = re.sub(re.escape(doi[0]), "", scope, flags=re.I)
    key = _metric_key(claim["metric"])
    observed = _read_observation(key, subject, source, document, normalize, companions)
    if not observed:
        return None
    actual, context, family = observed
    requested_family = key[1]
    if requested_family != family:
        if family != "latency" or not re.search(rf"\b{re.escape(requested_family.removesuffix(' latency'))}\b", context.replace("-", " "), re.I):
            return None
    if _terms(scope) - SCOPE_WORDS - _terms(context):
        return None
    if LIVE_CONDITION.search(scope) and REPLAY.search(context):
        return None
    return _comparison(actual, claim)


def _comparison(actual: Duration, claim: re.Match) -> Comparison:
    threshold = Duration.from_text(claim["value"], claim["unit"])
    _, operation, description, complement = next(option for option in OPERATORS if re.fullmatch(option[0], claim["op"], re.I))
    supports = operation(actual.seconds, threshold.seconds)
    relation = description if supports else complement
    summary = f"The cited measurement is {actual}. This is {relation} {threshold}."
    return Comparison("SUPPORTS" if supports else "REFUTES", summary)


def qualify_latency_row(
    hypothesis: str, row: MatrixRow, confirmed: dict[tuple[str, str, str], str], normalize,
    papers: dict[str, Paper] | None = None,
) -> MatrixRow:
    claim, trailing_doi = latency_threshold(normalize(hypothesis))
    if not claim:
        return row
    metric = _metric_key(claim["metric"])
    prose = f"{row.dimension} {row.consensus_summary}"
    if not any(_metric_key(item[0])[0] == metric[0] for item in re.finditer(METRIC, prose, re.I)):
        return row
    facts = []
    qualified = []
    verified_scope = False
    needs_scope_check = False
    matching_papers = {
        paper_id for paper_id, paper in (papers or {}).items() if normalize_doi(paper.doi) == trailing_doi
    } if trailing_doi else set()
    for entry in row.evidence:
        if not entry.verified or entry.stance not in ("SUPPORTS", "REFUTES"):
            qualified.append(entry)
            continue
        if trailing_doi and entry.paper_id not in matching_papers:
            qualified.append(entry.model_copy(update={"stance": "CONTEXT"}))
            continue
        fact = confirmed.get((entry.paper_id, entry.locator, entry.quote))
        if fact:
            verified_scope = True
        else:
            # Saved analyses can still prove the arithmetic from a self-contained citation.
            observed = _read_observation(metric, claim["subject"], entry, {}, normalize, ())
            if observed and observed[2] == metric[1]:
                comparison = _comparison(observed[0], claim)
                fact = comparison.summary.replace("The cited measurement", "The quoted value", 1)
                if claim["scope"]:
                    fact += " The supplied excerpt leaves the requested setting unresolved."
                if comparison.stance != entry.stance or claim["scope"]:
                    entry = entry.model_copy(update={"stance": "CONTEXT"})
                    needs_scope_check = True
        qualified.append(entry)
        if fact and fact not in facts:
            facts.append(fact)
    if not facts:
        if not trailing_doi:
            return row
        context = [
            entry.model_copy(update={"stance": "CONTEXT"}) if entry.stance in ("SUPPORTS", "REFUTES") else entry
            for entry in qualified
        ]
        return row.model_copy(update={
            "status": "UNTESTED",
            "consensus_summary": "The cited excerpts do not verify the requested paper's latency measurement.",
            "confounding_factor": "", "evidence": context,
        })
    update = {"dimension": f"{claim['metric']} threshold", "consensus_summary": " ".join(facts), "evidence": qualified}
    single_scope = verified_scope and len({entry.paper_id for entry in qualified if entry.verified}) == 1
    if trailing_doi or needs_scope_check or (row.status == "CONFOUNDED" and single_scope):
        update.update(status="UNTESTED", confounding_factor="")
    return row.model_copy(update=update)
