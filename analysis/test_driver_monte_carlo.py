import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from analysis.driver_monte_carlo import (
    collect_driver_stats, collect_race_rows, run_driver_monte_carlo,
    simulate_full_world_season,
)
from engine.world_factory import build_new_world


class DriverRaceExportTests(unittest.TestCase):
    def test_race_capture_matches_season_totals_without_changing_results(self):
        base = build_new_world()
        rows = []
        original = simulate_full_world_season(base, seed=7)
        captured = simulate_full_world_season(
            base, seed=7,
            on_race_complete=lambda state, seed: rows.extend(collect_race_rows(state, 7, seed)),
        )
        self.assertEqual(collect_driver_stats(original), collect_driver_stats(captured))
        for sid, state in captured.series_states.items():
            series_rows = [r for r in rows if r["series_id"] == sid]
            rounds = sorted({r["round"] for r in series_rows})
            self.assertEqual(rounds, [i + 1 for i, track in enumerate(state.schedule) if track])
            for did, driver in state.drivers.items():
                results = [r for r in series_rows if r["driver_id"] == did]
                self.assertEqual([r["finish_pos"] for r in results], driver.finish_history)
                self.assertEqual(sum(r["dnf"] for r in results), driver.dnf_count)
                self.assertEqual(sum(r["earned"] for r in results), driver.points)
                if results:
                    self.assertEqual(results[-1]["standings_pos_after"], driver.final_standings_pos)
        self.assertTrue(all(not s.race_history for s in base.series_states.values()))

    def test_completed_race_is_readable_before_next_race_and_survives_failure(self):
        base = build_new_world()
        state = next(iter(base.series_states.values()))
        finished = simulate_full_world_season(base, seed=0)
        state = finished.series_states[state.series_id]
        state.race_history = state.race_history[:1]
        with tempfile.TemporaryDirectory() as directory:
            paths = [Path(directory) / name for name in ("summary.csv", "raw.csv", "races.csv")]

            def interrupted(world, seed, on_race_complete):
                on_race_complete(state, 123)
                with paths[2].open(newline="", encoding="utf-8") as handle:
                    saved = list(csv.DictReader(handle))
                self.assertEqual(len(saved), len(state.race_history[0]["order"]))
                self.assertEqual(saved[0]["race_seed"], "123")
                raise RuntimeError("interrupted")

            with patch("analysis.driver_monte_carlo.build_new_world", return_value=base), patch(
                "analysis.driver_monte_carlo.simulate_full_world_season", side_effect=interrupted
            ):
                with self.assertRaisesRegex(RuntimeError, "interrupted"):
                    run_driver_monte_carlo(1, *paths)
            self.assertTrue(paths[2].exists())
            self.assertFalse(paths[0].exists())


if __name__ == "__main__":
    unittest.main()
