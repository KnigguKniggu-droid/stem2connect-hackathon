import unittest

from backend.quantization_scope import (
    qualify_cache_precision, qualify_fp4_cache_scope, qualify_weight_findings, qualify_weight_scope,
)
from backend.schemas import Evidence, MatrixRow, Paper, PaperFinding


HYPOTHESIS = "Four-bit KV cache quantization preserves long-context accuracy for language models across all workloads."
JOLT_URL = "https://arxiv.org/pdf/2607.12550"
QJL_URL = "https://doi.org/10.1609/aaai.v39i24.34773"
JET_URL = "https://arxiv.org/pdf/2611.01022"
JET_ID = "paper-acbd853f48f7f5c3f8c6"
NVFP4_SCOPE = "The verified setup identifies NVFP4 cache storage, which uses four-bit floating-point values."


def jolt_row():
    """The exact second matrix row emitted by the Windows 727604f capture."""
    passages = (
        (1, "REFUTES", "Across five models from four architecture families, covering multi-head attention, "
                        "grouped-query attention, and mixture-of-experts architecture, JoLT achieves 2–3× compression with less than"),
        (6, "REFUTES", "Beyond the free zone the models diverge: Mistral and OLMoE degrade gradually at 4× "
                        "(+5.59% and +3.00%), while LLaMA-2 jumps sharply to"),
        (6, "SUPPORTS", "on five models spanning four families. ∆% is relative to each model’s own uncompressed baseline."),
    )
    return MatrixRow(
        dimension="long-context accuracy",
        status="CONFOUNDED",
        consensus_summary=(
            "Paper 'A JoLT for the KV cache' shows that beyond a certain threshold, models like Mistral and OLMoE "
            "degrade gradually at 4× compression (+5.59% and +3.00%), while LLaMA-2 shows sharp degradation. "
            "This contradicts the claim of consistent accuracy across all workloads and models."
        ),
        confounding_factor=(
            "The performance degradation is architecture-specific and occurs at higher compression ratios, "
            "indicating that accuracy is not universally preserved under all conditions."
        ),
        evidence=[
            Evidence(
                paper_id="paper-fc347568dedde5bfd068", source_badge="OpenAlex + arXiv", stance=stance, quote=quote,
                page=page, locator=f"PDF page {page}", url=f"{JOLT_URL}#page={page}", verified=True,
            )
            for page, stance, quote in passages
        ],
    )


def qjl_row():
    """The exact fourth matrix row emitted by the Windows 727604f capture."""
    passages = (
        ("REFUTES", "fivefold reduction in KV cache memory usage without compromising accuracy, all while achieving faster runtime."),
        ("CONTEXT", "When applied across various LLMs and NLP tasks to quantize the KV cache to only 3 bits, "
                    "QJL demonstrates a more than"),
        ("LIMITATION", "In contrast to existing methods, QJL eliminates memory overheads by removing the need for "
                       "storing quantization constants."),
    )
    return MatrixRow(
        dimension="memory efficiency",
        status="CONFOUNDED",
        consensus_summary=(
            "Paper 'QJL' claims a fivefold reduction in KV cache memory usage without compromising accuracy when "
            "quantizing to 3 bits. This contradicts the hypothesis, which specifies four-bit quantization and does "
            "not support memory reduction claims for four-bit at the same level."
        ),
        confounding_factor=(
            "The method (QJL) uses 3-bit quantization, not four-bit, and the claim of fivefold reduction is not "
            "directly applicable to four-bit or long-context scenarios."
        ),
        evidence=[
            Evidence(
                paper_id="paper-0114812b026b342fc43a", source_badge="OpenAlex + CORE", stance=stance, quote=quote,
                locator="Abstract", url=QJL_URL, verified=True,
            )
            for stance, quote in passages
        ],
    )


def with_quote(row, quote):
    return row.evidence[0].model_copy(update={"quote": quote})


def fresh_jolt_row():
    """The exact JoLT row emitted by the Windows 45056ba capture."""
    return jolt_row().model_copy(update={
        "dimension": "generalization across models and contexts",
        "consensus_summary": (
            "Paper-fc347568dedde5bfd068 shows that models diverge beyond a certain compression ratio: Mistral and OLMoE "
            "degrade gradually at 4×, while LLaMA-2 jumps sharply. This indicates inconsistent performance across models, "
            "contradicting the claim of uniform accuracy preservation."
        ),
        "confounding_factor": (
            "Performance degradation is model-specific and not uniform, indicating that accuracy preservation is not "
            "generalizable across architectures."
        ),
    })


def fresh_qjl_row():
    """The exact QJL row emitted by the Windows 45056ba capture."""
    row = qjl_row()
    return row.model_copy(update={
        "dimension": "memory reduction without accuracy loss",
        "consensus_summary": (
            "Paper-0114812b026b342fc43a claims a fivefold reduction in memory usage without compromising accuracy, "
            "but this is for 3-bit quantization, not four-bit. The claim is inconsistent with the hypothesis's focus "
            "on four-bit quantization and lacks validation for 4-bit or long-context scenarios."
        ),
        "confounding_factor": (
            "The method (QJL) targets 3-bit quantization and eliminates memory overheads via removal of quantization "
            "constants; no evidence supports 4-bit performance or accuracy under memory constraints."
        ),
        "evidence": [*row.evidence, row.evidence[1].model_copy(update={
            "quote": "An effective approach to compress KV cache is quantization.",
        })],
    })


def uncatalogued_multiplier_rows():
    """The two Windows JoLT rows that cite p6 without a compression caption."""
    row = jolt_row()
    return [
        row.model_copy(update={
            "dimension": "long-context retrieval accuracy",
            "consensus_summary": (
                "While some models show stable performance at 4-bit precision, others degrade significantly—Mistral "
                "and OLMoE degrade gradually at 4× compression, while LLaMA-2 shows sharp degradation, indicating "
                "inconsistent accuracy across architectures."
            ),
            "confounding_factor": "Model architecture and attention design vary across models, leading to divergent performance under quantization.",
            "evidence": row.evidence[1:],
        }),
        row.model_copy(update={
            "dimension": "model architecture robustness",
            "consensus_summary": (
                "While the four-bit KV cache shows accuracy in multiple architectures (e.g., Llama, Qwen), the "
                "performance degradation observed in some models (e.g., LLaMA-2 at 4× compression) suggests variability. "
                "The hypothesis assumes uniform accuracy, but evidence shows divergent outcomes across architectures."
            ),
            "confounding_factor": (
                "Performance varies significantly across model families, with some models degrading sharply under "
                "higher compression, indicating architecture-specific sensitivity."
            ),
            "evidence": row.evidence[1:],
        }),
    ]


def mixed_multiplier_context_case():
    """The exact JoLT and FlagRot row emitted by the Windows 4decd7f capture."""
    jolt = jolt_row().evidence[1]
    flagrot = [
        Evidence(
            paper_id="paper-5d5394c062d63eca4b35", source_badge="OpenAlex + arXiv",
            stance="SUPPORTS", quote=quote, page=page, locator=f"PDF page {page}",
            url=f"https://arxiv.org/pdf/2611.03992#page={page}", verified=True,
        )
        for page, quote in (
            (6, "Benchmark Model BF16 →KIVI →Ours Fixed-mode gain Per-key gain RULER 128k Llama-3.1-8B-It "
                "73.7 →62.3 →65.2 +2.5 [+0.9, +4.1] +2.9 [+1.2, +4.5] LongBench"),
            (2, "Third, we show that selection lowers the error of the encoders we test: at 2.5 bits per value "
                "it lowers the twelve-model"),
        )
    ]
    row = MatrixRow(
        dimension="accuracy preservation across models and context lengths",
        status="CONFOUNDED",
        consensus_summary=(
            "The claim that four-bit KV cache preserves accuracy across all workloads is contradicted by results "
            "showing significant degradation in specific models (e.g., LLaMA-2) at higher context lengths and compression ratios."
        ),
        confounding_factor="Model-specific and architecture-specific degradation patterns; no uniform accuracy preservation observed.",
        evidence=[jolt, *flagrot],
    )
    papers = [
        Paper(
            paper_id=jolt.paper_id, title="A JoLT for the KV cache: Near-Lossless KV Cache Compression via Joint Rank-bit Allocation",
            sources=["OpenAlex", "arXiv"], evidence=jolt_row().evidence,
        ),
        Paper(
            paper_id=flagrot[0].paper_id, title="FlagRot: Selective Rotation for Low-Bit KV Caches",
            sources=["OpenAlex", "arXiv"], evidence=flagrot,
        ),
    ]
    return row, {paper.paper_id: paper for paper in papers}


def fp4_case():
    """Jet-QSparse row and its exact precision excerpt from the 45056ba capture."""
    passages = (
        (1, "Across four hybrid LLMs, a budget of 128 blocks per KV head shows no detected accuracy loss on the evaluated mathematical reasoning,"),
        (10, "At N = 128, all four models meet the five-benchmark ac- curacy criterion; this budget covers 44–83% of reference reasoning/coding contexts per"),
        (9, "At N = 64, all 20 comparisons with dense NVFP4 show no detected loss."),
    )
    row = MatrixRow(
        dimension="accuracy under 4-bit sparse attention and long context",
        status="CONFOUNDED",
        consensus_summary=(
            "Paper-acbd853f48f7f5c3f8c6 reports no accuracy loss at 128 blocks per KV head for mathematical reasoning "
            "across four hybrid LLMs, but uses FP4 (not 4-bit KV cache) and evaluates only on reasoning tasks. "
            "The context length is not specified, and the workloads are not diverse."
        ),
        confounding_factor=(
            "The metric (mathematical reasoning) is narrow; no evaluation of long-context or diverse workloads is "
            "provided. The use of FP4 (floating-point) differs from integer 4-bit quantization."
        ),
        evidence=[
            Evidence(
                paper_id=JET_ID, source_badge="Semantic Scholar + arXiv", stance="SUPPORTS", quote=quote,
                page=page, locator=f"PDF page {page}", url=f"{JET_URL}#page={page}", verified=True,
            )
            for page, quote in passages
        ],
    )
    paper = Paper(
        paper_id=JET_ID, title="Jet-QSparse: Accelerating Agentic LLM Inference with 4-Bit Sparse Attention",
        sources=["Semantic Scholar", "arXiv"], setup_evidence={
            "precision": row.evidence[0].model_copy(update={
                "quote": "NVFP4 cache storage with native FP4 query– key computation on Blackwell tensor",
                "stance": "CONTEXT",
            }),
        },
    )
    return row, paper


class QuantizationPrecisionTests(unittest.TestCase):
    def assert_citation_identity(self, original, revised):
        self.assertEqual(
            [entry.model_dump(exclude={"stance"}) for entry in revised.evidence],
            [entry.model_dump(exclude={"stance"}) for entry in original.evidence],
        )
        self.assertEqual(revised.status, original.status)
        self.assertEqual(revised.visual_audit_note, original.visual_audit_note)
        self.assertIs(qualify_cache_precision(HYPOTHESIS, revised), revised)

    def test_recorded_compression_ratio_cannot_refute_a_four_bit_claim(self):
        row = jolt_row()
        revised = qualify_cache_precision(HYPOTHESIS, row)
        self.assertEqual(revised.dimension, "Cited comparison at 4× compression")
        self.assertIn("Mistral and OLMoE degrade gradually at 4× compression (+5.59% and +3.00%)", revised.consensus_summary)
        self.assertIn("LLaMA-2", revised.consensus_summary)
        self.assertIn("requested 4-bit KV cache unresolved", revised.consensus_summary)
        self.assertIn("Cache bit width remains unspecified", revised.confounding_factor)
        self.assertNotIn("contradicts", revised.consensus_summary)
        self.assertNotIn("perplexity", revised.consensus_summary)
        self.assertNotIn("1,024", revised.consensus_summary)
        self.assertEqual([entry.stance for entry in revised.evidence], ["CONTEXT"] * 3)
        self.assert_citation_identity(row, revised)

    def test_recorded_other_cache_width_preserves_reported_result_as_context(self):
        row = qjl_row()
        revised = qualify_cache_precision(HYPOTHESIS, row)
        self.assertEqual(revised.dimension, row.dimension)
        self.assertIn("fivefold reduction in KV cache memory usage without compromising accuracy", revised.consensus_summary)
        self.assertIn("quantizing to 3 bits", revised.consensus_summary)
        self.assertIn("requested 4-bit KV cache unresolved", revised.consensus_summary)
        self.assertNotIn("contradicts", revised.consensus_summary)
        self.assertEqual([entry.stance for entry in revised.evidence], ["CONTEXT", "CONTEXT", "LIMITATION"])
        self.assert_citation_identity(row, revised)

    def test_fresh_ratio_colon_and_conflict_tail_keep_the_scoped_result(self):
        row = fresh_jolt_row()
        revised = qualify_cache_precision(HYPOTHESIS, row)
        self.assertEqual(revised.dimension, "Cited comparison at 4× compression")
        self.assertEqual(
            revised.consensus_summary,
            row.consensus_summary.split(" This indicates")[0]
            + " The cited excerpts leave the result for the requested 4-bit KV cache unresolved.",
        )
        self.assertNotIn("perplexity", revised.consensus_summary)
        self.assertNotIn("1,024", revised.consensus_summary)
        self.assertEqual([entry.stance for entry in revised.evidence], ["CONTEXT"] * 3)
        self.assert_citation_identity(row, revised)

    def test_compression_ratio_can_be_named_in_another_sentence_of_the_summary(self):
        row = fresh_jolt_row()
        observation = "The paper compares models across compression ratios. Changes differ at 4×, with larger degradation for LLaMA-2."
        candidate = row.model_copy(update={
            "consensus_summary": f"{observation} This indicates inconsistent results, contradicting the hypothesis.",
        })
        revised = qualify_cache_precision(HYPOTHESIS, candidate)
        self.assertEqual(
            revised.consensus_summary,
            f"{observation} The cited excerpts leave the result for the requested 4-bit KV cache unresolved.",
        )
        self.assert_citation_identity(candidate, revised)

    def test_fresh_other_width_preserves_safe_negation_and_fivefold_result(self):
        row = fresh_qjl_row()
        revised = qualify_cache_precision(HYPOTHESIS, row)
        self.assertEqual(revised.dimension, row.dimension)
        self.assertEqual(
            revised.consensus_summary,
            row.consensus_summary.split(" The claim is inconsistent")[0]
            + " The cited excerpts leave the result for the requested 4-bit KV cache unresolved.",
        )
        self.assertIn("fivefold reduction", revised.consensus_summary)
        self.assertIn("3-bit quantization, not four-bit", revised.consensus_summary)
        self.assertEqual([entry.stance for entry in revised.evidence], ["CONTEXT", "CONTEXT", "LIMITATION", "CONTEXT"])
        self.assert_citation_identity(row, revised)

    def test_directional_evidence_can_qualify_other_linkage_to_the_hypothesis(self):
        row = jolt_row()
        observation = "JoLT reports model-specific changes at 4× compression."
        paraphrase = row.model_copy(update={
            "consensus_summary": f"{observation} The reported pattern makes the hypothesis doubtful.",
        })
        revised = qualify_cache_precision(HYPOTHESIS, paraphrase)
        self.assertEqual(
            revised.consensus_summary,
            f"{observation} The cited excerpts leave the result for the requested 4-bit KV cache unresolved.",
        )
        self.assert_citation_identity(paraphrase, revised)
        neutral = paraphrase.model_copy(update={
            "evidence": [item.model_copy(update={"stance": "CONTEXT"}) for item in paraphrase.evidence],
        })
        self.assertIs(qualify_cache_precision(HYPOTHESIS, neutral), neutral)

    def test_explicit_requested_cache_width_keeps_direction_even_with_ratio(self):
        row = jolt_row()
        for width in ("four-bit", "4-bit", "INT4", "FP4"):
            with self.subTest(width=width):
                matching = with_quote(row, f"The {width} KV cache result is explicitly reported at 4× compression.")
                same_study = row.model_copy(update={"evidence": [*row.evidence, matching]})
                self.assertIs(qualify_cache_precision(HYPOTHESIS, same_study), same_study)

    def test_separately_scoped_ratio_and_mixed_paper_results_are_unchanged(self):
        row = jolt_row()
        explicit_width = Evidence(
            paper_id="paper-a52a9720997ea53d63bb", source_badge="OpenAlex + arXiv", stance="SUPPORTS",
            quote="Across models from 3B to 14B and contexts to 32k tokens, the four-bit KV cache maintains accuracy under storage and crossbar noise",
            page=1, locator="PDF page 1", url="https://arxiv.org/pdf/2609.05764#page=1", verified=True,
        )
        controls = (
            row.model_copy(update={"consensus_summary": "JoLT Table 1 reports model-specific perplexity changes at 4× compression."}),
            row.model_copy(update={"consensus_summary": "In the separate 64K RULER comparison, JoLT reports a 0.90-point decline at 4× compression."}),
            row.model_copy(update={"consensus_summary": "The selected excerpts do not establish a contradiction about four-bit KV cache accuracy."}),
            row.model_copy(update={
                "consensus_summary": (
                    "Interface-Aware reports four-bit KV cache results through 32K. "
                    "Separately, JoLT reports a model-specific result at 4× compression."
                ),
                "evidence": [*row.evidence, explicit_width],
            }),
            row.model_copy(update={"evidence": [*row.evidence, explicit_width]}),
        )
        for control in controls:
            with self.subTest(prose=control.consensus_summary, papers=len({item.paper_id for item in control.evidence})):
                self.assertIs(qualify_cache_precision(HYPOTHESIS, control), control)

    def test_existing_precision_qualifier_stays_unchanged(self):
        row = fresh_qjl_row()
        for prose in (
            "QJL reports memory reductions at three bits. The results do not establish a contradiction of the hypothesis.",
            "For scope relative to the hypothesis, the cited result concerns 3-bit quantization, not four-bit.",
            "The three-bit evaluation leaves the outcome for the hypothesis unresolved.",
        ):
            with self.subTest(prose=prose):
                control = row.model_copy(update={"consensus_summary": prose})
                self.assertIs(qualify_cache_precision(HYPOTHESIS, control), control)

    def test_width_from_a_different_locator_or_an_unverified_passage_does_not_bind(self):
        row = qjl_row()
        _, anchor, _ = row.evidence
        for context in (anchor.model_copy(update={"locator": "Separate evaluation"}),
                        anchor.model_copy(update={"verified": False})):
            with self.subTest(locator=context.locator, verified=context.verified):
                mixed = row.model_copy(update={"evidence": [row.evidence[0], context, row.evidence[2]]})
                self.assertIs(qualify_cache_precision(HYPOTHESIS, mixed), mixed)

    def test_unknown_range_fractional_or_noncompression_quantities_preserve_prior_rows(self):
        ratio = jolt_row()
        for hypothesis in ("Does the KV cache preserve retrieval accuracy?", f"{HYPOTHESIS} Compare it with a 3-bit KV cache."):
            with self.subTest(hypothesis=hypothesis):
                self.assertIs(qualify_cache_precision(hypothesis, ratio), ratio)
        cases = (
            with_quote(ratio, "Throughput improves at 4× speedup under the compression experiment."),
            with_quote(ratio, "The compression experiment uses a 2.5-bit KV cache with a value at 4× compression."),
            with_quote(ratio, "The compression experiment compares an arbitrary setting at 3.4× compression."),
        )
        for evidence in cases:
            with self.subTest(quote=evidence.quote):
                ambiguous = ratio.model_copy(update={"evidence": [ratio.evidence[0], evidence]})
                self.assertIs(qualify_cache_precision(HYPOTHESIS, ambiguous), ambiguous)

    def test_ranges_and_alternatives_with_one_bit_suffix_remain_ambiguous(self):
        ratio = jolt_row()
        for width in ("three to four-bit", "3–4-bit", "3 or 4-bit"):
            with self.subTest(hypothesis_width=width):
                hypothesis = HYPOTHESIS.replace("Four-bit", width)
                self.assertIs(qualify_cache_precision(hypothesis, ratio), ratio)

        row = qjl_row()
        for width in ("two to three-bit", "2–3-bit", "4 or 3-bit", "3 or 4-bit"):
            with self.subTest(evidence_width=width):
                context = row.evidence[1].model_copy(update={"quote": f"The study evaluated a {width} KV cache."})
                ambiguous = row.model_copy(update={"evidence": [row.evidence[0], context, row.evidence[2]]})
                self.assertIs(qualify_cache_precision(HYPOTHESIS, ambiguous), ambiguous)


class FP4CacheScopeTests(unittest.TestCase):
    def test_exact_live_row_uses_verified_storage_scope_without_combining_block_results(self):
        row, paper = fp4_case()
        revised = qualify_fp4_cache_scope(HYPOTHESIS, row, {paper.paper_id: paper})
        self.assertEqual(revised.model_dump(), {
            **row.model_dump(),
            "dimension": "Four-bit floating-point cache storage",
            "consensus_summary": NVFP4_SCOPE,
            "confounding_factor": "",
            "evidence": [{**item.model_dump(), "stance": "CONTEXT"} for item in row.evidence],
        })
        self.assertIs(qualify_fp4_cache_scope(HYPOTHESIS, revised, {paper.paper_id: paper}), revised)

    def test_independent_complete_quote_preserves_the_separate_64_block_observation(self):
        row, paper = fp4_case()
        exact_64 = row.evidence[2].quote
        scoped = row.model_copy(update={
            "consensus_summary": f"{row.consensus_summary} {exact_64} This verifies all 128-block results.",
            "visual_audit_note": "Browser plot suggestions for review.",
        })
        revised = qualify_fp4_cache_scope(HYPOTHESIS, scoped, {paper.paper_id: paper})
        self.assertEqual(revised.consensus_summary, f"{NVFP4_SCOPE} {exact_64}")
        self.assertIs(revised.evidence[2], row.evidence[2])
        self.assertEqual([item.stance for item in revised.evidence], ["CONTEXT", "CONTEXT", "SUPPORTS"])
        self.assertEqual(revised.visual_audit_note, scoped.visual_audit_note)

    def test_int4_matching_scope_mixed_papers_and_other_widths_stay_unchanged(self):
        row, paper = fp4_case()
        papers = {paper.paper_id: paper}
        for hypothesis in (
            "Does the INT4 KV cache preserve retrieval accuracy?",
            "Does the four-bit KV cache using integer quantization preserve retrieval accuracy?",
            "Does the FP4 KV cache preserve retrieval accuracy?",
            "Does the three to four-bit KV cache preserve retrieval accuracy?",
            "Does the 2-bit KV cache preserve retrieval accuracy?",
        ):
            with self.subTest(hypothesis=hypothesis):
                self.assertIs(qualify_fp4_cache_scope(hypothesis, row, papers), row)

        mixed = row.model_copy(update={"evidence": [
            *row.evidence, row.evidence[0].model_copy(update={"paper_id": "other-study"}),
        ]})
        self.assertIs(qualify_fp4_cache_scope(HYPOTHESIS, mixed, papers), mixed)

    def test_correct_storage_description_or_integer_distinction_stays_unchanged(self):
        row, paper = fp4_case()
        for summary in (
            "The NVFP4 cache uses a four-bit floating-point storage format.",
            "FP4 is not an INT4 KV cache format.",
            "FP4 (not 4-bit integer KV cache) appears in the comparison.",
        ):
            with self.subTest(summary=summary):
                scoped = row.model_copy(update={"consensus_summary": summary})
                self.assertIs(qualify_fp4_cache_scope(HYPOTHESIS, scoped, {paper.paper_id: paper}), scoped)

    def test_unverified_ambiguous_or_compute_only_setup_stays_unchanged(self):
        row, paper = fp4_case()
        precision = paper.setup_evidence["precision"]
        invalid_setups = (
            {},
            {"precision": precision.model_copy(update={"verified": False})},
            {"precision": precision.model_copy(update={"paper_id": "other-study"})},
            {"precision": with_quote(row, "The setup runs native FP4 query-key computation on Blackwell tensor cores.")},
            {"precision": with_quote(row, "We may use NVFP4 cache storage or BF16 cache storage.")},
            {"precision": with_quote(row, "The paper does not evaluate NVFP4 cache storage.")},
            {"precision": with_quote(row, "The study describes NVFP4 cache storage and FP16 cache storage.")},
        )
        for setup in invalid_setups:
            with self.subTest(setup=setup):
                unknown = paper.model_copy(update={"setup_evidence": setup})
                self.assertIs(qualify_fp4_cache_scope(HYPOTHESIS, row, {paper.paper_id: unknown}), row)


class MultiplierWithoutCaptionTests(unittest.TestCase):
    def test_both_captured_rows_keep_only_the_cited_multiplier_observation(self):
        for row in uncatalogued_multiplier_rows():
            with self.subTest(dimension=row.dimension):
                revised = qualify_cache_precision(HYPOTHESIS, row)
                self.assertEqual(revised.model_dump(), {
                    **row.model_dump(),
                    "dimension": "Reported 4× comparison",
                    "consensus_summary": (
                        "The cited excerpt reports that Mistral and OLMoE degrade gradually at 4× (+5.59% and +3.00%). "
                        "The cited excerpts leave the result for the requested 4-bit KV cache unresolved."
                    ),
                    "confounding_factor": (
                        "The selected excerpts give the multiplier. Cache bit width for that comparison remains unspecified there."
                    ),
                    "evidence": [{**item.model_dump(), "stance": "CONTEXT"} for item in row.evidence],
                })
                self.assertNotIn("compression", revised.consensus_summary)
                self.assertNotIn("accuracy", revised.consensus_summary)
                self.assertIs(qualify_cache_precision(HYPOTHESIS, revised), revised)

    def test_matching_width_in_verified_evidence_or_an_independent_anchor_does_not_switch_scope(self):
        row = uncatalogued_multiplier_rows()[0]
        width = row.evidence[0].model_copy(update={
            "quote": "Using a four-bit KV cache, the same experiments measured accuracy before and after compression.",
        })
        selected = row.model_copy(update={"evidence": [*row.evidence, width]})
        self.assertIs(qualify_cache_precision(HYPOTHESIS, selected), selected)

        paper = Paper(
            paper_id=width.paper_id, title="JoLT control", sources=["arXiv"], evidence=row.evidence,
            setup_evidence={"precision": width},
        )
        self.assertIs(qualify_cache_precision(HYPOTHESIS, row, {paper.paper_id: paper}), row)
        unverified = paper.model_copy(update={"setup_evidence": {"precision": width.model_copy(update={"verified": False})}})
        self.assertEqual(qualify_cache_precision(HYPOTHESIS, row, {paper.paper_id: unverified}).dimension, "Reported 4× comparison")

    def test_qualified_speed_ambiguous_width_and_mixed_paper_comparisons_are_preserved(self):
        row = uncatalogued_multiplier_rows()[0]
        variants = (
            "While one setup uses four-bit KV caches, a separate performance experiment reports a 4× compression ratio.",
            "While one group shows stable accuracy at 4-bit precision, an independent 4× compression comparison reports variability.",
            "While some models show stable accuracy at 4-bit precision, the 4× compression outcome does not establish a four-bit result.",
            "While some models achieve stable latency at 4-bit precision, other results show 4× compression.",
            "While some models show stable throughput at 4-bit precision, other results show 4× compression.",
            "While some models show stable accuracy at 3 or 4-bit precision, other results show 4× compression.",
        )
        for summary in variants:
            with self.subTest(summary=summary):
                control = row.model_copy(update={"consensus_summary": summary})
                self.assertIs(qualify_cache_precision(HYPOTHESIS, control), control)

        other_width = row.evidence[1].model_copy(update={
            "paper_id": "other-study", "quote": "The four-bit KV cache maintained accuracy on its evaluated tasks.",
        })
        mixed = row.model_copy(update={"evidence": [*row.evidence, other_width]})
        self.assertIs(qualify_cache_precision(HYPOTHESIS, mixed), mixed)
        self.assertIs(qualify_cache_precision("Does an INT4 KV cache preserve accuracy across models?", row), row)

    def test_directional_same_number_anchor_is_required_before_neutralizing(self):
        row = uncatalogued_multiplier_rows()[0]
        ratio = row.evidence[0]
        variants = (
            ratio.model_copy(update={"stance": "CONTEXT"}),
            ratio.model_copy(update={"verified": False}),
            ratio.model_copy(update={"quote": "The benchmarks differ by model at 3× (+4.10%)."}),
            ratio.model_copy(update={"quote": "The reported latency changes at 4× (+5.59% and +3.00%)."}),
        )
        for variant in variants:
            with self.subTest(variant=variant):
                control = row.model_copy(update={"evidence": [variant, row.evidence[1]]})
                self.assertIs(qualify_cache_precision(HYPOTHESIS, control), control)

    def test_nonassertive_excerpt_does_not_turn_a_model_observation_into_a_fact(self):
        row = uncatalogued_multiplier_rows()[0]
        original = row.evidence[0]
        possible = original.model_copy(update={
            "quote": "The theoretical scenario asks whether Mistral and OLMoE degrade gradually at 4× (+5.59% and +3.00%).",
        })
        candidate = row.model_copy(update={"evidence": [possible, row.evidence[1]]})
        updated = qualify_cache_precision(HYPOTHESIS, candidate)
        self.assertNotIn("Mistral", updated.consensus_summary)
        self.assertNotIn("5.59%", updated.consensus_summary)


class MixedMultiplierContextTests(unittest.TestCase):
    def test_exact_capture_leaves_the_unbound_four_bit_context_result_unresolved(self):
        row, papers = mixed_multiplier_context_case()
        revised = qualify_cache_precision(HYPOTHESIS, row, papers)
        self.assertEqual(revised.model_dump(), {
            **row.model_dump(),
            "consensus_summary": (
                "The multiplier passage includes LLaMA-2 in a 4× comparison. It reports that Mistral and OLMoE "
                "degrade gradually at 4× (+5.59% and +3.00%). Another cited excerpt reports RULER at 128K for "
                "Llama-3.1-8B-It. Another excerpt from that study mentions 2.5 bits per value. The cited excerpts "
                "leave the requested 4-bit KV-cache result for LLaMA-2 at higher context lengths unresolved."
            ),
            "confounding_factor": (
                "The cited context length belongs to a different model. The multiplier excerpt leaves cache precision unspecified."
            ),
            "evidence": [{**item.model_dump(), "stance": "CONTEXT"} for item in row.evidence],
        })
        self.assertIs(qualify_cache_precision(HYPOTHESIS, revised, papers), revised)

    def test_verified_requested_width_and_matching_model_context_preserve_comparisons(self):
        row, papers = mixed_multiplier_context_case()
        ratio, table, precision = row.evidence
        actual_four_bit = "At 128K tokens of context, LLaMA-2 accuracy declines with a four-bit KV cache."
        controls = (
            [ratio.model_copy(update={"quote": actual_four_bit}), table, precision],
            [ratio, table, precision.model_copy(update={"quote": "At 4.0 bits per value, the encoder retains accuracy."})],
            [ratio, table.model_copy(update={"quote": table.quote.replace("Llama-3.1-8B-It", "Llama-2-7B")}), precision],
            [ratio, table, precision, ratio.model_copy(update={"quote": "LLaMA-2 is tested at 128K tokens.", "stance": "CONTEXT"})],
        )
        for evidence in controls:
            with self.subTest(evidence=evidence):
                control = row.model_copy(update={"evidence": evidence})
                self.assertIs(qualify_cache_precision(HYPOTHESIS, control, papers), control)
        for item, quote in ((ratio, actual_four_bit), (table, "The four-bit KV cache preserves accuracy on RULER.")):
            anchor = item.model_copy(update={"quote": quote})
            paper = papers[item.paper_id]
            with_anchor = {**papers, item.paper_id: paper.model_copy(update={"setup_evidence": {"precision": anchor}})}
            self.assertIs(qualify_cache_precision(HYPOTHESIS, row, with_anchor), row)

    def test_missing_or_disconnected_anchors_preserve_the_input(self):
        row, papers = mixed_multiplier_context_case()
        ratio, table, precision = row.evidence
        controls = (
            [ratio.model_copy(update={"quote": "Other models degrade at 4×. Appendix discusses LLaMA-2."}), table, precision],
            [ratio.model_copy(update={"quote": ratio.quote.replace("4×", "3×")}), table, precision],
            [ratio, table.model_copy(update={"quote": table.quote.replace("RULER 128k", "LongBench 128k")}), precision],
            [ratio, table, precision.model_copy(update={"verified": False})],
            [ratio, table, precision.model_copy(update={"locator": table.locator})],
            [ratio, table, precision.model_copy(update={"paper_id": ratio.paper_id})],
        )
        for evidence in controls:
            with self.subTest(evidence=evidence):
                control = row.model_copy(update={"evidence": evidence})
                self.assertIs(qualify_cache_precision(HYPOTHESIS, control, papers), control)
        self.assertIs(qualify_cache_precision(HYPOTHESIS, row, {}), row)

    def test_already_scoped_uncertain_and_format_specific_claims_are_preserved(self):
        row, papers = mixed_multiplier_context_case()
        summaries = (
            "JoLT reports a 4× comparison and FlagRot separately reports results on RULER at 128K.",
            f"It remains uncertain whether {row.consensus_summary[0].lower()}{row.consensus_summary[1:-1]}.",
            row.consensus_summary.replace("compression ratios", "latency"),
            row.consensus_summary.replace("is contradicted", "is not contradicted"),
            row.consensus_summary.replace("four-bit KV cache", "3 or 4-bit KV cache"),
        )
        for summary in summaries:
            with self.subTest(summary=summary):
                control = row.model_copy(update={"consensus_summary": summary})
                self.assertIs(qualify_cache_precision(HYPOTHESIS, control, papers), control)
        for hypothesis in (
            "INT4 KV cache quantization preserves long-context accuracy.",
            "Three to four-bit KV cache quantization preserves long-context accuracy.",
        ):
            self.assertIs(qualify_cache_precision(hypothesis, row, papers), row)


def mixed_oscar_case():
    """JoLT and OSCAR evidence from the da97825 Windows capture."""
    ratio = jolt_row().evidence[1]
    oscar = Evidence(
        paper_id="paper-04532ad76ed93ec46756", source_badge="OpenAlex", stance="REFUTES",
        quote=(
            "Table 3: Long-context retrieval accuracy on RULER-NIAH [42] across context lengths from "
            "4k to 128k tokens, on the Group B serving-compatible baselines."
        ),
        page=7, locator="PDF page 7", url="https://arxiv.org/pdf/2605.17757#page=7", verified=True,
    )
    row = MatrixRow(
        dimension="long-context accuracy", status="CONFOUNDED",
        consensus_summary=(
            "The 2-bit KV cache shows significant degradation in long-context retrieval accuracy on RULER-NIAH, "
            "with models like LLaMA-2 experiencing sharp drops at 4× compression. This contradicts the claim "
            "that four-bit quantization preserves accuracy across all workloads."
        ),
        confounding_factor=(
            "Evaluation is limited to specific models and context lengths (4k to 128k), "
            "with performance divergence across architectures."
        ),
        evidence=[ratio, oscar],
    )
    precision = oscar.model_copy(update={
        "stance": "CONTEXT", "page": 1, "locator": "PDF page 1",
        "url": "https://arxiv.org/pdf/2605.17757#page=1",
        "quote": "Offline Spectral Covariance-Aware Rotation for 2-bit KV Cache Quantization Zhongzhu Zhou∗,1,2 Donglin",
    })
    return row, {
        ratio.paper_id: Paper(paper_id=ratio.paper_id, title="A JoLT for the KV cache", sources=["arXiv"], evidence=[ratio]),
        oscar.paper_id: Paper(
            paper_id=oscar.paper_id, title="OSCAR: Offline Spectral Covariance-Aware Rotation for 2-bit KV Cache Quantization",
            sources=["OpenAlex"], evidence=[oscar], setup_evidence={"precision": precision},
        ),
    }


class MixedRetrievalPrecisionTests(unittest.TestCase):
    def test_exact_capture_separates_the_multiplier_and_retrieval_protocol(self):
        row, papers = mixed_oscar_case()
        revised = qualify_cache_precision(HYPOTHESIS, row, papers)
        self.assertEqual(revised.model_dump(), {
            **row.model_dump(),
            "consensus_summary": (
                "The multiplier passage includes LLaMA-2 in a 4× comparison. It reports that Mistral and OLMoE "
                "degrade gradually at 4× (+5.59% and +3.00%). The table caption describes RULER-NIAH from 4K "
                "to 128K tokens. That study's verified setup describes a 2-bit KV cache. The cited excerpts "
                "leave the requested 4-bit KV-cache accuracy unresolved."
            ),
            "confounding_factor": (
                "The selected table caption specifies the retrieval protocol. The multiplier excerpt leaves cache precision unspecified."
            ),
            "evidence": [{**item.model_dump(), "stance": "CONTEXT"} for item in row.evidence],
        })
        self.assertIs(qualify_cache_precision(HYPOTHESIS, revised, papers), revised)

    def test_missing_joins_and_already_separate_results_are_unchanged(self):
        row, papers = mixed_oscar_case()
        ratio, caption = row.evidence
        for summary in (
            row.consensus_summary.replace("LLaMA-2", "Llama-3.1-8B"),
            row.consensus_summary.replace("RULER-NIAH", "LongBench"),
            row.consensus_summary.replace("This contradicts", "This does not contradict"),
            row.consensus_summary.replace("with models", "in a separate study with models"),
        ):
            with self.subTest(summary=summary):
                altered = row.model_copy(update={"consensus_summary": summary})
                self.assertIs(qualify_cache_precision(HYPOTHESIS, altered, papers), altered)
        for altered_caption in (
            caption.model_copy(update={"verified": False}),
            caption.model_copy(update={"quote": caption.quote + " OSCAR improves accuracy by 16 points."}),
        ):
            altered = row.model_copy(update={"evidence": [ratio, altered_caption]})
            self.assertIs(qualify_cache_precision(HYPOTHESIS, altered, papers), altered)
        self.assertIs(qualify_cache_precision("An INT4 KV cache maintains accuracy across workloads.", row, papers), row)

    def test_verified_anchor_for_a_genuine_comparison_blocks_the_guard(self):
        row, papers = mixed_oscar_case()
        ratio, caption = row.evidence
        for source, quote in (
            (ratio, "LLaMA-2 on a four-bit KV cache was evaluated separately."),
            (ratio, "At 4.0 bits per value, LLaMA-2 degraded on RULER-NIAH."),
            (ratio, "The benchmark for LLaMA-2 is RULER-NIAH."),
            (caption, "The four-bit KV cache maintained accuracy on RULER."),
        ):
            paper = papers[source.paper_id]
            anchor = source.model_copy(update={"quote": quote})
            revised = {**papers, paper.paper_id: paper.model_copy(update={"evidence": [*paper.evidence, anchor]})}
            self.assertIs(qualify_cache_precision(HYPOTHESIS, row, revised), row)
        paper = papers[caption.paper_id]
        precision = paper.setup_evidence["precision"].model_copy(update={"verified": False})
        revised = {**papers, paper.paper_id: paper.model_copy(update={"setup_evidence": {"precision": precision}})}
        self.assertIs(qualify_cache_precision(HYPOTHESIS, row, revised), row)


def retrieval_caption_only_case():
    """The exact caption-only OSCAR row from the 22bf9ff capture."""
    _, papers = mixed_oscar_case()
    oscar = next(paper for paper in papers.values() if paper.title.startswith("OSCAR"))
    return MatrixRow(
        dimension="long-context retrieval accuracy", status="CONFOUNDED",
        consensus_summary=(
            "OSCAR reports long-context retrieval accuracy on RULER-NIAH from 4k to 128k tokens, but performance "
            "degrades significantly with increasing context length, especially in models like LLaMA-2, which show "
            "sharp drops in accuracy."
        ),
        confounding_factor="Performance degradation is model-specific and not uniformly observed across architectures.",
        evidence=oscar.evidence,
    ), papers


class RetrievalCaptionScopeTests(unittest.TestCase):
    def test_exact_caption_retains_its_scope_and_removes_the_unsupported_result(self):
        row, papers = retrieval_caption_only_case()
        revised = qualify_cache_precision(HYPOTHESIS, row, papers)
        self.assertEqual(revised.model_dump(), {
            **row.model_dump(),
            "status": "UNTESTED",
            "consensus_summary": (
                "The cited caption describes the long-context retrieval accuracy evaluation on RULER-NIAH from 4K "
                "to 128K tokens on the Group B serving-compatible baselines. It leaves changes in accuracy and "
                "model-specific outcomes unresolved."
            ),
            "confounding_factor": "The selected caption gives the evaluation conditions without reporting retrieval scores.",
            "evidence": [{**row.evidence[0].model_dump(), "stance": "CONTEXT"}],
        })
        self.assertIs(qualify_cache_precision(HYPOTHESIS, revised, papers), revised)

    def test_protocol_only_pattern_applies_to_a_different_benchmark_and_outcome_direction(self):
        row, _ = retrieval_caption_only_case()
        original = row.evidence[0]
        alternate_caption = original.model_copy(update={
            "stance": "SUPPORTS", "paper_id": "study-other",
            "quote": "Table 9: Long-context retrieval accuracy on Another-Benchmark across context lengths from 8k to 128k tokens.",
        })
        alternate = row.model_copy(update={
            "consensus_summary": "The study evaluates Another-Benchmark, and accuracy improves as context increases.",
            "evidence": [alternate_caption],
        })
        revised = qualify_cache_precision(HYPOTHESIS, alternate)
        self.assertEqual(revised.status, "UNTESTED")
        self.assertIn("Another-Benchmark from 8K to 128K tokens.", revised.consensus_summary)
        self.assertNotIn("improves", revised.consensus_summary)
        self.assertEqual(revised.evidence, [alternate_caption.model_copy(update={"stance": "CONTEXT"})])

    def test_selected_measurements_and_mixed_paper_evidence_are_preserved(self):
        row, papers = retrieval_caption_only_case()
        caption = row.evidence[0]
        measurement = caption.model_copy(update={
            "quote": (
                "On LLaMA-2, four-bit KV cache accuracy on RULER-NIAH dropped from 80.1 to 70.2 across "
                "context lengths from 4k to 128k tokens."
            ),
        })
        measured_caption = caption.model_copy(update={"quote": f"{caption.quote} {measurement.quote}"})
        table_cell = caption.model_copy(update={"quote": "RULER 128k LLaMA-2 80.1 → 70.2 −9.9 points."})
        scenarios = (
            [measurement], [measured_caption], [table_cell], [caption, measurement],
            [caption, measurement.model_copy(update={"paper_id": "separate-study"})],
            [caption.model_copy(update={"verified": False})],
        )
        for items in scenarios:
            with self.subTest(items=items):
                supported = row.model_copy(update={"evidence": items, "visual_audit_note": "Review the table layout."})
                self.assertIs(qualify_cache_precision(HYPOTHESIS, supported, papers), supported)

    def test_proper_scope_and_unrelated_prose_stay_exact(self):
        row, papers = retrieval_caption_only_case()
        summaries = (
            "The caption describes the RULER-NIAH protocol. It does not establish that accuracy drops.",
            "On RULER-NIAH, the question is whether performance degrades at longer contexts.",
            "The RULER-NIAH caption describes the protocol. The separate evaluation finds performance degrades.",
            "On RULER-NIAH-V2, accuracy drops. The selected caption describes the older protocol.",
        )
        for summary in summaries:
            with self.subTest(summary=summary):
                scoped = row.model_copy(update={"consensus_summary": summary})
                revised = qualify_cache_precision(HYPOTHESIS, scoped, papers)
                self.assertEqual(revised.model_dump(exclude={"evidence"}), scoped.model_dump(exclude={"evidence"}))
                self.assertEqual(revised.evidence, [scoped.evidence[0].model_copy(update={"stance": "CONTEXT"})])


def scoped_qjl_case():
    """Already scope-qualified QJL text and exact linked Abstract receipts."""
    row = qjl_row().model_copy(update={
        "consensus_summary": (
            "While one paper claims a fivefold reduction in KV cache memory usage without compromising accuracy, this is "
            "reported for 3-bit quantization (QJL), not four-bit. The claim does not support the hypothesis for four-bit quantization."
        ),
        "confounding_factor": "The method (QJL) and bit precision (3-bit) differ from the hypothesis's four-bit focus.",
    })
    measured = row.evidence[0].model_copy(update={
        "stance": "CONTEXT",
        "quote": f"QJL demonstrates a more than {row.evidence[0].quote}",
    })
    paper = Paper(
        paper_id=measured.paper_id, title="QJL: 1-Bit Quantized JL Transform for KV Cache Quantization with Zero Overhead",
        sources=["OpenAlex", "CORE"], evidence=row.evidence, setup_evidence={"metric": measured},
    )
    return row, {paper.paper_id: paper}


def qjl_live_scope_note_case():
    """Exact 36d761f QJL matrix row after the single-study scope note."""
    row, papers = scoped_qjl_case()
    return row.model_copy(update={
        "dimension": "memory usage vs. accuracy",
        "consensus_summary": (
            "Paper 'QJL' claims a fivefold reduction in KV cache memory usage without compromising accuracy. "
            "The cited excerpts come from one study. A cross-paper comparison remains open. "
            "A cited excerpt specifies a 3-bit KV cache."
        ),
        "confounding_factor": "Different methods (e.g., QJL vs. standard quantization) may achieve memory savings through different mechanisms.",
    }), papers


class AlreadyScopedDirectionTests(unittest.TestCase):
    def test_exact_qjl_scope_changes_only_the_directed_citation(self):
        row, papers = scoped_qjl_case()
        revised = qualify_cache_precision(HYPOTHESIS, row, papers)
        self.assertEqual(revised.model_dump(), {
            **row.model_dump(),
            "evidence": [{**row.evidence[0].model_dump(), "stance": "CONTEXT"},
                         row.evidence[1].model_dump(), row.evidence[2].model_dump()],
        })
        self.assertIs(qualify_cache_precision(HYPOTHESIS, revised, papers), revised)

    def test_live_scope_note_and_pre_note_draft_retag_only_the_linked_quote(self):
        row, papers = qjl_live_scope_note_case()
        for summary in (
            row.consensus_summary,
            "Paper 'QJL' claims a fivefold reduction in KV cache memory usage without compromising accuracy.",
        ):
            with self.subTest(summary=summary):
                draft = row.model_copy(update={"consensus_summary": summary})
                revised = qualify_cache_precision(HYPOTHESIS, draft, papers)
                self.assertEqual(revised.model_dump(), {
                    **draft.model_dump(),
                    "evidence": [{**draft.evidence[0].model_dump(), "stance": "CONTEXT"},
                                 draft.evidence[1].model_dump(), draft.evidence[2].model_dump()],
                })
                self.assertIs(qualify_cache_precision(HYPOTHESIS, revised, papers), revised)

    def test_scope_note_preserves_observed_width_and_separate_verified_result(self):
        row, papers = qjl_live_scope_note_case()
        three_bit = "A three-bit KV cache reduces memory usage and keeps accuracy on the evaluated tasks."
        self.assertIs(qualify_cache_precision(three_bit, row, papers), row)
        additional = row.evidence[0].model_copy(update={
            "stance": "SUPPORTS", "quote": "A separate experiment measures a four-bit KV cache on RULER.",
        })
        paper = papers[additional.paper_id]
        mixed_workloads = {paper.paper_id: paper.model_copy(update={"evidence": [*paper.evidence, additional]})}
        self.assertIs(qualify_cache_precision(HYPOTHESIS, row, mixed_workloads), row)

    def test_unrelated_direction_is_preserved_and_exact_overlap_is_required(self):
        row, papers = scoped_qjl_case()
        outcome, scope, limitation = row.evidence
        other = outcome.model_copy(update={"quote": "Inference quality varies among the tasks.", "stance": "SUPPORTS"})
        with_other = row.model_copy(update={"evidence": [outcome, scope, limitation, other]})
        revised = qualify_cache_precision(HYPOTHESIS, with_other, papers)
        self.assertEqual([item.stance for item in revised.evidence], ["CONTEXT", "CONTEXT", "LIMITATION", "SUPPORTS"])
        self.assertIs(revised.evidence[-1], other)

        paper = papers[outcome.paper_id]
        metric = paper.setup_evidence["metric"]
        probes = (
            {"metric": metric.model_copy(update={"verified": False})},
            {"metric": metric.model_copy(update={"locator": "PDF page 1"})},
            {"metric": metric.model_copy(update={"url": "https://example.org/other-source"})},
            {"metric": metric.model_copy(update={"quote": metric.quote.replace("more than", "approximately")})},
            {"metric": metric, "precision": metric.model_copy(update={"quote": "The four-bit KV cache retains accuracy."})},
        )
        for setup in probes:
            preserved = {paper.paper_id: paper.model_copy(update={"setup_evidence": setup})}
            self.assertIs(qualify_cache_precision(HYPOTHESIS, row, preserved), row)


class AffirmativeWidthScopeTests(unittest.TestCase):
    def test_alternate_width_keeps_the_verified_outcome_without_the_requested_width_claim(self):
        row, papers = scoped_qjl_case()
        for summary in (
            "Evidence shows that four-bit KV cache quantization reduces memory usage and preserves accuracy in some settings, "
            "but performance varies by model and task. No direct evaluation of all workloads is provided.",
            "The four-bit KV-cache evaluation maintained accuracy on the reported tasks.",
        ):
            with self.subTest(summary=summary):
                candidate = row.model_copy(update={"consensus_summary": summary})
                revised = qualify_cache_precision(HYPOTHESIS, candidate, papers)
                self.assertEqual(revised.dimension, "Cited 3-bit KV-cache evaluation")
                self.assertIn("QJL demonstrates a more than fivefold reduction", revised.consensus_summary)
                self.assertIn("requested 4-bit KV cache unresolved", revised.consensus_summary)
                self.assertEqual([item.stance for item in revised.evidence], ["CONTEXT", "CONTEXT", "LIMITATION"])
                self.assertEqual(revised.evidence[0], candidate.evidence[0].model_copy(update={"stance": "CONTEXT"}))
                self.assertEqual(revised.evidence[1:], candidate.evidence[1:])
                self.assertIs(qualify_cache_precision(HYPOTHESIS, revised, papers), revised)

    def test_speculative_or_separately_scoped_claims_do_not_gain_an_experimental_finding(self):
        row, papers = scoped_qjl_case()
        for summary in (
            "A four-bit KV cache might reduce memory usage.",
            "It is unclear whether four-bit KV cache quantization preserves accuracy.",
            "The key question is how a four-bit KV cache preserves retrieval accuracy under memory constraints. "
            "The QJL memory result concerns a separate three-bit setup.",
            "The separate four-bit KV cache comparison maintains accuracy.",
        ):
            with self.subTest(summary=summary):
                candidate = row.model_copy(update={"consensus_summary": summary})
                self.assertIs(qualify_cache_precision(HYPOTHESIS, candidate, papers), candidate)

    def test_unbound_outcome_or_verified_requested_width_is_preserved(self):
        row, papers = scoped_qjl_case()
        candidate = row.model_copy(update={"consensus_summary": "The four-bit KV cache preserves accuracy."})
        paper = next(iter(papers.values()))
        metric = paper.setup_evidence["metric"]
        for setup in (
            {"metric": metric.model_copy(update={"verified": False})},
            {"metric": metric.model_copy(update={"locator": "Separate experiment"})},
            {"metric": metric, "precision": metric.model_copy(update={"quote": "The study evaluated a four-bit KV cache."})},
        ):
            with self.subTest(setup=setup):
                sources = {paper.paper_id: paper.model_copy(update={"setup_evidence": setup})}
                self.assertIs(qualify_cache_precision(HYPOTHESIS, candidate, sources), candidate)


def weight_display_case():
    first = Evidence(
        paper_id="motorsport", source_badge="NIH/PMC", stance="REFUTES", verified=True,
        quote="This result strengthens H2: not all 4-bit operating points are equivalent, and sensitivity-guided quantization matters materially for engineering use.",
        page=19, locator="PDF page 19", url="https://pmc.ncbi.nlm.nih.gov/articles/PMC13323392/#page=19",
    )
    precision = first.model_copy(update={
        "stance": "CONTEXT", "quote": "For a 32B-class operating point, INT4 weight-only deployment reduces memory footprint from",
        "page": 1, "locator": "PDF page 1", "url": "https://pmc.ncbi.nlm.nih.gov/articles/PMC13323392/#page=1",
    })
    scoped = first.model_copy(update={"stance": "LIMITATION", "quote": "The benchmark is synthetic."})
    return Paper(
        paper_id=first.paper_id, title="Structural optimization principles for edge AI in motorsport telemetry.",
        sources=["NIH/PMC"], evidence=[first, scoped], setup_evidence={"precision": precision},
        findings=[
            PaperFinding(
                kind="LIMITATION", evidence=first,
                summary=(
                    "Not all 4-bit operating points are equivalent; sensitivity-guided quantization matters materially for "
                    "engineering use, implying that four-bit KV cache quantization does not universally preserve long-context accuracy."
                ),
            ),
            PaperFinding(kind="LIMITATION", evidence=scoped, summary="The benchmark is synthetic."),
        ],
    )


def matrix_weight_comparison():
    paper = weight_display_case()
    result = paper.evidence[0].model_copy(update={
        "quote": ("The main result is that GPTQ-INT4 preserves near-baseline reasoning quality while naive RTN-INT4 "
                  "exhibits marked degradation and critical failures."),
        "locator": "PDF page 20", "page": 20, "url": "https://pmc.ncbi.nlm.nih.gov/articles/PMC13323392/#page=20",
    })
    paper = paper.model_copy(update={"evidence": [paper.evidence[0], result, paper.evidence[-1]]})
    row = MatrixRow(dimension="sensitivity to quantization method", status="CONFOUNDED", evidence=paper.evidence,
                    consensus_summary=("Aggressive low-bit deployment preserves reasoning quality, while naive quantization "
                                       "leads to failures, refuting uniform performance across all quantization approaches."))
    return row, paper


class FractionalPrecisionScopeTests(unittest.TestCase):
    def test_verified_fractional_configuration_cannot_establish_fixed_four_bit_result(self):
        shared = {"paper_id": "rotation", "source_badge": "arXiv", "verified": True}
        for value in ("2.5", "3.25"):
            with self.subTest(value=value):
                result = Evidence(
                    **shared, stance="SUPPORTS", locator="PDF page 2", page=2,
                    url="https://example.org/rotation.pdf#page=2",
                    quote=f"At {value} bits per value, selective rotation lowers encoder error in the reported evaluation.",
                )
                setup = result.model_copy(update={
                    "stance": "CONTEXT", "locator": "PDF page 1", "page": 1,
                    "url": "https://example.org/rotation.pdf#page=1",
                    "quote": f"We measured encoding error at {value} bits per value across the twelve models.",
                })
                paper = Paper(paper_id=result.paper_id, title="Selective rotation",
                              sources=["arXiv"], evidence=[result], setup_evidence={"precision": setup})
                row = MatrixRow(
                    dimension="model-specific performance", status="CONFOUNDED", evidence=[result],
                    consensus_summary="A reduction in encoding error establishes retrieval accuracy across all settings.",
                )
                revised = qualify_cache_precision(HYPOTHESIS, row, {paper.paper_id: paper})
                self.assertEqual(revised.status, "UNTESTED")
                self.assertIn(f"specify {value} bits per value", revised.consensus_summary)
                self.assertIn("4-bit KV-cache result unresolved", revised.consensus_summary)
                self.assertEqual(revised.evidence, [result.model_copy(update={"stance": "CONTEXT"})])
                self.assertIs(qualify_cache_precision(HYPOTHESIS, revised, {paper.paper_id: paper}), revised)

                exact_width = result.model_copy(update={"quote": "The separate four-bit KV cache preserved accuracy."})
                exact_source = paper.model_copy(update={"evidence": [*paper.evidence, exact_width]})
                self.assertIs(qualify_cache_precision(HYPOTHESIS, row, {paper.paper_id: exact_source}), row)
                incomplete = paper.model_copy(update={"setup_evidence": {
                    "precision": setup.model_copy(update={"verified": False}),
                }})
                self.assertIs(qualify_cache_precision(HYPOTHESIS, row, {paper.paper_id: incomplete}), row)


class WeightMatrixScopeTests(unittest.TestCase):
    def test_operating_point_result_does_not_refute_four_bit_cache_when_only_weights_are_verified(self):
        paper = weight_display_case()
        row = MatrixRow(
            dimension="quantization stability across operating points",
            status="CONFOUNDED",
            consensus_summary=(
                "The paper refutes the idea that all 4-bit operating points are equivalent, stating that "
                "sensitivity-guided quantization matters materially. The result challenges uniform cache accuracy."
            ),
            evidence=paper.evidence,
        )
        revised = qualify_weight_scope(HYPOTHESIS, row, {paper.paper_id: paper})
        self.assertEqual(revised.status, "UNTESTED")
        self.assertIn("weight-only setup", revised.consensus_summary)
        self.assertEqual(revised.evidence, [
            row.evidence[0].model_copy(update={"stance": "CONTEXT"}),
            row.evidence[1],
        ])

        alternative_claim = row.evidence[0].model_copy(update={"quote": "The benchmark showed several accuracy differences."})
        no_width = row.model_copy(update={"evidence": [alternative_claim, row.evidence[1]]})
        self.assertIs(qualify_weight_scope(HYPOTHESIS, no_width, {paper.paper_id: paper}), no_width)
        verified_cache = alternative_claim.model_copy(update={"quote": "The four-bit KV cache retained retrieval accuracy."})
        mixed = paper.model_copy(update={"evidence": [*paper.evidence, verified_cache]})
        self.assertIs(qualify_weight_scope(HYPOTHESIS, row, {paper.paper_id: mixed}), row)

    def test_verified_weight_comparison_keeps_both_observations_as_context(self):
        row, paper = matrix_weight_comparison()
        revised = qualify_weight_scope(HYPOTHESIS, row, {paper.paper_id: paper})
        self.assertEqual(revised.status, "UNTESTED")
        self.assertIn(row.evidence[1].quote, revised.consensus_summary)
        self.assertIn("effect of KV-cache quantization unresolved", revised.consensus_summary)
        contextual = [item.model_copy(update={"stance": "CONTEXT"}) for item in row.evidence[:2]]
        self.assertEqual(revised.evidence, contextual + row.evidence[2:])
        self.assertIs(qualify_weight_scope(HYPOTHESIS, revised, {paper.paper_id: paper}), revised)

    def test_already_scoped_summary_keeps_its_prose_and_qualifies_only_directions(self):
        row, paper = matrix_weight_comparison()
        for summary in (
            "The study documents a weight-only setup. The effect of KV-cache quantization remains unresolved.",
            "Quantizing model weights changes reasoning quality at the 32B operating point. "
            "The selected evidence leaves four-bit KV-cache accuracy unresolved.",
        ):
            with self.subTest(summary=summary):
                scoped = row.model_copy(update={"consensus_summary": summary})
                revised = qualify_weight_scope(HYPOTHESIS, scoped, {paper.paper_id: paper})
                self.assertEqual(revised.model_dump(exclude={"evidence"}), scoped.model_dump(exclude={"evidence"}))
                self.assertEqual([item.stance for item in revised.evidence], ["CONTEXT", "CONTEXT", "LIMITATION"])

    def test_shared_intervention_or_verified_cache_evidence_preserves_the_row(self):
        row, paper = matrix_weight_comparison()
        for hypothesis in (
            HYPOTHESIS + " Also evaluate four-bit weights.",
            "Does four-bit model parameter quantization reduce memory, and does a four-bit KV cache retain retrieval accuracy?",
        ):
            with self.subTest(hypothesis=hypothesis):
                self.assertIs(qualify_weight_scope(hypothesis, row, {paper.paper_id: paper}), row)
        for quote in (
            "The four-bit KV cache maintains accuracy.",
            "In the retrieval experiment, both key tensors and value tensors were stored at 4 bits per value. "
            "Retrieval accuracy fell 9 points at 128K.",
        ):
            with self.subTest(quote=quote):
                valid_cache = paper.evidence[0].model_copy(update={"quote": quote})
                mixed_paper = paper.model_copy(update={"evidence": [*paper.evidence, valid_cache]})
                self.assertIs(qualify_weight_scope(HYPOTHESIS, row, {paper.paper_id: mixed_paper}), row)

    def test_excluded_or_speculative_weight_setup_is_not_a_reported_configuration(self):
        row, paper = matrix_weight_comparison()
        for quote in (
            "The 32B operating point excludes INT4 weight-only deployment.",
            "The 32B operating point might use INT4 weight-only deployment.",
        ):
            with self.subTest(quote=quote):
                precision = paper.setup_evidence["precision"].model_copy(update={"quote": quote})
                source = paper.model_copy(update={"setup_evidence": {"precision": precision}})
                self.assertIs(qualify_weight_scope(HYPOTHESIS, row, {source.paper_id: source}), row)


class WeightFindingsScopeTests(unittest.TestCase):
    def test_terminal_cache_inference_is_removed_and_the_reported_observation_survives(self):
        paper = weight_display_case()
        scoped = qualify_weight_findings(HYPOTHESIS, paper)
        self.assertEqual(scoped.model_dump(), {
            **paper.model_dump(),
            "evidence": [{**paper.evidence[0].model_dump(), "stance": "CONTEXT"}, paper.evidence[1].model_dump()],
            "findings": [
                {
                    "kind": "LIMITATION",
                    "summary": "Not all 4-bit operating points are equivalent; sensitivity-guided quantization matters materially for engineering use.",
                    "evidence": {**paper.evidence[0].model_dump(), "stance": "CONTEXT"},
                },
                paper.findings[1].model_dump(),
            ],
        })
        self.assertIs(qualify_weight_findings(HYPOTHESIS, scoped), scoped)

    def test_unverified_setup_other_hypotheses_and_verified_cache_experiments_stay_unchanged(self):
        paper = weight_display_case()
        self.assertIs(qualify_weight_findings("Do four-bit weights preserve reasoning?", paper), paper)
        both_interventions = "Do four-bit weights and four-bit KV cache quantization preserve reasoning?"
        self.assertIs(qualify_weight_findings(both_interventions, paper), paper)
        self.assertIs(qualify_weight_findings("Does KV cache quantization preserve reasoning?", paper), paper)
        precision = paper.setup_evidence["precision"].model_copy(update={"verified": False})
        unverified = paper.model_copy(update={"setup_evidence": {"precision": precision}})
        self.assertIs(qualify_weight_findings(HYPOTHESIS, unverified), unverified)

        original = paper.findings[0]
        cache_evidence = original.evidence.model_copy(update={"quote": "A separate four-bit KV cache preserved retrieval accuracy."})
        measured = original.model_copy(update={"evidence": cache_evidence, "summary": cache_evidence.quote})
        mixed = paper.model_copy(update={"findings": [*paper.findings, measured]})
        self.assertIs(qualify_weight_findings(HYPOTHESIS, mixed), mixed)

        scoped = original.model_copy(update={
            "summary": "Weight sensitivity varies, implying that the KV cache should be tested separately.",
        })
        self.assertEqual(
            qualify_weight_findings(HYPOTHESIS, paper.model_copy(update={"findings": [scoped]})).findings[0].summary,
            scoped.summary,
        )


if __name__ == "__main__":
    unittest.main()
