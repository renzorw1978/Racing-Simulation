"""Navigation and game-action integration checks; never write player saves."""
import copy
from pathlib import Path
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from streamlit.testing.v1 import AppTest
from engine.world_factory import build_new_world


class InterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = build_new_world(championship_format="chase")
        cls.world.game_mode = "manager"
        cls.world.player_team_id = next(iter(cls.world.series_states["cup"].teams))

    def setUp(self):
        self.save = patch("persistence.save_load.save_game").start()
        # Streamlit 1.54 AppTest mocks the v2 registry and cannot mount JS components.
        # Test page routing with the component's trigger contract instead.
        patch("ui_tabs._page_tabs", return_value=SimpleNamespace(selected=None)).start()
        patch("ui_market._market_board", return_value=SimpleNamespace(selected=None)).start()
        self.addCleanup(patch.stopall)
        self.app = AppTest.from_file("app.py", default_timeout=60)
        self.app.session_state.world = copy.deepcopy(self.world)
        self.app.session_state.slot = "ui_test_no_disk_write"
        self.app.run()
        self.assert_clean()

    def assert_clean(self):
        self.assertEqual([e.message for e in self.app.exception], [])

    def click(self, label):
        next(b for b in self.app.button if b.label == label).click().run()
        self.assert_clean()

    def select_tab(self, label):
        # AppTest has no component frontend; deliver the same trigger as a tab click.
        with patch("ui_tabs._page_tabs", return_value=SimpleNamespace(selected=label)):
            self.app.run()
        self.assert_clean()

    def test_profiles_back_and_strategy(self):
        self.app.selectbox(key="manager_strategy").set_value("aggressive").run()
        self.app.button(key="home_d_0").click().run()
        self.assert_clean()
        did = self.app.session_state.route["entity"]
        self.assertIn(did, self.app.session_state.world.series_states["cup"].drivers)
        self.app.button(key="driver_team_link").click().run()
        self.assert_clean()
        self.assertEqual(self.app.session_state.route["page"], "Team Profile")
        self.click("← Back")
        self.assertEqual(self.app.session_state.route["entity"], did)
        self.click("← Back")
        self.assertEqual(self.app.session_state.route["page"], "Home")
        self.assertEqual(self.app.selectbox(key="manager_strategy").value, "aggressive")

    def test_elimination_playoffs_standings_and_bonus_tab(self):
        from engine.test_playoffs import PlayoffTests
        state = PlayoffTests().start()
        self.app.session_state.world.series_states["cup"] = state
        self.app.session_state.route = {"page": "Home", "series": "cup"}
        self.app.run()
        self.assert_clean()
        self.assertTrue(any("Round of 16" in h.value for h in self.app.subheader))
        self.click("Competition")
        self.assertIn("Playoff bonus points", [tab.label for tab in self.app.tabs])
        table = next(df.value for df in self.app.dataframe if "Playoff bonus points" in df.value.columns)
        self.assertEqual(int(table.iloc[0]["Playoff bonus points"]), 29)
        self.assertEqual(int(table.iloc[0]["Regular-season bonus"]), 15)

    def test_new_game_offers_elimination_playoffs(self):
        self.app.session_state.world = None
        self.app.run()
        self.assert_clean()
        choice = next(r for r in self.app.radio if r.label == "Championship format")
        self.assertIn("Elimination Playoffs", choice.options)
        choice.set_value("Elimination Playoffs").run()
        self.assert_clean()

    def test_single_season_setup_and_finish(self):
        from persistence.save_load import _world_to_dict, _world_from_dict
        from engine.world_offseason import run_world_offseason

        self.app.session_state.world = None
        self.app.run()
        next(r for r in self.app.radio if r.label == "Mode").set_value("Single Season").run()
        self.app.selectbox(key="single_season_series").set_value("arca").run()
        self.assertEqual(self.app.radio(key="single_roster_source_arca").value,
                         "Default series roster")
        self.app.radio(key="single_roster_source_arca").set_value("Custom roster").run()
        self.assert_clean()
        real_glob = Path.glob

        def with_custom_roster(path, pattern, *args, **kwargs):
            files = list(real_glob(path, pattern, *args, **kwargs))
            if path == Path("data/rosters") and pattern == "*.csv":
                files.append(path / "my_custom_roster.csv")
            return iter(files)

        with patch.object(Path, "glob", with_custom_roster):
            self.app.run()
            options = self.app.selectbox(key="single_custom_roster_arca").options
            self.assertIn("my_custom_roster.csv", options)
            from engine.world_factory import SERIES_CONFIG
            for config in SERIES_CONFIG.values():
                self.assertNotIn(Path(config["roster_csv"]).name, options)
        self.app.radio(key="single_roster_source_arca").set_value("Default series roster").run()
        self.app.checkbox(key="single_custom_points").check().run()
        from data.loaders import load_roster_from_csv
        roster = load_roster_from_csv(SERIES_CONFIG["arca"]["roster_csv"])[0]
        field_size = min(43, sum(d.team_id is not None for d in roster.values()))
        self.assertEqual(len(self.app.number_input), field_size + 10)
        for position in (11, 12, 13):
            self.app.button(key="single_add_stage_position").click().run()
            self.assert_clean()
            self.assertEqual(len(self.app.number_input), field_size + position)
            self.assertEqual(self.app.number_input(key=f"single_points_stage_Chase_{position}").value, 0)
        self.app.number_input(key="single_points_stage_Chase_11").set_value(2).run()
        self.assertEqual(self.app.number_input(key="single_points_stage_Chase_10").value, 1)
        self.app.number_input(key="single_points_finish_Chase_1").set_value(0).run()
        for position in range(field_size + 1, 44):
            self.app.button(key="single_add_finish_position").click().run()
            self.assert_clean()
            self.assertEqual(len(self.app.number_input), position + 13)
        self.assertTrue(self.app.button(key="single_add_finish_position").disabled)
        self.assertEqual(self.app.number_input(key="single_points_finish_Chase_1").value, 0)
        self.app.number_input(key="single_points_finish_Chase_43").set_value(7).run()
        self.app.checkbox(key="single_stage_racing").uncheck().run()
        self.assertEqual(len(self.app.number_input), 43)
        self.app.checkbox(key="single_custom_race_settings").check().run()
        self.assert_clean()
        self.assertEqual(self.app.number_input(key="single_race_arca_winner_pool").value, 2)
        self.app.number_input(key="single_race_arca_winner_pool").set_value(9).run()
        self.app.number_input(key="single_race_arca_minor_penaltyminimum").set_value(99.0).run()
        self.assertTrue(next(b for b in self.app.button if b.label == "Create Single Season").disabled)
        self.app.button(key="single_reset_race_settings").click().run()
        self.assert_clean()
        self.assertEqual(self.app.number_input(key="single_race_arca_winner_pool").value, 2)
        self.app.number_input(key="single_race_arca_winner_pool").set_value(9).run()
        self.assertTrue(next(r for r in self.app.radio if r.label == "Championship format").disabled)
        next(t for t in self.app.text_input if t.label == "Save slot").set_value("single_season_test_no_disk").run()
        self.click("Create Single Season")
        world = self.app.session_state.world
        self.assertEqual(list(world.series_states), ["arca"])
        self.assertEqual(world.game_mode, "single_season")
        self.assertEqual(world.series_states["arca"].race_profile["winner_pool"], 9)
        self.assertFalse(world.series_states["arca"].stage_racing)
        self.assertEqual(world.series_states["arca"].finish_points[0], 0)
        self.assertEqual(world.series_states["arca"].finish_points[42], 7)
        self.assertEqual(world.series_states["arca"].championship_format, "full_season")
        restored = _world_from_dict(_world_to_dict(world))
        self.assertEqual(restored.game_mode, "single_season")
        with self.assertRaises(ValueError):
            run_world_offseason(restored)
        # Start a fresh AppTest after the setup rerun removes its input widgets.
        self.app = AppTest.from_file("app.py", default_timeout=60)
        self.app.session_state.world = world
        self.app.session_state.slot = "single_season_test_no_disk"
        self.app.run()
        while world.phase == "season":
            next(b for b in self.app.button if b.label.startswith("Simulate next week")).click().run()
            self.assert_clean()
        self.assertEqual(len(world.past_world_seasons), 1)
        self.app.session_state.route = {"page": "Season Complete", "series": "arca"}
        self.app.run()
        self.assert_clean()
        self.assertFalse(any(b.label == "Run Offseason" for b in self.app.button))
        self.assertTrue(any("Single season complete" in i.value for i in self.app.info))
        self.app.session_state.route = {"page": "Team Profile", "series": "arca"}
        self.app.run()
        self.assert_clean()
        self.assertNotIn("Budget", [m.label for m in self.app.metric])
        self.app.session_state.route = {"page": "Competition", "series": "arca"}
        self.app.run()
        self.select_tab("Race Results")
        self.assertFalse(any(e.label == "Sponsor details" for e in self.app.expander))
        self.app.session_state.route = {"page": "Season Complete", "series": "arca"}
        self.app.run()
        self.click("Run same season again")
        replay = self.app.session_state.world
        self.assertEqual(replay.phase, "season")
        self.assertEqual(replay.series_states["arca"].race_index, 0)
        self.assertEqual(replay.series_states["arca"].finish_points[42], 7)
        self.assertEqual(replay.series_states["arca"].race_profile["winner_pool"], 9)
        self.assertEqual(self.app.session_state.route["page"], "Home")
        self.app.session_state.world = world
        self.app.session_state.route = {"page": "Season Complete", "series": "arca"}
        self.app.run()
        self.click("Start fresh")
        self.assertIsNone(self.app.session_state.world)
        self.assertEqual(self.app.radio(key="new_game_mode").value, "Single Season")
        self.assertFalse(self.app.checkbox(key="single_custom_points").value)

    def test_playoff_round_cutoffs_winners_and_eliminated_drivers(self):
        from engine.test_playoffs import PlayoffTests
        helper = PlayoffTests()
        state = helper.start()
        helper.race(state, "d15")
        state.drivers["d15"].points = 1
        self.app.session_state.world.series_states["cup"] = state
        self.app.session_state.route = {"page": "Home", "series": "cup"}
        for round_index, cutoff in enumerate((12, 8, 4, None)):
            self.app.run()
            self.assert_clean()
            links = [b for b in self.app.button if b.key and b.key.startswith("playoff_home_active_")]
            self.assertEqual(len(links), (16, 12, 8, 4)[round_index])
            if round_index == 0:
                self.assertEqual(links[0].key, "playoff_home_active_d15")
            dotted = [m for m in self.app.markdown if 'aria-label="Advancement cutoff"' in m.value]
            self.assertEqual(len(dotted), int(cutoff is not None))
            if cutoff is not None:
                self.assertTrue(any(c.value == f"Below top {cutoff} cutoff" for c in self.app.caption))
            eliminated = [b for b in self.app.button if b.key and b.key.startswith("playoff_home_eliminated_")]
            self.assertEqual(len(eliminated), 16 - len(links))
            solid = [m for m in self.app.markdown if 'aria-label="Eliminated drivers"' in m.value]
            self.assertEqual(len(solid), int(bool(eliminated)))
            if cutoff is not None:
                while state.playoff_data["round"] == round_index:
                    helper.race(state)

    def test_chase_home_shows_only_full_qualified_field(self):
        state = self.app.session_state.world.series_states["cup"]
        entrants = [d.id for d in state.drivers.values() if d.team_id in state.teams]
        state.chase_active = True
        state.chase_driver_ids = entrants[-16:]
        self.app.run()
        self.assert_clean()
        links = [b for b in self.app.button if b.key and b.key.startswith("leader_")]
        self.assertEqual({b.key for b in links}, {f"leader_{did}" for did in state.chase_driver_ids})
        self.assertTrue(any(c.value == "Positions 1–8" for c in self.app.caption))
        self.assertTrue(any(c.value == "Positions 9–16" for c in self.app.caption))
        self.assertFalse(any("cutoff" in h.value.lower() or "Top 8" in h.value for h in self.app.subheader))
        links[-1].click().run()
        self.assert_clean()
        self.assertIn(self.app.session_state.route["entity"], state.chase_driver_ids)

    def test_race_and_results_navigation(self):
        before = {sid: s.race_index for sid, s in self.app.session_state.world.series_states.items()}
        self.click("Simulate next week →")
        self.assertTrue(self.save.called)
        for sid, state in self.app.session_state.world.series_states.items():
            self.assertEqual(state.race_index, before[sid]+1)
        self.click("Competition")
        self.select_tab("Race Results")
        self.assert_clean()
        next(b for b in self.app.button if b.key and b.key.startswith("race_1_d_")).click().run()
        self.assert_clean()
        self.click("← Back")
        self.assertEqual(self.app.session_state.route["view"], "Race Results")
        self.assertEqual(self.app.session_state.results_round_by_series["cup"], 1)

    def test_all_sections_and_series(self):
        for page in ("My Team", "Competition", "News", "History", "Career & saves", "Home"):
            self.click(page)
        self.app.selectbox(key="browse_series").set_value("arca").run()
        self.assert_clean()
        self.assertEqual(self.app.session_state.route["series"], "arca")
        self.assertFalse(any("Chase cutoff" in h.value for h in self.app.subheader))
        self.click("Competition")
        for view in ("Season Results", "Driver Profile", "Team Profile", "Standings"):
            self.select_tab(view)
            self.assert_clean()

    def test_detailed_standings_sort_and_profile_return(self):
        state = self.app.session_state.world.series_states["cup"]
        drivers = [d for d in state.drivers.values() if d.team_id in state.teams]
        drivers[-1].wins = 9
        drivers[-1].top5 = 12
        self.click("Competition")
        for column in ("Wins", "Top 5", "Top 10", "Avg finish", "DNFs", "Postseason"):
            self.assertIsNotNone(self.app.button(key=f"standings_sort_{column}"))
        self.assertFalse(any(e.label == "Detailed statistics" for e in self.app.expander))
        self.assertFalse(any(r.key == "page_view" for r in self.app.radio))
        self.app.button(key="standings_sort_Wins").click().run()
        self.assert_clean()
        self.assertIn(drivers[-1].last_name, self.app.button(key="standings_d_0").label)
        self.app.button(key="standings_d_0").click().run()
        self.assertEqual(self.app.session_state.route["entity"], drivers[-1].id)
        self.click("← Back")
        self.assertEqual(self.app.session_state.route["standings_sort"], ("Wins", True))
        self.app.button(key="standings_sort_Wins").click().run()
        self.assertEqual(self.app.session_state.route["standings_sort"], ("Wins", False))
        self.assertNotIn(drivers[-1].last_name, self.app.button(key="standings_d_0").label)

    def test_home_phases_and_empty_career(self):
        for phase, action in (("season_complete", "Review season →"),
                              ("offseason_decisions", "Open Owner's Office →"),
                              ("offseason_complete", "Review offseason →")):
            self.app.session_state.world.phase = phase
            self.app.session_state.route = {"page": "Home", "series": "cup"}
            self.app.run()
            self.assert_clean()
            self.click(action)
        fresh = AppTest.from_file("app.py", default_timeout=60).run()
        self.assertEqual([e.message for e in fresh.exception], [])
        self.assertTrue(any(b.label == "Load Save" for b in fresh.button))

    def test_market_offer_adjustment_selection_and_signed_lock(self):
        from engine.manager_offseason import prepare_manager_offseason, advance_free_agency_week
        world = self.app.session_state.world
        team_id = world.player_team_id
        for driver in world.find_team(team_id)[2].drivers:
            driver.contract_years = 1
        prepare_manager_offseason(world, seed=23)
        world.find_team(team_id)[2].current_budget = 100_000_000
        self.app.run()
        self.click("Open Owner's Office →")
        did = self.app.session_state[f"manager_free_agent_{team_id}"]
        self.app.slider(key=f"market_pay_{team_id}_{did}").set_value(115).run()
        self.assert_clean()
        self.app.button(key=f"offer_driver_{team_id}").click().run()
        self.assert_clean()
        offer = world.pending_expansion_offseason["player_offers"][0]
        self.assertEqual(offer["driver_id"], did)
        self.assertTrue(self.app.button(key=f"offer_driver_{team_id}").disabled)
        offer["likelihood"] = 100
        advance_free_agency_week(world)
        self.app.run()
        self.assert_clean()
        self.assertTrue(self.app.button(key=f"locked_offer_{team_id}").disabled)
        self.assertTrue(any("Signed ·" in i.value for i in self.app.info))
        other = next(d.id for s in world.series_states.values() for d in s.free_agents())
        with patch("ui_market._market_board", return_value=SimpleNamespace(selected=other)):
            self.app.run()
        self.assert_clean()
        self.assertEqual(self.app.session_state[f"manager_free_agent_{team_id}"], other)


if __name__ == "__main__":
    unittest.main()
