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
