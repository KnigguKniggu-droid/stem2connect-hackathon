import unittest

from pydantic import ValidationError

from backend.schemas import Evidence, Paper, TableMeasurement


MEASUREMENT = {
    "value": "87.0",
    "unit": "%",
    "metric_header": "Long Context Performance (%)",
    "row_header": "Models",
    "row_value": "GPT-4",
    "column_header": "64k",
}
ARXIV_VERSION = "2404.06654v1"
ARXIV_TABLE = f"https://arxiv.org/html/{ARXIV_VERSION}#S3.T3"


def table_evidence(url=ARXIV_TABLE, locator="Table 3", version=ARXIV_VERSION, **fields):
    measurement = {**MEASUREMENT, "arxiv_version": version}
    return Evidence(
        paper_id="ruler",
        source_badge="arXiv",
        quote="",
        url=url,
        locator=locator,
        table_measurement=measurement,
        **fields,
    )


class ArxivEvidenceTests(unittest.TestCase):
    def test_persists_exact_version_and_table_number(self):
        evidence = table_evidence()
        self.assertEqual(evidence.model_dump()["table_measurement"]["arxiv_version"], ARXIV_VERSION)
        self.assertEqual(Evidence.model_validate_json(evidence.model_dump_json()), evidence)
        appendix = table_evidence(
            url=f"https://arxiv.org/html/{ARXIV_VERSION}#A1.T4",
            locator="Appendix › Table 4",
        )
        self.assertEqual(appendix.table_measurement.arxiv_version, ARXIV_VERSION)

    def test_does_not_credit_wrong_source_version_or_table(self):
        for url, locator, version in (
            (ARXIV_TABLE, "Table 2", ARXIV_VERSION),
            (ARXIV_TABLE, "Figure 3", ARXIV_VERSION),
            (ARXIV_TABLE.replace("#S3.T3", "#S3.F3"), "Table 3", ARXIV_VERSION),
            (ARXIV_TABLE.replace("#S3.T3", "#S3.T4"), "Table 3", ARXIV_VERSION),
            (ARXIV_TABLE.replace("v1#", "v2#"), "Table 3", ARXIV_VERSION),
            (ARXIV_TABLE.replace("v1#", "#"), "Table 3", ARXIV_VERSION),
            (ARXIV_TABLE, "Table 3", None),
            (ARXIV_TABLE, "Table 3", "2404.06654v0"),
            (ARXIV_TABLE.replace("arxiv.org", "arxiv.org.example"), "Table 3", ARXIV_VERSION),
            (ARXIV_TABLE.replace("arxiv.org", "www.arxiv.org"), "Table 3", ARXIV_VERSION),
            (ARXIV_TABLE.replace("arxiv.org", "someone@arxiv.org"), "Table 3", ARXIV_VERSION),
            (ARXIV_TABLE.replace("arxiv.org", "arxiv.org:443"), "Table 3", ARXIV_VERSION),
            (ARXIV_TABLE.replace("#", "?token=example#"), "Table 3", ARXIV_VERSION),
            (ARXIV_TABLE.replace("https://", "http://"), "Table 3", ARXIV_VERSION),
        ):
            with self.subTest(url=url, locator=locator, version=version), self.assertRaises(ValidationError):
                table_evidence(url=url, locator=locator, version=version)

    def test_table_measurement_stays_separate_from_source_text(self):
        with self.assertRaises(ValidationError):
            table_evidence(verified=True)
        with self.assertRaises(ValidationError):
            table_evidence(page=6)
        with self.assertRaises(ValidationError):
            TableMeasurement(**{**MEASUREMENT, "row_value": " "}, arxiv_version=ARXIV_VERSION)

    def test_pmc_measurement_retains_original_wire_contract(self):
        pmc = table_evidence(
            url="https://pmc.ncbi.nlm.nih.gov/articles/PMC123/#sensors-t003",
            locator="Results › Table 3",
            version=None,
        )
        self.assertEqual(pmc.model_dump()["table_measurement"], MEASUREMENT)
        with self.assertRaises(ValidationError):
            table_evidence(url=pmc.url, locator=pmc.locator)

    def test_paper_version_is_optional_for_legacy_cache(self):
        paper = Paper(paper_id="ruler", title="RULER", sources=["arXiv"])
        self.assertNotIn("arxiv_version", paper.model_dump())
        edition = Paper(**paper.model_dump(), arxiv_version=ARXIV_VERSION)
        self.assertEqual(Paper.model_validate_json(edition.model_dump_json()).arxiv_version, ARXIV_VERSION)
        with self.assertRaises(ValidationError):
            Paper(**paper.model_dump(), arxiv_version="2404.06654")


if __name__ == "__main__":
    unittest.main()
