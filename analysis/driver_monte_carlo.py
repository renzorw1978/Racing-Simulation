from __future__ import annotations

import copy
import argparse
import csv
import statistics
from pathlib import Path
from typing import Any

from analysis.common import (
    PROJECT_ROOT,
    driver_entry_context,
    positive_int,
    simulate_world_season,
    write_csv,
)
from engine import playoffs
from engine.world_factory import build_new_world


RAW_OUTPUT_PATH = "analysis/output/driver_monte_carlo_raw.csv"
SUMMARY_OUTPUT_PATH = "analysis/output/driver_monte_carlo_summary.csv"
RACE_OUTPUT_PATH = "analysis/output/driver_monte_carlo_races_raw.csv"
SEASONS_TO_SIM = 300

RACE_FIELDS = [
    "sim", "sim_seed", "season_index", "season_year", "series_id", "series_name",
    "championship_format", "stage_racing",
    "race_number", "round", "race_seed", "track_id", "track_name", "track_type",
    "driver_key", "driver_id", "name", "team_id", "team_name", "entry_id", "car_number",
    "driver_track_rating", "consistency", "aggression", "clutch",
    "team_equipment", "team_reliability", "team_pit_crew", "postseason_status",
    "finish_pos", "dnf", "finish_pts", "stage1_pos", "stage1_pts",
    "stage2_pos", "stage2_pts", "earned", "points_after", "standings_pos_after",
    "sponsor_id", "sponsor_name",
]


def collect_race_rows(state, sim: int, race_seed: int) -> list[dict[str, Any]]:
    """Export the latest race using the engine's recorded points and standings."""
    record = state.race_history[-1]
    ranks = {did: pos for pos, did in enumerate(record["standings_after"], 1)}
    dnfs = set(record["dnfs"])
    rows = []
    for did in record["order"]:
        driver = state.drivers[did]
        team = state.teams[driver.team_id]
        entry_context = driver_entry_context(state, driver)
        postseason_status = (
            playoffs.status(state, did)
            if playoffs.enabled(state)
            else "Chase" if did in state.chase_driver_ids else ""
        )
        rows.append({
            "sim": sim,
            "sim_seed": sim,
            "season_index": 1,
            "season_year": record["year"],
            "series_id": state.series_id,
            "series_name": state.series_name,
            "championship_format": state.championship_format,
            "stage_racing": state.stage_racing,
            "race_number": len(state.race_history),
            "round": record["round"],
            "race_seed": race_seed,
            "track_id": record["track_id"],
            "track_name": record["track_name"],
            "track_type": record["track_type"],
            "driver_key": f"{state.series_id}:{did}",
            "driver_id": did,
            "name": f"{driver.first_name} {driver.last_name}",
            "team_id": driver.team_id,
            "team_name": team.organization or team.name,
            **entry_context,
            "driver_track_rating": driver.rating_for(record["track_type"]),
            "consistency": driver.consistency,
            "aggression": driver.aggression,
            "clutch": driver.clutch,
            "team_equipment": team.equipment,
            "team_reliability": team.reliability,
            "team_pit_crew": team.pit_crew,
            "postseason_status": postseason_status,
            "dnf": did in dnfs,
            **record["pts_breakdown"][did],
            "points_after": record["points_after"][did],
            "standings_pos_after": ranks[did],
            **record.get("driver_sponsors", {}).get(
                did, {"sponsor_id": None, "sponsor_name": ""}
            ),
        })
    return rows


def simulate_full_world_season(base_world, seed: int | None = None, on_race_complete=None):
    """
    Deep-copy the supplied world, sim one full season for every series,
    and return the finished world.
    """
    world = copy.deepcopy(base_world)
    simulate_world_season(world, seed=seed, on_race_complete=on_race_complete)
    return world


def collect_driver_stats(world) -> dict[str, dict[str, Any]]:
    """
    Collect end-of-season stats for every driver across all series.
    Key is series_id + driver_id so IDs stay unique in output even if you
    later reuse IDs across series.
    """
    out: dict[str, dict[str, Any]] = {}

    for series_id, state in world.series_states.items():
        for did, d in state.drivers.items():
            finishes = list(getattr(d, "finish_history", []))
            avg_finish = d.avg_finish if getattr(d, "starts", 0) > 0 else None
            best_finish = min(finishes) if finishes else None
            worst_finish = max(finishes) if finishes else None

            team_name = None
            if getattr(d, "team_id", None) and d.team_id in state.teams:
                team = state.teams[d.team_id]
                team_name = team.organization or team.name
            entry_context = driver_entry_context(state, d)

            key = f"{series_id}:{did}"

            out[key] = {
                "driver_key": key,
                "driver_id": d.id,
                "name": f"{d.first_name} {d.last_name}",
                "series_id": series_id,
                "series_name": state.series_name,
                "team_id": getattr(d, "team_id", None),
                "team_name": team_name,
                **entry_context,
                "championship_format": state.championship_format,
                "stage_racing": state.stage_racing,
                "age": getattr(d, "age", None),
                "overall": round(d.overall(), 4),
                "potential": getattr(d, "potential", None),
                "consistency": d.consistency,
                "aggression": d.aggression,
                "clutch": d.clutch,
                "clutch_potential": d.clutch_potential,
                "final_standings_pos": getattr(d, "final_standings_pos", None),
                "points": getattr(d, "points", 0),
                "wins": getattr(d, "wins", 0),
                "starts": getattr(d, "starts", 0),
                "top5": getattr(d, "top5", 0),
                "top10": getattr(d, "top10", 0),
                "dnf_count": getattr(d, "dnf_count", 0),
                "avg_finish": avg_finish,
                "best_finish": best_finish,
                "worst_finish": worst_finish,
            }

    return out


def summarize_driver_runs(all_runs: list[dict[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    if not all_runs:
        return []

    all_keys = sorted(all_runs[0].keys())

    numeric_fields = [
        "age",
        "overall",
        "potential",
        "consistency",
        "aggression",
        "clutch",
        "clutch_potential",
        "final_standings_pos",
        "points",
        "wins",
        "starts",
        "top5",
        "top10",
        "dnf_count",
        "avg_finish",
        "best_finish",
        "worst_finish",
    ]

    rows: list[dict[str, Any]] = []

    for key in all_keys:
        first = all_runs[0][key]

        row: dict[str, Any] = {
            "driver_key": first["driver_key"],
            "driver_id": first["driver_id"],
            "name": first["name"],
            "series_id": first["series_id"],
            "series_name": first["series_name"],
            "team_id": first["team_id"],
            "team_name": first["team_name"],
            "entry_id": first["entry_id"],
            "car_number": first["car_number"],
            "championship_format": first["championship_format"],
            "stage_racing": first["stage_racing"],
            "samples": sum(key in run for run in all_runs),
        }

        for field in numeric_fields:
            values = [
                run[key][field]
                for run in all_runs
                if key in run and run[key][field] is not None
            ]

            if not values:
                row[f"{field}_avg"] = None
                row[f"{field}_min"] = None
                row[f"{field}_max"] = None
            else:
                row[f"{field}_avg"] = round(statistics.mean(values), 4)
                row[f"{field}_min"] = min(values)
                row[f"{field}_max"] = max(values)

        rows.append(row)

    return rows


def build_raw_rows(
    all_runs: list[dict[str, dict[str, Any]]],
    season_year: int,
) -> list[dict[str, Any]]:
    """Flatten each simulated driver-season into one CSV row."""
    rows: list[dict[str, Any]] = []
    for sim, run in enumerate(all_runs):
        for driver_key in sorted(run):
            rows.append({
                "sim": sim,
                "sim_seed": sim,
                "season_index": 1,
                "season_year": season_year,
                **run[driver_key],
            })
    return rows


def run_driver_monte_carlo(
    seasons: int = SEASONS_TO_SIM,
    output_path: str = SUMMARY_OUTPUT_PATH,
    raw_output_path: str = RAW_OUTPUT_PATH,
    race_output_path: str = RACE_OUTPUT_PATH,
) -> None:
    if seasons < 1:
        raise ValueError("seasons must be at least 1")
    destinations = [
        (PROJECT_ROOT / Path(path)).resolve()
        for path in (output_path, raw_output_path, race_output_path)
    ]
    if len(set(destinations)) != len(destinations):
        raise ValueError("Summary, raw, and race output paths must be different")
    base_world = build_new_world()

    total_drivers = sum(len(state.drivers) for state in base_world.series_states.values())
    print(
        f"Loaded world with {len(base_world.series_states)} series and "
        f"{total_drivers} total drivers."
    )
    print(f"Running {seasons} simulated seasons...")

    all_runs: list[dict[str, dict[str, Any]]] = []

    race_destination = destinations[2]
    race_destination.parent.mkdir(parents=True, exist_ok=True)
    with race_destination.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=RACE_FIELDS)
        writer.writeheader()
        handle.flush()
        for i in range(seasons):
            def save_race(state, race_seed):
                writer.writerows(collect_race_rows(state, i, race_seed))
                handle.flush()

            finished_world = simulate_full_world_season(base_world, seed=i, on_race_complete=save_race)
            all_runs.append(collect_driver_stats(finished_world))

            if (i + 1) % 25 == 0 or i == seasons - 1:
                print(f"Completed {i + 1}/{seasons}")

    raw_rows = build_raw_rows(all_runs, season_year=base_world.year)
    summary_rows = summarize_driver_runs(all_runs)
    write_csv(raw_rows, raw_output_path)
    write_csv(summary_rows, output_path)

    print("\nDone.")
    print(f"Raw output:     {raw_output_path}")
    print(f"Summary output: {output_path}")
    print(f"Race output:    {race_output_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Simulate seasons and save every race result.")
    parser.add_argument("--seasons", type=positive_int, default=SEASONS_TO_SIM)
    parser.add_argument("--raw-output", default=RAW_OUTPUT_PATH)
    parser.add_argument("--summary-output", default=SUMMARY_OUTPUT_PATH)
    parser.add_argument("--race-output", default=RACE_OUTPUT_PATH)
    args = parser.parse_args()
    if args.seasons < 1:
        parser.error("--seasons must be at least 1")
    run_driver_monte_carlo(
        seasons=args.seasons,
        output_path=args.summary_output,
        raw_output_path=args.raw_output,
        race_output_path=args.race_output,
    )
