import csv
import tempfile
import unittest
from pathlib import Path

from analysis.dev_analysis import RATING_FIELDS, driver_snapshot, run_dev_analysis
from engine.dev import trait_development_limits
from engine.world_factory import build_new_world


class DevelopmentAnalysisTests(unittest.TestCase):
    def test_snapshot_uses_current_fractional_progress_and_trait_limits(self):
        world = build_new_world()
        driver = next(iter(next(iter(world.series_states.values())).drivers.values()))
        driver.development_progress["consistency"] = 0.375

        snapshot = driver_snapshot(driver)
        limits = trait_development_limits(driver)

        self.assertEqual(snapshot["consistency_limit"], limits["consistency"])
        self.assertEqual(snapshot["clutch_limit"], limits["clutch"])
        self.assertAlmostEqual(
            snapshot["consistency_effective"], driver.consistency + 0.375
        )
        for field in RATING_FIELDS:
            self.assertIn(f"{field}_progress", snapshot)
            self.assertIn(f"{field}_effective", snapshot)

    def test_report_models_a_completed_season_and_exports_current_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            raw_path = Path(directory) / "raw.csv"
            summary_path = Path(directory) / "summary.csv"
            run_dev_analysis(1, raw_path, summary_path)

            with raw_path.open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))

            self.assertTrue(rows)
            originals = [row for row in rows if row["driver_origin"] == "starting_roster"]
            generated = [row for row in rows if row["driver_origin"] == "generated"]
            self.assertTrue(all(row["participation_rate"] == "1.0" for row in originals))
            self.assertTrue(generated)
            self.assertTrue(all(row["participation_rate"] == "0.0" for row in generated))
            self.assertEqual({int(row["season_index"]) for row in rows}, set(range(1, 11)))
            self.assertEqual(len({row["entry_year"] for row in generated}), 10)
            careers = {}
            for row in rows:
                careers.setdefault(row["driver_id"], []).append(row)
            for career in careers.values():
                for before, after in zip(career, career[1:]):
                    self.assertEqual(before["age_after"], after["age_before"])
                    for field in ("overall", *RATING_FIELDS):
                        self.assertEqual(before[f"{field}_after"], after[f"{field}_before"])
            for field in (
                "sim_seed",
                "consistency_limit_before",
                "clutch_limit_before",
                "consistency_effective_delta",
                "clutch_effective_delta",
            ):
                self.assertIn(field, rows[0])
            self.assertTrue(summary_path.exists())
            with summary_path.open(newline="", encoding="utf-8") as handle:
                summaries = list(csv.DictReader(handle))
            for summary in summaries:
                career = careers[summary["driver_id"]]
                self.assertEqual(int(summary["samples"]), len(career))
                for field in ("overall", *RATING_FIELDS):
                    self.assertEqual(summary[f"{field}_initial"], career[0][f"{field}_before"])
                    self.assertEqual(summary[f"{field}_final"], career[-1][f"{field}_after"])

    def test_runs_are_reproducible_and_generated_careers_stay_separate(self):
        with tempfile.TemporaryDirectory() as directory:
            raw_path = Path(directory) / "raw.csv"
            summary_path = Path(directory) / "summary.csv"
            run_dev_analysis(2, raw_path, summary_path, years=2)
            first_raw, first_summary = raw_path.read_bytes(), summary_path.read_bytes()
            run_dev_analysis(2, raw_path, summary_path, years=2)
            self.assertEqual(first_raw, raw_path.read_bytes())
            self.assertEqual(first_summary, summary_path.read_bytes())
            with summary_path.open(newline="", encoding="utf-8") as handle:
                summaries = list(csv.DictReader(handle))
            self.assertEqual({row["sim"] for row in summaries}, {"0", "1"})
            self.assertTrue(all(int(row["samples"]) <= 2 for row in summaries))

    def test_invalid_run_settings_do_not_write_reports(self):
        with tempfile.TemporaryDirectory() as directory:
            raw_path = Path(directory) / "raw.csv"
            summary_path = Path(directory) / "summary.csv"
            for sims, years in ((0, 10), (1, 0)):
                with self.assertRaises(ValueError):
                    run_dev_analysis(sims, raw_path, summary_path, years=years)
            with self.assertRaises(ValueError):
                run_dev_analysis(1, raw_path, raw_path)
            self.assertFalse(raw_path.exists())


if __name__ == "__main__":
    unittest.main()
