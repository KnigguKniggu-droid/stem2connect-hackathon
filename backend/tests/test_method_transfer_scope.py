import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from backend import main, pipeline
from backend.schemas import AnalysisResponse, MatrixRow, Paper, PaperFinding, Risk, StarterCode


QUESTION = "Does the group-size comparison validate the same result for the GEAR method?"
CONTROL = "Do group sizes 32 and 64 have comparable results at the tested residual length?"
KIVI_RESULT = "From Table 5, we observe that group sizes 32 and 64 yield similar results."
GEAR_RESULT = "GEAR reported comparable accuracy at group sizes 32 and 64 in the same ablation."
GEAR_NEGATIVE = "GEAR measured lower accuracy at group size 64 than at group size 32."
MODEL_CLAIM = "The comparison verifies the same grouping result for GEAR."
LOCATOR = "PDF page 7"
SOURCE_URL = "https://arxiv.org/pdf/2402.02750"
EXACT_URL = f"{SOURCE_URL}#page=7"
QUERY_ID = "c" * 32


def document(quote, title="KIVI: Asymmetric 2bit Quantization for KV Cache"):
    return {
        "paper_id": "quantization-study",
        "title": title,
        "pdf_url": SOURCE_URL,
        "sources": ["Publisher"],
        "pages": [{"page": 7, "locator": LOCATOR, "text": quote}],
    }


def extraction(quote, stance, hypothesis=QUESTION, title=None):
    source = document(quote) if title is None else document(quote, title)
    return pipeline._ground_passages(
        source,
        [{"excerpt_id": 1, "stance": stance, "kind": "CLAIM", "summary": MODEL_CLAIM}],
        [{"excerpt_id": 1, "quote": quote, "locator": LOCATOR}],
        hypothesis,
    )


def legacy_paper():
    source = document(KIVI_RESULT)
    borrowed = pipeline.cite_quote(source, KIVI_RESULT, LOCATOR, "SUPPORTS")
    return Paper(
        paper_id=source["paper_id"], title=source["title"], sources=source["sources"], provenance="pdf",
        evidence=[borrowed], findings=[PaperFinding(kind="CLAIM", summary=MODEL_CLAIM, evidence=borrowed)],
        figures=[{"figure_id": "one", "image_url": "/static/example.png", "caption": "Grouping"}],
    )


def gear_paper():
    source = {**document(GEAR_RESULT), "paper_id": "gear-study"}
    directed = pipeline.cite_quote(source, GEAR_RESULT, LOCATOR, "SUPPORTS")
    return Paper(paper_id="gear-study", title="GEAR quantization study", sources=["Publisher"],
                 provenance="pdf", evidence=[directed])


class MethodTransferGroundingTests(unittest.TestCase):
    def test_method_transfer_requires_a_result_attributable_to_the_named_method(self):
        for quote, title in (
            (KIVI_RESULT, None),
            (KIVI_RESULT, "GEAR and KIVI in a review of KV-cache benchmarks"),
            ("KIVI reported comparable accuracy at group sizes 32 and 64 and cited GEAR for background.", None),
            ("GEAR could achieve comparable accuracy at group sizes 32 and 64 in a future study.", None),
            ("KIVI reported comparable accuracy at group sizes 32 and 64, versus an untested GEAR baseline.", None),
            ("GEAR discussed the settings. KIVI reported comparable accuracy at group sizes 32 and 64.", None),
            ("For GEAR transfer, KIVI reported comparable accuracy at group sizes 32 and 64.", None),
            ("GEAR reported that KIVI achieved comparable accuracy at group sizes 32 and 64.", None),
            ("For GEAR, the Kivi baseline reported comparable accuracy at group sizes 32 and 64.", None),
        ):
            for label in ("SUPPORTS", "REFUTES"):
                with self.subTest(quote=quote, title=title, label=label):
                    evidence, findings = extraction(quote, label, title=title)
                    (source,) = evidence
                    self.assertEqual(source.stance, "CONTEXT")
                    self.assertTrue(source.verified)
                    self.assertEqual((source.quote, source.locator, source.url), (quote, LOCATOR, EXACT_URL))
                    self.assertNotIn(MODEL_CLAIM, [finding.summary for finding in findings])

    def test_direct_named_result_and_ordinary_group_size_question_keep_direction(self):
        for quote, question, label in (
            (GEAR_RESULT, QUESTION, "SUPPORTS"),
            ("For GEAR, group sizes 32 and 64 yield similar accuracy.", QUESTION, "SUPPORTS"),
            (GEAR_NEGATIVE, "Does the group-size comparison validate the same outcome for the GEAR algorithm?",
             "REFUTES"),
            (KIVI_RESULT, CONTROL, "SUPPORTS"),
        ):
            with self.subTest(quote=quote, question=question, label=label):
                evidence, findings = extraction(quote, label, question)
                self.assertEqual([source.stance for source in evidence], [label])
                self.assertEqual([finding.evidence.stance for finding in findings], [label])
                self.assertEqual(evidence[0].url, EXACT_URL)


class MethodTransferSynthesisTests(unittest.IsolatedAsyncioTestCase):
    async def test_borrowed_result_leaves_open_row_and_cannot_drive_risks(self):
        paper = legacy_paper()
        wrong_reply = {
            "rows": [{"dimension": "Transfer result", "status": "CONSENSUS", "summary": MODEL_CLAIM,
                      "conditions_matched": True, "evidence_indexes": [0]}],
            "risks": [{"title": "Trust the transferred result", "control": "group_size", "evidence_indexes": [0]}],
        }
        with patch.object(pipeline, "json_response", new=AsyncMock(return_value=(wrong_reply, "test model"))):
            rows, risks, controls, _ = await pipeline.synthesize(QUESTION, [paper])
        self.assertEqual([row.status for row in rows], ["UNTESTED"])
        self.assertNotIn(MODEL_CLAIM, rows[0].consensus_summary)
        self.assertEqual(rows[0].evidence, [paper.evidence[0].model_copy(update={"stance": "CONTEXT"})])
        self.assertEqual(risks, [])
        self.assertEqual(controls, {})

    async def test_mixed_sources_reopen_only_rows_that_lack_the_named_result(self):
        borrowed = legacy_paper()
        gear = gear_paper()
        directed = gear.evidence[0]
        wrong_reply = {
            "rows": [
                {"dimension": "Reported GEAR ablation", "status": "UNTESTED", "summary": GEAR_RESULT,
                 "evidence_indexes": [0]},
                {"dimension": "Transferred KIVI outcome", "status": "CONSENSUS", "summary": MODEL_CLAIM,
                 "conditions_matched": True, "evidence_indexes": [1]},
            ],
            "risks": [
                {"title": "Review the GEAR ablation", "control": "", "evidence_indexes": [0]},
                {"title": "Trust a borrowed KIVI result", "control": "group_size", "evidence_indexes": [1]},
            ],
        }
        with patch.object(pipeline, "json_response", new=AsyncMock(return_value=(wrong_reply, "test model"))):
            rows, risks, controls, _ = await pipeline.synthesize(QUESTION, [gear, borrowed])
        (valid,) = [row for row in rows if any(item.paper_id == gear.paper_id for item in row.evidence)]
        self.assertEqual(valid.consensus_summary, GEAR_RESULT)
        self.assertEqual(valid.evidence, [directed])
        context = borrowed.evidence[0].model_copy(update={"stance": "CONTEXT"})
        (reopened,) = [row for row in rows if any(item.paper_id == borrowed.paper_id for item in row.evidence)]
        self.assertEqual(reopened.evidence, [context])
        self.assertEqual(reopened.status, "UNTESTED")
        self.assertNotIn(MODEL_CLAIM, reopened.consensus_summary)
        self.assertEqual([risk.title for risk in risks], ["Review the GEAR ablation"])
        self.assertFalse(controls)


def legacy_analysis():
    paper = legacy_paper()
    original = paper.evidence[0]
    return AnalysisResponse(
        query_id=QUERY_ID, hypothesis=QUESTION, domain="computing", papers=[paper],
        warnings=["Extraction: archived model. Synthesis: archived model."],
        synthesis_matrix=[MatrixRow(
            dimension="Borrowed result", status="UNTESTED", consensus_summary=MODEL_CLAIM, evidence=[original],
        )],
        premortem_risks=[Risk(
            risk_id="RISK_01", severity="HIGH", title="Legacy risk", description=MODEL_CLAIM,
            mitigation="Change an unsupported control", evidence=[original],
        )],
        starter_code=StarterCode(filename="legacy.py", base_code="", risk_patches={"RISK_01": "pass"}),
        stats={"papers_analyzed": 1, "contradictions_found": 1},
    )


class MethodTransferCacheTests(unittest.TestCase):
    def refresh(self, saved):
        audit = {"paper_id": saved.papers[0].paper_id, "figure_id": "one", "predicted_class": "Variation", "confidence": 0.84,
                 "is_anomalous": True}
        with (
            TemporaryDirectory() as directory,
            patch.object(main, "CACHE", Path(directory)),
            patch.object(main, "synthesize", new_callable=AsyncMock) as retry,
            TestClient(main.app) as client,
        ):
            main.save(saved)
            first = client.post("/api/synthesize", json={"query_id": QUERY_ID, "figure_audits": [audit]})
            second = client.post("/api/synthesize", json={"query_id": QUERY_ID, "figure_audits": []})
            self.assertEqual(first.status_code, 200, first.text)
            self.assertEqual(second.status_code, 200, second.text)
            self.assertEqual(first.json(), second.json())
            retry.assert_not_awaited()
        return first.json()

    def test_legacy_wrong_transfer_reopens_with_original_citation_and_plot_audit(self):
        saved = legacy_analysis()
        original = saved.papers[0].evidence[0]
        result = self.refresh(saved)
        (row,) = result["synthesis_matrix"]
        context = {**original.model_dump(mode="json"), "stance": "CONTEXT"}
        self.assertEqual(row["status"], "UNTESTED")
        self.assertNotIn(MODEL_CLAIM, row["consensus_summary"])
        self.assertEqual(row["evidence"], [context])
        self.assertEqual(result["papers"][0]["evidence"], [context])
        self.assertEqual(result["papers"][0]["findings"][0]["evidence"], context)
        self.assertNotEqual(result["papers"][0]["findings"][0]["summary"], MODEL_CLAIM)
        self.assertEqual(result["premortem_risks"], [])
        self.assertEqual(result["starter_code"]["risk_patches"], {})
        self.assertEqual(result["stats"]["contradictions_found"], 0)
        self.assertEqual(result["stats"]["figures_audited"], 1)
        self.assertIn("Variation (84%)", row["visual_audit_note"])

    def test_mixed_legacy_review_keeps_grounded_row_and_removes_borrowed_control(self):
        saved = legacy_analysis()
        gear = gear_paper()
        saved.papers.append(gear)
        valid_row = MatrixRow(dimension="Reported GEAR ablation", status="UNTESTED",
                              consensus_summary=GEAR_RESULT, evidence=gear.evidence)
        valid_risk = Risk(risk_id="RISK_02", severity="MEDIUM", title="Review the GEAR ablation",
                          description="The source measured the named method.", mitigation="Check group size",
                          evidence=gear.evidence)
        saved.synthesis_matrix.append(valid_row)
        saved.premortem_risks.append(valid_risk)
        saved.starter_code.risk_patches["RISK_02"] = "pass"
        result = self.refresh(saved)
        wrong, valid = result["synthesis_matrix"]
        self.assertEqual(wrong["evidence"][0]["stance"], "CONTEXT")
        self.assertNotIn(MODEL_CLAIM, wrong["consensus_summary"])
        self.assertEqual(valid, valid_row.model_dump(mode="json"))
        self.assertEqual(result["premortem_risks"], [valid_risk.model_dump(mode="json")])
        self.assertEqual(result["starter_code"]["risk_patches"], {"RISK_02": "pass"})
