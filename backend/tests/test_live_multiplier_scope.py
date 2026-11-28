import unittest

from backend.quantization_scope import qualify_cache_precision
from backend.schemas import Evidence, MatrixRow, Paper


HYPOTHESIS = "Four-bit KV cache quantization preserves long-context accuracy for language models across all workloads."


def captured_row() -> MatrixRow:
    """The exact single verified limitation from df35253 live response row 2."""
    return MatrixRow(
        dimension="long-context accuracy across model families",
        status="CONFOUNDED",
        consensus_summary=(
            "The paper 'A JoLT for the KV cache' reports that while some models maintain accuracy, others degrade "
            "significantly—Mistral and OLMoE degrade gradually at 4×, while LLaMA-2 jumps sharply. This suggests "
            "that accuracy is not uniformly preserved across architectures, indicating a confound in model-specific behavior."
        ),
        confounding_factor=(
            "Model architecture and base performance vary significantly, leading to divergent accuracy outcomes under quantization."
        ),
        evidence=[Evidence(
            paper_id="paper-fc347568dedde5bfd068", source_badge="OpenAlex + arXiv", stance="LIMITATION",
            quote=(
                "Beyond the free zone the models diverge: Mistral and OLMoE degrade gradually at 4× "
                "(+5.59% and +3.00%), while LLaMA-2 jumps sharply to"
            ),
            page=6, locator="PDF page 6", url="https://arxiv.org/pdf/2607.12550#page=6", verified=True,
        )],
    )


class LiveMultiplierScopeTests(unittest.TestCase):
    def test_a_directional_ratio_does_not_require_ratio_words_in_the_summary(self):
        source = captured_row()
        for multiplier in ("3", "4", "6"):
            with self.subTest(multiplier=multiplier):
                quote = source.evidence[0].quote.replace("at 4×", f"at {multiplier}×")
                observed = source.evidence[0].model_copy(update={"quote": quote, "stance": "REFUTES"})
                row = source.model_copy(update={
                    "consensus_summary": (
                        "The mechanism remains unresolved. Models diverge in performance. "
                        "This contradicts the hypothesis."
                    ),
                    "evidence": [observed],
                })
                revised = qualify_cache_precision(HYPOTHESIS, row)
                self.assertEqual(revised.status, "UNTESTED")
                self.assertEqual(revised.dimension, f"Reported {multiplier}× comparison")
                self.assertIn(f"degrade gradually at {multiplier}×", revised.consensus_summary)
                self.assertEqual(revised.evidence, [observed.model_copy(update={"stance": "CONTEXT"})])

    def test_paired_ratio_excerpts_leave_fixed_cache_precision_untested(self):
        source = captured_row()
        no_ratio_prose = "The model results differ. This indicates that long-context accuracy varies across architectures."
        observed = source.evidence[0].model_copy(update={"stance": "REFUTES"})
        free_zone = observed.model_copy(update={
            "stance": "SUPPORTS",
            "quote": "Partial Tucker decomposition paired with a rotated low-bit residual holds a 2–3× free zone.",
            "page": 8, "locator": "PDF page 8", "url": "https://arxiv.org/pdf/2607.12550#page=8",
        })
        row = source.model_copy(update={"consensus_summary": no_ratio_prose, "evidence": [observed, free_zone]})
        revised = qualify_cache_precision(HYPOTHESIS, row)
        self.assertEqual(revised.status, "UNTESTED")
        self.assertEqual(revised.dimension, "Reported compression ratios")
        self.assertIn("+5.59% and +3.00%", revised.consensus_summary)
        self.assertIn("2–3× free zone", revised.consensus_summary)
        self.assertIn("4-bit KV cache unresolved", revised.consensus_summary)
        self.assertEqual(revised.evidence, [
            item.model_copy(update={"stance": "CONTEXT"}) for item in row.evidence
        ])
        self.assertIs(qualify_cache_precision(HYPOTHESIS, revised), revised)

        mixed = row.model_copy(update={"evidence": [*row.evidence, free_zone.model_copy(update={
            "quote": "A separate four-bit KV cache retained retrieval accuracy.",
        })]})
        self.assertIs(qualify_cache_precision(HYPOTHESIS, mixed), mixed)
        uncharacterized = row.model_copy(update={"evidence": [observed, free_zone.model_copy(update={
            "quote": "A separate trial produced a lower accuracy score.",
        })]})
        self.assertIs(qualify_cache_precision(HYPOTHESIS, uncharacterized), uncharacterized)

    def test_live_ratio_limitation_preserves_only_the_supported_observation(self):
        row = captured_row()
        revised = qualify_cache_precision(HYPOTHESIS, row)
        self.assertEqual(revised.model_dump(), {
            **row.model_dump(),
            "dimension": "Reported 4× comparison",
            "status": "UNTESTED",
            "consensus_summary": (
                "The cited excerpt reports that Mistral and OLMoE degrade gradually at 4× (+5.59% and +3.00%). "
                "The cited excerpts leave the result for the requested 4-bit KV cache unresolved."
            ),
            "confounding_factor": (
                "The selected excerpts give the multiplier. Cache bit width for that comparison remains unspecified there."
            ),
        })
        self.assertIs(qualify_cache_precision(HYPOTHESIS, revised), revised)

    def test_scope_qualified_ratio_and_independent_results_are_preserved(self):
        row = captured_row()
        for summary in (
            row.consensus_summary.replace("across architectures,", "across architectures, at the reported ratio,"),
            row.consensus_summary.replace("across architectures,", "across architectures, on this benchmark,"),
            "The study reports gradual degradation at 4× and a higher change for LLaMA-2 under that ratio.",
            "Four-bit KV cache results come from a separate evaluation. The paper reports performance differences at 4×.",
        ):
            with self.subTest(summary=summary):
                control = row.model_copy(update={"consensus_summary": summary})
                self.assertIs(qualify_cache_precision(HYPOTHESIS, control), control)

        four_bit = row.evidence[0].model_copy(update={
            "quote": "The four-bit KV cache maintains retrieval accuracy in the same evaluation.",
            "stance": "SUPPORTS",
        })
        combined = row.model_copy(update={"evidence": [*row.evidence, four_bit]})
        self.assertIs(qualify_cache_precision(HYPOTHESIS, combined), combined)
        paper = Paper(paper_id=four_bit.paper_id, title="Same-paper width control", sources=["arXiv"], evidence=[four_bit])
        self.assertIs(qualify_cache_precision(HYPOTHESIS, row, {paper.paper_id: paper}), row)
        mixed = combined.model_copy(update={"evidence": [*row.evidence, four_bit.model_copy(update={"paper_id": "second-study"})]})
        self.assertIs(qualify_cache_precision(HYPOTHESIS, mixed), mixed)

    def test_unverified_or_unmeasured_multipliers_are_unchanged(self):
        row = captured_row()
        selected = row.evidence[0]
        for fields in (
            {"verified": False},
            {"stance": "CONTEXT"},
            {"quote": "The paper proposes testing performance at 4× with a possible decline."},
            {"quote": "Beyond the free zone the models diverge: Mistral and OLMoE degrade gradually at 3× (+5.59% and +3.00%)."},
            {"quote": selected.quote.replace("degrade gradually", "degrade in throughput")},
        ):
            with self.subTest(fields=fields):
                control = row.model_copy(update={"evidence": [selected.model_copy(update=fields)]})
                self.assertIs(qualify_cache_precision(HYPOTHESIS, control), control)

        self.assertIs(qualify_cache_precision("Does INT4 KV cache preserve accuracy across language models?", row), row)
        self.assertIs(qualify_cache_precision("Does 4× cache compression preserve accuracy across language models?", row), row)


if __name__ == "__main__":
    unittest.main()
