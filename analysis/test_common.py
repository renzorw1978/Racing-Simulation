import argparse
import csv
import tempfile
import unittest
from pathlib import Path

from analysis.common import positive_int, stable_seed, write_csv


class AnalysisCommonTests(unittest.TestCase):
    def test_positive_int_rejects_non_positive_values(self):
        self.assertEqual(positive_int("3"), 3)
        with self.assertRaises(argparse.ArgumentTypeError):
            positive_int("0")

    def test_stable_seed_is_repeatable_and_sensitive_to_context(self):
        self.assertEqual(stable_seed("race", 1, "cup"), stable_seed("race", 1, "cup"))
        self.assertNotEqual(stable_seed("race", 1, "cup"), stable_seed("race", 2, "cup"))

    def test_writer_preserves_fields_from_every_row_type(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            destination = Path(temp_dir) / "mixed.csv"
            write_csv(
                [
                    {"row_type": "first", "first_only": 1},
                    {"row_type": "second", "second_only": 2},
                ],
                destination,
            )

            with destination.open(newline="", encoding="utf-8") as handle:
                reader = csv.DictReader(handle)
                rows = list(reader)

            self.assertEqual(
                reader.fieldnames,
                ["row_type", "first_only", "second_only"],
            )
            self.assertEqual(rows[1]["second_only"], "2")


if __name__ == "__main__":
    unittest.main()
