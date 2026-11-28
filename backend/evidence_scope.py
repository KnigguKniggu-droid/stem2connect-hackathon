"""Bound comparison prose to the verified papers cited by a matrix row."""

import re
import unicodedata

from .schemas import MatrixRow, Paper


_SENTENCES = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9“\"])")
_OTHER_PAPERS_REPORT = (
    r"(?:(?:other|separate|different|independent)\s+(?:papers|studies)"
    r"|(?:another|the other|a different)\s+(?:paper|study))\s+"
    r"(?:reports?|reported|shows?|showed|finds?|found|observes?|observed|concludes?|concluded)\b"
)
_INLINE_CONTRAST = re.compile(
    r",\s+(?:while|whereas|but)\s+" + _OTHER_PAPERS_REPORT + r"(?!\s+(?:the same|similar)\b)",
    re.I,
)
_SEPARATE_CONTRAST = re.compile(
    r"^(?:(?:in contrast|by contrast|however|conversely),\s+" + _OTHER_PAPERS_REPORT
    + r"|" + _OTHER_PAPERS_REPORT + r"\s+(?:the opposite|opposing|conflicting|contradictory)\b)",
    re.I,
)
_CROSS_PAPER_CONFLICT = re.compile(
    r"^(?:the(?: cited)?|these|those|two|multiple|several)\s+(?:papers|studies)\s+"
    r"(?:disagree|conflict|contradict (?:each other|one another)"
    r"|(?:report|show|find|found)\s+(?:opposing|conflicting|contradictory)\s+(?:results|findings|conclusions))\b",
    re.I,
)
_DEPENDENT_CONCLUSION = re.compile(
    r"^(?:this|that|the apparent)\s+(?:contradiction|conflict|disagreement|contrast|comparison)\b",
    re.I,
)
_DIVERGENT_OUTCOME_TAIL = re.compile(
    r",\s+leading to (?:divergent|conflicting|opposing) (?:accuracy|performance) outcomes[.!]?\s*$", re.I,
)
_SINGLE_STUDY_SCOPE = "The cited excerpts come from one study. A cross-paper comparison remains open."
_QUOTED_TITLE = r'''(?:"[^"\r\n]{2,100}"|'[^'\r\n]{2,100}'|“[^”\r\n]{2,100}”|‘[^’\r\n]{2,100}’)'''
_JOINT_ATTRIBUTION = re.compile(
    rf"^papers?\s+(?P<first>{_QUOTED_TITLE})\s+and\s+(?:paper\s+)?(?P<second>{_QUOTED_TITLE})\s+"
    r"(?:report|reported|show|showed|find|found|observe|observed)\b",
    re.I,
)
_REPORT_VERB = r"(?:reports?|reported|shows?|showed|finds?|found|observes?|observed)\b"
_NAMED_CONTRAST = re.compile(
    rf"^while\s+(?P<first>{_QUOTED_TITLE})\s+{_REPORT_VERB}[^.!?]*?,\s+"
    rf"(?P<second>{_QUOTED_TITLE})\s+{_REPORT_VERB}",
    re.I,
)
_CONTRAST_CONCLUSION = re.compile(r"^(?:this|that)\s+inconsistency\b", re.I)
_CONTRAST_FACTOR = re.compile(r"^different model architectures exhibit divergent performance\b", re.I)
_JOINT_SUBJECT = re.compile(r"\b(?:these same|both) (?:models|workloads|studies|papers|benchmarks)\b", re.I)
_JOINT_SCOPE_TAIL = re.compile(
    r",\s+and (?:the )?(?:metrics|methods|settings|models(?: and benchmarks)?|benchmarks)"
    r"\s+differ\b[^.!?]*\.?$", re.I,
)
_JOINT_FACTOR = re.compile(
    r"\bbetween (?:the two|both) (?:papers|studies)\b"
    r"|\bdifferent model architectures\b[^.!?]*\bdifferent evaluation benchmarks\b",
    re.I,
)
_CAPTION_LABEL = re.compile(r"^(?:table|fig(?:ure)?\.?)\s+[a-z]?\d+[a-z]?(?:\([a-z]\))?\s*[:.]\s+", re.I)
_CAPTION_CITATION = re.compile(r"\[\s*\d[\d,\s–-]*\]")
_DESIGN_COUNT = re.compile(
    r"\b(?:from|for|across|over|on|with|under|at)\s+"
    r"(?:\d[\d,.]*[km]?\s*(?:to|[–-])\s*)?\d[\d,.]*[km]?\s+"
    r"(?:tokens?|characters?|epochs?|trials?|runs?|seeds?|samples?|models?|datasets?)\b",
    re.I,
)
_DESIGN_SCOPE = re.compile(r"\b(?:on|for|by|across|over|under|versus|vs|as a function of)\b", re.I)
_OUTCOME_DIRECTION = re.compile(
    r"\b(?:preserv(?:e[sd]?|ing)|retain(?:s|ed)?|maintain(?:s|ed)?|improv(?:e[sd]?|ement)|"
    r"degrad(?:e[sd]?|ation)|declin(?:e[sd]?|ing)|drop(?:s|ped)?|increas(?:e[sd]?|ing)|"
    r"decreas(?:e[sd]?|ing)|reduc(?:e[sd]?|tion)|outperform(?:s|ed)?|collaps(?:e[sd]?|ing)|"
    r"exceed(?:s|ed)?|converg(?:e[sd]?|ing)|achiev(?:e[sd]?|ing)|fell|rose|"
    r"higher|lower|better|worse|faster|slower|stable|unchanged)\b",
    re.I,
)
_OUTCOME_METRIC = re.compile(
    r"\b(?:accuracy|performance|errors?|loss(?:es)?|perplexity|throughput|latency|scores?|precision|recall|"
    r"retrieval|yield|strength|conductivity|runoff|temperature|efficiency|rates?)\b",
    re.I,
)
_CLAUSE_BOUNDARY = re.compile(r";\s*|,\s+(?:but|while|whereas)\s+", re.I)
_SCOPE_DISCUSSION = re.compile(
    r"\b(?:whether|could|may|might|would|hypothetical)\b|"
    r"\b(?:claim|hypothesis)\s+(?:claims?|predicts?|proposes?|expects?|is that)\b|"
    r"\bno\s+(?:direct\s+)?(?:evidence|results?|measurements?|outcomes?)\b|"
    r"\b(?:do(?:es)?|did|can)\s+not\s+(?:show|establish|report|demonstrate|verify|measure|test|support|refute)\b",
    re.I,
)
_CLAIM_DECISION = re.compile(
    r"\b(?:this|that|the (?:caption|table|figure))\s+(?:directly\s+)?(?:supports|refutes|contradicts)\s+"
    r"(?:the|this)\s+(?:claim|hypothesis)\b",
    re.I,
)
_CONFIRMED_CONSENSUS = re.compile(
    r"^(?:multiple|several|both|these|the(?: cited)?)\s+(?:papers|studies)\s+"
    r"(?:all\s+)?(?:confirm(?:ed)?|corroborate[sd]?|agree(?:d)?)\s+that\b",
    re.I,
)


def _design_only_caption(quote: str) -> bool:
    quote = quote.strip()
    caption = _CAPTION_LABEL.match(quote)
    if caption is None:
        return False
    body = _CAPTION_CITATION.sub("", quote[caption.end():]).rstrip(".").strip()
    # A design heading may identify samples, ranges, or benchmark conditions.
    # Extra sentences, numeric values, and outcome language require human review.
    return bool(_DESIGN_SCOPE.search(body) and not _OUTCOME_DIRECTION.search(body)
                and not re.search(r"[\d.!?=<>%±→]", _DESIGN_COUNT.sub("", body)))


def _asserts_caption_outcome(text: str) -> bool:
    return any(
        not _SCOPE_DISCUSSION.search(clause)
        and (_CLAIM_DECISION.search(clause) or (_OUTCOME_DIRECTION.search(clause) and _OUTCOME_METRIC.search(clause)))
        for sentence in _SENTENCES.split(text.strip())
        for clause in _CLAUSE_BOUNDARY.split(sentence)
    )


def qualify_caption_outcome(row: MatrixRow) -> MatrixRow:
    """Keep design labels from serving as observed results in a comparison."""
    if not row.evidence or not all(item.verified and _design_only_caption(item.quote) for item in row.evidence):
        return row
    evidence = [
        item.model_copy(update={"stance": "CONTEXT"}) if item.stance in ("SUPPORTS", "REFUTES") else item
        for item in row.evidence
    ]
    if (
        row.status in ("CONSENSUS", "CONTRADICTION")
        or _asserts_caption_outcome(row.consensus_summary)
        or _asserts_caption_outcome(row.confounding_factor)
    ):
        intro = "The cited caption describes" if len(evidence) == 1 else "The cited captions describe"
        return row.model_copy(update={
            "dimension": "Cited evaluation design",
            "status": "UNTESTED",
            "consensus_summary": f"{intro} the evaluation design. The selected excerpts leave the measured outcome unresolved.",
            "confounding_factor": "",
            "evidence": evidence,
        })
    return row if evidence == row.evidence else row.model_copy(update={"evidence": evidence})


def qualify_context_only_consensus(row: MatrixRow) -> MatrixRow:
    """Retain contextual evidence without treating it as confirmation."""
    if (
        row.status != "CONSENSUS" or not row.evidence
        or not all(item.verified and item.stance == "CONTEXT" for item in row.evidence)
        or not _CONFIRMED_CONSENSUS.match(row.consensus_summary.strip())
    ):
        return row
    return row.model_copy(update={
        "status": "UNTESTED",
        "consensus_summary": "The selected excerpts provide context. The proposed result remains untested in these excerpts.",
    })


def qualify_single_paper_conflict(row: MatrixRow) -> MatrixRow:
    """Remove unsupported cross-paper prose and retain the row's exact citations."""
    if len({item.paper_id for item in row.evidence if item.verified}) != 1:
        return row

    retained = []
    previous_comparison_removed = False
    changed = False
    for sentence in _SENTENCES.split(row.consensus_summary.strip()):
        if (
            _SEPARATE_CONTRAST.match(sentence)
            or _CROSS_PAPER_CONFLICT.match(sentence)
            or (previous_comparison_removed and _DEPENDENT_CONCLUSION.match(sentence))
        ):
            previous_comparison_removed = True
            changed = True
            continue

        contrast = _INLINE_CONTRAST.search(sentence)
        previous_comparison_removed = contrast is not None
        if contrast:
            # Keep the first paper's observation and any conditions before the contrast.
            retained.append(sentence[:contrast.start()].rstrip() + ".")
            changed = True
        else:
            retained.append(sentence)

    if not changed:
        return row
    return row.model_copy(update={
        "consensus_summary": " ".join([*retained, _SINGLE_STUDY_SCOPE]),
        "confounding_factor": _DIVERGENT_OUTCOME_TAIL.sub(".", row.confounding_factor),
    })


def _title_key(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _contrast_title_matches(label: str, papers: list[Paper]) -> dict[str, str]:
    """Resolve an abbreviated title only when a quoted contrast names it."""
    key = _title_key(label)
    if len(key.split()) >= 3:
        return {paper.paper_id: label for paper in papers if _title_key(paper.title).startswith(key + " ")}
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9]{3,31}", label) and sum(char.isupper() for char in label) >= 2:
        token = re.compile(r"\b" + re.escape(key) + r"\b")
        return {paper.paper_id: label for paper in papers if token.search(_title_key(paper.title))}
    return {}


def qualify_joint_paper_attribution(row: MatrixRow, papers: list[Paper]) -> MatrixRow:
    """Qualify a joint claim or named contrast drawing citations from one of two papers."""
    verified = {item.paper_id for item in row.evidence if item.verified}
    if len(verified) != 1:
        return row
    cited_id = next(iter(verified))
    sentences = _SENTENCES.split(row.consensus_summary.strip())
    if not any(_JOINT_ATTRIBUTION.match(sentence) or _NAMED_CONTRAST.match(sentence) for sentence in sentences):
        return row

    aliases: dict[str, dict[str, str]] = {}
    for paper in papers:
        title = paper.title.strip()
        for label in {title, title.partition(":")[0].strip()} - {""}:
            aliases.setdefault(_title_key(label), {})[paper.paper_id] = label

    retained = []
    gaps = []
    previous_attribution_removed = False
    named_contrast_removed = False
    for sentence in sentences:
        contrast = _NAMED_CONTRAST.match(sentence)
        match = contrast or _JOINT_ATTRIBUTION.match(sentence)
        if match:
            first, second = (value[1:-1].strip() for value in match.group("first", "second"))
            first_papers, second_papers = (aliases.get(_title_key(label), {}) for label in (first, second))
            if contrast:
                first_papers = first_papers or _contrast_title_matches(first, papers)
                second_papers = second_papers or _contrast_title_matches(second, papers)
            if len(first_papers) == len(second_papers) == 1:
                first_id, first_label = next(iter(first_papers.items()))
                second_id, second_label = next(iter(second_papers.items()))
                if first_id != second_id and cited_id in (first_id, second_id):
                    cited, missing = (first_label, second_label) if cited_id == first_id else (second_label, first_label)
                    claim_type = "An outcome comparison" if contrast else "A joint claim"
                    gap = f"The row cites {cited}. {claim_type} also needs a verified excerpt from {missing}."
                    if gap not in gaps:
                        gaps.append(gap)
                    previous_attribution_removed = True
                    named_contrast_removed = named_contrast_removed or contrast is not None
                    continue

        if previous_attribution_removed:
            if (
                _DEPENDENT_CONCLUSION.match(sentence) or _JOINT_SUBJECT.search(sentence)
                or (named_contrast_removed and _CONTRAST_CONCLUSION.match(sentence))
            ):
                continue
            sentence = _JOINT_SCOPE_TAIL.sub(".", sentence)
        previous_attribution_removed = False
        retained.append(sentence)

    if not gaps:
        return row
    factor = row.confounding_factor
    if _JOINT_FACTOR.search(factor) or (named_contrast_removed and _CONTRAST_FACTOR.match(factor.strip())):
        factor = ""
    return row.model_copy(update={
        "consensus_summary": " ".join([*retained, *gaps]),
        "confounding_factor": _JOINT_SCOPE_TAIL.sub(".", factor),
        "evidence": [
            item.model_copy(update={"stance": "CONTEXT"})
            if item.verified and item.stance in ("SUPPORTS", "REFUTES") else item
            for item in row.evidence
        ],
    })
