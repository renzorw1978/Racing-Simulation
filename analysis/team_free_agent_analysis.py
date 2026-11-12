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
    team_name,
    driver_entry_context,
    positive_int,
    simulate_seeded_world_season as sim_full_world_season,
    stable_seed,
    write_csv,
)
from engine.world_factory import build_new_world

from engine.driver_market import (
    team_strength_score,
)
from engine.world_driver_market import (
    world_free_agents,
    world_open_teams,
    driver_value_for_series,
    team_offer_score_for_driver,
    cup_readiness_score,
    is_series_move_allowed,
    market_score_breakdown as engine_market_score_breakdown,
)
from engine.sponsors import sponsor_driver_bonus
from engine.world_offseason import run_world_offseason


# ---------------- CONFIG ----------------
SIM_SEEDS = [12345, 67890]
SIMS = len(SIM_SEEDS)
SEASONS_PER_SIM = 5

RAW_OUTPUT_PATH = "analysis/output/team_free_agent_rankings_raw.csv"
BOARD_OUTPUT_PATH = "analysis/output/team_free_agent_boards.csv"
SUMMARY_OUTPUT_PATH = "analysis/output/team_free_agent_summary.csv"

TOP_DRIVERS_PER_TEAM_BOARD = 15
# ----------------------------------------


def snapshot_expiring_decision_debug(world, rng: random.Random) -> dict[str, dict[str, Any]]:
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
                **debug,
            }

    return rows


def recent_perf_value(driver) -> float:
    if driver.starts <= 0:
        return 0.0

    score = 0.0
    score += max(0.0, 35.0 - float(driver.final_standings_pos or 40)) * 1.0
    score += max(0.0, 25.0 - float(driver.avg_finish)) * 0.40
    score += float(driver.wins) * 1.5
    score += float(driver.top10) * 0.20
    return score


def upside_value(driver) -> float:
    return (driver.potential * 0.15) * (max(0, driver.peak_age_start - driver.age) * 0.02)


def team_side_score_breakdown(driver, target_series_id: str, team) -> dict[str, float]:
    """
    This is the team-facing score: how much this team should want this driver.

    It intentionally differs from the driver-side option board:
      - more weight on driver fit/talent
      - team quality affects how picky the team is
      - Cup teams get extra readiness logic
      - lower series care more about potential/youth
    """
    ovr = float(driver.overall())
    upside = upside_value(driver)
    recent_perf = recent_perf_value(driver)
    sponsor_bonus = sponsor_driver_bonus(driver)
    team_strength = team_strength_score(team)

    series_profile = {
        "cup": {
            "overall_weight": 1.35,
            "potential_weight": 0.35,
            "performance_weight": 1.00,
            "sponsor_weight": 0.18,
            "youth_weight": 0.05,
            "min_ovr_soft_gate": 72,
        },
        "oreilly": {
            "overall_weight": 1.00,
            "potential_weight": 0.55,
            "performance_weight": 0.80,
            "sponsor_weight": 0.15,
            "youth_weight": 0.20,
            "min_ovr_soft_gate": 62,
        },
        "trucks": {
            "overall_weight": 0.78,
            "potential_weight": 0.70,
            "performance_weight": 0.65,
            "sponsor_weight": 0.12,
            "youth_weight": 0.28,
            "min_ovr_soft_gate": 54,
        },
        "arca": {
            "overall_weight": 0.55,
            "potential_weight": 0.85,
            "performance_weight": 0.45,
            "sponsor_weight": 0.10,
            "youth_weight": 0.38,
            "min_ovr_soft_gate": 45,
        },
    }.get(target_series_id, None)

    if series_profile is None:
        series_profile = {
            "overall_weight": 1.00,
            "potential_weight": 0.50,
            "performance_weight": 0.70,
            "sponsor_weight": 0.12,
            "youth_weight": 0.15,
            "min_ovr_soft_gate": 60,
        }

    youth = max(0.0, 27.0 - float(driver.age))

    talent_component = ovr * series_profile["overall_weight"]
    upside_component = upside * series_profile["potential_weight"]
    performance_component = recent_perf * series_profile["performance_weight"]
    sponsor_component = sponsor_bonus * series_profile["sponsor_weight"]
    youth_component = youth * series_profile["youth_weight"]

    cup_readiness_bonus = 0.0
    low_series_prospect_bonus = 0.0
    old_filler_penalty = 0.0
    underqualified_penalty = 0.0
    too_good_for_series_penalty = 0.0
    team_pickiness_penalty = 0.0

    if target_series_id == "cup":
        cup_readiness_bonus = cup_readiness_score(driver) * 0.35

        if driver.age >= 32 and driver.potential <= ovr + 1:
            old_filler_penalty = -12.0

        if ovr < series_profile["min_ovr_soft_gate"]:
            underqualified_penalty = -(series_profile["min_ovr_soft_gate"] - ovr) * 1.25

    elif target_series_id in ("oreilly", "trucks", "arca"):
        if driver.age <= 24 and driver.potential >= 78:
            low_series_prospect_bonus = 8.0
        elif driver.age <= 27 and driver.potential >= 74:
            low_series_prospect_bonus = 4.0

        # Helps stop random older Cup-level guys from looking like great ARCA/Truck fits.
        if target_series_id in ("trucks", "arca") and driver.age >= 30 and ovr >= 72:
            too_good_for_series_penalty = -8.0
        if target_series_id == "arca" and driver.age >= 28 and driver.potential <= ovr + 2:
            old_filler_penalty = -10.0

    # Better teams are pickier about weak drivers.
    if team_strength >= 88 and ovr < series_profile["min_ovr_soft_gate"] + 5:
        team_pickiness_penalty = -((series_profile["min_ovr_soft_gate"] + 5) - ovr) * 0.75
    elif team_strength >= 80 and ovr < series_profile["min_ovr_soft_gate"]:
        team_pickiness_penalty = -(series_profile["min_ovr_soft_gate"] - ovr) * 0.50

    total = (
        talent_component
        + upside_component
        + performance_component
        + sponsor_component
        + youth_component
        + cup_readiness_bonus
        + low_series_prospect_bonus
        + old_filler_penalty
        + underqualified_penalty
        + too_good_for_series_penalty
        + team_pickiness_penalty
    )

    return {
        "driver_overall": round(ovr, 4),
        "driver_potential": float(driver.potential),
        "team_strength": round(team_strength, 4),
        "talent_component": round(talent_component, 4),
        "upside_component": round(upside_component, 4),
        "performance_component": round(performance_component, 4),
        "sponsor_component": round(sponsor_component, 4),
        "youth_component": round(youth_component, 4),
        "cup_readiness_bonus": round(cup_readiness_bonus, 4),
        "low_series_prospect_bonus": round(low_series_prospect_bonus, 4),
        "old_filler_penalty": round(old_filler_penalty, 4),
        "underqualified_penalty": round(underqualified_penalty, 4),
        "too_good_for_series_penalty": round(too_good_for_series_penalty, 4),
        "team_pickiness_penalty": round(team_pickiness_penalty, 4),
        "team_total_score": round(total, 4),
    }


def team_side_explanation(row: dict[str, Any]) -> str:
    reasons: list[str] = []

    if float(row.get("talent_component") or 0) >= 95:
        reasons.append("high talent")
    if float(row.get("performance_component") or 0) >= 20:
        reasons.append("strong recent results")
    if float(row.get("upside_component") or 0) >= 5:
        reasons.append("development upside")
    if float(row.get("cup_readiness_bonus") or 0) >= 20:
        reasons.append("cup ready")
    if float(row.get("low_series_prospect_bonus") or 0) > 0:
        reasons.append("prospect fit")
    if float(row.get("sponsor_component") or 0) >= 12:
        reasons.append("sponsor appeal")
    if float(row.get("old_filler_penalty") or 0) < 0:
        reasons.append("older filler penalty")
    if float(row.get("underqualified_penalty") or 0) < 0:
        reasons.append("underqualified for seat")
    if float(row.get("too_good_for_series_penalty") or 0) < 0:
        reasons.append("too established for lower series")
    if float(row.get("team_pickiness_penalty") or 0) < 0:
        reasons.append("team is picky")

    return "; ".join(reasons) if reasons else "standard team fit"


def make_team_board_row(
    team_board_id: str,
    sim: int,
    sim_seed: int,
    season_index: int,
    season_year: int,
    offseason_to_year: int,
    option_series: str,
    option_team,
    driver_series_id: str,
    driver_state,
    driver,
    expired_map: dict[str, dict[str, Any]],
    re_sign_map: dict[str, dict[str, Any]],
    decision_debug_rows: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    breakdown = team_side_score_breakdown(driver, option_series, option_team)
    engine_breakdown = engine_market_score_breakdown(
        driver,
        option_series,
        option_team,
        source_series_id=driver_series_id,
    )
    expired_row = expired_map.get(driver.id, {})
    debug_row = decision_debug_rows.get(driver.id, {})

    old_team_id = expired_row.get("old_team_id") or debug_row.get("team_id_before")
    old_team_name = expired_row.get("old_team_name") or debug_row.get("team_name_before")

    row = {
        "team_board_id": team_board_id,
        "sim": sim,
        "sim_seed": sim_seed,
        "scenario_seed": sim_seed,
        "scenario": f"seed_{sim_seed}",
        "scenario_name": f"seed_{sim_seed}",
        "season_index": season_index,
        "season_year": season_year,
        "offseason_to_year": offseason_to_year,

        "option_series": option_series,
        "option_team_id": option_team.id,
        "option_team_name": team_name(option_team),
        "option_equipment": option_team.equipment,
        "option_reliability": option_team.reliability,
        "option_pit_crew": option_team.pit_crew,
        "option_team_strength": round(team_strength_score(option_team), 4),

        "driver_id": driver.id,
        "name": f"{driver.first_name} {driver.last_name}",
        "age": driver.age,
        "overall": round(driver.overall(), 4),
        "potential": driver.potential,
        "dev_rate": driver.dev_rate,
        "career_level": driver.career_level,
        "is_prospect": driver.is_prospect,
        "clutch_potential": driver.clutch_potential,
        "driver_current_series": driver_series_id,
        "driver_current_series_name": getattr(driver_state, "series_name", driver_series_id.title()),
        "series_before": debug_row.get("series_before", driver_series_id),
        "team_id_before": old_team_id,
        "team_name_before": old_team_name,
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

        "expired_this_offseason": driver.id in expired_map,
        "re_signed_this_offseason": driver.id in re_sign_map,

        "team_wants_old_driver": debug_row.get("team_wants"),
        "old_team_score": debug_row.get("team_score"),
        "old_team_threshold": debug_row.get("team_threshold"),
        "old_expected_finish": debug_row.get("expected_finish"),
        "old_actual_finish": debug_row.get("actual_finish"),
        "old_underperformance": debug_row.get("underperformance"),
        "driver_wanted_old_team": debug_row.get("driver_wants"),
        "driver_old_score": debug_row.get("driver_score"),
        "driver_old_threshold": debug_row.get("driver_threshold"),
        "driver_old_team_strength_view": debug_row.get("driver_team_strength_view"),
        "old_loyalty_bonus": debug_row.get("loyalty_bonus"),
        "old_performance_bonus": debug_row.get("performance_bonus"),
        "old_morale_bonus": debug_row.get("morale_bonus"),
        "old_ambition_penalty": debug_row.get("ambition_penalty"),

        # helpful comparison fields from the driver-side market logic
        "driver_side_series_value": round(driver_value_for_series(driver, option_series), 4),
        "driver_side_team_offer_score": round(team_offer_score_for_driver(driver, option_team, option_series), 4),
        "engine_market_score": engine_breakdown["total_score"],
        "engine_series_move_adjustment": engine_breakdown["series_move_adjustment"],

        **breakdown,
    }

    row["team_fit_explanation"] = team_side_explanation(row)
    return row


def build_team_board_rows_after_contracts(
    world_before_market,
    offseason_summary: dict[str, Any],
    decision_debug_rows: dict[str, dict[str, Any]],
    sim: int,
    sim_seed: int,
    season_index: int,
    season_year: int,
    offseason_to_year: int,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []

    open_teams = world_open_teams(world_before_market)
    free_agents = world_free_agents(world_before_market)
    expired_map = build_expired_map(offseason_summary)
    re_sign_map = build_re_sign_map(offseason_summary)

    for target_series_id, _target_state, team in open_teams:
        seats_open = max(0, getattr(team, "seat_count", len(team.drivers)) - len(team.drivers))
        team_board_id = f"sim{sim}_season{season_index}_{target_series_id}_{team.id}"
        per_team_rows: list[dict[str, Any]] = []

        for driver_series_id, driver_state, driver in free_agents:
            if not is_series_move_allowed(driver_series_id, target_series_id, driver):
                continue
            per_team_rows.append(
                make_team_board_row(
                    team_board_id=team_board_id,
                    sim=sim,
                    sim_seed=sim_seed,
                    season_index=season_index,
                    season_year=season_year,
                    offseason_to_year=offseason_to_year,
                    option_series=target_series_id,
                    option_team=team,
                    driver_series_id=driver_series_id,
                    driver_state=driver_state,
                    driver=driver,
                    expired_map=expired_map,
                    re_sign_map=re_sign_map,
                    decision_debug_rows=decision_debug_rows,
                )
            )

        # The engine selects drivers with market_score_breakdown. Keep the
        # custom team-fit model as a diagnostic, but make the primary rank
        # comparable to the actual signing order.
        per_team_rows.sort(key=lambda r: r["engine_market_score"], reverse=True)
        best_score = per_team_rows[0]["engine_market_score"] if per_team_rows else None
        analysis_order = sorted(per_team_rows, key=lambda r: r["team_total_score"], reverse=True)
        analysis_ranks = {row["driver_id"]: rank for rank, row in enumerate(analysis_order, 1)}

        for rank, row in enumerate(per_team_rows, start=1):
            row["team_rank"] = rank
            row["analysis_team_fit_rank"] = analysis_ranks[row["driver_id"]]
            row["seats_open"] = seats_open
            row["within_open_seat_count"] = rank <= seats_open
            row["chosen_outcome"] = "pending_market"
            row["signed_by_this_team"] = False
            row["signed_anywhere"] = False
            row["score_gap_to_team_best"] = (
                round(best_score - row["engine_market_score"], 4)
                if best_score is not None
                else None
            )

        rows.extend(per_team_rows)

    return rows


def update_team_rows_with_actual_signings(
    rows: list[dict[str, Any]],
    offseason_summary: dict[str, Any],
) -> list[dict[str, Any]]:
    global_signings = build_global_signing_map(offseason_summary)

    for row in rows:
        driver_id = row["driver_id"]
        signing = global_signings.get(driver_id)

        if signing:
            row["chosen_outcome"] = "global_market"
            row["signed_anywhere"] = True
            row["signed_team_id"] = signing.get("team_id")
            row["signed_team_name"] = signing.get("team_name")
            row["signed_series"] = signing.get("to_series")
            row["signed_by_this_team"] = (
                row["option_team_id"] == signing.get("team_id")
                and row["option_series"] == signing.get("to_series")
            )
        else:
            row["chosen_outcome"] = "unsigned"
            row["signed_anywhere"] = False
            row["signed_team_id"] = None
            row["signed_team_name"] = None
            row["signed_series"] = None
            row["signed_by_this_team"] = False

    return rows


def run_world_offseason_with_team_capture(
    world,
    sim: int,
    sim_seed: int,
    season_index: int,
    season_year: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    seed = stable_seed(sim_seed, season_index, season_year, "offseason")
    rng = random.Random(seed)
    decision_debug_rows = snapshot_expiring_decision_debug(world, rng)
    team_rows: list[dict[str, Any]] = []

    def capture_board(engine_world, summary: dict[str, Any]) -> None:
        team_rows.extend(build_team_board_rows_after_contracts(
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
        update_team_rows_with_actual_signings(team_rows, summary)

    summary = run_world_offseason(
        world,
        seed=seed,
        after_contracts=capture_board,
        after_market=capture_outcomes,
    )
    return summary, team_rows


def build_board_rows(raw_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        row for row in raw_rows
        if int(row.get("team_rank", 999)) <= TOP_DRIVERS_PER_TEAM_BOARD
    ]


def build_summary_rows(raw_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}

    for row in raw_rows:
        grouped.setdefault(row["team_board_id"], []).append(row)

    summary_rows: list[dict[str, Any]] = []

    for team_board_id, rows in grouped.items():
        rows = sorted(rows, key=lambda r: r["engine_market_score"], reverse=True)
        if not rows:
            continue

        first = rows[0]
        best = rows[0]
        second = rows[1] if len(rows) > 1 else None
        third = rows[2] if len(rows) > 2 else None
        signed = [r for r in rows if r.get("signed_by_this_team") is True]
        signed_sorted = sorted(signed, key=lambda r: int(r.get("team_rank", 999)))
        first_signed = signed_sorted[0] if signed_sorted else None

        summary_rows.append({
            "team_board_id": team_board_id,
            "sim": first["sim"],
            "sim_seed": first["sim_seed"],
            "scenario_seed": first.get("scenario_seed", first["sim_seed"]),
            "scenario": first["scenario"],
            "scenario_name": first.get("scenario_name", first["scenario"]),
            "season_index": first["season_index"],
            "season_year": first["season_year"],
            "offseason_to_year": first["offseason_to_year"],
            "option_series": first["option_series"],
            "option_team_id": first["option_team_id"],
            "option_team_name": first["option_team_name"],
            "option_equipment": first["option_equipment"],
            "option_reliability": first["option_reliability"],
            "option_team_strength": first["option_team_strength"],
            "seats_open": first["seats_open"],

            "best_driver": best["name"],
            "best_driver_id": best["driver_id"],
            "best_score": best["engine_market_score"],
            "best_analysis_team_fit_score": best["team_total_score"],
            "best_series_before": best["series_before"],
            "best_old_team": best["team_name_before"],

            "second_driver": None if second is None else second["name"],
            "second_score": None if second is None else second["engine_market_score"],

            "third_driver": None if third is None else third["name"],
            "third_score": None if third is None else third["engine_market_score"],

            "signed_driver": None if first_signed is None else first_signed["name"],
            "signed_driver_id": None if first_signed is None else first_signed["driver_id"],
            "signed_driver_rank": None if first_signed is None else first_signed["team_rank"],
            "signed_driver_score": None if first_signed is None else first_signed["engine_market_score"],
            "signed_top_choice": (
                None if first_signed is None
                else int(first_signed["team_rank"]) == 1
            ),
            "best_minus_second": (
                None if second is None
                else round(best["engine_market_score"] - second["engine_market_score"], 4)
            ),
            "best_minus_signed": (
                None if first_signed is None
                else round(best["engine_market_score"] - first_signed["engine_market_score"], 4)
            ),
        })

    return sorted(
        summary_rows,
        key=lambda r: (
            int(r["sim"]),
            int(r["season_index"]),
            str(r["option_series"]),
            str(r["option_team_name"]),
        ),
    )


def run_team_free_agent_analysis(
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
    print(f"Running {sims} fixed-seed sims with {seasons_per_sim} seasons...")
    print(f"Seeds: {SIM_SEEDS[:sims]}")

    raw_rows: list[dict[str, Any]] = []

    for sim in range(sims):
        sim_seed = SIM_SEEDS[sim]
        world = copy.deepcopy(base_world)

        for season_idx in range(1, seasons_per_sim + 1):
            season_year = world.year

            sim_full_world_season(world, sim_seed=sim_seed, season_index=season_idx)

            _, season_team_rows = run_world_offseason_with_team_capture(
                world=world,
                sim=sim,
                sim_seed=sim_seed,
                season_index=season_idx,
                season_year=season_year,
            )

            raw_rows.extend(season_team_rows)

        print(f"Completed {sim + 1}/{sims} seed={sim_seed}")

    board_rows = build_board_rows(raw_rows)
    summary_rows = build_summary_rows(raw_rows)

    write_csv(raw_rows, raw_output_path)
    write_csv(board_rows, board_output_path)
    write_csv(summary_rows, summary_output_path)

    print("\nDone.")
    print(f"Raw every team-driver option: {raw_output_path}")
    print(f"Top team boards:             {board_output_path}")
    print(f"Team-board summary:          {summary_output_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Audit free-agent options from each team's view.")
    parser.add_argument("--sims", type=positive_int, default=SIMS)
    parser.add_argument("--seasons", type=positive_int, default=SEASONS_PER_SIM)
    parser.add_argument("--raw-output", default=RAW_OUTPUT_PATH)
    parser.add_argument("--board-output", default=BOARD_OUTPUT_PATH)
    parser.add_argument("--summary-output", default=SUMMARY_OUTPUT_PATH)
    args = parser.parse_args()
    run_team_free_agent_analysis(
        args.sims, args.seasons, args.raw_output, args.board_output, args.summary_output
    )
