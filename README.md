# Racing Simulator

Run the Flask game from this folder in PowerShell:

```powershell
.\.venv-flask\Scripts\python.exe flask_app.py
```

Open http://127.0.0.1:5000. See [FLASK_PREVIEW.md](FLASK_PREVIEW.md) for gameplay
and the Single Race controls.

## Project layout

| Location | Purpose |
| --- | --- |
| `flask_app.py` | Flask server entry point |
| `flask_game.py` | Career routes, sessions and game actions |
| `live_race_web.py` | Standalone Single Race HTTP API |
| `flask_views.py`, `market_presenter.py` | Screen data and presentation helpers |
| `flask_ui/templates/`, `flask_ui/static/` | Active Flask HTML, CSS, JavaScript and visual settings |
| `game_service.py` | Framework-independent game operations shared by the interfaces |
| `engine/` | Race simulation, seasons, markets, finances and their tests |
| `models/` | Driver, team, entry, track and world data structures |
| `data/` | Rosters, schedules, tracks, tuning settings and map source material |
| `persistence/` | Save/load serialization |
| `saves/` | Local player saves; back these up |
| `analysis/` | Offline simulation reports and tests; see its README |
| `tools/` | Map import/build/preview tools and racing diagnostics |
| `analysis/output/`, `output/` | Generated analysis results and visual/diagnostic output |
| `archive/ui_experiments/` | Historical UI experiments and snapshots, outside the active source tree |
| `app.py`, `ui.py`, `ui_market.py`, `ui_tabs.py`, `.streamlit/` | Earlier Streamlit interface, retained with its integration tests |
| `Notes.txt` | Development notes |

The Streamlit interface still uses the shared engine. It is separate from Flask;
`requirements-flask.txt` only installs the Flask dependency. Running Streamlit
also requires Streamlit and pandas.

## Single Race ownership

Keep these responsibilities separate when adding track behavior:

| File | Owns |
| --- | --- |
| `engine/live_race.py` | Race state, fixed simulation step, strategies, resources, timing and snapshots |
| `engine/live_traffic.py` | Road/car geometry, collision clearance and physical lane changes |
| `engine/live_cautions.py` | Frozen caution order, collection, pit visits and restart choices |
| `engine/live_grooves.py`, `data/live_grooves.json` | Existing track groove preferences used outside Charlotte's prototype |
| `engine/charlotte_motion.py`, `data/charlotte_racing.json` | Charlotte's continuous paths, banking and carried speed |
| `flask_ui/static/single_race.js` | Playback, track/car rendering, timing board and controls |
| `flask_ui/static/race_motion.js` | Motion history sampling plus older-session display fallback |

Both racing models are in use. Generalize the Charlotte model deliberately when
expanding it to other tracks; do not copy it into a separate module per track.
See [Charlotte tuning](data/CHARLOTTE_RACING.md).

The editable, served track maps are in `flask_ui/static/track_maps/`. Original
downloads and build specifications are in `data/track_maps/`. Both are needed
to retain provenance and reproduce maps. See the
[map editing guide](flask_ui/static/track_maps/README.md).

## Checks

Run from the project root. The test directories are namespace packages, so use
an explicit start directory for each suite:

```powershell
.\.venv-flask\Scripts\python.exe -m unittest discover -s engine -p 'test_*.py'
.\.venv-flask\Scripts\python.exe -m unittest discover -s analysis -p 'test_*.py'
.\.venv-flask\Scripts\python.exe -m unittest test_flask_game test_live_race_web test_track_maps
```

## Notes
Game is still in development. The single live race mode is in testing it is not complete.

The optional Streamlit UI suite is `python -m unittest test_ui`. With Node.js
installed, run `node test_market_sort.cjs` and `node test_race_motion.cjs` for
the JavaScript checks.

Generated output, bytecode, virtual environments and player saves are ignored
by version control. Existing output files and saved careers remain on disk.
