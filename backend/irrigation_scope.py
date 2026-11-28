import re

from .schemas import MatrixRow, Paper


_MAIZE = re.compile(r"\b(?:maize|corn|Zea mays)\b", re.I)
_WHEAT = re.compile(r"\b(?:wheat|Triticum aestivum)\b", re.I)
_PERCENT = r"(?<![\d.])(?P<percent>\d{1,3}(?:\.\d+)?)\s*%"
_FULL_IRRIGATION = re.compile(_PERCENT + r"\s+(?:of\s+)?(?:the\s+)?full(?:\s+drip)?\s+irrigation\b", re.I)
_OTHER_BASELINE = re.compile(_PERCENT + r"\s*(?P<basis>ETc|FC|field capacity)\b", re.I)


def qualify_irrigation_scope(hypothesis: str, row: MatrixRow, papers: dict[str, Paper]) -> MatrixRow:
    """Keep a precise maize irrigation question tied to the reported crop and water baseline."""
    requests = list(_FULL_IRRIGATION.finditer(hypothesis))
    if len(requests) != 1 or not _MAIZE.search(hypothesis) or _WHEAT.search(hypothesis) or _OTHER_BASELINE.search(hypothesis):
        return row
    requested = requests[0]
    selected = [item for item in row.evidence if item.verified]
    paper_ids = {item.paper_id for item in selected}
    if len(paper_ids) != 1 or not any(item.stance in ("SUPPORTS", "REFUTES") for item in selected):
        return row
    paper = papers.get(next(iter(paper_ids)))
    if paper is None:
        return row

    if _WHEAT.search(paper.title) and not (
        _MAIZE.search(paper.title) or any(_MAIZE.search(item.quote) for item in selected)
    ):
        heading = "Cited wheat irrigation study"
        observation = "The cited study evaluates wheat."
    elif _MAIZE.search(paper.title):
        requested_percent = float(requested["percent"])
        if any(
            float(match["percent"]) == requested_percent
            for item in selected for match in _FULL_IRRIGATION.finditer(item.quote)
        ):
            return row
        alternatives = {
            (float(match["percent"]), match["basis"].casefold())
            for item in selected for match in _OTHER_BASELINE.finditer(item.quote)
        }
        if len(alternatives) != 1:
            return row
        percent, basis = next(iter(alternatives))
        if percent == requested_percent:
            return row
        name = "crop evapotranspiration (ETc)" if basis == "etc" else "field capacity"
        heading = "Cited maize irrigation treatment"
        observation = f"The cited maize study reports a treatment at {percent:g}% of {name}."
    else:
        return row

    return row.model_copy(update={
        "dimension": heading,
        "status": "UNTESTED",
        "consensus_summary": (
            f"{observation} The cited excerpts leave the maize response at "
            f"{requested['percent']}% of full irrigation unresolved."
        ),
        "confounding_factor": "",
        "evidence": [
            item.model_copy(update={"stance": "CONTEXT"})
            if item.verified and item.stance in ("SUPPORTS", "REFUTES") else item
            for item in row.evidence
        ],
    })
