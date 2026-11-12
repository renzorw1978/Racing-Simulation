# Run the Flask game

From the Racing Simulator folder in PowerShell:

```powershell
.\.venv-flask\Scripts\python.exe flask_app.py
```

Open http://127.0.0.1:5000. Keep the terminal open. Press Ctrl+C to stop.
After code changes, stop the server, run the command again, and refresh the browser. Load your career again if the server restarted.

## Single Race 1.0

Choose **Single Race** in the sidebar, or open http://127.0.0.1:5000/single-race.
Choose a series, oval, driver, and seed, then build the race. Charlotte supports
10–400 laps and defaults to 400; other ovals support 10–120.
The seed reproduces qualifying and race randomness when you repeat the same decisions.

Charlotte now defaults to a full-field racing prototype: every active driver in
the selected series, continuous corner paths, banked corner-speed limits, carried speed,
braking/acceleration and longer outside arcs. Its extra telemetry shows mph,
throttle/brake, target speed, banking and the corner line plan. Other tracks keep
their existing racing model and field size. Tune `data/charlotte_racing.json`;
`data/CHARLOTTE_RACING.md` explains the assumptions and diagnostic tools.

Use **Run race**, pause, 1×–30× speed, or **Next event**. Playback pauses at cautions,
your low-fuel warning, and the checkered flag. Next event stops at any feed event.
Fuel range and tires update alongside the map, timing board, and strategy advice.
Push, balanced, conserve tires, and save fuel trade pace for resource use and risk.
At Charlotte, queue a stop before pit entry: cars drive to service, then accelerate
along the low apron to a backstretch merge. Other tracks begin green service at
the next start/finish crossing. Choose four/two tires or fuel only,
a target fuel level (0–55 balanced green-flag laps at Charlotte; 0–22 on other
ovals), and an optional handling adjustment.
You can update or cancel a queued stop before entry. Fuel targets never remove fuel.
Two tires restore up to 50 percentage points of aggregate condition; this first version
does not model individual wheel wear. Rivals manage fuel, tires, and pit stops too.

All 32 scheduled ovals now load local layouts from `flask_ui/static/track_maps/`:
31 OpenStreetMap outlines and an authored Illinois one-mile outline referenced
to the official state-fair venue plan. The folder's `README.md` explains custom
maps; `manifest.json` registers the files. Source attribution appears below the
map. Start/finish placement, pit connectors and service animation are approximate;
where a usable OSM pit road was missing, an explicitly schematic inset is used.

Track selection identifies superspeedways, speedways, and short tracks.
Superspeedways use a tighter double-file grid and a proximity-based drafting
model: connected lines gain draft assistance, while isolated cars lose it.
Other ovals retain larger individual pace and tire-wear differences. These are
simplified racing profiles, not calibrated NASCAR lap-time predictions.

The racing surface has room for four to five usable lane centers, depending
on track type. Lane changes progress through adjacent openings, with a cooldown
to prevent constant weaving. Traffic evaluates available headroom rather than
reserving an entire future multi-lane sweep. Safety boxes still apply. Pit-road
display insets clear the exaggerated road width; these widths are diagram scale,
not real-world measurements.

Inside lines receive a modest corner-distance benefit; outside lines can carry
a corner-exit run. Superspeedway drafting depends on nearby cars ahead and behind
in the same line, with limited adjacent-line wake assistance. Draft windows scale
with reference lap time. A suction run builds gradually and retains some momentum
after the driver pulls out. Lane waves and individual momentum are bounded; traffic
still limits a run when no safe opening exists. This replaces the older blending
of neighboring cars toward one shared pace.

Groove quality is separate from road width. Editable gameplay profiles in
`data/live_grooves.json` define three competitive intermediate grooves, a strong
bottom preference at Martinsville and two competitive Bristol grooves. Most of
the off-groove loss occurs in corners. These approximate the intended racing
behavior rather than calculating grip from actual banking angles. Non-pack cars
set up toward the outside on straights, anticipate turn-in into their chosen
corner groove, then track outward after the turn. Actual travel remains limited
by traffic boxes and lateral speed; a car alongside can prevent that ideal line.

The Live Model Telemetry panel follows your driver by default. Click another car
or timing-board row to inspect its current pace, line, draft gain/support, line
advantage, same-line headway and run status. The chart shows recent running pace.
These are model outputs and estimates, not real telemetry or completed lap times.

Live races now resolve the same series/custom `race_profile` as instant races.
Equipment weighting, pace noise, race-day form, late-race luck/clutch and incident
risk come from that profile. Random driver-mistake stop delays are disabled in
live racing to avoid artificial traffic stackups. Score-space randomness
is translated into live pace changes; live finishing order always
comes from actual simulated crossings, not the instant simulator's winner pool.
Superspeedway draft lanes gain and lose momentum every six simulated seconds,
drivers switch lines, and nearby cars can be collected in pack incidents.
Leave the optional seed blank for a different random race each time. Enter a
seed to reproduce a race with the same decisions; the starting race-feed event
records the seed actually used.

Car markers are rotating rectangles with fixed, editable colors. Edit
`flask_ui/static/car_appearance.json`; the neighboring `CAR_APPEARANCE.md`
explains per-car/team colors, palette and dimensions. Both the map and timing
board use the same colors. Selected cars keep their color and get a white outline.

On-track traffic boxes now run in `engine/live_traffic.py`. A blocked car slows
until a passing lane is clear; lane changes reserve the swept corridor. These
rules affect actual movement and lap times, including traffic across start/finish.
The browser interpolates the engine's lateral positions rather than inventing
independent lane changes. `race_motion.js` remains a fallback for older sessions.
Caution visits follow the visible pit-road path and may overlap there. Green-flag
pit stops retain the earlier service-time model. Start a new race after changing
marker dimensions. All car colors currently default to solid grey.

Daytona's timing origin is now at the center of its frontstretch. Lap times use
interpolated timing-line crossings, displayed to hundredths;
they are no longer rounded to the integration step. Per-lap
variation depends on consistency. The animation advances by elapsed wall time
at the chosen speed and reveals a new lap time when the visible marker crosses
the line. Delayed requests can cause a temporary stall; hidden tabs pause.

Intervals now use recorded passage times at the same track position instead of
reference-lap estimates. A dash means there is not enough timing history yet.
Finished cars use their exact finish-time differences; lap deficits are shown
separately.

Cautions are lap-based, configurable from 4–10 laps in Race setup. Pit road opens
only after every running car has crossed start/finish and physically collected
single file. Stops may be queued while collecting; entry starts at the leader's
next pit-entry crossing so trailing cars cannot stop early. The window closes
after the whole queue has had its entry opportunity. Collection may extend the
caution beyond the selected minimum. Caution order freezes
immediately, with pit stops moving cars to the tail. Cars collect single file at
their next individual start/finish crossing. With two laps to go, set your Restart
lane preference; on the final lap, drivers choose inside/outside in queue order
at the line and form those queues' rows for green. Playback pauses at the two-to-go
formation event. If pits or restart rows are not ready, yellow can extend by a lap.
This is a simplified rule
set; no lucky dog, wave-around, overtime, or official NASCAR restart enforcement
is implemented. Under caution, pit visits advance by road distance and service
is applied during the visit, rather than parking on a countdown timer.

Version 1.0 uses estimated distance-based time gaps, simplified
cautions, and synthetic track-type pace/wear profiles. It has no stages, overtime,
weather, official restart/lucky-dog rules, or season points. Live races stay in the
browser session on this server, survive page refreshes, and pause when leaving
the screen. They do not write career saves and are lost on server restart or
session eviction (32 most recently used live sessions are retained).

Checks: `.\.venv-flask\Scripts\python.exe -m unittest engine.test_live_race test_live_race_web`

## Careers and saves

The full game opens at Career & saves. You can load an existing Streamlit JSON save or create a manager, expansion, sandbox, or single-season career. Game actions save automatically. A stale browser tab cannot overwrite newer progress; reload the save if another app has changed it.

Every career page shares the header and sidebar. Outside Home, the header has a Simulate next week button that keeps your current page and selected view. It is disabled outside the racing season.

History includes an All-time leaderboard tab. Choose a series and ranking stat to compare active and retired drivers across recorded seasons, including the current season. Rankings cover championships, wins, starts, top fives, top tens, points, average finish, DNFs, seasons, and win/top-five/top-ten/DNF percentages. Ties share a rank; missing stats from older saves display a dash. Rate rankings have no minimum-start requirement.

The driver market shows all nine rating grades, star overall ratings, unknown potential, and signing odds. Click a data-column heading to sort, then click again to reverse. Grade sorting follows A+ through F. Scroll horizontally to reach the remaining columns; driver names stay pinned. Signed drivers remain listed with locked offers.

## Driver development

Driver development carries fractional rating progress between offseasons, including across saves. Consistency receives a small participation-based experience bonus, and clutch can develop independently after overall growth slows. Growth tapers near limits based on average track ratings: consistency up to five points above pace, clutch up to four, also limited by potential (and clutch's individual ceiling). Ratings already above those limits gradually ease down in future offseasons. Existing saves receive these changes automatically at their next offseason; displayed ratings stay as whole numbers.

## Development analysis

Run a ten-year development simulation, including a fresh rookie cohort each year:

```powershell
.\.venv-flask\Scripts\python.exe -m analysis.dev_analysis --sims 1 --years 10
```

The raw CSV in `analysis/output/dev_analysis_raw.csv` records each driver's ratings before and after every offseason, with origin, entry year, archetype, fractional progress, and trait limits. The summary CSV records initial/final ratings and net changes per driver per simulation; its average/min/max deltas describe that driver's simulated years. Starting drivers have ten years of results; later rookies have results from their entry year onward. Simulations keep generated drivers separate even when IDs repeat between runs. Omit `--sims` to run 300 trials; `--years` defaults to 10. This isolates development without races, transfers, or retirements. Signed drivers receive full-season participation; unsigned rookies receive no race experience bonus.

## First-time setup

If the environment needs to be recreated:

```powershell
python -m venv --system-site-packages .venv-flask
.\.venv-flask\Scripts\python.exe -m pip install -r requirements-flask.txt
```

## Files and checks

- `flask_app.py`: full-game launcher.
- `flask_game.py`: career routes and save transactions.
- `flask_views.py`, `game_service.py`, `market_presenter.py`: engine-facing actions and reports.
- `flask_ui/templates/`: page templates and shared header/sidebar.
- `flask_ui/static/`: styles and browser interactions.
- `app.py`: the existing Streamlit app, retained separately.

```powershell
.\.venv-flask\Scripts\python.exe -m unittest test_flask_game
node test_market_sort.cjs
```

The server runs locally with debug mode off. Public hosting is not configured.
