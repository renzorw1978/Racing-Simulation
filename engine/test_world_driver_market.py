import random
import unittest

from engine.driver_market import does_driver_want_to_stay
from engine.world_driver_market import is_series_move_allowed, run_world_driver_market
from models.driver import Driver
from models.season_state import SeasonState
from models.team import Team
from models.world_state import WorldState


def make_driver(driver_id: str, series_id: str, team_id=None, contract_years=0) -> Driver:
    return Driver(
        id=driver_id,
        first_name="Test",
        last_name=driver_id,
        ratings={
            "intermediate": 75,
            "short_intermediate": 75,
            "short": 75,
            "road": 75,
            "superspeedway": 75,
            "super": 75,
        },
        consistency=75,
        aggression=70,
        clutch=75,
        age=22,
        potential=90,
        peak_age_start=27,
        peak_age_end=34,
        dev_rate=3,
        contract_years=contract_years,
        team_id=team_id,
        series_id=series_id,
    )


class WorldDriverMarketTests(unittest.TestCase):
    def test_moves_must_follow_adjacent_ladder_levels(self):
        self.assertTrue(is_series_move_allowed("cup", "oreilly"))
        self.assertTrue(is_series_move_allowed("arca", "trucks"))
        self.assertFalse(is_series_move_allowed("cup", "arca"))
        self.assertFalse(is_series_move_allowed("arca", "cup"))

    def test_standout_trucks_driver_can_make_rare_direct_cup_jump(self):
        driver = make_driver("standout", "trucks")
        driver.starts = 23
        driver.final_standings_pos = 2
        driver.wins = 4

        self.assertTrue(is_series_move_allowed("trucks", "cup", driver))

        driver.wins = 0
        driver.final_standings_pos = 14
        self.assertFalse(is_series_move_allowed("trucks", "cup", driver))

    def test_young_cup_driver_can_make_rare_trucks_reset(self):
        driver = make_driver("reset", "cup")
        driver.starts = 36
        driver.final_standings_pos = 27

        self.assertTrue(is_series_move_allowed("cup", "trucks", driver))
        self.assertFalse(is_series_move_allowed("cup", "arca", driver))

    def test_cup_free_agent_stays_unsigned_instead_of_dropping_to_arca(self):
        world = WorldState(year=2026)
        cup = SeasonState(year=2026, series_id="cup", series_rank=1)
        arca = SeasonState(year=2026, series_id="arca", series_rank=4)

        driver = make_driver("cup_fa", "cup")
        cup.add_driver(driver)

        arca_team = Team("arca_t1", "1", "ARCA Team", "1", 70, 70, seat_count=1)
        arca.add_team(arca_team)
        world.add_series("cup", cup)
        world.add_series("arca", arca)

        signings = run_world_driver_market(world, seed=7)

        self.assertEqual(signings, [])
        self.assertIsNone(driver.team_id)
        self.assertIn(driver.id, cup.drivers)

    def test_successful_lower_series_prospect_is_more_willing_to_test_market(self):
        driver = make_driver("prospect", "arca", team_id="arca_t1", contract_years=1)
        driver.starts = 20
        driver.final_standings_pos = 2
        driver.wins = 4
        driver.top10 = 17
        driver.finish_pos_sum = 140
        team = Team("arca_t1", "1", "Strong ARCA Team", "1", 95, 95, series_id="arca")
        team.add_driver(driver)

        result = does_driver_want_to_stay(driver, team, random.Random(3), debug=True)

        self.assertFalse(result["decision"])
        self.assertGreater(result["ambition_penalty"], 20.0)


if __name__ == "__main__":
    unittest.main()
