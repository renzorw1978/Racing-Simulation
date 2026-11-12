"""Green-stop distance, service, timing and safe backstretch acceleration."""
import unittest
from engine.live_race import LiveRace
from engine.world_factory import build_new_world


class GreenPitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.state=build_new_world().series_states['cup']
        cls.track=next(t for t in cls.state.schedule if t and t.id=='charlotte')

    def race(self):
        r=LiveRace(self.state,self.track,self.state.active_driver_ids()[0],400,42)
        r.cars=[r.player];r.rng.random=lambda:.5
        c=r.player;c.progress=10+r.traffic['pit_entry']-.025
        c.fuel=5;c.tires=.4
        r.command('pit',dict(tires='four',fuel=55,adjust='none'))
        return r

    def test_stop_travels_then_services_then_accelerates_to_backstretch(self):
        r=self.race();c=r.player;phases={};previous=c.progress
        for _ in range(600):
            r.advance(.5)
            self.assertGreaterEqual(c.progress,previous)
            self.assertLess(c.progress-previous,.025)
            previous=c.progress
            if c.green_pit_phase:
                phases.setdefault(c.green_pit_phase,[]).append((c.progress,c.speed_mps))
            if c.stops and not c.green_pit_phase:break
        self.assertEqual(set(phases),{'road','service','exit'})
        self.assertGreater(phases['road'][-1][0],phases['road'][0][0])
        self.assertEqual(len({p for p,v in phases['service']}),1)
        self.assertTrue(all(v==0 for p,v in phases['service']))
        self.assertGreater(phases['exit'][-1][1],phases['exit'][0][1])
        self.assertAlmostEqual(c.progress,11+r.motion.config['green_pit_merge_fraction'])
        self.assertGreater(c.speed_mps,60)
        self.assertAlmostEqual(c.lateral,r.traffic['inside_sign']*r.motion.limit)
        self.assertEqual(c.stops,1);self.assertEqual(c.pit_remaining,0)
        self.assertGreater(c.fuel,54);self.assertGreater(c.tires,.99)
        self.assertGreater(c.lap_started,0)
        self.assertLess(c.lap_started,r.time)

    def test_merge_waits_for_clear_body_space(self):
        r=self.race();c=r.player
        # Bring a second car back solely to occupy the merge point.
        other=LiveRace(self.state,self.track,c.id,400,42).cars[1]
        r.start_green_pit(c,10+r.traffic['pit_entry'])
        c.green_pit_phase='exit';c.pit_serviced=True
        c.progress=c.green_pit_merge_progress-.001;c.speed_mps=60
        other.progress=c.green_pit_merge_progress
        other.lateral=r.traffic['inside_sign']*r.motion.limit
        r.cars.append(other)
        r.advance_green_pit(c,.5)
        self.assertEqual(c.green_pit_phase,'exit')
        self.assertEqual(c.pit_remaining,1)
        other.progress+=.1
        r.advance_green_pit(c,.5)
        self.assertIsNone(c.green_pit_phase)
        self.assertEqual(c.pit_remaining,0)

    def test_caution_during_visit_still_rejoins_the_queue(self):
        r=self.race();c=r.player
        for _ in range(50):
            r.advance(.5)
            if c.green_pit_phase:break
        self.assertTrue(c.green_pit_phase)
        r.begin_caution('Yellow during green stop')
        for _ in range(200):
            r.advance(.5)
            if not c.green_pit_phase:break
        self.assertIsNone(c.green_pit_phase)
        self.assertIn(c.id,r.caution_order)
        self.assertFalse(c.retired)

    def test_queued_stop_does_not_delay_finishing_after_checkered(self):
        r=self.race();c=r.player
        c.progress=10+r.traffic['pit_entry']-.001
        r.checkered=True
        r.advance(20)
        self.assertEqual(c.stops,0)
        self.assertIsNotNone(c.finish_time)


if __name__=='__main__':unittest.main()
