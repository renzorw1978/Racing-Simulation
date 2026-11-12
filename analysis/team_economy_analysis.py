"""Seeded, full-season cash-flow and development audit.

Run with python -m analysis.team_economy_analysis --output PATH.
Opening cash already contains that season's prepaid sponsorship; record it
before racing so race expenses are not omitted from annual cash changes.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean, pstdev

from analysis.common import PROJECT_ROOT, positive_int, simulate_world_season, stable_seed
from engine.world_factory import build_new_world
from engine.world_offseason import run_world_offseason
from engine.sponsors import initialize_sponsors_for_new_league


OUTPUT_PATH = "analysis/output/team_economy_audit.json"


def audit(sims: int = 5, seasons: int = 10) -> dict:
    if sims < 1 or seasons < 1:
        raise ValueError("sims and seasons must be at least 1")
    rows = []
    starting_ratings = {}
    for sim in range(sims):
        world = build_new_world()
        # Replace unseeded initial sponsorship and its prepaid cash.
        for sid, state in world.series_states.items():
            starting_ratings[sid] = {
                area: [getattr(team, area) for team in state.teams.values()]
                for area in ("equipment", "reliability")
            }
            for team in state.teams.values():
                team.current_budget = team.base_budget
            initialize_sponsors_for_new_league(state, seed=stable_seed("economy-start", sim, sid))
        for season in range(1, seasons + 1):
            season_year = world.year
            opening = {
                (sid, t.id): (t.current_budget, t.equipment, t.reliability)
                for sid, state in world.series_states.items() for t in state.teams.values()
            }
            simulate_world_season(world, seed=stable_seed("economy-races", sim, season))
            summary = run_world_offseason(world, seed=stable_seed("economy-offseason", sim, season))
            for sid, series in summary["series"].items():
                for row in series["budgets"]:
                    cash, equipment, reliability = opening[sid, row["team_id"]]
                    rows.append({
                        "sim": sim,
                        "sim_seed": sim,
                        "season_index": season,
                        "season_year": season_year,
                        "series_id": sid,
                        "series_name": world.series_states[sid].series_name,
                        "team_id": row["team_id"],
                        "team_name": row["team_name"],
                        "base_budget": row["base_budget"],
                        "opening_cash": cash,
                        "closing_cash": row["current_budget"],
                        "cash_change": row["current_budget"] - cash,
                        "offseason_net_change": row["net_change"],
                        "racing_cash_flow": row["racing_cash_flow"],
                        "sponsor_income": row["sponsor_income"],
                        "operating_costs": row["operating_costs"],
                        "operating_reserve": row["operating_reserve"],
                        "development_cash_per_car": row["development_cash_per_car"],
                        "prize_money": row["prize_money"],
                        "sponsor_races": row["sponsor_races"],
                        "equipment": row["equipment"], "reliability": row["reliability"],
                        "equipment_change": row["equipment"] - equipment,
                        "reliability_change": row["reliability"] - reliability,
                    })
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["series_id"]].append(row)
    summary = {}
    for sid, samples in grouped.items():
        final = [r for r in samples if r["season_index"] == seasons]
        summary[sid] = {
            "loss_season_pct": round(100 * mean(r["cash_change"] < 0 for r in samples), 1),
            "mean_annual_cash_change": round(mean(r["cash_change"] for r in samples)),
            "mean_sponsor_income": round(mean(r["sponsor_income"] for r in samples)),
            "mean_operating_costs": round(mean(r["operating_costs"] for r in samples)),
            "mean_prize_money": round(mean(r["prize_money"] for r in samples)),
            "final_mean_cash": round(mean(r["closing_cash"] for r in final)),
            "final_mean_equipment": round(mean(r["equipment"] for r in final), 2),
            "final_mean_reliability": round(mean(r["reliability"] for r in final), 2),
            "final_negative_cash_pct": round(100 * mean(r["closing_cash"] < 0 for r in final), 1),
        }
        for area in ("equipment", "reliability"):
            summary[sid][f"initial_mean_{area}"] = round(mean(starting_ratings[sid][area]), 2)
            summary[sid][f"initial_spread_{area}"] = round(pstdev(starting_ratings[sid][area]), 2)
            summary[sid][f"final_spread_{area}"] = round(mean(
                pstdev(r[area] for r in final if r["sim"] == sim) for sim in range(sims)
            ), 2)
            summary[sid][f"final_elite_{area}_per_world"] = round(
                sum(r[area] >= 90 for r in final) / sims, 2)
    return {"sims": sims, "seasons": seasons, "summary": summary, "rows": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sims", type=positive_int, default=5)
    parser.add_argument("--seasons", type=positive_int, default=10)
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    args = parser.parse_args()
    result = audit(args.sims, args.seasons)
    destination = args.output if args.output.is_absolute() else PROJECT_ROOT / args.output
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result["summary"], indent=2))
