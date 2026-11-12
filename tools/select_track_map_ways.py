"""Propose outer oval OSM cycles for review, retaining selected IDs in JSON."""
import json
import math
from pathlib import Path
from collections import defaultdict

ROOT=Path(__file__).resolve().parents[1]


def meters(a,b):
    lat=(a['lat']+b['lat'])/2
    return 111320*math.hypot(a['lat']-b['lat'],(a['lon']-b['lon'])*math.cos(math.radians(lat)))


def cycles(ways,target):
    graph=defaultdict(list)
    for ident,way in ways.items():
        for node,sign in [(way['nodes'][0],1),(way['nodes'][-1],-1)]:graph[node].append(sign*ident)
    lengths={i:sum(meters(a,b) for a,b in zip(w['geometry'],w['geometry'][1:])) for i,w in ways.items()}
    results={}
    visits=0
    def search(start,node,path,seen,length):
        nonlocal visits
        visits+=1
        if visits>100000 or len(path)>24:return
        for ident in graph[node]:
            if abs(ident) in seen:continue
            size=length+lengths[abs(ident)]
            if size>target*1.3:continue
            end=ways[abs(ident)]['nodes'][-1 if ident>0 else 0]
            chain=path+[ident]
            if end==start:
                if size<target*.7:continue
                key=tuple(sorted(abs(i) for i in chain))
                points=[]
                for i in chain:
                    ps=ways[abs(i)]['geometry']
                    points.extend(ps if i>0 else ps[::-1])
                # Subtract local origin to keep geographic shoelace stable.
                lat0,lon0=points[0]['lat'],points[0]['lon']
                xy=[((p['lon']-lon0)*math.cos(math.radians(lat0)),p['lat']-lat0) for p in points]
                area=abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(xy,xy[1:]+xy[:1])))
                results[key]=(area,size,chain)
            elif len(chain)<24:search(start,end,chain,seen|{abs(ident)},size)
    for node in graph:search(node,node,[],set(),0)
    return sorted(results.values(),reverse=True)


def main():
    source=json.loads((ROOT/'data/track_maps/sources/osm-additional-raceways.json').read_text())
    centers=json.loads((ROOT/'data/track_maps/import_centers.json').read_text())
    tracks={t['id']:t for t in json.loads((ROOT/'data/tracks.json').read_text())}
    specs={}
    for ident,(lat,lon,radius) in centers.items():
        nearby={w['id']:w for w in source['elements'] if min(meters(p,dict(lat=lat,lon=lon)) for p in w['geometry'])<radius}
        if not nearby:print('MISSING',ident);continue
        pit={i:w for i,w in nearby.items() if not w.get('tags',{}).get('area') and
             ('pit' in w.get('tags',{}).get('name','').lower() or w.get('tags',{}).get('raceway')=='pit_lane')}
        candidates={i:w for i,w in nearby.items() if i not in pit and w.get('tags',{}).get('area')!='yes' and w.get('tags',{}).get('sport')!='karting'}
        # Madison International is the half-mile oval near Oregon, Wisconsin;
        # its legacy game metadata currently describes it as one mile.
        length_mi=.5 if ident=='madison' else tracks[ident]['length_mi']
        found=cycles(candidates,length_mi*1609.344)
        if not found:print('NO CYCLE',ident,[(i,w.get('tags',{}).get('name')) for i,w in candidates.items()]);continue
        area,length,chain=found[0]
        ps=[p for i in chain for p in candidates[abs(i)]['geometry']]
        # Prefer a nearby service road over a secondary circuit's pit lane.
        def pit_score(way):
            return sum(min(meters(p,q) for q in ps) for p in way['geometry'])/len(way['geometry'])
        selected=min(pit.values(),key=pit_score) if pit else None
        if selected:
            finish=selected['geometry'][len(selected['geometry'])//2]
        else:
            # Approximate finish at the middle of the southern stretch.
            south=min(p['lat'] for p in ps)
            options=[p for p in ps if p['lat']<south+.001]
            center=sum(p['lon'] for p in options)/len(options)
            finish=min(options,key=lambda p:abs(p['lon']-center))
        specs[ident]=dict(name=tracks[ident]['name'],racing_way_ids=chain,
            pit_way_ids=[selected['id']] if selected else [],finish=[finish['lat'],finish['lon']],
            track_width=46 if tracks[ident]['track_type']=='super' else 34 if tracks[ident]['track_type']=='short' else 40,
            reviewed=False)
        print(ident,round(length),chain,'pit',specs[ident]['pit_way_ids'],'alternatives',len(found),flush=True)
    (ROOT/'data/track_maps/additional_specs.json').write_text(json.dumps(specs,indent=2)+'\n')


if __name__=='__main__':main()
