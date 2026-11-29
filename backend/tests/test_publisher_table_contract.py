import unittest

from pydantic import ValidationError

from backend.schemas import Evidence, TableMeasurement


MEASUREMENT = {
    "value": "-0.07",
    "unit": "m/s",
    "metric_header": "Wind speed bias [m s−1]",
    "row_header": "Altitude [m]",
    "row_value": "62",
    "column_header": "With PE",
    "publisher_table": "wes-lg-table-5",
    "ci95_half_width": "0.04",
}

EVIDENCE = {
    "paper_id": "doi:10.5194/wes-11-3273-2026",
    "source_badge": "Wind Energy Science",
    "stance": "REFUTES",
    "quote": "",
    "url": "https://wes.copernicus.org/articles/11/3273/2026/#Ch1.T5",
    "locator": "Table 5",
    "table_measurement": MEASUREMENT,
}


class PublisherTableContractTests(unittest.TestCase):
    def test_persists_signed_value_and_separate_interval(self):
        actual = Evidence.model_validate(EVIDENCE)
        self.assertEqual(actual.model_dump()["table_measurement"], MEASUREMENT)
        self.assertEqual(Evidence.model_validate_json(actual.model_dump_json()), actual)
        width_omitted = TableMeasurement.model_validate({**MEASUREMENT, "ci95_half_width": None})
        self.assertNotIn("ci95_half_width", width_omitted.model_dump())
        zero_width = TableMeasurement.model_validate({**MEASUREMENT, "ci95_half_width": "0"})
        self.assertEqual(zero_width.ci95_half_width, "0")

    def test_rejects_mismatched_sources_and_injected_links(self):
        for overrides in (
            {"paper_id": "doi:10.5194/wes-9-495-2024"},
            {"locator": "Table D2"},
            {"url": "https://wes.copernicus.org/articles/11/3273/2026/#T5"},
            {"url": EVIDENCE["url"].replace("#", "?unexpected=1#")},
            {"url": EVIDENCE["url"].replace("copernicus.org", "copernicus.org.example")},
            {"url": EVIDENCE["url"].replace("https://", "https://other@")},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ValidationError):
                Evidence.model_validate({**EVIDENCE, **overrides})

    def test_rejects_publisher_fields_on_other_measurement_types(self):
        for overrides in (
            {"publisher_table": "__proto__"},
            {"unit": "%"},
            {"unit": "°", "publisher_table": "wes-wake-table-d2"},
            {"publisher_table": None, "ci95_half_width": None},
            {"unit": "%", "publisher_table": None},
            {"arxiv_version": "2404.06654v1"},
            {"ci95_half_width": "-0.04"},
            {"ci95_half_width": "+0.04"},
            {"ci95_half_width": "0.04\n"},
            {"ci95_half_width": "0.01–0.04"},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ValidationError):
                TableMeasurement.model_validate({**MEASUREMENT, **overrides})

    def test_rejects_mixed_evidence_types(self):
        computation = {
            "hits": 1, "measurements": 2, "row_header": "row", "row_value": "1",
            "column_header": "hits", "denominator_header": "total",
        }
        for overrides in (
            {"quote": "publisher excerpt"},
            {"verified": True},
            {"page": 5},
            {"citation_summary": "publisher summary"},
            {"table_computation": computation},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ValidationError):
                Evidence.model_validate({**EVIDENCE, **overrides})
