"""Compare one driver's live-race lap times across seeded races.

Run from the project root with python -m analysis.lap_time_analysis --help.
Real data is optional: CSV columns lap,lap_time_s, with optional clean_green,
stint,green_tire_age. Missing flags never imply a clean green lap.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
from statistics import mean, median

from analysis.common import PROJECT_ROOT, positive_int, stable_seed, write_csv
from engine.live_race import LiveRace
from engine.world_factory import build_new_world


# ---------------- CONFIG ----------------
SIMS = 100
LAPS = 267
DRIVER = "Kyle Larson"
SERIES_ID = "cup"
TRACK_ID = "charlotte"
BASE_SEED = 42
RAW_OUTPUT_PATH = "analysis/output/new_lap_time_analysis_raw.csv"
SUMMARY_OUTPUT_PATH = "analysis/output/new_lap_time_analysis_summary.csv"
MATRIX_OUTPUT_PATH = "analysis/output/new_lap_time_analysis_matrix.csv"
PLOT_OUTPUT_PATH = "analysis/output/new_lap_time_analysis.png"
# ----------------------------------------

CONTEXT = ("sim", "sim_seed", "season_year", "series_id", "track_id",
           "driver_id", "name", "model_config_sha256")
RAW_FIELDS = (*CONTEXT, "lap", "lap_start_s", "lap_end_s", "lap_time_s",
              "stint", "green_tire_age", "tires_start_pct", "tires_end_pct",
              "fuel_start_laps", "fuel_end_laps", "stops", "mode",
              "yellow", "pit", "restart", "clean_green", "baseline_samples",
              "stint_baseline_s", "drop_off_s")


class ObservedRace(LiveRace):
    """Observe actual crossings without changing the game's racing model."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.lap_rows = []
        self.stint = self.green_age = self.restart_laps = 0
        self.lap_yellow = self.lap_pit = False
        self.start_fuel, self.start_tires = self.player.fuel, self.player.tires

    def _step(self):
        c = self.player
        self.lap_yellow |= bool(self.caution_remaining)
        self.lap_pit |= bool(c.pit_remaining)
        was_yellow = bool(self.caution_remaining)
        super()._step()
        if was_yellow and not self.caution_remaining:
            self.restart_laps = 2
        self.lap_yellow |= bool(self.caution_remaining)
        self.lap_pit |= bool(c.pit_remaining)

    def running_speeds(self, active):
        # Called after race control updates, at the same decision point as
        # AI strategy for the other cars. No manual player pit calls needed.
        c = self.player
        if not c.retired and c.finish_time is None and not c.pit_remaining:
            self.ai_strategy(c)
        return super().running_speeds(active)

    def apply_service(self, car):
        tires = car.service['tires']
        super().apply_service(car)
        if car is self.player:
            self.lap_pit = True
            if tires != 'none':
                self.stint += 1
                self.green_age = 0

    def record_crossing(self, car, previous, current, speed, at_time=None):
        started = car.lap_started
        crossing = super().record_crossing(car, previous, current, speed, at_time)
        if car is not self.player or crossing is None:
            return crossing
        yellow = self.lap_yellow or bool(self.caution_remaining)
        pit = self.lap_pit or bool(car.pit_remaining)
        green = not yellow and not pit
        restart = green and self.restart_laps > 0
        if math.floor(current) > 0 and started is not None:
            self.lap_rows.append(dict(
                lap=math.floor(current), lap_start_s=round(started, 6),
                lap_end_s=round(crossing, 6), lap_time_s=round(crossing-started, 6),
                stint=self.stint, green_tire_age=self.green_age if green else None,
                tires_start_pct=round(self.start_tires*100, 4),
                tires_end_pct=round(car.tires*100, 4),
                fuel_start_laps=round(self.start_fuel, 4), fuel_end_laps=round(car.fuel, 4),
                stops=car.stops, mode=car.mode, yellow=yellow, pit=pit,
                restart=restart, clean_green=green and not restart))
            if green:
                self.green_age += 1
                if restart:
                    self.restart_laps -= 1
        self.lap_yellow = bool(self.caution_remaining)
        self.lap_pit = bool(car.pit_remaining)
        self.start_fuel, self.start_tires = car.fuel, car.tires
        return crossing


def percentile(values, fraction):
    values = sorted(values)
    position = (len(values)-1)*fraction
    lo, hi = math.floor(position), math.ceil(position)
    return values[lo]+(values[hi]-values[lo])*(position-lo)


def stats(values, prefix):
    values = [float(v) for v in values if v is not None]
    result = {f'{prefix}_{key}': None for key in ('avg', 'min', 'max', 'median', 'p10', 'p90')}
    if values:
        for key, value in dict(avg=mean(values), min=min(values), max=max(values),
                               median=median(values), p10=percentile(values, .1),
                               p90=percentile(values, .9)).items():
            result[f'{prefix}_{key}'] = round(value, 6)
    return result


def add_drop_off(rows):
    """Normalize each tire stint to its first three eligible observed laps."""
    groups = {}
    for row in sorted(rows, key=lambda r: r['lap']):
        if row.get('clean_green') and row.get('stint') is not None:
            groups.setdefault(row['stint'], []).append(row['lap_time_s'])
    for row in rows:
        baseline = groups.get(row.get('stint'), [])[:3]
        row['baseline_samples'] = len(baseline)
        row['stint_baseline_s'] = round(median(baseline), 6) if baseline else None
        row['drop_off_s'] = (round(row['lap_time_s']-median(baseline), 6)
                             if baseline and row.get('clean_green') else None)
    return rows


def read_real_laps(path):
    """Import an explicitly prepared CSV for the same single driver/event."""
    rows, seen = [], set()
    with Path(path).open(newline='', encoding='utf-8-sig') as handle:
        reader = csv.DictReader(handle)
        if not {'lap', 'lap_time_s'} <= set(reader.fieldnames or []):
            raise ValueError('Real CSV requires lap and lap_time_s columns.')
        for row in reader:
            lap = int(row['lap'])
            parts = row['lap_time_s'].strip().split(':')
            if len(parts) not in (1, 2):
                raise ValueError('Lap times must be seconds or minutes:seconds.')
            seconds = float(parts[-1])+(60*float(parts[0]) if len(parts) == 2 else 0)
            if lap < 1 or lap in seen or not math.isfinite(seconds) or seconds <= 0:
                raise ValueError('Real laps must be unique, positive laps with finite positive times.')
            seen.add(lap)
            flag = row.get('clean_green', '').strip().casefold()
            if flag not in ('', 'true', 'false', '1', '0'):
                raise ValueError('clean_green must be true, false, 1, 0, or blank.')
            age = row.get('green_tire_age', '').strip()
            if age and int(age) < 0:
                raise ValueError('green_tire_age must be nonnegative.')
            rows.append(dict(lap=lap, lap_time_s=seconds,
                clean_green=None if not flag else flag in ('true', '1'),
                stint=row.get('stint', '').strip() or None,
                green_tire_age=int(age) if age else None))
    if not rows:
        raise ValueError('Real CSV contains no laps.')
    return add_drop_off(rows)


def build_summary_rows(rows, outcomes, real_rows=()):
    summaries = [dict(row_type='simulation', **r) for r in outcomes]
    identity = {key: rows[0][key] for key in CONTEXT[2:] if rows and key in rows[0]}
    for kind, key in (('race_lap', 'lap'), ('tire_age', 'green_tire_age')):
        groups = {}
        for row in rows:
            if row[key] is not None and (kind == 'race_lap' or row['clean_green']):
                groups.setdefault(row[key], []).append(row)
        real_groups = {}
        for row in real_rows:
            if row.get(key) is not None and (kind == 'race_lap' or row['clean_green']):
                real_groups.setdefault(row[key], []).append(row)
        for value, samples in sorted(groups.items()):
            clean = [r for r in samples if r['clean_green']]
            summary = dict(row_type=kind, **identity, **{key: value}, samples=len(samples),
                simulations=len({r['sim'] for r in samples}), clean_samples=len(clean),
                **stats([r['lap_time_s'] for r in samples], 'lap_time_s'),
                **stats([r['lap_time_s'] for r in clean], 'clean_lap_time_s'),
                **stats([r['drop_off_s'] for r in clean], 'drop_off_s'))
            observed = real_groups.get(value, [])
            observed_clean = [r for r in observed if r['clean_green']]
            summary.update(real_samples=len(observed), real_clean_samples=len(observed_clean),
                **stats([r['lap_time_s'] for r in observed], 'real_lap_time_s'),
                **stats([r['lap_time_s'] for r in observed_clean], 'real_clean_lap_time_s'),
                **stats([r['drop_off_s'] for r in observed_clean], 'real_drop_off_s'))
            actual_clean = summary['real_clean_lap_time_s_median']
            simulated_clean = summary['clean_lap_time_s_median']
            summary['real_minus_sim_clean_lap_time_s'] = (round(actual_clean-simulated_clean, 6)
                if actual_clean is not None and simulated_clean is not None else None)
            simulated = summary['drop_off_s_median']
            actual = summary['real_drop_off_s_median']
            summary['real_minus_sim_drop_off_s'] = (round(actual-simulated, 6)
                if actual is not None and simulated is not None else None)
            # Raw lap-index comparisons remain useful when real flags are
            # absent, but are explicitly separate from clean-pace comparisons.
            summary['real_minus_sim_lap_time_s'] = (round(
                summary['real_lap_time_s_median']-summary['lap_time_s_median'], 6)
                if observed else None)
            summaries.append(summary)
    return summaries


def plot_report(rows, outcomes, real_rows, laps, destination, title):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator
    import numpy as np

    values = np.full((len(outcomes), laps), np.nan)
    for row in rows:
        values[row['sim'], row['lap']-1] = row['lap_time_s']
    clean_times = [r['lap_time_s'] for r in rows if r['clean_green']]
    scale = clean_times or [r['lap_time_s'] for r in rows]
    fig, axes = plt.subplots(3, 1, figsize=(16, 12), constrained_layout=True)
    cmap = plt.get_cmap('viridis').copy(); cmap.set_bad('#ddd')
    image = axes[0].imshow(values, aspect='auto', interpolation='nearest', cmap=cmap,
        extent=(.5, laps+.5, len(outcomes)+.5, .5),
        vmin=percentile(scale, .05) if scale else 0,
        vmax=percentile(scale, .95) if scale else 1)
    fig.colorbar(image, ax=axes[0], label='Lap time (s); scale clipped to clean-lap 5–95%')
    axes[0].set(xlabel='Race lap', ylabel='Simulation (1-based)', title=title+' — gray = no completed lap')
    axes[0].xaxis.set_major_locator(MaxNLocator(integer=True))
    if len(outcomes) == 1:
        axes[0].set_yticks([1])
    else:
        axes[0].yaxis.set_major_locator(MaxNLocator(integer=True))
    summaries = build_summary_rows(rows, [])
    for ax, kind, key, metric, ylabel in (
        (axes[1], 'race_lap', 'lap', 'clean_lap_time_s', 'Clean lap time (s)'),
        (axes[2], 'tire_age', 'green_tire_age', 'drop_off_s', 'Loss vs early-stint baseline (s)')):
        selected = [r for r in summaries if r['row_type'] == kind and r[f'{metric}_median'] is not None]
        indexed = {r[key]: r for r in selected}
        x = list(range(1, laps+1)) if kind == 'race_lap' else list(range(max(indexed, default=-1)+1))
        def series(suffix):
            return [indexed[k][f'{metric}_{suffix}'] if k in indexed else math.nan for k in x]
        ax.plot(x, series('median'), label='Simulation median')
        ax.fill_between(x, series('p10'), series('p90'), alpha=.2, label='Simulation 10–90%')
        real_groups = {}
        for row in real_rows:
            value = row.get('lap_time_s' if kind == 'race_lap' else 'drop_off_s')
            if row.get(key) is not None and value is not None and (kind == 'race_lap' or row['clean_green']):
                real_groups.setdefault(row[key], []).append(value)
        if real_groups:
            ax.plot(sorted(real_groups), [median(real_groups[k]) for k in sorted(real_groups)],
                    color='tomato', label='Real laps (all flags)' if kind == 'race_lap' else 'Real stint median')
        ax.set(xlabel='Race lap' if kind == 'race_lap' else 'Green laps on tires (zero-based)', ylabel=ylabel)
        ax.xaxis.set_major_locator(MaxNLocator(integer=True))
        if kind == 'race_lap':
            ax.set_xlim(.5, laps+.5)
        ax.grid(alpha=.2); ax.legend()
    fig.savefig(destination, dpi=150); plt.close(fig)


def run_lap_time_analysis(sims=SIMS, laps=LAPS, driver=DRIVER, series_id=SERIES_ID,
        track_id=TRACK_ID, seed=BASE_SEED, raw_output_path=RAW_OUTPUT_PATH,
        summary_output_path=SUMMARY_OUTPUT_PATH, matrix_output_path=MATRIX_OUTPUT_PATH,
        real_laps_path=None, plot_output_path=None, max_hours=12, tire_pace_loss_scale=None, late_tire_relief=None):
    if sims < 1 or not math.isfinite(max_hours) or max_hours <= 0:
        raise ValueError('sims and max_hours must be positive.')
    world = build_new_world()
    state = world.series_states[series_id]
    matches = [d for d in state.drivers.values() if d.id in state.active_driver_ids() and
               driver.casefold() in (d.id.casefold(), f'{d.first_name} {d.last_name}'.casefold())]
    if len(matches) != 1:
        raise ValueError(f'Choose an active {series_id} driver by ID or full name: {driver}')
    selected = matches[0]
    track = next((t for t in state.schedule if t and t.id == track_id), None)
    if track is None:
        raise ValueError(f'Track not in {series_id} schedule: {track_id}')
    # Validate before opening/truncating any report destination.
    prototype = ObservedRace(state, track, selected.id, laps, seed)
    if tire_pace_loss_scale is not None:
        if not math.isfinite(tire_pace_loss_scale) or not 0<=tire_pace_loss_scale<=1 or not prototype.motion:
            raise ValueError('tire_pace_loss_scale requires Charlotte and a value between 0 and 1.')
        prototype.motion.config['tire_pace_loss_scale']=tire_pace_loss_scale
        prototype.motion.config['late_tire_relief']=0.0
    if late_tire_relief is not None:
        if not math.isfinite(late_tire_relief) or not 0<=late_tire_relief<=1 or not prototype.motion:
            raise ValueError('late_tire_relief requires Charlotte and a value between 0 and 1.')
        prototype.motion.config['late_tire_relief']=late_tire_relief
    deadline = math.floor(max_hours*3600/prototype.step_seconds)*prototype.step_seconds
    if deadline < prototype.step_seconds:
        raise ValueError('max_hours must allow at least one simulation step.')
    real_path = (PROJECT_ROOT / real_laps_path).resolve() if real_laps_path else None
    real_rows = read_real_laps(real_path) if real_path else []
    outputs = [(PROJECT_ROOT / p).resolve() for p in
               (raw_output_path, summary_output_path, matrix_output_path)]
    plot_path = (PROJECT_ROOT / plot_output_path).resolve() if plot_output_path else None
    destinations = outputs + ([plot_path] if plot_path else [])
    if len(set(destinations)) != len(destinations) or real_path in destinations:
        raise ValueError('Output paths must be distinct and must not overwrite the real CSV.')
    if plot_path:
        import importlib.util
        if importlib.util.find_spec('matplotlib') is None or importlib.util.find_spec('numpy') is None:
            raise ValueError('--plot requires matplotlib and numpy.')
    config = prototype.motion.config if prototype.motion else prototype.profile
    fingerprint = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    for path in destinations:
        path.parent.mkdir(parents=True, exist_ok=True)
    all_rows, outcomes = [], []
    matrix_fields = [*CONTEXT, 'status', *(f'lap_{lap:03d}' for lap in range(1, laps+1))]
    with outputs[0].open('w', newline='', encoding='utf-8') as raw, outputs[2].open('w', newline='', encoding='utf-8') as matrix:
        raw_writer = csv.DictWriter(raw, fieldnames=RAW_FIELDS); raw_writer.writeheader()
        matrix_writer = csv.DictWriter(matrix, fieldnames=matrix_fields); matrix_writer.writeheader()
        for sim in range(sims):
            sim_seed = stable_seed('lap-times', seed, sim, series_id, track_id, selected.id)
            race = ObservedRace(state, track, selected.id, laps, sim_seed)
            if tire_pace_loss_scale is not None:
                race.motion.config['tire_pace_loss_scale']=tire_pace_loss_scale
                race.motion.config['late_tire_relief']=0.0
            if late_tire_relief is not None:
                race.motion.config['late_tire_relief']=late_tire_relief
            while not race.finished and not race.player.retired and race.player.finish_time is None and race.time < deadline-1e-9:
                race.advance(min(180, deadline-race.time))
            c = race.player
            context = dict(zip(CONTEXT, (sim, sim_seed, state.year, series_id, track_id,
                selected.id, f'{selected.first_name} {selected.last_name}', fingerprint)))
            rows = [dict(**context, **row) for row in add_drop_off(race.lap_rows)]
            status = 'retired' if c.retired else 'finished' if c.finish_time is not None else 'time_limit'
            outcome = dict(**context, status=status, retirement=c.retired,
                base_seed=seed, field_size=len(race.cars), driver_rating=c.rating,
                driver_consistency=c.consistency, driver_reliability=c.reliability,
                pit_crew=c.pit_crew, real_laps_source=str(real_path) if real_path else None,
                tire_pace_loss_scale=race.motion.config.get('tire_pace_loss_scale',1.0) if race.motion else None,
                late_tire_relief=race.motion.config.get('late_tire_relief',0.0) if race.motion else None,
                laps_completed=len(rows), missing_laps=laps-len(rows),
                position=race.order().index(c)+1, stops=c.stops, cautions=race.cautions,
                race_time_s=round(race.time, 3), finish_time_s=c.finish_time)
            raw_writer.writerows(rows); raw.flush()
            matrix_writer.writerow(dict(**context, status=status,
                **{f"lap_{r['lap']:03d}": r['lap_time_s'] for r in rows})); matrix.flush()
            all_rows.extend(rows); outcomes.append(outcome)
            print(f'Completed simulation {sim+1}/{sims}: {status}, {len(rows)}/{laps} laps, seed {sim_seed}', flush=True)
    summaries = build_summary_rows(all_rows, outcomes, real_rows)
    write_csv(summaries, outputs[1])
    if plot_path:
        plot_report(all_rows, outcomes, real_rows, laps, plot_path,
                    f'{context["name"]} at {track.name}: {sims} '+('race' if sims == 1 else 'races'))
    for label, path in zip(('Raw output', 'Summary output', 'Matrix output'), outputs):
        print(f'{label}: {path}')
    if plot_path:
        print(f'Plot output: {plot_path}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sims', type=positive_int, default=SIMS)
    parser.add_argument('--laps', type=positive_int, default=LAPS)
    parser.add_argument('--driver', default=DRIVER, help='Active driver ID or full name.')
    parser.add_argument('--series', default=SERIES_ID)
    parser.add_argument('--track', default=TRACK_ID)
    parser.add_argument('--seed', type=int, default=BASE_SEED)
    parser.add_argument('--max-hours', type=float, default=12)
    parser.add_argument('--tire-pace-loss-scale', type=float,
                        help='Charlotte-only pace-loss override: 1 reproduces the old tire effect; resource wear is unchanged.')
    parser.add_argument('--late-tire-relief', type=float, help='Charlotte late-loss flattening, 0 to 1; 0 keeps uniform scaling. A pace-scale override alone disables relief for legacy replay.')
    parser.add_argument('--raw-output', default=RAW_OUTPUT_PATH)
    parser.add_argument('--summary-output', default=SUMMARY_OUTPUT_PATH)
    parser.add_argument('--matrix-output', default=MATRIX_OUTPUT_PATH)
    parser.add_argument('--real-laps', help='Prepared CSV for this one driver and real event.')
    parser.add_argument('--plot', action='store_true', help='Also save a PNG heatmap and comparison charts.')
    parser.add_argument('--plot-output', default=PLOT_OUTPUT_PATH)
    args = parser.parse_args()
    try:
        run_lap_time_analysis(args.sims, args.laps, args.driver, args.series, args.track,
            args.seed, args.raw_output, args.summary_output, args.matrix_output,
            args.real_laps, args.plot_output if args.plot else None, args.max_hours,
            args.tire_pace_loss_scale, args.late_tire_relief)
    except (ValueError, KeyError) as exc:
        parser.error(str(exc))
