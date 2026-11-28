import asyncio
import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from backend import pipeline
from backend.finetune.excerpt_targets import validate_passages
from backend.finetune.generate_dataset import fixtures, prepare, split_records


class ExcerptContractTests(unittest.IsolatedAsyncioTestCase):
    async def test_prepared_prompt_and_selected_citation_match_the_live_contract(self):
        row = fixtures("excerpt-id")[0]
        prepared = prepare(row, "excerpt-id")
        expected_prompt = json.loads(prepared["messages"][1]["content"])
        answer = json.loads(prepared["messages"][-1]["content"])
        captured = []

        async def respond(task, prompt):
            self.assertEqual(task, "extractor")
            captured.append(json.loads(prompt))
            return answer, "stub"

        document = {
            "paper_id": row["group_id"], "title": row["title"],
            "url": "https://example.org", "sources": ["Synthetic"], "pages": row["pages"],
        }
        with patch.object(pipeline, "json_response", respond):
            paper, model = await pipeline._extract(document, row["hypothesis"], asyncio.Semaphore(1))
        self.assertEqual(captured, [expected_prompt])
        self.assertEqual(model, "stub")
        self.assertEqual(len(paper.findings), 1)
        self.assertTrue(paper.findings[0].evidence.verified)
        self.assertIn(row["answer"]["passages"][0]["quote"], paper.findings[0].evidence.quote)

    def test_rejects_invalid_and_duplicate_ids(self):
        row = prepare(fixtures("excerpt-id")[0], "excerpt-id")
        prompt = json.loads(row["messages"][1]["content"])
        answer = json.loads(row["messages"][-1]["content"])
        for invalid in (True, "1", 0, len(prompt["excerpts"]) + 1):
            changed = deepcopy(answer)
            changed["passages"][0]["excerpt_id"] = invalid
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "integer excerpt IDs"):
                validate_passages(changed, prompt)
        answer["passages"].append(deepcopy(answer["passages"][0]))
        with self.assertRaisesRegex(ValueError, "integer excerpt IDs"):
            validate_passages(answer, prompt)

    def test_exact_grounding_rejects_fabricated_candidate_text(self):
        row = prepare(fixtures("excerpt-id")[0], "excerpt-id")
        prompt = json.loads(row["messages"][1]["content"])
        answer = json.loads(row["messages"][-1]["content"])
        excerpt_id = answer["passages"][0]["excerpt_id"]
        prompt["excerpts"][excerpt_id - 1]["quote"] = "A fabricated result is present in this generated text."
        with self.assertRaisesRegex(ValueError, "not grounded"):
            validate_passages(answer, prompt)

    def test_explicit_holdout_cannot_reuse_a_training_document(self):
        rows = fixtures("excerpt-id")
        with self.assertRaisesRegex(ValueError, "disjoint document groups"):
            split_records(rows, 0.25, 42, target_format="excerpt-id", holdout=[rows[0]])

    def test_legacy_format_remains_available_without_candidate_ids(self):
        row = prepare(fixtures()[0], "quote")
        prompt = json.loads(row["messages"][1]["content"])
        answer = json.loads(row["messages"][-1]["content"])
        self.assertNotIn("excerpts", prompt)
        self.assertEqual(set(answer["passages"][0]), {"quote", "locator", "stance"})


if __name__ == "__main__":
    unittest.main()
