import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from backend import main
from backend.rmse_pdf_retrieval import ScopedRmseMeasurement, named_rmse_request
from backend.rmse_review import OPEN_RMSE_METHOD, VERIFIED_RMSE_METHOD, qualify_rmse_paper, synthesize_rmse
from backend.schemas import AnalysisResponse, Evidence, MatrixRow, Paper, PaperFinding, Risk, StarterCode


DOI = "10.5555/forest-study"
QUERY_ID = "d" * 32
PAPER_ID = "forest-study"
HYPOTHESIS = f"In study {DOI}, did RF report an RMSE below 5 MPa for the testing dataset?"
SOURCE_NOTE = "Preserve this independent source note."
AUDIT = {"predicted_class": "Possible plotting artifact", "confidence": 0.87, "is_anomalous": True}
FIGURE_AUDITS = [{"paper_id": PAPER_ID, "figure_id": "figure-1", **AUDIT}]


def citation(quote, stance, provenance="pdf"):
    pdf = provenance == "pdf"
    return {
        "paper_id": PAPER_ID, "source_badge": "Publisher", "verified": True, "stance": stance,
        "quote": quote, "page": 17 if pdf else None, "locator": "PDF page 17" if pdf else "Results",
        "url": "https://example.org/forest.pdf#page=17" if pdf else "https://example.org/forest#results",
    }


def analysis(warnings, provenance="pdf"):
    item = citation("RF reported RMSE = 3.14 MPa on the training dataset.", "SUPPORTS", provenance)
    paper = Paper(
        paper_id=PAPER_ID, title="Random forests for material strength", doi=DOI, sources=["Publisher"],
        provenance=provenance, evidence=[item],
        findings=[PaperFinding(kind="CLAIM", summary="The testing result satisfies the threshold.", evidence=item)],
        figures=[{"figure_id": "figure-1", "image_url": "/static/forest.png", "caption": "RF plot"}],
    )
    return AnalysisResponse(
        query_id=QUERY_ID, hypothesis=HYPOTHESIS, domain="materials", warnings=warnings, papers=[paper],
        stats={"papers_analyzed": 1, "contradictions_found": 1},
        synthesis_matrix=[MatrixRow(
            dimension="Legacy conclusion", status="UNTESTED", consensus_summary="The test RMSE was below 5 MPa.",
            evidence=[item],
        )],
        premortem_risks=[Risk(
            risk_id="RISK_01", severity="HIGH", title="Legacy risk", description="Wrong scope",
            mitigation="Legacy mitigation", evidence=[item],
        )],
        starter_code=StarterCode(filename="legacy.py", base_code="", risk_patches={"RISK_01": "pass"}),
    )


class NamedRmseCacheTests(unittest.TestCase):
    def refresh(self, saved, *audits):
        with (
            TemporaryDirectory() as directory,
            patch.object(main, "CACHE", Path(directory)),
            patch.object(main, "synthesize", new_callable=AsyncMock) as model_retry,
            TestClient(main.app) as client,
        ):
            main.save(saved)
            answers = []
            for flags in audits:
                response = client.post("/api/synthesize", json={"query_id": QUERY_ID, "figure_audits": flags})
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()
                self.assertEqual(main.load_analysis(QUERY_ID).model_dump(mode="json"), result)
                answers.append(result)
            model_retry.assert_not_awaited()
        return answers

    def assert_reopened(self, saved, result):
        self.assertEqual(len(result["synthesis_matrix"]), 1)
        row = result["synthesis_matrix"][0]
        self.assertEqual(row["status"], "UNTESTED")
        self.assertIn("unresolved", row["consensus_summary"])
        self.assertIn("fresh analysis", row["consensus_summary"])
        old_quote = saved.papers[0].evidence[0].model_dump()
        context = {**old_quote, "stance": "CONTEXT"}
        self.assertIn(context, row["evidence"])
        self.assertEqual(result["papers"][0]["evidence"], [context])
        self.assertEqual(result["papers"][0]["findings"][0]["evidence"], context)
        self.assertNotIn("testing result satisfies", result["papers"][0]["findings"][0]["summary"])
        self.assertEqual(result["premortem_risks"], [])
        self.assertEqual(result["starter_code"]["risk_patches"], {})
        self.assertEqual(result["stats"]["contradictions_found"], 0)
        self.assertEqual(sum(f"Synthesis: {OPEN_RMSE_METHOD}." in warning for warning in result["warnings"]), 1)

    def test_wrong_dataset_legacy_directions_are_reopened(self):
        methods = ("test model", "verified named RMSE comparison", "named RMSE remains open")
        for provenance in ("pdf", "jats"):
            for method in methods:
                with self.subTest(provenance=provenance, method=method):
                    warning = f"Extraction: archived fixture. Synthesis: {method}."
                    saved = analysis([SOURCE_NOTE, warning], provenance)
                    (result,) = self.refresh(saved, FIGURE_AUDITS)
                    self.assert_reopened(saved, result)
                    self.assertEqual(result["warnings"], [SOURCE_NOTE, f"Extraction: archived fixture. Synthesis: {OPEN_RMSE_METHOD}."])
                    self.assertIn("Possible plotting artifact (87%)", result["synthesis_matrix"][0]["visual_audit_note"])
                    self.assertEqual(result["papers"][0]["figures"][0]["tm_audit"], AUDIT)
                    self.assertEqual(result["stats"]["figures_audited"], 1)
                    self.assertEqual(result["stats"]["anomalous_figures_flagged"], 1)

    def test_missing_or_incomplete_method_is_reopened_and_idempotent(self):
        for warnings in ([], [SOURCE_NOTE], [SOURCE_NOTE, "Extraction: incomplete provenance."]):
            with self.subTest(warnings=warnings):
                saved = analysis(warnings)
                first, second = self.refresh(saved, FIGURE_AUDITS, [])
                self.assert_reopened(saved, first)
                self.assertEqual(first["warnings"][:len(warnings)], warnings)
                self.assertEqual(first, second)

    def test_reopened_review_keeps_matrix_only_citations_as_context(self):
        saved = analysis([])
        matrix_only = Evidence.model_validate(citation("The study collected 2,287 samples.", "REFUTES"))
        saved.synthesis_matrix[0].evidence.append(matrix_only)

        (result,) = self.refresh(saved, [])

        self.assert_reopened(saved, result)
        self.assertIn({**matrix_only.model_dump(), "stance": "CONTEXT"}, result["synthesis_matrix"][0]["evidence"])

    def test_current_verified_and_open_pdf_xml_results_remain_intact(self):
        for provenance in ("pdf", "jats"):
            for has_measurement in (True, False):
                with self.subTest(provenance=provenance, has_measurement=has_measurement):
                    saved = analysis([SOURCE_NOTE], provenance)
                    paper = saved.papers[0]
                    item = Evidence.model_validate(citation(
                        "RF reported RMSE = 5.72 MPa on the testing dataset.", "CONTEXT", provenance,
                    ))
                    measurement = ScopedRmseMeasurement(item, Decimal("5.72"), "MPa", item) if has_measurement else None
                    request = named_rmse_request(HYPOTHESIS)
                    saved.papers = [qualify_rmse_paper(paper, HYPOTHESIS, request, measurement)]
                    rows, risks, _, method = synthesize_rmse(HYPOTHESIS, saved.papers, request)
                    self.assertEqual(method, VERIFIED_RMSE_METHOD if has_measurement else OPEN_RMSE_METHOD)
                    saved.synthesis_matrix, saved.premortem_risks = rows, risks
                    saved.warnings.append(f"Extraction: fixture. Synthesis: {method}.")
                    first, second = self.refresh(saved, FIGURE_AUDITS, [])
                    self.assertEqual(first, second)
                    row = first["synthesis_matrix"][0]
                    self.assertIn("Possible plotting artifact (87%)", row.pop("visual_audit_note"))
                    self.assertEqual(row, rows[0].model_dump(exclude={"visual_audit_note"}))
                    self.assertEqual(first["premortem_risks"], [risk.model_dump() for risk in risks])
                    self.assertEqual(first["warnings"], saved.warnings)

    def test_old_verified_label_requires_the_matching_saved_finding(self):
        for finding_present in (True, False):
            with self.subTest(finding_present=finding_present):
                saved = analysis([SOURCE_NOTE])
                item = Evidence.model_validate(citation("RF reported RMSE = 5.72 MPa on the testing dataset.", "CONTEXT"))
                measurement = ScopedRmseMeasurement(item, Decimal("5.72"), "MPa", item)
                request = named_rmse_request(HYPOTHESIS)
                paper = qualify_rmse_paper(saved.papers[0], HYPOTHESIS, request, measurement)
                rows, risks, _, method = synthesize_rmse(HYPOTHESIS, [paper], request)
                self.assertEqual(method, VERIFIED_RMSE_METHOD)
                saved.papers = [paper if finding_present else paper.model_copy(update={"findings": []})]
                saved.synthesis_matrix = [rows[0].model_copy(update={"status": "UNTESTED"})]
                saved.premortem_risks = risks
                saved.warnings.append(f"Extraction: fixture. Synthesis: {method}.")

                first, second = self.refresh(saved, FIGURE_AUDITS, [])
                self.assertEqual(first, second)
                row = first["synthesis_matrix"][0]
                expected = rows[0] if finding_present else saved.synthesis_matrix[0]
                self.assertIn("Possible plotting artifact (87%)", row.pop("visual_audit_note"))
                self.assertEqual(row, expected.model_dump(exclude={"visual_audit_note"}))
                self.assertEqual(first["premortem_risks"], [risk.model_dump() for risk in risks])
                self.assertEqual(first["warnings"], saved.warnings)
