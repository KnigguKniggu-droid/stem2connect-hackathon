import unittest

from backend.pipeline import _evidence_stance, _ground_passages, _prefer_observation_window, extraction_request


QUESTION = "The field experiment recorded electrical output throughout a full 24-hour day."
RANGE = "Electrical output recorded from 10:00 to 16:00 local time, covering the primary daylight hours."
FINDING = "The module produced four watts more electrical power across the tested conditions."
PEAK = "Electrical output usually peaked near 14:00 on the test date."
METHOD = "The voltage meter automatically stored readings in a separate local file."


def case(observation=RANGE):
    locator = "PDF page 3"
    page = {"locator": locator, "page": 3, "text": " ".join((FINDING, PEAK, METHOD, observation))}
    document = {"paper_id": "pv", "sources": ["Publisher"], "pages": [page], "pdf_url": "https://example.org/paper.pdf"}
    excerpts = [
        {"excerpt_id": index, "locator": locator, "quote": quote}
        for index, quote in enumerate((FINDING, PEAK, METHOD), 1)
    ]
    return document, page, excerpts


class ObservationPeriodTests(unittest.TestCase):
    def test_retrieves_actual_clock_window_in_one_slot_from_same_page(self):
        document, page, excerpts = case()
        updated = _prefer_observation_window(document, QUESTION, [page], excerpts)
        self.assertEqual(updated[:2], excerpts[:2])
        self.assertEqual(len(updated), 3)
        self.assertEqual(updated[2], {**excerpts[2], "quote": RANGE})
        request = extraction_request("Test", QUESTION, [page], updated)
        self.assertIn("reports a complete recording window", request["instruction"])

    def test_preserves_slots_for_unrelated_hypothetical_and_compound_questions(self):
        for text, question in (
            ("ambient air pressure recorded from 10:00 to 16:00 local time every day.", QUESTION),
            ("Electrical output would be recorded from 10:00 to 16:00 local time.", QUESTION),
            (RANGE, "Did electrical output decline at the higher elevation?"),
            (RANGE, "Did the experiment record electrical output for 24 hours, and did its output decline?"),
        ):
            with self.subTest(text=text, question=question):
                document, page, excerpts = case(text)
                self.assertEqual(_prefer_observation_window(document, question, [page], excerpts), excerpts)
        self.assertEqual(_evidence_stance("SUPPORTS", question, "Test", FINDING), "SUPPORTS")

    def test_downgrades_unrelated_direction_and_keeps_direct_period_attribution(self):
        document, page, excerpts = case()
        expanded = _prefer_observation_window(document, QUESTION, [page], excerpts)
        proposed = [
            {"excerpt_id": 2, "stance": "SUPPORTS", "kind": "CLAIM", "summary": "The time of day proves continuous coverage."},
            {"excerpt_id": 3, "stance": "REFUTES", "kind": "NEGATIVE_RESULT", "summary": "The recorded window covered six hours."},
        ]
        citations, findings = _ground_passages(document, proposed, expanded, QUESTION)
        self.assertEqual([citation.stance for citation in citations], ["CONTEXT", "REFUTES"])
        self.assertEqual(findings[0].summary, "This excerpt provides scientific context for the hypothesis.")
        self.assertEqual(findings[1].evidence.quote, RANGE)
        self.assertEqual(findings[1].evidence.url, "https://example.org/paper.pdf#page=3")
        self.assertEqual(_evidence_stance("SUPPORTS", QUESTION, "Test",
                         "Electrical output was recorded continuously for 24 hours across the test date."), "SUPPORTS")
        self.assertEqual(_evidence_stance("REFUTES", QUESTION, "Test",
                         "Air pressure was measured from 08:00 to 12:00 local time."), "CONTEXT")
