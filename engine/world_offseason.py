#works with offseason.py but for all series

from __future__ import annotations
import random
from collections.abc import Callable
from typing import Any

from engine.dev import run_offseason_progression
from engine.driver_market import process_contracts_and_resignings
from engine.retirements import process_retirements
from engine.sponsors import run_sponsor_offseason
from engine.charter_market import run_charter_market
from engine.season import reset_for_new_season, assign_final_standings_positions
from engine.finances import award_final_standings_prize_money

from engine.rookies import add_rookies
from engine.world_driver_market import run_world_driver_market


def run_world_offseason(
    world,
    seed: int | None = None,
    after_contracts: Callable[[Any, dict], None] | None = None,
    after_market: Callable[[Any, dict], None] | None = None,
) -> dict:
    """Run the canonical offseason, with optional read-only analysis hooks.

    ``after_contracts`` runs after expiring contracts open seats but before the
    global market. ``after_market`` runs immediately after market signings.
    Hooks let offline reports capture those transient states without copying
    and eventually drifting from the engine workflow.
    """
    if getattr(world, "game_mode", "sandbox") == "single_season":
        raise ValueError("Single-season saves end after the championship")
    summary = {
        "year": world.year,
        "series": {},
        "rookies_added": [],
        "global_signings": [],
    }

    if seed is None:
        seed = random.randrange(1_000_000_000)
    finance_context = {}

    for series_id, state in world.series_states.items():
        manual_team_ids = set()
        if getattr(world, "game_mode", "sandbox") == "manager" and world.player_team_id in state.teams:
            manual_team_ids.add(world.player_team_id)
        assign_final_standings_positions(state)
        opening_budgets = {team.id: team.current_budget for team in state.teams.values()}
        operating_costs = {team.id: team.season_operating_costs for team in state.teams.values()}
        prize_rows = award_final_standings_prize_money(state)
        prize_by_team = {row["team_id"]: row["amount"] for row in prize_rows}
        finance_context[series_id] = (opening_budgets, operating_costs, prize_by_team)

        progression_results = run_offseason_progression(state, seed)
        retirement_results = process_retirements(state, seed)
        contract_results = process_contracts_and_resignings(
            state,
            seed,
            manual_team_ids=manual_team_ids,
        )

        series_summary = {
            "progression": progression_results,
            "retired": [
                {
                    "driver_id": d.id,
                    "name": f"{d.first_name} {d.last_name}",
                    "age": d.age,
                }
                for d in retirement_results
            ],
            "re_signings": contract_results["re_signings"],
            "expired_contracts": contract_results["expired_contracts"],
            "sponsor_renewed": [],
            "sponsor_expired": [],
            "sponsor_new_signings": [],
            "budgets": [],
            "prize_money": prize_rows,
            "charter_values": [],
            "charter_sales": [],
            "charter_leases": [],
            "charter_lease_expirations": [],
        }

        summary["series"][series_id] = series_summary

    if after_contracts is not None:
        after_contracts(world, summary)

    excluded_market_teams = set()
    if getattr(world, "game_mode", "sandbox") == "manager" and world.player_team_id:
        excluded_market_teams.add(world.player_team_id)
    signings = run_world_driver_market(world, seed, excluded_team_ids=excluded_market_teams)
    summary["global_signings"] = signings

    if after_market is not None:
        after_market(world, summary)

    pool_rows = add_rookies(world, seed)
    summary["rookies_added"] = pool_rows

    for series_id, state in world.series_states.items():
        opening_budgets, operating_costs, prize_by_team = finance_context[series_id]
        excluded_sponsor_teams = set()
        if getattr(world, "game_mode", "sandbox") == "manager" and world.player_team_id in state.teams:
            excluded_sponsor_teams.add(world.player_team_id)
        sponsor_summary = run_sponsor_offseason(
            state,
            seed,
            excluded_autofill_team_ids=excluded_sponsor_teams,
        )
        summary["series"][series_id]["sponsor_renewed"] = sponsor_summary["renewed"]
        summary["series"][series_id]["sponsor_expired"] = sponsor_summary["expired"]
        summary["series"][series_id]["sponsor_new_signings"] = sponsor_summary["new_signings"]
        summary["series"][series_id]["budgets"] = sponsor_summary["budgets"]

        if series_id == "cup":
            charter_summary = run_charter_market(state, seed)
            summary["series"][series_id]["charter_values"] = charter_summary["values"]
            summary["series"][series_id]["charter_sales"] = charter_summary["sales"]
            summary["series"][series_id]["charter_leases"] = charter_summary["leases"]
            summary["series"][series_id]["charter_lease_expirations"] = charter_summary["lease_expirations"]

        # Refresh the rows after charter transactions so the UI shows the real
        # closing balance rather than the pre-market balance.
        for row in summary["series"][series_id]["budgets"]:
            team = state.teams[row["team_id"]]
            row["opening_budget"] = opening_budgets[row["team_id"]]
            row["prize_money"] = prize_by_team.get(row["team_id"], 0)
            row["operating_costs"] = operating_costs[row["team_id"]]
            row["current_budget"] = team.current_budget
            row["net_change"] = team.current_budget - opening_budgets[row["team_id"]]
            # A separate operating cash-flow figure includes costs already paid
            # during racing. net_change remains the offseason transaction total.
            row["racing_cash_flow"] = row["sponsor_income"] + row["prize_money"] - row["operating_costs"]
            team.season_operating_costs = 0

    for state in world.series_states.values():
        state.year += 1
        reset_for_new_season(state)

    world.year += 1
    world.phase = "offseason_complete"
    world.last_world_offseason_summary = summary

    return summary
