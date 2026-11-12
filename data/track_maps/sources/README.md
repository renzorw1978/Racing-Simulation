# Original map source

`osm-raceways.json` is the unmodified JSON geometry response downloaded from
https://overpass-api.de/api/interpreter by `tools/fetch_track_maps.py`.
The Overpass query is preserved in that script. Its `osm3s.timestamp_osm_base`
records the OpenStreetMap snapshot time.

© OpenStreetMap contributors. Source database available under the
Open Database License (ODbL) 1.0:
https://opendatacommons.org/licenses/odbl/1-0/
https://www.openstreetmap.org/copyright

The display maps are in `flask_ui/static/track_maps/`. Each records exactly which
OSM ways were used, the source URLs, transformations, and display approximations.
Run `tools/build_track_maps.py` to regenerate them from this source, without
network access. Application code and the original example map are separate from
the OSM-derived database and its license.
