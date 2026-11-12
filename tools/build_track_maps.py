"""Convert the checked-in OSM ways into editable, offline race-map JSON files.

Main racing lines are joined by shared OSM node IDs, projected locally, rotated
for readability and uniformly scaled. Pit-road joins and finish locations are
display approximations; the source ways are retained for inspection.
"""
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'data/track_maps/sources/osm-raceways.json'
DEST = ROOT / 'flask_ui/static/track_maps'
TRACKS = {
    'daytona': ('Daytona', [11371365, 352067004, 352070311, 352070309, 352070316],
                [352067003, 198465568], (29.1865, -81.0735)),
    'charlotte': ('Charlotte', [396483278, 116034341, 402168709, 1052107104, 402168711],
                  [116034339, -401660631, 1052107105, 401660628], (35.3525, -80.6854)),
    'martinsville': ('Martinsville', [402168721, 448515178, 448515177],
                     [402168723], (36.6338, -79.8511)),
    'bristol': ('Bristol', [116606212], [378531040], (36.5148, -82.2569)),
    'darlington': ('Darlington', [104277971], [918351834], (34.2936, -79.9059)),
}


def join(ways, ids, require_closed=False):
    nodes, points = [], []
    for ident in ids:
        way = ways[abs(ident)]
        ns, ps = list(way['nodes']), [(p['lat'], p['lon']) for p in way['geometry']]
        if ident < 0:
            ns.reverse()
            ps.reverse()
        if nodes and nodes[-1] != ns[0]:
            if require_closed:
                raise ValueError(f'OSM ways do not join at {ident}')
            # Pit entry/exit branches are connected schematically for display.
            nodes.extend(ns)
            points.extend(ps)
        else:
            nodes.extend(ns[1:] if nodes else ns)
            points.extend(ps[1:] if points else ps)
    if require_closed and nodes[0] != nodes[-1]:
        raise ValueError('Racing line must be an OSM-closed loop')
    return points


def nearest_on_ring(points, anchor):
    best = None
    for i, a in enumerate(points):
        b = points[(i + 1) % len(points)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        u = max(0, min(1, ((anchor[0] - a[0]) * dx + (anchor[1] - a[1]) * dy) / (dx * dx + dy * dy)))
        p = (a[0] + u * dx, a[1] + u * dy)
        distance = math.dist(p, anchor)
        if best is None or distance < best[0]:
            best = (distance, i, p)
    _, index, point = best
    result=[]
    for candidate in [point, *points[index + 1:], *points[:index + 1], point]:
        if not result or math.dist(result[-1],candidate)>1e-7:result.append(candidate)
    return result


def build(ways, track_id, spec, timestamp, track_width=None):
    name, racing_ids, pit_ids, finish = spec
    raw = join(ways, racing_ids, require_closed=True)[:-1]
    pit = join(ways, pit_ids) if pit_ids else []
    lat0 = sum(p[0] for p in raw) / len(raw)
    lon0 = sum(p[1] for p in raw) / len(raw)
    def project(p):
        return ((p[1] - lon0) * math.cos(math.radians(lat0)), -(p[0] - lat0))
    projected = [project(p) for p in raw]
    # Graph-cycle selection may return the source loop reversed. Keep all new
    # maps in the counterclockwise oval direction (negative SVG signed area).
    if sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(projected,projected[1:]+projected[:1]))>0:
        raw.reverse()
        projected=[project(p) for p in raw]
    xx = sum(x*x for x, y in projected)
    yy = sum(y*y for x, y in projected)
    xy = sum(x*y for x, y in projected)
    angle = .5 * math.atan2(2 * xy, xx - yy)
    def rotate(p):
        x, y = project(p)
        return (x * math.cos(angle) + y * math.sin(angle), -x * math.sin(angle) + y * math.cos(angle))
    if rotate(finish)[1] < 0:
        angle += math.pi
    line = [rotate(p) for p in raw]
    xs, ys = zip(*line)
    scale = min(620 / (max(xs) - min(xs)), 275 / (max(ys) - min(ys)))
    cx, cy = (max(xs) + min(xs))/2, (max(ys) + min(ys))/2
    def fit(p):
        x, y = rotate(p)
        return (round(400 + (x - cx) * scale, 2), round(212 + (y - cy) * scale, 2))
    fitted=[fit(p) for p in raw]
    # The timing origin is the center of Daytona's frontstretch/tri-oval.
    finish_point=(400,max(p[1] for p in fitted)) if track_id=='daytona' else fit(finish)
    line = nearest_on_ring(fitted, finish_point)
    line = [[round(x, 2), round(y, 2)] for x, y in line]
    if track_id == 'darlington' or not pit:
        # OSM's named pit way includes the former backstretch road. For the
        # current frontstretch use an explicitly schematic inset service road.
        lengths = [0.0]
        for a, b in zip(line, line[1:]):
            lengths.append(lengths[-1] + math.dist(a, b))
        total = lengths[-1]
        area = sum(a[0]*b[1] - b[0]*a[1] for a, b in zip(line, line[1:]))
        pit_display = []
        for index in range(41):
            f = -.17 + .34 * index / 40
            distance = (f % 1) * total
            segment = next(i for i in range(1,len(lengths)) if lengths[i] >= distance)
            a,b = line[segment-1],line[segment]
            size = lengths[segment]-lengths[segment-1]
            u = (distance-lengths[segment-1])/size
            inset = 36 * min(1, index/5, (40-index)/5)
            side = 1 if area > 0 else -1
            pit_display.append([round(a[0]+u*(b[0]-a[0])-side*(b[1]-a[1])/size*inset,2),
                                round(a[1]+u*(b[1]-a[1])+side*(b[0]-a[0])/size*inset,2)])
    else:
        pit_display = [fit(p) for p in pit]
    if track_width is None:
        track_width={'daytona':46,'charlotte':40,'darlington':40,'bristol':34,'martinsville':34}[track_id]
    # The racing surface is intentionally exaggerated for readable multi-wide
    # traffic. Keep the pit drawing visibly alongside its wider inner edge.
    area=sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(line,line[1:]))
    adjusted=[]
    for index,p in enumerate(pit_display):
        best=(math.inf,None,None)
        for a,b in zip(line,line[1:]):
            dx,dy=b[0]-a[0],b[1]-a[1];size=dx*dx+dy*dy
            u=max(0,min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/size))
            q=(a[0]+u*dx,a[1]+u*dy);distance=math.dist(p,q)
            if distance<best[0]:best=(distance,q,(-dy/math.sqrt(size),dx/math.sqrt(size)))
        distance,q,normal=best
        taper=min(1,index/3,(len(pit_display)-1-index)/3)
        minimum=(track_width/2+8)*taper
        if distance<minimum:
            side=1 if area>0 else -1
            p=[round(q[0]+normal[0]*side*minimum,2),round(q[1]+normal[1]*side*minimum,2)]
        adjusted.append(p)
    pit_display=adjusted
    # Keep the point list closed, in OSM's race direction, beginning at the flag.
    data = dict(id=track_id, name=name, view_box=[0, 0, 800, 430],
        racing_line=line, pit_lane=pit_display, track_width=track_width,
        lane_spacing=8, label=[400, 195],
        source=dict(provider='OpenStreetMap', attribution='© OpenStreetMap contributors',
            url='https://www.openstreetmap.org/copyright', license='ODbL-1.0',
            license_url='https://opendatacommons.org/licenses/odbl/1-0/',
            osm_timestamp=timestamp, racing_way_ids=racing_ids, pit_way_ids=[abs(i) for i in pit_ids],
            way_urls=[f'https://www.openstreetmap.org/way/{abs(i)}' for i in racing_ids],
            modifications='Local projection, rotation and uniform scale. Exaggerated road width for readable traffic; pit display inset adjusted to clear the racing surface. Approximate finish placement and pit connectors. No survey accuracy claimed.'),
        notes='OSM racing line. Start/finish and pit connectors are approximate; pit service is a schematic animation.')
    if not pit:
        data['source']['modifications'] += ' No usable OSM pit lane found: pit road is an authored inset of the racing line.'
        data['notes'] = 'OSM racing line; schematic inset pit road. Finish location is approximate.'
    if track_id == 'darlington':
        data['source']['pit_way_ids'] = []
        data['source']['reference_urls'] = ['https://www.darlingtonraceway.com/maps/']
        data['source']['modifications'] += ' Current frontstretch pit road is an authored inset of the racing line; the downloaded OSM pit way included the former backstretch road and is not used for this display.'
        data['notes'] = 'OSM racing line; schematic current frontstretch pit road. Finish location is approximate. Pit visits remain a schematic service animation.'
    (DEST / f'{track_id}.json').write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return dict(id=track_id, name=name, file=f'{track_id}.json')


def main():
    source = json.loads(SOURCE.read_text(encoding='utf-8'))
    ways = {e['id']: e for e in source['elements']}
    DEST.mkdir(parents=True, exist_ok=True)
    maps = [build(ways, track_id, spec, source['osm3s']['timestamp_osm_base']) for track_id, spec in TRACKS.items()]
    manifest=DEST/'manifest.json'
    entries={entry['id']:entry for entry in json.loads(manifest.read_text())} if manifest.exists() else {}
    entries.update({entry['id']:entry for entry in maps})
    manifest.write_text(json.dumps(list(entries.values()), indent=2) + '\n', encoding='utf-8')
    print('Built', ', '.join(m['id'] for m in maps))


if __name__ == '__main__':
    main()
