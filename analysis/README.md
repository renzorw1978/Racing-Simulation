# Engine analysis reports

The analysis scripts use the current engine world from `engine.world_factory`
and call the same race, offseason, contract, sponsor, and development functions
used by the game. Run them as modules from the project root so imports and
relative output paths resolve consistently.

There is no universal runner. Run the report you want, for example:

```powershell
python -m analysis.dev_analysis --sims 10
```

Every command below has usable defaults and writes into `analysis/output`.
Existing files at the selected paths are overwritten.

`common.py` owns shared CSV handling, deterministic seeding, contract diagnostics,
driver/team lookups and offseason result maps. The report modules import these
helpers rather than maintaining copies. Old UI experiments formerly mixed into
the output folder are retained in `archive/ui_experiments/` at the project root.

## Output conventions

- Detailed CSV observations use a `_raw.csv` suffix.
- Reduced decision boards use a `_boards.csv` suffix.
- Aggregated CSV results use a `_summary.csv` suffix.
- Simulation context comes first where applicable: `sim`, `sim_seed`,
  `season_index`, and `season_year`, followed by series/team/driver identity.
- Driver IDs are paired with `series_id` or `driver_key` in multi-series data.
- Summary statistics use `<metric>_avg`, `<metric>_min`, and `<metric>_max`.
- Mixed summary files include `row_type`. The shared writer keeps the union of
  every row's fields, including fields that only occur in later row types.
- Use `--help` on any module to see its current options.

## Reports

### Driver Monte Carlo

```powershell
python -m analysis.driver_monte_carlo --seasons 300
```

Uses `engine.race_sim`, `engine.season`, and the current championship format.
It writes:

- `driver_monte_carlo_races_raw.csv`: one row per starter per race, including
  finish, DNF, stages, points, standings, postseason state, driver ratings,
  team performance, pit crew, sponsor, entry ID, and car number.
- `driver_monte_carlo_raw.csv`: one row per driver-season.
- `driver_monte_carlo_summary.csv`: aggregate driver results.

The race file is flushed after each race, so completed race rows survive an
interrupted run. `sim` is zero-based. `race_number` counts actual races;
`round` is the schedule week and can have gaps for off-weeks. Each invocation
starts over rather than resuming.

### Live-race lap times and tire falloff

```powershell
python -m analysis.lap_time_analysis --driver "Kyle Larson" --sims 100 --plot
```

Defaults to 100 full-field Charlotte Cup races with Kyle Larson. The current
`LAPS` setting is 267; use `--laps 400` for a full 400-lap run.
Change `--driver` using an active driver's full name or ID; `--series`, `--track`,
`--laps`, and `--seed` are also configurable. Track lap limits match Single Race.
This uses the full `engine.live_race.LiveRace` model, including normal cautions,
incidents, traffic, pit visits and resource use. The observed driver receives
the same automatic strategy as the AI. Career saves and browser races are not
changed. Start with `--sims 1 --laps 10` for a short check; 100 live races take
considerably longer than a career results report.

Writes:

- `lap_time_analysis_raw.csv`: exact interpolated lap crossings, tire condition,
  fuel, tire-service stint, green tire age, mode, yellow/pit/restart flags and
  normalized pace loss. `sim` is zero-based; lap numbers are one-based.
- `lap_time_analysis_summary.csv`: `simulation` outcomes, `race_lap` aggregates
  and `tire_age` aggregates, with sample counts, averages/min/max, medians and
  10–90% ranges. When supplied, real observations and comparison deltas are
  included in these rows. A tuning-configuration hash and driver context are
  retained for interpreting differences between runs.
- `lap_time_analysis_matrix.csv`: one simulation per row, columns `lap_001`
  through the requested race length (`lap_267` with the current default).
  Missing laps after retirement, a lapped finish or
  a time limit stay blank rather than being invented or carried forward.
- With `--plot`, `lap_time_analysis.png`: the 100-race heatmap, clean green lap
  pace by race lap, and tire-stint falloff with simulation 10–90% bands. This
  optional chart requires matplotlib and numpy. Gray cells are missing laps;
  heatmap colors clip to the clean-lap 5–95% range to keep degradation visible.

Raw and matrix files flush after each completed trial; summary and PNG are
written when the batch completes. An invocation starts over and overwrites its
selected outputs. `--max-hours` limits each simulated trial (default 12 race-clock
hours); capped trials are explicitly marked `time_limit`.

For a real comparison, prepare a CSV for the **same single driver and event**:

```csv
lap,lap_time_s,clean_green,stint,green_tire_age
1,30.25,true,0,0
2,30.37,true,0,1
3,30.51,true,0,2
4,82.15,false,0,
```

Those numbers only illustrate the input format. Pass the actual file with
`--real-laps PATH --plot`; nothing is downloaded or substituted for missing data.
Only `lap` and `lap_time_s` are mandatory (times can be seconds or `m:ss`).
Without explicit `clean_green` flags, real laps appear in the raw lap-index
comparison but are excluded from clean pace and falloff comparisons. Tire-age
comparison additionally needs `stint` and `green_tire_age`.

Clean simulated laps contain neither yellow nor pit activity and exclude the
first two green laps after a caution. Green tire age is zero-based and counts
green laps, including those restart laps, since the most recent tire service;
two-tire changes start a new stint too. Fuel-only stops retain the stint.
Falloff subtracts the median of the first three eligible **observed** laps in
each stint (or fewer, with `baseline_samples` reported). It is not an isolated
tire-physics measurement: fuel, traffic, driver mode and conditions can affect
pace, and a truncated real stint need not start on fresh tires.

For same-seed tire-pace A/B tests, `--tire-pace-loss-scale 1` replays the old
Charlotte tire effect; `--tire-pace-loss-scale 0.75` replays the first uniform
softened effect. Either explicit scale override disables late relief unless
`--late-tire-relief` is also supplied. With no overrides, trials use the game JSON.
The second candidate uses `--tire-pace-loss-scale 0.75 --late-tire-relief 0.85`.
Relief flattens marginal pace loss smoothly after 33-37% wear; loss remains
monotone and actual wear is unchanged. Both settings are recorded in summaries.
This overrides only the trial's in-memory config; it does not edit the game JSON.
Keep seed, driver, track and race length identical, and choose distinct output
paths for each batch so baseline data is preserved. The scale and resulting
configuration hash are recorded in the reports. This setting changes pace loss
only; resource wear and AI condition thresholds are unchanged.

To reproduce the post-stop window comparison using saved raw batches:

```powershell
python -m analysis.tire_falloff_analysis --baseline analysis/output/lap_time_analysis_raw.csv --candidate analysis/output/tire_pace_calibration/candidate_raw.csv
```

The reference defaults to the curated `Actual` stints in
`analysis/output/all_stints_vs_opening.csv`; override with `--reference-stints`.
It uses the first uninterrupted clean stretch of each post-stop tire stint,
normalizes to stint laps 4–8, then compares 26–30 and 36–40. Outputs follow
the raw/summary CSV convention in `analysis/output/tire_pace_calibration`.
`baseline_all` preserves the full original sample; `baseline_same_seeds` selects
only the candidate's trials. Separate `reached_40` cohorts keep the same stints
in both windows, and `paired_reached_40` additionally requires the same
simulation/stint IDs to reach 40 in both settings. That pairing still cannot
hold traffic and caution history constant once the racing trajectories diverge.

Override paths with `--raw-output`, `--summary-output`, `--matrix-output` and
`--plot-output`. Relative paths resolve from the project root.

### Driver development

```powershell
python -m analysis.dev_analysis --sims 300
```

Uses `engine.dev.run_offseason_progression` and
`engine.dev.trait_development_limits`. It models the normal offseason after a
completed season by giving active drivers full scheduled-race participation.
The raw file includes before/after visible ratings, stored fractional progress,
effective changes, clutch potential, and the current consistency and clutch
limits and gaps. This matters because small development changes can accumulate
without immediately changing the displayed integer rating.

Writes `dev_analysis_raw.csv` and `dev_analysis_summary.csv`.

### Full market

```powershell
python -m analysis.market_analysis --sims 200 --seasons 1
```

Uses the full `engine.world_offseason` flow. It audits extensions, releases,
signings, retirements, promotions, and series movement. Contract diagnostics
include the current loyalty, performance, morale, and ambition components, plus
driver career/prospect fields, clutch potential, entry ID, and car number.

Writes `world_market_raw.csv` and `world_market_summary.csv`.

### Driver-view free agency

```powershell
python -m analysis.free_agent_analysis --sims 2 --seasons 5
```

Captures the options each released driver sees during the real offseason flow,
including the current contract decision components and driver/team context.
It records all option rows, one reduced board per decision, and aggregates.

Writes `free_agent_options_raw.csv`, `free_agent_option_boards.csv`, and
`free_agent_options_summary.csv`. The supplied deterministic seed list contains
two simulations, so `--sims` cannot currently exceed 2.

### Team-view free agency

```powershell
python -m analysis.team_free_agent_analysis --sims 2 --seasons 5
```

Captures each team's candidate board during the real offseason. `team_rank` and
the primary score gaps use `engine.world_offseason.market_score_breakdown`, the
score that actually drives signing decisions. `analysis_team_fit_rank` and
`team_total_score` retain the report's more detailed fit model as diagnostics.

Writes `team_free_agent_rankings_raw.csv`, `team_free_agent_boards.csv`, and
`team_free_agent_summary.csv`. Its deterministic seed list also limits
`--sims` to 2.

### Sponsorship

```powershell
python -m analysis.sponsor_analysis --sims 10 --seasons 5
```

Uses the current sponsor engine inside the full offseason. Coverage and deal
value are based on each deal's actual assigned schedule rounds, rather than an
assumed continuous span. The report also includes schedule length, entry/car,
team budget, operating costs, performance, reliability, and pit crew context.

Writes `sponsor_analysis_raw.csv` and `sponsor_analysis_summary.csv`.

### Team economy

```powershell
python -m analysis.team_economy_analysis --sims 5 --seasons 10
```

Runs full races and offseasons, then writes `team_economy_audit.json`. The
per-team rows include opening and closing cash, racing cash flow, offseason net
change, sponsor income and covered races, prize money, operating costs/reserve,
development cash per car, and equipment/reliability changes.

Opening cash is captured before racing and already contains prepaid sponsorship.
`offseason_net_change` covers offseason transactions. `racing_cash_flow` is
upcoming sponsorship plus championship prizes minus the completed season's
operating costs. `operating_reserve` is earmarked when assessing development
funding and is not deducted a second time.

Team development allows modest series-mean drift. Twenty percent of the shared
funding/development trend passes through, with seasonal variation and correction
for accumulated drift. Individual annual changes remain capped at four points
and ratings remain between 40 and 99.

## Custom output paths

CSV reports accept their applicable `--raw-output`, `--summary-output`,
`--board-output`, and `--race-output` options. The economy report accepts
`--output`. Relative paths are resolved from the project root.
