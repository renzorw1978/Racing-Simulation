"""Audit saved baseline/candidate runs using the Larson stint-window method.

Uses clean contiguous post-stop stretches, an early median at stint laps 4–8,
and late medians at 26–30 and 36–40. Reference stints are the curated Actual
rows from all_stints_vs_opening.csv, not an inferred flag filter on raw laps.
"""
from __future__ import annotations

import argparse
import csv
import math
from collections import defaultdict
from pathlib import Path
from statistics import median

from analysis.common import PROJECT_ROOT, write_csv

FOLDER = 'analysis/output/tire_pace_calibration'


def read_rows(path):
    with (PROJECT_ROOT / path).open(newline='', encoding='utf-8-sig') as handle:
        return list(csv.DictReader(handle))


def contiguous_stints(rows):
    grouped = defaultdict(list)
    for row in rows:
        if int(row['stint']) > 0:
            grouped[str(row['sim']), str(row['stint'])].append(row)
    result = {}
    for key, group in grouped.items():
        times, previous = [], None
        for row in sorted(group, key=lambda r: int(r['lap'])):
            clean = str(row['clean_green']).strip().lower() in ('true', '1', 't')
            value, lap = float(row['lap_time_s']), int(row['lap'])
            usable = clean and math.isfinite(value) and value > 0
            if not times:
                if not usable:
                    continue
            elif not usable or lap != previous+1:
                break
            times.append(value); previous = lap
        if times:
            result[key] = times
    return result


def build_window_report(datasets):
    """Return per-stint windows and equal-stint-weight summary statistics."""
    raw, summaries = [], []
    paired = {k for k,v in datasets['baseline_same_seeds'].items() if len(v)>=40}
    paired &= {k for k,v in datasets['candidate'].items() if len(v)>=40}
    for label, stints in datasets.items():
        for cohort in ('all_stints', 'reached_40', 'paired_reached_40'):
            if cohort == 'paired_reached_40' and label not in ('baseline_same_seeds', 'candidate'):
                continue
            keys = set(stints)
            if cohort == 'reached_40':keys = {k for k in keys if len(stints[k])>=40}
            if cohort == 'paired_reached_40':keys &= paired
            for lo,hi in ((26,30),(36,40)):
                observations = []
                for key in sorted(keys):
                    times = stints[key]
                    eligible = len(times)>=hi
                    early = median(times[3:8]) if len(times)>=8 else None
                    late = median(times[lo-1:hi]) if eligible else None
                    row = dict(dataset=label, cohort=cohort, late_window=f'{lo}-{hi}',
                        run=key[0], stint=key[1], stretch_laps=len(times), eligible=eligible,
                        early_s=early, late_s=late,
                        falloff_s=late-early if eligible else None)
                    raw.append(row)
                    if eligible:observations.append(row)
                summaries.append(dict(dataset=label, cohort=cohort, late_window=f'{lo}-{hi}',
                    stints_total=len(stints), cohort_stints=len(keys), stints_used=len(observations),
                    runs_used=len({r['run'] for r in observations}),
                    early_s_median=median([r['early_s'] for r in observations]) if observations else None,
                    falloff_s_median=median([r['falloff_s'] for r in observations]) if observations else None))
    reference = {(r['cohort'],r['late_window']):r for r in summaries if r['dataset']=='reference'}
    for row in summaries:
        key = ('reached_40' if row['cohort']=='paired_reached_40' else row['cohort'],row['late_window'])
        actual = reference.get(key,{}).get('falloff_s_median')
        simulated = row['falloff_s_median']
        row['reference_falloff_s_median'] = actual
        row['extra_sim_falloff_s'] = (simulated-actual if row['dataset']!='reference' and
            actual is not None and simulated is not None else None)
    return raw, summaries


def compare_reports(baseline, candidate, reference_stints, raw_output, summary_output):
    inputs = [(PROJECT_ROOT / p).resolve() for p in (baseline,candidate,reference_stints)]
    outputs = [(PROJECT_ROOT / p).resolve() for p in (raw_output,summary_output)]
    if outputs[0]==outputs[1] or set(inputs)&set(outputs):
        raise ValueError('Report destinations must be distinct from each other and the inputs.')
    old, new, real = [read_rows(path) for path in inputs]
    def contexts(rows):
        result = {}
        for row in rows:
            context = tuple(row[k] for k in ('sim_seed','driver_id','track_id','season_year'))
            if row['sim'] in result and result[row['sim']] != context:
                raise ValueError('Mixed simulation contexts in a raw input.')
            result[row['sim']] = context
        return result
    old_context, new_context = contexts(old), contexts(new)
    if not new_context or any(old_context.get(k)!=v for k,v in new_context.items()):
        raise ValueError('Candidate trials must match baseline simulation IDs, seeds, driver and track.')
    reference = [dict(sim=r['run'], stint=r['stint'], lap=r['race_lap'],
                      lap_time_s=r['time_s'], clean_green=True)
                 for r in real if r['source']=='Actual']
    datasets = dict(reference=contiguous_stints(reference), baseline_all=contiguous_stints(old),
        baseline_same_seeds=contiguous_stints([r for r in old if r['sim'] in new_context]),
        candidate=contiguous_stints(new))
    if not datasets['reference']:
        raise ValueError('Reference CSV has no curated Actual post-stop stints.')
    raw, summary = build_window_report(datasets)
    write_csv(raw, outputs[0]); write_csv(summary, outputs[1])
    for row in summary:
        value = row['extra_sim_falloff_s']
        if row['dataset']!='reference':
            print(f"{row['dataset']} / {row['cohort']} / {row['late_window']}: "
                  f"{row['stints_used']}/{row['cohort_stints']} stints; "
                  f"extra falloff {value:+.3f} s" if value is not None else
                  f"{row['dataset']} / {row['cohort']} / {row['late_window']}: no eligible comparison")
    print(f'Raw output: {outputs[0]}\nSummary output: {outputs[1]}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', default='analysis/output/lap_time_analysis_raw.csv')
    parser.add_argument('--candidate', default=FOLDER+'/candidate_raw.csv')
    parser.add_argument('--reference-stints', default='analysis/output/all_stints_vs_opening.csv')
    parser.add_argument('--raw-output', default=FOLDER+'/falloff_comparison_raw.csv')
    parser.add_argument('--summary-output', default=FOLDER+'/falloff_comparison_summary.csv')
    args = parser.parse_args()
    compare_reports(args.baseline,args.candidate,args.reference_stints,args.raw_output,args.summary_output)
