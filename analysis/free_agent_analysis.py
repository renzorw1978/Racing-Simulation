from __future__ import annotations

import copy
import argparse
import random
from typing import Any

from analysis.common import (
    contract_decision_debug as decision_debug_for_driver,
    build_expired_map,
    build_global_signing_map,
    build_re_sign_map,
    find_driver,
    team_name,
    driver_entry_context,
    positive_int,
    simulate_seeded_world_season as sim_full_world_season,
    stable_seed,
    write_csv,
)
from engine.world_factory import build_new_world

from engine.world_driver_market import (
    world_open_teams,
    is_series_move_allowed,
    market_score_breakdown as engine_market_score_breakdown,
)
from engine.world_offseason import run_world_offseason


# ---------------- CONFIG ----------------
SIM_SEEDS = [12345, 67890]
SIMS = len(SIM_SEEDS)
SEASONS_PER_SIM = 5

RAW_OUTPUT_PATH = "analysis/output/free_agent_options_raw.csv"
BOARD_OUTPUT_PATH = "analysis/output/free_agent_option_boards.csv"
SUMMARY_OUTPUT_PATH = "analysis/output/free_agent_options_summary.csv"

TOP_OPTIONS_PER_BOARD = 10
# ----------------------------------------


def market_score_breakdown(
    driver,
    target_series_id: str,
    team,
    source_series_id: str | None = None,
) -> dict[str, float]:
    return engine_market_score_breakdown(
        driver,
        target_series_id,
        team,
        source_series_id=source_series_id,
    )


def option_explanation(row: dict[str, Any]) -> str:
    reasons: list[str] = []

    if row.get("option_type") == "real_open_seat":
        reasons.append("real open seat")

    if float(row.get("cup_readiness_bonus") or 0) > 0:
        reasons.append("cup readiness")

    if float(row.get("prospect_bonus") or 0) > 0:
        reasons.append("young prospect boost")

    if float(row.get("age_penalty") or 0) < 0:
        reasons.append("older cup penalty")

    if float(row.get("team_offer_component") or 0) >= 30:
        reasons.append("strong team appeal")

    if float(row.get("driver_series_value") or 0) >= 90:
        reasons.append("strong series fit")

    return "; ".join(reasons) if reasons else "standard fit"


def snapshot_expiring_decision_debug(world, rng: random.Random) -> dict[str, dict[str, Any]]:
    """
    Snapshot re-sign decision debug BEFORE contracts are processed.
    This keeps the why-did-they-leave fields even though options are captured AFTER contracts open seats.
    """
    rows: dict[str, dict[str, Any]] = {}

    for series_id, state in world.series_states.items():
        for driver in state.drivers.values():
            if getattr(driver, "contract_years", 0) != 1:
                continue
            if getattr(driver, "team_id", None) is None:
                continue

            team = state.teams.get(driver.team_id)
            debug = decision_debug_for_driver(state, driver, rng)
            entry_context = driver_entry_context(state, driver)

            rows[driver.id] = {
                "driver_id": driver.id,
                "series_before": series_id,
                "series_name_before": getattr(state, "series_name", series_id.title()),
                "team_id_before": driver.team_id,
                "team_name_before": team_name(team),
                "entry_id_before": entry_context["entry_id"],
                "car_number_before": entry_context["car_number"],

                "team_wants": debug["team_wants"],
                "team_score": debug["team_score"],
                "team_threshold": debug["team_threshold"],
                "expected_finish": debug["expected_finish"],
                "actual_finish": debug["actual_finish"],
                "underperformance": debug["underperformance"],

                "driver_wants": debug["driver_wants"],
                "driver_score": debug["driver_score"],
                "driver_threshold": debug["driver_threshold"],
                "driver_team_strength_view": debug["driver_team_strength_view"],
                "loyalty_bonus": debug["loyalty_bonus"],
                "performance_bonus": debug["performance_bonus"],
                "morale_bonus": debug["morale_bonus"],
                "ambition_penalty": debug["ambition_penalty"],
            }

    return rows


def make_option_row(
    option_board_id: str,
    sim: int,
    sim_seed: int,
    season_index: int,
    season_year: int,
    offseason_to_year: int,
    driver_meta: dict[str, Any],
    driver,
    option_type: str,
    option_series: str,
    option_team,
) -> dict[str, Any]:
    breakdown = market_score_breakdown(
        driver,
        option_series,
        option_team,
        source_series_id=driver_meta["series_before"],
    )

    row = {
        "option_board_id": option_board_id,

        "sim": sim,
        "sim_seed": sim_seed,
        "scenario_seed": sim_seed,
        "scenario": f"seed_{sim_seed}",
        "season_index": season_index,
        "season_year": season_year,
        "offseason_to_year": offseason_to_year,

        "driver_id": driver_meta["driver_id"],
        "name": driver_meta["name"],
        "age": driver_meta["age"],
        "overall": driver_meta["overall"],
        "potential": driver_meta["potential"],
        "dev_rate": driver_meta["dev_rate"],
        "career_level": driver_meta["career_level"],
        "is_prospect": driver_meta["is_prospect"],
        "clutch_potential": driver_meta["clutch_potential"],

        "series_before": driver_meta["series_before"],
        "series_name_before": driver_meta["series_name_before"],
        "team_id_before": driver_meta["team_id_before"],
        "team_name_before": driver_meta["team_name_before"],
        "entry_id_before": driver_meta["entry_id_before"],
        "car_number_before": driver_meta["car_number_before"],

        "points": driver_meta["points"],
        "wins": driver_meta["wins"],
        "starts": driver_meta["starts"],
        "top5": driver_meta["top5"],
        "top10": driver_meta["top10"],
        "avg_finish": driver_meta["avg_finish"],
        "dnf_count": driver_meta["dnf_count"],
        "final_standings_pos": driver_meta["final_standings_pos"],

        "contract_years_before": driver_meta["contract_years_before"],

        "team_wants": driver_meta["team_wants"],
        "team_score": driver_meta["team_score"],
        "team_threshold": driver_meta["team_threshold"],
        "expected_finish": driver_meta["expected_finish"],
        "actual_finish": driver_meta["actual_finish"],
        "underperformance": driver_meta["underperformance"],

        "driver_wants": driver_meta["driver_wants"],
        "driver_score": driver_meta["driver_score"],
        "driver_threshold": driver_meta["driver_threshold"],
        "driver_team_strength_view": driver_meta["driver_team_strength_view"],
        "loyalty_bonus": driver_meta["loyalty_bonus"],
        "performance_bonus": driver_meta["performance_bonus"],
        "morale_bonus": driver_meta["morale_bonus"],
        "ambition_penalty": driver_meta["ambition_penalty"],

        "option_type": option_type,
        "option_series": option_series,
        "option_team_id": option_team.id,
        "option_team_name": team_name(option_team),
        "option_team_series": getattr(option_team, "series_id", option_series),
        "option_equipment": option_team.equipment,
        "option_reliability": option_team.reliability,
        "option_pit_crew": option_team.pit_crew,

        **breakdown,
    }

    row["option_explanation"] = option_explanation(row)
    return row


def build_option_rows_after_contracts(
    world_before_market,
    offseason_summary: dict[str, Any],
    decision_debug_rows: dict[str, dict[str, Any]],
    sim: int,
    sim_seed: int,
    season_index: int,
    season_year: int,
    offseason_to_year: int,
) -> list[dict[str, Any]]:
    """
    Build option boards AFTER:
      - progression
      - retirements
      - contract decisions

    But BEFORE:
      - run_world_driver_market()

    This means season 1 works like every other season:
    real released drivers + real open seats.
    """
    option_rows: list[dict[str, Any]] = []

    open_teams = world_open_teams(world_before_market)
    expired_map = build_expired_map(offseason_summary)
    re_sign_map = build_re_sign_map(offseason_summary)

    free_agent_ids: list[str] = []

    for _, state in world_before_market.series_states.items():
        for driver in state.drivers.values():
            if driver.team_id is None:
                free_agent_ids.append(driver.id)

    for driver_id in free_agent_ids:
        current_series_id, current_state, driver = find_driver(world_before_market, driver_id)
        if driver is None:
            continue

        expired_row = expired_map.get(driver_id, {})
        debug_row = decision_debug_rows.get(driver_id, {})

        old_team_id = expired_row.get("old_team_id") or debug_row.get("team_id_before")
        old_team_name = expired_row.get("old_team_name") or debug_row.get("team_name_before")
        series_before = debug_row.get("series_before", current_series_id)
        series_name_before = debug_row.get(
            "series_name_before",
            getattr(current_state, "series_name", current_series_id.title()),
        )

        driver_meta = {
            "driver_id": driver.id,
            "name": f"{driver.first_name} {driver.last_name}",

            "series_before": series_before,
            "series_name_before": series_name_before,
            "team_id_before": old_team_id,
            "team_name_before": old_team_name,

            "age": driver.age,
            "overall": round(driver.overall(), 4),
            "potential": driver.potential,
            "dev_rate": driver.dev_rate,
            "career_level": driver.career_level,
            "is_prospect": driver.is_prospect,
            "clutch_potential": driver.clutch_potential,
            "entry_id_before": debug_row.get("entry_id_before"),
            "car_number_before": debug_row.get("car_number_before"),

            "points": driver.points,
            "wins": driver.wins,
            "starts": driver.starts,
            "top5": driver.top5,
            "top10": driver.top10,
            "avg_finish": round(driver.avg_finish, 4) if driver.starts > 0 else None,
            "dnf_count": driver.dnf_count,
            "final_standings_pos": driver.final_standings_pos,

            "contract_years_before": 0,

            "team_wants": debug_row.get("team_wants"),
            "team_score": debug_row.get("team_score"),
            "team_threshold": debug_row.get("team_threshold"),
            "expected_finish": debug_row.get("expected_finish"),
            "actual_finish": debug_row.get("actual_finish"),
            "underperformance": debug_row.get("underperformance"),

            "driver_wants": debug_row.get("driver_wants"),
            "driver_score": debug_row.get("driver_score"),
            "driver_threshold": debug_row.get("driver_threshold"),
            "driver_team_strength_view": debug_row.get("driver_team_strength_view"),
            "loyalty_bonus": debug_row.get("loyalty_bonus"),
            "performance_bonus": debug_row.get("performance_bonus"),
            "morale_bonus": debug_row.get("morale_bonus"),
            "ambition_penalty": debug_row.get("ambition_penalty"),
        }

        option_board_id = f"sim{sim}_season{season_index}_{driver_id}"
        per_driver_rows: list[dict[str, Any]] = []

        for target_series_id, target_state, team in open_teams:
            if not is_series_move_allowed(driver_meta["series_before"], target_series_id, driver):
                continue
            per_driver_rows.append(
                make_option_row(
                    option_board_id=option_board_id,
                    sim=sim,
                    sim_seed=sim_seed,
                    season_index=season_index,
                    season_year=season_year,
                    offseason_to_year=offseason_to_year,
                    driver_meta=driver_meta,
                    driver=driver,
                    option_type="real_open_seat",
                    option_series=target_series_id,
                    option_team=team,
                )
            )

        per_driver_rows.sort(key=lambda r: r["total_score"], reverse=True)

        best_score = per_driver_rows[0]["total_score"] if per_driver_rows else None

        for rank, row in enumerate(per_driver_rows, start=1):
            row["option_rank"] = rank
            row["chosen_outcome"] = "pending_market"
            row["expired_this_offseason"] = driver_id in expired_map
            row["re_signed_this_offseason"] = driver_id in re_sign_map
            row["signed_in_global_market"] = False
            row["was_chosen"] = False
            row["score_gap_to_best"] = (
                round(best_score - row["total_score"], 4)
                if best_score is not None
                else None
            )

        option_rows.extend(per_driver_rows)

    return option_rows


def update_option_rows_with_actual_signings(
    option_rows: list[dict[str, Any]],
    offseason_summary: dict[str, Any],
) -> list[dict[str, Any]]:
    global_signings = build_global_signing_map(offseason_summary)

    for row in option_rows:
        driver_id = row["driver_id"]
        signing = global_signings.get(driver_id)

        if signing:
            row["chosen_outcome"] = "global_market"
            row["signed_in_global_market"] = True
            row["was_chosen"] = (
                row["option_team_id"] == signing.get("team_id")
                and row["option_series"] == signing.get("to_series")
            )
        else:
            row["chosen_outcome"] = "expired_unsigned"
            row["signed_in_global_market"] = False
            row["was_chosen"] = False

    return option_rows


def run_world_offseason_with_option_capture(
    world,
    sim: int,
    sim_seed: int,
    season_index: int,
    season_year: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Run the engine offseason and capture the pre-market option boards."""
    seed = stable_seed(sim_seed, season_index, season_year, "offseason")
    rng = random.Random(seed)
    decision_debug_rows = snapshot_expiring_decision_debug(world, rng)
    option_rows: list[dict[str, Any]] = []

    def capture_options(engine_world, summary: dict[str, Any]) -> None:
        option_rows.extend(build_option_rows_after_contracts(
            world_before_market=copy.deepcopy(engine_world),
            offseason_summary=copy.deepcopy(summary),
            decision_debug_rows=decision_debug_rows,
            sim=sim,
            sim_seed=sim_seed,
            season_index=season_index,
            season_year=season_year,
            offseason_to_year=season_year + 1,
        ))

    def capture_outcomes(_engine_world, summary: dict[str, Any]) -> None:
        update_option_rows_with_actual_signings(option_rows, summary)

    summary = run_world_offseason(
        world,
        seed=seed,
        after_contracts=capture_options,
        after_market=capture_outcomes,
    )
    return summary, option_rows


def build_board_rows(raw_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        row for row in raw_rows
        if int(row.get("option_rank", 999)) <= TOP_OPTIONS_PER_BOARD
    ]


def build_summary_rows(raw_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}

    for row in raw_rows:
        grouped.setdefault(row["option_board_id"], []).append(row)

    summary_rows: list[dict[str, Any]] = []

    for option_board_id, rows in grouped.items():
        rows = sorted(rows, key=lambda r: r["total_score"], reverse=True)

        first = rows[0]
        best = rows[0] if rows else None
        second = rows[1] if len(rows) > 1 else None
        third = rows[2] if len(rows) > 2 else None
        chosen = next((r for r in rows if r.get("was_chosen") is True), None)

        summary_rows.append({
            "option_board_id": option_board_id,

            "sim": first["sim"],
            "sim_seed": first.get("sim_seed") or first.get("scenario_seed"),
            "scenario_seed": first.get("scenario_seed") or first.get("sim_seed"),
            "scenario": first.get("scenario") or first.get("scenario_name"),
            "scenario_name": first.get("scenario_name") or first.get("scenario"),
            "season_index": first["season_index"],
            "season_year": first["season_year"],
            "offseason_to_year": first["offseason_to_year"],

            "driver_id": first["driver_id"],
            "name": first["name"],
            "age": first["age"],
            "overall": first["overall"],
            "potential": first["potential"],
            "dev_rate": first["dev_rate"],
            "career_level": first["career_level"],
            "is_prospect": first["is_prospect"],
            "clutch_potential": first["clutch_potential"],

            "series_before": first["series_before"],
            "team_id_before": first["team_id_before"],
            "team_name_before": first["team_name_before"],
            "entry_id_before": first["entry_id_before"],
            "car_number_before": first["car_number_before"],

            "points": first["points"],
            "wins": first["wins"],
            "top10": first["top10"],
            "avg_finish": first["avg_finish"],
            "final_standings_pos": first["final_standings_pos"],

            "team_wants": first["team_wants"],
            "team_score": first["team_score"],
            "team_threshold": first["team_threshold"],
            "driver_wants": first["driver_wants"],
            "driver_score": first["driver_score"],
            "driver_threshold": first["driver_threshold"],
            "loyalty_bonus": first["loyalty_bonus"],
            "performance_bonus": first["performance_bonus"],
            "morale_bonus": first["morale_bonus"],
            "ambition_penalty": first["ambition_penalty"],

            "chosen_outcome": first["chosen_outcome"],
            "expired_this_offseason": first["expired_this_offseason"],
            "signed_in_global_market": first["signed_in_global_market"],

            "best_option_team": None if best is None else best["option_team_name"],
            "best_option_series": None if best is None else best["option_series"],
            "best_option_score": None if best is None else best["total_score"],

            "second_option_team": None if second is None else second["option_team_name"],
            "second_option_series": None if second is None else second["option_series"],
            "second_option_score": None if second is None else second["total_score"],

            "third_option_team": None if third is None else third["option_team_name"],
            "third_option_series": None if third is None else third["option_series"],
            "third_option_score": None if third is None else third["total_score"],

            "chosen_team": None if chosen is None else chosen["option_team_name"],
            "chosen_series": None if chosen is None else chosen["option_series"],
            "chosen_score": None if chosen is None else chosen["total_score"],

            "chose_top_option": (
                None if chosen is None or best is None
                else (
                    chosen["option_team_id"] == best["option_team_id"]
                    and chosen["option_series"] == best["option_series"]
                )
            ),

            "best_minus_second": (
                None if best is None or second is None
                else round(best["total_score"] - second["total_score"], 4)
            ),

            "best_minus_chosen": (
                None if best is None or chosen is None
                else round(best["total_score"] - chosen["total_score"], 4)
            ),
        })

    return sorted(
        summary_rows,
        key=lambda r: (
            int(r["sim"]),
            int(r["season_index"]),
            str(r["series_before"]),
            str(r["name"]),
        ),
    )


def run_free_agent_options_analysis(
    sims: int = SIMS,
    seasons_per_sim: int = SEASONS_PER_SIM,
    raw_output_path: str = RAW_OUTPUT_PATH,
    board_output_path: str = BOARD_OUTPUT_PATH,
    summary_output_path: str = SUMMARY_OUTPUT_PATH,
) -> None:
    if sims < 1 or seasons_per_sim < 1:
        raise ValueError("sims and seasons_per_sim must be at least 1")
    if sims > len(SIM_SEEDS):
        raise ValueError(f"Only {len(SIM_SEEDS)} fixed seeds are configured: {SIM_SEEDS}")
    base_world = build_new_world()

    total_drivers = sum(len(state.drivers) for state in base_world.series_states.values())
    total_series = len(base_world.series_states)

    print(f"Loaded world with {total_series} series and {total_drivers} total drivers.")
    print(f"Running {sims} sims with {seasons_per_sim} seasons...")

    raw_rows: list[dict[str, Any]] = []

    for sim in range(sims):
        scenario_seed = SIM_SEEDS[sim]
        rng = random.Random(scenario_seed)
        world = copy.deepcopy(base_world)

        for season_idx in range(1, seasons_per_sim + 1):
            season_year = world.year

            sim_full_world_season(world, sim_seed=scenario_seed, season_index=season_idx)

            _, season_option_rows = run_world_offseason_with_option_capture(
                world=world,
                sim=sim,
                sim_seed=scenario_seed,
                season_index=season_idx,
                season_year=season_year,
            )

            raw_rows.extend(season_option_rows)

        print(f"Completed {sim + 1}/{sims}")

    board_rows = build_board_rows(raw_rows)
    summary_rows = build_summary_rows(raw_rows)

    write_csv(raw_rows, raw_output_path)
    write_csv(board_rows, board_output_path)
    write_csv(summary_rows, summary_output_path)

    print("\nDone.")
    print(f"Raw every option:       {raw_output_path}")
    print(f"Top option boards:     {board_output_path}")
    print(f"Driver-season summary: {summary_output_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Audit free-agent options from the driver's view.")
    parser.add_argument("--sims", type=positive_int, default=SIMS)
    parser.add_argument("--seasons", type=positive_int, default=SEASONS_PER_SIM)
    parser.add_argument("--raw-output", default=RAW_OUTPUT_PATH)
    parser.add_argument("--board-output", default=BOARD_OUTPUT_PATH)
    parser.add_argument("--summary-output", default=SUMMARY_OUTPUT_PATH)
    args = parser.parse_args()
    run_free_agent_options_analysis(
        args.sims, args.seasons, args.raw_output, args.board_output, args.summary_output
    )
