"""Charlotte racing prototype: flowing paths, banked corner limits and inertia.

This is a tunable strategy model, not a calibrated vehicle physics simulation.
Only Charlotte opts in. Timing still uses LiveRace's actual reference crossings.
"""
import json
import math
from pathlib import Path


def clamp(value,low,high):
    return max(low,min(high,value))


def smooth(value):
    value=clamp(value,0,1)
    return value*value*(3-2*value)


class CharlotteMotion:
    def __init__(self,geometry):
        self.config=json.loads((Path(__file__).resolve().parents[1]/'data/charlotte_racing.json').read_text())
        loss_scale=self.config.get('tire_pace_loss_scale',1.0)
        if type(loss_scale) not in (int,float) or not math.isfinite(loss_scale) or not 0<=loss_scale<=1:
            raise ValueError('Charlotte tire_pace_loss_scale must be between 0 and 1.')
        relief=self.config.get('late_tire_relief',0.0)
        if type(relief) not in (int,float) or not math.isfinite(relief) or not 0<=relief<=1:
            raise ValueError('Charlotte late_tire_relief must be between 0 and 1.')
        self.geometry=geometry
        self.limit=(geometry['track_width']-geometry['width'])/2-geometry['clearance']
        self.inside=geometry['inside_sign']

    def position(self,lateral):
        return clamp((1-lateral*self.inside/self.limit)/2,0,1)

    def lateral(self,position):
        return self.limit*self.inside*(1-2*position)

    def corner(self,progress):
        """Current/planned corner, keyed by lap and turn pair, not starting grid."""
        lap=math.floor(progress)
        for offset in [-1,0,1]:
            for index,(start,end) in enumerate(self.config['corners']):
                if progress<lap+offset+end+.07:
                    return (lap+offset,index),lap+offset+start,lap+offset+end
        raise AssertionError('No next Charlotte corner')

    def choose_line(self,race,car,active,key):
        options=[]
        for line in [.10,.50,.88]:
            cost=abs(line-car.line_preference)*.24+race.rng.uniform(-.09,.09)
            cost+=max(0,.65-car.tires)*(.9-line)*.25
            for other in active:
                if other is car or other.pit_remaining or other.delay:continue
                gap=(other.progress-car.progress)%1*race.base_lap
                other_line=other.corner_line if other.corner_key==key and other.corner_line is not None else other.line_preference
                if 0<gap<1.25 and abs(other_line-line)<.27:
                    cost+=(1-gap/1.25)*.35
            cost-=line*max(0,car.speed_mps-77)*.012
            options.append((cost,line))
        car.corner_line=min(options)[1]
        car.corner_key=key

    def target_position(self,progress,line):
        _,start,end=self.corner(progress)
        knots=[(start-.10,.92),(start-.04,.88),(start+.065,line),
               ((start+end)/2,line),(end-.045,line+.12*(1-line)),(end+.07,.92)]
        if progress<=knots[0][0]:return .92
        for (a,x),(b,y) in zip(knots,knots[1:]):
            if progress<=b:return x+(y-x)*smooth((progress-a)/(b-a))
        return .92

    def corner_weight(self,progress,line=.5):
        result=0.0
        for start,end in self.config['corners']:
            p=progress%1
            enter=smooth((p-start)/.045)
            # The wider exit arc can unwind sooner and build a straightaway run.
            exit_start=end-.055-.055*line
            leave=1-smooth((p-exit_start)/(end+.025-exit_start))
            result=max(result,enter*leave)
        return result

    def pace_wear(self,tires):
        """Flatten late-stint loss without ever making worn tires faster.

        Integrating smoothstep keeps loss and its slope continuous. After
        33--37% wear, only (1-relief) of the original marginal loss remains.
        Physical condition and pit decisions continue to use actual tires.
        """
        wear=1-tires
        scale=self.config.get('tire_pace_loss_scale',1.0)
        relief=self.config.get('late_tire_relief',0.0)
        x=clamp((wear-.33)/.04,0,1)
        integral=.04*(x**3-.5*x**4)+max(0,wear-.37)
        return scale*(wear-relief*integral)

    def corner_speed(self,position,tires=1.0,banking=None):
        cfg=self.config
        theta=math.radians(cfg['corner_banking_deg'] if banking is None else banking)
        # Scale pace loss, not the resource condition used for pit strategy.
        # With scale 1 and no relief, preserve the original calculation for replay.
        loss_scale=cfg.get('tire_pace_loss_scale',1.0)
        effective_tires=tires if loss_scale==1 and not cfg.get('late_tire_relief',0) else 1-self.pace_wear(tires)
        grip=cfg['grip']*(.90+.10*effective_tires)
        radius=cfg['inner_radius_m']+position*cfg['radius_gain_m']
        support=(math.sin(theta)+grip*math.cos(theta))/max(.15,math.cos(theta)-grip*math.sin(theta))
        return math.sqrt(9.81*radius*support)

    def path_scale(self,progress,lateral):
        position=self.position(lateral)
        radius=self.config['inner_radius_m']+.5*self.config['radius_gain_m']
        return 1+(position-.5)*self.config['radius_gain_m']/radius*self.corner_weight(progress)

    def speed_limit(self,progress,line,tires,scale):
        weight=self.corner_weight(progress,line)
        return ((1-weight)*self.config['straight_speed_mps']+weight*self.corner_speed(line,tires))*scale

    def speeds(self,race,active):
        cfg=self.config;result={}
        for car in active:
            car.motion_step=True
            if car.pit_remaining or car.delay:
                car.last_motion_update=race.time
                if not car.green_pit_phase:
                    car.speed_mps=0;car.throttle=0;car.brake=1
                result[car.id]=0
                continue
            key,start,end=self.corner(car.progress)
            if car.corner_key!=key and car.progress>=start-.10:
                self.choose_line(race,car,active,key)
            line=car.corner_line if car.corner_line is not None else car.line_preference
            car.preferred_lane=self.lateral(self.target_position(car.progress,line))
            car.track_section=('Corner entry' if car.progress<start+.065 else
                'Corner middle' if car.progress<end-.10 else 'Corner exit') if car.progress>=start-.10 else 'Straight setup'
            position=self.position(car.lateral)
            scale=clamp(race.base_lap/race.lap_time(car),.94,1.06)
            target=self.speed_limit(car.progress,position,car.tires,scale)
            # Look ahead in distance: brake in time for the upcoming arc.
            for i in range(1,11):
                distance=i*.01*cfg['track_length_m']
                ahead=car.progress+i*.01
                ahead_line=self.target_position(ahead,line)
                limit=self.speed_limit(ahead,ahead_line,car.tires,scale)
                target=min(target,math.sqrt(limit*limit+2*cfg['braking_mps2']*distance))
            if car.pit_plan and not race.caution_remaining and not race.checkered:
                entry_gap=(race.traffic['pit_entry']-car.progress)%1
                if entry_gap<.18:
                    car.preferred_lane=self.inside*self.limit
                    car.track_section='Pit entry approach'
                if entry_gap<.10:
                    target=min(target,math.sqrt(cfg['pit_lane_speed_mps']**2+
                        2*cfg['braking_mps2']*entry_gap*cfg['track_length_m']))
            elapsed=max(0,race.time-car.last_motion_update)
            car.target_speed_mps=target
            car.last_motion_update=race.time
            delta=target-car.speed_mps
            acceleration=clamp(delta/max(elapsed,.25),-cfg['braking_mps2'],
                cfg['acceleration_mps2']*max(.35,1-(car.speed_mps/(cfg['straight_speed_mps']*scale))**2))
            # Throttle includes effort spent balancing drag at steady speed;
            # zero acceleration on a straight does not mean zero throttle.
            drag=cfg['acceleration_mps2']*(car.speed_mps/(cfg['straight_speed_mps']*scale))**2
            car.throttle=clamp((acceleration+drag)/cfg['acceleration_mps2'],0,1) if acceleration>=0 else 0
            car.brake=clamp(-acceleration/cfg['braking_mps2'],0,1)
            car.speed_mps=max(0,car.speed_mps+acceleration*elapsed)
            car.path_scale=self.path_scale(car.progress,car.lateral)
            car.banking_deg=cfg['straight_banking_deg']+(cfg['corner_banking_deg']-cfg['straight_banking_deg'])*self.corner_weight(car.progress,line)
            car.line_gain=0;car.draft_gain=0;car.draft_support=0
            gaps=[(other.progress-car.progress)%1*race.base_lap for other in active if other is not car
                  and not other.pit_remaining and abs(other.lateral-car.lateral)<race.traffic['width']+race.traffic['clearance']]
            car.headway=min(gaps) if gaps else None
            car.free_pace=cfg['track_length_m']*car.path_scale/max(.01,car.speed_mps)
            result[car.id]=1/car.free_pace
        return result
