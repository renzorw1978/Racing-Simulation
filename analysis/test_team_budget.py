import unittest
import random
from unittest.mock import Mock
from pathlib import Path

from data.loaders import load_league, load_sponsors_from_csv
from engine.finances import (
    award_final_standings_prize_money,
    race_operating_cost,
    standings_prize,
)
from engine.sponsors import apply_budget_effects, apply_field_budget_effects, rebuild_driver_schedule_from_deals, run_sponsor_offseason
from engine.team_management import upgrade_cost
from models.driver import Driver
from models.season_state import SeasonState
from models.team import Team
from models.sponsor_deal import SponsorDeal
from models.track import Track


ROOT = Path(__file__).resolve().parents[1]


class TeamBudgetTests(unittest.TestCase):
    def make_driver(self, driver_id="d1", team_id="t1"):
        return Driver(
            id=driver_id,
            first_name="Test",
            last_name="Driver",
            ratings={"intermediate": 70},
            consistency=70,
            aggression=70,
            clutch=70,
            age=25,
            potential=75,
            peak_age_start=28,
            peak_age_end=34,
            dev_rate=2,
            team_id=team_id,
        )

    def test_csv_false_is_a_real_boolean(self):
        sponsors = load_sponsors_from_csv(ROOT / "data/sponsors/sponsor_data.csv")
        self.assertIs(sponsors["s1"].exclusive_affinity, False)

    def test_new_cup_league_has_valid_charters_and_full_sponsors(self):
        state = load_league(
            ROOT / "data/tracks.json",
            ROOT / "data/schedules/cup_schedule.json",
            ROOT / "data/rosters/cup_drivers_data.csv",
            ROOT / "data/sponsors/sponsor_data.csv",
            ROOT / "data/charters/charters.csv",
            series_id="cup",
            series_name="Cup Series",
            series_rank=1,
        )
        self.assertTrue(all(c.owner_team_id in state.teams for c in state.charters.values()))
        race_rounds = {rnd for rnd, track in enumerate(state.schedule, 1) if track is not None}
        self.assertTrue(all(set(d.race_sponsors) == race_rounds for d in state.active_drivers()))

    def test_existing_deals_drop_off_weeks_and_duplicate_rounds(self):
        state = SeasonState(year=2026)
        track = Track("t", "Track", "short", 0.2, 1.0)
        state.schedule = [track, None, track, None]
        team = Team("t1", "Team", "Team", "1", 80, 80)
        driver = self.make_driver()
        team.sponsor_deals = [SponsorDeal(
            "s1", team.id, driver.id, 5, [1, 2, 2, 4, 5],
            money_per_race=100_000, start_year=2026, end_year=2028,
        )]
        open_rounds = rebuild_driver_schedule_from_deals(state, team, driver)
        self.assertEqual(open_rounds, [3])
        self.assertEqual(driver.race_sponsors, {1: "s1"})
        self.assertEqual(team.sponsor_deals[0].rounds, [1])
        self.assertEqual(team.sponsor_deals[0].races, 1)
        from engine.finances import sponsor_income_for_season
        self.assertEqual(sponsor_income_for_season(team, 2027), 100_000)

    def test_prepaid_running_costs_do_not_qualify_for_growth_bonus(self):
        team = Team("t1", "Team", "Team", "1", 80, 80, current_budget=70_000_000)
        apply_budget_effects(team, Mock(gauss=Mock(return_value=0)), operating_reserve=50_000_000)
        self.assertEqual((team.equipment, team.reliability), (80, 80))
        self.assertEqual(team.current_budget, 70_000_000)  # Reserve is not charged twice.

    def test_development_funding_is_per_car(self):
        team = Team("t1", "Team", "Team", "1", 80, 80,
                    current_budget=70_000_000, seat_count=4)
        apply_budget_effects(team, Mock(gauss=Mock(return_value=0)))
        self.assertEqual((team.equipment, team.reliability), (80, 80))

    def test_weak_equipment_does_not_eliminate_running_overhead(self):
        weak = Team("t1", "Weak", "Weak", "1", 40, 40)
        elite = Team("t2", "Elite", "Elite", "2", 99, 99)
        self.assertGreater(race_operating_cost(weak), 300_000)
        self.assertLess(race_operating_cost(weak), race_operating_cost(elite))

    def test_costs_and_prizes_scale_by_series(self):
        cup = Team("t1", "Team", "Team", "1", 80, 80, series_id="cup")
        truck = Team("t2", "Team", "Team", "2", 80, 80, series_id="trucks")
        self.assertGreater(race_operating_cost(cup), race_operating_cost(truck))
        self.assertGreater(standings_prize(1, "cup"), standings_prize(1, "trucks"))
        self.assertGreater(upgrade_cost(cup, "equipment"), upgrade_cost(truck, "equipment"))

    def test_budget_effects_are_gradual_and_bounded(self):
        rich = Team("t1", "Rich", "Rich", "1", 80, 80, current_budget=70_000_000)
        changes = apply_budget_effects(rich, Mock(gauss=Mock(return_value=0)))
        self.assertEqual((rich.equipment, rich.reliability), (82, 81))
        self.assertEqual(changes["equipment_change"], 2)

        poor = Team("t2", "Poor", "Poor", "2", 80, 80, current_budget=5_000_000)
        apply_budget_effects(poor, Mock(gauss=Mock(return_value=0)))
        self.assertEqual((poor.equipment, poor.reliability), (79, 79))

    def test_rich_teams_can_improve_and_regress(self):
        outcomes = []
        for seed in range(200):
            team = Team("t1", "Rich", "Rich", "1", 90, 90, current_budget=70_000_000)
            changes = apply_budget_effects(team, random.Random(seed))
            outcomes.append(changes)
        for area in ("equipment_change", "reliability_change"):
            self.assertTrue(any(row[area] < 0 for row in outcomes))
            self.assertTrue(any(row[area] > 0 for row in outcomes))

    def test_field_mean_can_drift_without_runaway_inflation(self):
        for seed in range(30):
            teams = [Team(str(i), "Team", "Team", str(i), rating, rating,
                          current_budget=70_000_000)
                     for i, rating in enumerate((40, 60, 75, 85, 95, 99))]
            initial_total = sum(t.equipment for t in teams)
            rng = random.Random(seed)
            reference = {}
            totals = []
            for _ in range(30):
                before = {t.id: (t.equipment, t.reliability) for t in teams}
                changes = apply_field_budget_effects(teams, rng, {}, reference)
                totals.append(sum(t.equipment for t in teams))
                for index, area in enumerate(("equipment", "reliability")):
                    self.assertLess(abs(sum(getattr(t, area) for t in teams) - initial_total) / len(teams), 5)
                    for team in teams:
                        rating = getattr(team, area)
                        self.assertTrue(40 <= rating <= 99)
                        self.assertLessEqual(abs(rating - before[team.id][index]), 4)
                        self.assertEqual(changes[team.id][f"{area}_change"], rating - before[team.id][index])

            self.assertGreater(len(set(totals)), 1)

    def test_field_changes_are_seeded_independent_of_team_order(self):
        from copy import deepcopy
        teams = [Team(str(i), "Team", "Team", str(i), 80, 85,
                      current_budget=70_000_000) for i in range(12)]
        repeat = deepcopy(teams)
        result = apply_field_budget_effects(teams, random.Random(12), {})
        self.assertEqual(result, apply_field_budget_effects(reversed(repeat), random.Random(12), {}))
        self.assertTrue(any(row["equipment_change"] > 0 for row in result.values()))
        self.assertTrue(any(row["equipment_change"] < 0 for row in result.values()))

    def test_mean_correction_is_gradual_in_both_directions(self):
        for rating, expected in ((90, 88), (70, 72)):
            teams = [Team(str(i), "Team", "Team", str(i), rating, rating,
                          current_budget=20_000_000) for i in range(10)]
            reference = {"equipment": 80.0, "reliability": 80.0}
            apply_field_budget_effects(
                teams, Mock(gauss=Mock(return_value=0), random=Mock(return_value=0.5)), {}, reference,
            )
            self.assertEqual(sum(t.equipment for t in teams) / len(teams), expected)
            self.assertEqual(sum(t.reliability for t in teams) / len(teams), expected)

    def test_development_reference_survives_save_reload_and_supports_old_saves(self):
        from persistence.save_load import _state_from_dict, _state_to_dict
        state = SeasonState(year=2026)
        state.add_team(Team("t1", "Team", "Team", "1", 80, 82))
        run_sponsor_offseason(state, seed=1)
        reference = dict(state.team_development_reference)
        self.assertEqual(reference, {"equipment": 80, "reliability": 82})
        state.teams["t1"].equipment = 85
        saved = _state_to_dict(state)
        restored = _state_from_dict(saved)
        self.assertEqual(restored.team_development_reference, reference)
        first = run_sponsor_offseason(state, seed=2)
        self.assertEqual(first, run_sponsor_offseason(restored, seed=2))
        self.assertEqual(restored.team_development_reference, reference)

        saved.pop("team_development_reference")
        legacy = _state_from_dict(saved)
        self.assertEqual(legacy.team_development_reference, {})
        old_mean = legacy.teams["t1"].equipment
        run_sponsor_offseason(legacy, seed=3)
        self.assertEqual(legacy.team_development_reference["equipment"], old_mean)

    def test_empty_single_team_and_saturated_fields(self):
        self.assertEqual(apply_field_budget_effects([], random.Random(1), {}), {})
        for ratings in ((80,), (40, 40), (99, 99)):
            teams = [Team(str(i), "Team", "Team", str(i), rating, rating)
                     for i, rating in enumerate(ratings)]
            apply_field_budget_effects(teams, random.Random(1), {})
            for team, rating in zip(teams, ratings):
                for area in ("equipment", "reliability"):
                    self.assertTrue(40 <= getattr(team, area) <= 99)
                    self.assertLessEqual(abs(getattr(team, area) - rating), 4)

    def test_equal_development_preserves_elite_teams_and_spread(self):
        ratings = [40, 60, 80, 95, 99]
        teams = [Team(str(i), "Team", "Team", str(i), rating, rating,
                      current_budget=20_000_000) for i, rating in enumerate(ratings)]
        apply_field_budget_effects(teams, Mock(gauss=Mock(return_value=0), random=Mock(return_value=0.5)), {})
        self.assertEqual([t.equipment for t in teams], ratings)
        self.assertEqual([t.reliability for t in teams], ratings)

    def test_development_is_seeded_and_funding_still_helps(self):
        rich = Team("t1", "Rich", "Rich", "1", 80, 80, current_budget=70_000_000)
        repeat = Team("t2", "Repeat", "Repeat", "2", 80, 80, current_budget=70_000_000)
        poor = Team("t3", "Poor", "Poor", "3", 80, 80, current_budget=-1)
        first = apply_budget_effects(rich, random.Random(42))
        self.assertEqual(first, apply_budget_effects(repeat, random.Random(42)))
        apply_budget_effects(poor, random.Random(42))
        self.assertGreater(rich.equipment, poor.equipment)
        self.assertGreater(rich.reliability, poor.reliability)

    def test_offseason_reports_seeded_changes_for_player_teams_too(self):
        rows = []
        for _ in range(2):
            state = SeasonState(year=2026)
            state.schedule = [Track("t", "Track", "short", 0.2, 1.0), None]
            team = Team("t1", "Team", "Team", "1", 99, 99, current_budget=70_000_000)
            state.add_team(team)
            expected_reserve = race_operating_cost(team)
            summary = run_sponsor_offseason(state, seed=42, excluded_autofill_team_ids={team.id})
            row = summary["budgets"][0]
            self.assertEqual(row["operating_reserve"], expected_reserve)
            self.assertEqual(row["development_cash_per_car"], 70_000_000 - expected_reserve)
            self.assertEqual(row["equipment_change"], team.equipment - 99)
            self.assertEqual(row["reliability_change"], team.reliability - 99)
            self.assertTrue(95 <= team.equipment <= 99)
            self.assertTrue(95 <= team.reliability <= 99)
            self.assertEqual(state.team_development_reference, {"equipment": 99, "reliability": 99})
            rows.append(row)
        self.assertEqual(rows[0], rows[1])

    def test_rating_floor_and_series_scaling(self):
        poor = Team("t1", "Poor", "Poor", "1", 40, 40, current_budget=-1)
        changes = apply_budget_effects(poor, Mock(gauss=Mock(return_value=-10)))
        self.assertEqual((poor.equipment, poor.reliability), (40, 40))
        self.assertEqual(changes, {"equipment_change": 0, "reliability_change": 0})
        from engine.finances import series_budget_multiplier
        for series in ("cup", "oreilly", "trucks", "arca"):
            team = Team("t1", "Team", "Team", "1", 80, 80, series_id=series,
                        current_budget=int(70_000_000 * series_budget_multiplier(series)))
            apply_budget_effects(team, random.Random(42))
            self.assertEqual((team.equipment, team.reliability), (82, 81))

    def test_standings_money_is_only_paid_once(self):
        state = SeasonState(year=2026)
        team = Team("t1", "Team", "Team", "1", 80, 80)
        driver = self.make_driver()
        driver.final_standings_pos = 1
        state.add_team(team)
        state.add_driver(driver)
        opening = team.current_budget

        first = award_final_standings_prize_money(state)
        second = award_final_standings_prize_money(state)
        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])
        self.assertEqual(team.current_budget, opening + standings_prize(1, "cup"))


if __name__ == "__main__":
    unittest.main()
