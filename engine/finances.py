"""Shared team-finance calculations."""

from __future__ import annotations


SERIES_BUDGET_MULTIPLIERS = {
    "cup": 1.0,
    "oreilly": 0.45,
    "trucks": 0.30,
    "arca": 0.15,
}


def series_budget_multiplier(series_id: str | None) -> float:
    return SERIES_BUDGET_MULTIPLIERS.get(series_id or "cup", 1.0)


def race_operating_cost(team) -> int:
    """Return the cost of entering one team car in one race."""
    # Staff, transport and entry overhead do not disappear with weak equipment.
    # Keep elite-car costs similar while preventing cheap backmarkers from
    # banking almost their entire sponsorship income every season.
    raw_cost = 300_000 + team.equipment * team.reliability * 45
    scaled_cost = raw_cost * series_budget_multiplier(getattr(team, "series_id", "cup"))
    return max(50_000, int(round(scaled_cost / 10_000) * 10_000))


def sponsor_income_for_season(team, season_year: int) -> int:
    """Calculate revenue only from deals active during ``season_year``."""
    gross = sum(
        deal.races * deal.money_per_race
        for deal in team.sponsor_deals
        if deal.start_year <= season_year <= deal.end_year
    )
    multiplier = series_budget_multiplier(getattr(team, "series_id", "cup"))
    return int(round(gross * multiplier))


def standings_prize(position: int, series_id: str | None = "cup") -> int:
    """Return the payout for one car's final championship position."""
    if position < 1:
        return 0
    cup_value = max(250_000, int(round(8_000_000 * (0.88 ** (position - 1)))))
    return int(round(cup_value * series_budget_multiplier(series_id)))


def award_final_standings_prize_money(state) -> list[dict]:
    """Pay each team for its drivers once per completed season."""
    if state.prize_money_awarded_year == state.year:
        return []

    payouts: dict[str, int] = {}
    for driver in state.drivers.values():
        if driver.team_id not in state.teams or driver.final_standings_pos is None:
            continue
        payouts[driver.team_id] = payouts.get(driver.team_id, 0) + standings_prize(
            driver.final_standings_pos,
            state.series_id,
        )

    rows = []
    for team_id, amount in payouts.items():
        team = state.teams[team_id]
        team.current_budget += amount
        rows.append({"team_id": team.id, "team_name": team.name, "amount": amount})

    state.prize_money_awarded_year = state.year
    return rows


def projected_end_season_budget(state, team, include_upcoming_sponsors: bool = False) -> dict[str, int]:
    """Estimate closing cash from scheduled costs and current points position."""
    if include_upcoming_sponsors:
        remaining_races = sum(track is not None for track in state.schedule)
    else:
        remaining_races = sum(track is not None for track in state.schedule[state.race_index:])
    active_cars = sum(driver.team_id == team.id for driver in state.active_drivers())
    projected_costs = remaining_races * active_cars * race_operating_cost(team)

    active_driver_ids = [driver.id for driver in state.active_drivers()]
    if state.race_index == 0 or include_upcoming_sponsors:
        ordered = sorted(active_driver_ids, key=lambda did: state.drivers[did].overall(), reverse=True)
    else:
        from engine.season import standings_order
        ordered = [did for did in standings_order(state) if did in active_driver_ids]
    projected_prize = sum(
        standings_prize(ordered.index(driver.id) + 1, state.series_id)
        for driver in team.drivers
        if driver.id in ordered
    )
    upcoming_sponsors = (
        sponsor_income_for_season(team, state.year + 1)
        if include_upcoming_sponsors else 0
    )
    projected_budget = int(team.current_budget + upcoming_sponsors - projected_costs + projected_prize)
    return {
        "projected_budget": projected_budget,
        "remaining_operating_costs": projected_costs,
        "projected_prize_money": projected_prize,
        "upcoming_sponsor_income": upcoming_sponsors,
    }
