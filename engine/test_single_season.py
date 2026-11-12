import unittest
import json
from unittest.mock import patch

from data.loaders import load_roster_from_csv
from engine.world_factory import SERIES_CONFIG, build_new_world, restart_single_season
from engine.race_sim import RaceResult, simulate_race, race_profile, SERIES_SIM_PROFILE
from engine.season import apply_race_result
from engine.world_season_transition import build_world_season_summary
from persistence.save_load import _world_to_dict, _world_from_dict


class SingleSeasonTests(unittest.TestCase):
    def test_series_and_formats_finish_and_roundtrip(self):
        for sid in SERIES_CONFIG:
            for fmt in ("full_season", "chase", "playoffs"):
                with self.subTest(series=sid, format=fmt):
                    world = build_new_world("single_season", series_id=sid, championship_format=fmt)
                    state = world.series_states[sid]
                    self.assertFalse(state.economy_enabled)
                    self.assertFalse(state.sponsors)
                    while state.race_index < len(state.schedule):
                        track = state.current_track()
                        if track is None:
                            state.race_index += 1
                        else:
                            apply_race_result(state, simulate_race(state, track))
                    summary = build_world_season_summary(world)
                    self.assertTrue(summary["series"][sid]["champion_name"])
                    restored = _world_from_dict(_world_to_dict(world))
                    self.assertEqual(restored.game_mode, "single_season")
                    self.assertEqual(list(restored.series_states), [sid])
                    self.assertTrue(restored.all_series_complete())
                    self.assertFalse(restored.series_states[sid].economy_enabled)
                    self.assertTrue(all(t.current_budget == 0 and t.season_operating_costs == 0
                                        and not t.sponsor_deals for t in state.teams.values()))
                    self.assertTrue(all(not d.race_sponsors for d in state.drivers.values()))
                    self.assertTrue(all(not r["driver_sponsors"] for r in state.race_history))

    def test_sponsor_data_not_required_and_legacy_saves_migrate(self):
        with patch("data.loaders.load_sponsors_from_csv", side_effect=AssertionError("Sponsor data accessed")), \
             patch("data.loaders.initialize_sponsors_for_new_league", side_effect=AssertionError("Sponsors assigned")):
            world = build_new_world("single_season", series_id="cup")
        payload = _world_to_dict(world)
        state_data = payload["series_states"]["cup"]
        state_data.pop("economy_enabled")
        restored = _world_from_dict(payload).series_states["cup"]
        self.assertFalse(restored.economy_enabled)
        career = build_new_world()
        self.assertTrue(career.series_states["cup"].economy_enabled)
        self.assertTrue(career.series_states["cup"].sponsors)

    def test_roster_and_schedule_overrides(self):
        config = SERIES_CONFIG["arca"]
        world = build_new_world("single_season", series_id="trucks",
                                roster_csv=config["roster_csv"], schedule_json=config["schedule_json"])
        state = world.series_states["trucks"]
        self.assertEqual(set(state.drivers), set(load_roster_from_csv(config["roster_csv"])[0]))
        default = build_new_world("single_season", series_id="arca").series_states["arca"]
        self.assertEqual([t.id if t else None for t in state.schedule],
                         [t.id if t else None for t in default.schedule])

    def test_invalid_selection(self):
        with self.assertRaises(ValueError):
            build_new_world("single_season", series_id="unknown")

    def test_custom_scoring_and_stage_toggle(self):
        for fmt in ("full_season", "chase", "playoffs"):
            for stages in (False, True):
                with self.subTest(format=fmt, stages=stages):
                    world = build_new_world("single_season", series_id="cup", championship_format=fmt,
                                            stage_racing=stages, finish_points=[100, 0] + [3] * 41,
                                            stage_points=[7, 0] + [1] * 41)
                    state = world.series_states["cup"]
                    order = state.active_driver_ids()
                    track = state.current_track()
                    simulated = simulate_race(state, track, seed=15)
                    self.assertEqual(len(simulated.stage_orders), 3 if stages else 1)
                    apply_race_result(state, RaceResult(track.id, order, [], {}, [order, order, order]))
                    self.assertEqual(state.drivers[order[0]].points, 114 if stages else 100)
                    self.assertEqual(state.drivers[order[1]].points, 0)
                    self.assertEqual(state.drivers[order[-1]].points, 5 if stages else 3)
                    if fmt == "playoffs":
                        self.assertEqual(state.playoff_data.get("stage_bonus", {}).get(order[0], 0), 2 if stages else 0)
                    restored = _world_from_dict(_world_to_dict(world)).series_states["cup"]
                    self.assertEqual(restored.finish_points, state.finish_points)
                    self.assertEqual(restored.stage_points, state.stage_points)
                    self.assertEqual(restored.stage_racing, stages)

    def test_points_validation(self):
        for values in ([0] * 42, [-1] + [0] * 42, [0.5] + [0] * 42):
            with self.assertRaises(ValueError):
                build_new_world("single_season", series_id="cup", finish_points=values)

    def test_race_profile_defaults_overrides_and_persistence(self):
        for sid in SERIES_CONFIG:
            world = build_new_world("single_season", series_id=sid)
            state = world.series_states[sid]
            track = next(t for t in state.schedule if t is not None)
            original = simulate_race(state, track, seed=25)
            state.race_profile = race_profile(sid)
            self.assertEqual(simulate_race(state, track, seed=25), original)
            state.stage_racing = False
            state.race_profile.update(dnf_base=0, dnf_chaos=0, dnf_rel=0, dnf_cons=0, winner_pool=1)
            self.assertFalse(simulate_race(state, track, seed=25).dnfs)
            state.race_profile["dnf_base"] = 1
            self.assertEqual(set(simulate_race(state, track, seed=25).dnfs), set(state.active_driver_ids()))
            restored_world = _world_from_dict(json.loads(json.dumps(_world_to_dict(world))))
            restored = restored_world.series_states[sid]
            self.assertEqual(simulate_race(restored, track, seed=25), simulate_race(state, track, seed=25))
            restored_world.phase = "season_complete"
            replay = restart_single_season(restored_world)
            self.assertEqual(replay.series_states[sid].race_profile, restored.race_profile)
            self.assertEqual(race_profile(sid)["winner_pool"], SERIES_SIM_PROFILE[sid]["winner_pool"])

    def test_invalid_race_profiles(self):
        for profile in ({"winner_pool": 0}, {"winner_pool": 1.5}, {"pace_noise": -1},
                        {"dnf_base": 1.1}, {"pace_noise": float("nan")}, {"oops": 1},
                        {"minor_penalty": [5, 1]}, {"minor_penalty": [1]},
                        {"p_minor_base": 0.7, "p_major_base": 0.5}):
            with self.subTest(profile=profile), self.assertRaises(ValueError):
                build_new_world("single_season", series_id="cup", race_profile=profile)
        with self.assertRaises(ValueError):
            build_new_world(race_profile={"winner_pool": 2})

    def test_restart_preserves_setup_and_clears_results(self):
        for fmt in ("full_season", "chase", "playoffs"):
            world = build_new_world("single_season", series_id="cup", championship_format=fmt,
                                    stage_racing=False, finish_points=[9] * 43)
            state = world.series_states["cup"]
            apply_race_result(state, simulate_race(state, state.current_track(), seed=1))
            world.phase = state.phase = "season_complete"
            world.past_world_seasons = [build_world_season_summary(world)]
            state.chase_active = True
            state.playoff_data = {"finished": True}
            replay = restart_single_season(_world_from_dict(_world_to_dict(world)))
            reset = replay.series_states["cup"]
            self.assertEqual(replay.year, world.year)
            self.assertEqual(replay.phase, "season")
            self.assertEqual(reset.phase, "season")
            self.assertEqual(reset.race_index, 0)
            self.assertFalse(reset.race_history or reset.last_race_results or reset.playoff_data or reset.chase_active)
            self.assertFalse(replay.past_world_seasons)
            self.assertEqual(reset.schedule, state.schedule)
            self.assertEqual(set(reset.drivers), set(state.drivers))
            self.assertEqual(reset.finish_points, [9] * 43)
            self.assertEqual(reset.championship_format, fmt)
            self.assertFalse(reset.stage_racing)
            for driver in reset.drivers.values():
                self.assertEqual((driver.starts, driver.points, driver.wins, driver.dnf_count), (0, 0, 0, 0))
                self.assertFalse(driver.finish_history)
                self.assertIsNone(driver.final_standings_pos)
            self.assertTrue(state.race_history)
            self.assertTrue(world.past_world_seasons)
