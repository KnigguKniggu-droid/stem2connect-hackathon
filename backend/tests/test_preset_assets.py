import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import app
from backend.schemas import AnalysisResponse

BACKEND = Path(__file__).resolve().parents[1]


class PresetAssetTests(unittest.TestCase):
    def test_catalog_hypotheses_match_named_preset_analyses(self):
        client = TestClient(app)
        catalog = client.get("/api/presets").json()["presets"]
        self.assertEqual([item["id"] for item in catalog], ["long-context", "quantization", "maize-irrigation"])
        for item in catalog:
            preset_id = item["id"]
            with self.subTest(preset=preset_id):
                response = client.get(f"/api/presets/{preset_id}")
                self.assertEqual(response.status_code, 200)
                result = response.json()
                self.assertEqual(result["hypothesis"], item["hypothesis"])
                self.assertEqual(result["query_id"], f"preset-{preset_id}")
                self.assertEqual(result["mode"], "preset")

    def test_maize_preset_distinguishes_measured_outcomes_and_starter(self):
        response = TestClient(app).get("/api/presets/maize-irrigation")
        self.assertEqual(response.status_code, 200)
        preset = AnalysisResponse.model_validate(response.json())
        self.assertEqual(len(preset.papers), 4)
        self.assertTrue(any(row.status == "UNTESTED" for row in preset.synthesis_matrix))
        self.assertTrue(all(
            source.verified and source.url.endswith(f"#page={source.page}")
            for row in preset.synthesis_matrix for source in row.evidence
        ))
        self.assertIn("synthetic", preset.starter_code.base_code.lower())
        self.assertEqual(preset.starter_code.risk_patches, {})

    def test_curated_comparisons_keep_their_citations_and_chart_assets(self):
        for name in ("long-context", "quantization"):
            with self.subTest(preset=name):
                preset = AnalysisResponse.model_validate_json(
                    (BACKEND / "presets" / f"{name}.json").read_text(encoding="utf-8")
                )
                paper_ids = {paper.paper_id for paper in preset.papers}
                self.assertGreaterEqual(len(paper_ids), 4)
                self.assertTrue(any(
                    row.status == "CONFOUNDED"
                    and len({source.paper_id for source in row.evidence if source.verified}) >= 2
                    for row in preset.synthesis_matrix
                ))
                citations = [
                    *[source for row in preset.synthesis_matrix for source in row.evidence],
                    *[source for risk in preset.premortem_risks for source in risk.evidence],
                ]
                self.assertTrue(any((source.page or 0) > 1 for source in citations))
                for source in citations:
                    self.assertIn(source.paper_id, paper_ids)
                    if source.citation_summary:
                        self.assertEqual(name, "quantization")
                        self.assertFalse(source.verified)
                        self.assertEqual(source.quote, "")
                    else:
                        self.assertTrue(source.verified)
                        self.assertTrue(source.quote.strip())
                    self.assertEqual(source.locator, f"PDF page {source.page}")
                    self.assertTrue(source.url.endswith(f"#page={source.page}"))

                figures = [figure for paper in preset.papers for figure in paper.figures]
                self.assertGreaterEqual(len(figures), 3)
                for figure in figures:
                    self.assertIsNotNone(figure.page)
                    self.assertTrue(figure.caption.startswith("Original redraw"))
                    self.assertTrue(figure.image_url.startswith("/static/presets/"))
                    image = BACKEND / figure.image_url.lstrip("/")
                    self.assertTrue(image.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
