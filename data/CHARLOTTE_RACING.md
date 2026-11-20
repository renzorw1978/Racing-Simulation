# Charlotte full-field racing prototype

Choose Charlotte in Single Race. It includes every active driver in the selected
series, including your chosen driver. Other tracks retain the
existing model and full field. Career simulations and saved rosters are unaffected.

Tune `charlotte_racing.json`; start a new race after changing it. It is read for
each Charlotte race. This is a strategy prototype, not calibrated car physics.

Both tire-pace tuning passes have been reverted in the active configuration:
`tire_pace_loss_scale: 1.0` and `late_tire_relief: 0.0` restore the original
linear tire effect. The pilot results below are historical; saved analysis
outputs and optional calibration controls remain available for reference.

`field_size: null` uses the full active field. Set a positive count, such as 15,
to return to a smaller tuning field containing your driver and nearby qualifiers.
Charlotte allows 10–400 laps; the setup defaults to the 400-lap race. Other ovals
retain their 120-lap setup cap. `fuel_capacity_laps: 55` means roughly 53 green
laps before the AI schedules fuel service; tire condition loses .011 per green
lap in balanced mode, so it reaches about 40% after 55 laps. These are tuning
targets for long-run strategy, not measured NASCAR consumption or tire data.
NASCAR lists the Charlotte 600 as 400 laps/600 miles
(https://www.nascar.com/2025/coca-cola-600); its account of a 2015 fuel gamble
describes a 62-lap stretch (https://www.nascar.com/news-media/2015/05/24/carl-edwards-gambles-wins-coca-cola-600/).
For races of 200 or more laps, the fixed simulation step is .5 seconds to keep
long playback responsive; shorter Charlotte races retain the .25-second step.
Timing-line crossings remain interpolated within each step.

The first tire-pace calibration uses `tire_pace_loss_scale: 0.75`: a three-seed,
267-lap Larson pilot reduced median post-stop falloff at stint laps 26–30 from
1.184 s to 0.921 s (reference: 0.937 s), with seven qualifying stints in each
setting. At laps 36–40 it reduced 1.599 s to 1.462 s (reference: 1.199 s), with
four qualifiers in each. Pit counts were identical, but traffic/cautions changed.
This is a first tuning pass; the new setting has not yet been run over all 100
baseline seeds. `analysis.tire_falloff_analysis` reproduces both the original
window method and fixed/paired lap-40 cohorts from saved CSVs.

- `corner_banking_deg` and `straight_banking_deg`: sourced banking inputs.
- `fuel_capacity_laps`, `tire_wear_per_green_lap`: Charlotte stint length and
  condition falloff; caution laps consume half fuel and 15% of green tire wear.
- `tire_pace_loss_scale`: strength of both the lap-pace and corner-grip losses
  as tires wear. With `late_tire_relief: 0`, `1` reproduces the old effect; `0.75` softens
  it by 25%. Fresh-tire limits, condition consumption, fuel burn and AI pit
  thresholds are unchanged. Actual stop timing can still move as racing changes.
- `late_tire_relief`: fraction of marginal pace loss removed after 33-37% wear.
  The second candidate is `0.85`; `0` restores uniform scaling. A smooth
  integrated transition preserves early pace and never restores grip as wear
  increases. Both lap penalty and corner grip use the same curve.
- `long_race_step_seconds`: fixed physics step for Charlotte races of 200+
  laps. Motion history still lets the browser interpolate between positions.
- `inner_radius_m`, `radius_gain_m`, `grip`: approximate effective corner limits.
- `acceleration_mps2`, `braking_mps2`, `straight_speed_mps`: speed response.
- `usable_width_m`: steering distance budget across the exaggerated map width.
- `corners`: approximate normalized entry/exit stations on this map, not GPS data.
- `lateral_speed_px_s`: rate of flowing toward the planned path.

Drivers choose low/middle/high apex plans each corner based on their own seeded
preference and nearby rivals' plans. Continuous targets connect outside setup,
turn-in, apex and track-out; Charlotte bypasses discrete lane snapping/cooldown.
Traffic checks each step's swept body and can hold a wider arc or force a lift.
The wider arc costs forward distance but supports greater speed and earlier exit
acceleration. Speed persists between steps and is reduced by actual traffic limits.
Charlotte snapshots include a bounded path history so faster
playback follows the actual simulated corner movement between API updates.

The telemetry panel shows mph, target speed, throttle/brake estimates, planned
corner line, banking, and the arc's distance effect. Existing lap times, intervals,
fuel, tires, pit calls, cautions, driver modes, seeds and playback remain available.
Charlotte green stops enter at the map's pit-entry point, drive along pit road,
stop for service, then accelerate on a separate low apron through Turns 1–2.
They merge at the bottom of the backstretch only when the body box is clear;
they retain their exit speed when normal racing resumes. Road and apron travel
advance race distance and timing-line crossings; service holds position.
Tune `pit_lane_speed_mps`, `pit_road_distance_m`, `pit_fuel_fill_seconds`,
`pit_exit_acceleration_mps2`, and `green_pit_merge_fraction` in the Charlotte JSON.
These are approximate gameplay inputs, not surveyed pit geometry or official
pit-speed rules. The renderer joins pit exit to an inside apron path; the source
map's `pit_lane` remains the pit-road centerline. Other tracks keep their earlier
green-stop model. There is no new Charlotte
draft bonus in this first prototype; the straightaway runs come from carried speed.

Reproducible checks from the project root:

```powershell
.\.venv-flask\Scripts\python.exe -m unittest engine.test_charlotte_motion
.\.venv-flask\Scripts\python.exe tools/compare_charlotte_lines.py
.\.venv-flask\Scripts\python.exe tools/analyze_charlotte_racing.py
```

The last command writes `output/charlotte-racing-analysis.json`. It suppresses
incidents/cautions for analysis only, checks body separation each quarter second,
and reports line choices, lateral travel, field spread and pairwise position swaps.
Swaps are diagnostic counts, not an official overtaking statistic or guaranteed
race outcome. Normal races keep the existing seeded incident model.

Cautions freeze staying-out order immediately. Cars collect into single file
after their individual next start/finish crossing. Pit road remains closed until
every running car is physically collected in that queue. Stops can be queued
while collecting, but entry begins at the leader's next pit-entry crossing;
tail cars cannot take an earlier crossing. The pit window stays open until the
whole queue has had its entry opportunity. Collection can extend the caution.
Pit cars rejoin the tail from
an inside merge lane, waiting at the pit exit if its on-track box is occupied.
With two to go, playback pauses to let you set a Restart lane preference. On the
final caution lap, drivers commit in queue order at the line to inside/outside;
each takes the next row in that side's queue. AI weighs preferred lane versus
queue length. Your preference remains editable until your car commits. A held
restart adds a lap if pits or the chosen rows are not ready; cars never teleport
to their slots. This is a simplified choose rule without penalties or free-pass
eligibility. Basic lap deficits remain preserved through the queue.
Lap deficits freeze using the standings' full-circuit separation, so cars on
opposite sides of start/finish do not lose a lap just because the leader crosses
first. The standings preserve those deficits during collection and pit visits.
Single-file spacing and restart rows include an extra quarter car length beyond
the normal body clearance; `caution_queue_gap()` in `engine/live_cautions.py`
defines that spacing.
Cars collecting beside lapped traffic hold a clear avoidance lane until they
catch their queue slot, then merge; they do not restart the steering decision
toward the same blocker every simulation step.
The Charlotte-only **Test caution** button triggers this procedure under green
so you can inspect it without waiting for a random incident.

The late-curve three-trial pilot uses `late_tire_relief: 0.85`. Median falloff
at 36-40 is 1.206 s versus Larson 1.199 s (previous tune 1.462 s). At 26-30
it is 0.892 s versus Larson 0.937 s (previous 0.921 s). Only two candidate
races supply qualifying stints; the third retired at lap 114. Full details,
counts and caveats: `analysis/output/tire_pace_calibration/late_curve/findings.md`.
