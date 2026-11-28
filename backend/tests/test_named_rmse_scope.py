import asyncio
import json
import unittest
from unittest.mock import patch

from backend import pipeline
from backend.rmse_pdf_retrieval import named_rmse_request
from backend.rmse_review import OPEN_RMSE_METHOD, VERIFIED_RMSE_METHOD


class NamedRmseScopeTests(unittest.IsolatedAsyncioTestCase):
    async def test_named_threshold_checks_the_source_setting_before_arithmetic(self):
        doi = "10.5555/coastal-radar"
        document = {
            "doi": doi,
            "paper_id": doi,
            "title": "Elevation measurements",
            "url": f"https://doi.org/{doi}",
            "pdf_url": "https://example.org/elevation.pdf",
            "sources": ["Publisher"],
            "fulltext_format": "pdf",
            "pages": [{
                "page": 1,
                "locator": "PDF page 1",
                "text": "The coastal radar measured low tide elevation (RMSE = 2.0 mm).",
            }],
        }

        async def misleading_model(role, wire):
            self.assertEqual(role, "extractor")
            prompt = json.loads(wire)
            passage = {"excerpt_id": prompt.get("scoped_rmse_excerpt_id", 1), "stance": "SUPPORTS",
                       "kind": "CLAIM", "summary": "This proves the requested threshold."}
            return {"passages": [passage]}, "test model"

        measured = document["pages"][0]["text"]
        for source, setting, threshold, method, expected in (
            (measured, "low tide", "1", VERIFIED_RMSE_METHOD, "REFUTES"),
            (measured, "low tide", "3", VERIFIED_RMSE_METHOD, "SUPPORTS"),
            (measured, "high tide", "1", OPEN_RMSE_METHOD, "CONTEXT"),
            (measured, "low tide", "2.01", OPEN_RMSE_METHOD, "CONTEXT"),
            ("The coastal radar mapped shorelines while lidar measured low tide (RMSE = 2.0 mm).",
             "low tide", "1", OPEN_RMSE_METHOD, "CONTEXT"),
            ("The coastal radar measured high tide (RMSE = 2.0 mm), whereas low tide required a separate instrument.",
             "low tide", "1", OPEN_RMSE_METHOD, "CONTEXT"),
            ("Meanwhile, during low tide, the coastal radar reported RMSE = 2.0 mm, MAE = 1.5 mm.",
             "low tide", "1", VERIFIED_RMSE_METHOD, "REFUTES"),
            ("In addition, the coastal radar reported RMSE = 2.0 mm, MAE = 1.5 mm for low tide.",
             "low tide", "1", VERIFIED_RMSE_METHOD, "REFUTES"),
            ("The coastal radar at high tide reported RMSE = 2.0 mm, MAE = 1.5 mm for low tide.",
             "low tide", "1", OPEN_RMSE_METHOD, "CONTEXT"),
            ("Based on low tide readings, the coastal radar reported a root mean square error (RMSE) of 2.0 mm.",
             "low tide", "1", VERIFIED_RMSE_METHOD, "REFUTES"),
        ):
            with self.subTest(source=source, setting=setting, threshold=threshold):
                document["pages"][0]["text"] = source
                question = f"In study {doi}, did coastal radar report an RMSE below {threshold} mm for {setting}?"
                with patch.object(pipeline, "json_response", side_effect=misleading_model):
                    paper, _ = await pipeline._extract(document, question, asyncio.Semaphore(1))
                    rows, risks, controls, observed = await pipeline.synthesize(question, [paper])
                self.assertEqual(observed, method)
                self.assertEqual(rows[0].evidence[0].stance, expected)
                self.assertEqual(rows[0].status, "UNTESTED" if expected == "CONTEXT" else "SINGLE_STUDY")
                self.assertEqual(rows[0].evidence[0].url, "https://example.org/elevation.pdf#page=1")
                self.assertEqual(len(risks), int(method == VERIFIED_RMSE_METHOD))
                self.assertFalse(controls)
                self.assertNotIn("_verified_rmse", paper.model_dump_json())

    async def test_named_threshold_rejects_borrowed_measurements_and_opposite_cutoffs(self):
        doi = "10.5555/scope-ownership"
        cases = (
            ("RF", "5 MPa", "the training dataset",
             "The RF model trained on the training dataset reported RMSE = 2.0 MPa for the testing dataset."),
            ("RF", "5 MPa", "the testing dataset",
             "For the testing dataset, RF records MAE = 4.29 MPa using the training dataset's reported RMSE = 3.14 MPa."),
            ("coastal radar", "1 mm", "the summer window",
             "During the summer window, the coastal radar subtracted the winter window RMSE = 0.70 mm from the current metric."),
            ("coastal radar", "1 mm", "North pier",
             'The coastal radar cited the lidar result "North pier RMSE = 0.70 mm" in its report.'),
            ("coastal radar", "1 mm", "extreme hourly flood stage above 5 mm",
             "The upper threshold for hourly flood stage was 5 mm. In this verification, only events below that threshold counted as extreme hourly flood stage. The coastal radar observed large fluctuations (RMSE = 0.70 mm)."),
            ("coastal radar", "1 mm", "extreme hourly flood stage above 5 mm",
             "The threshold for hourly flood stage was 5 mm. In this verification, only events below that threshold counted as extreme hourly flood stage. The coastal radar observed large fluctuations (RMSE = 0.70 mm)."),
        )

        async def empty_model(role, _):
            self.assertEqual(role, "extractor")
            return {"passages": []}, "test model"

        for subject, threshold, setting, source in cases:
            with self.subTest(source=source):
                document = {
                    "doi": doi, "paper_id": doi, "title": "Measurement report",
                    "url": f"https://doi.org/{doi}", "pdf_url": "https://example.org/measurement.pdf",
                    "sources": ["Publisher"], "fulltext_format": "pdf",
                    "pages": [{"page": 1, "locator": "PDF page 1", "text": source}],
                }
                question = f"In study {doi}, did {subject} report an RMSE below {threshold} for {setting}?"
                with patch.object(pipeline, "json_response", side_effect=empty_model):
                    paper, _ = await pipeline._extract(document, question, asyncio.Semaphore(1))
                    rows, risks, controls, method = await pipeline.synthesize(question, [paper])
                self.assertEqual(method, OPEN_RMSE_METHOD)
                self.assertTrue(all(item.stance == "CONTEXT" for item in rows[0].evidence))
                self.assertFalse(risks)
                self.assertFalse(controls)

    def test_two_letter_method_name_is_a_named_measurement_question(self):
        request = named_rmse_request("In study 10.5555/method, did RF report an RMSE below 5 MPa for the testing dataset?")
        self.assertIsNotNone(request)
        self.assertEqual(request.subject, "RF")
