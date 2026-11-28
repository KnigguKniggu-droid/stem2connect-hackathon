import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from backend import main
from backend.pipeline import OPEN_PERCENTAGE_METHOD, VERIFIED_PERCENTAGE_METHOD, synthesize
from backend.schemas import AnalysisResponse, Evidence, MatrixRow, Paper, PaperFinding, Risk, StarterCode


DOI = "10.3390/s24092736"
PAPER_ID = "concrete-study"
QUERY_ID = "e" * 32
ABSTRACT = "The method detected cracks as narrow as 0.1 mm with a probability of 94%."
RESULT = "By using a k value of 2.5, the probability of detecting cracks that have a width of 0.1 mm is 97%."


def hypothesis(setting, threshold):
    return (f"In study {DOI}, was the probability of detecting 0.1 mm concrete cracks using "
            f"median absolute deviation at k = {setting} below {threshold} percent?")


def document():
    return {
        "paper_id": PAPER_ID, "title": "Concrete crack detection with median absolute deviation",
        "doi": DOI, "sources": ["Publisher PDF"], "fulltext_format": "pdf",
        "pdf_url": "https://example.org/concrete.pdf",
        "pages": [{"page": 1, "locator": "PDF page 1", "text": f"Abstract: {ABSTRACT}"},
                  {"page": 11, "locator": "PDF page 11", "text": RESULT}],
    }


def legacy_result():
    claim = "The abstract confirms detection at the requested setting."
    wrong = Evidence(
        paper_id=PAPER_ID, source_badge="Publisher PDF", stance="SUPPORTS", quote=ABSTRACT,
        page=1, locator="PDF page 1", url="https://example.org/concrete.pdf#page=1", verified=True,
    )
    paper = Paper(
        paper_id=PAPER_ID, title="Concrete crack detection", doi=DOI, sources=["Publisher PDF"],
        evidence=[wrong], findings=[PaperFinding(kind="CLAIM", summary=claim, evidence=wrong)],
        figures=[{"figure_id": "plot", "image_url": "/figure.png"}],
    )
    return AnalysisResponse(
        query_id=QUERY_ID, hypothesis=hypothesis("2.9", 95), domain="Civil engineering",
        stats={"papers_analyzed": 1, "contradictions_found": 1}, papers=[paper],
        synthesis_matrix=[MatrixRow(dimension="Legacy claim", status="SINGLE_STUDY",
                                    consensus_summary=claim, evidence=[wrong])],
        premortem_risks=[Risk(risk_id="RISK_01", severity="HIGH", title="Old plan",
                             description=claim, mitigation="Use the old setting.", evidence=[wrong])],
        starter_code=StarterCode(filename="old.py", base_code="", risk_patches={"RISK_01": "pass"}),
        warnings=["Source excerpt is available.", "Extraction: fixture. Synthesis: old language model."],
    )


class NamedPercentageAbstentionTests(unittest.TestCase):
    def assert_unresolved(self, result):
        self.assertEqual(len(result["synthesis_matrix"]), 1)
        row = result["synthesis_matrix"][0]
        self.assertEqual(row["status"], "UNTESTED")
        self.assertIn("unresolved at the stated study conditions", row["consensus_summary"])
        self.assertEqual([entry["quote"] for entry in row["evidence"]], [ABSTRACT])
        self.assertEqual(row["evidence"][0]["stance"], "CONTEXT")
        self.assertTrue(row["evidence"][0]["verified"])
        self.assertEqual(result["papers"][0]["evidence"], row["evidence"])
        self.assertEqual(result["papers"][0]["findings"], [])
        self.assertEqual(result["premortem_risks"], [])
        self.assertEqual(result["starter_code"]["risk_patches"], {})
        self.assertEqual(result["stats"]["contradictions_found"], 0)
        self.assertTrue(any(f"Synthesis: {OPEN_PERCENTAGE_METHOD}." in note for note in result["warnings"]))

    def test_live_adjacent_scopes_never_inherit_the_abstract_direction(self):
        language_model = AsyncMock(return_value=({"passages": [{
            "excerpt_id": 1, "stance": "SUPPORTS", "kind": "CLAIM", "summary": "The abstract answers the claim.",
        }]}, "offline extractor"))
        with (
            TemporaryDirectory() as directory,
            patch.object(main, "CACHE", Path(directory)),
            patch("backend.pipeline._queries", AsyncMock(return_value=(["one", "two"], "offline"))),
            patch("backend.pipeline.search_papers", AsyncMock(return_value=([{"doi": DOI}], []))),
            patch("backend.pipeline.load_paper", AsyncMock(return_value=document())),
            patch("backend.pipeline._candidate_excerpts",
                  return_value=[{"excerpt_id": 1, "quote": ABSTRACT, "locator": "PDF page 1"}]),
            patch("backend.pipeline.json_response", language_model),
            TestClient(main.app) as client,
        ):
            for setting, threshold in (("3.5", 70), ("2.9", 95), ("2.5", 95)):
                with self.subTest(setting=setting):
                    response = client.post("/api/analyze", json={"hypothesis": hypothesis(setting, threshold)})
                    self.assertEqual(response.status_code, 200, response.text)
                    result = response.json()
                    refreshed = client.post("/api/synthesize", json={"query_id": result["query_id"], "figure_audits": []})
                    self.assertEqual(refreshed.json(), result, refreshed.text)
                    if setting == "2.5":
                        row, = result["synthesis_matrix"]
                        self.assertEqual(row["status"], "SINGLE_STUDY")
                        item, = row["evidence"]
                        self.assertEqual((item["stance"], item["quote"], item["page"]), ("REFUTES", RESULT, 11))
                        self.assertTrue(any(VERIFIED_PERCENTAGE_METHOD in note for note in result["warnings"]))
                    else:
                        self.assert_unresolved(result)
            self.assertEqual([call.args[0] for call in language_model.await_args_list], ["extractor"] * 3)

    def test_legacy_refresh_reopens_and_saves_once_without_model_retry(self):
        audit = {"paper_id": PAPER_ID, "figure_id": "plot", "predicted_class": "Trend",
                 "confidence": 0.82, "is_anomalous": False}
        with (
            TemporaryDirectory() as directory,
            patch.object(main, "CACHE", Path(directory)),
            patch.object(main, "synthesize", new_callable=AsyncMock) as model_retry,
            TestClient(main.app) as client,
        ):
            main.save(legacy_result())
            first = client.post("/api/synthesize", json={"query_id": QUERY_ID, "figure_audits": [audit]})
            second = client.post("/api/synthesize", json={"query_id": QUERY_ID, "figure_audits": []})
            self.assertEqual(first.status_code, 200, first.text)
            self.assertEqual(first.json(), second.json())
            result = first.json()
            self.assert_unresolved(result)
            self.assertEqual(result["warnings"][0], "Source excerpt is available.")
            self.assertEqual(result["stats"]["figures_audited"], 1)
            self.assertIn("Trend (82%)", result["synthesis_matrix"][0]["visual_audit_note"])
            model_retry.assert_not_awaited()


class UnrecognizedQuestionTests(unittest.IsolatedAsyncioTestCase):
    async def test_unrecognized_question_keeps_generic_synthesis(self):
        language_model = AsyncMock(return_value=({"rows": [], "risks": []}, "offline model"))
        with patch("backend.pipeline.json_response", language_model):
            _, _, _, method = await synthesize("How well does the concrete crack detection method work?",
                                               legacy_result().papers)
        language_model.assert_awaited_once()
        self.assertTrue(method.startswith("offline model"))
