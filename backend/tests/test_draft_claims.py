import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import main


class DraftClaimsTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)

    def review(self, draft):
        reply = self.client.post("/api/draft/claims", json={"draft": draft})
        reply.raise_for_status()
        payload = reply.json()
        self.assertEqual(payload["offset_encoding"], "unicode_code_points")
        for claim in payload["claims"]:
            self.assertEqual(draft[claim["start"]:claim["end"]], claim["text"])
        return payload["claims"]

    def test_two_detached_scientific_claims_are_returned_exactly(self):
        detection = "In study 10.3390/s24092736, MAD at k = 2.5 gave a detection probability below 95% for 0.1 mm cracks."
        width_error = "In study 10.3390/s24092736, the mean width estimation error was below 50% under k = 2.5."
        with patch.object(main, "analyze") as analyze:
            claims = self.review(f"  {detection}  {width_error}\r\n")
            analyze.assert_not_called()
        self.assertEqual([claim["text"] for claim in claims], [detection, width_error])
        self.assertTrue(all(claim["issue"] is None for claim in claims))

    def test_preserves_decimal_abbreviation_and_unicode_offsets(self):
        first = "🔬 The study by Avendaño et al. reports 97% at 0.1 mm, e.g. at k = 2.5."
        second = "The comparator used 100 μm cracks."
        draft = f" \r\n  - {first}\r\n  • {second}\r\n"
        claims = self.review(draft)
        self.assertEqual([claim["text"] for claim in claims], [first, second])
        self.assertEqual(claims[1]["start"], draft.index(second))

    def test_flags_compound_claims_and_dependent_scope(self):
        claims = self.review(
            "Detection was below 95% while width error stayed below 50%. "
            "It improved later. Under this exact setting, the result changed. "
            "Increasing the threshold to k = 3.5 changed the result. "
            "Although we measured 97% detection, the width error was 193%."
        )
        self.assertEqual(len(claims), 5)
        self.assertIn("linked clauses", claims[0]["issue"])
        self.assertIn("refers to", claims[1]["issue"])
        self.assertIn("refers to", claims[2]["issue"])
        self.assertIn("refers to", claims[3]["issue"])
        self.assertIn("linked clauses", claims[4]["issue"])

    def test_source_text_is_not_normalized_before_offsets(self):
        first = "Cafe\u0301 threshold (see Fig. 3 vs. Fig. 4) was 0.1 mm。"
        second = "另一项独立测试报告不同结果。"
        claims = self.review(f"🔬 {first}{second}\r\n")
        self.assertEqual([claim["text"] for claim in claims], [f"🔬 {first}", second])

    def test_preserves_all_candidates_for_review(self):
        drafts = [f"Study {index} reported an independent result." for index in range(6)]
        claims = self.review("\n\n".join(drafts))
        self.assertEqual([claim["text"] for claim in claims], drafts)
        self.assertEqual([claim["id"] for claim in claims], [f"claim-{i + 1}" for i in range(6)])

    def test_rejects_empty_or_oversize_drafts(self):
        for draft in (" " * 25, "x" * 4001):
            with self.subTest(draft_length=len(draft)):
                reply = self.client.post("/api/draft/claims", json={"draft": draft})
                self.assertEqual(reply.status_code, 422)
