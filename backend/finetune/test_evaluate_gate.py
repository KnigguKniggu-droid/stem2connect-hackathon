import json
import unittest

from backend.finetune.evaluate_gate import score_generation, summary
from backend.finetune.generate_dataset import fixtures, prepare


class DiagnosticGateTests(unittest.TestCase):
    def setUp(self):
        self.row = prepare(fixtures("excerpt-id")[0], "excerpt-id")
        self.answer = json.loads(self.row["messages"][-1]["content"])

    def test_reports_json_failure_and_generation_stop(self):
        case = score_generation(self.row, '{"setup":', "length")
        self.assertEqual(case["state"], "invalid_json")
        self.assertEqual(case["finish"], "length")
        self.assertEqual(case["runtime_reference_hits"], 0)
        self.assertNotIn("generated_preview", case)

    def test_separates_runtime_grounding_from_strict_schema_validation(self):
        self.answer["setup"]["hardware"] = "fabricated measurement rig"
        case = score_generation(self.row, json.dumps(self.answer), "stop")
        self.assertEqual(case["state"], "invalid_payload")
        self.assertIn("literal source phrase", case["detail"])
        self.assertEqual(case["runtime_reference_hits"], 1)
        self.assertEqual(case["runtime_labeled_matches"], 1)
        self.assertEqual(case["strict_reference_hits"], 0)
        self.assertEqual(case["runtime_dropped_setup_fields"], ["hardware"])

    def test_rank_baselines_and_model_label_credit_are_independent(self):
        case = score_generation(self.row, json.dumps(self.answer), "stop")
        self.assertEqual(case["state"], "grounded")
        self.assertEqual(case["strict_reference_hits"], 1)
        self.assertEqual(case["runtime_labeled_matches"], 1)
        self.assertEqual(summary([case])["runtime_reference_hits"], 1)
        self.assertEqual(summary([case])["runtime_grounded_selections"], 1)
        self.assertEqual(case["first_rank_hits"], int(1 in case["expected_ids"]))


if __name__ == "__main__":
    unittest.main()
