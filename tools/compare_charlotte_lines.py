"""Compare identical, isolated cars using forced low/high corner plans."""
from analyze_charlotte_racing import build_new_world,LiveRace


def compare(state,line):
    t=next(t for t in state.schedule if t and t.id=='charlotte')
    r=LiveRace(state,t,state.active_driver_ids()[0],40,42)
    c=r.player;r.cars=[c]
    r.lap_time=lambda car:30.5
    r.profile={**r.profile,**{k:0 for k in ['dnf_base','dnf_chaos','dnf_rel','dnf_cons','p_major_base','p_minor_base']}}
    r.begin_caution=lambda message:None
    c.progress=.14;c.speed_mps=78;c.lateral=r.motion.lateral(.9)
    c.corner_line=line;c.corner_key=(0,0);c.line_preference=line
    def force(race,car,active,key):car.corner_line=line;car.corner_key=key
    r.motion.choose_line=force
    checkpoints=[.30,.40,.435,.48,.53,.59];results={}
    for _ in range(100):
        before=c.progress;r.advance(.25)
        for checkpoint in checkpoints:
            if before<checkpoint<=c.progress:
                at=r.time-.25+(checkpoint-before)/(c.progress-before)*.25
                results[checkpoint]=(round(at,3),round(c.speed_mps*2.236936,2))
        if c.progress>.60:break
    return results


if __name__=='__main__':
    state=build_new_world().series_states['cup']
    print('station: (elapsed seconds, mph)')
    print('low',compare(state,.1));print('high',compare(state,.88))
