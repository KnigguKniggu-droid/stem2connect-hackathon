import unittest

from backend.publisher_wes_prose import ARTICLE, CONCLUSIONS, DOI, LIMITATIONS, resolve, should_route


CENTRE = "wake centre tracking reports an average RMSE of 0.12 and 0.04 D for Iamb of 9 % and 3 %, respectively"
BORDER = "wake lateral border tracking reports an average RMSE of 0.05 and 0.09 D for Iamb of 9 % and 3 %, respectively"
YAW = "Turbine yaw offsets are also not considered in this work."


def section(text, anchor=CONCLUSIONS):
    return {"locator": anchor, "source_url": f"{ARTICLE}#{anchor}", "text": text}


def question(*, outcome="wake centre tracking", intensity="3", threshold="below 0.07", condition="", unit="rotor diameters"):
    return f"In DOI {DOI}, is the reported average RMSE of {outcome} {threshold} {unit} at {intensity}% ambient turbulence intensity{condition}?"


class PublisherWesProseTests(unittest.TestCase):
    def setUp(self):
        self.document = {"pages": [section(f"{CENTRE}; and {BORDER}."), section(YAW, LIMITATIONS)]}

    def test_respectively_binds_both_list_orders_to_only_the_requested_metric(self):
        cases = (
            (question(), "SUPPORTS", "0.04", CENTRE),
            (question(intensity="9"), "REFUTES", "0.12", CENTRE),
            (question(outcome="wake lateral-border tracking"), "REFUTES", "0.09", BORDER),
            (question(outcome="wake lateral border tracking", intensity="9"), "SUPPORTS", "0.05", BORDER),
        )
        for hypothesis, expected, value, quote in cases:
            with self.subTest(hypothesis=hypothesis):
                self.assertTrue(should_route(hypothesis))
                result = resolve(hypothesis, self.document)
                self.assertEqual(result.stance, expected)
                self.assertIn(f"of {value} rotor diameters", result.summary)
                (span,) = result.excerpts
                self.assertEqual((span.quote, span.anchor, span.locator), (quote, CONCLUSIONS, CONCLUSIONS))
                self.assertLessEqual(len(span.quote.split()), 25)

    def test_permits_condition_first_comparisons_and_uses_exact_thresholds(self):
        prefix = f"According to https://doi.org/{DOI}, at 3% TI, was wake center tracking’s average RMSE"
        self.assertEqual(resolve(f"{prefix} <= 0.04 D?", self.document).stance, "SUPPORTS")
        self.assertEqual(resolve(f"{prefix} < 0.04 D?", self.document).stance, "REFUTES")

    def test_yaw_and_unreported_intensity_remain_unresolved(self):
        yaw = question(condition=" and a 10-degree turbine yaw offset")
        self.assertTrue(should_route(yaw))
        result = resolve(yaw, self.document)
        self.assertIsNone(result.stance)
        self.assertEqual(result.excerpts[0].anchor, LIMITATIONS)
        self.assertEqual(result.excerpts[0].quote, YAW)
        missing = resolve(question(intensity="5"), self.document)
        self.assertIsNone(missing.stance)
        self.assertEqual(missing.excerpts[0].quote, CENTRE)

    def test_requires_a_unique_anchored_report_with_distinct_conditions_and_ordering(self):
        pages = (
            [section(CENTRE, LIMITATIONS)],
            [section(CENTRE.replace(", respectively", ""))],
            [section(CENTRE.replace("3 %", "9 %"))],
            [section(CENTRE), section(CENTRE)],
            [section(BORDER)],
            [section(f"{CENTRE}, except for a separate simulation run.")],
        )
        for source_pages in pages:
            with self.subTest(source_pages=source_pages):
                result = resolve(question(), {"pages": source_pages})
                self.assertIsNone(result.stance)
                self.assertFalse(result.excerpts)

    def test_additional_conditions_and_incompatible_units_never_reuse_a_value(self):
        for hypothesis in (
            question(condition=" for a partially impinged wake"),
            question(condition=" compared with 9% ambient turbulence intensity"),
            question(unit="metres"),
            question(outcome="wake centre tracking and wake lateral border tracking"),
        ):
            with self.subTest(hypothesis=hypothesis):
                self.assertTrue(should_route(hypothesis))
                self.assertIsNone(resolve(hypothesis, self.document).stance)
        self.assertFalse(should_route(f"In DOI {DOI}, how was wind field reconstruction performed?"))
