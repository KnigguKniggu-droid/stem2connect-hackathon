import json
import unittest
from unittest.mock import AsyncMock, patch

from backend.pipeline import _answer_position_context, _ground_passages, _paper, cite_quote, synthesize


HYPOTHESIS = "On ∞Bench’s auto-generated length ablation, baselines generally retained their shorter-input performance as inputs grew longer."
POSITION_RESULT = (
    "The steep drop in performance for Kimi-Chat in the middle on Retrieval.KV is caused by the answer being removed by truncation."
)
POSITION_CAPTION = "Figure 5: Performance as a function of the answer position (in the number of characters). " + POSITION_RESULT
LENGTH_CAPTION = "Figure 4: Baseline performance as a function of input length."
LENGTH_RESULT = "It is observed that model performance generally declines with longer input lengths compared to shorter ones."
MODEL_SUMMARY = "The cited result refutes the input-length claim."
DOCUMENT = {
    "paper_id": "acl:2024.acl-long.814",
    "title": "∞Bench: Extending Long Context Evaluation Beyond 100K Tokens",
    "sources": ["Pinned PDF"],
    "pdf_url": "https://aclanthology.org/2024.acl-long.814.pdf",
    "pages": [
        {"page": 7, "locator": "PDF page 7", "text": "5.1 Length Ablation\n\n" + LENGTH_RESULT},
        {"page": 8, "locator": "PDF page 8", "text": LENGTH_CAPTION + "\n\n" + POSITION_CAPTION},
    ],
}


def ground_excerpts(excerpts, hypothesis=HYPOTHESIS, document=DOCUMENT, stance="REFUTES"):
    candidates = [{"excerpt_id": index, "quote": quote, "locator": locator}
                  for index, (quote, locator) in enumerate(excerpts, 1)]
    selections = [{"excerpt_id": candidate["excerpt_id"], "stance": stance,
                   "kind": "NEGATIVE_RESULT", "summary": MODEL_SUMMARY} for candidate in candidates]
    return _ground_passages(document, selections, candidates, hypothesis)


class InputLengthScopeTests(unittest.IsolatedAsyncioTestCase):
    def test_same_page_position_caption_becomes_context_with_exact_citation(self):
        for stance in ("REFUTES", "SUPPORTS"):
            with self.subTest(stance=stance):
                evidence, findings = ground_excerpts([(POSITION_RESULT, "pdf page 8")], stance=stance)
                original = cite_quote(DOCUMENT, POSITION_RESULT, "PDF page 8", stance)
                self.assertEqual(evidence[0].model_dump(), {**original.model_dump(), "stance": "CONTEXT"})
                self.assertEqual(findings[0].evidence, evidence[0])
                self.assertEqual(findings[0].kind, "NEGATIVE_RESULT")
                self.assertNotEqual(findings[0].summary, MODEL_SUMMARY)

    def test_valid_length_result_and_separate_same_page_caption_are_preserved(self):
        excerpts = [(LENGTH_RESULT, "PDF page 7"), (LENGTH_CAPTION, "PDF page 8")]
        evidence, _ = ground_excerpts(excerpts)
        self.assertEqual(evidence, [cite_quote(DOCUMENT, quote, locator, "REFUTES") for quote, locator in excerpts])

    def test_position_mixed_quantization_and_noncomparative_hypotheses_are_preserved(self):
        hypotheses = (
            "Does retrieval accuracy remain stable as the answer position moves?",
            "Does accuracy hold as inputs grow longer and the answer is placed near the front?",
            "Does performance hold as inputs grow longer with FP4 KV-cache precision?",
            "What accuracy does Kimi-Chat attain on longer inputs?",
        )
        for hypothesis in hypotheses:
            with self.subTest(hypothesis=hypothesis):
                evidence, findings = ground_excerpts([(POSITION_RESULT, "PDF page 8")], hypothesis)
                self.assertEqual(evidence[0].stance, "REFUTES")
                self.assertEqual(findings[0].summary, MODEL_SUMMARY)

    def test_mixed_absent_or_repeated_caption_ownership_is_preserved(self):
        page_texts = (
            POSITION_CAPTION + " Input length varied as well.",
            POSITION_RESULT,
            POSITION_CAPTION + "\n\n" + POSITION_RESULT,
            POSITION_CAPTION + " " + POSITION_RESULT,
        )
        for text in page_texts:
            with self.subTest(text=text):
                page = {"page": 8, "locator": "PDF page 8", "text": text}
                document = {**DOCUMENT, "pages": [page]}
                evidence, _ = ground_excerpts([(POSITION_RESULT, page["locator"])], document=document)
                self.assertEqual(evidence[0].stance, "REFUTES")

    def test_wrong_locator_unverified_and_nondirectional_inputs_are_preserved(self):
        self.assertEqual(ground_excerpts([(POSITION_RESULT, "PDF page 7")]), ([], []))
        original = cite_quote(DOCUMENT, POSITION_RESULT, "PDF page 8", "REFUTES")
        self.assertFalse(_answer_position_context(HYPOTHESIS, DOCUMENT, original.model_copy(update={"verified": False})))
        for stance in ("CONTEXT", "LIMITATION"):
            with self.subTest(stance=stance):
                evidence, findings = ground_excerpts([(POSITION_RESULT, "PDF page 8")], stance=stance)
                self.assertEqual(evidence[0].stance, stance)
                self.assertEqual(findings[0].summary, MODEL_SUMMARY)

    async def test_synthesis_receives_context_and_the_valid_refutation(self):
        evidence, findings = ground_excerpts([(POSITION_RESULT, "PDF page 8"), (LENGTH_RESULT, "PDF page 7")])
        paper = _paper(DOCUMENT, evidence, findings=findings)
        synth = AsyncMock(return_value=({"rows": [{"dimension": "Measured effects", "status": "CONFOUNDED",
                                                  "summary": "The excerpts concern different axes.",
                                                  "evidence_indexes": [0, 1]}]}, "stub"))
        with patch("backend.pipeline.json_response", synth):
            rows, _, _, _ = await synthesize(HYPOTHESIS, [paper])
        request = json.loads(synth.await_args.args[1])
        self.assertEqual([item["stance"] for item in request["evidence"]], ["CONTEXT", "REFUTES"])
        self.assertEqual(rows[0].evidence, evidence)
