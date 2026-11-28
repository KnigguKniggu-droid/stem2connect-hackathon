import asyncio
import json
import unittest
from contextlib import redirect_stdout
from io import StringIO

from fastapi.testclient import TestClient

from backend.ablation import ablate, compare, contrasts, denominator, ordered
from backend.benchmarks import patch_starter, run_preview, starter_for, workload
from backend.main import app, load_preset


class AblationComparisonTests(unittest.TestCase):
    def test_scientific_context_word_does_not_select_a_language_model_benchmark(self):
        self.assertEqual(workload("In the context of field trials, does deficit irrigation preserve maize yield?"), "generic")
        self.assertEqual(workload("How does needle geometry affect an instrument's repeatability?"), "generic")
        self.assertEqual(workload("Does the context window alter retrieval at 128K?"), "long-context")
        self.assertEqual(workload("Does higher distractor similarity change retrieval success?"), "long-context")
        self.assertEqual(workload("Do outliers affect long-context KV cache quantization?"), "quantization")

    def test_starter_identifies_the_benchmark_profile_without_attached_controls(self):
        cases = {
            "Does deficit irrigation preserve maize yield?": "generic",
            "Does the context window alter retrieval at 128K?": "long-context",
            "Do outliers affect KV cache quantization?": "quantization",
        }
        for hypothesis, profile in cases.items():
            with self.subTest(profile=profile):
                starter = starter_for(hypothesis, {})
                self.assertEqual(starter.model_dump()["benchmark_profile"], profile)
                self.assertEqual(starter.risk_patches, {})

    def test_existing_presets_still_load_without_benchmark_profile(self):
        quantization = load_preset("quantization")
        maize = load_preset("maize-irrigation")
        self.assertIsNone(quantization.starter_code.benchmark_profile)
        self.assertTrue(quantization.starter_code.risk_patches)
        self.assertIsNone(maize.starter_code.benchmark_profile)
        self.assertEqual(maize.starter_code.risk_patches, {})

    def test_delta_requires_matching_label_and_unit(self):
        baseline = [{"label": "Block 16 · clean", "value": 0.06, "unit": "mean absolute error"}]
        variant = [
            {"label": "Block 16 · clean", "value": 0.09, "unit": "mean absolute error"},
            {"label": "Block 16 · clean", "value": 0.20, "unit": "absolute error"},
        ]
        diff = compare(baseline, variant)
        self.assertEqual(len(diff["changed"]), 1)
        self.assertAlmostEqual(diff["changed"][0]["delta"], 0.03)
        self.assertEqual(diff["added"], [variant[1]])

    def test_counts_with_different_denominators_are_not_compared(self):
        baseline = [{"label": "Neutral distractor names", "value": 1, "unit": "of 1 exact matches"}]
        variant = [{"label": "Neutral distractor names", "value": 2, "unit": "of 3 exact matches"}]
        diff = compare(baseline, variant)
        self.assertEqual(diff["changed"], [])
        self.assertEqual(len(diff["added"]), 1)
        self.assertEqual(denominator("of 3 exact matches"), 3)

    def test_count_deltas_carry_no_ratio(self):
        baseline = [{"label": "Similar", "value": 3, "unit": "of 6 exact matches"}]
        variant = [{"label": "Similar", "value": 1, "unit": "of 6 exact matches"}]
        change = compare(baseline, variant)["changed"][0]
        self.assertEqual(change["delta"], -2)
        self.assertNotIn("ratio", change)

    def test_contrast_groups_rows_within_one_variant(self):
        rows = [
            {"label": "Block 16 · clean", "value": 0.05, "unit": "mean absolute error"},
            {"label": "Block 16 · one outlier", "value": 0.10, "unit": "mean absolute error"},
        ]
        found = contrasts(rows)
        self.assertEqual(found[0]["group"], "Block 16")
        self.assertAlmostEqual(found[0]["ratio"], 2.0)

    def test_quantization_seed_preview_matches_exported_measurements(self):
        hypothesis = "Does signed-int4 quantization sensitivity persist across input seeds?"
        controls = {name: name for name in ("seed_variability", "outlier_sensitivity", "group_size", "error_distribution")}
        starter = starter_for(hypothesis, controls)
        output = StringIO()
        with redirect_stdout(output):
            exec(compile(patch_starter(starter, controls), starter.filename, "exec"), {"__name__": "__main__"})

        exported = [json.loads(line) for line in output.getvalue().splitlines()]
        preview, notes = run_preview(hypothesis, list(starter.risk_patches.values()))
        self.assertEqual({row["seed"] for row in exported}, set(range(410, 417)))
        self.assertEqual(len(exported), 42)
        self.assertEqual([row["value"] for row in preview], [
            row[key] for row in exported for key in ("mean_absolute_error", "max_absolute_error")
        ])
        self.assertEqual(len({row["label"] for row in preview}), 84)
        self.assertEqual([len(group["items"]) for group in contrasts(preview)], [2] * 42)
        self.assertIn("baseline seed 410", notes[-1])
        baseline, _ = run_preview(hypothesis, [])
        self.assertEqual(preview[2], baseline[0])


class AblationRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.preset = load_preset("quantization")

    def test_risk_order_follows_the_premortem(self):
        ids = [risk.risk_id for risk in self.preset.premortem_risks]
        self.assertEqual(ordered(self.preset, list(reversed(ids))), [i for i in ids if i in self.preset.starter_code.risk_patches])

    def test_each_selected_control_runs_alone(self):
        ids = list(self.preset.starter_code.risk_patches)
        result = asyncio.run(ablate(self.preset, ids))
        variant_ids = [variant["variant_id"] for variant in result["variants"]]
        self.assertEqual(variant_ids[:2], ["baseline", "selected"])
        self.assertEqual(variant_ids[2:], [f"only:{risk}" for risk in ordered(self.preset, ids)])
        self.assertTrue(all(control["available"] for control in result["controls"]))
        self.assertTrue(all(control["added"] or control["changed"] for control in result["controls"]))

    def test_baseline_only_without_controls(self):
        response = self.client.post("/api/benchmark/ablation", json={"query_id": "preset-quantization", "risk_ids": []})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([v["variant_id"] for v in response.json()["variants"]], ["baseline"])

    def test_unknown_risk_is_rejected(self):
        response = self.client.post("/api/benchmark/ablation", json={"query_id": "preset-quantization", "risk_ids": ["RISK_99"]})
        self.assertEqual(response.status_code, 422)

    def test_unknown_analysis_is_not_found(self):
        response = self.client.post("/api/benchmark/ablation", json={"query_id": "../etc", "risk_ids": []})
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
