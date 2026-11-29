import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend import main, parser
from backend.pipeline import synthesize
from backend.schemas import Evidence, MatrixRow, Paper
from backend.tests.test_structured_percentage_table import ARTICLE, WIDTH_ARTICLE, width_question


DOI = "10.1234/example"
PMCID = "PMC321"
VERSION = f"{PMCID}.2"
PDF = f"{parser.PMC_BUCKET}{VERSION}/{VERSION}.pdf"
XML = f"{parser.PMC_BUCKET}{VERSION}/{VERSION}.xml"
TABLE_LINK = f"https://pmc.ncbi.nlm.nih.gov/articles/{PMCID}/#detection-counts"
PAPER = {
    "paper_id": "concrete-study", "title": "Concrete crack detection with median absolute deviation",
    "doi": DOI, "pmc_id": PMCID, "sources": ["NIH/PMC"],
}
METADATA = {
    "pmcid": PMCID, "doi": DOI, "version_id": VERSION, "is_pmc_openaccess": True,
    "pdf_url": f"s3://pmc-oa-opendata/{VERSION}/{VERSION}.pdf",
    "xml_url": f"s3://pmc-oa-opendata/{VERSION}/{VERSION}.xml",
}
FIGURE = {"figure_id": "plot", "image_url": "/figure.png"}
WRONG_SCOPE = "The method detected cracks as narrow as 0.2 mm with a probability of 90%."
PROSE = "By using a q value of 7.0, the probability of detecting cracks that have a width of 0.2 mm is 97%."
COMPUTATION = {
    "hits": 19, "measurements": 30, "row_header": "a (mm)", "row_value": "0.2",
    "column_header": "q = 7.0", "denominator_header": "n",
}


def question(parameter="7", threshold=64):
    return (f"In study {DOI}, was the probability of detecting 0.20 mm concrete cracks using "
            f"median absolute deviation at q = {parameter} below {threshold} percent?")


def evidence(**changes):
    fields = {
        "paper_id": PAPER["paper_id"], "source_badge": "PMC open-access table", "stance": "SUPPORTS", "quote": "",
        "locator": "3.2. Probability of Detection › Table 4", "url": TABLE_LINK, "table_computation": COMPUTATION,
    }
    return Evidence(**(fields | changes))


class ProductionTableAnalysisTests(unittest.TestCase):
    def run_analysis(self, hypothesis, *, source_xml=ARTICLE, page=WRONG_SCOPE, with_pdf=True, refresh=False,
                     metadata=None, redirect=False, fail_xml=False, with_pdf_figures=True):
        metadata = (METADATA if with_pdf else METADATA | {"pdf_url": None}) if metadata is None else metadata
        parsed = {
            "pages": [{"page": 11, "locator": "PDF page 11", "text": page}],
            "figures": [FIGURE] if with_pdf_figures else [], "fulltext_format": "pdf",
        }

        async def source(_client, url, _limit):
            if url == PDF:
                return b"%PDF test", PDF
            self.assertEqual(url, XML)
            if fail_xml:
                raise TimeoutError("Simulated unavailable JATS")
            return source_xml.encode(), XML + "-redirect" if redirect else XML

        with (
            TemporaryDirectory() as directory,
            patch.object(main, "CACHE", Path(directory)),
            patch("backend.pipeline._queries", AsyncMock(return_value=(["one", "two"], "offline"))),
            patch("backend.pipeline.search_papers", AsyncMock(return_value=([PAPER], []))),
            patch("backend.pipeline.json_response", AsyncMock(return_value=({}, "offline extractor"))) as model,
            patch.object(parser, "_pmc_assets", AsyncMock(return_value=metadata)) as lookup,
            patch.object(parser, "_download", side_effect=source) as download,
            patch.object(parser, "parse_pdf", return_value=parsed),
            TestClient(main.app) as client,
        ):
            response = client.post("/api/analyze", json={"hypothesis": hypothesis})
            self.assertEqual(response.status_code, 200, response.text)
            result = response.json()
            lookup.assert_awaited_once()
            self.assertEqual([call.args[0] for call in model.await_args_list], ["extractor"])
            if refresh:
                flag = {"paper_id": PAPER["paper_id"], "figure_id": FIGURE["figure_id"],
                        "predicted_class": "Trend", "confidence": 0.82, "is_anomalous": False}
                cached = client.post("/api/synthesize", json={"query_id": result["query_id"], "figure_audits": [flag]})
                self.assertEqual(cached.status_code, 200, cached.text)
                updated = cached.json()
                self.assertEqual(updated["synthesis_matrix"][0]["evidence"], result["synthesis_matrix"][0]["evidence"])
                self.assertEqual(updated["synthesis_matrix"][0]["status"], result["synthesis_matrix"][0]["status"])
                self.assertEqual(updated["papers"][0]["findings"], result["papers"][0]["findings"])
                self.assertEqual(updated["stats"]["figures_audited"], 1)
                self.assertIn("Trend (82%)", updated["synthesis_matrix"][0]["visual_audit_note"])
                self.assertEqual(model.await_count, 1)
            return result, [call.args[1] for call in download.await_args_list]

    def test_table_fallback_emits_computed_evidence_and_survives_a_figure_refresh(self):
        result, downloads = self.run_analysis(question(), refresh=True)
        self.assertEqual(downloads, [PDF, XML])
        row, = result["synthesis_matrix"]
        self.assertEqual(row["status"], "SINGLE_STUDY")
        item, = row["evidence"]
        self.assertEqual(item, evidence().model_dump())
        self.assertEqual(result["papers"][0]["findings"][0]["evidence"], item)
        self.assertIn("19 detections in 30 measurements", row["consensus_summary"])
        self.assertIn("63.3%", row["consensus_summary"])
        self.assertEqual(result["premortem_risks"][0]["evidence"][0]["stance"], "CONTEXT")
        self.assertEqual(result["starter_code"]["risk_patches"], {})

    def test_matching_prose_is_preferred_and_skips_the_xml_fallback(self):
        result, downloads = self.run_analysis(question(threshold=95), page=PROSE)
        self.assertEqual(downloads, [PDF])
        row, = result["synthesis_matrix"]
        self.assertEqual(row["status"], "SINGLE_STUDY")
        item, = row["evidence"]
        self.assertEqual((item["quote"], item["verified"], item["stance"], item["page"]), (PROSE, True, "REFUTES", 11))
        self.assertNotIn("table_computation", item)

    def test_reported_width_error_stays_a_table_cell_across_saved_figure_refresh(self):
        result, downloads = self.run_analysis(width_question(), source_xml=WIDTH_ARTICLE, refresh=True)
        self.assertEqual(downloads, [PDF, XML])
        row, = result["synthesis_matrix"]
        self.assertEqual(row["status"], "SINGLE_STUDY")
        item, = row["evidence"]
        self.assertEqual((item["quote"], item["verified"], item["stance"]), ("", False, "REFUTES"))
        self.assertNotIn("table_computation", item)
        self.assertEqual(item["table_measurement"], {
            "value": "193", "unit": "%", "metric_header": "Mean Error (%)",
            "row_header": "Crack Width (mm)", "row_value": "0.1", "column_header": "q = 7.0",
        })
        self.assertEqual(item["url"], f"https://pmc.ncbi.nlm.nih.gov/articles/{PMCID}/#width-errors")
        self.assertIn("mean width estimation error of 193%", row["consensus_summary"])

    def test_jats_loaded_for_primary_text_or_figures_is_reused(self):
        for options, expected in (({"with_pdf": False}, [XML]), ({"with_pdf_figures": False}, [PDF, XML])):
            with self.subTest(options=options):
                result, downloads = self.run_analysis(question(), **options)
                self.assertEqual(downloads, expected)
                self.assertEqual(result["synthesis_matrix"][0]["evidence"][0]["table_computation"], COMPUTATION)

    def test_missing_setting_mismatched_article_and_unavailable_xml_abstain(self):
        cases = (
            (question("5"), {}, [PDF, XML]),
            (question(), {"source_xml": ARTICLE.replace(VERSION, f"{PMCID}.3")}, [PDF, XML]),
            (question(), {"source_xml": ARTICLE.replace(DOI, "10.1234/another")}, [PDF, XML]),
            (question(), {"redirect": True}, [PDF, XML]),
            (question(), {"fail_xml": True}, [PDF, XML]),
            (question(), {"metadata": METADATA | {"is_pmc_openaccess": False}}, [PDF]),
        )
        for hypothesis, options, expected in cases:
            with self.subTest(hypothesis=hypothesis, options=list(options)):
                result, downloads = self.run_analysis(hypothesis, **options)
                self.assertEqual(downloads, expected)
                row, = result["synthesis_matrix"]
                self.assertEqual(row["status"], "UNTESTED")
                self.assertTrue(all(item["stance"] == "CONTEXT" and "table_computation" not in item for item in row["evidence"]))


class TableEvidenceSchemaTests(unittest.IsolatedAsyncioTestCase):
    def test_table_result_never_becomes_a_verbatim_quote(self):
        for changes in (
            {"verified": True}, {"quote": "An invented quotation"}, {"citation_summary": "A fabricated summary"},
            {"page": 4}, {"url": TABLE_LINK.split("#")[0]}, {"locator": "Results"},
            {"table_computation": COMPUTATION | {"hits": True}},
            {"table_computation": COMPUTATION | {"measurements": 0}},
            {"table_computation": COMPUTATION | {"hits": 31}},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                evidence(**changes)
        old = Evidence(paper_id="old-paper", source_badge="PDF", verified=True, quote="Original quote")
        self.assertNotIn("table_computation", old.model_dump())
        row = MatrixRow(dimension="Old comparison", status="CONSENSUS", consensus_summary="Comparison",
                        evidence=[evidence(), evidence(paper_id="other-paper")])
        self.assertEqual(row.status, "UNTESTED")

    async def test_table_measurement_cannot_leak_into_generic_model_or_masquerade_as_quote(self):
        measurement = {
            "value": "193", "unit": "%", "metric_header": "Mean Error (%)",
            "row_header": "Crack Width (mm)", "row_value": "0.1", "column_header": "q = 7.0",
        }
        measured = evidence(table_computation=None, table_measurement=measurement)
        for changes in ({"verified": True}, {"quote": "193"}, {"table_computation": COMPUTATION},
                        {"url": "https://example.org/article#width-errors"}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                Evidence.model_validate({**measured.model_dump(), **changes})
        self.assertNotIn("table_measurement", evidence().model_dump())
        article = Paper(paper_id=PAPER["paper_id"], title=PAPER["title"], sources=PAPER["sources"],
                        doi=DOI, evidence=[measured])
        with patch("backend.pipeline.json_response", AsyncMock()) as model:
            result, _, _, detail = await synthesize("How well does the detector work overall?", [article])
        model.assert_not_awaited()
        self.assertEqual((result[0].status, result[0].evidence, detail), ("UNTESTED", [], "insufficient evidence"))

    async def test_generic_model_does_not_receive_table_computations(self):
        article = Paper(paper_id=PAPER["paper_id"], title=PAPER["title"], sources=PAPER["sources"],
                        doi=DOI, evidence=[evidence()])
        with patch("backend.pipeline.json_response", AsyncMock()) as model:
            result, _, _, detail = await synthesize("How well does the detector work overall?", [article])
        model.assert_not_awaited()
        self.assertEqual(detail, "insufficient evidence")
        self.assertEqual(result[0].status, "UNTESTED")
        self.assertEqual(result[0].evidence, [])
