import unittest

from engine.manager_offseason import (
    advance_free_agency_week,
    car_purchase_cost,
    create_expansion_team,
    driver_signing_cost,
    eligible_free_agents,
    free_agent_interest,
    make_free_agent_offer,
    prepare_manager_offseason,
    purchase_car,
    scaled_starting_budget,
    sign_free_agent,
    sign_sponsor,
    sponsor_offers,
)
from models.car_entry import CarEntry
from models.driver import Driver
from models.season_state import SeasonState
from models.sponsor import Sponsor
from models.track import Track
from models.team import Team
from models.world_state import WorldState


class ManagerOffseasonTests(unittest.TestCase):
    def setUp(self):
        state = SeasonState(year=2027, series_id="arca", series_name="ARCA")
        state.schedule = [Track("t", "Test Track", "short", 0.2, 1.0) for _ in range(10)]
        state.add_sponsor(Sponsor(
            id="s1",
            name="Test Brand",
            tier="major",
            budget_per_race=100_000,
            min_races=2,
            target_races=4,
            max_races=6,
            loyalty=0.5,
            performance_bias=0.5,
            market_bias=0.5,
        ))
        state.add_driver(Driver(
            id="free_agent",
            first_name="Free",
            last_name="Driver",
            ratings={
                "intermediate": 60,
                "short_intermediate": 60,
                "short": 60,
                "road": 60,
                "speedway": 60,
                "super": 60,
            },
            consistency=60,
            aggression=60,
            clutch=60,
            age=22,
            potential=75,
            peak_age_start=30,
            peak_age_end=40,
            dev_rate=2,
            contract_years=0,
        ))
        self.world = WorldState(
            year=2027,
            series_states={"arca": state},
            phase="offseason_complete",
            game_mode="manager",
            past_world_seasons=[{"year": 2026, "series": {}}],
        )
        self.state = state

    def test_expansion_team_buys_entries_from_its_budget(self):
        success, _, team = create_expansion_team(
            self.world, "arca", "Player Racing", "Competitive", "7"
        )
        self.assertTrue(success)
        self.assertEqual(team.seat_count, 1)
        self.assertLess(team.current_budget, scaled_starting_budget("arca", "Competitive"))

        next_cost = car_purchase_cost(team)
        before = team.current_budget
        success, _, entry = purchase_car(self.state, team, "8")
        self.assertTrue(success)
        self.assertEqual(entry.car_number, "8")
        self.assertEqual(team.current_budget, before - next_cost)

        success, _, _ = purchase_car(self.state, team, "8")
        self.assertFalse(success)

    def test_player_can_sign_driver_and_sponsor(self):
        success, _, team = create_expansion_team(
            self.world, "arca", "Player Racing", "Competitive", "7"
        )
        self.assertTrue(success)
        driver = self.state.drivers["free_agent"]
        signing_cost = driver_signing_cost(driver, "arca", 2)
        before_driver = team.current_budget

        success, _ = sign_free_agent(self.world, team.id, driver.id, 2)
        self.assertTrue(success)
        self.assertEqual(driver.team_id, team.id)
        self.assertEqual(team.current_budget, before_driver - signing_cost)

        offer = sponsor_offers(self.state, team, driver)[0]
        before_sponsor = team.current_budget
        success, _ = sign_sponsor(
            self.state, team.id, driver.id, offer["sponsor"].id, 2, seed=3
        )
        self.assertTrue(success)
        self.assertEqual(len(driver.race_sponsors), 2)
        self.assertGreater(team.current_budget, before_sponsor)

    def test_player_sponsor_inventory_excludes_off_weeks(self):
        _, _, team = create_expansion_team(
            self.world, "arca", "Player Racing", "Competitive", "7"
        )
        driver = self.state.drivers["free_agent"]
        success, _ = sign_free_agent(self.world, team.id, driver.id, 2)
        self.assertTrue(success)
        track = self.state.schedule[0]
        self.state.schedule = [None, track, None, track, None]
        offer = sponsor_offers(self.state, team, driver)[0]
        self.assertEqual(offer["max_races"], 2)
        opening = team.current_budget
        success, _ = sign_sponsor(self.state, team.id, driver.id, offer["sponsor"].id, 2, seed=3)
        self.assertTrue(success)
        self.assertEqual(set(driver.race_sponsors), {2, 4})
        self.assertEqual(team.current_budget - opening, 2 * offer["money_per_race"])
        self.assertEqual(sponsor_offers(self.state, team, driver), [])

    def test_three_week_market_resolves_offers_when_week_advances(self):
        self.world.phase = "offseason_decisions"
        self.world.pending_expansion_offseason = {
            "seed": 12,
            "market_week": 1,
            "player_offers": [],
            "player_offer_history": [],
            "free_agent_context": {
                "free_agent": {
                    "series_id": "arca",
                    "team_name": "Independent",
                    "team_quality": 55,
                    "final_position": 18,
                }
            },
        }
        success, _, team = create_expansion_team(
            self.world, "arca", "Player Racing", "Competitive", "7"
        )
        self.assertTrue(success)
        interest = free_agent_interest(self.world, team.id, "free_agent", 2)
        self.assertGreaterEqual(interest["likelihood"], 5)
        self.assertLessEqual(interest["likelihood"], 95)

        success, _ = make_free_agent_offer(self.world, team.id, "free_agent", 2)
        self.assertTrue(success)
        self.world.pending_expansion_offseason["player_offers"][0]["likelihood"] = 100
        results = advance_free_agency_week(self.world)
        self.assertEqual(results[0]["status"], "Accepted")
        self.assertEqual(self.world.pending_expansion_offseason["market_week"], 2)
        self.assertEqual(self.state.drivers["free_agent"].team_id, team.id)

    def test_managed_team_gets_player_first_market_every_year(self):
        success, _, team = create_expansion_team(
            self.world, "arca", "Player Racing", "Competitive", "7"
        )
        self.assertTrue(success)
        driver = self.state.drivers["free_agent"]
        success, _ = sign_free_agent(self.world, team.id, driver.id, 1)
        self.assertTrue(success)
        ai_team = Team(
            id="ai_team",
            name="AI Racing",
            organization="AI Racing",
            car_number="9",
            equipment=75,
            reliability=75,
            seat_count=1,
            series_id="arca",
        )
        self.state.add_team(ai_team)
        self.state.add_entry(CarEntry(
            id="ai_entry",
            series_id="arca",
            team_id=ai_team.id,
            car_number="9",
        ))

        self.world.phase = "season_complete"
        self.state.phase = "season_complete"
        prepare_manager_offseason(self.world, seed=23)

        self.assertEqual(self.world.phase, "offseason_decisions")
        self.assertEqual(self.world.pending_expansion_offseason["market_week"], 1)
        self.assertIsNone(driver.team_id)
        self.assertEqual(len(ai_team.drivers), 0)
        self.assertIn(
            driver.id,
            {row[2].id for row in eligible_free_agents(self.world, "arca")},
        )

    def test_negotiated_pay_has_small_effect_and_charges_submitted_amount(self):
        success, _, team = create_expansion_team(
            self.world, "arca", "Player Racing", "Competitive", "7"
        )
        self.assertTrue(success)
        self.world.phase = "offseason_decisions"
        self.world.pending_expansion_offseason = {
            "seed": 12, "market_week": 1, "free_agent_context": {"free_agent": {}},
        }
        base = driver_signing_cost(self.state.drivers["free_agent"], "arca", 2)
        normal = free_agent_interest(self.world, team.id, "free_agent", 2)["likelihood"]
        low = free_agent_interest(self.world, team.id, "free_agent", 2, int(base * .75))["likelihood"]
        high = free_agent_interest(self.world, team.id, "free_agent", 2, int(base * 1.25))["likelihood"]
        self.assertTrue(normal - 5 <= low < normal < high <= normal + 5)
        for invalid in (-1, base * 2, float("nan"), True):
            success, _ = make_free_agent_offer(self.world, team.id, "free_agent", 2, invalid)
            self.assertFalse(success)
        amount = int(base * 1.15)
        budget = team.current_budget
        success, _ = make_free_agent_offer(self.world, team.id, "free_agent", 2, amount)
        self.assertTrue(success)
        self.assertEqual(team.current_budget, budget)
        from persistence.save_load import _world_from_dict, _world_to_dict
        restored = _world_from_dict(_world_to_dict(self.world))
        self.assertEqual(restored.pending_expansion_offseason["player_offers"][0]["cost"], amount)
        self.world.pending_expansion_offseason["player_offers"][0]["likelihood"] = 100
        results = advance_free_agency_week(self.world)
        self.assertEqual(results[0]["status"], "Accepted")
        self.assertEqual(team.current_budget, budget - amount)
        self.assertEqual(self.state.drivers["free_agent"].contract_years, 2)

    def test_signed_market_driver_remains_visible_with_hidden_potential(self):
        from market_presenter import market_rows, rating_grade
        success, _, team = create_expansion_team(
            self.world, "arca", "Player Racing", "Competitive", "7"
        )
        self.assertTrue(success)
        self.world.last_world_offseason_summary = {"free_agent_context": {"free_agent": {}}}
        before = market_rows(self.world, team.id)[0]
        self.assertFalse(before["signed"])
        self.assertEqual(before["potential"], "?")
        self.assertTrue(all(isinstance(g, str) for g in before["grades"].values()))
        self.assertEqual(rating_grade(100), "A+")
        self.assertEqual(rating_grade(0), "F")
        success, _ = sign_free_agent(self.world, team.id, "free_agent", 1)
        self.assertTrue(success)
        after = market_rows(self.world, team.id)[0]
        self.assertTrue(after["signed"])
        self.assertIn("Player Racing", after["status"])
        self.assertEqual(after["chance"], 0)


if __name__ == "__main__":
    unittest.main()
