"""Behavioral checks for deterministic progression and strategy consequences."""
from copy import deepcopy
import unittest

from engine.live_race import LiveRace
from engine.world_factory import build_new_world
from persistence.save_load import _world_to_dict


class LiveRaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = build_new_world()
        cls.state = cls.world.series_states['cup']
        cls.track = next(t for t in cls.state.schedule if t and t.id == 'charlotte')

    def race(self, laps=40, seed=42):
        return LiveRace(self.state, self.track, self.state.active_driver_ids()[0], laps, seed)

    def test_seed_and_update_batching_are_deterministic(self):
        a, b = self.race(), self.race()
        a.advance(120)
        for _ in range(240):
            b.advance(.5)
        self.assertEqual(a.snapshot(), b.snapshot())

    def test_pace_modes_have_resource_tradeoffs(self):
        push, save = self.race(), self.race()
        push.command('mode', {'mode': 'push'})
        save.command('mode', {'mode': 'fuel'})
        push.advance(60)
        save.advance(60)
        self.assertGreater(push.player.progress, save.player.progress)
        self.assertLess(push.player.fuel, save.player.fuel)
        self.assertLess(push.player.tires, save.player.tires)

    def test_live_randomness_never_injects_mistake_stop_delays(self):
        r=self.race()
        # This roll used to force a major mistake for every active driver.
        r.rng.random=lambda:0
        for tick in range(1,21):
            r.time=tick*6
            r.update_race_randomness(r.cars)
        self.assertTrue(all(c.delay==0 for c in r.cars))
        self.assertFalse(any(e['title'] in {'Driver mistake','Lost momentum'} for e in r.events))

    def test_pit_call_waits_for_line_and_applies_service_at_exit(self):
        track=next(t for t in self.state.schedule if t and t.id=='daytona')
        r=LiveRace(self.state,track,self.state.active_driver_ids()[0],40,42)
        c = r.player
        r.cars = [c]  # Isolate service timing from traffic at the timing line.
        c.progress, c.fuel, c.tires, c.handling = .999, 4, .2, .6
        r.command('pit', dict(tires='four', fuel=20, adjust='loosen'))
        self.assertEqual(c.stops, 0)
        r.advance(.25)
        self.assertEqual(c.stops, 1)
        self.assertGreater(c.pit_remaining, 20)
        self.assertLess(c.tires, .21)
        start = c.progress
        r.advance(10)
        self.assertEqual(c.progress, start)
        r.advance(30)
        self.assertEqual(c.pit_remaining, 0)
        self.assertGreater(c.fuel, 19)
        self.assertGreater(c.tires, .98)
        self.assertAlmostEqual(c.handling, .25)

    def test_cancel_and_fuel_only_preserve_tires(self):
        r = self.race()
        r.command('pit', dict(tires='two', fuel=12, adjust='none'))
        r.command('cancel-pit', {})
        self.assertIsNone(r.player.pit_plan)
        r.cars=[r.player];r.rng.random=lambda:.5
        r.player.progress, r.player.fuel, r.player.tires = r.traffic['pit_entry']-.001, 4, .3
        r.command('pit', dict(tires='none', fuel=18, adjust='none'))
        for _ in range(200):
            r.advance(.5)
            if r.player.stops and not r.player.pit_remaining:break
        self.assertGreater(r.player.fuel, 17)
        self.assertLess(r.player.tires, .3)

    def test_caution_saves_resources_and_restarts(self):
        green, yellow = self.race(), self.race()
        yellow.begin_caution('Test caution')
        yellow.advance(10)
        green.advance(10)
        self.assertGreater(yellow.player.fuel, green.player.fuel)
        self.assertGreater(yellow.player.tires, green.player.tires)
        yellow.advance(11)
        self.assertTrue(yellow.snapshot()['caution'])
        for _ in range(6):
            yellow.advance(100)
            if not yellow.caution_remaining:break
        self.assertFalse(yellow.snapshot()['caution'])
        self.assertTrue(any(e['title'] == 'Green flag' for e in yellow.events))

    def test_out_of_fuel_and_warning(self):
        r = self.race()
        r.player.fuel = .01
        r.advance(2)
        self.assertEqual(r.player.retired, 'Out of fuel')
        self.assertTrue(any(e['title'] == 'Fuel warning' for e in r.events))

    def test_complete_race_ai_stops_and_frozen_finish(self):
        r = self.race()
        r.wear=.026  # Exercise pit-stop completion within this short test race.
        r.capacity=22
        for car in r.cars:car.fuel=22
        for _ in range(20):
            r.advance(180)
            if r.finished:
                break
        self.assertTrue(r.finished)
        self.assertTrue(r.checkered)
        self.assertTrue(any(c.stops for c in r.cars if c.id != r.player_id))
        self.assertEqual(r.order()[0].progress, 40)
        before = deepcopy(r.snapshot())
        r.advance(180)
        self.assertEqual(before, r.snapshot())
        self.assertTrue(all(c.fuel >= 0 and 0 <= c.tires <= 1 for c in r.cars))

    def test_distance_classification_and_lapped_finish(self):
        r = self.race(laps=10)
        for c in r.cars[2:]:
            c.retired = 'Incident'
        leader, lapped = r.cars[:2]
        leader.progress, lapped.progress = 9.9999, 7.8
        r.advance(.25)
        self.assertTrue(r.checkered)
        self.assertIsNotNone(leader.finish_time)
        r.advance(20)
        self.assertTrue(r.finished)
        self.assertEqual(lapped.progress, 8)
        self.assertEqual(r.order()[0], leader)
        # A retirement after more completed laps still ranks ahead of a finisher behind it.
        retired = r.cars[2]
        retired.progress = 9.1
        self.assertLess(r.order().index(retired), r.order().index(lapped))

    def test_advice_changes_and_no_career_mutations(self):
        before = _world_to_dict(self.world)
        r = self.race(laps=10)
        r.player.fuel = 1
        self.assertEqual(r.advice()[0]['title'], 'Box this lap')
        r.player.fuel = 8.5
        self.assertEqual(r.advice()[0]['title'], 'Fuel saving can reach the finish')
        r.advance(120)
        self.assertEqual(before, _world_to_dict(self.world))

    def test_close_finish_uses_crossing_time_and_preserves_final_gaps(self):
        r = self.race(laps=10)
        for c in r.cars[2:]:
            c.retired = 'Incident'
        first_in_list, winner = r.cars[:2]
        first_in_list.progress, winner.progress = 9.998, 9.999
        r.advance(.25)
        self.assertEqual(r.order()[0], winner)
        self.assertLess(winner.finish_time, first_in_list.finish_time)
        self.assertGreater(r.snapshot()['cars'][1]['gap'], 0)

    def test_invalid_commands_are_rejected_without_mutation(self):
        r = self.race()
        for body in [dict(tires='six', fuel=22, adjust='none'),
                     dict(tires='four', fuel=float('nan'), adjust='none'),
                     dict(tires='four', fuel=True, adjust='none')]:
            before = deepcopy(r.snapshot())
            with self.assertRaises(ValueError):
                r.command('pit', body)
            self.assertEqual(before, r.snapshot())
        for seconds in [-1, float('inf'), 181, True]:
            with self.assertRaises(ValueError):
                r.advance(seconds)

    def test_hundredth_precision_crossings_match_distance_clock(self):
        r = self.race()
        c = r.player
        r.cars = [c]
        c.progress, c.lap_started = 0, 0
        r.lap_time = lambda car: 40.23
        r.running_speeds = lambda active: {car.id:1/40.23 for car in active}
        r.rng.random = lambda: .5  # No incidents or debris during the timing measurement.
        r.advance(130)
        self.assertAlmostEqual(c.lap_started, 120.69, places=7)
        self.assertAlmostEqual(c.last_lap, 40.23, places=7)
        self.assertEqual(r.snapshot()['cars'][0]['last_lap'], 40.23)
        self.assertAlmostEqual(c.progress, 130 / 40.23, places=7)

    def test_request_remainders_do_not_change_clock_rate(self):
        a,b = self.race(),self.race()
        a.advance(10)
        for _ in range(1000):
            b.advance(.01)
        self.assertEqual(a.snapshot(),b.snapshot())

    def test_lap_variation_is_not_quantized_to_physics_step(self):
        r = self.race()
        r.rng.random = lambda: .5
        r.advance(100)
        laps = [c.last_lap for c in r.cars if c.last_lap is not None]
        self.assertGreater(len({round(t,2) for t in laps}),len(laps)//2)
        self.assertTrue(any(abs(t*4-round(t*4))>.01 for t in laps))

    def test_superspeedways_draft_and_other_ovals_keep_individual_pace(self):
        track = next(t for t in self.state.schedule if t and t.id == 'daytona')
        pack = LiveRace(self.state,track,self.state.active_driver_ids()[0],40,42)
        self.assertEqual(pack.race_type,'superspeedway')
        a,b = pack.cars[:2]
        b.lateral=a.lateral
        a.progress,b.progress = 0,.005
        close = pack.running_speeds([a,b])[a.id]
        b.progress = .3
        isolated = pack.running_speeds([a,b])[a.id]
        self.assertGreater(close,isolated)
        r = self.race()
        a,b = r.cars[:2]
        a.progress,b.progress = 0,.005
        before = r.running_speeds([a,b])
        b.progress = .3
        self.assertEqual(before[a.id],r.running_speeds([a,b])[a.id])
        self.assertEqual(r.race_type,'speedway')

    def test_draft_runs_change_pace_without_changing_distance(self):
        track = next(t for t in self.state.schedule if t and t.id=='daytona')
        r=LiveRace(self.state,track,self.state.active_driver_ids()[0],40,42)
        before=r.running_speeds(r.cars)
        positions=[c.progress for c in r.cars]
        r.time=6
        r.update_race_randomness(r.cars)
        self.assertNotEqual(r.draft_runs,[0,0])
        self.assertNotEqual(before,r.running_speeds(r.cars))
        self.assertEqual(positions,[c.progress for c in r.cars])

    def test_regular_simulation_profile_and_overrides_are_shared(self):
        from dataclasses import replace
        from engine.race_sim import race_profile
        s=replace(self.state,race_profile={'pace_noise':0,'finish_noise':0,'dnf_chaos':0})
        r=LiveRace(s,self.track,s.active_driver_ids()[0],40,42)
        self.assertEqual(r.profile,race_profile(s.series_id,s.race_profile))
        self.assertEqual(r.profile['pace_noise'],0)
        self.assertTrue(all(c.race_luck==0 for c in r.cars))


if __name__ == '__main__':
    unittest.main()
