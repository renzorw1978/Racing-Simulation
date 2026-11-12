"""Fetch additional listed oval geometry without replacing original sources."""
import json
import sys
import math
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
import urllib.parse
import urllib.request
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def save(data):
    dest=ROOT/'data/track_maps/sources/osm-additional-raceways.json'
    if dest.exists():
        prior=json.loads(dest.read_text())
        ways={way['id']:way for way in prior['elements']}
        ways.update({way['id']:way for way in data['elements']})
        data['elements']=list(ways.values())
    dest.write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')


def fetch_api(centers):
    for ident,(lat,lon,radius) in centers.items():
        dy=radius/111320;dx=dy/math.cos(math.radians(lat))
        endpoint=f'https://api.openstreetmap.org/api/0.6/map?bbox={lon-dx},{lat-dy},{lon+dx},{lat+dy}'
        req=urllib.request.Request(endpoint,headers={'User-Agent':'RacingSimulator-local-map-import/1.0'})
        try:
            with urllib.request.urlopen(req,timeout=45) as response:root=ET.fromstring(response.read())
        except Exception as exc:
            print('FAILED',ident,str(exc),exc.read().decode()[:300] if hasattr(exc,'read') else '',flush=True)
            continue
        nodes={int(n.get('id')):dict(lat=float(n.get('lat')),lon=float(n.get('lon'))) for n in root.findall('node')}
        relation_ways=set()
        if ident=='illinois':
            for rel in root.findall('relation'):
                tags={tag.get('k'):tag.get('v') for tag in rel.findall('tag')}
                if tags.get('sport') or any(word in tags.get('name','').lower() for word in ['track','mile','grandstand']):
                    print('RELATION',rel.get('id'),tags,flush=True)
                    relation_ways.update(int(m.get('ref')) for m in rel.findall('member') if m.get('type')=='way' and m.get('role')=='outer')
        ways=[]
        for way in root.findall('way'):
            tags={tag.get('k'):tag.get('v') for tag in way.findall('tag')}
            if tags.get('highway')!='raceway' and tags.get('leisure')!='track' and not (ident=='illinois' and
                (tags.get('highway')=='track' or tags.get('sport') in {'motor','horse_racing','equestrian'} or int(way.get('id')) in relation_ways)):continue
            ns=[int(n.get('ref')) for n in way.findall('nd')]
            if all(n in nodes for n in ns):ways.append(dict(type='way',id=int(way.get('id')),tags=tags,nodes=ns,geometry=[nodes[n] for n in ns]))
        if not ways:
            print('NO GEOMETRY',ident,flush=True)
            for way in root.findall('way'):
                tags={tag.get('k'):tag.get('v') for tag in way.findall('tag')}
                if any(word in tags.get('name','').lower() for word in ['track','mile','grandstand','speedway']) or tags.get('sport'):
                    print(way.get('id'),tags,flush=True)
            continue
        save(dict(generator='OpenStreetMap API 0.6',osm3s=dict(timestamp_osm_base=datetime.now(timezone.utc).isoformat()),elements=ways))
        print(ident,len(ways),'raceway ways saved from OSM API',flush=True)


def main():
    centers=json.loads((ROOT/'data/track_maps/import_centers.json').read_text())
    args=[arg for arg in sys.argv[1:] if arg!='--api']
    if args:centers={key:centers[key] for key in args}
    if '--api' in sys.argv:
        fetch_api(centers)
        return
    query='[out:json][timeout:55];('+''.join(
        f'way[highway=raceway](around:{radius},{lat},{lon});' for lat,lon,radius in centers.values())+');out geom;'
    for endpoint in ['https://overpass-api.de/api/interpreter','https://overpass.private.coffee/api/interpreter','https://overpass.kumi.systems/api/interpreter']:
        try:
            req=urllib.request.Request(endpoint+'?'+urllib.parse.urlencode({'data':query}),headers={'User-Agent':'RacingSimulator-local-map-import/1.0'})
            with urllib.request.urlopen(req,timeout=30) as response:raw=response.read()
            data=json.loads(raw)
            if not data.get('elements') or data.get('remark'):raise ValueError('Incomplete response')
            save(data)
            print('Saved',len(data['elements']),'ways from',endpoint,flush=True)
            return
        except Exception as exc:print(endpoint,str(exc),flush=True)
    raise SystemExit('No Overpass mirror returned complete geometry.')


if __name__=='__main__':main()
