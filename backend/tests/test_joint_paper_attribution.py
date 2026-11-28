import unittest

from backend.evidence_scope import qualify_joint_paper_attribution
from backend.schemas import Evidence, MatrixRow, Paper


FLAGROT = Paper(
    paper_id="paper-5d5394c062d63eca4b35",
    title="FlagRot: Selective Rotation for Low-Bit KV Caches",
    sources=["arXiv"],
)
OSCAR = Paper(
    paper_id="paper-04532ad76ed93ec46756",
    title="OSCAR: Offline Spectral Covariance-Aware Rotation for 2-bit KV Cache Quantization",
    sources=["OpenAlex"],
)
SCOPE = "The row cites OSCAR. A joint claim also needs a verified excerpt from FlagRot."


def captured_joint_row():
    """The exact FlagRot and OSCAR row from the Windows c4765d4 live response."""
    return MatrixRow(
        dimension="long-context accuracy",
        status="CONFOUNDED",
        consensus_summary=(
            "Paper 'FlagRot' and 'OSCAR' report that 2-bit KV cache quantization maintains long-context retrieval "
            "accuracy on RULER-NIAH up to 128k tokens, but no direct evidence is provided for four-bit "
            "performance across all workloads. The evidence for 2-bit is not directly comparable to four-bit, "
            "and the metrics differ in scope and model families."
        ),
        confounding_factor=(
            "Different precision levels (2-bit vs. 4-bit), different model architectures, and different "
            "evaluation benchmarks limit direct comparison."
        ),
        evidence=[Evidence(
            paper_id=OSCAR.paper_id, source_badge="OpenAlex", stance="REFUTES",
            quote=(
                "Table 3: Long-context retrieval accuracy on RULER-NIAH [42] across context lengths from 4k to "
                "128k tokens, on the Group B serving-compatible baselines."
            ),
            page=7, locator="PDF page 7", url="https://arxiv.org/pdf/2605.17757#page=7", verified=True,
        )],
    )


class JointPaperAttributionTests(unittest.TestCase):
    def test_saved_named_contrast_needs_verified_citations_for_both_studies(self):
        interface = Paper(
            paper_id="paper-a52a9720997ea53d63bb",
            title="Interface-Aware KV Cache Quantization for Dense On-Chip NVM in Long-Context LLM Decoding",
            sources=["OpenAlex", "arXiv"],
        )
        jolt = Paper(
            paper_id="paper-fc347568dedde5bfd068",
            title="A JoLT for the KV cache: Near-Lossless KV Cache Compression via Joint Rank-bit Allocation",
            sources=["OpenAlex", "arXiv"],
        )
        row = MatrixRow(
            dimension="model architecture robustness",
            status="CONFOUNDED",
            consensus_summary=(
                "While 'Interface-Aware KV Cache Quantization' shows accuracy maintenance across models, 'JoLT' "
                "reports performance degradation in Mistral and OLMoE at 4× compression, and LLaMA-2 shows sharp "
                "degradation. This inconsistency suggests that accuracy preservation is not uniform across "
                "architectures, indicating a confound in generalizability."
            ),
            confounding_factor=(
                "Different model architectures exhibit divergent performance under quantization, "
                "with some showing gradual degradation and others sharp drops."
            ),
            evidence=[
                Evidence(
                    paper_id=jolt.paper_id, source_badge="OpenAlex + arXiv", stance="REFUTES",
                    quote=("Across five models from four architecture families, covering multi-head attention, "
                           "grouped-query attention, and mixture-of-experts architecture, JoLT achieves "
                           "2–3× compression with less than"),
                    page=1, locator="PDF page 1", url="https://arxiv.org/pdf/2607.12550#page=1", verified=True,
                ),
                Evidence(
                    paper_id=jolt.paper_id, source_badge="OpenAlex + arXiv", stance="SUPPORTS",
                    quote="on five models spanning four families. ∆% is relative to each model’s own uncompressed baseline.",
                    page=6, locator="PDF page 6", url="https://arxiv.org/pdf/2607.12550#page=6", verified=True,
                ),
            ],
        )
        papers = [interface, jolt]
        revised = qualify_joint_paper_attribution(row, papers)
        self.assertEqual(revised.model_dump(), {
            **row.model_dump(),
            "consensus_summary": (
                "The row cites JoLT. An outcome comparison also needs a verified excerpt from "
                "Interface-Aware KV Cache Quantization."
            ),
            "confounding_factor": "",
            "evidence": [{**item.model_dump(), "stance": "CONTEXT"} for item in row.evidence],
        })
        self.assertIs(qualify_joint_paper_attribution(revised, papers), revised)

        separate_excerpt = Evidence(
            paper_id=interface.paper_id, source_badge="OpenAlex + arXiv", stance="SUPPORTS",
            quote=("Across models from 3B to 14B and contexts to 32k tokens, the four-bit KV cache maintains "
                   "accuracy under storage and crossbar noise"),
            page=1, locator="PDF page 1", url="https://arxiv.org/pdf/2609.05764#page=1", verified=True,
        )
        cited_pair = row.model_copy(update={"evidence": [*row.evidence, separate_excerpt]})
        shared_acronym = jolt.model_copy(update={"paper_id": "another-study", "title": "Independent JoLT assessment"})
        with self.subTest("both papers selected"):
            self.assertIs(qualify_joint_paper_attribution(cited_pair, papers), cited_pair)
        with self.subTest("unsafe abbreviated-title resolution"):
            self.assertIs(qualify_joint_paper_attribution(row, [*papers, shared_acronym]), row)
        with self.subTest("ordinary discussion of both papers"):
            discussion = row.model_copy(update={
                "consensus_summary": "The cited report mentions 'Interface-Aware KV Cache Quantization' and 'JoLT'.",
            })
            self.assertIs(qualify_joint_paper_attribution(discussion, papers), discussion)

    def test_exact_live_row_replaces_joint_claim_without_inventing_oscar_result(self):
        row = captured_joint_row()
        revised = qualify_joint_paper_attribution(row, [FLAGROT, OSCAR])
        self.assertEqual(revised.model_dump(), {
            **row.model_dump(),
            "consensus_summary": "The evidence for 2-bit is not directly comparable to four-bit. " + SCOPE,
            "confounding_factor": "",
            "evidence": [{**row.evidence[0].model_dump(), "stance": "CONTEXT"}],
        })
        self.assertNotIn("maintains", revised.consensus_summary)
        self.assertIs(qualify_joint_paper_attribution(revised, [FLAGROT, OSCAR]), revised)

    def test_older_paraphrase_removes_references_to_the_missing_comparison(self):
        row = captured_joint_row().model_copy(update={
            "consensus_summary": (
                "Paper 'FlagRot' and 'OSCAR' report that 2-bit KV cache quantization maintains long-context "
                "retrieval accuracy on RULER-NIAH up to 128k tokens, but the results are limited to specific "
                "models and benchmarks. The absence of data on four-bit performance in these same models or "
                "workloads creates a gap in direct comparison."
            ),
            "confounding_factor": (
                "The evidence for 2-bit performance does not directly validate four-bit performance, and the "
                "models and benchmarks differ from those in the four-bit study."
            ),
        })
        revised = qualify_joint_paper_attribution(row, [FLAGROT, OSCAR])
        self.assertEqual(revised.consensus_summary, SCOPE)
        self.assertEqual(revised.confounding_factor, "The evidence for 2-bit performance does not directly validate four-bit performance.")
        self.assertEqual(revised.evidence, [row.evidence[0].model_copy(update={"stance": "CONTEXT"})])

    def test_both_selected_verified_papers_preserve_the_joint_text(self):
        row = captured_joint_row()
        flagrot_excerpt = Evidence(
            paper_id=FLAGROT.paper_id, source_badge="OpenAlex + arXiv", stance="SUPPORTS",
            quote="Benchmark Model BF16 →KIVI →Ours Fixed-mode gain Per-key gain RULER 128k Llama-3.1-8B-It 73.7 →62.3 →65.2",
            page=6, locator="PDF page 6", url="https://arxiv.org/pdf/2611.03992#page=6", verified=True,
        )
        for figure_note in ("", "Browser plot suggestions for review: Saturating (80%)"):
            with self.subTest(figure_note=figure_note):
                supported = row.model_copy(update={
                    "consensus_summary": "Paper ‘FlagRot’ and ‘OSCAR’ report retrieval benchmarks.",
                    "visual_audit_note": figure_note, "evidence": [*row.evidence, flagrot_excerpt],
                })
                self.assertIs(qualify_joint_paper_attribution(supported, [FLAGROT, OSCAR]), supported)

    def test_unverified_other_paper_does_not_supply_the_missing_citation(self):
        row = captured_joint_row()
        unverified = row.evidence[0].model_copy(update={"paper_id": FLAGROT.paper_id, "verified": False})
        limitation = row.evidence[0].model_copy(update={"stance": "LIMITATION"})
        row = row.model_copy(update={"evidence": [*row.evidence, unverified, limitation]})
        revised = qualify_joint_paper_attribution(row, [FLAGROT, OSCAR])
        self.assertIn(SCOPE, revised.consensus_summary)
        self.assertEqual(revised.evidence, [row.evidence[0].model_copy(update={"stance": "CONTEXT"}), unverified, limitation])

    def test_ambiguous_or_unresolved_titles_do_not_change_the_row(self):
        row = captured_joint_row()
        duplicate = FLAGROT.model_copy(update={"paper_id": "distinct-id", "title": "FlagRot: A separate evaluation"})
        same_id = FLAGROT.model_copy(update={"paper_id": OSCAR.paper_id})
        for papers in ([FLAGROT, OSCAR, duplicate], [same_id, OSCAR], [OSCAR]):
            with self.subTest(papers=[paper.title for paper in papers]):
                self.assertIs(qualify_joint_paper_attribution(row, papers), row)

    def test_exact_full_title_can_resolve_an_ambiguous_short_alias(self):
        row = captured_joint_row()
        duplicate = FLAGROT.model_copy(update={"paper_id": "distinct-id", "title": "FlagRot: A separate evaluation"})
        full = row.model_copy(update={
            "consensus_summary": f'Papers "{FLAGROT.title}" and " oscar " show a shared result.',
        })
        revised = qualify_joint_paper_attribution(full, [duplicate, FLAGROT, OSCAR])
        self.assertEqual(
            revised.consensus_summary,
            f"The row cites OSCAR. A joint claim also needs a verified excerpt from {FLAGROT.title}.",
        )

    def test_scoped_independent_result_and_figure_note_stay_intact(self):
        independent = "OSCAR's Table 3 caption identifies the evaluated retrieval conditions."
        factor = "The inference uses the serving-compatible baselines."
        note = "Browser plot suggestions for review: Saturating (80%)"
        row = captured_joint_row().model_copy(update={
            "consensus_summary": (
                "Paper 'FlagRot' and 'OSCAR' report a shared result. "
                f"This comparison shows broad agreement. {independent}"
            ),
            "confounding_factor": factor,
            "visual_audit_note": note,
        })
        revised = qualify_joint_paper_attribution(row, [FLAGROT, OSCAR])
        self.assertEqual(revised.consensus_summary, f"{independent} {SCOPE}")
        self.assertEqual(revised.confounding_factor, factor)
        self.assertEqual(revised.visual_audit_note, note)
        self.assertEqual(revised.evidence, [row.evidence[0].model_copy(update={"stance": "CONTEXT"})])

    def test_unrelated_grammar_and_no_named_citation_stay_unchanged(self):
        row = captured_joint_row()
        for prose in (
            "The cited paper reports that 'FlagRot' and 'OSCAR' are examples.",
            "Paper 'OSCAR' reports an accuracy benchmark. The related name 'FlagRot' is mentioned for context.",
            "Paper 'Rotation' and 'OSCAR' report a shared result.",
        ):
            with self.subTest(prose=prose):
                ordinary = row.model_copy(update={"consensus_summary": prose})
                self.assertIs(qualify_joint_paper_attribution(ordinary, [FLAGROT, OSCAR]), ordinary)
        unrelated = row.model_copy(update={"evidence": [row.evidence[0].model_copy(update={"paper_id": "unrelated"})]})
        self.assertIs(qualify_joint_paper_attribution(unrelated, [FLAGROT, OSCAR]), unrelated)


if __name__ == "__main__":
    unittest.main()
