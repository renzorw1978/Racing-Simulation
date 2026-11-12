import unittest

from engine.race_sim import RaceResult
from engine.season import apply_race_result, maybe_start_chase, postseason_config
from models.driver import Driver
from models.season_state import SeasonState
from models.team import Team
from models.track import Track


class PostseasonTests(unittest.TestCase):
    def make_state(self, series_id="cup", championship_format="chase"):
        state = SeasonState(
            year=2026,
            series_id=series_id,
            championship_format=championship_format,
        )
        state.schedule = [Track(str(i), f"Track {i}", "short", 0.1, 1.0) for i in range(12)]
        team = Team("team", "Team", "Team", "1", 70, 70, seat_count=20)
        state.add_team(team)
        for i in range(20):
            driver = Driver(
                id=f"d{i}",
                first_name="Driver",
                last_name=str(i),
                ratings={"short": 70},
                consistency=70,
                aggression=70,
                clutch=70,
                age=25,
                potential=75,
                peak_age_start=30,
                peak_age_end=40,
                dev_rate=2,
            )
            state.add_driver(driver)
            team.add_driver(driver)
        return state

    def result(self, state):
        order = list(state.drivers)
        return RaceResult("track", order, [], {}, [order, order, order])

    def test_cup_chase_starts_with_ten_races_remaining(self):
        state = self.make_state()
        apply_race_result(state, self.result(state))
        self.assertFalse(state.chase_active)
        apply_race_result(state, self.result(state))
        self.assertTrue(state.chase_active)
        self.assertEqual(len(state.chase_driver_ids), 16)
        self.assertTrue(all(state.drivers[did].points >= 2_000 for did in state.chase_driver_ids))
        self.assertLess(state.drivers["d19"].points, 2_000)

    def test_arca_never_uses_a_postseason(self):
        state = self.make_state(series_id="arca")
        self.assertIsNone(postseason_config(state))

    def test_2026_chase_seed_points_in_all_three_series(self):
        expected_points = [2100, 2075, 2065, 2060, 2055, 2050, 2045, 2040,
                           2035, 2030, 2025, 2020, 2015, 2010, 2005, 2000]
        for series_id, field_size, races in [("cup", 16, 10), ("oreilly", 12, 9), ("trucks", 10, 7)]:
            with self.subTest(series_id=series_id):
                state = self.make_state(series_id=series_id)
                for i, driver in enumerate(state.drivers.values()):
                    driver.points = 1000 - i * 10
                    driver.wins = i % 4  # Wins must not add reset bonuses.
                state.race_index = len(state.schedule) - races

                self.assertTrue(maybe_start_chase(state))
                self.assertEqual(state.chase_driver_ids, [f"d{i}" for i in range(field_size)])
                self.assertEqual(
                    [state.drivers[did].points for did in state.chase_driver_ids],
                    expected_points[:field_size],
                )
                self.assertEqual(state.chase_pre_reset_points,
                                 {f"d{i}": 1000 - i * 10 for i in range(field_size)})
                for i in range(field_size, 20):
                    self.assertEqual(state.drivers[f"d{i}"].points, 1000 - i * 10)

                state.drivers["d0"].points += 55
                self.assertFalse(maybe_start_chase(state))
                self.assertEqual(state.drivers["d0"].points, 2155)


if __name__ == "__main__":
    unittest.main()
