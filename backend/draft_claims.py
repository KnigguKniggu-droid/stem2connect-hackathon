"""Mark source spans for draft review without rewriting the author's claims."""

import re

from .schemas import DraftClaim


_BOUNDARY = re.compile(
    r"(?P<break>\r?\n[ \t]*\r?\n|(?m:^[ \t]*(?:[-*•]|\d{1,3}[.)])[ \t]+))"
    r"|(?P<sentence>[.!?]+[”’\"')\]}]*(?=\s|$)|[。！？]+[」』】”’]*)"
)
_ABBREVIATION = re.compile(
    r"\b(?:e\.g|i\.e|et\s+al|figs?|eqs?|refs?|secs?|dr|mr|ms|no|vol|approx|cf|vs)\.$",
    re.IGNORECASE,
)
_LINKED_CLAUSE = re.compile(r"\b(?:while|whereas|although|though)\b|[;；]\s*\S", re.IGNORECASE)
_CONJUNCTION = re.compile(r"\b(?:and|but|also)\b", re.IGNORECASE)
_COMPARISON = re.compile(
    r"(?:\b(?:below|above|under|over|less than|more than|at least|at most|exactly)|[<>≤≥])"
    r"\s*[+-]?(?:\d+(?:\.\d+)?|\.\d+)",
    re.IGNORECASE,
)
_DEPENDENT_SCOPE = re.compile(
    r"^\s*(?:it|they|this|these|those|(?:under|at|in|with|for)\s+(?:the same|this|that|these|those)"
    r"|(?:increasing|decreasing|raising|lowering)\s+(?:the|this|that)\s+(?:setting|threshold|parameter))\b",
    re.IGNORECASE,
)


def _issue(text: str) -> str | None:
    if len(text) < 8 or not re.search(r"\w", text):
        return "Add a complete research statement."
    if _LINKED_CLAUSE.search(text) or (_CONJUNCTION.search(text) and len(_COMPARISON.findall(text)) > 1):
        return "Review the linked clauses. Give each claim its own statement and repeat any shared conditions."
    if _DEPENDENT_SCOPE.match(text):
        return "Name the study, method, or condition this statement refers to."
    return None


def draft_claims(draft: str) -> list[DraftClaim]:
    """Return half-open code-point offsets into the exact submitted string."""
    spans = []
    start = 0
    for boundary in _BOUNDARY.finditer(draft):
        if boundary["sentence"]:
            end = boundary.end()
            if _ABBREVIATION.search(draft[start:end]):
                continue
        else:
            end = boundary.start()
        spans.append((start, end))
        start = boundary.end()
    spans.append((start, len(draft)))

    result = []
    for start, end in spans:
        source = draft[start:end]
        text = source.strip()
        if not text:
            continue
        start += len(source) - len(source.lstrip())
        result.append(DraftClaim(
            id=f"claim-{len(result) + 1}", start=start, end=start + len(text), text=text, issue=_issue(text),
        ))
    return result
