# Track maps: editing and adding your own

These are the actual files the Single Race screen loads. Each `.json` file
contains an editable point list, not an embedded picture or hardcoded SVG.
The renderer turns the points into an SVG track and moves cars along it.
No image editor or map service is needed during gameplay.

## Where everything lives

- One `<track_id>.json` for each of the 32 scheduled ovals: individual race maps.
- `manifest.json`: the list of maps the game loads. Register new files here.
- `geometry.js`: shared point validation and distance sampling.
- `../../../data/track_maps/sources/osm-raceways.json`: downloaded original
  OSM way geometry, before projection/rotation/scaling.
- `../../../tools/build_track_maps.py`: reproducible conversion script.
- `../../../tools/fetch_track_maps.py`: manual source download script.
- `../../../tools/preview_track_maps.py`: contact-sheet renderer.
- `../../../data/track_maps/sources/osm-additional-raceways.json`: original
  geometry for the 26 additional OSM layouts.
- `../../../data/track_maps/additional_specs.json`: selected OSM way IDs and
  approximate finish anchors for those layouts.
- `../../../tools/build_additional_track_maps.py`: builds those 26 maps.
- `../../../tools/build_illinois_map.py`: authored one-mile approximation from
  the official Illinois venue plan. Its retained reference is
  `../../../data/track_maps/sources/illinois-official-map.pdf`.

The Illinois outline is clearly labeled as a venue-plan approximation, not OSM
centerline geometry. It is the one-mile track, not the nearby half-mile oval.
Several layouts use schematic inset pit roads where OSM has no usable pit lane;
each file records this in `source.modifications`. All finish anchors are approximate.

Paths above are relative to this folder. The project root contains `flask_app.py`.

## Quickest customization: edit an existing map

1. Back up `charlotte.json` or another map.
2. Open its JSON in VS Code.
3. Change the `[x, y]` pairs in `racing_line`. The canvas is 800 wide by 430 high,
   with `[0, 0]` at the top left. X increases right; Y increases down.
4. Keep the line closed: the last point must equal the first point. The **first
   point is start/finish**. Point order defines driving direction. Place enough
   points around corners for a smooth-looking polyline; avoid adjacent duplicates.
5. `pit_lane` is a separate list of points for the visible pit road. It can be
   open or closed. Keep it inside the track where appropriate.
6. Refresh the race page (Ctrl+F5 if the browser has cached an older script).
   JSON maps are fetched fresh on each page load. Geometry edits do not require
   a server restart, and the current race resumes paused on its new layout.

Each build script **overwrites its generated maps** and preserves other manifest
entries. Keep custom copies under other filenames, or change the generator if
you want reproducibility. The selector script proposes cycles for review; don't
rerun it over hand-tuned way selections without keeping a copy of the specs.

## Add a map for a track already in the game

For example, to give Kansas a custom layout:

1. Copy `example.custom.json` to `kansas.json` in this folder.
2. Set `id` to `kansas` and `name` to `Kansas`, matching `data/tracks.json`.
3. Draw the layout by editing its point lists.
4. Add this object to the array in `manifest.json`, separated from other entries
   by a comma:

```json
{"id": "kansas", "name": "Kansas", "file": "kansas.json"}
```

5. Refresh, choose Kansas in Race setup, and build a race.

The ID is the lookup key in new server sessions. Matching `name` also supports
older running race servers that only return a track name. Keep both accurate.
Filenames may contain lowercase letters, numbers, underscores, and hyphens,
followed by `.json`. You do not need to edit the animation code.

For a completely fictional track, also add its metadata to `data/tracks.json`
and include its `track_id` in a series schedule under `data/schedules/`.
The current Single Race chooser only lists scheduled oval tracks. Restart the
server after roster/track/schedule changes; those inputs are cached. Road-course
race simulation is not enabled by adding a map alone.

## Fields

| Field | Meaning |
|---|---|
| `id` | Existing track ID, such as `daytona` |
| `name` | Exact track display name |
| `racing_line` | Closed list of `[x, y]` points; begins at the finish line |
| `pit_lane` | Visible pit-road point list, at least two points |
| `track_width` | Drawn road width, usually 34–46, with four/five-wide usable space |
| `lane_spacing` | Legacy display hint; live lane spacing comes from road/car width |
| `label` | Infield text position, e.g. `[400, 195]` |
| `view_box` | Documentation of the canvas; use `[0, 0, 800, 430]` in this version |
| `source` | Provenance, source-way IDs, attribution and license |
| `notes` | Optional explanation of your changes |

The renderer uses a fixed 800×430 canvas. Keep points at least 40 pixels away
from the edges to leave room for the track width and car markers. Draw lanes
with consistent spacing and put the label inside the infield.

## Preview without running a race

From the project root in PowerShell:

```powershell
.\.venv-flask\Scripts\python.exe tools/preview_track_maps.py
```

Open `output/track-maps-preview.png`. The white marker is the approximate finish
location. The image includes every map registered in the manifest.

## Source and accuracy

The five supplied maps use OpenStreetMap raceway centerlines, downloaded via
Overpass. Coordinates are projected locally, rotated for readability, and scaled
uniformly. The maps preserve the mapped track shape rather than north-up
orientation or real scale relative to each other. Each JSON includes the OSM
way URLs and snapshot timestamp. The original download is retained in `data/`.

Start/finish locations were placed approximately; pit-road branch connectors
were simplified where necessary. Darlington uses an authored inset along the
current frontstretch; the downloaded OSM pit way included the former backstretch
road. Its source metadata records the official facility-map reference and this
correction. These are not surveyed racing lines. This
update changes the display, not track-specific braking, corner speeds, or race
physics. Cars still advance by simulated lap progress at uniform path distance.

The v1 engine holds a car at its timing-line progress during pit service. The
display therefore animates a short visit from the timing line to a nearby pit
stall and back. It draws the mapped pit road, but does not yet simulate actual
pit-entry and exit timing. Moving `pit_lane` changes the drawing and stall
placement, not service duration or the pit entry trigger.

Invalid/missing maps fall back to the schematic oval and log a warning in the
browser console, so a bad edit should not make a race unplayable.

## Attribution and licensing

OSM-derived map data: **© OpenStreetMap contributors**, available under
[ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
See [OpenStreetMap copyright](https://www.openstreetmap.org/copyright).
Attribution is displayed below OSM maps in the game.

Keep OSM provenance and attribution when editing or redistributing an OSM-derived
map. An original map drawn from your own data can use `source.provider: "Custom"`
and your own attribution/license; the supplied example contains original points.
The OSM data license is separate from the application code and geometry renderer.
