import unittest
from types import SimpleNamespace

from engine.season import standings_movement


class StandingsMovementTests(unittest.TestCase):
    def state(self):
        return SimpleNamespace(
            drivers={"a": SimpleNamespace(points=20, wins=0),
                     "b": SimpleNamespace(points=40, wins=1),
                     "c": SimpleNamespace(points=10, wins=0)},
            race_index=2, chase_pre_reset_points={},
            race_history=[{"round": 1}, {"round": 2, "winner_id": "b",
                "pts_breakdown": {"a": {"earned": 10}, "b": {"earned": 35}, "c": {"earned": 0}}}])

    def test_gains_losses_and_stable_ties(self):
        self.assertEqual(standings_movement(self.state()), {"b": 2, "a": -1, "c": -1})

    def test_first_race_and_off_week(self):
        state = self.state()
        state.race_history = state.race_history[-1:]
        self.assertTrue(all(v is None for v in standings_movement(state).values()))
        state.race_index = 3
        self.assertTrue(all(v == 0 for v in standings_movement(state).values()))

    def test_chase_reset_uses_pre_reset_totals(self):
        state = self.state()
        state.drivers["a"].points = 2001
        state.drivers["b"].points = 2000
        state.drivers["c"].points = 100
        state.chase_pre_reset_points = {"a": 100, "b": 145}
        state.race_history[-1].update(chase_started=True, chase_field=["a", "b"])
        self.assertEqual(standings_movement(state), {"a": 2, "b": -1, "c": -1})

    def test_missing_old_save_history(self):
        state = self.state()
        state.race_history[-1].pop("pts_breakdown")
        self.assertTrue(all(v is None for v in standings_movement(state).values()))


if __name__ == "__main__":
    unittest.main()
