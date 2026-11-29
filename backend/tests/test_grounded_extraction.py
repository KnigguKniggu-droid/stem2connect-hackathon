import asyncio
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from backend.main import app, load_analysis, load_preset
from backend.model_client import json_response
from backend.pipeline import (
    _candidate_excerpts, _extract, _ground_passages, _ground_setup, _opposing_papers, _paper, _scored_pages, cite_quote,
    analyze, synthesize,
)
from backend.schemas import Paper, PaperFinding


LIMITATION = "Accuracy fell when relevant passages moved to the middle of the input."
SODIUM_CLAIM = "Higher current density can promote sodium metal dendrites in sulfide solid electrolytes."
DOCUMENT = {
    "paper_id": "example:a",
    "title": "Methods fixture",
    "sources": ["Synthetic test"],
    "url": "https://example.com/study",
    "pdf_url": "https://example.com/study.pdf",
    "pages": [
        {"page": 1, "locator": "PDF page 1", "text": "We ran all experiments on an NVIDIA A100 with constant batch sizes."},
        {"page": 2, "locator": "PDF page 2", "text": LIMITATION},
    ],
}


class GroundedExtractionTests(unittest.TestCase):
    def test_quote_at_the_wrong_locator_is_rejected(self):
        self.assertIsNone(cite_quote(DOCUMENT, LIMITATION, "PDF page 1"))

    def test_verified_quote_returns_publisher_casing_and_page(self):
        verified = cite_quote(DOCUMENT, LIMITATION.upper(), "pdf page 2", "REFUTES")
        self.assertIsNotNone(verified)
        self.assertEqual(verified.quote, LIMITATION)
        self.assertEqual(verified.url, "https://example.com/study.pdf#page=2")

    def test_setup_fields_only_survive_when_source_text_contains_the_value(self):
        setup, evidence = _ground_setup(
            DOCUMENT, {"hardware": "nvidia a100", "precision": "FP16"},
            _scored_pages(DOCUMENT, "How does document position affect accuracy?"),
        )
        self.assertEqual(setup.hardware, "NVIDIA A100")
        self.assertEqual(setup.precision, "")
        self.assertEqual(evidence["hardware"].locator, "PDF page 1")
        self.assertIn("NVIDIA A100", evidence["hardware"].quote)

    def test_token_counts_remain_context_lengths_and_do_not_become_precision(self):
        document = {**DOCUMENT, "pages": [{"page": 1, "text": (
            "Each input contained 8,192 tokens. We used 2.5K tokens per example for calibration. "
            "The 4K-token samples were scored separately. The setup used 4bit for its primary run, "
            "bfloat16 for its baseline, and 8-bit precision with 8,192 tokens in a separate run."
        )}]}
        pages = _scored_pages(document, "What setup did the study report?")

        for token_count in ("8,192 tokens", "2.5K tokens", "4K-token"):
            with self.subTest(token_count=token_count):
                setup, evidence = _ground_setup(
                    document, {"context_length": token_count, "precision": token_count}, pages,
                )
                self.assertEqual(setup.context_length, token_count)
                self.assertTrue(evidence["context_length"].verified)
                self.assertEqual(setup.precision, "")
                self.assertNotIn("precision", evidence)

        for precision in ("4bit", "bfloat16", "8-bit precision with 8,192 tokens"):
            with self.subTest(precision=precision):
                setup, evidence = _ground_setup(document, {"precision": precision}, pages)
                self.assertEqual(setup.precision, precision)
                self.assertTrue(evidence["precision"].verified)

        setup, evidence = _ground_setup(document, {"precision": 8192}, pages)
        self.assertEqual(setup.precision, "")
        self.assertNotIn("precision", evidence)

    def test_finding_requires_a_valid_excerpt_at_its_actual_locator(self):
        passage = {
            "stance": "REFUTES", "kind": "NEGATIVE_RESULT",
            "summary": "Accuracy was lower with the relevant evidence in the middle.",
        }
        excerpts = [
            {"excerpt_id": 1, "quote": LIMITATION, "locator": "PDF page 1"},
            {"excerpt_id": 2, "quote": LIMITATION, "locator": "PDF page 2"},
        ]
        evidence, findings = _ground_passages(DOCUMENT, [
            {**passage, "excerpt_id": True},
            {**passage, "excerpt_id": 1},
            {**passage, "excerpt_id": 2, "quote": "Generated text", "locator": "PDF page 1"},
            {**passage, "excerpt_id": 3},
        ], excerpts)
        self.assertEqual(len(evidence), 1)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].kind, "NEGATIVE_RESULT")
        self.assertEqual(findings[0].evidence.page, 2)
        self.assertEqual(findings[0].evidence.quote, LIMITATION)

    def test_candidates_keep_long_sentences_as_bounded_contiguous_excerpts(self):
        source = " ".join(f"word{index}" for index in range(35)) + "."
        excerpts = _candidate_excerpts([{"locator": "PDF page 2", "text": source}], "A paper title")
        self.assertEqual(len(excerpts), 2)
        self.assertTrue(all(excerpt["quote"] in source for excerpt in excerpts))
        self.assertTrue(all(len(excerpt["quote"].split()) <= 25 for excerpt in excerpts))

    def test_live_extraction_offers_late_exact_quote_without_extending_the_page_context(self):
        prefix = "Prior work introduced several common controls for measurement. " * 55
        document = {**DOCUMENT, "pages": [
            DOCUMENT["pages"][0],
            {"page": 2, "locator": "PDF page 2", "text": prefix + LIMITATION},
        ]}
        hypothesis = "How did accuracy change when relevant passages moved to the middle of the input?"
        original_pages = _scored_pages(document, hypothesis)
        baseline = _candidate_excerpts(original_pages, hypothesis)
        self.assertTrue(all(LIMITATION not in excerpt["quote"] for excerpt in baseline))

        async def select_late_excerpt(task, request_text):
            self.assertEqual(task, "extractor")
            request = json.loads(request_text)
            self.assertEqual(request["pages"], original_pages)
            self.assertLessEqual(len(request["excerpts"]), 4 * len(original_pages))
            excerpt = next(row for row in request["excerpts"] if row["quote"] == LIMITATION)
            self.assertEqual(excerpt["locator"], "PDF page 2")
            return {"passages": [{
                "excerpt_id": excerpt["excerpt_id"],
                "stance": "REFUTES",
                "kind": "NEGATIVE_RESULT",
                "summary": "Accuracy fell when relevant passages moved to the middle.",
            }]}, "test extractor"

        with patch("backend.pipeline.json_response", side_effect=select_late_excerpt):
            paper, _ = asyncio.run(_extract(document, hypothesis, asyncio.Semaphore(1)))
        self.assertEqual(paper.findings[0].evidence.quote, LIMITATION)
        self.assertEqual(paper.findings[0].evidence.url, "https://example.com/study.pdf#page=2")

    def test_grounded_battery_labels_respect_material_and_measurement(self):
        cases = (
            ("Growth of Lithium Dendrites", "Li dendrites grew at higher current density in the sulfide cell.", "REFUTES", "CONTEXT"),
            ("Sodium NASICON Electrolyte", "Higher current density increased sodium dendrite growth in the NASICON cell.", "SUPPORTS", "CONTEXT"),
            ("Sodium Sulfide Cell", "The sodium cell showed slightly lower capacity at higher current density.", "REFUTES", "LIMITATION"),
            ("Sodium Sulfide Cell", "Higher current density reduced capacity in the sodium cell. The study did not measure dendrite formation.", "SUPPORTS", "LIMITATION"),
            ("Sodium sulfide solid electrolytes", "Current density serves as the dominant factor, where elevated current densities can reduce sand time and exacerbate the generation of sharp dendrites.", "REFUTES", "CONTEXT"),
            ("Sodium Sulfide Cell", "Higher current density increased sodium dendrite growth in the sulfide cell.", "SUPPORTS", "SUPPORTS"),
            ("Sodium Sulfide Cell", "Higher current density produced no increase in sodium dendrite formation in the sulfide cell.", "REFUTES", "REFUTES"),
        )
        for title, quote, proposed, expected in cases:
            with self.subTest(title=title, expected=expected):
                paper = {**DOCUMENT, "title": title, "pages": [{"page": 4, "text": quote}]}
                passages = [{"excerpt_id": 1, "stance": proposed, "kind": "CLAIM", "summary": "Model interpretation."}]
                excerpts = [{"excerpt_id": 1, "locator": "PDF page 4", "quote": quote}]
                evidence, findings = _ground_passages(paper, passages, excerpts, SODIUM_CLAIM)
                self.assertEqual((evidence[0].stance, evidence[0].quote), (expected, quote))
                self.assertTrue(evidence[0].verified)
                self.assertEqual(findings[0].summary == "Model interpretation.", expected == proposed)

    def test_opposing_labels_must_come_from_different_verified_papers(self):
        support = cite_quote(DOCUMENT, LIMITATION, "PDF page 2", "SUPPORTS")
        same = support.model_copy(update={"stance": "REFUTES"})
        other = support.model_copy(update={"paper_id": "example:b", "stance": "CONTEXT"})
        self.assertFalse(_opposing_papers([support, same, other]))
        self.assertFalse(_opposing_papers([support, other.model_copy(update={"stance": "REFUTES", "verified": False})]))
        self.assertTrue(_opposing_papers([support, other.model_copy(update={"stance": "REFUTES"})]))

    def test_existing_paper_responses_validate_without_the_new_fields(self):
        paper = Paper.model_validate({"paper_id": "example:old", "title": "Existing result", "sources": ["Example"]})
        self.assertEqual(paper.findings, [])
        self.assertEqual(paper.setup_evidence, {})
        self.assertEqual(paper.source_provenance, [])

    def test_paper_keeps_metadata_on_the_provider_that_reported_it(self):
        paper = _paper({**DOCUMENT, "source_provenance": [
            {"source": "OpenAlex", "external_id": "W1", "institutions": ["Example University"]},
            {"source": "Semantic Scholar", "external_id": "ab", "venue": "Example Proceedings", "citation_count": 42},
        ]}, [])
        self.assertEqual(paper.source_provenance[0].institutions, ["Example University"])
        self.assertEqual(paper.source_provenance[1].citation_count, 42)
        self.assertEqual(paper.source_provenance[1].venue, "Example Proceedings")


class ModelRequestTests(unittest.IsolatedAsyncioTestCase):
    async def test_read_timeout_setting_preserves_connect_timeout_and_default(self):
        response = MagicMock()
        response.json.return_value = {"message": {"content": "{}"}}
        for configured, expected in ((None, 42), ("slow", 42), ("nan", 42), ("inf", 42),
                                      ("0", 42), ("-4", 42), ("180.5", 180.5)):
            env = {} if configured is None else {"MODEL_TIMEOUT_SECONDS": configured}
            with (
                self.subTest(configured=configured),
                patch.dict(os.environ, env, clear=True),
                patch("backend.model_client.httpx.AsyncClient") as client_type,
            ):
                client_type.return_value.__aenter__.return_value.post.return_value = response
                await json_response("synthesizer", "fixture prompt")
                timeout = client_type.call_args.kwargs["timeout"]
                self.assertEqual(timeout.read, expected)
                self.assertEqual(timeout.connect, 4)
                self.assertEqual(timeout.write, 42)


class SynthesisFallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_unusable_model_arrays_preserve_verified_evidence(self):
        source = cite_quote(DOCUMENT, LIMITATION, "PDF page 2", "REFUTES")
        paper = Paper(
            paper_id=DOCUMENT["paper_id"], title=DOCUMENT["title"], sources=DOCUMENT["sources"],
            evidence=[source],
        )
        with patch("backend.pipeline.json_response", new=AsyncMock(return_value=(
            {"rows": 4, "risks": {"title": "wrong container"}}, "fixture",
        ))):
            rows, risks, controls, model = await synthesize("Moving the evidence has no effect on accuracy.", [paper])
        self.assertEqual(rows[0].status, "UNTESTED")
        self.assertEqual(rows[0].evidence, [source])
        self.assertEqual(risks, [])
        self.assertEqual(controls, {})
        self.assertEqual(model, "fixture (no source-backed comparison rows)")

    async def test_model_field_names_become_readable_headings(self):
        source = cite_quote(DOCUMENT, LIMITATION, "PDF page 2", "REFUTES")
        paper = Paper(
            paper_id=DOCUMENT["paper_id"], title=DOCUMENT["title"], sources=DOCUMENT["sources"],
            evidence=[source],
        )
        drafts = [
            {"dimension": "evidence_status", "summary": "Accuracy fell in the middle. Setup details vary."},
            {"dimension": "`Evidence Status`", "summary": "Source placement differed across runs."},
            {"dimension": "Accuracy by position", "summary": "The original heading is already usable."},
            {"dimension": ["status"], "summary": "summary"},
        ]
        drafts = [{**draft, "evidence_indexes": [0]} for draft in drafts]
        with patch("backend.pipeline.json_response", new=AsyncMock(return_value=({"rows": drafts}, "fixture"))):
            rows, _, _, model = await synthesize("Moving the evidence has no effect on accuracy.", [paper])
        self.assertEqual([row.dimension for row in rows], [
            "Accuracy fell in the middle", "Source placement differed across runs", "Accuracy by position",
            "Study comparison",
        ])
        self.assertTrue(all(row.evidence == [source] for row in rows))
        self.assertEqual(model, "fixture")

    async def test_battery_context_cannot_become_an_affirmative_comparison_in_summary(self):
        quote = "Li dendrites grew at higher current density in the sulfide cell."
        document = {**DOCUMENT, "title": "Lithium comparison", "pages": [{"page": 4, "text": quote}]}
        legacy_source = cite_quote(document, quote, "PDF page 4", "REFUTES")
        paper = Paper(paper_id=document["paper_id"], title=document["title"], sources=document["sources"], evidence=[legacy_source])
        draft = {
            "dimension": "Higher current density causes sodium dendrites", "status": "CONTRADICTION",
            "summary": "Lithium refutes the sodium claim.",
            "confounder": "The studies tested the same effect.", "conditions_matched": True, "evidence_indexes": [0],
        }
        with patch("backend.pipeline.json_response", new=AsyncMock(return_value=({"rows": [draft]}, "fixture"))):
            rows, _, _, _ = await synthesize(SODIUM_CLAIM, [paper])
        self.assertEqual(rows[0].status, "CONFOUNDED")
        self.assertEqual(rows[0].dimension, "Related evidence · Lithium comparison")
        self.assertEqual(rows[0].evidence, [legacy_source.model_copy(update={"stance": "CONTEXT"})])
        self.assertIn("remains unconfirmed", rows[0].consensus_summary)
        self.assertEqual(rows[0].confounding_factor, "")

    async def test_battery_consensus_requires_two_distinct_direct_studies(self):
        quote = "Higher current density increased sodium dendrite growth in the sulfide cell."
        document = {**DOCUMENT, "title": "Sodium sulfide test", "pages": [{"page": 4, "text": quote}]}
        source = cite_quote(document, quote, "PDF page 4", "SUPPORTS")
        paper = Paper(paper_id=document["paper_id"], title=document["title"], sources=document["sources"], evidence=[source])
        draft = {
            "dimension": "Sodium dendrite growth", "status": "CONSENSUS", "summary": "Both papers measured the same effect.",
            "conditions_matched": True, "evidence_indexes": [0, 1],
        }
        for stance, expected in (("LIMITATION", "UNTESTED"), ("SUPPORTS", "CONSENSUS"), ("REFUTES", "UNTESTED")):
            with self.subTest(stance=stance):
                second = paper.model_copy(update={"paper_id": "example:b", "evidence": [
                    source.model_copy(update={"paper_id": "example:b", "stance": stance}),
                ]})
                with patch("backend.pipeline.json_response", new=AsyncMock(return_value=({"rows": [draft]}, "fixture"))):
                    rows, _, _, _ = await synthesize(SODIUM_CLAIM, [paper, second])
                self.assertEqual(rows[0].status, expected)

    async def test_generic_starter_does_not_apply_an_unrelated_model_control(self):
        source = cite_quote(DOCUMENT, LIMITATION, "PDF page 2", "CONTEXT")
        paper = Paper(paper_id=DOCUMENT["paper_id"], title=DOCUMENT["title"], sources=DOCUMENT["sources"], evidence=[source])
        draft = {
            "title": "Material system mismatch", "severity": "HIGH", "description": "An analogy uses a different compound.",
            "mitigation": "Compare the same material system.", "control": "error_distribution", "evidence_indexes": [0],
        }
        with patch("backend.pipeline.json_response", new=AsyncMock(return_value=({"risks": [draft]}, "fixture"))):
            _, risks, controls, _ = await synthesize(SODIUM_CLAIM, [paper])
        self.assertEqual([risk.evidence for risk in risks], [[source]])
        self.assertFalse(risks[0].enabled_by_default)
        self.assertEqual(controls, {})


class SynthesisRefreshTests(unittest.TestCase):
    def test_refresh_normalizes_repeated_figure_from_legacy_solar_cache(self):
        query_id = "846849dd957740b88ad6766a24843e5c"
        paper_id = "paper-3ce6806c000e866eb421"
        figure_id = "a3ca7d2b35d31183-p5-fig-4"
        # Figure 4 records from a saved SOLAR analysis before the parser fix, DOI 10.18653/v1/2025.findings-emnlp.538.
        first = {
            "figure_id": figure_id, "image_url": "/static/figures/a3ca7d2b35d31183-p5-fig-4-f0e2bf38c90f.png",
            "caption": "Figure 4: An example prompt for generating engage- ment proﬁle from movie interaction data.",
            "page": 5, "locator": "PDF page 5", "tm_audit": None,
        }
        later = {**first, "caption": (
            "Figure 4 gives an example of the prompt used for engagement proﬁle generation. Given the user’s histor-"
        )}
        analysis = {
            "query_id": query_id, "hypothesis": "In SOLAR's two-A100 vLLM experiment, was p99 latency below 3 seconds?",
            "domain": "AI & computer science", "stats": {}, "synthesis_matrix": [], "premortem_risks": [],
            "starter_code": {"filename": "baseline.py", "base_code": ""},
            "papers": [{"paper_id": paper_id, "title": "SOLAR", "sources": ["OpenAlex"], "figures": [first, later]}],
        }
        audit = {"predicted_class": "Visual suggestion", "confidence": 0.7, "is_anomalous": True}
        client = TestClient(app)
        with TemporaryDirectory() as directory:
            cache = Path(directory)
            path = cache / f"{query_id}.json"
            for request_audits in ([{"paper_id": paper_id, "figure_id": figure_id, **audit}], []):
                with self.subTest(audit_in_request=bool(request_audits)), patch("backend.main.CACHE", cache):
                    later["tm_audit"] = None if request_audits else audit
                    path.write_text(json.dumps(analysis), encoding="utf-8")
                    response = client.post("/api/synthesize", json={"query_id": query_id, "figure_audits": request_audits})
                    self.assertEqual(response.status_code, 200)
                    result = response.json()
                    self.assertEqual(result["papers"][0]["figures"], [{**first, "tm_audit": audit}])
                    self.assertEqual(result["stats"]["figures_audited"], 1)
                    self.assertEqual(result["stats"]["anomalous_figures_flagged"], 1)
                    self.assertEqual(json.loads(path.read_text(encoding="utf-8")), result)

    def test_cache_keeps_distinct_assets_pages_and_papers_with_the_same_figure_id(self):
        analysis = load_preset("quantization").model_dump()
        analysis["query_id"] = "2" * 32
        prototype = {"figure_id": "shared", "image_url": "/static/first.png", "caption": "First", "page": 1}
        distinct_asset = {**prototype, "image_url": "/static/second.png"}
        distinct_page = {**prototype, "page": 2}
        analysis["papers"][0]["figures"] = [prototype, distinct_asset, distinct_page]
        analysis["papers"][1]["figures"] = [prototype]
        with TemporaryDirectory() as directory:
            cache = Path(directory)
            (cache / f"{analysis['query_id']}.json").write_text(json.dumps(analysis), encoding="utf-8")
            with patch("backend.main.CACHE", cache):
                result = load_analysis(analysis["query_id"])

        self.assertEqual(len(result.papers[0].figures), 3)
        self.assertEqual(len(result.papers[1].figures), 1)

    def test_successful_refresh_keeps_text_synthesis_and_attaches_figure_suggestions(self):
        analysis = load_preset("quantization").model_copy(update={
            "mode": "live", "warnings": ["Extraction: fixture. Synthesis: fixture."],
        })
        paper = next(item for item in analysis.papers if item.figures and any(
            item.paper_id in {entry.paper_id for entry in row.evidence} for row in analysis.synthesis_matrix
        ))
        original_figure = paper.figures[0]
        below_cutoff = original_figure.model_copy(update={"figure_id": "low-confidence"})
        clean = original_figure.model_copy(update={"figure_id": "clean"})
        paper.figures = [original_figure, below_cutoff, clean]
        payload = {"query_id": analysis.query_id, "figure_audits": [
            {"paper_id": paper.paper_id, "figure_id": original_figure.figure_id,
             "predicted_class": "Visual suggestion", "confidence": 0.65, "is_anomalous": True},
            {"paper_id": paper.paper_id, "figure_id": below_cutoff.figure_id,
             "predicted_class": "Uncertain pattern", "confidence": 0.64, "is_anomalous": True},
            {"paper_id": paper.paper_id, "figure_id": clean.figure_id,
             "predicted_class": "Clean Monotonic Convergence", "confidence": 0.91, "is_anomalous": True},
        ]}
        before = analysis.model_dump()
        with (
            patch("backend.main.load_analysis", return_value=analysis),
            patch("backend.main.synthesize", new_callable=AsyncMock) as synthesizer,
            patch("backend.main.save") as save_analysis,
        ):
            response = TestClient(app).post("/api/synthesize", json=payload)
        self.assertEqual(response.status_code, 200)
        synthesizer.assert_not_awaited()
        save_analysis.assert_called_once()
        value = response.json()
        self.assertEqual(value["stats"]["figures_audited"], 3)
        self.assertEqual(value["stats"]["anomalous_figures_flagged"], 1)
        saved_paper = next(item for item in value["papers"] if item["paper_id"] == paper.paper_id)
        self.assertEqual(
            [figure["tm_audit"] for figure in saved_paper["figures"]],
            [{**{key: flag[key] for key in ("predicted_class", "confidence")}, "is_anomalous": index == 0}
             for index, flag in enumerate(payload["figure_audits"])],
        )
        self.assertEqual(value["premortem_risks"], before["premortem_risks"])
        self.assertEqual(value["starter_code"], before["starter_code"])
        for old, new in zip(before["synthesis_matrix"], value["synthesis_matrix"], strict=True):
            note = new.pop("visual_audit_note")
            related = any(entry["paper_id"] == paper.paper_id for entry in old["evidence"])
            if related:
                self.assertEqual(
                    note, "Browser plot suggestions for review: Visual suggestion (65%); Clean Monotonic Convergence (91%)",
                )
            else:
                self.assertEqual(note, old["visual_audit_note"])
            old.pop("visual_audit_note")
            self.assertEqual(old, new)

    def test_reopened_result_restores_plot_cutoff_without_rewriting_cached_evidence(self):
        query_id = "3" * 32
        analysis = load_preset("quantization").model_copy(update={"query_id": query_id, "mode": "live"})
        paper = next(item for item in analysis.papers if item.figures)
        related = next(row for row in analysis.synthesis_matrix if any(
            item.paper_id == paper.paper_id for item in row.evidence
        ))
        authored = "Review the panel labels before comparing these plots."
        legacy = "Browser plot suggestions for review: Uncertain pattern (51%)"
        related.visual_audit_note = legacy
        analysis.synthesis_matrix = [
            related,
            related.model_copy(update={"visual_audit_note": authored}),
            related.model_copy(update={"evidence": [], "visual_audit_note": legacy}),
        ]
        paper.figures[0].tm_audit = {
            "predicted_class": "Uncertain pattern", "confidence": 0.51, "is_anomalous": True,
        }
        analysis.stats.anomalous_figures_flagged = 1
        saved = analysis.model_dump_json()
        with TemporaryDirectory() as directory:
            cache = Path(directory)
            result_path = cache / f"{query_id}.json"
            result_path.write_text(saved, encoding="utf-8")
            markers = cache / ".jobs"
            markers.mkdir()
            (markers / f"{query_id}.json").write_text(json.dumps({
                "fingerprint": "a" * 64, "elapsed_seconds": 1,
            }), encoding="utf-8")
            with patch("backend.main.CACHE", cache), TestClient(app) as client:
                response = client.get(f"/api/analysis-jobs/{query_id}/result")
            self.assertEqual(result_path.read_text(encoding="utf-8"), saved)

        self.assertEqual(response.status_code, 200)
        value = response.json()
        self.assertEqual(value["stats"]["figures_audited"], 1)
        self.assertEqual(value["stats"]["anomalous_figures_flagged"], 0)
        self.assertEqual(
            [row["visual_audit_note"] for row in value["synthesis_matrix"]], ["", authored, legacy],
        )
        self.assertEqual(value["synthesis_matrix"][0]["evidence"], [item.model_dump() for item in related.evidence])

    def test_refresh_preserves_prior_rows_on_failure_and_updates_method_on_success(self):
        client = TestClient(app)
        for method in ("qwen (no source-backed comparison rows)", "qwen"):
            with self.subTest(method=method):
                analysis = load_preset("quantization").model_copy(update={
                    "mode": "live", "warnings": ["Extraction: fixture. Synthesis: deterministic fallback."],
                })
                old_heading = analysis.synthesis_matrix[0].dimension
                updated = analysis.synthesis_matrix[0].model_copy(update={"dimension": "New comparison"})
                paper = next(item for item in analysis.papers if item.figures)
                payload = {"query_id": analysis.query_id, "figure_audits": [{
                    "paper_id": paper.paper_id, "figure_id": paper.figures[0].figure_id,
                    "predicted_class": "Visual suggestion", "confidence": 0.7, "is_anomalous": True,
                }]}
                with (
                    patch("backend.main.load_analysis", return_value=analysis),
                    patch("backend.main.synthesize", new=AsyncMock(return_value=([updated], [], {}, method))) as synthesizer,
                    patch("backend.main.save"),
                ):
                    response = client.post("/api/synthesize", json=payload)
                self.assertEqual(response.status_code, 200)
                synthesizer.assert_awaited_once()
                self.assertTrue(all(
                    figure.tm_audit is None for paper in synthesizer.await_args.args[1] for figure in paper.figures
                ))
                value = response.json()
                self.assertEqual(value["stats"]["figures_audited"], 1)
                expected_heading = "New comparison" if method == "qwen" else old_heading
                expected_method = "qwen" if method == "qwen" else "deterministic fallback"
                self.assertEqual(value["synthesis_matrix"][0]["dimension"], expected_heading)
                self.assertEqual(value["warnings"], [f"Extraction: fixture. Synthesis: {expected_method}."])


class QuantizationComparabilityTests(unittest.IsolatedAsyncioTestCase):
    HYPOTHESIS = "Rare outliers raise reconstruction error under one shared INT4 quantization scale for all elements of a KV cache."
    PERPLEXITY_QUOTE = "It is also outlier- heavy: naive int4 collapses to 121.7 ppl on WikiText-103 (vs fp16 9.60)."
    ERROR_BOUND_QUOTE = (
        "A two-term error decomposition yields per-head, per-step bounds on (i) attention distribution distortion "
        "from key quantization and (ii) value reconstruction error."
    )
    OPPOSING_ERROR_QUOTE = "At 128K on Model A, a single INT4 KV scale decreased value reconstruction error by 10%."
    MODEL_SUMMARY = "The cited excerpts show a direct contradiction under matched conditions."

    async def compare(self, passages, *, hypothesis=HYPOTHESIS, **draft_fields):
        papers = []
        for index, (quote, stance) in enumerate(passages):
            document = {**DOCUMENT, "paper_id": f"fixture:{index}", "pages": [{"page": index + 4, "text": quote}]}
            excerpt = cite_quote(document, quote, stance=stance)
            self.assertIsNotNone(excerpt)
            papers.append(Paper(
                paper_id=document["paper_id"], title=document["title"], sources=document["sources"], evidence=[excerpt],
            ))
        draft = {
            "dimension": "Reconstruction error", "status": "CONTRADICTION", "summary": self.MODEL_SUMMARY,
            "confounder": "The studies measured the same outcome.", "conditions_matched": True,
            "evidence_indexes": list(range(len(papers))), **draft_fields,
        }
        with patch("backend.pipeline.json_response", new=AsyncMock(return_value=({"rows": [draft]}, "fixture"))):
            rows, _, _, _ = await synthesize(hypothesis, papers)
        self.assertEqual(rows[0].evidence, [paper.evidence[0] for paper in papers])
        return rows[0]

    async def test_matched_flag_cannot_treat_perplexity_as_reconstruction_error(self):
        row = await self.compare([(self.ERROR_BOUND_QUOTE, "SUPPORTS"), (self.PERPLEXITY_QUOTE, "REFUTES")])
        self.assertEqual(row.status, "CONFOUNDED")
        self.assertEqual(row.dimension, "Perplexity and reconstruction error")
        self.assertIn("different outcomes", row.consensus_summary)
        self.assertEqual(row.confounding_factor, "The cited outcomes are perplexity and reconstruction error.")

    async def test_existing_confounded_summary_uses_the_outcome_in_the_quote(self):
        wrong_summary = "The paper reports a rise in reconstruction error. This directly contradicts the hypothesis."
        for fields in (
            {"status": "CONFOUNDED"},
            {"status": "CONTRADICTION", "conditions_matched": ["metric: reconstruction error"]},
        ):
            with self.subTest(fields=fields):
                row = await self.compare([(self.PERPLEXITY_QUOTE, "REFUTES")], summary=wrong_summary, **fields)
                self.assertEqual(row.status, "CONFOUNDED")
                self.assertEqual(row.dimension, "Perplexity in the cited evidence")
                self.assertIn("cited evidence refers to perplexity", row.consensus_summary)
                self.assertNotIn("contradicts", row.consensus_summary)

    async def test_compatible_unknown_and_multiple_outcome_pairs_stay_available(self):
        support = (self.ERROR_BOUND_QUOTE, "SUPPORTS")
        incompatible = (self.PERPLEXITY_QUOTE, "REFUTES")
        compatible = (self.OPPOSING_ERROR_QUOTE, "REFUTES")
        ambiguous = ("Both PPL and reconstruction error improved after the intervention in this comparison.", "REFUTES")
        unknown = ("An independent replication reported a lower error under the same conditions.", "REFUTES")
        for opposing in ((compatible,), (incompatible, compatible), (incompatible, ambiguous), (incompatible, unknown)):
            with self.subTest(opposing=opposing):
                row = await self.compare([support, *opposing])
                self.assertEqual(row.status, "CONTRADICTION")
                self.assertEqual(row.consensus_summary, self.MODEL_SUMMARY)

    async def test_scope_check_leaves_qualified_context_and_other_topics_as_reported(self):
        qualified = "The perplexity result does not directly contradict the reconstruction error hypothesis."
        row = await self.compare([(self.PERPLEXITY_QUOTE, "REFUTES")], status="CONFOUNDED", summary=qualified)
        self.assertEqual(row.consensus_summary, qualified)
        row = await self.compare(
            [(self.ERROR_BOUND_QUOTE, "SUPPORTS"), (self.PERPLEXITY_QUOTE, "REFUTES")],
            hypothesis="How does input length affect long-context retrieval?",
        )
        self.assertEqual(row.status, "CONTRADICTION")
        self.assertEqual(row.consensus_summary, self.MODEL_SUMMARY)

    async def test_context_mismatch_does_not_blend_perplexity_with_longer_retrieval(self):
        # Regression from the Mac JoLT row. Compression ratio is a separate result.
        ruler = "On RULER at 64K context with LLaMA- 3.1-8B, retrieval accuracy remains near-lossless through 3×"
        compression = "Mistral and OLMoE degrade gradually at 4× (+5.59% and +3.00%)"
        document = {**DOCUMENT, "pages": [{"page": 1, "text": ruler}, {"page": 6, "text": compression}]}
        citations = [cite_quote(document, ruler, stance="SUPPORTS"), cite_quote(document, compression, stance="REFUTES")]
        paper = Paper(
            paper_id=document["paper_id"], title=document["title"], sources=document["sources"], evidence=citations,
        )
        draft = {
            "dimension": "Accuracy at 128k-token context length", "status": "CONFOUNDED",
            "summary": "These rates imply a drop at 128K. This contradicts the accuracy claim.",
            "confounder": "The degradation demonstrates a universal accuracy effect.", "evidence_indexes": [0, 1],
        }
        with patch("backend.pipeline.json_response", new=AsyncMock(return_value=({"rows": [draft]}, "fixture"))):
            rows, _, _, _ = await synthesize(self.HYPOTHESIS, [paper])
        self.assertEqual(rows[0].dimension, "Cited evaluation at 64K context")
        self.assertEqual(rows[0].status, "CONFOUNDED")
        self.assertIn("128K context unresolved", rows[0].consensus_summary)
        self.assertEqual(rows[0].evidence, citations)

    async def test_context_mismatch_leaves_matching_lengths_and_qualified_conflicts(self):
        for reported_length in ("128K", "131,072", "128000"):
            with self.subTest(reported_length=reported_length):
                quote = f"The benchmark evaluates the target accuracy at {reported_length} context under matched conditions."
                row = await self.compare(
                    [(quote, "REFUTES")], dimension="Accuracy at 128K-token context", status="CONFOUNDED",
                    summary="This contradicts the reported finding at the same context length.",
                )
                self.assertEqual(row.dimension, "Accuracy at 128K-token context")
        for text in ("This does not contradict the claim.", "These configurations measure different conditions."):
            row = await self.compare(
                [("The benchmark evaluates accuracy at 64K context under the adjusted conditions.", "SUPPORTS")],
                dimension="Accuracy at 128K-token context", status="CONFOUNDED", summary=text,
            )
            self.assertEqual(row.consensus_summary, text)

    async def test_verified_weight_only_setup_triggers_cache_abstention_without_mislabeling_the_experiment(self):
        setup_quote = "For a 32B-class operating point, INT4 weight-only deployment reduces memory footprint from"
        finding_quote = "GPTQ-INT4 preserves near-baseline reasoning quality while naive RTN-INT4 exhibits marked degradation"
        cache_quote = "In a second experiment, four-bit KV cache quantization is tested on long-context reasoning."
        document = {**DOCUMENT, "pages": [
            {"page": 1, "text": setup_quote}, {"page": 20, "text": finding_quote}, {"page": 21, "text": cache_quote},
        ]}
        setup = cite_quote(document, setup_quote)
        finding = cite_quote(document, finding_quote, stance="REFUTES")
        cache_finding = cite_quote(document, cache_quote, stance="SUPPORTS")
        paper = Paper(
            paper_id=document["paper_id"], title=document["title"], sources=document["sources"],
            evidence=[finding], setup_evidence={"precision": setup},
        )
        draft = {
            "dimension": "Workload generalization", "status": "UNTESTED",
            "summary": "The reasoning result varies between methods. This contradicts the claim of universal accuracy.",
            "evidence_indexes": [0],
        }
        cases = (
            (paper, True),
            (paper.model_copy(update={"evidence": [finding, cache_finding]}), False),
            (paper.model_copy(update={"setup_evidence": {"precision": setup.model_copy(update={"verified": False})}}), False),
        )
        with patch("backend.pipeline.json_response", new=AsyncMock(return_value=({"rows": [draft]}, "fixture"))):
            for test_paper, expected_abstention in cases:
                with self.subTest(expected_abstention=expected_abstention, test_paper=test_paper.title):
                    rows, _, _, _ = await synthesize(self.HYPOTHESIS, [test_paper])
                    self.assertEqual(rows[0].status, "UNTESTED")
                    if expected_abstention:
                        self.assertIn("KV-cache quantization on this workload remains unresolved", rows[0].consensus_summary)
                        self.assertEqual(rows[0].evidence, [finding.model_copy(update={"stance": "CONTEXT"})])
                    else:
                        self.assertEqual(rows[0].consensus_summary, draft["summary"])
                        self.assertEqual(rows[0].evidence, [finding])

    async def test_weight_only_reasoning_result_leaves_cache_accuracy_open(self):
        setup_quote = "For a 32B-class operating point, INT4 weight-only deployment reduces memory footprint"
        finding_quote = "not all 4-bit operating points are equivalent"
        limitation_quote = "it remains a synthetic benchmark rather than a hardware-in-the-loop or on-bike evaluation"
        cache_quote = "A separate experiment measures four-bit KV cache accuracy on a long-context benchmark."
        document = {**DOCUMENT, "pages": [
            {"page": 1, "text": setup_quote},
            {"page": 19, "text": finding_quote},
            {"page": 26, "text": limitation_quote},
            {"page": 30, "text": cache_quote},
        ]}
        setup = cite_quote(document, setup_quote)
        finding = cite_quote(document, finding_quote, stance="REFUTES")
        limitation = cite_quote(document, limitation_quote, stance="LIMITATION")
        cache_finding = cite_quote(document, cache_quote, stance="SUPPORTS")
        paper = Paper(
            paper_id=document["paper_id"], title=document["title"], sources=document["sources"],
            evidence=[finding, limitation], setup_evidence={"precision": setup},
        )
        hypothesis = "Four-bit KV cache quantization preserves long-context accuracy for language models across all workloads."
        draft = {
            "dimension": "Workload generalization", "status": "CONFOUNDED",
            "evidence_indexes": [0, 1],
        }
        summaries = (
            "Evidence from synthetic benchmarks shows that 4-bit quantization preserves reasoning quality, "
            "but this is not validated across diverse real-world workloads.",
            "Naive 4-bit quantization degrades reasoning quality. This refutes the idea that all 4-bit operating "
            "points preserve accuracy.",
        )
        mixed_setup = paper.model_copy(update={"evidence": [finding, limitation, cache_finding]})
        for summary in summaries:
            output = ({"rows": [{**draft, "summary": summary}]}, "fixture")
            with (
                self.subTest(summary=summary),
                patch("backend.pipeline.json_response", new=AsyncMock(return_value=output)),
            ):
                rows, _, _, _ = await synthesize(hypothesis, [paper])
                self.assertEqual(rows[0].status, "UNTESTED")
                self.assertIn("remains unresolved", rows[0].consensus_summary)
                self.assertEqual(rows[0].evidence, [finding.model_copy(update={"stance": "CONTEXT"}), limitation])

                rows, _, _, _ = await synthesize(hypothesis, [mixed_setup])
                self.assertEqual(rows[0].consensus_summary, summary)
                self.assertEqual(rows[0].evidence, [finding, limitation])

    async def test_analysis_scopes_the_weight_only_study_drawer_after_synthesis(self):
        setup_text = "INT4 weight-only deployment reduces memory footprint."
        result_text = "Weight sensitivity varies across the tested four-bit operating points."
        document = {**DOCUMENT, "pages": [
            {"page": 1, "text": setup_text}, {"page": 19, "text": result_text},
        ]}
        evidence = cite_quote(document, result_text, stance="REFUTES")
        finding = PaperFinding(
            kind="LIMITATION",
            summary="Weight sensitivity varies across four-bit operating points, implying that four-bit KV cache "
            "quantization does not universally preserve accuracy.",
            evidence=evidence,
        )
        paper = Paper(
            paper_id=document["paper_id"], title=document["title"], sources=document["sources"],
            evidence=[evidence], findings=[finding], setup_evidence={"precision": cite_quote(document, setup_text)},
        )
        hypothesis = "Four-bit KV cache quantization preserves long-context accuracy across all workloads."
        with (
            patch("backend.pipeline._queries", new=AsyncMock(return_value=(["baseline", "adversarial"], "fixture"))),
            patch("backend.pipeline.search_papers", new=AsyncMock(return_value=([document], []))),
            patch("backend.pipeline.load_paper", new=AsyncMock(return_value=document)),
            patch("backend.pipeline._extract", new=AsyncMock(return_value=(paper, "fixture"))),
            patch("backend.pipeline.synthesize", new=AsyncMock(return_value=([], [], {}, "fixture"))) as synth,
        ):
            response = await analyze(hypothesis, "Scientific Research")

        synth.assert_awaited_once_with(hypothesis, [paper])
        shown = response.papers[0]
        contextual = evidence.model_copy(update={"stance": "CONTEXT"})
        self.assertEqual(shown.evidence, [contextual])
        self.assertEqual(shown.findings[0].evidence, contextual)
        self.assertEqual(shown.findings[0].kind, finding.kind)
        self.assertEqual(shown.setup_evidence, paper.setup_evidence)
        self.assertIn("Weight sensitivity varies across four-bit operating points", shown.findings[0].summary)
        self.assertNotIn("implying that", shown.findings[0].summary)


class AnalysisSchedulingTests(unittest.IsolatedAsyncioTestCase):
    async def test_review_limits_keep_discovery_depth_and_bound_extraction(self):
        ranked = [{"paper_id": f"p-{index}", "title": f"Paper {index}"} for index in range(12)]
        cases = [
            ({"LIVE_PAPER_LIMIT": "6", "LIVE_EXTRACT_CONCURRENCY": "1"}, 9, 6, 1),
            ({"LIVE_PAPER_LIMIT": "12", "LIVE_EXTRACT_CONCURRENCY": "4"}, 12, 12, 4),
            ({"LIVE_PAPER_LIMIT": "13", "LIVE_EXTRACT_CONCURRENCY": "invalid"}, 9, 9, 3),
            ({"LIVE_PAPER_LIMIT": "0", "LIVE_EXTRACT_CONCURRENCY": "0"}, 9, 9, 3),
        ]
        for settings, discovery_limit, review_count, expected_peak in cases:
            with self.subTest(settings=settings):
                active = peak = 0

                async def search(_queries, *, limit):
                    self.assertEqual(limit, discovery_limit)
                    return ranked[:limit], []

                async def extract(document, _hypothesis, gate):
                    nonlocal active, peak
                    async with gate:
                        active += 1
                        peak = max(peak, active)
                        await asyncio.sleep(0)
                        active -= 1
                    return Paper(**document, sources=["Fixture"]), "fixture"

                with (
                    patch.dict(os.environ, settings),
                    patch("backend.pipeline._queries", return_value=(["baseline", "adversarial"], "fixture")),
                    patch("backend.pipeline.search_papers", side_effect=search),
                    patch("backend.pipeline.load_paper", side_effect=lambda paper: paper) as load,
                    patch("backend.pipeline._extract", side_effect=extract),
                    patch("backend.pipeline.synthesize", return_value=([], [], {}, "fixture")),
                ):
                    response = await analyze("Test the fixed discovery prefix", "Fixture")
                self.assertEqual(load.await_count, review_count)
                self.assertEqual([paper.paper_id for paper in response.papers], [paper["paper_id"] for paper in ranked[:review_count]])
                self.assertEqual(peak, expected_peak)

    async def test_ready_paper_can_start_extraction_while_another_is_still_loading(self):
        ready = asyncio.Event()
        paperwork = [{"paper_id": "slow", "title": "Slow paper"}, {"paper_id": "fast", "title": "Fast paper"}]

        async def retrieve(paper):
            if paper["paper_id"] == "slow":
                await ready.wait()
            return paper

        async def extract(document, _claim, _semaphore):
            if document["paper_id"] == "fast":
                ready.set()
            return Paper(**document, sources=["Fixture"]), "fixture"

        with (
            patch("backend.pipeline._queries", return_value=(["baseline", "adversarial"], "fixture")),
            patch("backend.pipeline.search_papers", return_value=(paperwork, [{
                "source": "Fixture", "state": "partial", "detail": "Fixture states", "queries": [
                    {"query": "baseline", "state": "ok", "count": 2},
                    {"query": "challenge", "state": "rate_limited", "count": 0},
                ],
            }])),
            patch("backend.pipeline.load_paper", side_effect=retrieve),
            patch("backend.pipeline._extract", side_effect=extract),
            patch("backend.pipeline.synthesize", return_value=([], [], {}, "fixture")),
        ):
            result = await asyncio.wait_for(analyze("Test a scheduling claim", "Fixture"), timeout=2)
        self.assertEqual([paper.paper_id for paper in result.papers], ["slow", "fast"])
        self.assertEqual([(entry.state, entry.count) for entry in result.source_reports[0].queries], [
            ("ok", 2), ("rate_limited", 0),
        ])
        self.assertEqual(set(result.stats.stage_seconds), {
            "query_expansion", "literature_search", "paper_review", "cross_paper_synthesis", "total",
        })
        self.assertTrue(all(duration >= 0 for duration in result.stats.stage_seconds.values()))
