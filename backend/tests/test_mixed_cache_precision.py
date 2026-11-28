import json
import unittest
from unittest.mock import AsyncMock, patch

from backend.pipeline import synthesize
from backend.quantization_scope import qualify_cache_precision
from backend.schemas import Evidence, MatrixRow, Paper


HYPOTHESIS = "Four-bit KV cache quantization preserves retrieval accuracy on every fixture workload."
HEADING = "accuracy preservation under 4-bit KV cache quantization"
SUMMARY = "The cited papers evaluate different precisions and workloads. The evidence does not establish accuracy across all workloads."
RETRIEVAL = "fixture:retrieval-width"
DUAL_PATH = "fixture:dual-path"
URLS = {RETRIEVAL: "https://example.org/retrieval-width.pdf", DUAL_PATH: "https://example.org/dual-path.pdf"}


def citation(paper, page, stance, quote):
    return Evidence(paper_id=paper, page=page, source_badge="Synthetic fixture", stance=stance, quote=quote,
                    locator=f"PDF page {page}", url=f"{URLS[paper]}#page={page}", verified=True)


def synthetic_row():
    caption = citation(RETRIEVAL, 4, "REFUTES", "Table 8: Long-context retrieval accuracy on TOY-NIAH [12] across context "
                       "lengths from 6k to 96k tokens, on the compatibility baselines.")
    comparator = citation(RETRIEVAL, 4, "REFUTES", "On Sample-9B, SpinRot-INT2 remains usable only at 6k and collapses after "
                          "12k, while ROTOR keeps substantially higher retrieval accuracy across the fixture lengths.")
    method = citation(RETRIEVAL, 2, "SUPPORTS", "For the synthetic calibration blocks, ROTOR preserves attention fidelity at "
                      "2-bit precision.")
    precision = citation(RETRIEVAL, 2, "CONTEXT", "Synthetic test of 2-bit KV cache compression with two rotations.")
    workload = citation(RETRIEVAL, 2, "CONTEXT", "On TOY-NIAH up to 96K tokens, ROTOR scores above SpinRot-style INT2.")
    joint = citation(DUAL_PATH, 6, "SUPPORTS", "Across three fixture models, TILE demonstrates joint INT4 storage of the "
                    "content and RoPE caches on the toy retrieval suite.")
    split = citation(DUAL_PATH, 6, "SUPPORTS", "Compressing the content cache to INT2 while retaining INT4 RoPE keys "
                    "preserves accuracy on the toy parity suite. •")
    papers = {
        RETRIEVAL: Paper(paper_id=RETRIEVAL, title="Synthetic rotation comparison", sources=["Fixture"],
                         evidence=[caption, comparator, method],
                         setup_evidence={"precision": precision, "dataset_or_workload": workload}),
        DUAL_PATH: Paper(paper_id=DUAL_PATH, title="Synthetic dual-path study", sources=["Fixture"], evidence=[joint, split]),
    }
    row = MatrixRow(dimension=HEADING, status="UNTESTED", consensus_summary=SUMMARY,
                    confounding_factor="Workload breadth", evidence=[caption, comparator, joint, split])
    return row, papers


class MixedCachePrecisionTests(unittest.IsolatedAsyncioTestCase):
    def test_only_out_of_scope_citation_stances_change(self):
        row, papers = synthetic_row()
        revised = qualify_cache_precision(HYPOTHESIS, row, papers)
        expected_evidence = [citation.model_dump() for citation in row.evidence]
        for index in (0, 1, 3):
            expected_evidence[index]["stance"] = "CONTEXT"
        self.assertEqual(revised.model_dump(), {**row.model_dump(), "evidence": expected_evidence})
        self.assertIs(qualify_cache_precision(HYPOTHESIS, revised, papers), revised)

    def test_local_two_bit_row_and_multi_width_hypothesis_keep_their_stances(self):
        row, papers = synthetic_row()
        local = row.model_copy(update={"dimension": "2-bit KV cache retrieval accuracy"})
        self.assertIs(qualify_cache_precision(HYPOTHESIS, local, papers), local)
        for hypothesis in ("A four-bit KV cache or a two-bit KV cache retains accuracy.",
                           "Four-bit weights and four-bit KV cache quantization preserve accuracy."):
            with self.subTest(hypothesis=hypothesis):
                self.assertIs(qualify_cache_precision(hypothesis, row, papers), row)

    def test_comparator_needs_exact_page_and_affirmative_method_anchors(self):
        row, papers = synthetic_row()
        caption, comparator, joint, split = row.evidence
        for variant in (comparator.model_copy(update={"page": 8}), comparator.model_copy(update={"verified": False})):
            with self.subTest(variant=variant):
                draft = row.model_copy(update={"evidence": [caption, variant, joint, split]})
                self.assertEqual(qualify_cache_precision(HYPOTHESIS, draft, papers).evidence[1], variant)
        retrieval = papers[RETRIEVAL]
        uncertain = retrieval.evidence[2].model_copy(update={
            "quote": "It is not established that ROTOR preserves attention fidelity at 2-bit precision.",
        })
        for variant in (retrieval.model_copy(update={"setup_evidence": {}}),
                        retrieval.model_copy(update={"evidence": [caption, comparator, uncertain]})):
            with self.subTest(variant=variant):
                updated_papers = {**papers, RETRIEVAL: variant}
                self.assertEqual(qualify_cache_precision(HYPOTHESIS, row, updated_papers).evidence[1], comparator)

    def test_preserves_verified_requested_width_and_separate_mla_outcome(self):
        row, papers = synthetic_row()
        _, comparator, joint, split = row.evidence
        genuine_int4 = citation(RETRIEVAL, 4, "REFUTES", "The 4-bit KV cache reduced long-context retrieval accuracy on Sample-9B.")
        combined_outcomes = split.model_copy(update={
            "quote": "Compressing the content cache to INT2 while retaining INT4 RoPE keys maintains accuracy; "
                     "uniform INT4 separately reduced it.",
        })
        draft = row.model_copy(update={"evidence": [*row.evidence[:3], combined_outcomes, genuine_int4]})
        revised = qualify_cache_precision(HYPOTHESIS, draft, papers)
        self.assertEqual(revised.evidence[1:], [comparator, joint, combined_outcomes, genuine_int4])

    async def test_synthesis_applies_citation_scope_after_index_resolution(self):
        row, papers = synthetic_row()
        draft = {"dimension": HEADING, "status": "UNTESTED", "summary": SUMMARY,
                 "confounder": row.confounding_factor, "evidence_indexes": [0, 1, 3, 4]}
        response = AsyncMock(return_value=({"rows": [draft], "risks": []}, "offline stub"))
        with patch("backend.pipeline.json_response", response):
            emitted, risks, controls, model = await synthesize(HYPOTHESIS, list(papers.values()))
        response.assert_awaited_once()
        role, payload = response.await_args.args
        self.assertEqual(role, "synthesizer")
        pool = json.loads(payload)["evidence"]
        self.assertEqual([pool[index]["stance"] for index in draft["evidence_indexes"]], ["REFUTES", "REFUTES", "SUPPORTS", "SUPPORTS"])
        self.assertEqual(emitted, [qualify_cache_precision(HYPOTHESIS, row, papers)])
        self.assertEqual((risks, controls, model), ([], {}, "offline stub"))
