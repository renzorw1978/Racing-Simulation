"""Moderate drafting and lane effects, including observable live telemetry."""
import unittest
from engine.live_race import LiveRace
from engine.world_factory import build_new_world
from engine.live_traffic import lane_centers
from engine.live_grooves import groove_effect, racing_position


class DraftingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.state=build_new_world().series_states['cup']

    def race(self,track='daytona'):
        t=next(t for t in self.state.schedule if t and t.id==track)
        return LiveRace(self.state,t,self.state.active_driver_ids()[0],40,42)

    def test_wider_tracks_have_room_across_the_full_surface(self):
        for track in ['daytona','charlotte','bristol']:
            r=self.race(track)
            lanes=lane_centers(r.traffic)
            self.assertGreaterEqual(len(lanes),4)
            self.assertAlmostEqual(lanes[0],-lanes[-1])
            outer=min(lanes,key=lambda lane:lane*r.traffic['inside_sign'])
            wall=r.traffic['track_width']/2
            self.assertAlmostEqual(wall-abs(outer)-r.traffic['width']/2,r.traffic['clearance'])

    def test_aligned_train_gives_a_bounded_draft_run(self):
        r=self.race();a,b,c=r.cars[:3]
        a.progress,b.progress,c.progress=.20,.215,.23
        for car in [a,b,c]:car.lateral=lane_centers(r.traffic)[1]
        together=r.running_speeds([a,b,c])[a.id];gain=a.draft_gain
        self.assertGreater(a.draft_support,0)
        alone=r.running_speeds([a])[a.id]
        self.assertGreater(together,alone)
        self.assertGreater(gain,0)
        self.assertLess(gain,2.1)

    def test_inside_and_outside_have_different_corner_and_exit_gains(self):
        r=self.race('darlington');a,b=r.cars[:2]
        lanes=lane_centers(r.traffic)
        a.lateral=max(lanes,key=lambda lane:lane*r.traffic['inside_sign'])
        b.lateral=min(lanes,key=lambda lane:lane*r.traffic['inside_sign'])
        differences=[]
        for i in range(64):
            a.progress=b.progress=i/64
            r.running_speeds([a,b]);differences.append(a.line_gain-b.line_gain)
        self.assertGreater(max(differences),.05)
        self.assertLess(min(differences),-.05)

    def test_snapshot_explains_pace_draft_and_traffic(self):
        r=self.race();r.advance(2)
        data=r.snapshot()['cars'][0]['telemetry']
        self.assertGreater(data['pace'],10)
        self.assertIn('support',data)
        self.assertIn('draft_gain',data)
        self.assertIn('traffic_limited',data)
        self.assertIn(data['lane'],['Inside','Middle','Outside'])

    def test_suction_run_builds_and_does_not_vanish_on_pullout(self):
        r=self.race();a,b=r.cars[:2]
        a.progress,b.progress=.20,.225
        a.lateral=b.lateral=lane_centers(r.traffic)[0]
        for step in range(40):
            r.time=(step+1)*.25;r.running_speeds([a,b])
        built=a.draft_run
        self.assertGreater(built,.1)
        a.lateral=lane_centers(r.traffic)[-1];r.time+=.25;r.running_speeds([a,b])
        self.assertGreater(a.draft_run,built*.9)
        self.assertLessEqual(a.draft_gain,2.1)

    def test_martinsville_rewards_bottom_more_than_bristol(self):
        mart=self.race('martinsville').grooves
        bristol=self.race('bristol').grooves
        bottom=groove_effect(mart,0,1,0)
        upper=groove_effect(mart,2/3,1,0)
        self.assertGreater(bottom-upper,1)
        self.assertLess(abs(groove_effect(bristol,0,1,0)-groove_effect(bristol,2/3,1,0)),.2)
        self.assertGreater(groove_effect(bristol,2/3,1,0),groove_effect(bristol,1/3,1,0)+.4)

    def test_intermediate_has_three_competitive_corner_grooves(self):
        profile=self.race('charlotte').grooves
        self.assertEqual(len(profile['positions']),3)
        for position in profile['positions']:
            self.assertGreater(groove_effect(profile,position,1,0),0)
        self.assertLess(groove_effect(profile,.25,1,0),0)

    def test_racing_line_sets_up_wide_and_turns_into_selected_groove(self):
        mart=self.race('martinsville').grooves
        # Idealized corner from .30 to .60 of the lap.
        curve=lambda progress:float(.30<=progress%1<=.60)
        self.assertGreater(racing_position(mart,0,.10,curve),.9)
        self.assertEqual(racing_position(mart,0,.25,curve),0)  # early turn-in
        self.assertEqual(racing_position(mart,0,.45,curve),0)
        self.assertGreater(racing_position(mart,0,.70,curve),.9)
        bristol=self.race('bristol').grooves
        self.assertAlmostEqual(racing_position(bristol,1,.45,curve),2/3,places=5)


if __name__=='__main__':unittest.main()
