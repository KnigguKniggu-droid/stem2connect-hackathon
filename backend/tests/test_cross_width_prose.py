import unittest

from backend.quantization_scope import qualify_cache_precision
from backend.schemas import Evidence, MatrixRow, Paper


HYPOTHESIS = "Four-bit KV cache quantization preserves retrieval accuracy across workloads."
PAPER_ID = "fictional-cache-study"


def excerpt(page, stance, quote):
    return Evidence(
        paper_id=PAPER_ID, source_badge="Fictitious fixture", stance=stance, quote=quote,
        page=page, locator=f"PDF page {page}", url=f"https://example.org/synthetic-paper.pdf#page={page}", verified=True,
    )


def fixture():
    contrast = excerpt(5, "REFUTES", "In the invented pebble lookup, Sand-INT2 lost matches after 12k tokens, while Cairn retained more matches.")
    fidelity = excerpt(2, "SUPPORTS", "The fictional Cairn transform preserved attention fidelity at 2-bit precision.")
    precision = excerpt(2, "CONTEXT", "This fictitious evaluation uses a 2-bit KV cache.")
    row = MatrixRow(
        dimension="Retrieval with a 2-bit KV cache", status="CONFOUNDED",
        consensus_summary=(
            "A 2-bit lookup test found better accuracy with Cairn. "
            "This directly contradicts the claim that four-bit quantization preserves accuracy. "
            "The local result suggests that the hypothesis is not universally valid."
        ),
        confounding_factor="Two fictional methods use the same test.", evidence=[contrast, fidelity],
    )
    paper = Paper(paper_id=PAPER_ID, title="Fictitious Cache Test", sources=["Fictitious fixture"],
                  evidence=row.evidence, setup_evidence={"precision": precision})
    return row, paper


class CrossWidthProseTest(unittest.TestCase):
    def test_two_off_width_observations_are_preserved_without_global_claim(self):
        row, paper = fixture()
        revised = qualify_cache_precision(HYPOTHESIS, row, {PAPER_ID: paper})
        expected = (
            f"The cited study reports these findings for a 2-bit KV cache. “{row.evidence[0].quote}” “{row.evidence[1].quote}” "
            "The cited excerpts leave the requested 4-bit KV-cache result unresolved."
        )
        self.assertEqual(revised.model_dump(), {**row.model_dump(), "consensus_summary": expected})
        self.assertIs(revised.evidence, row.evidence)
        self.assertIs(qualify_cache_precision(HYPOTHESIS, revised, {PAPER_ID: paper}), revised)

    def test_requires_explicit_cross_width_conflict_and_universal_conclusion(self):
        row, paper = fixture()
        for old, new in ("directly contradicts", "does not contradict"), ("four-bit", "three-bit"), (
            "the hypothesis is not universally valid", "another test may be useful",
        ):
            with self.subTest(old=old, new=new):
                draft = row.model_copy(update={"consensus_summary": row.consensus_summary.replace(old, new)})
                self.assertIs(qualify_cache_precision(HYPOTHESIS, draft, {PAPER_ID: paper}), draft)

    def test_preserves_a_nearby_verified_requested_width_and_missing_anchors(self):
        row, paper = fixture()
        control = excerpt(5, "CONTEXT", "A four-bit KV cache retained matches in the separate invented control.")
        negated = paper.setup_evidence["precision"].model_copy(
            update={"quote": "The protocol did not use a two-bit KV cache."},
        )
        alternatives = (
            paper.model_copy(update={"evidence": [*paper.evidence, control]}),
            paper.model_copy(update={"setup_evidence": {}}),
            paper.model_copy(update={"setup_evidence": {"precision": negated}}),
            paper.model_copy(update={"evidence": [row.evidence[0]]}),
        )
        for candidate in alternatives:
            with self.subTest(candidate=candidate.model_dump()):
                self.assertIs(qualify_cache_precision(HYPOTHESIS, row, {PAPER_ID: candidate}), row)
