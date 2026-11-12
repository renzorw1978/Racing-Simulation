"""Clean Charlotte runs for tuning; never changes a career or browser session."""
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from engine.live_race import LiveRace
from engine.world_factory import build_new_world
from engine.live_traffic import signed_gap


def analyze(seed,state):
    track=next(t for t in state.schedule if t and t.id=='charlotte')
    race=LiveRace(state,track,state.active_driver_ids()[0],20,seed)
    race.profile={**race.profile,**{key:0 for key in ['dnf_base','dnf_chaos','dnf_rel','dnf_cons']}}
    race.begin_caution=lambda message:None
    previous={};passes=0;choices=set();separations=0;states=set();speed_low=999;speed_high=0
    ranges={c.id:[999,-999] for c in race.cars}
    for _ in range(1200):
        race.advance(.25)
        for c in race.cars:
            ranges[c.id][0]=min(ranges[c.id][0],c.lateral)
            ranges[c.id][1]=max(ranges[c.id][1],c.lateral)
            if c.corner_line is not None:choices.add(c.corner_line)
            states.add(c.track_section)
            speed_low=min(speed_low,c.speed_mps*2.236936);speed_high=max(speed_high,c.speed_mps*2.236936)
        for i,a in enumerate(race.cars):
            for b in race.cars[i+1:]:
                key=(a.id,b.id);ahead=a.progress>b.progress
                if key in previous and previous[key]!=ahead and race.time>5:passes+=1
                previous[key]=ahead
                if abs(a.lateral-b.lateral)<race.traffic['width']+race.traffic['clearance']-1e-8:
                    gap=abs(signed_gap(a.progress,b.progress))*race.traffic['track_length']
                    if gap<race.traffic['length']+race.traffic['clearance']-1e-7:
                        raise AssertionError(f'Traffic overlap: {race.time} {a.grid} {b.grid} {gap}')
                separations+=1
    return dict(seed=seed,passes=passes,line_choices=sorted(choices),phases=sorted(states),
        speed_mph=[round(speed_low,1),round(speed_high,1)],lateral_ranges=[[round(v,2) for v in values] for values in ranges.values()],
        field_spread_s=round((max(c.progress for c in race.cars)-min(c.progress for c in race.cars))*race.base_lap,2),
        last_laps=[round(c.last_lap,2) if c.last_lap else None for c in race.cars],traffic_pair_checks=separations)


if __name__=='__main__':
    state=build_new_world().series_states['cup']
    results=[analyze(seed,state) for seed in [42,7,91]]
    dest=ROOT/'output/charlotte-racing-analysis.json'
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(results,indent=2)+'\n')
    print(json.dumps(results,indent=2))
