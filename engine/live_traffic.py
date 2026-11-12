"""Conservative traffic boxes in track-distance/lateral coordinates.

Cars can pass when their widths clear each other. Lane changes reserve the
swept corridor, and followers are limited by the car ahead's proposed movement.
The same normalized distance handles traffic across the start/finish boundary.
"""
import json
import math
from bisect import bisect_right
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def traffic_geometry(track_id):
    settings = json.loads((ROOT/'flask_ui/static/car_appearance.json').read_text(encoding='utf-8'))
    length, width, clearance = (settings[k] for k in ('length','width','clearance'))
    if any(type(v) not in (int,float) or not math.isfinite(v) for v in (length,width,clearance)):
        raise ValueError('Car dimensions must be finite numbers.')
    if not 6 <= length <= 24 or not 3 <= width <= 10 or not .5 <= clearance <= 4:
        raise ValueError('Car appearance dimensions are outside supported bounds.')
    path = ROOT/'flask_ui/static/track_maps'/f'{track_id}.json'
    track_length, track_width = 1314.0,46.0
    inside_sign=-1
    # Schematic oval: two 280-unit straights and two radius-120 turns,
    # starting halfway along the bottom straight, matching the SVG fallback.
    track_length=560+240*math.pi
    arc=120*math.pi
    def fallback_corner(fraction):
        distance=(fraction%1)*track_length
        return 140<distance<140+arc or 420+arc<distance<420+2*arc
    curve_profile=[sum(fallback_corner(i/128+j*.0045) for j in range(-4,5))/9 for i in range(128)]
    pit_entry,pit_exit,pit_finish=0.0,.15,.5
    if path.is_file():
        data = json.loads(path.read_text(encoding='utf-8'))
        track_length = sum(math.dist(a,b) for a,b in zip(data['racing_line'],data['racing_line'][1:]))
        track_width = data.get('track_width',26)
        line=data['racing_line']
        inside_sign=1 if sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(line,line[1:]))>0 else -1
        cumulative=[0.0]
        for a,b in zip(line,line[1:]):cumulative.append(cumulative[-1]+math.dist(a,b))
        def point(fraction):
            distance=(fraction%1)*cumulative[-1]
            index=min(len(line)-1,bisect_right(cumulative,distance))
            a,b=line[index-1],line[index];u=(distance-cumulative[index-1])/(cumulative[index]-cumulative[index-1])
            return (a[0]+u*(b[0]-a[0]),a[1]+u*(b[1]-a[1]))
        for i in range(128):
            a,b,c=point(i/128-.018),point(i/128),point(i/128+.018)
            v=(b[0]-a[0],b[1]-a[1]);w=(c[0]-b[0],c[1]-b[1])
            angle=abs(math.atan2(v[0]*w[1]-v[1]*w[0],v[0]*w[0]+v[1]*w[1]))
            curve_profile[i]=min(1,angle/.4)
        def nearest_fraction(point,points):
            lengths=[0.0]
            for a,b in zip(points,points[1:]):lengths.append(lengths[-1]+math.dist(a,b))
            best=(math.inf,0)
            for i,(a,b) in enumerate(zip(points,points[1:])):
                dx,dy=b[0]-a[0],b[1]-a[1];size=dx*dx+dy*dy
                u=max(0,min(1,((point[0]-a[0])*dx+(point[1]-a[1])*dy)/size)) if size else 0
                distance=math.dist(point,(a[0]+u*dx,a[1]+u*dy))
                if distance<best[0]:best=(distance,(lengths[i]+u*math.sqrt(size))/lengths[-1])
            return best[1]
        pit=data['pit_lane']
        pit_entry=nearest_fraction(pit[0],data['racing_line'])
        pit_exit=nearest_fraction(pit[-1],data['racing_line'])
        pit_finish=nearest_fraction(data['racing_line'][0],pit)
    if track_width < 2*width+3*clearance:
        raise ValueError('The track is too narrow for two cars with the selected dimensions.')
    return dict(length=length,width=width,clearance=clearance,
                track_length=track_length,track_width=track_width,
                inside_sign=inside_sign,curve_profile=curve_profile,
                pit_entry=pit_entry,pit_exit=pit_exit,pit_finish=pit_finish)


def signed_gap(a,b):
    return (b-a+.5)%1-.5


def lane_centers(geometry):
    side=geometry['width']+geometry['clearance']
    limit=(geometry['track_width']-geometry['width'])/2-geometry['clearance']
    count=max(2,min(6,math.floor(2*limit/side)+1))
    return [-limit+2*limit*i/(count-1) for i in range(count)]


def lane_position(geometry,lateral):
    """Normalize across the usable road: 0 is inside, 1 is outside."""
    lanes=lane_centers(geometry)
    outside=-geometry.get('inside_sign',-1)
    low,high=sorted((lanes[0]*outside,lanes[-1]*outside))
    return max(0,min(1,(lateral*outside-low)/(high-low)))


def restart_lines(geometry):
    lanes=lane_centers(geometry)
    half=(lanes[1]-lanes[0])/2
    center=(lanes[0]+lanes[-1])/2
    return [center-half,center+half]


def constrain_traffic(cars,speeds,dt,geometry,pack=False,formation=False,continuous=None,deficits=None):
    active=sorted((c for c in cars if not c.retired and c.finish_time is None and not c.pit_remaining),
                  key=lambda c:(-c.progress,c.grid))
    total=geometry['track_length']
    bumper=(geometry['length']+geometry['clearance'])/total
    side=geometry['width']+geometry['clearance']
    lanes=lane_centers(geometry)
    low_lane,high_lane=lanes[0],lanes[-1]
    pitch=lanes[1]-lanes[0]
    old={c.id:c.lateral for c in active}
    movement={c.id:0 if c.delay else max(0,speeds[c.id]*dt) for c in active}

    def safe_change(car,target):
        low,high=sorted((old[car.id],target))
        for other in active:
            if other is car:
                continue
            # Reserve both the longitudinal box and the lane-change corridor.
            if abs(signed_gap(car.progress,other.progress)) < bumper-1e-9:
                peer_low,peer_high=sorted((old[other.id],other.lateral))
                if peer_low < high+side and peer_high > low-side:
                    return False
        return True

    for car in active:
        if continuous and not formation:
            desired=max(low_lane,min(high_lane,car.preferred_lane if car.preferred_lane is not None else car.lane_target))
            def headroom(lane):
                pace=speeds[car.id]
                for other in active:
                    if other is car or abs(other.lateral-lane)>=side:continue
                    gap=(other.progress-car.progress)%1
                    if gap<.06:pace=min(pace,speeds[other.id]+max(0,gap-bumper)/1.5)
                return pace-.00006*abs(lane-desired)/pitch
            # Traffic may hold a wider arc or create a passing line. Commit
            # only this step's swept corridor, not the entire future corner.
            candidates=[desired,old[car.id],max(low_lane,old[car.id]-pitch),min(high_lane,old[car.id]+pitch)]
            target=max(candidates,key=headroom)
            maximum=continuous['lateral_speed_px_s']*dt
            next_lateral=old[car.id]+max(-maximum,min(maximum,target-old[car.id]))
            car.lane_target=target
            if safe_change(car,next_lateral):car.lateral=next_lateral
            # Movement along the reference line spends the same physical
            # distance budget as lateral steering and the longer outside arc.
            if not car.delay and getattr(car,'motion_step',False) and getattr(car,'speed_mps',0)>0:
                side_m=(car.lateral-old[car.id])/(high_lane-low_lane)*continuous['usable_width_m']
                forward=math.sqrt(max(0,(car.speed_mps*dt)**2-side_m**2))
                budget=forward/(continuous['track_length_m']*car.path_scale)
                movement[car.id]=min(movement[car.id],budget)
            continue
        car.lane_cooldown=max(0,getattr(car,'lane_cooldown',0)-dt)
        # Keep an existing maneuver until it finishes; avoid frame-wise weaving.
        target=max(low_lane,min(high_lane,car.lane_target))
        if formation and getattr(car,'restart_lane',None) is None:
            # A lapped car or a pit returner may be waiting for its queue slot.
            # Let moving traffic steer around it rather than locking both cars
            # against the frozen-order limit. The order guard still prevents
            # passing the preceding car in the caution queue.
            def formation_room(lane):
                return min((max(0,(other.progress-car.progress)%1-bumper)
                            for other in active if other is not car and
                            abs(other.lateral-lane)<side and
                            (speeds[other.id]<speeds[car.id]*.2 or
                             deficits is not None and deficits.get(other.id)!=deficits.get(car.id))),default=1)
            next_target=old[car.id]+max(-6*dt,min(6*dt,target-old[car.id]))
            if car.progress<getattr(car,'formation_target',car.progress)-bumper*.3 and (
                    formation_room(target)<.025 or not safe_change(car,next_target)):
                # Evaluate the next steering step as well as the destination.
                # Two lapped cars can be beside each other at the same track
                # fraction; a clear distant lane is useless if reaching it
                # first requires steering through the other car.
                candidates=[lane for lane in (target,*lanes) if safe_change(
                    car,old[car.id]+max(-6*dt,min(6*dt,lane-old[car.id])))]
                if not candidates:candidates=[old[car.id]]
                target=max(candidates,key=lambda lane:(
                    min(.04,formation_room(lane)),-abs(lane-old[car.id])))
                car.formation_lane=target
        if abs(target-old[car.id])<.05 and not formation and not car.lane_cooldown:
            front=[other for other in active if other is not car and
                   0<(other.progress-car.progress)%1<.04 and abs(other.lateral-car.lateral)<side]
            blocked=any(speeds[other.id]<speeds[car.id] for other in front)
            preferred=getattr(car,'preferred_lane',None)
            if preferred is None:
                center=(low_lane+high_lane)/2
                preferred=center+(-pitch/2 if car.draft_lane%2==0 else pitch/2) if pack else center
            scores={}
            def score(lane):
                if lane in scores:return scores[lane]
                pace=speeds[car.id]
                for other in active:
                    if other is car or abs(other.lateral-lane)>=side:continue
                    gap=(other.progress-car.progress)%1
                    if gap<.06:
                        # Value usable headroom, not just a lane's nominal pace.
                        pace=min(pace,speeds[other.id]+max(0,gap-bumper)/1.2)
                # Preserve a gradient toward a distant racing-line target so
                # a car can approach it through several safe adjacent moves.
                preference=-.00012*abs(lane-preferred)/max(pitch,1)
                change_cost=.000025*abs(lane-old[car.id])/max(pitch,1)
                scores[lane]=pace+preference-change_cost
                return scores[lane]
            candidates=[lane for lane in lanes if abs(lane-old[car.id])<=pitch*1.1]
            current_score=score(target)
            if blocked or abs(preferred-target)>.1:
                for lane in sorted(candidates,key=score,reverse=True):
                    if abs(lane-target)>.1 and score(lane)>current_score+.00001 and safe_change(car,lane):
                        target=lane;car.lane_cooldown=2.5;break
        car.lane_target=target
        if abs(target-old[car.id])>.001:
            delta=max(-6*dt,min(6*dt,target-old[car.id]))
            next_lateral=max(low_lane,min(high_lane,old[car.id]+delta))
            if safe_change(car,next_lateral):car.lateral=next_lateral

    # Relax the simultaneous proposals. Swept widths also block cars while
    # they are partway through a change, so they cannot pass through a door.
    for _ in range(len(active)):
        changed=False
        for car in active:
            low,high=sorted((old[car.id],car.lateral))
            for other in active:
                if other is car:
                    continue
                olow,ohigh=sorted((old[other.id],other.lateral))
                if olow>=high+side or ohigh<=low-side:
                    continue
                gap=(other.progress-car.progress)%1
                if gap<1e-10:
                    if other.grid>car.grid:
                        continue
                if gap>=.1:
                    continue
                allowed=max(0,gap+movement[other.id]-bumper)
                if movement[car.id]>allowed+1e-12:
                    movement[car.id]=allowed
                    changed=True
        if not changed:
            break
    return {c.id:movement[c.id]/dt for c in active}
