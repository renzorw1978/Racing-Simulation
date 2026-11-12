"""Charlotte green-flag pit travel, stationary service and apron acceleration."""
import math


class GreenPitMixin:
    def start_green_pit(self,car,entry):
        car.service,car.pit_plan=car.pit_plan,None
        car.green_pit_route=True;car.green_pit_phase='road'
        car.pit_entry_lateral=car.lateral
        car.pit_start_progress=entry
        car.pit_distance_span=(self.traffic['pit_exit']-self.traffic['pit_entry'])%1
        car.pit_distance_done=0;car.progress=entry;car.pit_serviced=False
        car.green_pit_merge_progress=entry+(
            self.motion.config['green_pit_merge_fraction']-self.traffic['pit_entry'])%1
        car.green_pit_service_remaining=self.green_pit_service_time(car,car.service)
        car.pit_remaining=1;car.stops+=1
        car.speed_mps=self.motion.config['pit_lane_speed_mps']
        self.event('Pit entry',f'{car.name} enters pit road under green.')

    def green_pit_service_time(self,car,plan):
        cfg=self.motion.config
        tires={'four':12.0,'two':7.0,'none':0.0}[plan['tires']]
        fuel=max(0,plan['fuel']-car.fuel)/self.capacity*cfg['pit_fuel_fill_seconds']
        return max(tires,fuel)+(100-car.pit_crew)*.045+(1.5 if plan['adjust']!='none' else 0)

    def advance_green_pit(self,car,dt):
        cfg=self.motion.config
        # Consume only the time to each phase boundary, preserving timing
        # when a browser update spans entry, the stall or the pit-road exit.
        while dt>1e-9 and car.green_pit_phase:
            if car.green_pit_phase=='service':
                used=min(dt,car.green_pit_service_remaining)
                car.green_pit_service_remaining-=used;dt-=used
                car.speed_mps=0;car.throttle=0;car.brake=1
                car.track_section='Pit service'
                car.acceleration_mps2=0
                if car.green_pit_service_remaining>1e-9:return
                self.apply_service(car);car.pit_serviced=True
                car.green_pit_phase='road'
                continue
            previous=car.progress
            road=car.green_pit_phase=='road'
            lane_exit=car.pit_start_progress+car.pit_distance_span
            if road:
                boundary=(car.pit_start_progress+car.pit_distance_span*.5
                    if not car.pit_serviced else lane_exit)
                speed=cfg['pit_lane_speed_mps']
                rate=car.pit_distance_span*speed/cfg['pit_road_distance_m']
                used=min(dt,max(0,boundary-previous)/rate)
                car.progress=min(boundary,previous+rate*used)
                car.speed_mps=speed;car.throttle=.25;car.brake=0
                car.track_section='Pit road';car.path_distance_m+=speed*used
                car.acceleration_mps2=0
            else:
                boundary=car.green_pit_merge_progress
                acceleration=cfg['pit_exit_acceleration_mps2']
                distance=max(0,boundary-previous)*cfg['track_length_m']
                used=min(dt,(math.sqrt(car.speed_mps**2+2*acceleration*distance)-car.speed_mps)/acceleration)
                travel=car.speed_mps*used+.5*acceleration*used*used
                car.progress=min(boundary,previous+travel/cfg['track_length_m'])
                car.speed_mps+=acceleration*used;car.throttle=1;car.brake=0
                car.track_section='Apron acceleration';car.path_distance_m+=travel
                car.acceleration_mps2=acceleration
                rate=(car.progress-previous)/used if used else 0
            dt-=used
            distance=car.progress-previous
            car.fuel=max(0,car.fuel-distance*self.burn(car)*.5)
            car.tires=max(0,car.tires-distance*self.wear*.15)
            car.pit_distance_done=min(car.pit_distance_span,car.progress-car.pit_start_progress)
            car.target_speed_mps=car.speed_mps
            car.last_motion_update=self.time-dt
            crossing=self.record_crossing(car,previous,car.progress,rate,self.time-dt)
            if crossing is not None:car.tire_age+=1
            if crossing is not None and (car.progress>=self.laps or self.checkered):
                car.finish_time=crossing;car.progress=float(math.floor(car.progress))
                car.green_pit_phase=None;car.pit_remaining=0;car.service=None
                if not self.checkered:
                    self.checkered=True;self.caution_remaining=0
                    self.event('Checkered flag',f'{car.name} wins at {self.track.name}!')
                return
            if car.progress<boundary-1e-9:return
            if road:
                car.green_pit_phase='service' if not car.pit_serviced else 'exit'
                continue
            merge=self.traffic['inside_sign']*self.motion.limit
            bumper=(self.traffic['length']+self.traffic['clearance'])/self.traffic['track_length']
            side=self.traffic['width']+self.traffic['clearance']
            if any(other is not car and not other.retired and other.finish_time is None and
                   not other.pit_remaining and abs(other.lateral-merge)<side and
                   abs((other.progress-car.progress+.5)%1-.5)<bumper+max(
                       0,other.speed_mps-car.speed_mps)/cfg['track_length_m']
                   for other in self.cars):
                car.speed_mps=0;car.throttle=0;car.brake=1
                return
            car.green_pit_phase=None;car.pit_remaining=0;car.service=None
            car.lateral=car.lane_target=merge;car.preferred_lane=merge
            car.last_motion_update=self.time
            if self.caution_remaining:self.queue_caution_rejoin(car)
            self.event('Pit exit',f'{car.name} rejoins from the bottom of the backstretch after stop {car.stops}.')
            return
