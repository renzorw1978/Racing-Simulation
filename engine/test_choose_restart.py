"""Frozen caution order, physical collection and sequential restart choices."""
import unittest
from engine.live_race import LiveRace
from engine.world_factory import build_new_world
from engine.live_traffic import signed_gap


class ChooseRestartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.state=build_new_world().series_states['cup']

    def race(self):
        track=next(t for t in self.state.schedule if t and t.id=='charlotte')
        r=LiveRace(self.state,track,self.state.active_driver_ids()[0],40,42)
        r.rng.random=lambda:.5
        gap=r.caution_queue_gap()
        for i,c in enumerate(r.cars):
            c.progress=.30-i*gap*1.2
            c.lateral=c.lane_target=0
            c.tires=1;c.fuel=22
        return r

    def test_caution_order_freezes_immediately_and_no_one_races_back(self):
        r=self.race();expected=[c.id for c in r.order()]
        r.begin_caution('Freeze test')
        leader,follower=r.cars[:2]
        follower.lateral=15;leader.lateral=-15
        for _ in range(60):
            r.advance(.25)
            self.assertEqual([c.id for c in r.order()],expected)
            self.assertGreaterEqual(leader.progress,follower.progress)
        self.assertEqual(r.caution_frozen_order,expected)

    def test_single_file_target_starts_only_after_the_individual_crossing(self):
        r=self.race();c=r.player;r.cars=[c]
        c.progress=.98;c.lateral=c.lane_target=10
        r.begin_caution('Collection test');r.advance(.25)
        self.assertEqual(c.lateral,10)
        for _ in range(60):
            r.advance(.25)
            if c.id in r.caution_collected:break
        self.assertIn(c.id,r.caution_collected)
        r.advance(.5)
        self.assertLess(c.lateral,10)
        self.assertEqual(c.lane_target,0)

    def test_choices_commit_in_frozen_order_and_short_queue_gains_a_row(self):
        r=self.race();r.cars=r.cars[:4];r.begin_caution('Choose test')
        r.caution_phase='choose'
        r.choose_markers={c.id:3 for c in r.cars}
        for c,side in zip(r.cars,['inside','inside','outside','outside']):
            c.restart_preference=side
        r.cars[2].progress=3.01
        r.commit_restart_choices(r.cars)
        self.assertIsNone(r.cars[2].restart_lane)  # Cannot jump the decision queue.
        for i,c in enumerate(r.cars):c.progress=3.10-i*.01
        r.commit_restart_choices(r.cars)
        self.assertEqual([c.restart_row for c in r.cars],[0,1,0,1])
        self.assertEqual(r.cars[2].restart_lane,'outside')
        self.assertEqual(r.caution_phase,'form_up')
        lines=r.restart_lines_by_name()
        self.assertGreater(lines['inside']*r.traffic['inside_sign'],lines['outside']*r.traffic['inside_sign'])

    def test_pits_wait_for_last_crossing_and_actual_single_file_position(self):
        r=self.race();r.cars=r.cars[:3];r.begin_caution('Collect before pitting')
        gap=r.caution_queue_gap()
        for rank,c in enumerate(r.cars):
            c.progress=1.5-rank*gap
            c.pit_plan=dict(tires='four',fuel=22,adjust='none')
        r.caution_collected={c.id for c in r.cars[:-1]}
        r.update_caution()
        self.assertEqual(r.caution_phase,'collecting')
        r.caution_collected.add(r.cars[-1].id)
        r.cars[-1].lateral=2
        r.update_caution()
        self.assertEqual(r.caution_phase,'collecting')
        r.cars[-1].lateral=0;r.cars[-1].progress-=.1
        r.update_caution()
        self.assertEqual(r.caution_phase,'collecting')
        r.cars[-1].progress+=.1
        r.update_caution()
        self.assertEqual(r.caution_phase,'pit_open')
        self.assertTrue(all(c.stops==0 for c in r.cars))

    def test_tail_cannot_pit_at_crossing_before_leaders_entry_lap(self):
        r=self.race();r.cars=r.cars[:2];a,b=r.cars
        r.traffic['pit_entry']=.15
        r.begin_caution('Entry lap test')
        gap=r.caution_queue_gap()
        a.progress=1.154;b.progress=a.progress-gap
        r.caution_collected={a.id,b.id}
        for c in r.cars:c.pit_plan=dict(tires='four',fuel=22,adjust='none')
        r.update_caution()
        self.assertEqual(r.caution_phase,'pit_open')
        self.assertAlmostEqual(r.caution_pit_markers[b.id],2.15)
        r.advance(1)
        self.assertGreater(b.progress,1.15)
        self.assertEqual(b.stops,0)
        entered=[]
        for _ in range(600):
            r.advance(.25)
            for c in r.cars:
                if c.stops and c.id not in entered:entered.append(c.id)
            if len(entered)==2:break
        self.assertEqual(entered,[a.id,b.id])
        r.advance(.25)
        self.assertNotEqual(r.caution_phase,'pit_open')

    def test_player_preference_locks_and_invalid_calls_do_not_change_it(self):
        r=self.race()
        with self.assertRaises(ValueError):r.command('choose',{'lane':'outside'})
        r.begin_caution('Player choice');r.command('choose',{'lane':'outside'})
        self.assertEqual(r.player.restart_preference,'outside')
        with self.assertRaises(ValueError):r.command('choose',{'lane':'middle'})
        self.assertEqual(r.player.restart_preference,'outside')
        r.player.restart_lane='outside';r.player.restart_row=0
        with self.assertRaisesRegex(ValueError,'locked'):r.command('choose',{'lane':'inside'})

    def test_full_field_pit_cycle_rejoins_tail_and_restarts_without_overlap(self):
        r=self.race();r.begin_caution('Full cycle')
        r.player.tires=.5
        r.command('pit',dict(tires='four',fuel=22,adjust='none'))
        rejoined=False;phases=set();checks=0
        for _ in range(3600):
            r.advance(.25);phases.add(r.caution_phase)
            if r.player.stops and not r.player.caution_pit and not rejoined:
                self.assertEqual(r.caution_order[-1],r.player.id);rejoined=True
            active=[c for c in r.cars if not c.pit_remaining and not c.retired]
            for i,a in enumerate(active):
                for b in active[i+1:]:
                    if abs(a.lateral-b.lateral)<r.traffic['width']+r.traffic['clearance']-1e-8:
                        gap=abs(signed_gap(a.progress,b.progress))*r.traffic['track_length']
                        self.assertGreaterEqual(gap,r.traffic['length']+r.traffic['clearance']-1e-7)
                    checks+=1
            if not r.caution_remaining:break
        self.assertTrue(rejoined)
        self.assertFalse(r.caution_remaining)
        self.assertIn('single_file',phases);self.assertIn('choose',phases)
        self.assertTrue(all(c.restart_lane for c in r.cars))
        self.assertGreater(checks,10000)

    def test_whole_field_can_pit_and_merge_without_phasing_or_stalling(self):
        r=self.race()
        # A stretched field must collect before even the distant tail can pit.
        for rank,c in enumerate(r.cars):
            c.tires=.5;c.progress=.8-rank*.022
        r.begin_caution('Whole field pit cycle')
        r.command('pit',dict(tires='four',fuel=22,adjust='none'))
        for _ in range(3600):
            r.advance(.25)
            if r.caution_phase=='collecting':self.assertTrue(all(c.stops==0 for c in r.cars))
            active=[c for c in r.cars if not c.pit_remaining and not c.retired]
            for i,a in enumerate(active):
                for b in active[i+1:]:
                    if abs(a.lateral-b.lateral)<r.traffic['width']+r.traffic['clearance']-1e-8:
                        gap=abs(signed_gap(a.progress,b.progress))*r.traffic['track_length']
                        self.assertGreaterEqual(gap,r.traffic['length']+r.traffic['clearance']-1e-7)
            if not r.caution_remaining:break
        self.assertFalse(r.caution_remaining)
        self.assertTrue(all(c.stops==1 for c in r.cars))

    def test_lapped_cars_do_not_hold_a_long_race_caution_closed(self):
        r=self.race()
        r.laps=400;r.step_seconds=.5
        for rank,c in enumerate(r.cars):
            c.progress=25.4-rank*.014
            c.lateral=c.lane_target=0
        r.begin_caution('Long race collection')
        phases=set()
        for _ in range(2000):
            r.advance(.5)
            phases.add(r.caution_phase)
            if r.caution_phase=='pit_open':break
        self.assertIn('pit_open',phases)
        self.assertTrue(r.caution_collection_ready([c for c in r.cars if not c.retired]))
        self.assertEqual(len(r.caution_collected),len(r.cars))

    def test_multi_lap_field_collects_before_fuel_runs_out(self):
        r=self.race();r.laps=400;r.step_seconds=.5
        for rank,c in enumerate(r.cars):
            c.progress=100.3-rank*.31
            c.lateral=c.lane_target=-3.875 if rank%2 else 3.875
            c.fuel=55
        r.begin_caution('Multi-lap field')
        # Car 3 is .93 laps behind and has not been lapped.
        self.assertEqual(r.formation_deficits[r.cars[3].id],0)
        for _ in range(3):
            r.advance(180)
            if r.caution_phase!='collecting':break
        self.assertNotEqual(r.caution_phase,'collecting')
        self.assertEqual(len(r.caution_collected),len(r.cars))
        self.assertFalse(any(c.retired for c in r.cars))

    def test_caution_keeps_scored_lead_lap_car_on_lead_lap(self):
        r=self.race();r.cars=r.cars[:2]
        leader,tail=r.cars
        leader.progress=100.8;tail.progress=100.2
        r.begin_caution('Lead-lap freeze')
        self.assertEqual(r.formation_deficits[tail.id],0)
        self.assertEqual(r.caution_frozen_order,[leader.id,tail.id])
        # Merely straddling start/finish must not lose a lap.
        tail.progress=99.9
        r.caution_remaining=0;r.begin_caution('Lap-down freeze')
        self.assertEqual(r.formation_deficits[tail.id],0)

    def test_thirty_lead_lap_cars_stay_on_lead_lap_through_caution(self):
        r=self.race();r.laps=400;r.step_seconds=.5
        for rank,c in enumerate(r.cars):
            c.progress=20.15-rank*.02-(1 if rank>=30 else 0)
            c.lateral=c.lane_target=0;c.fuel=55
        expected={c['id']:c['laps_down'] for c in r.snapshot()['cars']}
        self.assertEqual(sum(d==0 for d in expected.values()),30)
        r.begin_caution('Lead-lap count regression')
        for _ in range(500):
            self.assertEqual({c['id']:c['laps_down'] for c in r.snapshot()['cars']},expected)
            r.advance(2)
            if not r.caution_remaining:break
        self.assertFalse(r.caution_remaining)
        self.assertEqual({c['id']:c['laps_down'] for c in r.snapshot()['cars']},expected)

    def test_caution_queue_adds_quarter_car_length_of_clearance(self):
        r=self.race();r.cars=r.cars[:2]
        leader,tail=r.cars
        leader.progress=1.8;tail.progress=1.79
        r.begin_caution('Queue spacing')
        r.advance(90)
        bumper_gap=(leader.progress-tail.progress)*r.traffic['track_length']-r.traffic['length']
        self.assertAlmostEqual(bumper_gap,
            r.traffic['clearance']+.25*r.traffic['length'],delta=.15)

    def test_lapped_pace_car_can_complete_double_file_restart(self):
        r=self.race();r.cars=r.cars[:2];r.begin_caution('Lapped restart')
        a,b=r.cars;r.formation_deficits={a.id:1,b.id:1}
        r.restart_queues={'inside':[a.id],'outside':[b.id]}
        lines=r.restart_lines_by_name()
        for c,side in [(a,'inside'),(b,'outside')]:
            c.progress=20.5;c.restart_lane=side;c.restart_row=0
            c.lateral=c.lane_target=lines[side]
        self.assertTrue(r.restart_ready(r.cars))

    def test_lapped_tail_car_collects_and_keeps_its_lap_deficit(self):
        r=self.race();tail=r.cars[-1]
        tail.progress=-.81;tail.lateral=tail.lane_target=15.5
        r.begin_caution('Lapped-car collection')
        for _ in range(3600):
            r.advance(.25)
            if not r.caution_remaining:break
        self.assertFalse(r.caution_remaining)
        self.assertEqual(r.formation_deficits[tail.id],1)
        self.assertGreater(r.cars[0].progress-tail.progress,.9)
        self.assertIsNotNone(tail.restart_lane)

    def test_retired_chosen_car_is_removed_without_leaving_a_restart_hole(self):
        r=self.race();r.cars=r.cars[:3];r.begin_caution('Queue hole')
        for row,c in enumerate(r.cars):c.restart_lane='inside';c.restart_row=row
        r.restart_queues={'inside':[c.id for c in r.cars],'outside':[]}
        r.cars[0].retired='Out of fuel'
        r.refresh_restart_rows(r.cars[1:])
        self.assertEqual([c.restart_row for c in r.cars[1:]],[0,1])
        self.assertEqual(len(r.restart_queues['inside']),2)


if __name__=='__main__':unittest.main()
