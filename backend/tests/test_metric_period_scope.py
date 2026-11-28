import unittest

from backend.metric_period_scope import prefer_named_rmse_month
from backend.pipeline import cite_quote


DOI = "10.1234/monthly-rmse"
QUESTION = f"In study {DOI}, did the instrument stay below 9 mm RMSE in April?"
LOCATOR = "Monthly validation › Sensor observations"
URL = "https://example.edu/source#observations"
REPORT = "The instrument's observed RMSE was 8.1 mm in April."


def source(*sentences):
    page = {"page": None, "locator": LOCATOR, "source_url": URL, "text": " ".join(sentences)}
    document = {"doi": DOI, "paper_id": "actual-paper", "sources": ["Publisher"], "pages": [page]}
    return document, [{"locator": LOCATOR, "text": page["text"]}]


class MetricPeriodScopeTests(unittest.TestCase):
    def test_named_comparison_returns_the_verified_quantity_period_and_exact_locator(self):
        doc, selected = source(REPORT)
        candidate = prefer_named_rmse_month(QUESTION, doc, selected)
        self.assertEqual(candidate, (REPORT, LOCATOR))
        evidence = cite_quote(doc, *candidate)
        self.assertTrue(evidence.verified)
        self.assertEqual(evidence.url, URL)
        self.assertEqual(evidence.stance, "CONTEXT")

    def test_period_in_leading_phrase_and_explicit_year(self):
        report = "In April 2024, the observed root-mean-square error equaled 8.1 mm."
        doc, selected = source(report)
        question = f"Did {DOI} report RMSE in April 2024 below 9 mm?"
        self.assertEqual(prefer_named_rmse_month(question, doc, selected), (report, LOCATOR))
        self.assertIsNone(prefer_named_rmse_month(question.replace("2024", "2025"), doc, selected))
        doc, selected = source(REPORT)
        self.assertIsNone(prefer_named_rmse_month(question, doc, selected))

    def test_source_period_can_bind_inside_the_metric_phrase(self):
        report = "The calibrated sensor's measured RMSE in April was 8.1 mm."
        doc, selected = source(report)
        question = f"Did {DOI} show RMSE was below 9 mm in April?"
        self.assertEqual(prefer_named_rmse_month(question, doc, selected), (report, LOCATOR))

    def test_nonmatching_scope_in_question_abstains(self):
        doc, selected = source(REPORT)
        cases = (
            QUESTION.replace(DOI, "another study"),
            QUESTION.replace(DOI, "10.1234/different"),
            QUESTION.replace(DOI, f"{DOI} and 10.1234/different"),
            QUESTION.replace("April", "April or May"),
            QUESTION.replace("in April", "on test day"),
            QUESTION.replace("in April", "in May"),
            QUESTION.replace("mm RMSE", "mm bias"),
            QUESTION.replace("below 9 mm RMSE", "use RMSE to predict bias below 9 mm"),
            QUESTION.replace("below 9 mm RMSE", "below 9 mm RMSE or above 12 mm bias"),
            QUESTION.replace("below 9 mm RMSE", "below 9 cm RMSE"),
        )
        for question in cases:
            with self.subTest(question=question):
                self.assertIsNone(prefer_named_rmse_month(question, doc, selected))

    def test_unmeasured_uncertain_and_other_source_statements_abstain(self):
        cases = (
            "In April, the instrument may have an RMSE of 8.1 mm.",
            "In April, the modeled device can produce an RMSE of 8.1 mm.",
            "In April, an RMSE of 8.1 mm was a target rather than an observation.",
            "The threshold specified an RMSE of 8.1 mm in April.",
            "The report uses an expected RMSE of 8.1 mm in April.",
            "In April, no RMSE of 8.1 mm was measured.",
            "An RMSE of 8.1 mm in April is expected after calibration.",
            "In April, the prior paper reported an RMSE of 8.1 mm.",
            "In April, the site was visited but the sensor RMSE was 8.1 mm in a later test.",
            "May conditions show an RMSE of 8.1 mm.",
        )
        for sentence in cases:
            with self.subTest(sentence=sentence):
                self.assertIsNone(prefer_named_rmse_month(QUESTION, *source(sentence)))

    def test_wrong_metrics_compound_units_and_ambiguous_values_abstain(self):
        cases = (
            "The sum of errors in April was 8.1 mm.",
            "In April, the calibration map's trueness was 8.1 mm.",
            "The reported RMSE was 8.1 mm per hour in April.",
            "In April, observed RMSE was 8.1 mm / s.",
            "The observed RMSE for April was 8.1 mm−1.",
            "In April, actual RMSE was 8.1 cm.",
            "In April, the observed RMSE was 8.1 mm and 11 mm.",
            "The observed RMSE was 8.1 mm during April and May.",
            "The observed RMSE was 8.1 mm in April and the competing RMSE is unavailable.",
            "The observed RMSE was between 8.1 and 11 mm in April.",
        )
        for sentence in cases:
            with self.subTest(sentence=sentence):
                self.assertIsNone(prefer_named_rmse_month(QUESTION, *source(sentence)))

    def test_two_verified_measurements_on_selected_pages_abstain(self):
        alternative = "In April, the alternate setup had an RMSE of 8.6 mm."
        doc, selected = source(REPORT, alternative)
        self.assertIsNone(prefer_named_rmse_month(QUESTION, doc, selected))

    def test_selected_text_must_contain_the_actual_source_sentence_at_its_locator(self):
        doc, selected = source("In April, the observed RMSE was 5.4 mm.")
        self.assertIsNone(prefer_named_rmse_month(QUESTION, doc, [{"locator": LOCATOR, "text": REPORT}]))
        self.assertIsNone(prefer_named_rmse_month(QUESTION, doc, [{**selected[0], "locator": "Wrong section"}]))
        self.assertIsNone(prefer_named_rmse_month(QUESTION, doc, [{"locator": LOCATOR, "text": "the observed RMSE was 5.4 mm"}]))

    def test_long_source_sentence_returns_only_a_contiguous_citable_span(self):
        part = "The new pump arrangement documented by the two named local laboratories under their archived operational protocol recorded a final RMSE of 8.1 mm in April"
        long_report = part + ", as described in the supplemental archive released alongside the published observations."
        doc, selected = source(long_report)
        excerpt, locator = prefer_named_rmse_month(QUESTION, doc, selected)
        self.assertIn("RMSE of 8.1 mm in April", excerpt)
        self.assertLessEqual(len(excerpt.split()), 25)
        self.assertTrue(cite_quote(doc, excerpt, locator).verified)
