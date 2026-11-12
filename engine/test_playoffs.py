import json
import unittest

from engine import playoffs
from engine.race_sim import RaceResult
from engine.season import apply_race_result, reset_for_new_season, standings_order
from engine import test_postseason
from models.track import Track
from persistence.save_load import _state_to_dict, _state_from_dict


class PlayoffTests(unittest.TestCase):
    def make_state(self, series="cup"):
        state = test_postseason.PostseasonTests().make_state(series, "playoffs")
        count = playoffs.PLAYOFF_CONFIG[series]["races"] + 2
        state.schedule = [Track(str(i), f"Track {i}", "short", .1, 1.) for i in range(count)]
        return state

    def race(self, state, first="d0", stage_first=None):
        order = [first] + [did for did in state.drivers if did != first]
        stage_first = stage_first or first
        stage = [stage_first] + [did for did in state.drivers if did != stage_first]
        apply_race_result(state, RaceResult("track", order, [], {}, [stage, stage, order]))

    def start(self, series="cup"):
        state = self.make_state(series)
        self.race(state)
        self.assertFalse(playoffs.data(state).get("active", False))
        self.race(state)
        self.assertTrue(state.playoff_data["active"])
        return state

    def test_bonuses_and_initial_reset(self):
        state = self.start()
        self.assertEqual(playoffs.bonus_breakdown(state, "d0"), (4, 10, 15))
        self.assertEqual(state.drivers["d0"].points, 2029)
        self.assertEqual(list(state.playoff_data["regular_bonus"].values()), playoffs.REGULAR_BONUSES)
        self.assertEqual(state.drivers["d1"].points, 2010)
        self.assertLess(state.drivers["d19"].points, 2000)

    def test_low_points_winner_qualifies_and_excess_winners(self):
        state = self.make_state("trucks")
        for i, d in enumerate(state.drivers.values()):
            d.points = 1000 - i * 10
        state.drivers["d19"].wins = 1
        self.assertIn("d19", playoffs.qualifying_order(state)[:10])
        for d in state.drivers.values():
            d.wins = 1
        state.drivers["d0"].wins = 0
        state.drivers["d19"].wins = 2
        self.assertEqual(playoffs.qualifying_order(state)[:3], ["d0", "d19", "d1"])
        self.assertNotIn("d18", playoffs.qualifying_order(state)[:10])

    def test_all_series_rounds_and_champion(self):
        for series, cfg in playoffs.PLAYOFF_CONFIG.items():
            with self.subTest(series=series):
                state = self.start(series)
                p = state.playoff_data
                self.assertEqual(len(p["contenders"]), cfg["field_size"])
                for next_size in cfg["fields"][1:]:
                    for _ in range(3):
                        self.race(state)
                    self.assertEqual(len(p["contenders"]), next_size)
                    self.assertEqual(p["round_races"], 0)
                    self.assertEqual(p["round_winners"], [])
                    if next_size != 4:
                        base = 4000 if next_size == 8 else 3000
                        self.assertEqual(state.drivers["d0"].points, base + playoffs.bonus_points(state, "d0"))
                self.assertTrue(all(state.drivers[did].points == 5000 for did in p["contenders"]))
                finalist = p["contenders"][-1]
                bonus_before = playoffs.bonus_points(state, "d0")
                order = ["d19", finalist] + [did for did in state.drivers if did not in ("d19", finalist)]
                stages = ["d0"] + [did for did in state.drivers if did != "d0"]
                apply_race_result(state, RaceResult("track", order, [], {}, [stages, stages, order]))
                self.assertTrue(p["finished"])
                self.assertEqual(standings_order(state)[0], finalist)
                self.assertEqual(state.race_index, len(state.schedule))
                self.assertEqual(playoffs.bonus_points(state, "d0"), bonus_before)
                self.assertEqual(state.race_history[-1]["pts_breakdown"]["d0"]["stage1_pts"], 0)
                self.assertEqual(state.race_history[-1]["standings_after"][0], finalist)
                from engine.season_transition import build_season_summary
                self.assertEqual(build_season_summary(state)["champion_id"], finalist)

    def test_round_win_advances_low_points_driver_and_elimination_ledger(self):
        state = self.start()
        self.race(state, "d15")
        self.assertEqual(playoffs.status(state, "d15"), "Advanced (win)")
        self.race(state)
        state.drivers["d15"].points = 0
        self.assertEqual(standings_order(state)[0:2], ["d0", "d15"])
        self.race(state)
        p = state.playoff_data
        self.assertIn("d15", p["contenders"])
        eliminated = next(did for did in p["field"] if did not in p["contenders"])
        self.assertEqual(state.drivers[eliminated].points, p["eliminated_points"][eliminated])
        self.race(state, eliminated)
        self.assertNotIn(eliminated, p["round_winners"])
        self.assertEqual(playoffs.status(state, eliminated), "Eliminated")

    def test_round_points_tie_uses_best_round_finish(self):
        state = self.start("trucks")
        self.race(state, "d9")
        self.race(state)
        order = list(state.drivers)
        for i, did in enumerate(order):
            # Cancel next race's award, creating a points tie across the field.
            from engine.season import POINTS, STAGE_POINTS
            finish_points = 40 if i == 0 else POINTS[i]
            state.drivers[did].points = 2100 - finish_points - (2 * STAGE_POINTS[i] if i < 10 else 0)
        self.race(state)
        self.assertEqual(set(state.playoff_data["contenders"]), {"d0", "d1", "d2", "d3", "d4", "d5", "d6", "d9"})

    def test_eliminated_totals_include_every_playoff_race(self):
        state = self.start()
        p = state.playoff_data
        opening = {did: state.drivers[did].points for did in p["field"]}
        for race_index in range(10):
            self.race(state, "d0" if race_index < 3 else "d15")
            for did in p["field"]:
                if did in p["contenders"]:
                    continue
                expected = opening[did] + sum(rec["pts_breakdown"].get(did, {}).get("earned", 0)
                                              for rec in state.race_history[2:])
                self.assertEqual(state.drivers[did].points, expected)
                self.assertEqual(p["eliminated_points"][did], expected)
        self.assertTrue(p["finished"])
        # A first-round elimination can still finish fifth by outscoring all
        # other eliminated drivers over the entire postseason.
        self.assertEqual(standings_order(state)[4], "d15")

    def test_save_reload_and_new_season(self):
        state = self.start("oreilly")
        self.race(state, "d11")
        restored = _state_from_dict(json.loads(json.dumps(_state_to_dict(state))))
        self.assertEqual(restored.playoff_data, state.playoff_data)
        for _ in range(6):
            self.race(state)
            self.race(restored)
        self.assertEqual(standings_order(restored), standings_order(state))
        self.assertEqual(restored.playoff_data, state.playoff_data)
        reset_for_new_season(restored)
        self.assertEqual(restored.playoff_data, {})
        self.assertEqual(restored.championship_format, "playoffs")
        old = _state_to_dict(restored)
        old.pop("playoff_data")
        self.assertEqual(_state_from_dict(old).playoff_data, {})

    def test_off_week_does_not_shorten_regular_season(self):
        state = self.make_state()
        state.schedule.insert(1, None)
        self.race(state)
        self.assertFalse(state.playoff_data.get("active", False))
        state.race_index += 1
        self.race(state)
        self.assertTrue(state.playoff_data["active"])

    def test_arca_and_full_season_do_not_enable_playoffs(self):
        state = self.make_state()
        state.series_id = "arca"
        self.assertFalse(playoffs.enabled(state))
        state.series_id = "cup"
        state.championship_format = "full_season"
        self.race(state)
        self.assertEqual(state.playoff_data, {})


if __name__ == "__main__":
    unittest.main()
