"""Charlotte-only field selection, continuous motion and line tradeoffs."""
import unittest
from engine.live_race import LiveRace
from engine.world_factory import build_new_world
from engine.charlotte_motion import CharlotteMotion
from engine.live_traffic import traffic_geometry


class CharlotteMotionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.state=build_new_world().series_states['cup']

    def race(self,track='charlotte',player=None):
        t=next(t for t in self.state.schedule if t and t.id==track)
        return LiveRace(self.state,t,player or self.state.active_driver_ids()[0],40,42)

    def test_full_field_includes_every_active_driver_and_selected_player(self):
        for player in self.state.active_driver_ids()[::7]:
            r=self.race(player=player)
            self.assertEqual({c.id for c in r.cars},set(self.state.active_driver_ids()))
            self.assertEqual(r.player.id,player)
            self.assertEqual(sorted(c.grid for c in r.cars),list(range(1,len(r.cars)+1)))
        self.assertGreater(len(self.race('daytona').cars),15)
        self.assertIsNone(self.race('daytona').motion)

    def test_400_lap_charlotte_has_long_stints_and_track_specific_limit(self):
        track=next(t for t in self.state.schedule if t and t.id=='charlotte')
        race=LiveRace(self.state,track,self.state.active_driver_ids()[0],400,42)
        self.assertEqual(race.capacity,55)
        self.assertEqual(race.wear,.011)
        self.assertEqual(race.snapshot()['fuel_capacity'],55)
        self.assertEqual(race.step_seconds,.5)
        self.assertTrue(all(c.fuel==55 for c in race.cars))
        self.assertAlmostEqual(1-55*race.wear,.395)
        with self.assertRaisesRegex(ValueError,'10–400'):
            LiveRace(self.state,track,race.player_id,401,42)
        daytona=next(t for t in self.state.schedule if t and t.id=='daytona')
        with self.assertRaisesRegex(ValueError,'10–120'):
            LiveRace(self.state,daytona,race.player_id,400,42)

    def test_banking_supports_corner_speed_and_outer_arc_costs_distance(self):
        motion=CharlotteMotion(traffic_geometry('charlotte'))
        self.assertGreater(motion.corner_speed(.5,banking=24),motion.corner_speed(.5,banking=0))
        low,high=motion.lateral(.1),motion.lateral(.88)
        self.assertGreater(motion.path_scale(.28,high),motion.path_scale(.28,low))

    def test_paths_flow_between_wall_setup_and_apex_without_lane_snapping(self):
        motion=CharlotteMotion(traffic_geometry('charlotte'))
        points=[motion.target_position(i/10000,.1) for i in range(10001)]
        self.assertGreater(motion.target_position(.02,.1),.9)
        self.assertAlmostEqual(motion.target_position(.28,.1),.1)
        self.assertLess(max(abs(a-b) for a,b in zip(points,points[1:])),.01)

    def test_speed_is_persistent_and_telemetry_exposes_controls(self):
        r=self.race();c=r.player;r.cars=[c]
        c.progress=.14;c.speed_mps=89;c.lateral=r.motion.lateral(.9)
        r.advance(.25)
        self.assertLess(c.speed_mps,89)
        self.assertGreaterEqual(c.speed_mps,89-r.motion.config['braking_mps2']*.25-.05)
        row=r.snapshot()['cars'][0]['telemetry']
        self.assertGreater(row['speed_mph'],0)
        self.assertGreater(row['brake'],0)
        self.assertIn(row['line_plan'],['Low','Middle','High'])

    def test_low_line_gains_in_corner_high_line_recovers_on_straight(self):
        traces=[]
        for line in [.1,.88]:
            r=self.race();c=r.player;r.cars=[c]
            r.lap_time=lambda car:30.5
            r.rng.random=lambda:.5
            c.progress=.14;c.speed_mps=78;c.lateral=r.motion.lateral(.9)
            c.corner_line=line;c.corner_key=(0,0);c.line_preference=line
            trace={}
            for _ in range(80):
                before=c.progress;r.advance(.25)
                for station in [.435,.59]:
                    if before<station<=c.progress:
                        trace[station]=(r.time-.25+(station-before)/(c.progress-before)*.25,c.speed_mps)
                if c.progress>.60:break
            traces.append(trace)
        low,high=traces
        self.assertLess(low[.435][0],high[.435][0])
        self.assertGreater(high[.435][1],low[.435][1])
        self.assertLess(high[.59][0],low[.59][0])

    def test_restart_accelerates_from_pace_speed_without_a_stale_time_jump(self):
        r=self.race();r.advance(3);r.begin_caution('Restart inertia test');r.advance(8)
        before=r.player.speed_mps
        r.caution_remaining=0;r.caution_phase=None
        r.advance(.25)
        self.assertLessEqual(r.player.speed_mps,before+r.motion.config['acceleration_mps2']*.25+.1)

    def test_animation_history_preserves_actual_corner_paths_and_is_bounded(self):
        r=self.race();r.cars=[r.player];r.player.line_preference=.1;r.rng.random=lambda:.5;r.advance(40)
        row=r.snapshot()['cars'][0]
        frames=row['motion_frames']
        self.assertEqual(len(frames),129)
        self.assertEqual(frames[-1],(r.time,row['progress'],row['lateral']))
        self.assertTrue(all(b[0]-a[0]==.25 for a,b in zip(frames,frames[1:])))
        self.assertGreater(max(f[2] for f in frames)-min(f[2] for f in frames),8)


if __name__=='__main__':unittest.main()
