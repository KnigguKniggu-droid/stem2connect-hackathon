import json
import unittest
from unittest.mock import patch

from backend.evidence_scope import qualify_caption_outcome, qualify_context_only_consensus
from backend.pipeline import synthesize
from backend.schemas import Evidence, MatrixRow, Paper


OSCAR = "paper-04532ad76ed93ec46756"
CAPTION = (
    "Table 3: Long-context retrieval accuracy on RULER-NIAH [42] across context lengths from 4k to 128k tokens, "
    "on the Group B serving-compatible baselines."
)
ASSERTION = (
    "Paper 'OSCAR: Offline Spectral Covariance-Aware Rotation' reports that 2-bit KV cache quantization preserves "
    "long-context retrieval accuracy on RULER-NIAH up to 128k tokens, but the hypothesis claims four-bit "
    "quantization preserves accuracy across all workloads. No evidence supports four-bit performance in this "
    "workload; instead, the paper evaluates 2-bit, not four-bit, and shows accuracy degradation beyond 4k tokens. "
    "This contradicts the claim of universality."
)


def oscar_evidence(quote: str, stance: str = "CONTEXT") -> Evidence:
    return Evidence(paper_id=OSCAR, source_badge="OpenAlex", stance=stance, quote=quote,
                    page=7, locator="PDF page 7", url="https://arxiv.org/pdf/2605.17757#page=7", verified=True)


def oscar_row() -> MatrixRow:
    return MatrixRow(dimension="workload-specific accuracy preservation", status="CONFOUNDED",
                     consensus_summary=ASSERTION, evidence=[oscar_evidence(CAPTION)],
                     confounding_factor=(
                         "The paper evaluates 2-bit, not four-bit, and the workload is specific to RULER-NIAH with 128k tokens."
                     ))


class CaptionOutcomeScopeTests(unittest.IsolatedAsyncioTestCase):
    async def test_saved_oscar_caption_only_synthesis_does_not_invent_a_result(self):
        """8788a07 row 3, including the actual manuscript paragraph the model omitted."""
        saved = oscar_row()
        omitted = oscar_evidence(
            "On Qwen3-8B, QuaRot-INT2 remains usable only at 4k–8k and collapses after 16k, "
            "while OSCAR keeps substantially higher retrieval accuracy throughout the sweep.",
            "REFUTES",
        )
        paper = Paper(paper_id=OSCAR, title="OSCAR: Offline Spectral Covariance-Aware Rotation for 2-bit KV Cache Quantization",
                      sources=["OpenAlex"], evidence=[oscar_evidence(CAPTION, "REFUTES"), omitted])

        async def frozen_model(role, prompt):
            self.assertEqual(role, "synthesizer")
            entries = json.loads(prompt)["evidence"]
            self.assertEqual({item["quote"] for item in entries}, {CAPTION, omitted.quote})
            return {"rows": [{
                "dimension": saved.dimension, "status": saved.status, "summary": ASSERTION,
                "confounder": saved.confounding_factor, "conditions_matched": False,
                "evidence_indexes": [next(item["index"] for item in entries if item["quote"] == CAPTION)],
            }], "risks": []}, "frozen saved-live caption"

        hypothesis = "Four-bit KV cache quantization preserves long-context accuracy for language models across all workloads."
        with patch("backend.pipeline.json_response", frozen_model):
            rows, _, _, method = await synthesize(hypothesis, [paper])
        self.assertEqual(method, "frozen saved-live caption")
        self.assertEqual([row.model_dump() for row in rows], [{
            **saved.model_dump(),
            "dimension": "Cited evaluation design",
            "status": "UNTESTED",
            "consensus_summary": (
                "The cited caption describes the evaluation design. The selected excerpts leave the measured outcome unresolved."
            ),
            "confounding_factor": "",
        }])

    def test_multiple_caption_labels_cannot_establish_a_directional_comparison(self):
        first = oscar_evidence("Figure 3. Surface runoff by slope class across 12 samples.", "SUPPORTS")
        second = first.model_copy(update={
            "paper_id": "independent-trials", "quote": "Table 4: Surface runoff under different rainfall conditions.",
            "stance": "REFUTES",
        })
        row = MatrixRow(dimension="Runoff changes", status="CONTRADICTION",
                        consensus_summary="The first study found higher runoff.", evidence=[first, second])
        revised = qualify_caption_outcome(row)
        self.assertEqual(revised.status, "UNTESTED")
        self.assertEqual(revised.evidence, [item.model_copy(update={"stance": "CONTEXT"}) for item in row.evidence])
        self.assertEqual(revised.evidence[0].model_dump(exclude={"stance"}), first.model_dump(exclude={"stance"}))
        self.assertEqual(revised.evidence[1].model_dump(exclude={"stance"}), second.model_dump(exclude={"stance"}))

    def test_measured_caption_and_selected_outcome_paragraph_stay_unchanged(self):
        row = oscar_row()
        original = row.evidence[0]
        control = original.model_copy(update={
            "quote": "OSCAR keeps higher retrieval accuracy throughout the sweep.", "stance": "SUPPORTS",
        })
        for evidence in (
            [original.model_copy(update={"quote": f"{CAPTION} OSCAR gains 16 points."})],
            [original.model_copy(update={"quote": "Figure 3. The denoised predictor has lower error across the test set."})],
            [original.model_copy(update={"quote": "Fig. 4. The predictor converges faster on the test suite."})],
            [original.model_copy(update={"quote": "Table 1: Test accuracy across three methods (91%, 87%, 82%)."})],
            [original.model_copy(update={"quote": "Table 1: Minimum labeled data for convergence across methods: 10 samples."})],
            [original, control],
            [original, control.model_copy(update={"paper_id": "independent-benchmark"})],
            [original.model_copy(update={"verified": False})],
        ):
            with self.subTest(evidence=evidence):
                variant = row.model_copy(update={"evidence": evidence})
                self.assertIs(qualify_caption_outcome(variant), variant)

    def test_scoped_discussion_and_unquoted_table_reference_stay_unchanged(self):
        row = oscar_row().model_copy(update={
            "consensus_summary": (
                "The caption describes the RULER-NIAH protocol. It does not establish that accuracy drops. "
                "The hypothesis predicts that accuracy remains stable across workloads."
            ),
            "confounding_factor": "Only the design appears in the selected excerpt.",
            "visual_audit_note": "Browser plot suggestions for review: Saturating (80%)",
        })
        self.assertIs(qualify_caption_outcome(row), row)
        refutes = row.evidence[0].model_copy(update={"stance": "REFUTES"})
        contextualized = qualify_caption_outcome(row.model_copy(update={"evidence": [refutes]}))
        self.assertEqual(contextualized, row)

        ordinary = row.model_copy(update={
            "evidence": [oscar_evidence("Table 3 summarizes metrics for three trials. Accuracy fell by 8 points.", "REFUTES")],
        })
        self.assertIs(qualify_caption_outcome(ordinary), ordinary)

    def test_context_only_confirmation_is_untested_without_discarding_source_context(self):
        design = oscar_evidence(
            "Weather Conditions An innovative surface drip system technology was used for maize irrigation.",
        ).model_copy(update={"paper_id": "paper-ddcb9fa7564b8d251415"})
        observation = design.model_copy(update={
            "paper_id": "paper-e82d92b048e1797fc7b0",
            "quote": "Drip irrigation can improve the stability and resource efficiency of grain maize production when "
                     "water supply is coordinated with crop development and",
        })
        row = MatrixRow(dimension="Maize grain yield under drip irrigation", status="CONSENSUS", evidence=[design, observation],
                        consensus_summary="Multiple papers confirm that drip irrigation enhances maize grain yield in semi-arid regions.",
                        confounding_factor="No direct comparison of 75% irrigation level is provided.")
        self.assertEqual(row.status, "CONSENSUS")
        revised = qualify_context_only_consensus(row)
        self.assertEqual(revised.model_dump(), {
            **row.model_dump(),
            "status": "UNTESTED",
            "consensus_summary": "The selected excerpts provide context. The proposed result remains untested in these excerpts.",
        })
        for control in (
            row.model_copy(update={"status": "CONFOUNDED"}),
            row.model_copy(update={"evidence": [design, observation.model_copy(update={"stance": "SUPPORTS"})]}),
            row.model_copy(update={"consensus_summary": "The studies describe related irrigation conditions."}),
        ):
            with self.subTest(control=control):
                self.assertIs(qualify_context_only_consensus(control), control)


if __name__ == "__main__":
    unittest.main()
