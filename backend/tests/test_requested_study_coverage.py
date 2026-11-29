import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

from backend.model_client import ModelUnavailable
from backend.pipeline import _extract, _queries, analyze, synthesize
from backend.schemas import AnalysisStats, Evidence, Paper


DOI = "10.1234/example.2026"
RELATED_DOI = "10.1234/second"
HYPOTHESIS = f"In study {DOI}, did the signal stay within one millimeter?"


def paper(identifier, doi, provenance, stance="REFUTES"):
    return Paper(
        paper_id=identifier, title=f"Study {identifier}", sources=["OpenAlex"], doi=doi,
        provenance=provenance, pdf_url="https://example.org/article.pdf",
        evidence=[Evidence(
            paper_id=identifier, source_badge="OpenAlex", stance=stance,
            quote="The selected method had an error of four millimeters.",
            locator="Abstract" if provenance == "abstract" else "Results", verified=True,
            url=f"https://example.org/{identifier}#results",
        )],
    )


def model_reply(index):
    return {"rows": [{
        "dimension": "Measurement error", "status": "UNTESTED",
        "summary": "The evidence refers to a measured error of four millimeters.",
        "evidence_indexes": [index],
    }]}, "test model"


class RequestedStudyCoverageTests(unittest.IsolatedAsyncioTestCase):
    async def test_keyword_fallback_preserves_dois_and_decimals_in_the_first_sentence(self):
        soil_query = (
            "In DOI 10.3390/s26113291, was the reported field RMSE for the "
            "soil-specific laboratory calibration (SSCL) below 0.045 m³/m³ for"
        )
        cases = (
            (soil_query + " Ukraine profile 1 at a depth of 10 cm?", soil_query),
            (HYPOTHESIS, HYPOTHESIS.rstrip("?")),
            ("Was field RMSE below 0.045 m³/m³? Compare the next result.", "Was field RMSE below 0.045 m³/m³"),
            ("Did the signal stay within one millimeter. Compare a second study.", "Did the signal stay within one millimeter"),
        )
        with patch("backend.pipeline.json_response", AsyncMock(side_effect=ModelUnavailable("test"))):
            for question, expected in cases:
                with self.subTest(question=question):
                    queries, source = await _queries(question, "Earth and environmental science")
                    self.assertEqual(queries, [expected, expected[:156] + " limitations ablation"])
                    self.assertEqual(source, "keyword expansion")

    async def test_other_study_does_not_establish_named_result(self):
        target = paper("named", DOI, "pdf")
        nearby = paper("related", RELATED_DOI, "pdf")
        reply = ({
            "rows": [{
                "dimension": "The named paper met the threshold",
                "status": "CONSENSUS",
                "conditions_matched": True,
                "summary": "The requested study established a four-millimeter result.",
                "confounder": "The named paper used the selected method.",
                "evidence_indexes": [0],
            }]
        }, "test model")
        for papers in ([nearby], [nearby, target]):
            with self.subTest(target_retrieved=target in papers):
                with patch("backend.pipeline.json_response", AsyncMock(return_value=reply)):
                    rows, _, _, _ = await synthesize(HYPOTHESIS, papers)
                row, = rows
                self.assertEqual(row.status, "UNTESTED")
                self.assertEqual(row.dimension, "Related evidence for the requested study")
                self.assertEqual(
                    row.consensus_summary,
                    "These excerpts describe related studies. The requested result remains open in the available text.",
                )
                self.assertEqual(row.confounding_factor, "")
                self.assertEqual(row.evidence, [nearby.evidence[0].model_copy(update={"stance": "CONTEXT"})])
                self.assertEqual(nearby.evidence[0].stance, "REFUTES")

    async def test_named_study_citation_preserves_a_valid_mixed_row(self):
        target = paper("named", DOI, "publisher_jats")
        nearby = paper("related", RELATED_DOI, "pdf", "CONTEXT")
        reply = model_reply(0)
        reply[0]["rows"][0]["evidence_indexes"] = [0, 1]
        with patch("backend.pipeline.json_response", AsyncMock(return_value=reply)):
            rows, _, _, _ = await synthesize(HYPOTHESIS, [target, nearby])
            unscoped, _, _, _ = await synthesize("Did the signal stay within one millimeter?", [target, nearby])
        self.assertEqual(rows, unscoped)
        self.assertEqual(rows[0].evidence, target.evidence + nearby.evidence)

    async def test_multi_study_and_unnamed_questions_preserve_related_evidence(self):
        nearby = paper("related", RELATED_DOI, "pdf", "SUPPORTS")
        with patch("backend.pipeline.json_response", AsyncMock(return_value=model_reply(0))):
            unscoped, _, _, _ = await synthesize("Did the signal stay within one millimeter?", [nearby])
            multi, _, _, _ = await synthesize(f"{HYPOTHESIS} Compare this with {RELATED_DOI}.", [nearby])
        self.assertEqual(multi, unscoped)
        self.assertEqual(unscoped[0].evidence, nearby.evidence)
        self.assertEqual(unscoped[0].consensus_summary, model_reply(0)[0]["rows"][0]["summary"])

    async def test_deterministic_fallback_keeps_other_study_excerpt_as_context(self):
        nearby = paper("related", RELATED_DOI, "pdf", "SUPPORTS")
        with patch("backend.pipeline.json_response", AsyncMock(side_effect=ModelUnavailable("test"))):
            rows, _, _, _ = await synthesize(HYPOTHESIS, [nearby])
            empty, _, _, _ = await synthesize(HYPOTHESIS, [])
        self.assertEqual(rows[0].status, "UNTESTED")
        self.assertEqual(rows[0].evidence, [nearby.evidence[0].model_copy(update={"stance": "CONTEXT"})])
        self.assertEqual(empty[0].evidence, [])
        self.assertEqual(empty[0].consensus_summary, "No usable source excerpts were retrieved for this query.")

    async def test_related_excerpt_cannot_determine_named_abstract_only_result(self):
        target = paper("named", DOI, "abstract", "CONTEXT")
        nearby = paper("related", "10.1234/second", "pdf")
        response = AsyncMock(return_value=model_reply(1))
        with patch("backend.pipeline.json_response", response):
            rows, _, _, _ = await synthesize(HYPOTHESIS, [target, nearby])
        request = json.loads(response.await_args.args[1])
        self.assertEqual(request["limited_source_coverage"], {DOI: "abstract"})
        self.assertEqual(rows[0].status, "UNTESTED")
        self.assertIn("requested result remains open", rows[0].consensus_summary)
        self.assertEqual(rows[0].evidence[0].stance, "CONTEXT")
        self.assertEqual(rows[0].evidence[0].quote, nearby.evidence[0].quote)
        self.assertEqual(nearby.evidence[0].stance, "REFUTES")

    async def test_verified_named_abstract_excerpt_can_remain_directional(self):
        target = paper("named", DOI, "abstract")
        with patch("backend.pipeline.json_response", AsyncMock(return_value=model_reply(0))):
            rows, _, _, _ = await synthesize(HYPOTHESIS, [target])
        self.assertEqual(rows[0].consensus_summary, model_reply(0)[0]["rows"][0]["summary"])
        self.assertEqual(rows[0].evidence[0].stance, "REFUTES")

    async def test_analysis_warning_tracks_retrieved_provenance_instead_of_pdf_link(self):
        for provenance, should_warn in [("abstract", True), ("metadata", True), ("publisher_jats", False),
                                        ("core_text", False), ("pdf", False)]:
            with self.subTest(provenance=provenance):
                target = paper("named", DOI, provenance)
                if provenance == "metadata":
                    target.pdf_url = ""
                with (
                    patch("backend.pipeline._queries", AsyncMock(return_value=(["one", "two"], "test"))),
                    patch("backend.pipeline.search_papers", AsyncMock(return_value=([{"doi": DOI}], []))),
                    patch("backend.pipeline.load_paper", AsyncMock(return_value={})),
                    patch("backend.pipeline._extract", AsyncMock(return_value=(target, "test"))),
                    patch("backend.pipeline.synthesize", AsyncMock(return_value=([], [], {}, "test"))),
                ):
                    analysis = await analyze(HYPOTHESIS, "Physics")
                coverage = [item for item in analysis.warnings if item.startswith("Requested study ")]
                self.assertEqual(bool(coverage), should_warn)
                if should_warn:
                    self.assertIn(f"{DOI} · {provenance} only", coverage[0])

    async def test_candidate_count_preserves_review_cap_and_evidence_count(self):
        target = paper("named", DOI, "pdf")
        metadata = paper("related", RELATED_DOI, "metadata").model_copy(update={"evidence": []})
        candidates = [{"doi": DOI}, {"doi": RELATED_DOI}, {"doi": "10.1234/third"}]
        with (
            patch.dict("os.environ", {"LIVE_PAPER_LIMIT": "2"}),
            patch("backend.pipeline._queries", AsyncMock(return_value=(["one", "two"], "test"))),
            patch("backend.pipeline.search_papers", AsyncMock(return_value=(candidates, []))),
            patch("backend.pipeline.load_paper", AsyncMock(return_value={})),
            patch("backend.pipeline._extract", AsyncMock(side_effect=[(target, "test"), (metadata, "test")])),
            patch("backend.pipeline.synthesize", AsyncMock(return_value=([], [], {}, "test"))),
        ):
            analysis = await analyze(HYPOTHESIS, "Physics")
        self.assertEqual(len(analysis.papers), 2)
        self.assertEqual(analysis.stats.papers_analyzed, 1)
        self.assertEqual(analysis.stats.paper_candidates, 3)
        self.assertEqual(AnalysisStats.model_validate(analysis.stats.model_dump()), analysis.stats)

    def test_legacy_absent_counts_stay_unknown_while_explicit_zero_survives(self):
        legacy = AnalysisStats.model_validate({}).model_dump()
        self.assertNotIn("papers_analyzed", legacy)
        self.assertNotIn("paper_candidates", legacy)
        explicit = AnalysisStats(papers_analyzed=0, paper_candidates=0).model_dump()
        self.assertEqual(explicit["papers_analyzed"], 0)
        self.assertEqual(explicit["paper_candidates"], 0)

    async def test_selected_monthly_rmse_uses_source_scoped_finding_text(self):
        measured = "The survey model had an RMSE of 32 mm in October."
        placeholder = "The experiment used sensors distributed across the monitored field."
        document = {
            "paper_id": "named", "doi": DOI, "title": "Survey model", "sources": ["OpenAlex"],
            "pages": [{"locator": "Setup", "text": placeholder},
                      {"locator": "Results", "text": f"{placeholder} {measured}"}],
        }
        snippets = [
            {"excerpt_id": 1, "quote": placeholder, "locator": "Methods"},
            {"excerpt_id": 2, "quote": placeholder, "locator": "Setup"},
            {"excerpt_id": 3, "quote": placeholder, "locator": "Results"},
        ]
        model = AsyncMock(return_value=({"passages": [
            {"excerpt_id": 3, "stance": "REFUTES", "kind": "CLAIM", "summary": "The sensor precision was 32 mm."},
            {"excerpt_id": 2, "stance": "SUPPORTS", "kind": "SETUP", "summary": "This setup met the threshold."},
        ]}, "test model"))
        with (
            patch("backend.pipeline.prefer_named_rmse_month", return_value=(measured, "Results")),
            patch("backend.pipeline._candidate_excerpts", return_value=snippets),
            patch("backend.pipeline.json_response", model),
        ):
            result, _ = await _extract(document, HYPOTHESIS, asyncio.Semaphore(1))
        request = json.loads(model.await_args.args[1])
        self.assertEqual(request["observed_rmse_excerpt_id"], 3)
        self.assertEqual(len(request["excerpts"]), 3)
        self.assertEqual(result.findings[0].evidence.quote, measured)
        self.assertEqual(result.findings[0].summary, "The cited passage reports the RMSE for the requested month.")
        self.assertEqual(result.findings[0].evidence.stance, "REFUTES")
        self.assertEqual(result.findings[1].evidence.quote, placeholder)
        self.assertEqual(result.findings[1].evidence.stance, "CONTEXT")
        self.assertEqual(result.findings[1].summary, "This excerpt provides scientific context for the hypothesis.")
