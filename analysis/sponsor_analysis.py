from __future__ import annotations

import copy
import argparse
import random
from collections import defaultdict
from typing import Any

from analysis.common import driver_entry_context, positive_int, simulate_world_season, stable_seed, write_csv
from engine.world_offseason import run_world_offseason
from engine.world_factory import build_new_world
from models.world_state import WorldState

# ---------------- CONFIG ----------------
SIMS = 10
SEASONS = 5

RAW_OUTPUT_PATH = "analysis/output/sponsor_analysis_raw.csv"
SUMMARY_OUTPUT_PATH = "analysis/output/sponsor_analysis_summary.csv"

INCLUDE_DEBUG_FIELDS = True
# ----------------------------------------


def sponsor_name_from_state(state, sponsor_id: str | None) -> str:
    if sponsor_id is None:
        return ""
    if sponsor_id in state.sponsors:
        return state.sponsors[sponsor_id].name
    return sponsor_id


def run_full_world_season(world: WorldState, rng: random.Random) -> None:
    simulate_world_season(world, race_seed_factory=lambda _state: rng.randint(0, 10**9))


def collect_driver_sponsor_rows(
    world: WorldState,
    sim: int,
    sim_seed: int,
    season_index: int,
    season_year: int,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []

    for series_id, state in world.series_states.items():
        for team in state.teams.values():
            for deal in team.sponsor_deals:
                driver = state.drivers.get(deal.driver_id) if deal.driver_id else None
                sponsor_name = sponsor_name_from_state(state, deal.sponsor_id)
                assigned_rounds = sorted(int(round_number) for round_number in deal.rounds)
                scheduled_races = len(assigned_rounds) if assigned_rounds else int(deal.races)
                entry_context = driver_entry_context(state, driver) if driver else {
                    "entry_id": None,
                    "car_number": None,
                }

                row = {
                    "sim": sim,
                    "sim_seed": sim_seed,
                    "season_index": season_index,
                    "season_year": season_year,
                    "series_id": series_id,
                    "series_name": state.series_name,

                    "team_id": team.id,
                    "team_name": team.name,
                    "team_org": team.organization,
                    "team_equipment": team.equipment,
                    "team_reliability": team.reliability,
                    "team_pit_crew": team.pit_crew,
                    "team_base_budget": team.base_budget,
                    "team_current_budget": team.current_budget,
                    "team_season_operating_costs": team.season_operating_costs,

                    "driver_id": driver.id if driver else deal.driver_id,
                    "driver_name": f"{driver.first_name} {driver.last_name}" if driver else "",
                    "driver_age": getattr(driver, "age", None),
                    "driver_overall": round(driver.overall(), 4) if driver and hasattr(driver, "overall") else None,
                    "driver_marketability": getattr(driver, "marketability", None) if driver else None,
                    "driver_fan_popularity": getattr(driver, "fan_popularity", None) if driver else None,
                    "driver_brand_fit": getattr(driver, "brand_fit", None) if driver else None,
                    "driver_team_id": getattr(driver, "team_id", None) if driver else None,
                    "driver_series_id": getattr(driver, "series_id", None) if driver else None,
                    **entry_context,

                    "sponsor_id": deal.sponsor_id,
                    "sponsor_name": sponsor_name,
                    "races": scheduled_races,
                    "assigned_rounds": ";".join(str(value) for value in assigned_rounds),
                    "first_round": assigned_rounds[0] if assigned_rounds else None,
                    "last_round": assigned_rounds[-1] if assigned_rounds else None,
                    "money_per_race": deal.money_per_race,
                    "total_money": scheduled_races * deal.money_per_race,
                    "start_year": deal.start_year,
                    "end_year": deal.end_year,
                    "loyalty_modifier": deal.loyalty_modifier,
                }

                if INCLUDE_DEBUG_FIELDS:
                    row.update({
                        "deal_length_years": (deal.end_year - deal.start_year + 1) if deal.end_year and deal.start_year else None,
                        "schedule_length": len(state.schedule),
                    })

                rows.append(row)

    return rows


def summarize_driver_sponsors(raw_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)

    for row in raw_rows:
        key = (row["series_id"], row["driver_id"], row["sponsor_id"])
        grouped[key].append(row)

    summary_rows: list[dict[str, Any]] = []

    for (series_id, driver_id, sponsor_id), rows in grouped.items():
        driver_name = rows[0]["driver_name"]
        sponsor_name = rows[0]["sponsor_name"]

        sims_seen = len(set(r["sim"] for r in rows))
        seasons_seen = len({(r["sim"], r["season_year"]) for r in rows})

        races_vals = [r["races"] for r in rows]
        total_money_vals = [r["total_money"] for r in rows]
        money_per_race_vals = [r["money_per_race"] for r in rows]

        summary_rows.append({
            "series_id": series_id,
            "driver_id": driver_id,
            "driver_name": driver_name,
            "sponsor_id": sponsor_id,
            "sponsor_name": sponsor_name,

            "deal_rows": len(rows),
            "distinct_sims": sims_seen,
            "distinct_driver_seasons": seasons_seen,

            "avg_races_per_deal": round(sum(races_vals) / len(races_vals), 4),
            "min_races_per_deal": min(races_vals),
            "max_races_per_deal": max(races_vals),

            "avg_money_per_race": round(sum(money_per_race_vals) / len(money_per_race_vals), 4),
            "avg_total_money_per_deal": round(sum(total_money_vals) / len(total_money_vals), 4),
            "total_money_all_samples": round(sum(total_money_vals), 4),
        })

    return sorted(
        summary_rows,
        key=lambda r: (r["series_id"], r["driver_name"], -r["distinct_driver_seasons"], -r["avg_races_per_deal"]),
    )


def summarize_driver_sponsor_portfolio(raw_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)

    for row in raw_rows:
        grouped[(row["series_id"], row["driver_id"])].append(row)

    rows_out: list[dict[str, Any]] = []

    for (series_id, driver_id), rows in grouped.items():
        name = rows[0]["driver_name"]
        unique_sponsors = len(set(r["sponsor_id"] for r in rows))
        distinct_driver_seasons = len({(r["sim"], r["season_year"]) for r in rows})

        total_money = sum(r["total_money"] for r in rows)
        total_races = sum(r["races"] for r in rows)

        avg_money_per_season = total_money / distinct_driver_seasons if distinct_driver_seasons else 0.0
        avg_races_covered_per_season = total_races / distinct_driver_seasons if distinct_driver_seasons else 0.0

        rows_out.append({
            "series_id": series_id,
            "driver_id": driver_id,
            "driver_name": name,
            "distinct_driver_seasons": distinct_driver_seasons,
            "unique_sponsors_seen": unique_sponsors,
            "avg_total_sponsor_money_per_season": round(avg_money_per_season, 4),
            "avg_races_covered_per_season": round(avg_races_covered_per_season, 4),
        })

    return sorted(rows_out, key=lambda r: (r["series_id"], r["driver_name"]))


def summarize_series_totals(raw_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for row in raw_rows:
        grouped[row["series_id"]].append(row)

    rows_out: list[dict[str, Any]] = []

    for series_id, rows in grouped.items():
        sampled_driver_seasons = len({(r["sim"], r["season_year"], r["driver_id"]) for r in rows})
        sampled_team_seasons = len({(r["sim"], r["season_year"], r["team_id"]) for r in rows})

        rows_out.append({
            "series_id": series_id,
            "deal_rows": len(rows),
            "unique_drivers": len(set(r["driver_id"] for r in rows if r["driver_id"])),
            "unique_teams": len(set(r["team_id"] for r in rows if r["team_id"])),
            "unique_sponsors": len(set(r["sponsor_id"] for r in rows if r["sponsor_id"])),
            "sampled_driver_seasons": sampled_driver_seasons,
            "sampled_team_seasons": sampled_team_seasons,
            "total_money_all_samples": round(sum(r["total_money"] for r in rows), 4),
            "avg_money_per_driver_season": round(
                sum(r["total_money"] for r in rows) / sampled_driver_seasons if sampled_driver_seasons else 0.0,
                4,
            ),
            "avg_races_per_driver_season": round(
                sum(r["races"] for r in rows) / sampled_driver_seasons if sampled_driver_seasons else 0.0,
                4,
            ),
        })

    return sorted(rows_out, key=lambda r: r["series_id"])


def run_sponsor_analysis(
    sims: int = SIMS,
    seasons: int = SEASONS,
    raw_output_path: str = RAW_OUTPUT_PATH,
    summary_output_path: str = SUMMARY_OUTPUT_PATH,
) -> None:
    if sims < 1 or seasons < 1:
        raise ValueError("sims and seasons must be at least 1")
    base_world = build_new_world()

    print("Loaded world:")
    for series_id, state in base_world.series_states.items():
        print(
            f"  {series_id}: "
            f"{len(state.drivers)} drivers | "
            f"{len(state.teams)} teams | "
            f"{len(state.schedule)} weeks | "
            f"{len(state.sponsors)} sponsors"
        )

    print(f"\nRunning {sims} simulations x {seasons} seasons...")

    raw_rows: list[dict[str, Any]] = []

    for sim in range(sims):
        rng = random.Random(sim)
        world = copy.deepcopy(base_world)

        for season_index in range(1, seasons + 1):
            current_year = world.year

            # collect sponsor setup at the START of each season
            raw_rows.extend(
                collect_driver_sponsor_rows(
                    world,
                    sim=sim,
                    sim_seed=sim,
                    season_index=season_index,
                    season_year=current_year,
                )
            )

            # run all 4 series through the season together
            run_full_world_season(world, rng)

            # setup next season across all series
            run_world_offseason(
                world,
                seed=stable_seed("sponsor", sim, season_index, current_year),
            )

        if (sim + 1) % 2 == 0 or sim == sims - 1:
            print(f"Completed {sim + 1}/{sims}")

    write_csv(raw_rows, raw_output_path)

    pair_summary = summarize_driver_sponsors(raw_rows)
    portfolio_summary = summarize_driver_sponsor_portfolio(raw_rows)
    series_summary = summarize_series_totals(raw_rows)

    tagged_rows: list[dict[str, Any]] = []

    for row in pair_summary:
        tagged_rows.append({"row_type": "driver_sponsor_pair", **row})

    for row in portfolio_summary:
        tagged_rows.append({"row_type": "driver_portfolio", **row})

    for row in series_summary:
        tagged_rows.append({"row_type": "series_totals", **row})

    write_csv(tagged_rows, summary_output_path)

    print("\nDone.")
    print(f"Raw output:     {raw_output_path}")
    print(f"Summary output: {summary_output_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Audit sponsor coverage, value, and turnover.")
    parser.add_argument("--sims", type=positive_int, default=SIMS)
    parser.add_argument("--seasons", type=positive_int, default=SEASONS)
    parser.add_argument("--raw-output", default=RAW_OUTPUT_PATH)
    parser.add_argument("--summary-output", default=SUMMARY_OUTPUT_PATH)
    args = parser.parse_args()
    run_sponsor_analysis(args.sims, args.seasons, args.raw_output, args.summary_output)
