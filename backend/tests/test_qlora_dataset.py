import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from backend.finetune import generate_dataset as dataset
from backend.finetune.train_qlora import load_dataset


class QLoRADatasetTests(unittest.TestCase):
    def test_fixture_groups_stay_disjoint_and_deterministic(self):
        records = dataset.fixtures()
        train, validation = dataset.split_records(records, 0.25, 42)
        self.assertEqual((len(train), len(validation)), (12, 4))
        train_groups = {row["group_id"] for row in train}
        validation_groups = {row["group_id"] for row in validation}
        self.assertEqual((len(train_groups), len(validation_groups)), (6, 2))
        self.assertFalse(train_groups & validation_groups)
        self.assertEqual((train, validation), dataset.split_records(records, 0.25, 42))
        self.assertTrue(all(row["origin"] == "synthetic_fixture" for row in train + validation))

    def test_rejects_quote_found_only_at_a_different_locator(self):
        example = dataset.fixtures()[0]
        example["answer"]["passages"][0]["locator"] = "Fixture limitations"
        with self.assertRaisesRegex(ValueError, "exact contiguous quote"):
            dataset.prepare(example)

    def test_rejects_cross_group_page_overlap(self):
        original = dataset.fixtures()[0]
        duplicate = deepcopy(original)
        duplicate["group_id"] = "another-id"
        with self.assertRaisesRegex(ValueError, "same source page or URL"):
            dataset.split_records([original, duplicate], 0.25, 42)

    def test_rejects_setup_not_in_excerpts(self):
        example = dataset.fixtures()[0]
        example["answer"]["setup"]["hardware"] = "Imaginary hardware"
        with self.assertRaisesRegex(ValueError, "literal source span"):
            dataset.prepare(example)

    def test_saved_split_is_hash_checked_before_training(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "split"
            with patch("sys.argv", ["generate_dataset", "--fixtures", "--output", str(path)]), patch("builtins.print"):
                dataset.main()
            self.assertEqual(len(load_dataset(path)["validation"]), 4)
            (path / "validation.jsonl").write_text("{}\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "verified dataset manifest"):
                load_dataset(path)
