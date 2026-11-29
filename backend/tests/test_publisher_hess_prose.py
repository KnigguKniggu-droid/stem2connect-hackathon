import unittest

from backend import publisher_hess_prose as hess


_FIELD_ANCHOR = "Ch1.S3.SS3.SSS2"
_SATELLITE_ANCHOR = "Ch1.S3.SS3.SSS1"
_FIELD_LOCATOR = "Results › Soil-Moisture Estimation Performance › Field-Scale Soil-Moisture-In-Situ Evaluation"
_SATELLITE_LOCATOR = "Results › Soil-Moisture Estimation Performance › Calibration-Scale Soil-Moisture (Satellite)"
_FIELD_SCOPE = "Independent field-scale evaluation using in-situ soil- moisture measurements (0–120 mm)"
_FIELD_RESULT = (
    "The multi-objective calibrated model reduced RMSE from 0.65 m3 m−3 in the streamflow calibration "
    "to 0.12 m3 m−3 and reduced PBIAS further."
)
_FIELD_TEXT = f"{_FIELD_SCOPE} covered the composite layer. {_FIELD_RESULT}"
_SATELLITE_TEXT = (
    "When evaluated against the bias corrected downscaled soil-moisture calibration target, the streamflow "
    "calibration gave an RMSE of 0.65 m3 m−3. The multi-objective calibration produced similar RMSE "
    "(0.32 m3 m−3) and R2 improved."
)
_INTRO = f"In DOI {hess.DOI}, was the multi-objective model's soil-moisture RMSE"
_FIELD_QUERY = f"{_INTRO} below 0.15 m³/m³ when evaluated against 0–120 mm field-scale in-situ measurements?"
_SATELLITE_QUERY = f"{_INTRO} below 0.15 m³/m³ against the bias-corrected downscaled satellite calibration target?"


def _document(field: str = _FIELD_TEXT, satellite: str = _SATELLITE_TEXT) -> dict:
    return {
        "doi": hess.DOI,
        "pages": [
            {"text": field, "source_url": f"{hess.ARTICLE}#{_FIELD_ANCHOR}", "locator": _FIELD_LOCATOR},
            {"text": satellite, "source_url": f"{hess.ARTICLE}#{_SATELLITE_ANCHOR}", "locator": _SATELLITE_LOCATOR},
        ],
    }


class HessPublisherProseTests(unittest.TestCase):
    def test_field_and_satellite_read_distinct_values_and_return_literal_spans(self):
        document = _document()
        for question, expected, observed, anchor, page in (
            (_FIELD_QUERY, "SUPPORTS", "0.12", _FIELD_ANCHOR, document["pages"][0]),
            (_SATELLITE_QUERY, "REFUTES", "0.32", _SATELLITE_ANCHOR, document["pages"][1]),
        ):
            with self.subTest(question=question):
                result = hess.resolve(question, document)
                self.assertEqual(result.stance, expected)
                self.assertIn(f"{observed} m³/m³", result.summary)
                self.assertEqual(len(result.excerpts), 2)
                for span in result.excerpts:
                    self.assertIn(span.quote, page["text"])
                    self.assertEqual((span.anchor, span.locator), (anchor, page["locator"]))
                    self.assertGreaterEqual(len(span.quote), 26)
                    self.assertLessEqual(len(span.quote.split()), 25)

    def test_field_depths_must_match_both_endpoints(self):
        result = hess.resolve(_FIELD_QUERY.replace("0–120", "60–120"), _document())
        self.assertIsNone(result.stance)
        self.assertEqual([span.quote for span in result.excerpts], [_FIELD_SCOPE])
        self.assertIn("does not establish a separate result", result.summary)

    def test_threshold_semantics_and_context_before_threshold(self):
        question = (
            f"According to https://doi.org/{hess.DOI}, the soil moisture root-mean-square-error of the "
            "multi-objective calibrated model for the 0 to 120 mm field composite was at most 0.12 m3/m3."
        )
        self.assertTrue(hess.should_route(question))
        self.assertEqual(hess.resolve(question, _document()).stance, "SUPPORTS")
        self.assertEqual(hess.resolve(question.replace("at most", "below"), _document()).stance, "REFUTES")
        self.assertEqual(hess.resolve(question.replace("0.12", "−0.12"), _document()).stance, "REFUTES")

    def test_unrecognized_questions_do_not_create_directional_evidence(self):
        for query in (
            _FIELD_QUERY.replace("multi-objective model", "streamflow model"),
            _FIELD_QUERY.replace("m³/m³", "m³/s"),
            _FIELD_QUERY.replace("measurements?", "measurements and at the satellite calibration target?"),
            _FIELD_QUERY.replace("against 0–120 mm field-scale in-situ measurements", ""),
            _SATELLITE_QUERY.replace("bias-corrected downscaled satellite calibration target", "raw satellite observations"),
        ):
            with self.subTest(query=query):
                self.assertIsNone(hess.resolve(query, _document()).stance)
        self.assertFalse(hess.should_route("Compare precipitation observations and runoff."))

    def test_field_cannot_bind_wrong_source_or_context(self):
        for field_text in (
            _FIELD_TEXT.replace(_FIELD_SCOPE, "The remote model input was included"),
            _FIELD_TEXT.replace("0.12 m3 m−3", "0.12 m3 s−1"),
            _FIELD_TEXT.replace("The multi-objective calibrated model", "The streamflow calibrated model"),
            _FIELD_TEXT.replace("layer. The", "layer.\n\nThe"),
            _FIELD_TEXT.replace("layer. The", "layer. For the satellite comparison, the data changed. The"),
            _FIELD_TEXT.replace("layer. The", "layer. A separate 60–120 mm interval was evaluated. The"),
            f"{_FIELD_TEXT} {_FIELD_RESULT}",
        ):
            with self.subTest(field_text=field_text):
                self.assertIsNone(hess.resolve(_FIELD_QUERY, _document(field=field_text)).stance)
        document = _document()
        document["pages"][0]["source_url"] = f"{hess.ARTICLE}#{_SATELLITE_ANCHOR}"
        self.assertIsNone(hess.resolve(_FIELD_QUERY, document).stance)
        document = _document()
        document["doi"] = "10.5194/hess-30-1234-2026"
        self.assertIsNone(hess.resolve(_FIELD_QUERY, document).stance)


if __name__ == "__main__":
    unittest.main()
