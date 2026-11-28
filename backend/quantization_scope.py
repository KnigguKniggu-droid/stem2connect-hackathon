import re

from .schemas import Evidence, MatrixRow, Paper


TOKEN_COUNT = r"(?<![\w.,])(?P<count>[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d{0,8})(?P<unit>[km])?(?![\w,]|\.\d)"
CONTEXT = r"(?:[-\s]+tokens?)?\s+(?:of\s+)?context\b"
NUMBER = re.compile(TOKEN_COUNT, re.I)
EXACT_CONTEXT = re.compile(r"\bat\s+" + TOKEN_COUNT + CONTEXT, re.I)
TOKEN_RANGE = re.compile(
    r"\b(?:up to|at most|at least|from|between|about|approximately|roughly)\s+"
    + TOKEN_COUNT + rf"(?:{CONTEXT}|\s+tokens?\b)",
    re.I,
)
ASSERTED_CONFLICT = re.compile(r"\b(?:this|that|the result)\s+(?:directly\s+)?contradicts\b", re.I)
CACHE = re.compile(r"\b(?:kv|key[-\s]+value)[-\s]+cach(?:e[sd]?|ing)\b", re.I)
CACHE_TENSORS = re.compile(
    r"\b(?:k\s*(?:/|and|&)\s*v|key\s*(?:/|and|&)\s*value"
    r"|key(?:s|[-\s]+(?:tensors?|vectors?|states?))\s*(?:/|and|&)\s*value(?:s|[-\s]+(?:tensors?|vectors?|states?)))\b",
    re.I,
)
WEIGHT_MENTION = re.compile(r"\b(?:weights?|model[-\s]+parameters?)\b", re.I)
WEIGHT_ONLY = re.compile(r"\bweights?[-\s]+only\b", re.I)
CACHE_BITS = re.compile(r"\bquantiz(?:e[sd]?|ing) the KV cache to (?:only )?([1-9]\d?) bits?\b", re.I)
MENTIONS_BITS = re.compile(r"\b(?:\d+|one|two|three|four|five|six|seven|eight)[-\s]+bits?\b", re.I)
WIDTH_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}
WIDTH = rf"(?:[1-9]\d?|{'|'.join(WIDTH_WORDS)})"
BITS_SUFFIX = r"[-\s‐‑–]+bits?\b"
WIDTH_MENTION = rf"(?<![\w./])(?:({WIDTH}){BITS_SUFFIX}|(?:int|fp)([1-9]\d?)\b)"
BIT_WIDTH = re.compile(WIDTH_MENTION, re.I)
CACHE_WIDTH_PREFIX = re.compile(WIDTH_MENTION + rf"\s+{CACHE.pattern}", re.I)
CACHE_WIDTH_SUFFIX = re.compile(CACHE.pattern + rf"\s+to\s+(?:only\s+)?{WIDTH_MENTION}", re.I)
AMBIGUOUS_WIDTH = re.compile(
    rf"\b(?:\d+[./]\d+|{WIDTH}(?:\s+(?:to|or|and)\s+|\s*[-‐‑–—]\s*){WIDTH}){BITS_SUFFIX}", re.I,
)
COMPRESSION_SCOPE = re.compile(r"\bcompression\b", re.I)
COMPRESSION_RATIO = re.compile(r"\bcompression ratios?\b", re.I)
REPORTED_COMPRESSION = re.compile(r"(?<![\w.,])([1-9]\d?)\s*[×x]\s+(?:cache\s+)?compression\b", re.I)
AT_COMPRESSION_RATIO = re.compile(
    r"\bat\s+([1-9]\d?)\s*[×x](?=\s*(?:[(,.;]|(?:cache\s+)?compression\b|$))", re.I,
)
SUMMARY_SENTENCES = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")
PRECISION_CONFLICT = re.compile(
    r"^(?:this|that|the (?:result|claim|finding|study))\s+"
    r"(?:(?:directly\s+)?(?:contradicts|refutes)|is (?:inconsistent|incompatible) with (?:the|this) (?:hypothesis|claim))\b",
    re.I,
)
CONFLICT_TAIL = re.compile(
    r",\s+(?:directly\s+)?(?:contradicting|refuting|(?:inconsistent|incompatible) with)\s+(?:the|this) (?:claim|hypothesis)\b",
    re.I,
)
DEPENDENT_OBSERVATION = re.compile(r"^(?:this|that) (?:indicates|suggests|shows)\b", re.I)
HYPOTHESIS_REFERENCE = re.compile(r"\b(?:the|this|our) (?:hypothesis|claim)\b", re.I)
CONTRADICTED_CLAIM = re.compile(r"\s+(?:the|this) (?:claim|hypothesis) that (?P<claim>[^,;.!?]+)", re.I)
UNIVERSAL_CONCLUSION = re.compile(r"\b(?:the|this) (?:hypothesis|claim) (?:is|was) not universally valid[.!?]$", re.I)
QUALIFIED_SCOPE = re.compile(
    r"\b(?:(?:do(?:es)? not|cannot)\s+(?:establish|support|show|contradict|test|address|refute)|"
    r"remains? (?:unresolved|untested|unknown|open)|leaves? [^.]{1,80} (?:unresolved|untested|unknown|open))\b",
    re.I,
)
NEGATED_WIDTH = re.compile(r"\bnot\s+(?:a\s+)?" + WIDTH_MENTION, re.I)
EXPLICIT_FOUR_BIT_FORMAT = re.compile(r"\b(?:(?:u?int|nvfp|fp)[-\s]*4|integer|floating[-\s]+point)\b", re.I)
FP4_EXCLUSION = re.compile(
    rf"\b(?:nvfp4|fp4)\b(?:\s*\(\s*|\s+is\s+)not\s+(?:an?\s+)?(?:4|four){BITS_SUFFIX}\s+{CACHE.pattern}",
    re.I,
)
FP4_CACHE_STORAGE = re.compile(
    r"\b(nvfp4|fp4)\s+(?:(?:kv|key[-\s]+value)[-\s]+)?cache\s+storage\b", re.I,
)
AMBIGUOUS_STORAGE = re.compile(
    r"\b(?:not|no|without|or|rather than|instead of|optional|proposed|could|would|might|may|alternatively)\b", re.I,
)
EXCLUDED_SETUP = re.compile(r"\b(?:exclud(?:e[sd]?|ing)|omit(?:s|ted|ting)?|avoid(?:s|ed|ing)?)\b", re.I)
PERFORMANCE_CONTRAST = re.compile(r"\b(?:while|whereas|but)\b", re.I)
ACCURACY_OR_PERFORMANCE = re.compile(r"\b(?:accuracy|performance)\b", re.I)
SEPARATE_COMPARISON = re.compile(
    r"\b(?:separate(?:ly)?|independent(?:ly)?|different (?:experiments?|metrics?|settings?|units?)"
    r"|distinct (?:experiments?|metrics?|settings?|units?)|not equivalent|not the same|not interchangeable)\b",
    re.I,
)
SPEED_METRIC = re.compile(r"\b(?:throughput|latency|speed(?:up)?|tokens?\s*(?:/\s*s|per second))\b", re.I)
QUOTED_RATIO_OBSERVATION = re.compile(
    r"^Beyond the free zone the models diverge:\s+(?P<observation>[\w.-]+ and [\w.-]+ degrade(?:d)? (?:gradually )?at\s+"
    r"(?P<multiplier>[1-9]\d?)\s*[×x]\s*\([+-]\d+(?:\.\d+)?%\s+and\s+[+-]\d+(?:\.\d+)?%\))",
    re.I,
)
FREE_ZONE_RATIO = re.compile(r"\b(?P<range>[1-9]\d?\s*[-–]\s*[1-9]\d?\s*[×x])\s+free zone\b", re.I)
PRESERVATION_GENERALIZATION = re.compile(
    r"\b(?:accuracy|performance)\s+(?:is|was)\s+not\s+"
    r"(?:uniformly|consistently|always)\s+(?:preserved|maintained|retained)\s+"
    r"across (?:architectures|models|model families|workloads)(?=[,.;]|$)",
    re.I,
)
REPORTED_CONDITION = re.compile(
    r"\b(?:at|under|within|for|in|on)\s+(?:(?:the\s+)?(?:cited|tested|evaluated|reported)"
    r"|this|these|that|those)\b|\b(?:compression|ratios?)\b",
    re.I,
)
QUANTIZATION_EFFICACY = re.compile(
    r"^(?:evidence(?: from [^;\n]{1,85}?)?|(?:the )?(?:results?|study|analysis|benchmarks?))\s+"
    r"(?:shows?|demonstrates?)\s+that\s+" + WIDTH_MENTION
    + r"\s+quantization\s+(?:preserves?|maintains?|retains?)\s+(?:reasoning quality|accuracy|performance)\b",
    re.I,
)
OPERATING_POINT_WIDTH = re.compile(WIDTH_MENTION + r"\s+operating points?\b", re.I)
WEIGHT_TO_CACHE_INFERENCE = re.compile(
    rf",\s+implying that\s+[^,;.!?]{{0,70}}{CACHE.pattern}[^,;.!?]{{0,45}}"
    r"\b(?:does not|cannot)(?:\s+universally)?\s+(?:preserve|maintain|retain)\s+[^,;.!?]+\.\s*$",
    re.I,
)
VERSIONED_MODEL = r"[a-z][a-z\d]+[-‐‑–]\d+(?:\.\d+)*(?:[-‐‑–][a-z\d]+)*"
MIXED_CONTEXT_CONFLICT = re.compile(
    rf"^(?:the (?:claim|hypothesis) that\s+)?{WIDTH_MENTION}\s+{CACHE.pattern}\s+[^;]{{1,100}}?"
    r"\b(?:is|was)\s+(?:directly\s+)?(?:contradicted|refuted) by\s+[^;]{1,120}?"
    rf"(?:\(\s*e\.g\.,\s*|(?:in|for)\s+)(?P<model>{VERSIONED_MODEL})\)?\s+"
    r"at (?:higher|longer) context lengths? and (?:higher )?compression ratios?\b",
    re.I,
)
MODEL_NAME = re.compile(rf"\b{VERSIONED_MODEL}\b", re.I)
MULTIPLIER_MODEL_LINK = re.compile(
    r"\bat\s+(?P<multiplier>[1-9]\d?)\s*[×x]\s*(?:\([^()]{1,72}\))?,?\s+(?:while|whereas)\s+"
    rf"(?P<model>{VERSIONED_MODEL})\s+(?:jumps?|degrades?|drops?|increases?|decreases?)\b",
    re.I,
)
RULER_TABLE_MODEL = re.compile(
    r"\bRULER\s+" + TOKEN_COUNT + rf"\s+(?P<model>{VERSIONED_MODEL})\s+\d+(?:\.\d+)?\s*→",
    re.I,
)
CONTEXT_LENGTH_MENTION = re.compile(r"\b(?:context lengths?|long[-\s]+context|\d+k?[-\s]+tokens)\b", re.I)
FRACTIONAL_BITS_PER_VALUE = re.compile(r"\bat\s+([1-9]\d?\.\d+)\s+bits per value\b", re.I)
DECIMAL_WIDTH = re.compile(r"(?<![\w.,/])([1-9]\d?\.\d+)\s+bits?\b", re.I)
RETRIEVAL_MULTIPLIER_FUSION = re.compile(
    r"\blong[-\s]+context retrieval accuracy on (?P<benchmark>[a-z][\w-]+)\s*,\s+"
    rf"with (?:models? like )?(?P<model>{VERSIONED_MODEL})\s+(?:experiencing|showing)\s+"
    r"(?:sharp|marked|significant) (?:drops?|degradation) at (?P<multiplier>[1-9]\d?)\s*[×x] compression\b",
    re.I,
)
RETRIEVAL_RANGE_CAPTION = re.compile(
    r"^Table \d+:\s+Long[-\s]+context retrieval accuracy on (?P<benchmark>[a-z][\w-]+)(?: \[\d+\])? "
    r"across context lengths from (?P<low>\d[\d,]*[km]?) to (?P<high>\d[\d,]*[km]?) tokens"
    r"(?:, on the (?P<baselines>[\w -]+ baselines))?\.$",
    re.I,
)
MLA_SPLIT_PRECISION_OUTCOME = re.compile(
    rf"^(?:further\s+)?compressing the content cache to (?P<content>{WIDTH_MENTION})\s+"
    rf"while retaining (?P<rope>{WIDTH_MENTION})\s+RoPE keys\s+"
    r"(?:maintains?|preserves?|retains?)\s+(?:competitive\s+)?(?:performance|accuracy)\b"
    r"(?P<outcome>[^,;.!?]*)[.!?](?:\s+•)?$",
    re.I,
)
INT_RETRIEVAL_COMPARISON = re.compile(
    r"^On [\w.-]+, (?P<baseline>[\w.-]+?)-INT(?P<bits>[1-9]\d?)\s+"
    r"remains? usable only at [^,.!?]+ and collapses after [^,.!?]+,\s*while\s+"
    r"(?P<method>[\w.-]+) keeps substantially higher retrieval accuracy\b[^,;.!?]*[.!?]$",
    re.I,
)
RETRIEVAL_OUTCOME_DIRECTION = re.compile(
    r"\b(?:accuracy|performance|scores?)\s+"
    r"(?:degrad(?:es?|ed)|drops?|dropped|declines?|declined|falls?|fell|"
    r"improves?|improved|increases?|increased|decreases?|decreased|remains? stable)\b",
    re.I,
)
COMPARATIVE_RESULT_INTRO = re.compile(
    r",\s+([\w.-]+\s+(?:demonstrates|reports|achieves)\s+(?:a|an)\s+(?:more|less)\s+than)$", re.I,
)
EVALUATION_OUTCOME = re.compile(
    r"\b(?:preserv(?:es|ed)|maintain(?:s|ed)|retain(?:s|ed)|reduc(?:es|ed)|lower(?:s|ed)|cuts?)\s+"
    r"(?:[\w‐‑–-]+\s+){0,3}(?:accuracy|reasoning quality|memory (?:use|usage|footprint))\b",
    re.I,
)
CLAIMED_CACHE_OUTCOME = re.compile(
    r"^(?:(?:[\w.-]+\s+){1,5}(?:shows?|showed|reports?|reported|finds?|found|demonstrates?|demonstrated)\s+that\s+)?"
    r"(?:(?:the|a|an|this)\s+)?"
    rf"(?:{CACHE_WIDTH_PREFIX.pattern}|{CACHE_WIDTH_SUFFIX.pattern})"
    r"(?:\s+(?:quantization|evaluation|benchmark|experiment|configuration|setup|method))?"
    rf"\s+(?:has\s+)?{EVALUATION_OUTCOME.pattern}",
    re.I,
)
NON_ASSERTIVE = re.compile(r"\b(?:no|not|never|whether|could|might|may|if|assuming|question|hypothesis)\b", re.I)


def _token_counts(match: re.Match[str]) -> set[int]:
    amount = int(match["count"].replace(",", ""))
    unit = (match["unit"] or "").lower()
    scales = {"k": (1000, 1024), "m": (1000000, 1048576)}.get(unit, (1,))
    return {amount * scale for scale in scales}


def _label(match: re.Match[str]) -> str:
    return match["count"] + (match["unit"] or "").upper()


def correct_context_length(evidence: list[Evidence], heading: str, summary: str) -> tuple[str, str, str] | None:
    if not ASSERTED_CONFLICT.search(summary):
        return None
    claimed = EXACT_CONTEXT.search(heading)
    if not claimed or len(list(NUMBER.finditer(heading))) != 1 or TOKEN_RANGE.search(heading):
        return None
    verified = [item for item in evidence if item.verified]
    if len({item.paper_id for item in verified}) != 1:
        return None
    quotes = [item.quote for item in verified]
    target = _token_counts(claimed)
    # Keep ambiguous ranges and any excerpt that could cover the requested length.
    if any(TOKEN_RANGE.search(quote) for quote in quotes) or any(
        target & _token_counts(number) for quote in quotes for number in NUMBER.finditer(quote)
    ):
        return None
    observed = {
        _label(number): _token_counts(number)
        for quote in quotes for number in EXACT_CONTEXT.finditer(quote)
    }
    if len(observed) != 1:
        return None
    label, lengths = next(iter(observed.items()))
    if max(lengths) >= min(target):
        return None
    requested = _label(claimed)
    return (
        f"Cited evaluation at {label} context",
        f"The highlighted evaluation used {label} context. The cited excerpts leave the result at {requested} context unresolved.",
        "Context length differs between the row's original claim and the highlighted evaluation.",
    )


def qualify_weight_scope(hypothesis: str, row: MatrixRow, papers: dict[str, Paper]) -> MatrixRow:
    if row.status not in ("CONFOUNDED", "UNTESTED") or not CACHE.search(hypothesis) or WEIGHT_MENTION.search(hypothesis):
        return row
    summary = row.consensus_summary
    requested = _cache_widths(hypothesis)
    directional = [item for item in row.evidence if item.verified and item.stance in ("SUPPORTS", "REFUTES")]
    cache_only = (
        len(requested) == 1 and requested == _bit_widths(BIT_WIDTH, hypothesis)
        and not AMBIGUOUS_WIDTH.search(hypothesis)
    )
    same_width_claim = (
        cache_only and requested == {4}
        and not AMBIGUOUS_WIDTH.search(summary)
        and not (WEIGHT_ONLY.search(summary) or QUALIFIED_SCOPE.search(summary) or SEPARATE_COMPARISON.search(summary))
        and (
            any(
                _bit_widths(QUANTIZATION_EFFICACY, sentence) == {4}
                or (PRECISION_CONFLICT.match(sentence) and _bit_widths(BIT_WIDTH, sentence) == {4})
                for sentence in SUMMARY_SENTENCES.split(summary)
            )
            or (
                _bit_widths(OPERATING_POINT_WIDTH, summary) == {4}
                and any(
                    _bit_widths(OPERATING_POINT_WIDTH, item.quote) == {4} and not AMBIGUOUS_WIDTH.search(item.quote)
                    for item in directional
                )
            )
        )
        and directional
    )
    explicit_claim = ASSERTED_CONFLICT.search(summary)
    if not explicit_claim and not (cache_only and directional):
        return row
    paper_ids = {item.paper_id for item in row.evidence if item.verified}
    if len(paper_ids) != 1:
        return row
    paper_id = next(iter(paper_ids))
    paper = papers.get(paper_id)
    precision = _verified_weight_only_setup(paper, row.evidence) if paper else None
    if not precision or (not explicit_claim and _bit_widths(BIT_WIDTH, precision.quote) != requested):
        return row
    if not (explicit_claim or same_width_claim):
        comparison = next((
            item.quote for item in row.evidence
            if item.verified and item.paper_id == paper_id and item.quote.rstrip().endswith(".")
            and _bit_widths(BIT_WIDTH, item.quote) == requested and not AMBIGUOUS_WIDTH.search(item.quote)
            and PERFORMANCE_CONTRAST.search(item.quote) and EVALUATION_OUTCOME.search(item.quote)
        ), None)
        if not comparison:
            return row
        sentences = SUMMARY_SENTENCES.split(summary)
        if (
            any(WEIGHT_MENTION.search(sentence) and not CACHE.search(sentence) for sentence in sentences)
            and any(CACHE.search(sentence) and QUALIFIED_SCOPE.search(sentence) for sentence in sentences)
        ):
            return row.model_copy(update={"evidence": _contextualize_directional(row.evidence)})
        return row.model_copy(update={
            "status": "UNTESTED",
            "consensus_summary": (
                f"The verified setup documents weight-only quantization. {comparison} "
                "The cited excerpts leave the effect of KV-cache quantization unresolved."
            ),
            "confounding_factor": "The verified precision refers to model weights.",
            "evidence": _contextualize_directional(row.evidence),
        })
    return row.model_copy(update={
        "status": "UNTESTED",
        "consensus_summary": (
            "The study documents a weight-only setup. The effect of KV-cache quantization on this workload remains unresolved in the cited excerpts."
        ),
        "confounding_factor": "A direct comparison needs a cited evaluation of cache precision.",
        "evidence": _contextualize_directional(row.evidence),
    })


def _bit_widths(pattern: re.Pattern[str], text: str) -> set[int]:
    widths = set()
    for words, numeric in pattern.findall(text):
        token = (words or numeric).lower()
        widths.add(int(token) if token.isdecimal() else WIDTH_WORDS[token])
    return widths


def _cache_widths(text: str) -> set[int]:
    return _bit_widths(CACHE_WIDTH_PREFIX, text) | _bit_widths(CACHE_WIDTH_SUFFIX, text)


def qualify_fp4_cache_scope(hypothesis: str, row: MatrixRow, papers: dict[str, Paper]) -> MatrixRow:
    """Separate the verified floating-point storage format from unbound claims about results."""
    if (
        row.status not in ("CONFOUNDED", "UNTESTED")
        or _cache_widths(hypothesis) != {4}
        or _bit_widths(BIT_WIDTH, hypothesis) != {4}
        or AMBIGUOUS_WIDTH.search(hypothesis)
        or EXPLICIT_FOUR_BIT_FORMAT.search(hypothesis)
        or not FP4_EXCLUSION.search(row.consensus_summary)
    ):
        return row
    verified = [item for item in row.evidence if item.verified]
    paper_ids = {item.paper_id for item in verified}
    if len(paper_ids) != 1:
        return row
    paper_id = next(iter(paper_ids))
    paper = papers.get(paper_id)
    if not paper or paper.paper_id != paper_id:
        return row
    precision = paper.setup_evidence.get("precision")
    if not precision or not precision.verified or precision.paper_id != paper_id:
        return row
    if AMBIGUOUS_STORAGE.search(precision.quote) or _bit_widths(BIT_WIDTH, precision.quote) - {4}:
        return row
    formats = {value.upper() for value in FP4_CACHE_STORAGE.findall(precision.quote)}
    if len(formats) != 1:
        return row
    storage_format = next(iter(formats))
    note = f"The verified setup identifies {storage_format} cache storage, which uses four-bit floating-point values."

    # Preserve independent full sentences already present verbatim in the selected excerpts.
    complete_excerpts = {
        " ".join(item.quote.split()) for item in verified
        if item.quote.rstrip().endswith(".") and not FP4_EXCLUSION.search(item.quote)
    }
    retained = [
        sentence for sentence in SUMMARY_SENTENCES.split(row.consensus_summary.strip())
        if " ".join(sentence.split()) in complete_excerpts
    ]
    retained_factor = row.confounding_factor if " ".join(row.confounding_factor.split()) in complete_excerpts else ""
    retained_excerpts = {" ".join(sentence.split()) for sentence in [*retained, retained_factor]}
    return row.model_copy(update={
        "dimension": "Four-bit floating-point cache storage",
        "consensus_summary": " ".join([note, *retained]),
        "confounding_factor": retained_factor,
        "evidence": [
            item.model_copy(update={"stance": "CONTEXT"})
            if item.verified and item.stance in ("SUPPORTS", "REFUTES") and " ".join(item.quote.split()) not in retained_excerpts
            else item
            for item in row.evidence
        ],
    })


def _precision_observations(sentences: list[str]) -> list[str] | None:
    retained = []
    saw_conflict = False
    for sentence in sentences:
        if PRECISION_CONFLICT.match(sentence):
            saw_conflict = True
            continue
        tail = CONFLICT_TAIL.search(sentence)
        if tail:
            saw_conflict = True
            if DEPENDENT_OBSERVATION.match(sentence):
                continue
            sentence = sentence[:tail.start()].rstrip() + "."
        retained.append(sentence)
    if saw_conflict:
        return retained
    # Directional citations can overstate evidence even when the model uses a
    # different phrase for the claim. Leave scoped descriptions and explicit gaps alone.
    if any(QUALIFIED_SCOPE.search(sentence) or NEGATED_WIDTH.search(sentence) for sentence in sentences):
        return None
    scoped = [sentence for sentence in sentences if not HYPOTHESIS_REFERENCE.search(sentence)]
    return scoped if len(scoped) != len(sentences) else None


def _limitation_ratio_quote(width: int, evidence: list[Evidence], sentences: list[str]) -> str | None:
    if len(evidence) != 1 or evidence[0].stance != "LIMITATION":
        return None
    quote = evidence[0].quote
    ratio = QUOTED_RATIO_OBSERVATION.match(quote)
    if ratio is None or ratio["multiplier"] != str(width) or SPEED_METRIC.search(quote):
        return None
    for observation, conclusion in zip(sentences, sentences[1:]):
        if (
            str(width) in AT_COMPRESSION_RATIO.findall(observation)
            and ACCURACY_OR_PERFORMANCE.search(observation)
            and not SPEED_METRIC.search(observation)
            and DEPENDENT_OBSERVATION.match(conclusion)
            and PRESERVATION_GENERALIZATION.search(conclusion)
            and not REPORTED_CONDITION.search(conclusion)
            and not AT_COMPRESSION_RATIO.search(conclusion)
        ):
            return quote
    return None


def _qualify_reported_multiplier(
    hypothesis: str, row: MatrixRow, width: int, evidence: list[Evidence], paper: Paper | None,
) -> MatrixRow:
    # The selected passages do not identify the multiplier's metric or protocol.
    if width != 4 or EXPLICIT_FOUR_BIT_FORMAT.search(hypothesis):
        return row
    summary = row.consensus_summary
    observed_ratios = [item.quote for item in evidence if QUOTED_RATIO_OBSERVATION.match(item.quote)]
    free_zones = [match["range"] for item in evidence if (match := FREE_ZONE_RATIO.search(item.quote))]
    directional = any(item.stance in ("SUPPORTS", "REFUTES") for item in evidence)
    # Identify the measurement from the selected passages. The summary can
    # omit the ratio or reframe the observation as a fixed-width result.
    ratio_only = (
        row.status == "CONFOUNDED" and len(evidence) == len(row.evidence) and observed_ratios
        and (free_zones or directional)
        and all(not SPEED_METRIC.search(item.quote) for item in evidence)
        and all(QUOTED_RATIO_OBSERVATION.match(item.quote) or FREE_ZONE_RATIO.search(item.quote) for item in evidence)
    )
    if not (ratio_only and directional) and (
        QUALIFIED_SCOPE.search(summary) or NEGATED_WIDTH.search(summary) or SEPARATE_COMPARISON.search(summary)
    ):
        return row
    sentences = SUMMARY_SENTENCES.split(summary)
    matched_contrast = any(
        ratio[1] == str(width)
        and width in _bit_widths(BIT_WIDTH, sentence[:ratio.start()])
        and _bit_widths(BIT_WIDTH, sentence) == {width}
        and not AMBIGUOUS_WIDTH.search(sentence)
        and PERFORMANCE_CONTRAST.search(sentence)
        and ACCURACY_OR_PERFORMANCE.search(sentence)
        and not SPEED_METRIC.search(sentence)
        for sentence in sentences
        for ratio in REPORTED_COMPRESSION.finditer(sentence)
    )
    if ratio_only:
        ratio_quotes = observed_ratios
    elif matched_contrast:
        ratio_quotes = [
            item.quote for item in evidence if item.stance in ("SUPPORTS", "REFUTES")
            and str(width) in AT_COMPRESSION_RATIO.findall(item.quote) and not SPEED_METRIC.search(item.quote)
        ]
    else:
        quote = _limitation_ratio_quote(width, evidence, sentences) if row.status == "CONFOUNDED" else None
        ratio_quotes = [quote] if quote else []
    if not ratio_quotes:
        return row
    if paper and any(_mentions_requested_width(item.quote, width) for item in _verified_anchors(paper)):
        return row

    result = next((
        match for quote in ratio_quotes for match in QUOTED_RATIO_OBSERVATION.finditer(quote)
        if ratio_only or match["multiplier"] == str(width)
    ), None)
    multiplier = result["multiplier"] if result else str(width)
    reported = (
        f"The cited excerpt reports that {result['observation']}." if result
        else f"The cited excerpt mentions {multiplier}×."
    )
    if ratio_only and len(set(free_zones)) == 1:
        reported += f" A second excerpt reports a {free_zones[0]} free zone."
    return row.model_copy(update={
        "dimension": "Reported compression ratios" if ratio_only and free_zones else f"Reported {multiplier}× comparison",
        "status": row.status if matched_contrast and not ratio_only else "UNTESTED",
        "consensus_summary": f"{reported} The cited excerpts leave the result for the requested {width}-bit KV cache unresolved.",
        "confounding_factor": "The selected excerpts give the multiplier. Cache bit width for that comparison remains unspecified there.",
        "evidence": [
            item.model_copy(update={"stance": "CONTEXT"})
            if item.verified and item.stance in ("SUPPORTS", "REFUTES") else item
            for item in row.evidence
        ],
    })


def _verified_anchors(paper: Paper) -> list[Evidence]:
    anchors = [*paper.evidence, *paper.setup_evidence.values(), *(finding.evidence for finding in paper.findings)]
    return [item for item in anchors if item.verified and item.paper_id == paper.paper_id]


def _verified_weight_only_setup(paper: Paper, selected: list[Evidence] | None = None) -> Evidence | None:
    precision = paper.setup_evidence.get("precision")
    if not precision or not precision.verified or precision.paper_id != paper.paper_id or not WEIGHT_ONLY.search(precision.quote):
        return None
    if AMBIGUOUS_STORAGE.search(precision.quote) or EXCLUDED_SETUP.search(precision.quote):
        return None
    # The verified setup can motivate qualification, while a selected cache
    # passage could document another experiment in the same paper.
    if any(
        item.verified and item.paper_id == paper.paper_id and (CACHE.search(item.quote) or CACHE_TENSORS.search(item.quote))
        for item in [*(selected or ()), *_verified_anchors(paper)]
    ):
        return None
    return precision


def qualify_weight_findings(hypothesis: str, paper: Paper) -> Paper:
    """Scope the displayed evidence for a cache hypothesis when only weights are documented."""
    if not _cache_widths(hypothesis) or WEIGHT_MENTION.search(hypothesis) or not _verified_weight_only_setup(paper):
        return paper
    evidence = [_as_context(item) if item.paper_id == paper.paper_id else item for item in paper.evidence]
    findings = []
    for finding in paper.findings:
        source = finding.evidence
        if source.verified and source.paper_id == paper.paper_id:
            summary = WEIGHT_TO_CACHE_INFERENCE.sub(".", finding.summary)
            contextual = _as_context(source)
            if summary != finding.summary or contextual is not source:
                finding = finding.model_copy(update={"summary": summary, "evidence": contextual})
        findings.append(finding)
    if evidence == paper.evidence and findings == paper.findings:
        return paper
    return paper.model_copy(update={"evidence": evidence, "findings": findings})


def _mentions_requested_width(quote: str, width: int) -> bool:
    return (
        width in _bit_widths(BIT_WIDTH, quote)
        or (width == 4 and bool(FP4_CACHE_STORAGE.search(quote)))
        or any(float(value) == width for value in DECIMAL_WIDTH.findall(quote))
    )


def _qualify_fractional_precision(
    row: MatrixRow, requested: int, selected: list[Evidence], paper: Paper | None,
) -> MatrixRow:
    if not paper or len(selected) != len(row.evidence):
        return row
    precision = paper.setup_evidence.get("precision")
    if not precision or not precision.verified or precision.paper_id != paper.paper_id:
        return row
    values = {float(value) for value in FRACTIONAL_BITS_PER_VALUE.findall(precision.quote)}
    if len(values) != 1 or requested in values or AMBIGUOUS_STORAGE.search(precision.quote):
        return row
    if any(AMBIGUOUS_WIDTH.search(FRACTIONAL_BITS_PER_VALUE.sub("", item.quote)) for item in [*selected, precision]):
        return row
    if not any(
        item.stance in ("SUPPORTS", "REFUTES")
        and not AMBIGUOUS_STORAGE.search(item.quote)
        and {float(value) for value in FRACTIONAL_BITS_PER_VALUE.findall(item.quote)} == values
        for item in selected
    ):
        return row
    if any(_mentions_requested_width(item.quote, requested) for item in [*selected, *_verified_anchors(paper)]):
        return row

    observed = next(iter(values))
    return row.model_copy(update={
        "dimension": f"Cited {observed:g} bits-per-value evaluation",
        "status": "UNTESTED",
        "consensus_summary": (
            f"The verified setup and a selected result specify {observed:g} bits per value. "
            f"The cited excerpts leave the requested {requested}-bit KV-cache result unresolved."
        ),
        "confounding_factor": "The cited precision differs from the requested cache bit width.",
        "evidence": _contextualize_directional(row.evidence),
    })


def _normalized_model(model: str) -> str:
    return re.sub(r"[‐‑–]", "-", model.lower())


def _quoted_multiplier_matches(quote: str, model: str, width: int) -> bool:
    links = list(MULTIPLIER_MODEL_LINK.finditer(quote))
    return (
        len(links) == 1 and _normalized_model(links[0]["model"]) == _normalized_model(model)
        and links[0]["multiplier"] == str(width)
        and not (SPEED_METRIC.search(quote) or AMBIGUOUS_WIDTH.search(quote))
    )


def _reported_multiplier(quote: str, model: str, width: int) -> str:
    reported = f"The multiplier passage includes {model} in a {width}× comparison."
    observation = QUOTED_RATIO_OBSERVATION.match(quote)
    if observation and observation["multiplier"] == str(width):
        reported += f" It reports that {observation['observation']}."
    return reported


def _as_context(item: Evidence) -> Evidence:
    if item.verified and item.stance in ("SUPPORTS", "REFUTES"):
        return item.model_copy(update={"stance": "CONTEXT"})
    return item


def _contextualize_directional(evidence: list[Evidence]) -> list[Evidence]:
    return [_as_context(item) for item in evidence]


def _qualify_retrieval_caption(row: MatrixRow, selected: list[Evidence]) -> MatrixRow:
    if len(selected) != 1 or not (caption := RETRIEVAL_RANGE_CAPTION.fullmatch(selected[0].quote)):
        return row
    # The excerpt gives the protocol and contains no scores or directional results.
    evidence = _contextualize_directional(row.evidence)
    summary = row.consensus_summary
    benchmark = caption["benchmark"]
    benchmark_name = re.compile(rf"(?<![\w-]){re.escape(benchmark)}(?![\w-])", re.I)
    asserted_outcome = any(
        benchmark_name.search(sentence) and RETRIEVAL_OUTCOME_DIRECTION.search(sentence)
        and not (NON_ASSERTIVE.search(sentence) or QUALIFIED_SCOPE.search(sentence) or SEPARATE_COMPARISON.search(sentence))
        for sentence in SUMMARY_SENTENCES.split(summary)
    )
    if not asserted_outcome:
        return row.model_copy(update={"evidence": evidence}) if evidence != row.evidence else row
    baselines = f" on the {caption['baselines']}" if caption["baselines"] else ""
    return row.model_copy(update={
        "status": "UNTESTED",
        "consensus_summary": (
            f"The cited caption describes the long-context retrieval accuracy evaluation on {benchmark} "
            f"from {caption['low'].upper()} to {caption['high'].upper()} tokens{baselines}. "
            "It leaves changes in accuracy and model-specific outcomes unresolved."
        ),
        "confounding_factor": "The selected caption gives the evaluation conditions without reporting retrieval scores.",
        "evidence": evidence,
    })


def _qualify_mixed_retrieval_fusion(
    row: MatrixRow, width: int, selected: list[Evidence], papers: dict[str, Paper],
) -> MatrixRow:
    sentences = SUMMARY_SENTENCES.split(row.consensus_summary)
    if len(sentences) != 2 or not PRECISION_CONFLICT.match(sentences[1]):
        return row
    observation, conclusion = sentences
    claim = RETRIEVAL_MULTIPLIER_FUSION.search(observation)
    if (
        not claim or claim["multiplier"] != str(width)
        or _bit_widths(BIT_WIDTH, conclusion) != {width}
        or QUALIFIED_SCOPE.search(observation) or NEGATED_WIDTH.search(observation)
        or SEPARATE_COMPARISON.search(observation) or SPEED_METRIC.search(observation)
    ):
        return row
    scopes = _cache_widths(observation[:claim.start()])
    if (
        len(scopes) != 1 or width in scopes or _bit_widths(BIT_WIDTH, observation) != scopes
        or AMBIGUOUS_WIDTH.search(row.consensus_summary)
    ):
        return row

    directions = [item for item in selected if item.stance in ("SUPPORTS", "REFUTES")]
    captions = [(item, caption) for item in directions if (caption := RETRIEVAL_RANGE_CAPTION.fullmatch(item.quote))]
    if len(directions) != 2 or len(captions) != 1 or any(item.stance != "REFUTES" for item in directions):
        return row
    caption_source, caption = captions[0]
    ratio = next(item for item in directions if item is not caption_source)
    caption_paper, ratio_paper = papers.get(caption_source.paper_id), papers.get(ratio.paper_id)
    if (
        not caption_paper or not ratio_paper or caption_source.paper_id == ratio.paper_id
        or caption["benchmark"].lower() != claim["benchmark"].lower()
        or not _quoted_multiplier_matches(ratio.quote, claim["model"], width)
    ):
        return row

    # The caption gives a protocol only. Separate verified setup evidence supplies
    # the paper's bit width without attaching that width to any baseline result.
    setup = caption_paper.setup_evidence.get("precision")
    if (
        not setup or not setup.verified or setup.paper_id != caption_source.paper_id
        or _cache_widths(setup.quote) != scopes or _bit_widths(BIT_WIDTH, setup.quote) != scopes
        or AMBIGUOUS_WIDTH.search(setup.quote)
    ):
        return row
    ratio_anchors = _verified_anchors(ratio_paper)
    if any(
        _mentions_requested_width(item.quote, width)
        for item in [*selected, *ratio_anchors, *_verified_anchors(caption_paper)]
    ) or any(
        _cache_widths(item.quote) or claim["benchmark"].lower() in item.quote.lower()
        for item in [ratio, *ratio_anchors]
    ):
        return row

    bit_width = next(iter(scopes))
    return row.model_copy(update={
        "consensus_summary": (
            f"{_reported_multiplier(ratio.quote, claim['model'], width)} "
            f"The table caption describes {caption['benchmark']} from {caption['low'].upper()} "
            f"to {caption['high'].upper()} tokens. That study's verified setup describes a {bit_width}-bit KV cache. "
            f"The cited excerpts leave the requested {width}-bit KV-cache accuracy unresolved."
        ),
        "confounding_factor": (
            "The selected table caption specifies the retrieval protocol. The multiplier excerpt leaves cache precision unspecified."
        ),
        "evidence": _contextualize_directional(row.evidence),
    })


def _qualify_mixed_context_conflict(
    hypothesis: str, row: MatrixRow, width: int, selected: list[Evidence], papers: dict[str, Paper],
) -> MatrixRow:
    summary = row.consensus_summary
    claim = MIXED_CONTEXT_CONFLICT.search(summary)
    if (
        width != 4 or EXPLICIT_FOUR_BIT_FORMAT.search(hypothesis) or not claim
        or len(SUMMARY_SENTENCES.split(summary)) != 1
        or _bit_widths(BIT_WIDTH, summary) != {width} or AMBIGUOUS_WIDTH.search(summary)
        or not ACCURACY_OR_PERFORMANCE.search(summary) or SPEED_METRIC.search(summary)
        or QUALIFIED_SCOPE.search(summary) or NEGATED_WIDTH.search(summary) or SEPARATE_COMPARISON.search(summary)
    ):
        return row

    # One excerpt supplies the named model and multiplier. The other study supplies
    # the context length and fractional width in separate excerpts.
    refutes = [item for item in selected if item.stance == "REFUTES"]
    supports = [item for item in selected if item.stance == "SUPPORTS"]
    if len(refutes) != 1 or len(supports) != 2:
        return row
    ratio = refutes[0]
    target = _normalized_model(claim["model"])
    if not _quoted_multiplier_matches(ratio.quote, claim["model"], width):
        return row
    tables = [(item, table) for item in supports for table in RULER_TABLE_MODEL.finditer(item.quote)]
    if len(tables) != 1:
        return row
    table_source, table = tables[0]
    precision = next(item for item in supports if item is not table_source)
    fractional_widths = FRACTIONAL_BITS_PER_VALUE.findall(precision.quote)
    other_model = _normalized_model(table["model"])
    if (
        table_source.paper_id == ratio.paper_id or precision.paper_id != table_source.paper_id
        or not table_source.locator or not precision.locator or table_source.locator == precision.locator
        or other_model == target or other_model.startswith((f"{target}-", f"{target}."))
        or target.startswith((f"{other_model}-", f"{other_model}."))
        or len(fractional_widths) != 1 or float(fractional_widths[0]) == width
    ):
        return row

    ratio_paper, context_paper = papers.get(ratio.paper_id), papers.get(table_source.paper_id)
    if not ratio_paper or not context_paper:
        return row
    ratio_anchors = _verified_anchors(ratio_paper)
    if any(
        width in _bit_widths(BIT_WIDTH, item.quote) or FP4_CACHE_STORAGE.search(item.quote)
        for item in [*selected, *ratio_anchors, *_verified_anchors(context_paper)]
    ) or any(
        CONTEXT_LENGTH_MENTION.search(item.quote)
        and any(_normalized_model(model) == target for model in MODEL_NAME.findall(item.quote))
        for item in [*selected, *ratio_anchors]
    ):
        return row

    return row.model_copy(update={
        "consensus_summary": (
            f"{_reported_multiplier(ratio.quote, claim['model'], width)} "
            f"Another cited excerpt reports RULER at {_label(table)} for {table['model']}. "
            f"Another excerpt from that study mentions {fractional_widths[0]} bits per value. "
            f"The cited excerpts leave the requested {width}-bit KV-cache result for {claim['model']} "
            "at higher context lengths unresolved."
        ),
        "confounding_factor": (
            "The cited context length belongs to a different model. "
            "The multiplier excerpt leaves cache precision unspecified."
        ),
        "evidence": _contextualize_directional(row.evidence),
    })


def _linked_precision_outcomes(row: MatrixRow, width: int, observed: int, paper: Paper) -> dict[int, str]:
    anchors = _verified_anchors(paper)
    if any(_mentions_requested_width(item.quote, width) for item in anchors):
        return {}

    fragments = [
        (item, intro[1]) for item in row.evidence
        if item.verified and _cache_widths(item.quote) == {observed}
        and (intro := COMPARATIVE_RESULT_INTRO.search(item.quote))
    ]
    linked = {}
    for index, item in enumerate(row.evidence):
        if not item.verified or item.stance not in ("SUPPORTS", "REFUTES") or not (item.locator and item.url):
            continue
        location = (item.locator, item.url)
        for scope, intro in fragments:
            if (scope.locator, scope.url) == location:
                quote = f"{intro} {item.quote}"
                if any((anchor.locator, anchor.url) == location and anchor.quote.startswith(quote) for anchor in anchors):
                    linked[index] = quote
                    break
    return linked


def _qualify_linked_precision(row: MatrixRow, width: int, observed: int, paper: Paper) -> MatrixRow:
    summary = row.consensus_summary
    sentences = SUMMARY_SENTENCES.split(summary)
    scoped = observed in _bit_widths(BIT_WIDTH, summary) and any(
        width in _bit_widths(NEGATED_WIDTH, sentence)
        or (QUALIFIED_SCOPE.search(sentence) and width in _bit_widths(BIT_WIDTH, sentence))
        for sentence in sentences
    )
    misattributed = any(
        _cache_widths(sentence) == _bit_widths(BIT_WIDTH, sentence) == {width}
        and CLAIMED_CACHE_OUTCOME.search(sentence) and not NON_ASSERTIVE.search(sentence)
        and not (AMBIGUOUS_WIDTH.search(sentence) or SEPARATE_COMPARISON.search(sentence))
        for sentence in sentences
    )
    # Exact source linkage suffices to scope the stance when the prose makes no
    # requested-width assertion. Otherwise keep the existing prose guards.
    if _mentions_requested_width(summary, width) and not (scoped or misattributed):
        return row
    links = _linked_precision_outcomes(row, width, observed, paper)
    if not links:
        return row
    update = {"evidence": [_as_context(item) if index in links else item for index, item in enumerate(row.evidence)]}
    if misattributed:
        complete = list(dict.fromkeys(quote for quote in links.values() if quote.rstrip().endswith(".")))
        if not complete:
            return row
        update.update({
            "dimension": f"Cited {observed}-bit KV-cache evaluation",
            "consensus_summary": (
                f"The cited excerpts specify a {observed}-bit KV cache. {' '.join(complete)} "
                f"The cited excerpts leave the result for the requested {width}-bit KV cache unresolved."
            ),
            "confounding_factor": f"The cited measurement used a {observed}-bit KV cache.",
        })
    return row.model_copy(update=update)


def _reported_split_cache(item: Evidence, width: int) -> bool:
    split = MLA_SPLIT_PRECISION_OUTCOME.fullmatch(item.quote)
    if not split:
        return False
    content = _bit_widths(BIT_WIDTH, split["content"])
    rope = _bit_widths(BIT_WIDTH, split["rope"])
    measured = content | rope
    return (len(measured) == 2 and width in measured and not _bit_widths(BIT_WIDTH, split["outcome"])
            and not PERFORMANCE_CONTRAST.search(split["outcome"]))


def _other_width_retrieval(item: Evidence, width: int, row: MatrixRow, paper: Paper | None) -> bool:
    result = INT_RETRIEVAL_COMPARISON.fullmatch(item.quote)
    if not result or not paper or item.page is None:
        return False
    observed = int(result["bits"])
    if observed == width or _bit_widths(BIT_WIDTH, item.quote) != {observed}:
        return False

    def same_page(anchor: Evidence) -> bool:
        return anchor.verified and (anchor.paper_id, anchor.page, anchor.locator, anchor.url) == (
            item.paper_id, item.page, item.locator, item.url,
        )

    caption = next((match for anchor in row.evidence if same_page(anchor)
                    and (match := RETRIEVAL_RANGE_CAPTION.fullmatch(anchor.quote))), None)
    precision = paper.setup_evidence.get("precision")
    workload = paper.setup_evidence.get("dataset_or_workload")
    if not caption or not precision or not workload:
        return False
    if any(not anchor.verified or anchor.paper_id != item.paper_id or NON_ASSERTIVE.search(anchor.quote)
           or AMBIGUOUS_WIDTH.search(anchor.quote) for anchor in (precision, workload)):
        return False
    if _cache_widths(precision.quote) != {observed} or _bit_widths(BIT_WIDTH, workload.quote) != {observed}:
        return False
    names = (caption["benchmark"], result["method"], result["baseline"])
    if any(not re.search(rf"(?<!\w){re.escape(name)}(?!\w)", workload.quote, re.I) for name in names):
        return False

    # The comparator carries a width in its name. Bind the other method to that
    # width separately, and leave any same-page requested-width evidence alone.
    anchors = _verified_anchors(paper)
    if any(same_page(anchor) and _mentions_requested_width(anchor.quote, width) for anchor in [*anchors, *row.evidence]):
        return False
    method_width = re.compile(
        rf"(?<!\w){re.escape(result['method'])}\s+preserves attention fidelity at {WIDTH_MENTION}\s+precision\b",
        re.I,
    )
    return any(not NON_ASSERTIVE.search(anchor.quote) and (match := method_width.search(anchor.quote))
               and _bit_widths(BIT_WIDTH, match[0]) == {observed} for anchor in anchors)


def _qualify_requested_width_citations(hypothesis: str, row: MatrixRow, width: int, papers: dict[str, Paper]) -> MatrixRow:
    if (row.status != "UNTESTED" or WEIGHT_MENTION.search(hypothesis)
        or _cache_widths(row.dimension) != {width} or _bit_widths(BIT_WIDTH, row.dimension) != {width}):
        return row

    evidence = []
    for item in row.evidence:
        if (item.verified and item.stance in ("SUPPORTS", "REFUTES") and item.page is not None and item.locator and item.url
            and not AMBIGUOUS_WIDTH.search(item.quote) and (
                RETRIEVAL_RANGE_CAPTION.fullmatch(item.quote) or _reported_split_cache(item, width)
                or _other_width_retrieval(item, width, row, papers.get(item.paper_id))
            )):
            item = _as_context(item)
        evidence.append(item)
    return row.model_copy(update={"evidence": evidence}) if evidence != row.evidence else row


def _qualify_cross_width_prose(row: MatrixRow, requested: int, observed: int, paper: Paper) -> MatrixRow:
    if (row.status != "CONFOUNDED" or _cache_widths(row.dimension) != {observed}
        or _bit_widths(BIT_WIDTH, row.dimension) != {observed}
        or AMBIGUOUS_WIDTH.search(row.dimension) or WEIGHT_MENTION.search(row.dimension)):
        return row

    sentences = SUMMARY_SENTENCES.split(row.consensus_summary.strip())
    if len(sentences) != 3 or _bit_widths(BIT_WIDTH, sentences[0]) != {observed}:
        return row
    conflict = PRECISION_CONFLICT.match(sentences[1])
    claim = (CONTRADICTED_CLAIM.match(sentences[1], conflict.end())
             if conflict and conflict[0].lower().endswith(" directly contradicts") else None)
    if (not claim or _bit_widths(BIT_WIDTH, claim["claim"]) != {requested} or WEIGHT_MENTION.search(claim["claim"])
        or not UNIVERSAL_CONCLUSION.search(sentences[2]) or requested in _bit_widths(BIT_WIDTH, sentences[2])):
        return row

    evidence = row.evidence
    if (len(evidence) != 2 or len({(item.locator, item.url) for item in evidence}) != 2
        or any(not item.verified or item.paper_id != paper.paper_id or not item.locator or not item.url
               or _bit_widths(BIT_WIDTH, item.quote) != {observed} or not item.quote.rstrip().endswith(".")
               for item in evidence)):
        return row

    precision = paper.setup_evidence.get("precision")
    if (not precision or not precision.verified or precision.paper_id != paper.paper_id
        or _cache_widths(precision.quote) != {observed} or _bit_widths(BIT_WIDTH, precision.quote) != {observed}
        or AMBIGUOUS_WIDTH.search(precision.quote) or WEIGHT_MENTION.search(precision.quote)
        or NON_ASSERTIVE.search(precision.quote)):
        return row

    anchors = _verified_anchors(paper)
    identities = {(item.quote, item.locator, item.url) for item in anchors}
    if (any((item.quote, item.locator, item.url) not in identities for item in evidence)
        or any(_mentions_requested_width(item.quote, requested) for item in anchors)):
        return row

    observations = " ".join(f'“{item.quote.strip()}”' for item in evidence)
    return row.model_copy(update={"consensus_summary": (
        f"The cited study reports these findings for a {observed}-bit KV cache. {observations} "
        f"The cited excerpts leave the requested {requested}-bit KV-cache result unresolved."
    )})


def qualify_cache_precision(hypothesis: str, row: MatrixRow, papers: dict[str, Paper] | None = None) -> MatrixRow:
    """Scope precision claims and directional citations to the verified experiments."""
    if row.status not in ("CONFOUNDED", "UNTESTED"):
        return row
    requested = _cache_widths(hypothesis)
    if len(requested) != 1 or requested != _bit_widths(BIT_WIDTH, hypothesis) or AMBIGUOUS_WIDTH.search(hypothesis):
        return row
    width = next(iter(requested))
    evidence = [item for item in row.evidence if item.verified]
    caption_scope = _qualify_retrieval_caption(row, evidence)
    if caption_scope is not row:
        return caption_scope
    paper_ids = {item.paper_id for item in evidence}
    if len(paper_ids) == 2 and papers:
        qualified = _qualify_mixed_context_conflict(hypothesis, row, width, evidence, papers)
        if qualified is row and width == 4 and not EXPLICIT_FOUR_BIT_FORMAT.search(hypothesis):
            qualified = _qualify_mixed_retrieval_fusion(row, width, evidence, papers)
        if qualified is row:
            return _qualify_requested_width_citations(hypothesis, row, width, papers)
        return qualified
    if len(paper_ids) != 1:
        return row
    source_widths = set().union(*(_bit_widths(BIT_WIDTH, item.quote) for item in evidence))
    if width in source_widths:
        return row

    paper = papers.get(evidence[0].paper_id) if papers is not None else None
    if not source_widths:
        fractional = _qualify_fractional_precision(row, width, evidence, paper)
        if fractional is not row:
            return fractional
    if any(AMBIGUOUS_WIDTH.search(item.quote) for item in evidence):
        return row
    if not source_widths and not any(COMPRESSION_SCOPE.search(item.quote) for item in evidence):
        return _qualify_reported_multiplier(hypothesis, row, width, evidence, paper)
    directional = [item for item in evidence if item.stance in ("SUPPORTS", "REFUTES")]
    if not directional:
        return row
    cache_widths = set().union(*(_cache_widths(item.quote) for item in evidence))
    sentences = SUMMARY_SENTENCES.split(row.consensus_summary)
    heading = row.dimension
    observed = None
    if len(cache_widths) == 1 and cache_widths == source_widths:
        observed = next(iter(cache_widths))
        # Co-locate the explicit precision with the directional excerpts. A condition
        # cited from a separate experiment does not scope these observations.
        locations = {
            (item.locator, item.url) for item in evidence if item.locator and _cache_widths(item.quote) == cache_widths
        }
        if any((item.locator, item.url) not in locations for item in directional):
            return row
        if width in _bit_widths(BIT_WIDTH, heading):
            heading = f"Cited {observed}-bit KV-cache evaluation"
        factor = f"The cited excerpts specify a {observed}-bit KV cache."
    elif not source_widths and (
        (
            str(width) in REPORTED_COMPRESSION.findall(row.consensus_summary)
            or (COMPRESSION_RATIO.search(row.consensus_summary)
                and str(width) in AT_COMPRESSION_RATIO.findall(row.consensus_summary))
        )
        and any(str(width) in AT_COMPRESSION_RATIO.findall(item.quote) for item in evidence)
        and any(COMPRESSION_SCOPE.search(item.quote) for item in evidence)
    ):
        heading = f"Cited comparison at {width}× compression"
        factor = "The cited excerpts give a compression ratio. Cache bit width remains unspecified there."
    elif paper and not cache_widths and len(source_widths) == 1 and not WEIGHT_MENTION.search(hypothesis):
        return _qualify_cross_width_prose(row, width, next(iter(source_widths)), paper)
    else:
        return row

    observations = _precision_observations(sentences)
    if observations is None:
        if observed is not None and paper:
            return _qualify_linked_precision(row, width, observed, paper)
        return row
    scoped = []
    for sentence in observations:
        widths = _bit_widths(BIT_WIDTH, sentence)
        if width not in widths or (
            observed in widths and width not in _bit_widths(BIT_WIDTH, NEGATED_WIDTH.sub("", sentence))
        ):
            scoped.append(sentence)
    gap = f"The cited excerpts leave the result for the requested {width}-bit KV cache unresolved."
    return row.model_copy(update={
        "dimension": heading,
        "consensus_summary": " ".join([*(scoped or [factor]), gap]),
        "confounding_factor": factor,
        "evidence": [
            item.model_copy(update={"stance": "CONTEXT"})
            if item.verified and item.stance in ("SUPPORTS", "REFUTES") else item
            for item in row.evidence
        ],
    })


def note_cache_precision(row: MatrixRow) -> MatrixRow:
    if MENTIONS_BITS.search(row.consensus_summary):
        return row
    bits = {value for item in row.evidence if item.verified for value in CACHE_BITS.findall(item.quote)}
    if len(bits) != 1:
        return row
    precision = next(iter(bits))
    return row.model_copy(update={
        "consensus_summary": f"{row.consensus_summary} A cited excerpt specifies a {precision}-bit KV cache.",
    })
