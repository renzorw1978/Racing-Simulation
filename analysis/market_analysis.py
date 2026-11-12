from __future__ import annotations

import copy
import argparse
import random
import statistics
from typing import Any

from analysis.common import (
    contract_decision_debug as decision_debug_for_driver,
    build_expired_map,
    build_global_signing_map,
    build_re_sign_map,
    driver_entry_context,
    positive_int,
    simulate_world_season,
    stable_seed,
    write_csv,
)
from engine.world_factory import build_new_world
from engine.world_offseason import run_world_offseason
from engine.driver_market import (
    driver_market_value,
    team_strength_score,
)


# ---------------- CONFIG ----------------
SIMS = 200
SEASONS_PER_SIM = 1

RAW_OUTPUT_PATH = "analysis/output/world_market_raw.csv"
SUMMARY_OUTPUT_PATH = "analysis/output/world_market_summary.csv"
# ----------------------------------------


def sim_full_world_season(world, rng: random.Random) -> None:
    """
    Sim every race in every series for the current year.
    """
    simulate_world_season(world, race_seed_factory=lambda _state: rng.randint(0, 10**9))


def team_name_for_team(team) -> str | None:
    if team is None:
        return None
    return team.organization or team.name


def team_name_for_state_driver(state, driver) -> str | None:
    team_id = getattr(driver, "team_id", None)
    if team_id and team_id in state.teams:
        return team_name_for_team(state.teams[team_id])
    return None


def team_value_for_driver(state, driver) -> float | None:
    team_id = getattr(driver, "team_id", None)
    if team_id and team_id in state.teams:
        return round(team_strength_score(state.teams[team_id]), 4)
    return None


def team_value_after_snapshot(state, team_id: str | None) -> float | None:
    if team_id and team_id in state.teams:
        return round(team_strength_score(state.teams[team_id]), 4)
    return None


def snapshot_world_pre_offseason(world, rng: random.Random) -> dict[str, dict[str, Any]]:
    """
    Snapshot every driver before offseason.
    Key: series_id:driver_id for stable uniqueness in the pre-offseason world.
    """
    rows: dict[str, dict[str, Any]] = {}

    for series_id, state in world.series_states.items():
        for driver in state.drivers.values():
            key = f"{series_id}:{driver.id}"

            driver_value = round(driver_market_value(driver), 4)
            team_value = team_value_for_driver(state, driver)
            decision_debug = decision_debug_for_driver(state, driver, rng)
            entry_context = driver_entry_context(state, driver)

            rows[key] = {
                "driver_key": key,
                "driver_id": driver.id,
                "name": f"{driver.first_name} {driver.last_name}",
                "series_before": series_id,
                "series_name_before": getattr(state, "series_name", series_id.title()),
                "team_id_before": getattr(driver, "team_id", None),
                "team_name_before": team_name_for_state_driver(state, driver),
                "team_value_before": team_value,
                "entry_id_before": entry_context["entry_id"],
                "car_number_before": entry_context["car_number"],
                "age": getattr(driver, "age", None),
                "potential": getattr(driver, "potential", None),
                "dev_rate": getattr(driver, "dev_rate", None),
                "career_level": getattr(driver, "career_level", None),
                "is_prospect": getattr(driver, "is_prospect", False),
                "clutch_potential": getattr(driver, "clutch_potential", None),
                "overall": round(driver.overall(), 4) if hasattr(driver, "overall") else None,
                "driver_market_value": driver_value,
                "value_minus_team_value": (
                    round(driver_value - team_value, 4)
                    if driver_value is not None and team_value is not None
                    else None
                ),
                "contract_years_before": getattr(driver, "contract_years", None),
                "points": getattr(driver, "points", None),
                "wins": getattr(driver, "wins", None),
                "starts": getattr(driver, "starts", None),
                "top5": getattr(driver, "top5", None),
                "top10": getattr(driver, "top10", None),
                "avg_finish": round(driver.avg_finish, 4) if getattr(driver, "starts", 0) > 0 else None,
                "dnf_count": getattr(driver, "dnf_count", None),
                "final_standings_pos": getattr(driver, "final_standings_pos", None),

                "team_wants": decision_debug["team_wants"],
                "team_score": decision_debug["team_score"],
                "team_threshold": decision_debug["team_threshold"],
                "expected_finish": decision_debug["expected_finish"],
                "actual_finish": decision_debug["actual_finish"],
                "underperformance": decision_debug["underperformance"],
                "driver_wants": decision_debug["driver_wants"],
                "driver_score": decision_debug["driver_score"],
                "driver_threshold": decision_debug["driver_threshold"],
                "driver_team_strength_view": decision_debug["driver_team_strength_view"],
                "loyalty_bonus": decision_debug["loyalty_bonus"],
                "performance_bonus": decision_debug["performance_bonus"],
                "morale_bonus": decision_debug["morale_bonus"],
                "ambition_penalty": decision_debug["ambition_penalty"],
            }

    return rows


def snapshot_world_post_offseason(world) -> dict[str, dict[str, Any]]:
    """
    Snapshot every driver after offseason.
    Keyed by plain driver_id because drivers may move across series.
    """
    rows: dict[str, dict[str, Any]] = {}

    for series_id, state in world.series_states.items():
        for driver in state.drivers.values():
            team_id_after = getattr(driver, "team_id", None)
            team_value_after = team_value_after_snapshot(state, team_id_after)
            entry_context = driver_entry_context(state, driver)

            rows[driver.id] = {
                "driver_id": driver.id,
                "name": f"{driver.first_name} {driver.last_name}",
                "series_after": series_id,
                "series_name_after": getattr(state, "series_name", series_id.title()),
                "team_id_after": team_id_after,
                "team_name_after": team_name_for_state_driver(state, driver),
                "team_value_after": team_value_after,
                "entry_id_after": entry_context["entry_id"],
                "car_number_after": entry_context["car_number"],
                "contract_years_after": getattr(driver, "contract_years", None),
                "age_after": getattr(driver, "age", None),
                "overall_after": round(driver.overall(), 4) if hasattr(driver, "overall") else None,
                "potential_after": getattr(driver, "potential", None),
                "career_level_after": getattr(driver, "career_level", None),
                "is_prospect_after": getattr(driver, "is_prospect", False),
                "clutch_potential_after": getattr(driver, "clutch_potential", None),
            }

    return rows


def classify_series_move(series_before: str | None, series_after: str | None) -> str:
    if series_before == series_after:
        return "same_series"
    if series_before is None and series_after is not None:
        return "entered_world"
    if series_before is not None and series_after is None:
        return "left_world"
    if series_after == "cup":
        return "promoted_to_cup"
    if series_before == "cup":
        return "left_cup"
    return "cross_series_move"


def classify_team_outcome(team_before: str | None, team_after: str | None) -> str:
    if team_before is None and team_after is None:
        return "free_agent_to_free_agent"
    if team_before is None and team_after is not None:
        return "signed"
    if team_before is not None and team_after is None:
        return "to_free_agent"
    if team_before == team_after:
        return "stayed"
    return "switched_team"


def build_retired_id_set(summary: dict[str, Any]) -> set[str]:
    retired_ids: set[str] = set()

    for series_summary in summary.get("series", {}).values():
        for row in series_summary.get("retired", []):
            driver_id = row.get("driver_id")
            if driver_id:
                retired_ids.add(driver_id)

    return retired_ids


def summarize_results(raw_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}

    for row in raw_rows:
        grouped.setdefault(row["driver_id"], []).append(row)

    summary_rows: list[dict[str, Any]] = []

    for driver_id, rows in grouped.items():
        first = rows[0]
        total = len(rows)

        def count_where(col: str, value: Any) -> int:
            return sum(1 for r in rows if r.get(col) == value)

        def rate_where(col: str, value: Any) -> float:
            return round(count_where(col, value) / total, 4) if total else 0.0

        def avg_min_max(col: str):
            vals = [r[col] for r in rows if r.get(col) is not None]
            if not vals:
                return None, None, None
            return round(statistics.mean(vals), 4), min(vals), max(vals)

        points_avg, points_min, points_max = avg_min_max("points")
        wins_avg, wins_min, wins_max = avg_min_max("wins")
        avg_finish_avg, avg_finish_min, avg_finish_max = avg_min_max("avg_finish")
        age_avg, age_min, age_max = avg_min_max("age")
        overall_avg, overall_min, overall_max = avg_min_max("overall")
        potential_avg, potential_min, potential_max = avg_min_max("potential")
        standings_avg, standings_min, standings_max = avg_min_max("final_standings_pos")

        market_value_avg, market_value_min, market_value_max = avg_min_max("driver_market_value")
        team_value_before_avg, team_value_before_min, team_value_before_max = avg_min_max("team_value_before")
        team_value_after_avg, team_value_after_min, team_value_after_max = avg_min_max("team_value_after")
        value_minus_team_avg, value_minus_team_min, value_minus_team_max = avg_min_max("value_minus_team_value")

        team_score_avg, team_score_min, team_score_max = avg_min_max("team_score")
        team_threshold_avg, team_threshold_min, team_threshold_max = avg_min_max("team_threshold")
        expected_finish_avg, expected_finish_min, expected_finish_max = avg_min_max("expected_finish")
        actual_finish_avg, actual_finish_min, actual_finish_max = avg_min_max("actual_finish")
        underperf_avg, underperf_min, underperf_max = avg_min_max("underperformance")

        driver_score_avg, driver_score_min, driver_score_max = avg_min_max("driver_score")
        driver_threshold_avg, driver_threshold_min, driver_threshold_max = avg_min_max("driver_threshold")
        driver_team_view_avg, driver_team_view_min, driver_team_view_max = avg_min_max("driver_team_strength_view")
        loyalty_avg, loyalty_min, loyalty_max = avg_min_max("loyalty_bonus")
        performance_avg, performance_min, performance_max = avg_min_max("performance_bonus")
        morale_avg, morale_min, morale_max = avg_min_max("morale_bonus")
        ambition_avg, ambition_min, ambition_max = avg_min_max("ambition_penalty")

        series_counts: dict[str, int] = {}
        for row in rows:
            sid = row.get("series_before")
            if sid is not None:
                series_counts[sid] = series_counts.get(sid, 0) + 1

        primary_series = None
        if series_counts:
            primary_series = max(series_counts, key=series_counts.get)

        summary_rows.append({
            "driver_id": driver_id,
            "name": first["name"],
            "samples": total,
            "primary_series": primary_series,

            "stayed_rate": rate_where("team_outcome", "stayed"),
            "switched_team_rate": rate_where("team_outcome", "switched_team"),
            "to_free_agent_rate": rate_where("team_outcome", "to_free_agent"),
            "signed_rate": rate_where("team_outcome", "signed"),
            "free_agent_to_free_agent_rate": rate_where("team_outcome", "free_agent_to_free_agent"),
            "retired_rate": rate_where("career_outcome", "retired"),

            "same_series_rate": rate_where("series_move", "same_series"),
            "cross_series_move_rate": rate_where("series_move", "cross_series_move"),
            "promoted_to_cup_rate": rate_where("series_move", "promoted_to_cup"),
            "left_cup_rate": rate_where("series_move", "left_cup"),

            "re_signed_rate": rate_where("contract_outcome", "re_signed"),
            "expired_rate": rate_where("contract_outcome", "expired"),
            "global_signed_rate": rate_where("market_source", "global_market"),

            "team_wants_rate": rate_where("team_wants", True),
            "driver_wants_rate": rate_where("driver_wants", True),

            "points_avg": points_avg,
            "points_min": points_min,
            "points_max": points_max,

            "wins_avg": wins_avg,
            "wins_min": wins_min,
            "wins_max": wins_max,

            "avg_finish_avg": avg_finish_avg,
            "avg_finish_min": avg_finish_min,
            "avg_finish_max": avg_finish_max,

            "age_avg": age_avg,
            "age_min": age_min,
            "age_max": age_max,

            "overall_avg": overall_avg,
            "overall_min": overall_min,
            "overall_max": overall_max,

            "potential_avg": potential_avg,
            "potential_min": potential_min,
            "potential_max": potential_max,

            "standings_pos_avg": standings_avg,
            "standings_pos_min": standings_min,
            "standings_pos_max": standings_max,

            "driver_market_value_avg": market_value_avg,
            "driver_market_value_min": market_value_min,
            "driver_market_value_max": market_value_max,

            "team_value_before_avg": team_value_before_avg,
            "team_value_before_min": team_value_before_min,
            "team_value_before_max": team_value_before_max,

            "team_value_after_avg": team_value_after_avg,
            "team_value_after_min": team_value_after_min,
            "team_value_after_max": team_value_after_max,

            "value_minus_team_value_avg": value_minus_team_avg,
            "value_minus_team_value_min": value_minus_team_min,
            "value_minus_team_value_max": value_minus_team_max,

            "team_score_avg": team_score_avg,
            "team_score_min": team_score_min,
            "team_score_max": team_score_max,

            "team_threshold_avg": team_threshold_avg,
            "team_threshold_min": team_threshold_min,
            "team_threshold_max": team_threshold_max,

            "expected_finish_avg": expected_finish_avg,
            "expected_finish_min": expected_finish_min,
            "expected_finish_max": expected_finish_max,

            "actual_finish_avg": actual_finish_avg,
            "actual_finish_min": actual_finish_min,
            "actual_finish_max": actual_finish_max,

            "underperformance_avg": underperf_avg,
            "underperformance_min": underperf_min,
            "underperformance_max": underperf_max,

            "driver_score_avg": driver_score_avg,
            "driver_score_min": driver_score_min,
            "driver_score_max": driver_score_max,

            "driver_threshold_avg": driver_threshold_avg,
            "driver_threshold_min": driver_threshold_min,
            "driver_threshold_max": driver_threshold_max,

            "driver_team_strength_view_avg": driver_team_view_avg,
            "driver_team_strength_view_min": driver_team_view_min,
            "driver_team_strength_view_max": driver_team_view_max,
            "loyalty_bonus_avg": loyalty_avg,
            "loyalty_bonus_min": loyalty_min,
            "loyalty_bonus_max": loyalty_max,
            "performance_bonus_avg": performance_avg,
            "performance_bonus_min": performance_min,
            "performance_bonus_max": performance_max,
            "morale_bonus_avg": morale_avg,
            "morale_bonus_min": morale_min,
            "morale_bonus_max": morale_max,
            "ambition_penalty_avg": ambition_avg,
            "ambition_penalty_min": ambition_min,
            "ambition_penalty_max": ambition_max,
        })

    return sorted(
        summary_rows,
        key=lambda r: (
            "" if r["primary_series"] is None else str(r["primary_series"]),
            r["name"],
        )
    )


def run_market_analysis(
    sims: int = SIMS,
    seasons_per_sim: int = SEASONS_PER_SIM,
    raw_output_path: str = RAW_OUTPUT_PATH,
    summary_output_path: str = SUMMARY_OUTPUT_PATH,
) -> None:
    if sims < 1 or seasons_per_sim < 1:
        raise ValueError("sims and seasons_per_sim must be at least 1")
    base_world = build_new_world()

    total_drivers = sum(len(state.drivers) for state in base_world.series_states.values())
    total_series = len(base_world.series_states)

    print(f"Loaded world with {total_series} series and {total_drivers} total drivers.")
    print(f"Running {sims} sims with {seasons_per_sim} seasons for market analysis...")

    raw_rows: list[dict[str, Any]] = []

    for sim in range(sims):
        rng = random.Random(sim)
        world = copy.deepcopy(base_world)

        for season_idx in range(seasons_per_sim):
            current_year = world.year

            # 1) Sim the full current season across all series
            sim_full_world_season(world, rng)

            # 2) Snapshot before offseason, including decision debug fields
            before_rows = snapshot_world_pre_offseason(world, rng)

            # 3) Run offseason
            offseason_seed = stable_seed("market", sim, season_idx + 1, current_year)
            offseason_summary = run_world_offseason(world, seed=offseason_seed)

            # 4) Snapshot after offseason
            after_rows = snapshot_world_post_offseason(world)

            retired_ids = build_retired_id_set(offseason_summary)
            global_signings = build_global_signing_map(offseason_summary)
            re_signings = build_re_sign_map(offseason_summary)
            expirations = build_expired_map(offseason_summary)

            # 5) Record every driver that existed before offseason
            for _, before in before_rows.items():
                driver_id = before["driver_id"]
                after = after_rows.get(driver_id)

                retired = driver_id in retired_ids

                if retired:
                    career_outcome = "retired"
                    team_outcome = "retired"
                    series_move = "left_world"
                    contract_outcome = "retired"
                    market_source = None
                else:
                    career_outcome = "active"

                    after_team_id = after.get("team_id_after") if after else None
                    after_series = after.get("series_after") if after else None

                    team_outcome = classify_team_outcome(before["team_id_before"], after_team_id)
                    series_move = classify_series_move(before["series_before"], after_series)

                    if driver_id in re_signings:
                        contract_outcome = "re_signed"
                    elif driver_id in expirations:
                        contract_outcome = "expired"
                    else:
                        contract_outcome = "not_expiring"

                    if driver_id in global_signings:
                        market_source = "global_market"
                    elif team_outcome == "signed":
                        market_source = "signed_but_not_logged"
                    else:
                        market_source = None

                row = {
                    "sim": sim,
                    "sim_seed": sim,
                    "offseason_seed": offseason_seed,
                    "season_index": season_idx + 1,
                    "season_year": current_year,

                    "driver_key": before["driver_key"],
                    "driver_id": driver_id,
                    "name": before["name"],

                    "series_before": before["series_before"],
                    "series_name_before": before["series_name_before"],
                    "series_after": None if retired or not after else after["series_after"],
                    "series_name_after": None if retired or not after else after["series_name_after"],

                    "team_id_before": before["team_id_before"],
                    "team_name_before": before["team_name_before"],
                    "team_value_before": before["team_value_before"],
                    "entry_id_before": before["entry_id_before"],
                    "car_number_before": before["car_number_before"],
                    "team_id_after": None if retired or not after else after["team_id_after"],
                    "team_name_after": None if retired or not after else after["team_name_after"],
                    "team_value_after": None if retired or not after else after["team_value_after"],
                    "entry_id_after": None if retired or not after else after["entry_id_after"],
                    "car_number_after": None if retired or not after else after["car_number_after"],

                    "age": before["age"],
                    "age_after": None if retired or not after else after["age_after"],
                    "potential": before["potential"],
                    "potential_after": None if retired or not after else after["potential_after"],
                    "dev_rate": before["dev_rate"],
                    "career_level": before["career_level"],
                    "career_level_after": None if retired or not after else after["career_level_after"],
                    "is_prospect": before["is_prospect"],
                    "is_prospect_after": None if retired or not after else after["is_prospect_after"],
                    "clutch_potential": before["clutch_potential"],
                    "clutch_potential_after": None if retired or not after else after["clutch_potential_after"],

                    "overall": before["overall"],
                    "overall_after": None if retired or not after else after["overall_after"],
                    "driver_market_value": before["driver_market_value"],
                    "value_minus_team_value": before["value_minus_team_value"],

                    "contract_years_before": before["contract_years_before"],
                    "contract_years_after": None if retired or not after else after["contract_years_after"],

                    "points": before["points"],
                    "wins": before["wins"],
                    "starts": before["starts"],
                    "top5": before["top5"],
                    "top10": before["top10"],
                    "avg_finish": before["avg_finish"],
                    "dnf_count": before["dnf_count"],
                    "final_standings_pos": before["final_standings_pos"],

                    "team_wants": before["team_wants"],
                    "team_score": before["team_score"],
                    "team_threshold": before["team_threshold"],
                    "expected_finish": before["expected_finish"],
                    "actual_finish": before["actual_finish"],
                    "underperformance": before["underperformance"],
                    "driver_wants": before["driver_wants"],
                    "driver_score": before["driver_score"],
                    "driver_threshold": before["driver_threshold"],
                    "driver_team_strength_view": before["driver_team_strength_view"],
                    "loyalty_bonus": before["loyalty_bonus"],
                    "performance_bonus": before["performance_bonus"],
                    "morale_bonus": before["morale_bonus"],
                    "ambition_penalty": before["ambition_penalty"],

                    "career_outcome": career_outcome,
                    "team_outcome": team_outcome,
                    "series_move": series_move,
                    "contract_outcome": contract_outcome,
                    "market_source": market_source,

                    "was_re_signed": driver_id in re_signings,
                    "expired_this_offseason": driver_id in expirations,
                    "signed_in_global_market": driver_id in global_signings,
                    "retired_this_offseason": retired,

                    "same_team_after_offseason": (
                        not retired
                        and after is not None
                        and before["team_id_before"] is not None
                        and before["team_id_before"] == after["team_id_after"]
                    ),
                    "moved_teams": (
                        not retired
                        and after is not None
                        and before["team_id_before"] is not None
                        and after["team_id_after"] is not None
                        and before["team_id_before"] != after["team_id_after"]
                    ),
                    "changed_series": (
                        not retired
                        and after is not None
                        and before["series_before"] != after["series_after"]
                    ),
                    "is_free_agent_after_market": (
                        not retired
                        and after is not None
                        and after["team_id_after"] is None
                    ),
                }

                raw_rows.append(row)

        if (sim + 1) % 5 == 0 or sim == sims - 1:
            print(f"Completed {sim + 1}/{sims}")

    write_csv(raw_rows, raw_output_path)
    summary_rows = summarize_results(raw_rows)
    write_csv(summary_rows, summary_output_path)

    print("\nDone.")
    print(f"Raw output:     {raw_output_path}")
    print(f"Summary output: {summary_output_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Audit full-world contract and market outcomes.")
    parser.add_argument("--sims", type=positive_int, default=SIMS)
    parser.add_argument("--seasons", type=positive_int, default=SEASONS_PER_SIM)
    parser.add_argument("--raw-output", default=RAW_OUTPUT_PATH)
    parser.add_argument("--summary-output", default=SUMMARY_OUTPUT_PATH)
    args = parser.parse_args()
    run_market_analysis(args.sims, args.seasons, args.raw_output, args.summary_output)
