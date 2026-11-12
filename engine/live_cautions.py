"""Lap-based caution phases and moving pit-road visits for the live engine."""
import math
from engine.live_traffic import restart_lines


class CautionMixin:
    def caution_queue_gap(self):
        """Queue pitch with an extra quarter car length for merging room."""
        return (1.25*self.traffic['length']+self.traffic['clearance'])/self.traffic['track_length']

    def begin_caution(self,message):
        if self.caution_remaining or self.checkered:
            return
        active=[c for c in self.cars if not c.retired and c.finish_time is None]
        if not active:return
        frozen=[c.id for c in self.order() if c in active]
        start=math.floor(max(c.progress for c in active))
        self.caution_origin=start
        self.caution_pace=max(c.progress for c in active)
        self.caution_phase='collecting'
        self.caution_pit_markers={}
        self.caution_end=start+self.caution_laps
        self.caution_remaining=self.caution_laps
        busy={c.id for c in active if c.pit_remaining}
        self.caution_order=[did for did in frozen if did not in busy]
        self.caution_frozen_order=list(self.caution_order)
        self.caution_collected=set()
        self.caution_collect_lines={c.id:math.floor(c.progress)+1 for c in active}
        # Match standings: crossing start/finish first does not itself lap
        # the tail. Only a full circuit of separation counts as a lap lost.
        lead_progress=max(a.progress for a in active)
        self.formation_deficits={c.id:max(0,math.floor(lead_progress-c.progress)) for c in active}
        self.caution_rejoining={c.id for c in active if self.formation_deficits[c.id]>0}
        self.restart_queues={'inside':[],'outside':[]}
        self.choose_markers={}
        for c in active:
            c.restart_preference='auto';c.restart_lane=None;c.restart_row=None
            c.formation_lane=None
        self.cautions+=1
        self.event('Caution',f'{message} Running order frozen. Pit road stays closed until every running car has crossed start/finish and collected single file. Choose restart lanes on the final caution lap.')

    def note_caution_crossing(self,car,previous,current):
        if not self.caution_remaining:return
        marker=self.caution_collect_lines.get(car.id)
        if marker is not None and previous<marker<=current:
            self.caution_collected.add(car.id)

    def caution_running(self,active):
        lookup={c.id:c for c in active if not c.caution_pit and not c.pit_remaining}
        return [lookup[did] for did in self.caution_order if did in lookup]

    def restart_lines_by_name(self):
        lines=restart_lines(self.traffic)
        inside=self.traffic['inside_sign']
        return {'inside':max(lines,key=lambda lane:lane*inside),
                'outside':min(lines,key=lambda lane:lane*inside)}

    def commit_restart_choices(self,active):
        for car in self.caution_running(active):
            if car.restart_lane is not None:continue
            if car.progress+1e-9<self.choose_markers[car.id]:break
            choice=car.restart_preference
            if choice=='auto':
                favored=('outside' if car.line_preference>.38 else 'inside') if self.motion else (
                    'inside' if self.track.track_type in {'short','short_intermediate'} else
                    'outside' if car.draft_lane else 'inside')
                choice=min(self.restart_queues,key=lambda side:len(self.restart_queues[side])+
                    (0 if side==favored else .9+.6*car.consistency/100))
            car.restart_lane=choice
            car.restart_row=len(self.restart_queues[choice])
            self.restart_queues[choice].append(car.id)
            if car.id==self.player_id:
                self.event('Restart lane locked',f'{car.name} chooses {choice}, row {car.restart_row+1}.')
        running=self.caution_running(active)
        if running and all(c.restart_lane is not None for c in running):
            self.caution_phase='form_up'
            self.event('Restart rows set',f'Inside: {len(self.restart_queues["inside"])} cars. Outside: {len(self.restart_queues["outside"])} cars. Form up for green.')

    def restart_ready(self,active):
        running=self.caution_running(active)
        if not running or any(c.restart_lane is None for c in running):return False
        gap=self.caution_queue_gap()
        nose=(running[0].progress+self.formation_deficits[running[0].id]
              +running[0].restart_row*gap)
        lines=self.restart_lines_by_name()
        return all(abs(c.lateral-lines[c.restart_lane])<.15 and
            abs(c.progress-(nose-c.restart_row*gap-self.formation_deficits[c.id]))<gap*.30 for c in running)

    def caution_collection_ready(self,active):
        """Require actual queue positions, not just each car's first crossing."""
        running=self.caution_running(active)
        if not running or len(running)!=len(active):return False
        nose=running[0].progress
        gap=self.caution_queue_gap()
        return all(c.id in self.caution_collected and abs(c.lateral)<.15 and
            abs(c.progress-(nose-rank*gap-self.formation_deficits[c.id]))<gap*.30
            for rank,c in enumerate(running))

    def refresh_restart_rows(self,active):
        lookup={c.id:c for c in active}
        for side,queue in self.restart_queues.items():
            self.restart_queues[side]=[did for did in queue if did in lookup]
            for row,did in enumerate(self.restart_queues[side]):lookup[did].restart_row=row

    def update_caution(self):
        if not self.caution_remaining:return
        active=[c for c in self.cars if not c.retired and c.finish_time is None]
        if not active:return
        running=self.caution_running(active)
        leader=running[0].progress if running else max(c.progress for c in active)
        if self.caution_phase=='collecting' and self.caution_collection_ready(active):
            self.caution_phase='pit_open'
            # Everyone uses the leader's NEXT pit-entry crossing. A tail car
            # still approaching the previous crossing cannot steal an early stop.
            entry=math.floor(leader-self.traffic['pit_entry'])+1+self.traffic['pit_entry']
            self.caution_pit_markers={c.id:entry-self.formation_deficits[c.id] for c in active}
            self.caution_end=max(self.caution_end,math.ceil(entry)+3)
            self.event('Pit road open','The entire field is single file. Pit entry begins with the leader; queued stops can now proceed in order.')
        if self.caution_phase=='pit_open' and all(c.progress>=self.caution_pit_markers[c.id] for c in active):
            self.caution_phase='pit_exit'
            for c in active:c.pit_plan=None
            self.event('Pit road closed','Cars finish their visits and join the tail of the single-file queue.')
        if self.caution_phase=='pit_exit' and leader>=self.caution_end-2 and not any(c.pit_remaining for c in active):
            self.caution_phase='single_file'
            self.caution_end=max(self.caution_end,math.ceil(leader-.02)+2)
            self.event('Single-file formation','Two laps to go: stay single file. Set your inside/outside preference before the choose line on the final lap.')
        elif self.caution_phase=='pit_exit' and leader>=self.caution_end-2:
            self.caution_end=max(self.caution_end,math.ceil(leader)+2)
        if self.caution_phase=='single_file' and leader>=self.caution_end-1:
            self.caution_phase='choose'
            self.choose_markers={c.id:self.caution_end-1-self.formation_deficits[c.id] for c in active}
            self.event('Choose rule','One lap to go: choose inside or outside in queue order as each car reaches start/finish.')
        if self.caution_phase=='choose':self.commit_restart_choices(active)
        if self.caution_phase in {'choose','form_up'}:self.refresh_restart_rows(active)
        if leader>=self.caution_end and (any(c.pit_remaining for c in active) or not self.restart_ready(active)):
            self.caution_end+=1
            self.event('Restart held','One additional caution lap to finish collecting the field and forming the chosen rows.')
        self.caution_remaining=max(0,math.ceil(self.caution_end-leader-1e-9))
        if not self.caution_remaining:
            self.caution_phase=None
            self.event('Green flag','Double-file restart! Racing resumes.')

    def caution_speeds(self,active):
        speeds={c.id:0 for c in active}
        ordered=self.caution_running(active)
        if not ordered:return speeds
        # Keep the gathering target moving when the leading car pits or is
        # temporarily blocked by lapped traffic. A target tied to that car can
        # otherwise stop the entire field in a circular waiting dependency.
        self.caution_pace+=.45/self.base_lap*self.step_seconds
        nose=max(ordered[0].progress,self.caution_pace)
        gap=self.caution_queue_gap()
        lines=self.restart_lines_by_name()
        previous=None
        for rank,c in enumerate(ordered):
            if c.restart_lane is not None:
                c.lane_target=lines[c.restart_lane]
                target=nose-c.restart_row*gap-self.formation_deficits[c.id]
            else:
                if c.id in self.caution_collected:c.lane_target=0.0
                else:c.lane_target=c.lateral
                target=nose-rank*gap-self.formation_deficits[c.id]
                if c.id in self.caution_rejoining:
                    if abs(c.progress-target)>gap*.25:
                        # Stay beside the queue until its tail has reached the
                        # merge point; stopping in the middle would block it.
                        limit=(self.traffic['track_width']-self.traffic['width'])/2-self.traffic['clearance']
                        c.lane_target=self.traffic['inside_sign']*limit
                    else:self.caution_rejoining.discard(c.id)
                # Finish an avoidance maneuver instead of resetting its
                # destination to the queue every frame and steering back
                # toward the same blocker before the car is clear of it.
                if c.formation_lane is not None:
                    if c.progress<target-gap*.25:c.lane_target=c.formation_lane
                    else:c.formation_lane=None
            c.formation_target=target
            speed=max(0,min(.95/self.base_lap,.45/self.base_lap+(target-c.progress)*.6))
            # No racing back to the line or passing while collecting. Once a
            # driver chooses, advancing in the chosen queue is legal.
            if previous is not None and c.restart_lane is None and self.formation_deficits[c.id]==self.formation_deficits[previous.id]:
                deficit=self.formation_deficits[c.id]-self.formation_deficits[previous.id]
                spacing=gap if c.id in self.caution_collected else 1e-6
                allowed=max(0,previous.progress+speeds[previous.id]*self.step_seconds-deficit-spacing-c.progress)/self.step_seconds
                speed=min(speed,allowed)
            speeds[c.id]=speed
            previous=c
        return speeds

    def guard_caution_order(self,active,speeds):
        """Apply the frozen-order limit after physical traffic has also braked."""
        previous=None
        gap=self.caution_queue_gap()
        for car in self.caution_running(active):
            if previous is not None and car.restart_lane is None and self.formation_deficits[car.id]==self.formation_deficits[previous.id]:
                deficit=self.formation_deficits[car.id]-self.formation_deficits[previous.id]
                spacing=gap if car.id in self.caution_collected else 1e-6
                limit=max(0,previous.progress+speeds[previous.id]*self.step_seconds-deficit-spacing-car.progress)/self.step_seconds
                speeds[car.id]=min(speeds[car.id],limit)
            previous=car

    def queue_caution_rejoin(self,car):
        if car.id not in self.caution_order:self.caution_order.append(car.id)
        self.caution_rejoining.add(car.id)

    def pit_route_fraction(self,car):
        u=min(1,car.pit_distance_done/car.pit_distance_span)
        crossing=math.floor(car.pit_start_progress)+1
        split=(crossing-car.pit_start_progress)/car.pit_distance_span
        f=self.traffic['pit_finish']
        if 0<split<1 and .01<f<.99:
            return u/split*f if u<=split else f+(u-split)/(1-split)*(1-f)
        return u

    def start_caution_pit(self,car,entry):
        car.green_pit_route=False;car.green_pit_phase=None
        if car.id in self.caution_order:self.caution_order.remove(car.id)
        car.service,car.pit_plan=car.pit_plan,None
        car.caution_pit=True
        car.pit_start_progress=entry
        span=(self.traffic['pit_exit']-self.traffic['pit_entry'])%1
        car.pit_distance_span=span if span>.02 else 1.0
        car.pit_distance_done=0
        car.progress=entry
        car.pit_remaining=1  # Busy flag only; caution visits advance by distance.
        car.stops+=1
        car.pit_serviced=False
        self.event('Pit entry',f'{car.name} drives onto pit road under caution.')

    def apply_service(self,car):
        plan=car.service
        car.fuel=max(car.fuel,plan['fuel'])
        car.low_fuel_warned=False
        if plan['tires']!='none':
            car.tires=1.0 if plan['tires']=='four' else min(1.0,car.tires+.5)
            car.tire_age=0
        car.handling=max(-1.5,min(1.5,car.handling+{'none':0,'tighten':.35,'loosen':-.35}[plan['adjust']]))

    def advance_caution_pit(self,car,dt):
        previous=car.progress
        speed=.60/self.base_lap
        car.pit_distance_done=min(car.pit_distance_span,car.pit_distance_done+speed*dt)
        car.progress=car.pit_start_progress+car.pit_distance_done
        self.record_crossing(car,previous,car.progress,speed)
        if not car.pit_serviced and self.pit_route_fraction(car)>=.5:
            self.apply_service(car);car.pit_serviced=True
        if car.pit_distance_done>=car.pit_distance_span:
            if not car.pit_serviced:self.apply_service(car)
            limit=(self.traffic['track_width']-self.traffic['width'])/2-self.traffic['clearance']
            merge_lane=self.traffic['inside_sign']*limit
            bumper=(self.traffic['length']+self.traffic['clearance'])/self.traffic['track_length']
            side=self.traffic['width']+self.traffic['clearance']
            # Pit-road overlap ends at the merge. Wait at the exit until the
            # on-track body box is free, then collect behind the pacing queue.
            if any(other is not car and not other.retired and not other.pit_remaining and
                abs((other.progress-car.progress+.5)%1-.5)<bumper-1e-9 and
                abs(other.lateral-merge_lane)<side for other in self.cars):return
            car.caution_pit=False;car.pit_remaining=0;car.service=None
            car.lateral=car.lane_target=merge_lane
            self.queue_caution_rejoin(car)
            self.event('Pit exit',f'{car.name} rejoins the caution field.')
