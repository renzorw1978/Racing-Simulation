"""Download OSM raceway source geometry; run manually, never during gameplay."""
import json
from pathlib import Path
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
QUERY = '''[out:json][timeout:45];(
way[highway=raceway](around:1800,29.185,-81.070);
way[highway=raceway](around:1500,35.352,-80.683);
way[highway=raceway](around:900,36.635,-79.851);
way[highway=raceway](around:900,36.515,-82.256);
way[highway=raceway](around:1300,34.295,-79.905);
);out geom;'''


def main():
    for endpoint in ['https://overpass-api.de/api/interpreter',
                     'https://overpass.kumi.systems/api/interpreter',
                     'https://overpass.private.coffee/api/interpreter']:
        try:
            req = urllib.request.Request(endpoint + '?' + urllib.parse.urlencode({'data': QUERY}),
                headers={'User-Agent': 'RacingSimulator-local-map-import/1.0', 'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=60) as response:
                raw = response.read()
            data = json.loads(raw)
            if not data.get('elements') or data.get('remark'):
                raise ValueError('Empty or incomplete Overpass response')
            dest = ROOT / 'data/track_maps/sources/osm-raceways.json'
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(raw)
            print('Downloaded from', endpoint)
            for way in data['elements']:
                print(way['id'], way.get('tags', {}).get('name'), len(way.get('nodes', [])),
                      'closed' if way['nodes'][0] == way['nodes'][-1] else 'open')
            return
        except Exception as exc:
            print(endpoint, str(exc))
    raise SystemExit('Could not download geometry from Overpass mirrors.')


if __name__ == '__main__':
    main()
