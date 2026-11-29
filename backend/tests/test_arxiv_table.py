from dataclasses import asdict
from decimal import Decimal
import unittest

from backend.arxiv_table import arxiv_table_request, arxiv_table_result


_CANDIDATE = '<tr><td>Orchid-3 (18B)</td><td>128k</td><td><span>74.200</span></td><td>59.80</td></tr>'
_HTML = f"""<!doctype html><main>
<figure id="S4.SS2.T7" class="ltx_table"><div><table>
<thead>
  <tr><th>Models</th><th><table><tr><td>Claimed</td></tr><tr><td>Length</td></tr></table></th><th>64k</th><th>128k</th></tr>
  <tr><th>Benchmark base</th><th>64k</th><th colspan="2">66.5</th></tr>
</thead><tbody>
  <tr><td>Competitor-2</td><td>64k</td><td>94.4</td><td>91.4</td></tr>
  {_CANDIDATE}
</tbody></table></div>
<figcaption><span>Table 7:</span> Long Context Performance (%) of selected models evaluated at length from 64k to 128k.
Each score is computed by averaging accuracy of 9 tasks in <span>BoxEval</span>. Extra explanatory text.</figcaption>
</figure></main>"""


def _claim(
    *, table: str = "7", benchmark: str = "BoxEval", count: str = "9", model: str = "Orchid-3 (18B)",
    context: str = "64k", comparison: str = "is greater than 66.5%.",
) -> str:
    return (f"In Table {table} of {benchmark} (arXiv:2511.12345v2, DOI 10.48550/arXiv.2511.12345), "
            f"{model}'s mean accuracy across the {count} {benchmark} tasks at {context} tokens {comparison}")


class ArxivTableTests(unittest.TestCase):
    def result(self, html: str = _HTML, **claim):
        request = arxiv_table_request(_claim(**claim))
        self.assertIsNotNone(request)
        return arxiv_table_result(html, request)

    def test_preserves_exact_independent_cell_and_reported_decimal(self):
        first, second = self.result(), self.result(context="128k")
        self.assertEqual(asdict(first), {
            "table_anchor": "S4.SS2.T7", "value": "74.200", "metric_header": "Long Context Performance (%)",
            "row_header": "Models", "row_value": "Orchid-3 (18B)", "column_header": "64k",
            "locator": "Table 7", "stance": "SUPPORTS",
        })
        self.assertEqual((second.value, second.column_header, second.stance), ("59.80", "128k", "REFUTES"))
        competitor = self.result(model="Competitor-2")
        self.assertEqual((competitor.value, competitor.row_value), ("94.4", "Competitor-2"))

    def test_comparison_is_exact_and_handles_equality_and_strict_bounds(self):
        self.assertEqual(self.result(comparison="is less than 74.20001%.").stance, "SUPPORTS")
        self.assertEqual(self.result(comparison="is greater than 74.2%.").stance, "REFUTES")
        self.assertEqual(self.result(comparison="is at least 74.2%.").stance, "SUPPORTS")
        self.assertEqual(self.result(comparison="= 74.2000%.").stance, "SUPPORTS")

    def test_question_and_typographic_variants_preserve_scope(self):
        claim = _claim(context="64 K", comparison="under 80 percent?")
        claim = claim.replace("), Orchid-3 (18B)'s", "), was Orchid–3 (18B)’s")
        request = arxiv_table_request(claim)
        self.assertEqual((request.model, request.context_length, request.comparison), ("orchid-3 (18b)", "64k", "<"))
        self.assertEqual(arxiv_table_result(_HTML, request).stance, "SUPPORTS")

    def test_only_explicit_supported_single_metric_is_parsed(self):
        original = _claim()
        phrases = (
            original.replace("mean accuracy", "median accuracy"),
            original.replace("mean accuracy", "mean latency"),
            original.replace("9 BoxEval tasks", "9 Other tasks"),
            original.replace("greater than", "not greater than"),
            original.replace("66.5%", "1.015"),
            original.replace("66.5%", "101.5%"),
            original.replace("64k tokens", "64,000 tokens"),
            original.replace("64k tokens", "128k tokens on retrieval tasks only"),
            original.replace("64k tokens", "64k or 128k tokens"),
            original + " At 128k, it fell short.",
        )
        for text in phrases:
            with self.subTest(text=text):
                self.assertIsNone(arxiv_table_request(text))

    def test_wrong_table_model_context_or_definition_remains_open(self):
        for wrong in (
            {"table": "8"}, {"model": "Orchid-3"}, {"model": "Benchmark base"},
            {"context": "32k"}, {"count": "10"}, {"benchmark": "AnotherBench"},
        ):
            with self.subTest(wrong=wrong):
                self.assertIsNone(self.result(**wrong))
        for changed in (
            _HTML.replace("Table 7:", "Table 8:"),
            _HTML.replace("Long Context Performance (%)", "Mean Latency (ms)"),
            _HTML.replace("averaging accuracy", "taking the maximum accuracy"),
            _HTML.replace("of 9 tasks", "of 9 selected tasks"),
            _HTML.replace("<span>74.200</span>", "101.3"),
            _HTML.replace("<span>74.200</span>", "72-75"),
        ):
            self.assertIsNone(self.result(changed))

    def test_rejects_grouped_ambiguous_or_shifted_coordinates(self):
        ambiguous = (
            _HTML.replace("<th>128k</th>", "<th>64 K</th>"),
            _HTML.replace("<th>128k</th>", '<th colspan="2">128k</th>'),
            _HTML.replace("<th>128k</th>", "<th>Models</th>"),
            _HTML.replace("<th colspan=\"2\">66.5</th>", '<th colspan="2">Accuracy by model family</th>'),
            _HTML.replace(_CANDIDATE, _CANDIDATE + _CANDIDATE),
            _HTML.replace('<td><span>74.200</span></td><td>59.80</td>', '<td colspan="2">74.200</td>'),
            _HTML.replace('<td><span>74.200</span></td>', '<td rowspan="2">74.200</td>'),
            _HTML.replace('<td><span>74.200</span></td>', ''),
            _HTML.replace('<td><span>74.200</span></td>', '<td colspan="1" colspan="2">74.200</td>'),
            _HTML.replace("</figure>", '</figure><div id="S4.SS2.T7"></div>'),
            _HTML.replace("</figure>", '</figure><figure id="A1.T7" class="ltx_table"></figure>'),
            _HTML.replace('</table></div>', '</table><table><tbody></tbody></table></div>'),
        )
        for html in ambiguous:
            with self.subTest(html=html):
                self.assertIsNone(self.result(html))

    def test_ignores_hidden_or_unparseable_proof(self):
        for html in (
            _HTML.replace("<div><table>", "<div hidden><table>"),
            _HTML.replace("<tbody>", '<tbody aria-hidden="true">'),
            _HTML.replace("<span>74.200</span>", '<span style="display: none">74.200</span>'),
            _HTML.replace("<span>74.200</span>", '<template>74.200</template>'),
            _HTML.replace('</td><td>59.80', '<td>59.80'),
            "", _HTML + " " * 8_000_000,
        ):
            self.assertIsNone(self.result(html))

    def test_saved_cell_must_still_match_context_and_threshold(self):
        request = arxiv_table_request(_claim())
        cell = asdict(self.result())
        del cell["table_anchor"]
        self.assertTrue(request.matches_cell(**cell))
        self.assertEqual(request.compare(Decimal("66.5")), "REFUTES")
        for field, wrong in (
            ("locator", "Table 8"), ("row_header", "Dataset"), ("row_value", "Competitor-2"),
            ("column_header", "128k"), ("metric_header", "Latency (ms)"), ("value", "66.5"),
            ("stance", "REFUTES"),
        ):
            with self.subTest(field=field):
                self.assertFalse(request.matches_cell(**{**cell, field: wrong}))
