"""Traffic safety at bumpers, doors and the timing-line wrap."""
from types import SimpleNamespace
import unittest
from engine.live_traffic import constrain_traffic, signed_gap, traffic_geometry


class TrafficTests(unittest.TestCase):
    geometry=dict(length=12,width=6,clearance=1.5,track_length=1400,track_width=26)

    def car(self,ident,progress,lateral=0,grid=1):
        return SimpleNamespace(id=ident,progress=progress,lateral=lateral,lane_target=lateral,
            grid=grid,retired=None,finish_time=None,pit_remaining=0,delay=0,draft_lane=0)

    def assert_clear(self,cars):
        for i,a in enumerate(cars):
            for b in cars[i+1:]:
                if abs(a.lateral-b.lateral)<7.5-1e-8:
                    self.assertGreaterEqual(abs(signed_gap(a.progress,b.progress))*1400,13.5-1e-7)

    def test_following_brakes_until_lateral_boxes_clear_then_passes(self):
        a,b=self.car('rear',.2),self.car('front',.22,grid=2)
        cars=[a,b];braked=False
        for _ in range(100):
            speeds=constrain_traffic(cars,{'rear':.04,'front':.02},.25,self.geometry)
            braked|=speeds['rear']<.04
            for car in cars:
                car.progress+=speeds[car.id]*.25
            self.assert_clear(cars)
        self.assertTrue(braked)
        self.assertGreater(a.progress,b.progress)

    def test_wraparound_traffic_does_not_phase(self):
        a,b=self.car('rear',.99),self.car('front',1.0,grid=2)
        speeds=constrain_traffic([a,b],{'rear':.04,'front':.01},.25,self.geometry)
        for c in [a,b]:c.progress+=speeds[c.id]*.25
        self.assertLess(a.progress,b.progress)
        self.assert_clear([a,b])

    def test_lane_change_cannot_move_through_a_car_alongside(self):
        a,b=self.car('a',.2,-8),self.car('b',.2,8,grid=2)
        a.lane_target=8
        for _ in range(30):
            constrain_traffic([a,b],{'a':.03,'b':.03},.25,self.geometry)
            self.assertLessEqual(a.lateral,b.lateral-7.5)
        self.assertLess(a.lateral,8)

    def test_long_queue_respects_all_boxes(self):
        cars=[self.car(str(i),.3-i*.011,grid=i+1) for i in range(12)]
        for _ in range(40):
            speeds=constrain_traffic(cars,{c.id:.01 if c.grid==1 else .04 for c in cars},.25,self.geometry)
            for c in cars:c.progress+=speeds[c.id]*.25
            self.assert_clear(cars)

    def test_caution_catch_up_keeps_clear_lane_beside_lapped_queue(self):
        geometry={**self.geometry,'track_width':40}
        a=self.car('catching',27.45,7.75)
        bumper=(geometry['length']+geometry['clearance'])/geometry['track_length']
        b=self.car('lapped',26.45+bumper,0,grid=2)
        a.lane_target=0;a.formation_target=a.progress+.03
        speeds=constrain_traffic([a,b],{'catching':.03,'lapped':.015},.5,
            geometry,formation=True,deficits={'catching':0,'lapped':1})
        # Staying alongside clears the blocker. Steering across the queue
        # would brake both cars and repeat the same lane-choice deadlock.
        self.assertEqual(a.lateral,7.75)
        self.assertAlmostEqual(speeds[a.id],.03)

    def test_geometry_matches_marker_configuration(self):
        geometry=traffic_geometry('daytona')
        self.assertGreater(geometry['length'],geometry['width'])
        self.assertGreater(geometry['track_length'],1000)

    def test_usable_surface_spans_both_sides_on_either_ring_direction(self):
        from engine.live_traffic import lane_centers, lane_position, restart_lines
        for inside in [-1,1]:
            geometry={**self.geometry,'track_width':46,'inside_sign':inside}
            lanes=lane_centers(geometry)
            outer=min(lanes,key=lambda lane:lane*inside)
            inner=max(lanes,key=lambda lane:lane*inside)
            self.assertEqual(lane_position(geometry,outer),1)
            self.assertEqual(lane_position(geometry,inner),0)
            self.assertEqual(sorted(lane*-inside for lane in lanes),[-18.5,-9.25,0,9.25,18.5])
            self.assertTrue(all(lanes[0]<=lane<=lanes[-1] for lane in restart_lines(geometry)))

    def test_three_wide_barrier_has_room_for_an_outside_run(self):
        geometry={**self.geometry,'track_width':46}
        from engine.live_traffic import lane_centers
        lanes=lane_centers(geometry)
        leaders=[self.car(str(i),.22,lateral,grid=i+1) for i,lateral in enumerate(lanes[1:4])]
        rear=self.car('run',.20,lanes[1],grid=4)
        cars=[*leaders,rear]
        for _ in range(100):
            speeds=constrain_traffic(cars,{c.id:.04 if c is rear else .02 for c in cars},.25,geometry,pack=True)
            for c in cars:c.progress+=speeds[c.id]*.25
            self.assert_clear(cars)
            self.assertTrue(all(lanes[0]<=c.lateral<=lanes[-1] for c in cars))
        self.assertGreater(rear.progress,max(c.progress for c in leaders))


if __name__=='__main__':unittest.main()
