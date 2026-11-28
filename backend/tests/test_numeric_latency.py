import unittest
from unittest.mock import AsyncMock, patch

from backend.numeric_latency import compare_latency
from backend.pipeline import _ground_passages, _paper, cite_quote, normalize, synthesize
from backend.schemas import Paper


LOCATOR = "PDF page 15"
TABLE = "Metric Value (seconds) Average Latency 2.13 P95 Latency 2.77 P99 Latency 2.98"
HARDWARE = "Table 8: Latency performance metrics using vLLM on two A100 GPUs."
CLAIM = "In Example's two-A100 vLLM benchmark, p99 latency was below 3 seconds."
SOLAR_DOI = "10.18653/v1/2025.findings-emnlp.538"
SOLAR_CLAIM = f"In SOLAR's two-A100 vLLM experiment, was p99 latency below 3 seconds? DOI {SOLAR_DOI}"


def document(text, title="Example: Serving benchmark"):
    return {"paper_id": "example:123", "title": title, "sources": ["Publisher"],
            "pdf_url": "https://example.com/paper.pdf",
            "pages": [{"page": 15, "locator": LOCATOR, "text": text}]}


def compare(question, quote, text):
    paper = document(text)
    evidence = cite_quote(paper, quote, LOCATOR, "REFUTES")
    assert evidence
    return compare_latency(question, evidence, paper, normalize)


def solar_document(doi=SOLAR_DOI):
    return {
        **document(TABLE + "\n\n" + HARDWARE, "SOLAR: Serendipity Optimized Language Model Aligned for Recommendation"),
        "doi": doi,
    }


class NumericLatencyTests(unittest.IsolatedAsyncioTestCase):
    def test_wrong_model_direction_is_corrected_with_the_exact_pdf_link(self):
        paper = document(TABLE + "\n\n" + HARDWARE)
        request = [{"excerpt_id": 1, "stance": "REFUTES", "kind": "NEGATIVE_RESULT", "summary": "2.98 exceeds 3."}]
        excerpts = [{"excerpt_id": 1, "locator": LOCATOR, "quote": TABLE}]
        evidence, findings = _ground_passages(paper, request, excerpts, CLAIM)
        self.assertEqual(evidence, [cite_quote(paper, TABLE, LOCATOR, "SUPPORTS")])
        self.assertEqual(evidence[0].url, "https://example.com/paper.pdf#page=15")
        self.assertEqual(findings[0].kind, "CLAIM")
        self.assertEqual(findings[0].summary, "The cited measurement is 2.98 s. This is below 3 s.")

    def test_captured_solar_question_accepts_the_trailing_explicit_doi(self):
        paper = solar_document()
        excerpts = [{"locator": LOCATOR, "quote": TABLE}]
        proposal = {"excerpt_id": 1, "stance": "REFUTES", "kind": "NEGATIVE_RESULT", "summary": "2.98 exceeds 3."}
        evidence, findings = _ground_passages(paper, [proposal], excerpts, SOLAR_CLAIM)
        self.assertEqual(evidence, [cite_quote(paper, TABLE, LOCATOR, "SUPPORTS")])
        self.assertEqual(findings[0].summary, "The cited measurement is 2.98 s. This is below 3 s.")

    def test_a_trailing_doi_never_qualifies_another_paper(self):
        paper = solar_document("10.18653/v1/2025.findings-emnlp.539")
        source = cite_quote(paper, TABLE, LOCATOR, "SUPPORTS")
        self.assertIsNone(compare_latency(SOLAR_CLAIM, source, paper, normalize))
        evidence, _ = _ground_passages(
            paper, [{"excerpt_id": 1, "stance": "SUPPORTS"}], [{"locator": LOCATOR, "quote": TABLE}], SOLAR_CLAIM,
        )
        self.assertEqual(evidence, [source.model_copy(update={"stance": "CONTEXT"})])

    def test_substantive_text_or_a_second_marker_is_not_a_doi_suffix(self):
        paper = solar_document()
        source = cite_quote(paper, TABLE, LOCATOR, "SUPPORTS")
        for question in (
            SOLAR_CLAIM + " Compare this with production traffic.",
            SOLAR_CLAIM + " DOI 10.18653/v1/2025.findings-emnlp.539",
        ):
            with self.subTest(question=question):
                self.assertIsNone(compare_latency(question, source, paper, normalize))

    async def test_saved_synthesis_checks_the_doi_before_qualifying_the_measurement(self):
        model = AsyncMock(return_value=({"rows": [{
            "dimension": "P99 latency", "status": "CONFOUNDED", "summary": "2.98 seconds is above 3 seconds.",
            "confounder": "At least 3 seconds.", "evidence_indexes": [0],
        }]}, "stub"))
        for doi, summary in (
            (SOLAR_DOI, "The quoted value is 2.98 s. This is below 3 s. The supplied excerpt leaves the requested setting unresolved."),
            ("10.18653/v1/2025.findings-emnlp.539", "The cited excerpts do not verify the requested paper's latency measurement."),
        ):
            paper = solar_document(doi)
            citation = cite_quote(paper, TABLE, LOCATOR, "REFUTES")
            saved = Paper.model_validate_json(_paper(paper, [citation]).model_dump_json())
            with self.subTest(doi=doi), patch("backend.pipeline.json_response", model):
                rows, _, _, _ = await synthesize(SOLAR_CLAIM, [saved])
                self.assertEqual(rows[0].evidence, [citation.model_copy(update={"stance": "CONTEXT"})])
                self.assertEqual(rows[0].status, "UNTESTED")
                self.assertEqual(rows[0].consensus_summary, summary)

    async def test_a_matching_abstract_cannot_supply_unverified_latency(self):
        quote = "We evaluated the recommendation approach on three datasets using vLLM."
        paper = {
            **solar_document(), "provenance": "abstract",
            "url": f"https://doi.org/{SOLAR_DOI}",
            "pages": [{"page": None, "locator": "Abstract", "text": quote}],
        }
        citation = cite_quote(paper, quote, "Abstract", "SUPPORTS")
        evidence, findings = _ground_passages(
            paper, [{"excerpt_id": 1, "stance": "SUPPORTS", "kind": "CLAIM", "summary": "It was below 3 seconds."}],
            [{"locator": "Abstract", "quote": quote}], SOLAR_CLAIM,
        )
        context = citation.model_copy(update={"stance": "CONTEXT"})
        self.assertEqual(evidence, [context])
        self.assertEqual(findings[0].summary, "This excerpt provides scientific context for the hypothesis.")
        saved = Paper.model_validate_json(_paper(paper, [citation]).model_dump_json())
        model = AsyncMock(return_value=({"rows": [{
            "dimension": "P99 latency", "status": "CONFOUNDED", "summary": "The study measured less than 3 seconds.",
            "confounder": "A different workload.", "evidence_indexes": [0],
        }]}, "stub"))
        with patch("backend.pipeline.json_response", model):
            rows, _, _, _ = await synthesize(SOLAR_CLAIM, [saved])
        self.assertEqual(rows[0].status, "UNTESTED")
        self.assertEqual(rows[0].evidence, [context])
        self.assertEqual(rows[0].consensus_summary, "The cited excerpts do not verify the requested paper's latency measurement.")
        self.assertEqual(rows[0].confounding_factor, "")

    async def test_trailing_doi_coalesces_only_matching_threshold_rows(self):
        paper = solar_document()
        setup = (
            "We measured latency on two NVIDIA A100 GPUs during the scheduled benchmark.",
            "The test ran with vLLM deployment and the standard configuration.",
            "Each request included the configured input prompt and a single answer.",
            "The benchmark timed all submitted requests in a controlled test.",
            "Separate setup notes documented the inference workload and environment.",
            "The evaluators repeated the procedure with the same hardware settings.",
        )
        paper["pages"].append({"page": 14, "locator": "PDF page 14", "text": "\n\n".join(setup)})
        context = [cite_quote(paper, quote, place) for quote, place in (
            (setup[0], "PDF page 14"), (setup[1], "PDF page 14"), (HARDWARE, LOCATOR),
            *((quote, "PDF page 14") for quote in setup[2:]),
        )]
        first_draft = {"dimension": "P99 Latency Value", "status": "CONFOUNDED", "summary": "Compare the p99 value."}
        setup_draft = {"dimension": "Hardware setup", "status": "UNTESTED", "summary": "The setup uses two A100 GPUs.",
                       "evidence_indexes": [1, 2, 3]}
        last_draft = {"dimension": "P99 Latency Measurement", "status": "UNTESTED", "summary": "Check p99 latency."}
        no_doi = SOLAR_CLAIM.rsplit(" DOI ", 1)[0]
        scenarios = (
            (SOLAR_CLAIM, [0, 1, 2, 3], [0], [0, 1, 2, 3]),
            (SOLAR_CLAIM, [0, 2], [0, 1, 3, 2], [0, 2, 1, 3]),
            (SOLAR_CLAIM, [0, 1, 2, 3], [0, 4, 5, 6, 7], [0, 1, 2, 3, 4, 5]),
            (no_doi, [0, 1, 2, 3], [0], [0, 1, 2, 3]),
        )
        for question, first, repeated, expected in scenarios:
            evidence, findings = _ground_passages(
                paper, [{"excerpt_id": 1, "stance": "REFUTES"}], [{"locator": LOCATOR, "quote": TABLE}], question,
            )
            sources = [*evidence, *context]
            model = AsyncMock(return_value=({"rows": [
                {**first_draft, "evidence_indexes": first}, setup_draft, {**last_draft, "evidence_indexes": repeated},
            ]}, "stub"))
            with self.subTest(question=question, repeated=repeated), patch("backend.pipeline.json_response", model):
                rows, _, _, _ = await synthesize(question, [_paper(paper, sources, findings=findings)])
                self.assertEqual(rows[0].dimension, "p99 latency threshold")
                self.assertEqual(rows[0].status, "UNTESTED")
                self.assertEqual(rows[0].consensus_summary, "The cited measurement is 2.98 s. This is below 3 s.")
                self.assertEqual(rows[0].evidence, [sources[index] for index in expected])
                self.assertEqual(rows[1].dimension, "Hardware setup")
                self.assertEqual(rows[1].evidence, sources[1:4])
                if question == no_doi:
                    self.assertEqual(len(rows), 3)
                    self.assertEqual(rows[2].dimension, rows[0].dimension)
                    self.assertEqual(rows[2].evidence, [sources[0]])
                else:
                    self.assertEqual(len(rows), 2)

    def test_strict_and_inclusive_thresholds_compare_exact_converted_units(self):
        for comparison, expected in (("at most 2770 ms", "SUPPORTS"), ("below 2770 ms", "REFUTES"),
                                     ("above 2770 ms", "REFUTES"), ("equal to 2770000 µs", "SUPPORTS")):
            with self.subTest(comparison=comparison):
                claim = f"Was the 95th-percentile latency {comparison}?"
                result = compare(claim, TABLE, TABLE)
                self.assertEqual(result.stance, expected)

    def test_table_value_needs_visible_units_and_the_right_scope(self):
        values = "P90 Latency 2.74 P95 Latency 2.77 P99 Latency 2.98 QPS 10.48"
        text = "Metric Value (seconds)\n\n" + values + "\n\n" + HARDWARE
        self.assertIsNone(compare(CLAIM, values, text))
        self.assertIsNone(compare(CLAIM.replace("A100", "H100"), TABLE, TABLE + "\n\n" + HARDWARE))
        self.assertIsNone(compare(CLAIM.replace("Example", "OtherPaper"), TABLE, TABLE + "\n\n" + HARDWARE))
        self.assertIsNone(compare("On real production traffic, p99 latency was below 3 seconds.", TABLE, TABLE))

    def test_ranges_and_planned_thresholds_do_not_become_measurements(self):
        for quote in ("Under load, p99 latency was 2.8–3.1 seconds on the tested hardware.",
                      "Our objective for p99 latency was 2.8 seconds under the tested workload.",
                      "Metric Value (seconds) P95 Latency 2.77 P99 Latency 2.98 ms"):
            with self.subTest(quote=quote):
                self.assertIsNone(compare("Was p99 latency below 3 seconds?", quote, quote))
        self.assertIsNone(compare("Was p99 latency below 3 seconds?", TABLE, TABLE + "\n\nTable 8: Planned objectives."))

    def test_clipped_quotes_and_number_separators_cannot_supply_a_measurement(self):
        target = "p95 end-to-end latency was 18 ms in production"
        self.assertIsNone(compare("In production, was p95 end-to-end latency at most 20 ms?", target,
                                  "For the acceptance exercise, the target " + target + "."))
        cold = "Atlas's p95 latency was 18 ms in the sampled runs."
        context = "Under warm inference, Atlas's throughput doubled. During cold starts, " + cold
        self.assertIsNone(compare("Under warm inference, was Atlas's p95 latency below 20 ms?", cold, context))
        for measurement in ("1,800", "1, 800", "1e3", "1e+3", "1 minute"):
            quote = f"Metric Value (ms) P50 Latency 900 P95 Latency {measurement}"
            with self.subTest(measurement=measurement):
                self.assertIsNone(compare("Was p95 latency below 20 ms?", quote, quote))

    def test_model_columns_require_verified_headers_on_the_same_page(self):
        header = "Metric Large-Model-A Large-Model-B Large-Model-C"
        quote = "P95 Latency (s) 12.34 5.01 8.11"
        paper = document("Table 1: Simulation benchmark\n\n" + header + " " + quote)
        anchor = cite_quote(paper, quote, LOCATOR, "REFUTES")
        labels = cite_quote(paper, header, LOCATOR, "CONTEXT")
        claim = "Large-Model-B's p95 latency was below 6 seconds."
        self.assertIsNone(compare_latency(claim, anchor, paper, normalize))
        self.assertIsNone(compare_latency(claim, anchor, paper, normalize, [labels.model_copy(update={"page": 4, "locator": "PDF page 4"})]))
        self.assertEqual(compare_latency(claim, anchor, paper, normalize, [labels]).stance, "SUPPORTS")

    async def test_synthesis_cannot_reintroduce_wrong_arithmetic_on_fresh_or_saved_evidence(self):
        paper = document(TABLE + "\n\n" + HARDWARE)
        excerpts = [{"excerpt_id": 1, "locator": LOCATOR, "quote": TABLE}]
        evidence, findings = _ground_passages(paper, [{"excerpt_id": 1, "stance": "REFUTES"}], excerpts, CLAIM)
        fresh = _paper(paper, evidence, findings=findings)
        for record, expected in (
            (fresh, "SUPPORTS"),
            (Paper.model_validate_json(_paper(paper, [cite_quote(paper, TABLE, LOCATOR, "REFUTES")]).model_dump_json()), "CONTEXT"),
            (Paper.model_validate_json(fresh.model_dump_json()), "CONTEXT"),
        ):
            model = AsyncMock(return_value=({"rows": [{"dimension": "P99 latency", "status": "CONFOUNDED",
                "summary": "2.98 seconds is above 3 seconds.", "confounder": "At least 3 seconds.", "evidence_indexes": [0]}]}, "stub"))
            with self.subTest(expected=expected), patch("backend.pipeline.json_response", model):
                rows, _, _, _ = await synthesize(CLAIM, [record])
                summary = "The cited measurement is 2.98 s. This is below 3 s."
                if expected == "CONTEXT":
                    summary = "The quoted value is 2.98 s. This is below 3 s. The supplied excerpt leaves the requested setting unresolved."
                self.assertEqual(rows[0].consensus_summary, summary)
                self.assertEqual(rows[0].confounding_factor, "")
                self.assertEqual(rows[0].status, "UNTESTED")
                self.assertEqual(rows[0].evidence, [cite_quote(paper, TABLE, LOCATOR, expected)])

    async def test_cached_replay_value_leaves_live_production_scope_open(self):
        quote = "In a synthetic trace replay, p95 end-to-end latency was 18 milliseconds."
        paper = document(quote)
        evidence = cite_quote(paper, quote, LOCATOR, "SUPPORTS")
        model = AsyncMock(return_value=({"rows": [{"dimension": "P95 end-to-end latency", "status": "UNTESTED",
            "summary": "Production p95 was 18 milliseconds.", "evidence_indexes": [0]}]}, "stub"))
        claim = "In production, was p95 end-to-end latency at most 20 ms?"
        with patch("backend.pipeline.json_response", model):
            rows, _, _, _ = await synthesize(claim, [_paper(paper, [evidence])])
        self.assertEqual(rows[0].evidence, [evidence.model_copy(update={"stance": "CONTEXT"})])
        self.assertEqual(rows[0].status, "UNTESTED")
        self.assertIn("The supplied excerpt leaves the requested setting unresolved.", rows[0].consensus_summary)
