"""Keep explicit result-transfer claims tied to the named method."""
import re

from .schemas import Evidence, MatrixRow, Paper


REQUESTED_TRANSFER = re.compile(
    r"(?i:\b(?:same|similar|equivalent|comparable)\s+(?:reported\s+)?"
    r"(?:results?|findings?|outcomes?|effects?)\s+(?:for|with|under|on|when using)\s+(?:the\s+)?)"
    r"(?P<method>[A-Z][A-Z0-9]{2,}(?:[-_][A-Za-z0-9]+)*)"
    r"(?i:\s+(?:method|algorithm|framework|approach)\b)"
)
CLAUSE_BREAK = re.compile(r"(?<=[.!?;])\s+(?=[A-Z])|,\s+(?i:whereas|while|but)\s+")
RESULT = re.compile(
    r"\b(?:reports?|reported|show(?:s|ed|n)?|yield(?:s|ed)?|"
    r"achiev(?:es?|ed)|obtain(?:s|ed)?|produc(?:es?|ed)|observ(?:es?|ed)|"
    r"measur(?:es?|ed)|gives?|gave|found|record(?:s|ed)?|"
    r"(?:results?|outcomes?|effects?)\s+(?:were|are|remained))\b",
    re.I,
)
SPECULATION = re.compile(r"\b(?:could|might|may|would|expected|hypothetical|future work)\b", re.I)
OTHER_METHOD_SUBJECT = re.compile(
    r"^(?:(?i:the)\s+)?(?:[A-Z][A-Z0-9]{2,}\s+"
    r"|[A-Z][A-Za-z0-9_.-]{2,}\s+(?i:method|algorithm|framework|approach|baseline)\b)"
)
REPORTING_CLAUSE = re.compile(r"^(?:reports?|reported|shows?|showed|found|observed)\s+(?:that\s+)?", re.I)
DIRECTION = {"SUPPORTS", "REFUTES"}
TRANSFER_OPEN_METHOD = "named method transfer remains open"
TRANSFER_CONTEXT = "This excerpt provides context for the requested method."


def requested_method_transfer(hypothesis: str) -> str:
    match = REQUESTED_TRANSFER.search(hypothesis)
    return match["method"] if match else ""


def reports_for_method(quote: str, method: str) -> bool:
    name = re.escape(method)
    owner = re.compile(
        rf"^(?:(?P<scope>for|using|with|under)\s+)?(?:the\s+)?{name}(?![\w.-])"
        r"(?:\s+(?:method|algorithm|framework|approach))?",
        re.I,
    )
    for clause in CLAUSE_BREAK.split(quote):
        clause = clause.strip()
        if not (prefix := owner.match(clause)):
            continue
        remainder = clause[prefix.end():].strip()
        if SPECULATION.search(remainder):
            continue
        if not prefix["scope"]:
            predicate = remainder.removeprefix("’s").removeprefix("'s").lstrip()
            if RESULT.match(predicate) and not OTHER_METHOD_SUBJECT.match(REPORTING_CLAUSE.sub("", predicate)):
                return True
        if prefix["scope"] and remainder.startswith(","):
            scoped_result = remainder[1:].strip()
            if not OTHER_METHOD_SUBJECT.match(scoped_result) and RESULT.search(scoped_result):
                return True
    return False


def method_transfer_context(item: Evidence, method: str) -> Evidence:
    if item.stance in DIRECTION and not (item.verified and reports_for_method(item.quote, method)):
        return item.model_copy(update={"stance": "CONTEXT"})
    return item


def has_method_result(evidence: list[Evidence], method: str) -> bool:
    return any(item.stance in DIRECTION and item.verified and reports_for_method(item.quote, method)
               for item in evidence)


def has_transfer_result(papers: list[Paper], method: str) -> bool:
    return any(has_method_result(paper.evidence, method) for paper in papers)


def reopen_method_row(row: MatrixRow, method: str) -> MatrixRow:
    return row.model_copy(update={
        "dimension": f"Reported results for {method}",
        "status": "UNTESTED",
        "consensus_summary": f"The cited excerpts leave the proposed result for {method} open.",
        "confounding_factor": "",
        "evidence": [method_transfer_context(item, method) for item in row.evidence],
    })


def qualify_method_row(row: MatrixRow, method: str) -> MatrixRow:
    if not has_method_result(row.evidence, method):
        return reopen_method_row(row, method)
    evidence = [method_transfer_context(item, method) for item in row.evidence]
    return row if evidence == row.evidence else row.model_copy(update={"evidence": evidence})
