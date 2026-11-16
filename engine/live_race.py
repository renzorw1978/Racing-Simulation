"""Standalone, seeded crew-chief simulation. No season or career mutations.

Distances are laps; fuel is measured in balanced green-flag laps. A fixed
fixed time step makes results independent of browser playback speed.
This is a strategy model, not a vehicle physics or NASCAR rules simulator.
"""
from dataclasses import dataclass
from collections import deque
import math
import random
from engine.race_sim import race_profile
from engine.live_traffic import traffic_geometry, constrain_traffic, lane_centers, restart_lines, lane_position
from engine.live_cautions import CautionMixin
from engine.live_pits import GreenPitMixin
from engine.live_grooves import groove_profile, groove_effect, groove_status, racing_position
from engine.charlotte_motion import CharlotteMotion


MODES = {
    'push': (-0.45, 1.12, 1.35, 1.7),
    'balanced': (0.0, 1.0, 1.0, 1.0),
    'tires': (0.35, 0.98, 0.65, 0.7),
    'fuel': (0.65, 0.78, 0.85, 0.65),
}
COLORS = ['#33b9ff', '#fbaf42', '#ab91ff', '#ff718f', '#57d6ab', '#e7d276', '#7ea5ff', '#db92d8']


@dataclass
class Car:
    id: str
    name: str
    number: str
    team: str
    color: str
    rating: float
    consistency: float
    reliability: float
    pit_crew: float
    grid: int
    progress: float = 0.0
    fuel: float = 22.0
    tires: float = 1.0
    tire_age: int = 0
    mode: str = 'balanced'
    handling: float = 0.0
    last_lap: float | None = None
    lap_started: float | None = 0.0
    pit_remaining: float = 0.0
    pit_total: float = 0.0
    pit_plan: dict | None = None
    service: dict | None = None
    stops: int = 0
    delay: float = 0.0
    retired: str | None = None
    finish_time: float | None = None
    low_fuel_warned: bool = False
    lap_variation: float = 0.0
    previous_lap: float | None = None
    race_form: float = 0.0
    race_luck: float = 0.0
    momentum: float = 0.0
    draft_lane: int = 0
    clutch: float = 80.0
    lateral: float = 0.0
    lane_target: float = 0.0
    caution_pit: bool = False
    pit_start_progress: float = 0.0
    pit_distance_span: float = 1.0
    pit_distance_done: float = 0.0
    pit_serviced: bool = False
    lane_cooldown: float = 0.0
    preferred_lane: float | None = None
    draft_gain: float = 0.0
    line_gain: float = 0.0
    draft_support: int = 0
    headway: float | None = None
    free_pace: float = 0.0
    actual_pace: float | None = None
    traffic_limited: bool = False
    run_trend: float = 0.0
    track_section: str = 'Straight'
    next_line_evaluation: float = 0.0
    draft_run: float = 0.0
    last_run_update: float = 0.0
    speed_mps: float = 0.0
    throttle: float = 0.0
    brake: float = 0.0
    banking_deg: float = 0.0
    path_scale: float = 1.0
    path_distance_m: float = 0.0
    line_preference: float = .5
    corner_line: float | None = None
    corner_key: tuple | None = None
    last_motion_update: float = 0.0
    motion_step: bool = False
    target_speed_mps: float = 0.0
    acceleration_mps2: float = 0.0
    restart_preference: str = 'auto'
    restart_lane: str | None = None
    restart_row: int | None = None
    formation_target: float = 0.0
    formation_lane: float | None = None
    green_pit_route: bool = False
    green_pit_phase: str | None = None
    green_pit_service_remaining: float = 0.0
    green_pit_merge_progress: float = 0.0
    pit_entry_lateral: float = 0.0


class LiveRace(CautionMixin,GreenPitMixin):
    step_seconds = 0.25
    capacity = 22.0

    def __init__(self, state, track, player_id, laps=40, seed=1,caution_laps=4):
        max_laps=400 if track.id=='charlotte' else 120
        if type(laps) is not int or not 10 <= laps <= max_laps:
            raise ValueError(f'Choose 10–{max_laps} laps.')
        if type(caution_laps) is not int or not 4<=caution_laps<=10:
            raise ValueError('Choose 4–10 caution laps, including two formation laps.')
        if player_id not in state.active_driver_ids():
            raise ValueError('Choose an active driver.')
        if track.track_type == 'road':
            raise ValueError('Version 1.0 supports oval tracks.')
        self.rng = random.Random(seed)
        self.seed = seed
        self.track = track
        self.series_id = state.series_id
        self.traffic = traffic_geometry(track.id)
        self.motion=CharlotteMotion(self.traffic) if track.id=='charlotte' else None
        self.step_seconds=(float(self.motion.config['long_race_step_seconds'])
                           if self.motion and laps>=200 else .25)
        self.capacity=float(self.motion.config['fuel_capacity_laps']) if self.motion else 22.0
        self.grooves = groove_profile(track)
        self.profile = race_profile(state.series_id, state.race_profile)
        self.laps = laps
        self.player_id = player_id
        self.time = 0.0
        self.pending_seconds = 0.0
        self.next_draft_update = 6.0
        self.draft_runs = [0.0, 0.0]
        self.revision = 0
        self.caution_remaining = 0.0
        self.caution_laps=caution_laps
        self.caution_phase=None
        self.cautions = 0
        self.finished = False
        self.checkered = False
        self.events = []
        self.event_serial = 0
        self.base_lap = {'short': 22.0, 'short_intermediate': 27.0, 'super': 48.0,
                         'superspeedway': 48.0, 'speedway': 40.0}.get(track.track_type, 30.0)
        self.wear = (float(self.motion.config['tire_wear_per_green_lap']) if self.motion else
                     0.032 if track.track_type in {'short', 'short_intermediate'} else 0.026)
        self.race_type = ('superspeedway' if track.track_type in {'super', 'superspeedway'} else
                          'short' if track.track_type in {'short', 'short_intermediate'} else 'speedway')
        self.base_lap = {'daytona': 46.5, 'talladega': 50.0, 'charlotte': 30.5,
                         'darlington': 29.4, 'martinsville': 20.2, 'bristol': 15.8}.get(track.id, self.base_lap)
        ids = state.active_driver_ids()
        ids.sort(key=lambda did: state.drivers[did].rating_for(track.track_type)
                 + state.teams[state.drivers[did].team_id].equipment * .35
                 + self.rng.gauss(0, 3), reverse=True)
        if self.motion and self.motion.config['field_size'] is not None:
            count=self.motion.config['field_size']
            start=max(0,min(ids.index(player_id)-2,len(ids)-count))
            ids=ids[start:start+count]
        entries = {e.driver_id: e for e in state.entries.values() if e.active}
        self.cars = []
        team_colors = {tid: COLORS[i % len(COLORS)] for i, tid in enumerate(state.teams)}
        for i, did in enumerate(ids):
            driver = state.drivers[did]
            team = state.teams[driver.team_id]
            entry = entries.get(did)
            self.cars.append(Car(did, f'{driver.first_name} {driver.last_name}',
                str(entry.car_number if entry else team.car_number), team.organization or team.name,
                team_colors[team.id],
                (driver.rating_for(track.track_type) + team.equipment*self.profile['equip_weight']) /
                (1+self.profile['equip_weight']),
                driver.consistency, team.reliability, team.pit_crew, i + 1,
                progress=-(i//2)*(self.traffic['length']+self.traffic['clearance'])/self.traffic['track_length'],
                fuel=self.capacity,
                handling=self.rng.uniform(-.55, .55), lap_variation=self.rng.gauss(0, .12),
                race_form=self.rng.gauss(0,self.profile['race_day_init_sigma']),
                race_luck=self.rng.gauss(0,self.profile['finish_noise']),
                draft_lane=i%2, clutch=driver.clutch))
            lane=restart_lines(self.traffic)[i%2]
            self.cars[-1].lateral=self.cars[-1].lane_target=lane
            if self.motion:
                self.cars[-1].speed_mps=self.motion.config['initial_speed_mps']
                self.cars[-1].line_preference=self.rng.uniform(.10,.88)
            if self.cars[-1].progress < 0:
                self.cars[-1].lap_started = None
        self.player = next(c for c in self.cars if c.id == player_id)
        self.timing_history={c.id:deque([(c.progress,0.0)],maxlen=math.ceil(self.base_lap*4/self.step_seconds)) for c in self.cars}
        self.motion_history={c.id:deque([(0.0,c.progress,c.lateral)],maxlen=129) for c in self.cars} if self.motion else {}
        self.event('Green flag', f'{track.name}: {laps} laps. You start P{self.player.grid}. Race seed: {seed}.')
        if self.motion:
            self.event('Charlotte racing prototype',f'{len(self.cars)} entries, continuous corner paths and persistent speed. Inspect speed, throttle, brake and line plan in telemetry.')

    def event(self, title, message):
        self.event_serial += 1
        self.events.insert(0, dict(id=self.event_serial, time=round(self.time, 1), title=title, message=message))
        del self.events[60:]

    def order(self):
        ordered=sorted(self.cars, key=lambda c: (-math.floor(c.progress), bool(c.retired),
                      -c.progress if not c.retired else 0,
                      c.finish_time if c.finish_time is not None else math.inf, c.grid))
        if self.caution_remaining and getattr(self,'caution_order',None):
            rank={did:i for i,did in enumerate(self.caution_order)}
            live=iter(sorted((c for c in ordered if not c.retired and c.finish_time is None),
                key=lambda c:rank.get(c.id,len(rank)+c.grid)))
            ordered=[next(live) if not c.retired and c.finish_time is None else c for c in ordered]
        return ordered

    def tire_pace_penalty(self,car):
        wear=self.motion.pace_wear(car.tires) if self.motion else 1-car.tires
        return wear*(1.0 if self.race_type=='superspeedway' else 3.6)

    def lap_time(self, car):
        pace = MODES[car.mode][0]
        pack = self.race_type == 'superspeedway'
        late = max(0,1-(self.laps-car.progress)/max(3,self.laps*.15))
        return max(10, self.base_lap + (80 - car.rating) * (.018 if pack else .075) + pace
                   + self.tire_pace_penalty(car) + abs(car.handling) * .55
                   + car.lap_variation - car.race_form*.055 - car.race_luck*.025*late
                   - (car.clutch-85)*self.profile['clutch_weight']*.06*late)

    def update_race_randomness(self, active):
        """Seeded changes in runs and form happen on simulation time, not frames.

        The regular simulator's score-space noise is translated to bounded pace
        changes here, rather than applying its final-order shuffle to live cars.
        """
        if self.time + 1e-9 < self.next_draft_update:
            return
        self.next_draft_update += 6.0
        if self.caution_remaining or self.checkered:
            return
        scale = self.profile['pace_noise'] * (.7+self.track.chaos)
        for lane in (0,1):
            self.draft_runs[lane] = max(-.65,min(.65,
                self.draft_runs[lane]*.65+self.rng.gauss(0,scale*.09)))
        for car in active:
            if car.pit_remaining or car.delay:
                continue
            car.race_form = (self.profile['race_day_reversion']*car.race_form +
                            self.rng.gauss(0,self.profile['race_day_stage_sigma']*.4))
            car.momentum = max(-1.5,min(1.5,car.momentum*.5+self.rng.gauss(0,scale*.12)))
            if self.race_type == 'superspeedway' and self.rng.random()<.16:
                car.draft_lane = 1-car.draft_lane

    def running_speeds(self, active):
        """Compute the whole field from one pre-step state; never teleport cars.

        Draft assistance depends on connected lines. Track-specific groove
        profiles reward usable racing lines independently of road width.
        """
        if self.motion and not self.caution_remaining:
            return self.motion.speeds(self,active)
        on_track = [c for c in active if not c.pit_remaining and not c.delay]
        on_track_ids={c.id for c in on_track}
        times = {c.id: self.lap_time(c) for c in active}
        speeds = {}
        inside=self.traffic['inside_sign']
        channels=lane_centers(self.traffic)
        outer=min(channels,key=lambda lane:lane*inside)
        inner=max(channels,key=lambda lane:lane*inside)
        def position_of(lateral):
            return max(0,min(1,(lateral-inner)/(outer-inner)))
        def curve(progress):
            position=(progress%1)*128;index=int(position);fraction=position-index
            values=self.traffic['curve_profile']
            return values[index]*(1-fraction)+values[(index+1)%128]*fraction
        def line_effect(car,lateral):
            corner=curve(car.progress)
            exit_run=max(0,curve(car.progress-.055)-corner)
            return groove_effect(self.grooves,position_of(lateral),corner,exit_run)
        def support(car,lateral):
            # Distances are compared in seconds of track time, so the draft
            # window scales with lap duration instead of arbitrary map pixels.
            window=self.base_lap*.065
            front=[];back=[];wake=0.0
            for other in on_track:
                if other is car:continue
                ahead=(other.progress-car.progress)%1*self.base_lap
                behind=(car.progress-other.progress)%1*self.base_lap
                sideways=abs(other.lateral-lateral)
                if sideways>self.traffic['width']*1.15:
                    if 0<ahead<window*1.4:
                        wake=max(wake,.3*math.exp(-ahead/window)*max(0,1-sideways/(self.traffic['width']*3)))
                    continue
                if 0<ahead<window:front.append(ahead)
                if 0<behind<window:back.append(behind)
            pull=min(1.25,sum(math.exp(-g/(window*.65)) for g in sorted(front)[:3]))
            push=min(1,sum(math.exp(-g/(window*.65)) for g in sorted(back)[:2]))
            connected=len(front)+len(back)
            gain=min(1.55,1.05*pull+.28*push+.03*min(connected,4)) if connected else -.45
            wave=self.draft_runs[0 if position_of(lateral)<=.5 else 1]
            return gain+wake+wave*.35+car.momentum*.18,connected,min(front) if front else None
        for car in active:
            lap = times[car.id]
            previous_gain=car.draft_gain+car.line_gain
            car.line_gain=line_effect(car,car.lateral)
            corner=curve(car.progress)
            car.track_section='Corner exit' if curve(car.progress-.055)-corner>.2 else 'Corner' if corner>.35 else 'Straight'
            car.draft_gain=0;car.draft_support=0;car.headway=None
            if self.race_type == 'superspeedway' and car.id in on_track_ids:
                car.draft_gain,car.draft_support,car.headway=support(car,car.lateral)
                elapsed=max(0,self.time-car.last_run_update)
                car.last_run_update=self.time
                window=self.base_lap*.065
                target_run=.65*math.sin(math.pi*min(1,car.headway/window)) if car.headway is not None else 0
                # Build a suction run in the wake, then retain it briefly after
                # pulling out. This creates passes rather than instant speed loss
                # the moment a car leaves its drafting line.
                response=3.5 if target_run>car.draft_run else 7.0
                car.draft_run+=(target_run-car.draft_run)*(1-math.exp(-elapsed/response))
                car.draft_gain=min(2.1,car.draft_gain+car.draft_run)
                # Prefer useful, connected lines, but leave room for an outside
                # run. The collision solver chooses only a safe adjacent move.
                if self.time>=car.next_line_evaluation:
                    options=[]
                    for lane in channels:
                        gain,_,_=support(car,lane)
                        preference=.07 if (position_of(lane)<=.5)==(car.draft_lane==0) else 0
                        score=gain+line_effect(car,lane)+preference-.035*abs(lane-car.lateral)
                        options.append((score,lane))
                    car.preferred_lane=max(options,key=lambda item:item[0])[1]
                    car.next_line_evaluation=self.time+.75
            else:
                # A groove is the corner portion of a complete racing line.
                # Set up wide on the straight, turn in ahead of the bend and
                # track outward after it. Traffic may require another groove.
                position=racing_position(self.grooves,car.grid-1,car.progress,curve)
                car.preferred_lane=inner+(outer-inner)*position
                ahead=[(other.progress-car.progress)%1*self.base_lap for other in on_track
                       if other is not car and abs(other.lateral-car.lateral)<self.traffic['width']+self.traffic['clearance']]
                car.headway=min(ahead) if ahead else None
            gain=car.draft_gain+car.line_gain
            car.run_trend=.9*car.run_trend+.1*(gain-previous_gain)/self.step_seconds
            car.free_pace=max(10,lap-gain)
            speeds[car.id] = 1 / car.free_pace
        return speeds

    def burn(self, car):
        return MODES[car.mode][1]

    def pit_loss(self, car, plan):
        if self.motion:
            cfg=self.motion.config
            span=(cfg['green_pit_merge_fraction']-self.traffic['pit_entry'])%1
            apron=(cfg['green_pit_merge_fraction']-self.traffic['pit_exit'])%1*cfg['track_length_m']
            accel=cfg['pit_exit_acceleration_mps2'];speed=cfg['pit_lane_speed_mps']
            return (cfg['pit_road_distance_m']/speed+
                (math.sqrt(speed*speed+2*accel*apron)-speed)/accel+
                self.green_pit_service_time(car,plan)-span*self.base_lap)
        tires = {'four': 12.0, 'two': 7.0, 'none': 0.0}[plan['tires']]
        fuel = max(0, plan['fuel'] - car.fuel) * .42
        return 18.0 + max(tires, fuel) + (100 - car.pit_crew) * .045 + (1.5 if plan['adjust'] != 'none' else 0)

    def command(self, action, body):
        if self.finished:
            raise ValueError('This race is complete. Start another race.')
        car = self.player
        if action == 'test-caution':
            if not self.motion:raise ValueError('Test cautions are available in the Charlotte prototype.')
            if self.caution_remaining or self.checkered:raise ValueError('Test cautions require green-flag racing.')
            self.begin_caution('Race-control test caution.')
        elif action == 'choose':
            lane=body.get('lane')
            if lane not in {'inside','outside','auto'}:raise ValueError('Choose inside, outside or auto.')
            if not self.caution_remaining or car.retired or car.finish_time is not None:
                raise ValueError('Restart lane choices are available during cautions.')
            if car.restart_lane is not None:raise ValueError('Your restart lane is already locked at the choose line.')
            car.restart_preference=lane
            self.event('Restart preference',f'{car.name}: {lane}. The choice locks at the line on the final caution lap.')
        elif action == 'mode':
            mode = body.get('mode')
            if mode not in MODES:
                raise ValueError('Unknown driving instruction.')
            if car.retired or car.finish_time is not None:
                raise ValueError('Your driver is no longer racing.')
            car.mode = mode
            self.event('Radio', f'{car.name}: {mode.replace("tires", "conserve tires").replace("fuel", "save fuel")} pace confirmed.')
        elif action == 'pit':
            if self.caution_remaining and self.caution_phase not in {'collecting','pit_open'}:
                raise ValueError('Pit road is closed until the restart.')
            if car.retired or car.finish_time is not None or car.pit_remaining or self.checkered:
                raise ValueError('Pit calls are unavailable for this car right now.')
            tires, fuel, adjust = body.get('tires'), body.get('fuel'), body.get('adjust')
            if tires not in {'four', 'two', 'none'} or adjust not in {'none', 'tighten', 'loosen'}:
                raise ValueError('Choose valid pit service and handling options.')
            if type(fuel) not in (int, float) or not math.isfinite(fuel) or not 0 <= fuel <= self.capacity:
                raise ValueError(f'Fuel target must be between 0 and {self.capacity:g} laps.')
            car.pit_plan = dict(tires=tires, fuel=float(fuel), adjust=adjust)
            self.event('Pit call', 'Stop queued for pit entry after the field collects and pit road opens.' if self.caution_remaining
                else ('Box at pit entry.' if self.motion else 'Box at the next start/finish crossing.')+
                    ' Fuel is a target tank level; existing fuel is kept.')
        elif action == 'cancel-pit':
            if car.pit_remaining:
                raise ValueError('The stop has already started.')
            car.pit_plan = None
            self.event('Pit call', 'Stay out. Queued stop cancelled.')
        else:
            raise ValueError('Unknown race command.')

    def ai_strategy(self, car):
        remaining = max(0, self.laps - car.progress)
        if self.checkered or car.pit_plan or (self.caution_remaining and self.caution_phase!='pit_open'):
            return
        # AI has the same capacity, service costs, and pace tradeoffs as the player.
        car.mode = 'push' if remaining < 4 and car.tires > .3 else 'balanced'
        if remaining <= car.fuel / .78 - .5 and remaining > car.fuel - .4:
            car.mode = 'fuel'
        should_pit = car.fuel < 2.0 or (car.tires < .36 and remaining > 7)
        should_pit |= (self.caution_phase=='pit_open' and
                       (car.tires < (0.65 if self.motion else .9) or
                        car.fuel < self.capacity*(.55 if self.motion else 16/22)) and remaining>5)
        if should_pit and remaining > car.fuel / self.burn(car) - .3:
            car.pit_plan = dict(tires='four', fuel=min(self.capacity, remaining + 1.5),
                adjust='loosen' if car.handling > .15 else 'tighten' if car.handling < -.15 else 'none')
        elif should_pit and car.tires < .36 and remaining > 7:
            car.pit_plan = dict(tires='four', fuel=min(self.capacity, remaining + 1.5), adjust='none')

    def advance(self, seconds, until_event=False):
        if type(seconds) not in (int, float) or not math.isfinite(seconds) or not 0 < seconds <= 180:
            raise ValueError('Advance between 0 and 180 seconds.')
        self.pending_seconds += seconds
        count = int((self.pending_seconds + 1e-9) / self.step_seconds)
        self.pending_seconds -= count * self.step_seconds
        serial = self.event_serial
        for index in range(count):
            if self.finished:
                break
            self._step()
            if until_event and self.event_serial != serial:
                # Event seeking consumes only time actually simulated.
                self.pending_seconds = 0
                break

    def _step(self):
        dt = self.step_seconds
        self.time += dt
        self.update_caution()
        active = [c for c in self.cars if not c.retired and c.finish_time is None]
        if not active:
            self.finished = True
            self.event('Race complete', 'Final classification is ready.')
            return
        leader_progress = max(c.progress for c in self.cars if not c.retired)
        for car in active:
            if car.id != self.player_id and not car.pit_remaining:
                self.ai_strategy(car)
        self.update_race_randomness(active)
        old_speed={c.id:c.speed_mps for c in active}
        for car in active:car.motion_step=False
        speeds = self.running_speeds(active)
        if self.caution_remaining:
            speeds=self.caution_speeds(active)
        old_lateral={c.id:c.lateral for c in active}
        speeds.update(constrain_traffic(active,speeds,dt,self.traffic,
            self.race_type=='superspeedway',formation=bool(self.caution_remaining),
            continuous=self.motion.config if self.motion and not self.caution_remaining else None,
            deficits=self.formation_deficits if self.caution_remaining else None))
        if self.caution_remaining:self.guard_caution_order(active,speeds)
        for car in active:
            speed=speeds[car.id]
            car.actual_pace=1/speed if speed>0 and not car.delay and not car.pit_remaining else None
            car.traffic_limited=car.actual_pace is not None and car.actual_pace>car.free_pace+.15
            if self.motion:
                if not car.motion_step:
                    car.path_scale=self.motion.path_scale(car.progress,car.lateral)
                if not car.pit_remaining and not car.delay:
                    side_m=(car.lateral-old_lateral[car.id])/(2*self.motion.limit)*self.motion.config['usable_width_m']
                    achieved=math.hypot(speed*self.motion.config['track_length_m']*car.path_scale,side_m/dt)
                    car.brake=max(car.brake,min(1,max(0,car.speed_mps-achieved)/dt/self.motion.config['braking_mps2']))
                    if car.traffic_limited:car.throttle=0
                    car.speed_mps=achieved
                    car.path_distance_m+=achieved*dt
                    if self.caution_remaining:
                        car.target_speed_mps=achieved
                        car.throttle=.3;car.brake=0
                        car.banking_deg=self.motion.config['straight_banking_deg']+(self.motion.config['corner_banking_deg']-self.motion.config['straight_banking_deg'])*self.motion.corner_weight(car.progress)
                elif not car.green_pit_phase:
                    car.speed_mps=0;car.throttle=0;car.brake=1
                car.acceleration_mps2=(car.speed_mps-old_speed[car.id])/dt
                car.last_motion_update=self.time
        def crossing_time(car):
            gap = (leader_progress - car.progress) % 1
            speed = speeds[car.id]
            return (math.floor(car.progress) + 1 - car.progress) / speed if speed else math.inf

        # Resolve crossings chronologically so processing/grid order cannot decide
        # a close finish, or give a lapped car the flag before the winner crosses.
        for car in sorted(active, key=crossing_time):
            if car.retired:
                continue
            if car.green_pit_phase:
                self.advance_green_pit(car,dt)
                continue
            if car.caution_pit:
                self.advance_caution_pit(car,dt)
                continue
            if car.pit_remaining:
                car.pit_remaining = max(0, car.pit_remaining - dt)
                if not car.pit_remaining:
                    self.apply_service(car)
                    car.service = None
                    if self.caution_remaining:self.queue_caution_rejoin(car)
                    self.event('Pit exit', f'{car.name} rejoins after stop {car.stops}.')
                continue
            if car.delay:
                car.delay = max(0, car.delay - dt)
                continue
            speed = speeds[car.id]
            distance = dt * speed
            previous = car.progress
            car.progress += distance
            if self.caution_phase=='pit_open' and car.pit_plan:
                entry=self.caution_pit_markers.get(car.id,math.inf)
                if previous<entry<=car.progress:
                    entry_time=self.time-(car.progress-entry)/speed
                    self.record_crossing(car,previous,entry,speed,entry_time)
                    self.start_caution_pit(car,entry)
                    self.advance_caution_pit(car,self.time-entry_time)
                    continue
            if self.motion and not self.caution_remaining and not self.checkered and car.pit_plan:
                entry=math.floor(previous-self.traffic['pit_entry'])+1+self.traffic['pit_entry']
                if previous<entry<=car.progress:
                    entry_time=self.time-(car.progress-entry)/speed
                    self.record_crossing(car,previous,entry,speed,entry_time)
                    self.start_green_pit(car,entry)
                    self.advance_green_pit(car,self.time-entry_time)
                    continue
            car.fuel = max(0, car.fuel - distance * self.burn(car) * (.5 if self.caution_remaining else 1))
            car.tires = max(0, car.tires - distance * self.wear * MODES[car.mode][2]
                            * (.15 if self.caution_remaining else 1))
            if car.id == self.player_id and car.fuel < 2.2 and not car.low_fuel_warned:
                car.low_fuel_warned = True
                self.event('Fuel warning', f'{car.name}: low fuel. Check range and pit before running dry.')
            old_lap = math.floor(previous)
            new_lap = math.floor(car.progress)
            if new_lap > old_lap:
                crossing = self.record_crossing(car,previous,car.progress,speed)
                # Crossing times are interpolated within the integration step;
                # timing is interpolated within the chosen physics step.
                if new_lap == 0:
                    continue
                car.tire_age += 1
                car.lap_variation = self.rng.gauss(0,
                    self.profile['pace_noise']*(.7+self.track.chaos)*(.025+(100-car.consistency)*.0007))
                # After the leader takes the flag, other cars finish on their next crossing.
                if car.progress >= self.laps or self.checkered:
                    car.finish_time = crossing
                    car.progress = float(new_lap)
                    car.pit_plan = None
                    if not self.checkered:
                        self.checkered = True
                        self.caution_remaining = 0
                        self.event('Checkered flag', f'{car.name} wins at {self.track.name}!')
                    continue
                if car.pit_plan and not self.caution_remaining and not self.motion:
                    car.progress = float(new_lap)
                    car.service, car.pit_plan = car.pit_plan, None
                    car.pit_total = self.pit_loss(car, car.service)
                    car.pit_remaining = car.pit_total
                    car.stops += 1
                    self.event('Pit entry', f'{car.name}: {car.service["tires"]} tires, target {car.service["fuel"]:.0f} laps of fuel.')
                    continue
            if car.fuel <= 0:
                car.retired = 'Out of fuel'
                car.pit_plan = None
                self.event('Retirement', f'{car.name} runs out of fuel.')
                continue
            if not self.caution_remaining and not self.checkered:
                p = self.profile
                race_risk = min(.9,p['dnf_base']+p['dnf_chaos']*self.track.chaos+
                    p['dnf_rel']*(100-car.reliability)/100*self.track.reliability_mult+
                    p['dnf_cons']*(100-car.consistency)/100)
                risk = -math.log1p(-race_risk)/(self.laps*self.base_lap)*MODES[car.mode][3]
                if self.rng.random() < risk * dt:
                    car.retired = 'Incident'
                    car.delay = self.rng.uniform(3, 8)
                    if self.race_type == 'superspeedway':
                        nearby = [other for other in active if other is not car and not other.retired
                                  and not other.pit_remaining and abs(other.progress-car.progress)<.025]
                        self.rng.shuffle(nearby)
                        for other in nearby[:self.rng.randint(1,3)]:
                            other.retired = 'Collected in incident' if self.rng.random()<.4 else None
                            other.delay = self.rng.uniform(2,6)
                            self.event('Pack incident',f'{other.name} is caught in the incident; {"out of the race" if other.retired else "continues after a delay"}.')
                    self.begin_caution(f'{car.name} is out after an incident.')
        # Background debris cautions keep strategy dynamic even in a clean field.
        if not self.caution_remaining and not self.checkered and leader_progress < self.laps - 2:
            if self.rng.random() < dt / (self.base_lap * 65) * (0.5 + self.track.chaos):
                self.begin_caution('Debris on track.')
        for c in self.cars:
            self.timing_history[c.id].append((c.progress,self.time))
            if self.motion:self.motion_history[c.id].append((self.time,c.progress,c.lateral))
        if all(c.retired or c.finish_time is not None for c in self.cars):
            self.finished = True
            self.event('Race complete', 'Final classification is ready.')

    def record_crossing(self,car,previous,current,speed,at_time=None):
        self.note_caution_crossing(car,previous,current)
        line=math.floor(current)
        if line<=math.floor(previous) or speed<=0:return None
        crossing=(self.time if at_time is None else at_time)-(current-line)/speed
        if line>0 and car.lap_started is not None:
            car.previous_lap=car.last_lap
            car.last_lap=crossing-car.lap_started
        car.lap_started=crossing
        self.timing_history[car.id].append((float(line),crossing))
        return crossing

    def measured_gap(self,ahead,car):
        if ahead is car:return 0.0
        laps=max(0,math.floor(ahead.progress-car.progress))
        target=car.progress+laps
        history=self.timing_history[ahead.id]
        if not history or target<history[0][0]-1e-9:return None
        for i in range(1,len(history)):
            p0,t0=history[i-1];p1,t1=history[i]
            if p0-1e-9<=target<=p1+1e-9:
                time=t0+(target-p0)/(p1-p0)*(t1-t0) if p1>p0 else t0
                return max(0,self.time-time)
        return None

    def advice(self):
        c = self.player
        if c.retired:
            return [dict(level='danger', title=c.retired, text='Your race is over. Watch the field finish or start another race.')]
        if c.finish_time is not None:
            return [dict(level='good', title='Checkered flag', text='Your driver has finished. Final classification settles when the field finishes.')]
        remaining = max(0, self.laps - c.progress)
        fuel_laps = c.fuel / self.burn(c)
        advice = []
        if c.pit_remaining:
            if c.green_pit_phase:
                descriptions={'road':'Driving along pit road.',
                    'service':'Stopped for tires, fuel and adjustments.',
                    'exit':'Accelerating along the low apron toward the backstretch merge.'}
                return [dict(level='info',title='Green-flag pit stop',text=descriptions[c.green_pit_phase])]
            if c.caution_pit:
                return [dict(level='info',title='On pit road',text='Driving through the caution pit visit. Rejoin before the double-file formation laps.')]
            return [dict(level='info', title='Service in progress', text=f'Rejoin in {c.pit_remaining:.1f} seconds.')]
        if fuel_laps < 2.2 and remaining > fuel_laps:
            advice.append(dict(level='danger', title='Box this lap', text=f'Only {fuel_laps:.1f} laps of fuel remain. Queue a stop before the next crossing.'))
        elif remaining > fuel_laps and remaining <= c.fuel / MODES['fuel'][1] - .3:
            advice.append(dict(level='good', title='Fuel saving can reach the finish',
                text=f'Save fuel projects {c.fuel / .78:.1f} laps of range for {remaining:.1f} to go; pace costs about 0.65 s/lap versus balanced.'))
        elif remaining > fuel_laps:
            advice.append(dict(level='info', title='Another fuel stop is needed',
                text=f'{remaining:.1f} laps to go; current range {fuel_laps:.1f}. Pit within {max(0, fuel_laps - 1):.1f} laps for a safety margin.'))
        else:
            advice.append(dict(level='good', title='Fuel reaches the finish', text=f'Projected margin: {fuel_laps - remaining:.1f} laps at your current pace.'))
        tire_cost = self.tire_pace_penalty(c) if self.motion else (1-c.tires)*3.6
        recovery = tire_cost * remaining
        pit_loss = self.pit_loss(c, dict(tires='four', fuel=min(self.capacity, remaining + 1), adjust='none'))
        if self.caution_phase=='collecting':
            advice.append(dict(level='info',title='Collecting under caution',
                text='Pit road is closed until every running car is single file. Queue service now; entry will begin with the leader once the field is ready.'))
        elif self.caution_phase=='pit_open' and c.tires < .8 and remaining > 5:
            advice.append(dict(level='good', title='Caution pit opportunity', text='The field is slower. Fresh tires may pay off, but cars staying out will gain track position.'))
        elif c.tires < .7:
            advice.append(dict(level='warning', title='Tire window',
                text=f'Wear costs about {tire_cost:.1f} s/lap. Fresh tires could recover ~{recovery:.0f} s over the remaining laps versus ~{pit_loss:.0f} s green-flag pit loss. Traffic and cautions can change this.'))
        if abs(c.handling) > .25:
            advice.append(dict(level='info', title='Driver feedback', text=(
                'Tight through the corner. Try loosening the car at the next stop.' if c.handling > 0 else
                'Loose on corner exit. Try tightening the car at the next stop.')))
        if remaining < 5 and fuel_laps > remaining * 1.15 and c.tires > .35:
            advice.append(dict(level='good', title='You can push', text='Fuel and tires support a faster finish. Pushing adds wear and incident risk.'))
        return advice

    def snapshot(self):
        order = self.order()
        leader = order[0]
        rows = []
        for i, c in enumerate(order):
            gap = max(0, leader.progress - c.progress)
            laps_down=int(gap)
            if self.caution_remaining:
                # Formation can temporarily stretch across start/finish or
                # pit road. Preserve the lap status frozen at the yellow.
                laps_down=max(0,self.formation_deficits.get(c.id,laps_down)-
                    self.formation_deficits.get(leader.id,0))
            ahead = max(0, order[i - 1].progress - c.progress) if i else 0
            gap_seconds = self.measured_gap(leader,c)
            interval_seconds = self.measured_gap(order[i-1],c) if i else 0
            if c.finish_time is not None and leader.finish_time is not None and gap < 1:
                gap_seconds = max(0, c.finish_time - leader.finish_time)
            if i and c.finish_time is not None and order[i - 1].finish_time is not None and ahead < 1:
                interval_seconds = max(0, c.finish_time - order[i - 1].finish_time)
            rows.append(dict(id=c.id, name=c.name, number=c.number, team=c.team, color=c.color,
                position=i + 1, grid=c.grid, progress=c.progress, fuel=round(c.fuel, 2),
                fuel_laps=round(c.fuel / self.burn(c), 1), tires=round(c.tires * 100, 1),
                tire_age=c.tire_age, last_lap=round(c.last_lap, 2) if c.last_lap else None,
                lap_started=c.lap_started, previous_lap=round(c.previous_lap, 2) if c.previous_lap else None,
                draft_lane=c.draft_lane,
                lateral=c.lateral,
                restart_preference=c.restart_preference,restart_lane=c.restart_lane,
                restart_row=c.restart_row+1 if c.restart_row is not None else None,
                motion_frames=list(self.motion_history[c.id]) if self.motion else None,
                telemetry=dict(pace=round(c.actual_pace,2) if c.actual_pace is not None else None,
                    draft_gain=round(c.draft_gain,2),line_gain=round(c.line_gain,2),
                    groove_profile=self.grooves['name'],
                    groove=groove_status(self.grooves,lane_position(self.traffic,c.lateral)),
                    speed_mph=round(c.speed_mps*2.236936,1) if self.motion else None,
                    target_speed_mph=round(c.target_speed_mps*2.236936,1) if self.motion else None,
                    acceleration=round(c.acceleration_mps2,2) if self.motion else None,
                    arc_cost_pct=round((c.path_scale-1)*100,2) if self.motion else None,
                    throttle=round(c.throttle*100) if self.motion else None,
                    brake=round(c.brake*100) if self.motion else None,
                    banking=round(c.banking_deg,1) if self.motion else None,
                    line_plan=('Low' if c.corner_line<.3 else 'High' if c.corner_line>.7 else 'Middle')
                        if self.motion and c.corner_line is not None else None,
                    path_distance_m=round(c.path_distance_m,2) if self.motion else None,
                    support=c.draft_support,headway=round(c.headway,2) if c.headway is not None else None,
                    traffic_limited=c.traffic_limited,run_trend=round(c.run_trend,3),section=c.track_section,
                    lane='Inside' if lane_position(self.traffic,c.lateral)<.25 else
                         'Outside' if lane_position(self.traffic,c.lateral)>.75 else 'Middle'),
                gap=round(gap_seconds, 2) if gap_seconds is not None else None,
                interval=round(interval_seconds, 2) if interval_seconds is not None else None,
                laps_down=laps_down, mode=c.mode, stops=c.stops, pit_remaining=round(c.pit_remaining, 1),
                caution_pit=c.caution_pit,
                green_pit_route=c.green_pit_route,pit_phase=c.green_pit_phase,
                pit_entry_lateral=c.pit_entry_lateral,
                pit_entry_progress=c.pit_start_progress if c.green_pit_route or c.caution_pit or c.pit_distance_done>0 else None,
                pit_lane_exit_progress=c.pit_start_progress+c.pit_distance_span,
                pit_exit_progress=(c.green_pit_merge_progress if c.green_pit_route else
                    c.pit_start_progress+c.pit_distance_span) if c.green_pit_route or c.caution_pit or c.pit_distance_done>0 else None,
                pit_timing_fraction=self.traffic['pit_finish'],
                pit_fraction=self.pit_route_fraction(c) if c.caution_pit or c.green_pit_phase in {'road','service'} else
                    None if c.green_pit_phase=='exit' else
                    1 - c.pit_remaining / c.pit_total if c.pit_remaining else None,
                pit_plan=c.pit_plan, retired=c.retired, finished=c.finish_time is not None,
                handling='Tight' if c.handling > .15 else 'Loose' if c.handling < -.15 else 'Neutral'))
        return dict(revision=self.revision, seed=self.seed, series_id=self.series_id,
            pit_exit_route=dict(exit_fraction=self.traffic['pit_exit'],
                merge_fraction=self.motion.config['green_pit_merge_fraction'],
                apron_lateral=self.traffic['inside_sign']*(self.traffic['track_width']/2+6),
                merge_lateral=self.traffic['inside_sign']*self.motion.limit) if self.motion else None,
            car_dimensions={k:self.traffic[k] for k in ('length','width','clearance')},
            time=round(self.time, 2), laps=self.laps, fuel_capacity=self.capacity,
            charlotte_prototype=bool(self.motion),field_size=len(self.cars),
            lap=min(self.laps, max(1, math.floor(leader.progress) + 1)),
            track=self.track.name, track_id=self.track.id, player_id=self.player_id, caution=bool(self.caution_remaining),
            race_type=self.race_type,
            caution_remaining=round(self.caution_remaining, 1), cautions=self.cautions,
            caution_phase=self.caution_phase,caution_laps_remaining=int(self.caution_remaining),
            caution_laps=self.caution_laps,caution_end=getattr(self,'caution_end',None),
            restart_counts={side:len(queue) for side,queue in getattr(self,'restart_queues',{'inside':[],'outside':[]}).items()},
            caution_order=list(getattr(self,'caution_order',[])) if self.caution_remaining else [],
            finished=self.finished, checkered=self.checkered, cars=rows,
            advice=self.advice(), events=self.events, base_lap=self.base_lap,
            gap_note='Intervals use recorded passage times at the same track position. A dash means timing history is not available yet.')
