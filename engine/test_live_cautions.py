"""Lap-based yellow flags, pit movement and timing at the same physical point."""
import json
import unittest
from pathlib import Path
from engine.live_race import LiveRace
from engine.world_factory import build_new_world


class CautionTimingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.state=build_new_world().series_states['cup']
        cls.track=next(t for t in cls.state.schedule if t and t.id=='daytona')

    def race(self):
        r=LiveRace(self.state,self.track,self.state.active_driver_ids()[0],40,42)
        r.rng.random=lambda:.5
        return r

    def test_daytona_origin_is_center_of_frontstretch(self):
        data=json.loads((Path(__file__).resolve().parents[1]/'flask_ui/static/track_maps/daytona.json').read_text())
        x,y=data['racing_line'][0]
        self.assertAlmostEqual(x,400,places=1)
        self.assertGreater(y,300)
        self.assertEqual(data['racing_line'][0],data['racing_line'][-1])

    def test_measured_intervals_match_individual_crossing_times(self):
        r=self.race();a,b=r.cars[:2];r.cars=[a,b]
        a.progress=0;b.progress=-.02
        a.lap_started=0;b.lap_started=None
        r.timing_history[a.id].clear();r.timing_history[a.id].append((0,0))
        r.timing_history[b.id].clear();r.timing_history[b.id].append((-.02,0))
        r.lap_time=lambda c:40.23
        r.running_speeds=lambda active:{c.id:1/40.23 for c in active}
        r.advance(42)
        self.assertAlmostEqual(a.last_lap,40.23,places=7)
        self.assertAlmostEqual(b.last_lap,40.23,places=7)
        self.assertAlmostEqual(b.lap_started-a.lap_started,.8046,places=7)
        self.assertAlmostEqual(r.measured_gap(a,b),.8046,places=7)
        self.assertEqual(r.snapshot()['cars'][1]['interval'],.80)

    def test_caution_collects_before_pits_and_preserves_two_restart_laps(self):
        r=self.race();c=r.player;r.cars=[c];c.progress=0;c.lap_started=0
        r.begin_caution('Test yellow')
        r.advance(20)
        self.assertTrue(r.caution_remaining)
        self.assertEqual(r.caution_phase,'collecting')
        formation=None;choose=None
        for _ in range(2400):
            r.advance(.25)
            if r.caution_phase=='single_file' and formation is None:formation=c.progress
            if c.restart_lane is not None and choose is None:choose=c.progress
            if not r.caution_remaining:break
        self.assertIsNotNone(formation)
        self.assertGreaterEqual(c.progress,4)
        self.assertAlmostEqual(c.progress-formation,2,delta=.02)
        self.assertAlmostEqual(c.progress-choose,1,delta=.02)
        self.assertTrue(any(e['title']=='Green flag' for e in r.events))

    def test_caution_pit_visit_moves_by_distance_not_stop_timer(self):
        r=self.race();c=r.player;r.cars=[c];c.progress=.8;c.lap_started=0
        r.begin_caution('Pit test')
        c.tires=.5
        r.command('pit',dict(tires='four',fuel=22,adjust='none'))
        samples=[]
        for _ in range(2400):
            r.advance(.25)
            if c.caution_pit:samples.append((c.progress,r.pit_route_fraction(c),c.pit_remaining))
            if c.stops and not c.caution_pit:break
        self.assertGreater(len(samples),5)
        self.assertGreater(samples[-1][0],samples[0][0])
        self.assertGreater(samples[-1][1],samples[0][1])
        self.assertTrue(all(flag==1 for _,_,flag in samples))
        self.assertGreater(c.tires,.99)
        self.assertEqual(c.stops,1)
        self.assertFalse(c.caution_pit)

    def test_pit_road_closes_during_formation(self):
        r=self.race();r.begin_caution('Closed test');r.caution_phase='form_up'
        with self.assertRaisesRegex(ValueError,'closed'):
            r.command('pit',dict(tires='four',fuel=22,adjust='none'))

    def test_full_field_forms_two_columns_before_restart(self):
        r=self.race();r.begin_caution('Formation test')
        formation=[]
        for _ in range(2600):
            if r.caution_phase=='form_up':formation=[c.lateral for c in r.cars]
            r.advance(.25)
            if not r.caution_remaining:break
        self.assertFalse(r.caution_remaining)
        lines=r.restart_lines_by_name()
        # Check the last yellow step: cars may pull out on the first green step.
        self.assertTrue(formation)
        self.assertTrue(all(abs(lateral-lines[c.restart_lane])<.15 for lateral,c in zip(formation,r.cars)))
        self.assertEqual(sum(len(queue) for queue in r.restart_queues.values()),len(r.cars))


if __name__=='__main__':unittest.main()
