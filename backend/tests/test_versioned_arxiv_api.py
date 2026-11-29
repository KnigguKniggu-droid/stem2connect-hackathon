from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from backend import main
from backend.arxiv_edition import arxiv_editions, arxiv_metadata
from backend.benchmarks import starter_for
from backend.schemas import AnalysisResponse, Evidence, MatrixRow, Paper, PaperFinding


QUESTION = (
    "In Table 3 of RULER (arXiv:2404.06654v1, DOI 10.48550/arXiv.2404.06654), "
    "GPT-4's mean accuracy across the 13 RULER tasks at 64k tokens is greater than 85.6%."
)
DOMAIN = "AI and computer science"
EDITION = arxiv_editions(QUESTION)[0]
ANCHOR = f"{EDITION.html_url}#S3.T3"
RESULT = SimpleNamespace(
    table_anchor="S3.T3", locator="Table 3", value="87.0", stance="SUPPORTS",
    metric_header="Long Context Performance (%)", row_header="Models", row_value="GPT-4", column_header="64k",
)


def captured_document(**overrides):
    return {
        **arxiv_metadata(EDITION), "arxiv_version": EDITION.pin, "arxiv_table_url": EDITION.html_url,
        "arxiv_table_html": "<html></html>", "provenance": "arxiv_html", **overrides,
    }


class VersionedArxivApiTests(TestCase):
    def setUp(self):
        runtime = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(main, "CACHE", Path(runtime)))
        self.client = self.enterContext(TestClient(main.app))
        self.enterContext(patch("backend.pipeline.search_papers", side_effect=AssertionError("Broad search ran.")))
        self.enterContext(patch("backend.pipeline.json_response", side_effect=AssertionError("Model generation ran.")))

    def analyze(self, question, document, proof):
        fetch = AsyncMock(return_value=document)
        with (
            patch("backend.pipeline.load_paper", fetch),
            patch("backend.pipeline.arxiv_table_result", return_value=proof) as match,
        ):
            response = self.client.post("/api/analyze", json={"hypothesis": question, "domain": DOMAIN})
        response.raise_for_status()
        return response.json(), fetch, match

    def refresh(self, query_id):
        response = self.client.post("/api/synthesize", json={"query_id": query_id, "figure_audits": []})
        response.raise_for_status()
        return response.json()

    def test_exact_table_cell_is_the_only_direction_and_survives_refresh(self):
        result, fetch, match = self.analyze(QUESTION, captured_document(), RESULT)
        fetch.assert_awaited_once_with(arxiv_metadata(EDITION), arxiv_edition=EDITION, retain_arxiv_table_source=True)
        match.assert_called_once()
        row, = result["synthesis_matrix"]
        paper, = result["papers"]
        evidence, = row["evidence"]
        self.assertEqual(row["status"], "SINGLE_STUDY")
        self.assertEqual(evidence["url"], ANCHOR)
        self.assertEqual(evidence["table_measurement"]["value"], "87.0")
        self.assertEqual(evidence["stance"], "SUPPORTS")
        self.assertEqual(evidence["quote"], "")
        self.assertFalse(evidence["verified"])
        self.assertEqual(paper["arxiv_version"], EDITION.pin)
        self.assertEqual(result["stats"]["papers_analyzed"], 1)
        self.assertEqual(result, self.refresh(result["query_id"]))

    def test_missing_version_or_cell_never_uses_pdf_model_or_other_edition(self):
        for document, match_calls in (
            (captured_document(arxiv_version="2404.06654v3"), 0),
            (captured_document(arxiv_table_url="https://arxiv.org/html/2404.06654v3"), 0),
            (captured_document(), 1),
        ):
            with self.subTest(returned_version=document["arxiv_version"], table_url=document["arxiv_table_url"]):
                result, _, match = self.analyze(QUESTION, document, None)
                self.assertEqual(match.call_count, match_calls)
                self.assertEqual(result["synthesis_matrix"][0]["status"], "UNTESTED")
                self.assertEqual(result["synthesis_matrix"][0]["evidence"], [])
                self.assertEqual(result["papers"][0]["evidence"], [])
                self.assertEqual(result["stats"]["papers_analyzed"], 0)
                self.assertEqual(result, self.refresh(result["query_id"]))

    def test_conflicting_editions_do_not_choose_the_last_one(self):
        question = QUESTION + " Compare with arXiv:2404.06654v3."
        result, fetch, match = self.analyze(question, captured_document(), RESULT)
        fetch.assert_not_awaited()
        match.assert_not_called()
        self.assertEqual(result["synthesis_matrix"][0]["status"], "UNTESTED")
        self.assertEqual(result["papers"], [])
        self.assertEqual(result, self.refresh(result["query_id"]))

    def test_saved_legacy_direction_from_latest_edition_is_removed(self):
        metadata = arxiv_metadata(EDITION)
        paper_id = metadata["paper_id"]
        misplaced = Evidence(
            paper_id=paper_id, source_badge="arXiv", stance="REFUTES", verified=True,
            quote="95.8", page=7, locator="PDF page 7", url="https://arxiv.org/pdf/2404.06654#page=7",
        )
        paper = Paper.model_validate({
            **metadata, "pdf_url": "https://arxiv.org/pdf/2404.06654", "provenance": "pdf",
            "evidence": [misplaced], "findings": [PaperFinding(kind="CLAIM", summary="Wrong model row", evidence=misplaced)],
        })
        query_id = "d" * 32
        legacy = AnalysisResponse(
            query_id=query_id, hypothesis=QUESTION, domain=DOMAIN, stats={"papers_analyzed": 1}, papers=[paper],
            synthesis_matrix=[MatrixRow(dimension="Accuracy", status="SINGLE_STUDY", consensus_summary="Wrong row", evidence=[misplaced])],
            premortem_risks=[], starter_code=starter_for(QUESTION, {}),
        )
        main.save(legacy)
        fixed = self.refresh(query_id)
        self.assertEqual(fixed["synthesis_matrix"][0]["status"], "UNTESTED")
        self.assertEqual(fixed["stats"]["papers_analyzed"], 0)
        self.assertEqual(fixed["papers"][0]["evidence"], [])
        self.assertNotIn("95.8", str(fixed))
        self.assertEqual(fixed, self.refresh(query_id))
