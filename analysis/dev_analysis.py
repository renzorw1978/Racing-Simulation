"""Audit ten years of development, including annual generated rookie cohorts.

This isolates development: no races, transfers, or retirements are simulated.
Signed drivers receive full-season starts; unsigned rookies receive no starts.
"""

from __future__ import annotations

import argparse
import copy
import csv
from pathlib import Path
import statistics
from typing import Any

from analysis.common import PROJECT_ROOT, positive_int, stable_seed
from engine.dev import run_offseason_progression, trait_development_limits
from engine.world_factory import build_new_world
from engine.rookies import add_rookies


RAW_OUTPUT = "analysis/output/dev_analysis_raw.csv"
SUMMARY_OUTPUT = "analysis/output/dev_analysis_summary.csv"
SIMS = 10
YEARS = 10
RATING_FIELDS = (
    "intermediate", "short_intermediate", "short", "road", "speedway",
    "super", "consistency", "clutch", "aggression",
)


def _visible_rating(driver, field: str) -> int:
    return driver.ratings[field] if field in driver.ratings else getattr(driver, field)


def driver_snapshot(driver) -> dict[str, Any]:
    trait_limits = trait_development_limits(driver)
    snapshot: dict[str, Any] = {
        "overall": round(driver.overall(), 4),
        "age": driver.age,
        "potential": driver.potential,
        "dev_rate": driver.dev_rate,
        "peak_age_start": driver.peak_age_start,
        "peak_age_end": driver.peak_age_end,
        "starts": driver.starts,
        "clutch_potential": driver.clutch_potential,
        "consistency_limit": trait_limits["consistency"],
        "clutch_limit": trait_limits["clutch"],
    }
    for field in RATING_FIELDS:
        visible = _visible_rating(driver, field)
        progress = float(driver.development_progress.get(field, 0.0))
        snapshot[field] = visible
        snapshot[f"{field}_progress"] = round(progress, 6)
        snapshot[f"{field}_effective"] = round(visible + progress, 6)
    return snapshot


def build_summary_rows(raw_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[int, str, str], list[dict[str, Any]]] = {}
    for row in raw_rows:
        grouped.setdefault((row["sim"], row["series_id"], row["driver_id"]), []).append(row)

    metrics = ["overall_delta"]
    metrics.extend(f"{field}_delta" for field in RATING_FIELDS)
    metrics.extend(f"{field}_effective_delta" for field in RATING_FIELDS)

    summary_rows: list[dict[str, Any]] = []
    for (sim, series_id, driver_id), rows in grouped.items():
        summary: dict[str, Any] = {
            "sim": sim,
            "driver_origin": rows[0]["driver_origin"],
            "archetype": rows[0]["archetype"],
            "entry_year": rows[0]["entry_year"],
            "first_season_year": rows[0]["season_year"],
            "last_season_year": rows[-1]["season_year"],
            "age_after": rows[-1]["age_after"],
            "series_id": series_id,
            "series_name": rows[0]["series_name"],
            "driver_id": driver_id,
            "name": rows[0]["name"],
            "samples": len(rows),
            "age_before": rows[0]["age_before"],
            "potential": rows[0]["potential"],
            "dev_rate": rows[0]["dev_rate"],
            "participation_rate": rows[0]["participation_rate"],
        }
        for field in ("overall", *RATING_FIELDS):
            summary[f"{field}_initial"] = rows[0][f"{field}_before"]
            summary[f"{field}_final"] = rows[-1][f"{field}_after"]
            summary[f"{field}_net_change"] = round(summary[f"{field}_final"] - summary[f"{field}_initial"], 4)
        for metric in metrics:
            values = [float(row[metric]) for row in rows]
            summary[f"{metric}_avg"] = round(statistics.mean(values), 4)
            summary[f"{metric}_min"] = min(values)
            summary[f"{metric}_max"] = max(values)
        summary_rows.append(summary)
    return summary_rows


def _development_year(world, sim: int, season_index: int, created: dict, entry_year: int) -> list[dict[str, Any]]:
    raw_rows: list[dict[str, Any]] = []
    for series_id, state in world.series_states.items():
        scheduled_races = sum(track is not None for track in state.schedule)
        # Model the normal offseason after a completed season. Development
        # now uses starts to award consistency experience.
        active_ids = set(state.active_driver_ids())
        for driver in state.drivers.values():
            driver.starts = scheduled_races if driver.id in active_ids else 0

        snapshots = {driver.id: driver_snapshot(driver) for driver in state.drivers.values()}
        sim_seed = stable_seed("development", sim, season_index, series_id)
        run_offseason_progression(state, seed=sim_seed)

        for driver in state.drivers.values():
            before = snapshots[driver.id]
            after = driver_snapshot(driver)
            row: dict[str, Any] = {
                "sim": sim,
                "sim_seed": sim_seed,
                "season_index": season_index,
                "driver_origin": "generated" if driver.id in created else "starting_roster",
                "entry_year": created.get(driver.id, {}).get("entry_year", entry_year),
                "archetype": created.get(driver.id, {}).get("archetype", ""),
                "season_year": state.year,
                "series_id": series_id,
                "series_name": state.series_name,
                "driver_id": driver.id,
                "name": f"{driver.first_name} {driver.last_name}",
                "age_before": before["age"],
                "age_after": after["age"],
                "potential": before["potential"],
                "dev_rate": before["dev_rate"],
                "peak_age_start": before["peak_age_start"],
                "peak_age_end": before["peak_age_end"],
                "starts": before["starts"],
                "scheduled_races": scheduled_races,
                "participation_rate": round(before["starts"] / max(1, scheduled_races), 4),
                "clutch_potential_before": before["clutch_potential"],
                "clutch_potential_after": after["clutch_potential"],
                "consistency_limit_before": before["consistency_limit"],
                "consistency_limit_after": after["consistency_limit"],
                "clutch_limit_before": before["clutch_limit"],
                "clutch_limit_after": after["clutch_limit"],
                "consistency_gap_to_limit_before": round(
                    before["consistency_limit"] - before["consistency_effective"], 4
                ),
                "consistency_gap_to_limit_after": round(
                    after["consistency_limit"] - after["consistency_effective"], 4
                ),
                "clutch_gap_to_limit_before": round(
                    before["clutch_limit"] - before["clutch_effective"], 4
                ),
                "clutch_gap_to_limit_after": round(
                    after["clutch_limit"] - after["clutch_effective"], 4
                ),
                "overall_before": before["overall"],
                "overall_after": after["overall"],
                "overall_delta": round(after["overall"] - before["overall"], 4),
            }
            for field in RATING_FIELDS:
                row[f"{field}_before"] = before[field]
                row[f"{field}_after"] = after[field]
                row[f"{field}_delta"] = after[field] - before[field]
                row[f"{field}_progress_before"] = before[f"{field}_progress"]
                row[f"{field}_progress_after"] = after[f"{field}_progress"]
                row[f"{field}_effective_delta"] = round(
                    after[f"{field}_effective"] - before[f"{field}_effective"], 4
                )
            raw_rows.append(row)
    return raw_rows


def run_dev_analysis(
    sims: int = SIMS,
    raw_output_path: str = RAW_OUTPUT,
    summary_output_path: str = SUMMARY_OUTPUT,
    years: int = YEARS,
) -> None:
    if sims < 1 or years < 1:
        raise ValueError("sims and years must be at least 1")
    destinations = []
    for output in (raw_output_path, summary_output_path):
        path = Path(output)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        destinations.append(path.resolve())
    if destinations[0] == destinations[1]:
        raise ValueError("raw and summary outputs must be different files")
    base_world = build_new_world()
    for path in destinations:
        path.parent.mkdir(parents=True, exist_ok=True)
    # Stream each trial to disk rather than retaining all 300 ten-year runs.
    with destinations[0].open("w", newline="", encoding="utf-8") as raw_handle, destinations[1].open("w", newline="", encoding="utf-8") as summary_handle:
        raw_writer = summary_writer = None
        for sim in range(sims):
            world = copy.deepcopy(base_world)
            entry_year = world.year
            created = {}
            trial_rows = []
            for season_index in range(1, years + 1):
                for rookie in add_rookies(world, seed=stable_seed("development-rookies", sim, world.year)):
                    created[rookie["driver_id"]] = {**rookie, "entry_year": world.year}
                rows = _development_year(world, sim, season_index, created, entry_year)
                if rows and raw_writer is None:
                    raw_writer = csv.DictWriter(raw_handle, fieldnames=list(rows[0]))
                    raw_writer.writeheader()
                if rows:
                    raw_writer.writerows(rows)
                trial_rows.extend(rows)
                world.year += 1
                for state in world.series_states.values():
                    state.year = world.year
            summaries = build_summary_rows(trial_rows)
            if summaries and summary_writer is None:
                summary_writer = csv.DictWriter(summary_handle, fieldnames=list(summaries[0]))
                summary_writer.writeheader()
            if summaries:
                summary_writer.writerows(summaries)
            print(f"Completed simulation {sim + 1}/{sims} ({years} years)", flush=True)
    print(f"Raw output:     {destinations[0]}")
    print(f"Summary output: {destinations[1]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--years", type=positive_int, default=YEARS)
    parser.add_argument("--sims", type=positive_int, default=SIMS)
    parser.add_argument("--raw-output", default=RAW_OUTPUT)
    parser.add_argument("--summary-output", default=SUMMARY_OUTPUT)
    args = parser.parse_args()
    run_dev_analysis(args.sims, args.raw_output, args.summary_output, years=args.years)
