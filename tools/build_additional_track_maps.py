"""Build reviewed additional OSM maps and merge them into the map manifest."""
import json
from build_track_maps import ROOT, DEST, build


def main():
    source=json.loads((ROOT/'data/track_maps/sources/osm-additional-raceways.json').read_text())
    specs=json.loads((ROOT/'data/track_maps/additional_specs.json').read_text())
    ways={w['id']:w for w in source['elements']}
    manifest=json.loads((DEST/'manifest.json').read_text())
    entries={entry['id']:entry for entry in manifest}
    for ident,spec in specs.items():
        spec_tuple=(spec['name'],spec['racing_way_ids'],spec['pit_way_ids'],spec['finish'])
        entries[ident]=build(ways,ident,spec_tuple,source['osm3s']['timestamp_osm_base'],spec['track_width'])
    (DEST/'manifest.json').write_text(json.dumps(list(entries.values()),indent=2)+'\n')
    print('Built',len(specs),'additional maps;',len(entries),'total')


if __name__=='__main__':main()
