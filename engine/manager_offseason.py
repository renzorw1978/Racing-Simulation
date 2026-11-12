"""Player-controlled offseason actions for manager careers."""

from __future__ import annotations

import random

from engine.finances import series_budget_multiplier
from engine.finances import award_final_standings_prize_money
from engine.dev import run_offseason_progression
from engine.driver_market import process_contracts_and_resignings
from engine.race_sim import simulate_race
from engine.retirements import process_retirements
from engine.rookies import add_rookies
from engine.season import apply_race_result, assign_final_standings_positions, reset_for_new_season
from engine.sponsors import open_sponsor_rounds, pick_sponsor_rounds, run_sponsor_offseason, sponsor_fit_score
from engine.charter_market import run_charter_market
from engine.world_driver_market import SERIES_RANK, move_driver_between_states, run_world_driver_market
from engine.world_season_transition import build_world_season_summary
from models.car_entry import CarEntry
from models.sponsor_deal import SponsorDeal
from models.team import Team


MAX_TEAM_CARS = 4
FREE_AGENCY_WEEKS = 3
STARTING_BUDGETS = {
    "Underdog": 15_000_000,
    "Independent": 30_000_000,
    "Competitive": 60_000_000,
    "Well Funded": 100_000_000,
}


def simulate_to_first_offseason(world, seed: int | None = None) -> dict:
    """Simulate the setup year and pause before the offseason market runs."""
    if world.phase != "season" or world.past_world_seasons:
        raise ValueError("The expansion setup year can only run on a new world.")

    rng = random.Random(seed)
    for state in world.series_states.values():
        while state.race_index < len(state.schedule):
            track = state.current_track()
            if track is None:
                state.race_index += 1
            else:
                result = simulate_race(state, track, seed=rng.randrange(1_000_000_000))
                apply_race_result(state, result)
        state.phase = "season_complete"

    season_summary = build_world_season_summary(world)
    world.past_world_seasons.append(season_summary)
    return prepare_manager_offseason(world, seed=rng.randrange(1_000_000_000))


def prepare_manager_offseason(world, seed: int | None = None) -> dict:
    """Open a manager's three-week market before any AI teams can bid."""
    if seed is None:
        seed = random.randrange(1_000_000_000)

    summary = {
        "year": world.year,
        "series": {},
        "rookies_added": [],
        "global_signings": [],
    }
    finance_context = {}
    driver_origins = {}

    for series_id, state in world.series_states.items():
        assign_final_standings_positions(state)
        for driver in state.drivers.values():
            old_team = state.teams.get(driver.team_id)
            driver_origins[driver.id] = {
                "series_id": series_id,
                "team_id": driver.team_id,
                "team_name": (old_team.organization or old_team.name) if old_team else None,
                "team_quality": (
                    round((old_team.equipment + old_team.reliability + old_team.pit_crew) / 3, 1)
                    if old_team else None
                ),
                "final_position": driver.final_standings_pos,
                "wins": driver.wins,
                "overall": round(driver.overall(), 1),
            }
        opening_budgets = {team.id: team.current_budget for team in state.teams.values()}
        operating_costs = {team.id: team.season_operating_costs for team in state.teams.values()}
        prize_rows = award_final_standings_prize_money(state)
        prize_by_team = {row["team_id"]: row["amount"] for row in prize_rows}
        finance_context[series_id] = {
            "opening_budgets": opening_budgets,
            "operating_costs": operating_costs,
            "prize_by_team": prize_by_team,
        }

        progression_results = run_offseason_progression(state, seed)
        retirement_results = process_retirements(state, seed)
        manual_team_ids = set()
        if world.player_team_id in state.teams:
            manual_team_ids.add(world.player_team_id)
        contract_results = process_contracts_and_resignings(
            state,
            seed,
            manual_team_ids=manual_team_ids,
        )
        summary["series"][series_id] = {
            "progression": progression_results,
            "retired": [
                {"driver_id": d.id, "name": f"{d.first_name} {d.last_name}", "age": d.age}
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
        state.phase = "offseason_decisions"

    # Rookies join the same free-agent pool as expired veterans so the player
    # sees the complete market before committing the expansion team's budget.
    summary["rookies_added"] = add_rookies(world, seed)
    free_agent_context = {}
    for source_series_id, _, driver in available_free_agents(world):
        free_agent_context[driver.id] = driver_origins.get(driver.id, {
            "series_id": source_series_id,
            "team_id": None,
            "team_name": "Rookie / Independent",
            "team_quality": None,
            "final_position": None,
            "wins": 0,
            "overall": round(driver.overall(), 1),
        })
    summary["free_agent_context"] = free_agent_context
    world.pending_expansion_offseason = {
        "seed": seed,
        "summary": summary,
        "finance_context": finance_context,
        "market_week": 1,
        "player_offers": [],
        "player_offer_history": [],
        "free_agent_context": free_agent_context,
    }
    world.last_world_offseason_summary = summary
    world.phase = "offseason_decisions"
    return summary


def complete_manager_offseason(world) -> dict:
    """Run AI bidding after the player's three free-agency weeks."""
    pending = getattr(world, "pending_expansion_offseason", None)
    if world.phase != "offseason_decisions" or not pending:
        raise ValueError("There is no manager offseason waiting to be completed.")
    if not world.player_team_id or world.find_team(world.player_team_id) is None:
        raise ValueError("A managed team is required before completing the offseason.")
    if int(pending.get("market_week", 1)) <= FREE_AGENCY_WEEKS:
        raise ValueError("Complete all three free-agency weeks before finishing the offseason.")

    seed = int(pending["seed"])
    summary = pending["summary"]
    summary["player_market_results"] = list(pending.get("player_offer_history", []))
    summary["free_agent_context"] = pending.get("free_agent_context", {})
    finance_context = pending["finance_context"]
    excluded_team_ids = {world.player_team_id}

    summary["global_signings"] = run_world_driver_market(
        world,
        seed,
        excluded_team_ids=excluded_team_ids,
    )

    for series_id, state in world.series_states.items():
        excluded_here = excluded_team_ids if world.player_team_id in state.teams else set()
        sponsor_summary = run_sponsor_offseason(
            state,
            seed,
            excluded_autofill_team_ids=excluded_here,
        )
        state_summary = summary["series"][series_id]
        state_summary["sponsor_renewed"] = sponsor_summary["renewed"]
        state_summary["sponsor_expired"] = sponsor_summary["expired"]
        state_summary["sponsor_new_signings"] = sponsor_summary["new_signings"]
        state_summary["budgets"] = sponsor_summary["budgets"]

        if series_id == "cup":
            charter_summary = run_charter_market(state, seed)
            state_summary["charter_values"] = charter_summary["values"]
            state_summary["charter_sales"] = charter_summary["sales"]
            state_summary["charter_leases"] = charter_summary["leases"]
            state_summary["charter_lease_expirations"] = charter_summary["lease_expirations"]

        context = finance_context[series_id]
        for row in state_summary["budgets"]:
            team = state.teams[row["team_id"]]
            opening = context["opening_budgets"].get(team.id, team.base_budget)
            row["opening_budget"] = opening
            row["prize_money"] = context["prize_by_team"].get(team.id, 0)
            row["operating_costs"] = context["operating_costs"].get(team.id, 0)
            row["current_budget"] = team.current_budget
            row["net_change"] = team.current_budget - opening
            row["racing_cash_flow"] = row["sponsor_income"] + row["prize_money"] - row["operating_costs"]
            team.season_operating_costs = 0
        state.last_offseason_summary = state_summary

    for state in world.series_states.values():
        state.year += 1
        reset_for_new_season(state)
        state.phase = "offseason_complete"

    world.year += 1
    world.phase = "offseason_complete"
    world.last_world_offseason_summary = summary
    world.pending_expansion_offseason = None
    return summary


def scaled_starting_budget(series_id: str, level: str) -> int:
    if level not in STARTING_BUDGETS:
        raise ValueError(f"Unknown starting-budget level: {level}")
    return int(round(STARTING_BUDGETS[level] * series_budget_multiplier(series_id)))


def initial_car_cost(series_id: str) -> int:
    return int(round(5_000_000 * series_budget_multiplier(series_id) / 50_000) * 50_000)


def car_purchase_cost(team) -> int:
    """Return the price of the team's next permanent entry."""
    existing_cars = len(getattr(team, "drivers", []))
    existing_entries = max(existing_cars, int(getattr(team, "seat_count", 0)))
    base = initial_car_cost(getattr(team, "series_id", "cup"))
    return int(round(base * (1.0 + existing_entries * 0.25) / 50_000) * 50_000)


def purchase_car(state, team, car_number: str) -> tuple[bool, str, CarEntry | None]:
    car_number = str(car_number).strip()
    if not car_number or not car_number.isdigit() or not 0 <= int(car_number) <= 99:
        return False, "Car number must be a number from 0 to 99.", None
    if len(state.entries_for_team(team.id)) >= MAX_TEAM_CARS:
        return False, f"A team can operate at most {MAX_TEAM_CARS} cars.", None
    if any(str(entry.car_number) == car_number for entry in state.entries.values() if entry.active):
        return False, f"Car #{car_number} is already used in {state.series_name}.", None

    cost = car_purchase_cost(team)
    if team.current_budget < cost:
        return False, f"You need ${cost:,} to add another car.", None

    index = len(state.entries_for_team(team.id, active_only=False)) + 1
    entry = CarEntry(
        id=f"{team.id}_entry_{index}",
        series_id=state.series_id,
        team_id=team.id,
        car_number=car_number,
    )
    state.add_entry(entry)
    team.seat_count += 1
    if team.seat_count == 1:
        team.car_number = car_number
    team.current_budget -= cost
    return True, f"Car #{car_number} added for ${cost:,}.", entry


def create_expansion_team(
    world,
    series_id: str,
    organization: str,
    budget_level: str,
    car_number: str,
) -> tuple[bool, str, Team | None]:
    if getattr(world, "player_created_team_id", None):
        return False, "This career has already created an expansion team.", None
    if world.phase not in {"offseason_decisions", "offseason_complete"} or not world.past_world_seasons:
        return False, "Expansion teams can be created after the first completed season.", None
    if series_id not in world.series_states:
        return False, "Unknown series.", None

    organization = organization.strip()
    if len(organization) < 2:
        return False, "Enter a team name with at least two characters.", None
    state = world.series_states[series_id]
    if any((team.organization or "").casefold() == organization.casefold() for team in state.teams.values()):
        return False, "A team with that name already exists in this series.", None

    suffix = 1
    while f"{series_id}_player_t{suffix}" in state.teams:
        suffix += 1
    team_id = f"{series_id}_player_t{suffix}"
    capital = scaled_starting_budget(series_id, budget_level)
    cup_equivalent = capital / max(series_budget_multiplier(series_id), 0.01)
    if cup_equivalent >= 80_000_000:
        baseline = 75
    elif cup_equivalent >= 50_000_000:
        baseline = 68
    elif cup_equivalent >= 25_000_000:
        baseline = 61
    else:
        baseline = 55

    team = Team(
        id=team_id,
        name=organization,
        organization=organization,
        car_number=str(car_number).strip(),
        equipment=baseline,
        reliability=min(99, baseline + 2),
        pit_crew=max(50, baseline - 3),
        seat_count=0,
        base_budget=capital,
        current_budget=capital,
        series_id=series_id,
    )
    state.add_team(team)
    success, message, _ = purchase_car(state, team, car_number)
    if not success:
        state.teams.pop(team.id, None)
        return False, message, None

    world.player_team_id = team.id
    world.player_created_team_id = team.id
    world.game_mode = "manager"
    return True, f"{organization} joined {state.series_name}. {message}", team


def available_free_agents(world) -> list[tuple[str, object, object]]:
    rows = []
    for series_id, state in world.series_states.items():
        for driver in state.free_agents():
            rows.append((series_id, state, driver))
    return sorted(rows, key=lambda row: (row[2].overall(), row[2].potential), reverse=True)


def eligible_free_agents(world, target_series_id: str) -> list[tuple[str, object, object]]:
    # A player-controlled expansion team may take a chance on any unsigned
    # driver. The normal AI market remains bound by the series ladder rules.
    return available_free_agents(world)


def free_agent_interest(world, team_id: str, driver_id: str, years: int, offer_cost: int | None = None) -> dict:
    """Return a transparent 5-95% estimate of a driver's interest."""
    found = world.find_team(team_id)
    candidate = next((row for row in available_free_agents(world) if row[2].id == driver_id), None)
    if found is None or candidate is None:
        return {"likelihood": 0, "reason": "Driver or team is unavailable."}

    target_series_id, target_state, team = found
    source_series_id, _, driver = candidate
    pending = getattr(world, "pending_expansion_offseason", None) or {}
    origin = pending.get("free_agent_context", {}).get(driver.id, {})
    previous_quality = origin.get("team_quality")
    team_quality = (team.equipment + team.reliability + team.pit_crew) / 3
    driver_quality = driver.overall()

    quality_fit = (team_quality - driver_quality) * 0.8
    previous_team_comparison = (
        (team_quality - float(previous_quality)) * 0.9
        if previous_quality is not None else 2.0
    )
    previous_position = origin.get("final_position")
    performance_expectation = 0.0
    if previous_position is not None:
        performance_expectation = -max(0.0, 16.0 - float(previous_position)) * 0.55
        performance_expectation += min(5.0, max(0.0, float(previous_position) - 20.0) * 0.25)

    scale = max(series_budget_multiplier(target_series_id), 0.01)
    cup_equivalent_budget = team.current_budget / scale
    budget_security = max(-10.0, min(12.0, (cup_equivalent_budget - 30_000_000) / 4_000_000))
    contract_bonus = (max(1, min(3, years)) - 1) * 6.0

    source_rank = SERIES_RANK.get(source_series_id, 4)
    target_rank = SERIES_RANK.get(target_series_id, 4)
    if target_rank < source_rank:
        series_move = (source_rank - target_rank) * 8.0
    elif target_rank > source_rank:
        series_move = -(target_rank - source_rank) * 13.0
    else:
        series_move = 0.0

    team_positions = [
        d.final_standings_pos for d in team.drivers
        if d.final_standings_pos is not None and d.starts > 0
    ]
    team_performance = max(-6.0, min(8.0, 8.0 - min(team_positions) * 0.45)) if team_positions else -5.0
    score = 50.0 + quality_fit + previous_team_comparison + performance_expectation
    score += budget_security + contract_bonus + series_move + team_performance
    base_likelihood = int(round(max(5.0, min(95.0, score))))
    base_cost = driver_signing_cost(driver, target_series_id, years)
    cost = negotiated_signing_cost(driver, target_series_id, years, offer_cost)
    pay_bonus = round((cost / base_cost - 1) * 20)
    likelihood = max(5, min(95, base_likelihood + pay_bonus))
    return {
        "likelihood": likelihood,
        "base_likelihood": base_likelihood,
        "pay_bonus": likelihood - base_likelihood,
        "team_quality": round(team_quality, 1),
        "driver_overall": round(driver_quality, 1),
        "previous_team": origin.get("team_name") or "Rookie / Independent",
        "previous_team_quality": previous_quality,
        "previous_finish": previous_position,
        "quality_fit": round(quality_fit, 1),
        "previous_team_comparison": round(previous_team_comparison, 1),
        "performance_expectation": round(performance_expectation, 1),
        "budget_security": round(budget_security, 1),
        "contract_bonus": round(contract_bonus, 1),
        "series_move": round(series_move, 1),
        "team_performance": round(team_performance, 1),
    }


def make_free_agent_offer(world, team_id: str, driver_id: str, years: int, offer_cost: int | None = None) -> tuple[bool, str]:
    pending = getattr(world, "pending_expansion_offseason", None)
    if world.phase != "offseason_decisions" or not pending:
        return False, "Free-agency offers are only available during the three-week market."
    week = int(pending.get("market_week", 1))
    if week > FREE_AGENCY_WEEKS:
        return False, "The three-week player market has ended."
    found = world.find_team(team_id)
    if found is None:
        return False, "Managed team not found."
    target_series_id, target_state, team = found
    if not 1 <= years <= 3:
        return False, "Contracts must be between one and three years."
    if not any(entry.driver_id is None for entry in target_state.entries_for_team(team.id)):
        return False, "Buy an open car before making another driver offer."
    if any(offer["driver_id"] == driver_id for offer in pending.get("player_offers", [])):
        return False, "You already offered this driver a contract this week."

    try:
        interest = free_agent_interest(world, team_id, driver_id, years, offer_cost)
    except ValueError as exc:
        return False, str(exc)
    if interest["likelihood"] <= 0:
        return False, interest.get("reason", "The driver is unavailable.")
    driver = next(row[2] for row in available_free_agents(world) if row[2].id == driver_id)
    cost = negotiated_signing_cost(driver, target_series_id, years, offer_cost)
    if team.current_budget < cost:
        return False, f"You need ${cost:,} to make this offer."
    pending.setdefault("player_offers", []).append({
        "week": week,
        "team_id": team_id,
        "driver_id": driver_id,
        "driver_name": f"{driver.first_name} {driver.last_name}",
        "years": years,
        "cost": cost,
        "likelihood": interest["likelihood"],
    })
    return True, f"Offer submitted to {driver.first_name} {driver.last_name} ({interest['likelihood']}% interest)."


def advance_free_agency_week(world) -> list[dict]:
    pending = getattr(world, "pending_expansion_offseason", None)
    if world.phase != "offseason_decisions" or not pending:
        raise ValueError("There is no active player free-agency period.")
    week = int(pending.get("market_week", 1))
    if week > FREE_AGENCY_WEEKS:
        raise ValueError("All three free-agency weeks are complete.")

    rng = random.Random(int(pending["seed"]) + week * 1009)
    results = []
    for offer in list(pending.get("player_offers", [])):
        result = dict(offer)
        roll = rng.randint(1, 100)
        result["roll"] = roll
        if roll <= offer["likelihood"]:
            success, message = sign_free_agent(
                world, offer["team_id"], offer["driver_id"], offer["years"], offer_cost=offer["cost"]
            )
            result["status"] = "Accepted" if success else "Unavailable"
            result["detail"] = message
        else:
            result["status"] = "Declined"
            result["detail"] = "The driver will reconsider future offers if still unsigned."
        results.append(result)

    pending.setdefault("player_offer_history", []).extend(results)
    pending["player_offers"] = []
    pending["market_week"] = week + 1
    return results


def driver_signing_cost(driver, target_series_id: str, years: int) -> int:
    cup_cost = 500_000 + max(0.0, driver.overall() - 40.0) * 110_000 + driver.potential * 20_000
    contract_factor = 0.75 + max(1, years) * 0.25
    cost = cup_cost * contract_factor * series_budget_multiplier(target_series_id)
    return max(100_000, int(round(cost / 50_000) * 50_000))


def negotiated_signing_cost(driver, series_id: str, years: int, offer_cost: int | None = None) -> int:
    """Validate a total upfront offer, within 25% of the normal signing cost."""
    base = driver_signing_cost(driver, series_id, years)
    if offer_cost is None:
        return base
    if isinstance(offer_cost, bool) or not isinstance(offer_cost, int) or not base * .75 <= offer_cost <= base * 1.25:
        raise ValueError("Offer must be a whole dollar amount between 75% and 125% of the asking price.")
    return offer_cost


def sign_free_agent(world, team_id: str, driver_id: str, years: int, offer_cost: int | None = None) -> tuple[bool, str]:
    found = world.find_team(team_id)
    if found is None:
        return False, "Managed team not found."
    target_series_id, target_state, team = found
    if not 1 <= years <= 3:
        return False, "Contracts must be between one and three years."
    if not any(entry.driver_id is None for entry in target_state.entries_for_team(team.id)):
        return False, "Buy an open car before signing another driver."

    candidate = next((row for row in available_free_agents(world) if row[2].id == driver_id), None)
    if candidate is None:
        return False, "That driver is no longer a free agent."
    _, old_state, driver = candidate
    try:
        cost = negotiated_signing_cost(driver, target_series_id, years, offer_cost)
    except ValueError as exc:
        return False, str(exc)
    if team.current_budget < cost:
        return False, f"You need ${cost:,} to sign this driver."

    team.current_budget -= cost
    driver.contract_years = years
    driver.race_sponsors = {}
    move_driver_between_states(old_state, target_state, driver, team)
    return True, f"Signed {driver.first_name} {driver.last_name} for {years} year(s) (${cost:,})."


def sponsor_offers(state, team, driver) -> list[dict]:
    open_rounds = open_sponsor_rounds(state, driver)
    existing = {deal.sponsor_id for deal in team.sponsor_deals if deal.driver_id == driver.id}
    rows = []
    for sponsor in state.sponsors.values():
        if sponsor.id in existing:
            continue
        if sponsor.exclusive_affinity and driver.id not in sponsor.driver_affinity and team.id not in sponsor.team_affinity:
            continue
        maximum = min(sponsor.max_races, len(open_rounds))
        if maximum < sponsor.min_races:
            continue
        rows.append({
            "sponsor": sponsor,
            "fit": round(sponsor_fit_score(sponsor, team, driver), 1),
            "min_races": sponsor.min_races,
            "max_races": maximum,
            "money_per_race": sponsor.budget_per_race * series_budget_multiplier(state.series_id),
        })
    return sorted(rows, key=lambda row: (row["fit"], row["money_per_race"]), reverse=True)


def sign_sponsor(
    state,
    team_id: str,
    driver_id: str,
    sponsor_id: str,
    races: int,
    years: int = 1,
    seed: int | None = None,
    credit_income: bool = True,
) -> tuple[bool, str]:
    team = state.teams.get(team_id)
    driver = state.drivers.get(driver_id)
    sponsor = state.sponsors.get(sponsor_id)
    if team is None or driver is None or driver.team_id != team_id or sponsor is None:
        return False, "The selected team, driver, or sponsor is unavailable."
    offer = next((row for row in sponsor_offers(state, team, driver) if row["sponsor"].id == sponsor_id), None)
    if offer is None:
        return False, "That sponsor cannot offer this car a deal."
    if not offer["min_races"] <= races <= offer["max_races"]:
        return False, f"Choose between {offer['min_races']} and {offer['max_races']} races."
    if not 1 <= years <= 3:
        return False, "Sponsor contracts must be between one and three years."

    open_rounds = open_sponsor_rounds(state, driver)
    rounds = pick_sponsor_rounds(sponsor, open_rounds, races, random.Random(seed))
    for rnd in rounds:
        driver.race_sponsors[rnd] = sponsor.id
    team.sponsor_deals.append(SponsorDeal(
        sponsor_id=sponsor.id,
        team_id=team.id,
        driver_id=driver.id,
        races=len(rounds),
        rounds=rounds,
        money_per_race=sponsor.budget_per_race,
        start_year=state.year,
        end_year=state.year + years - 1,
    ))
    income = int(round(sponsor.budget_per_race * len(rounds) * series_budget_multiplier(state.series_id)))
    if credit_income:
        team.current_budget += income
        detail = f"added ${income:,} to the budget"
    else:
        detail = f"secured ${income:,} for the upcoming season"
    return True, f"Signed {sponsor.name} for {len(rounds)} races and {detail}."
