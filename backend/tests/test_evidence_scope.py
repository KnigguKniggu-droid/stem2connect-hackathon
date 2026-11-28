import unittest

from backend.evidence_scope import qualify_single_paper_conflict
from backend.schemas import Evidence, MatrixRow


SINGLE_STUDY_SCOPE = "The cited excerpts come from one study. A cross-paper comparison remains open."
QJL_PREFIX = "Paper 'QJL' claims a fivefold reduction in KV cache memory usage without compromising accuracy"
QJL_FACTOR = "Different methods (e.g., QJL vs. standard quantization) may achieve memory savings through different mechanisms"


def windows_qjl_row():
    """The emitted Windows f725817 matrix row, before figure refresh."""
    excerpts = [
        ("REFUTES", "fivefold reduction in KV cache memory usage without compromising accuracy, all while achieving faster runtime."),
        ("CONTEXT", "When applied across various LLMs and NLP tasks to quantize the KV cache to only 3 bits, QJL demonstrates a more than"),
        ("LIMITATION", "In contrast to existing methods, QJL eliminates memory overheads by removing the need for storing quantization constants."),
    ]
    return MatrixRow(
        dimension="memory usage vs. accuracy",
        status="CONFOUNDED",
        consensus_summary=(
            QJL_PREFIX + ", while other papers report accuracy degradation under low-bit quantization. "
            "This contradiction suggests that accuracy is not universally preserved with reduced memory usage."
        ),
        confounding_factor=QJL_FACTOR + ", leading to divergent accuracy outcomes.",
        evidence=[
            Evidence(
                paper_id="paper-0114812b026b342fc43a",
                source_badge="OpenAlex + CORE",
                stance=stance,
                quote=quote,
                locator="Abstract",
                url="https://doi.org/10.1609/aaai.v39i24.34773",
                verified=True,
            )
            for stance, quote in excerpts
        ],
    )


class CrossPaperEvidenceScopeTests(unittest.TestCase):
    def test_real_windows_row_keeps_the_measured_result_and_exact_payload(self):
        row = windows_qjl_row()
        revised = qualify_single_paper_conflict(row)
        expected = {
            **row.model_dump(),
            "consensus_summary": f"{QJL_PREFIX}. {SINGLE_STUDY_SCOPE}",
            "confounding_factor": QJL_FACTOR + ".",
        }
        self.assertEqual(revised.model_dump(), expected)
        self.assertIs(qualify_single_paper_conflict(revised), revised)

    def test_single_paper_can_report_limitations_and_conflicting_trials(self):
        row = windows_qjl_row().model_copy(update={
            "consensus_summary": (
                "The study reports opposing results across its own trials. This contradiction remains limited to the "
                "evaluated task. The experiment did not test the 128K configuration."
            ),
            "visual_audit_note": "Browser plot suggestion for review.",
        })
        self.assertIs(qualify_single_paper_conflict(row), row)

    def test_two_verified_papers_can_report_a_conflict(self):
        left = Evidence(
            paper_id="fixture:a", quote="At 128K tokens the four-bit cache reduced retrieval accuracy on Benchmark A.",
            stance="REFUTES", source_badge="Fixture", verified=True,
        )
        right = Evidence(
            paper_id="fixture:b", quote="At 128K tokens the four-bit cache preserved retrieval accuracy on Benchmark A.",
            stance="SUPPORTS", source_badge="Fixture", verified=True,
        )
        row = MatrixRow(
            dimension="Retrieval accuracy at 128K",
            status="CONTRADICTION",
            consensus_summary="The cited studies report conflicting results for four-bit cache retrieval at 128K.",
            evidence=[left, right],
        )
        self.assertIs(qualify_single_paper_conflict(row), row)

    def test_explicit_alternative_phrasings_keep_independent_conditions(self):
        scope = "The cited comparison uses a three-bit cache."
        factor = "Training and evaluation use separate subsets in the cited study."
        first = "The paper reports higher accuracy at three bits"
        conflicts = (
            f"{first}, whereas another study found lower accuracy. That conflict suggests the result is unstable.",
            f"{first}. Other studies found the opposite. This disagreement appears across papers.",
            f"{first}. In contrast, other papers reported lower accuracy.",
            f"{first}. These studies disagree on accuracy.",
            f"{first}. The cited studies report conflicting findings.",
        )
        for prose in conflicts:
            with self.subTest(prose=prose):
                row = windows_qjl_row().model_copy(update={
                    "consensus_summary": f"{prose} {scope}", "confounding_factor": factor,
                })
                result = qualify_single_paper_conflict(row)
                self.assertEqual(result.consensus_summary, f"{first}. {scope} {SINGLE_STUDY_SCOPE}")
                self.assertEqual(result.confounding_factor, factor)
                self.assertIs(result.evidence, row.evidence)

    def test_scope_qualifications_and_agreement_are_outside_the_correction(self):
        parts = (
            "The available excerpts leave disagreement between papers unresolved.",
            "The studies do not disagree under these conditions.",
            "However, other papers did not report a different result.",
            "Prior studies are mentioned for historical context. The cited tests are limited to one model.",
            "The review reports that its included studies reached conflicting conclusions.",
            "One test found a benefit, while other studies report similar results.",
            "The paper reports that accuracy improved, although other workloads remain untested.",
            "",
            " \t ",
        )
        for prose in parts:
            with self.subTest(prose=prose):
                row = windows_qjl_row().model_copy(update={"consensus_summary": prose})
                self.assertIs(qualify_single_paper_conflict(row), row)

    def test_a_missing_confounding_factor_stays_empty(self):
        row = windows_qjl_row().model_copy(update={"confounding_factor": ""})
        revised = qualify_single_paper_conflict(row)
        self.assertEqual(revised.confounding_factor, "")
        self.assertEqual(revised.consensus_summary, f"{QJL_PREFIX}. {SINGLE_STUDY_SCOPE}")

    def test_only_verified_papers_count_and_unknown_rows_stay_unchanged(self):
        row = windows_qjl_row()
        duplicate = row.evidence[0].model_copy(update={"source_badge": "A second index"})
        unverified = row.evidence[0].model_copy(update={"paper_id": "other", "verified": False})
        copy = row.model_copy(update={"evidence": [*row.evidence, duplicate, unverified]})
        self.assertEqual(qualify_single_paper_conflict(copy).consensus_summary, f"{QJL_PREFIX}. {SINGLE_STUDY_SCOPE}")
        self.assertEqual(qualify_single_paper_conflict(copy).evidence, copy.evidence)
        unknown = row.model_copy(update={"evidence": [unverified]})
        self.assertIs(qualify_single_paper_conflict(unknown), unknown)


if __name__ == "__main__":
    unittest.main()
