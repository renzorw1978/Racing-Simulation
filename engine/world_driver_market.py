from __future__ import annotations
import random

from models.driver import Driver
from models.world_state import WorldState

SERIES_MARKET_PROFILE = {
    "cup": {
        "overall_weight": 2.00,
        "potential_weight": 0.75,
        "youth_weight": 0.12,
    },
    "oreilly": {
        "overall_weight": 1.12,
        "potential_weight": 0.60,
        "youth_weight": 0.26,
    },
    "trucks": {
        "overall_weight": 0.68,
        "potential_weight": 0.45,
        "youth_weight": 0.22,
    },
    "arca": {
        "overall_weight": 0.52,
        "potential_weight": 0.65,
        "youth_weight": 0.40,
    }
}

SERIES_RANK = {
    "cup": 1,
    "oreilly": 2,
    "trucks": 3,
    "arca": 4,
}


def is_series_move_allowed(
    source_series_id: str,
    target_series_id: str,
    driver: Driver | None = None,
) -> bool:
    """Apply normal ladder movement while preserving credible exceptions.

    Same-series and one-level moves are normal. A two-level move requires a
    standout promotion case or a young driver's deliberate career reset.
    Direct moves across the entire ladder (Cup/ARCA) are not credible here.
    """
    source_rank = SERIES_RANK.get(source_series_id)
    target_rank = SERIES_RANK.get(target_series_id)

    if source_rank is None or target_rank is None:
        return source_series_id == target_series_id

    distance = abs(source_rank - target_rank)
    if distance <= 1:
        return True
    if distance >= 3 or driver is None:
        return False

    overall = float(driver.overall())
    position = float(driver.final_standings_pos or 99)

    if target_rank < source_rank:
        # Example shape: a top Trucks prospect jumping directly to Cup.
        target_minimum = {"cup": 74.0, "oreilly": 66.0}.get(target_series_id, 70.0)
        return (
            driver.starts >= 10
            and position <= 5
            and driver.wins >= 2
            and overall >= target_minimum
            and (driver.potential >= 80 or driver.age <= 24)
        )

    # Example shape: a still-valuable young Cup driver choosing Trucks to
    # rebuild rather than simply taking the lowest seat available.
    return (
        driver.starts >= 10
        and position >= 20
        and driver.age <= 30
        and overall >= 70
        and driver.potential >= overall
    )


def series_move_score(source_series_id: str, target_series_id: str, driver: Driver) -> float:
    """Value a earned promotion while making a demotion a fallback option."""
    source_rank = SERIES_RANK.get(source_series_id)
    target_rank = SERIES_RANK.get(target_series_id)
    if source_rank is None or target_rank is None or source_rank == target_rank:
        return 0.0

    distance = abs(source_rank - target_rank)

    if target_rank < source_rank:
        performance = 0.0
        if driver.starts > 0:
            performance += max(0.0, 15.0 - float(driver.final_standings_pos or 40)) * 0.8
            performance += float(driver.wins) * 1.5
        potential_gap = max(0.0, float(driver.potential) - float(driver.overall()))
        prospect_value = potential_gap * 0.35 if driver.age < driver.peak_age_start else 0.0
        jump_risk = 10.0 * max(0, distance - 1)
        return 8.0 + performance + prospect_value - jump_risk

    # A one-level fallback remains possible, but teams first prefer drivers
    # whose recent career level matches the seat.
    return -18.0 * distance

def world_free_agents(world: WorldState) -> list[tuple[str, object, Driver]]:
    agents = []
    for series_id, state in world.series_states.items():
        for driver in state.drivers.values():
            if driver.team_id is None:
                agents.append((series_id, state, driver))
    return agents

def world_open_teams(world: WorldState):
    rows = []
    for series_id, state in world.series_states.items():
        for team in state.teams.values():
            target_size = getattr(team, "seat_count", len(team.drivers))
            if len(team.drivers) < target_size:
                rows.append((series_id, state, team))
    return rows

def youth_value(driver: Driver) -> float:
    return max(0.0, 26.0 - driver.age)

def upside_value(driver: Driver) -> float:
    return (driver.potential * 0.15) * (max(0, driver.peak_age_start - driver.age) * 0.02)

def cup_readiness_score(driver: Driver) -> float:
    score = 0.0

    ovr = float(driver.overall())
    upside = (driver.potential * 0.15) * (max(0, driver.peak_age_start - driver.age) * 0.02)

    score += ovr * 0.85
    score += upside * 0.35

    if driver.starts > 0:
        score += max(0.0, 20.0 - float(driver.avg_finish)) * 0.8
        score += max(0.0, 15.0 - float(driver.final_standings_pos or 40)) * 1.25
        score += float(driver.wins) * 3.0
        score += float(driver.top10) * 0.2

    # young prospects get a real boost
    if driver.age <= 24:
        score += 6.0
    elif driver.age <= 27:
        score += 3.0

    # older low-ceiling drivers should not jump to cup as often
    if driver.age >= 33 and driver.potential <= ovr + 2:
        score -= 8.0

    return score

def recent_perf_value(driver: Driver) -> float:
    if driver.starts <= 0:
        return 0.0
    
    score = 0.0
    score += max(0.0, 35.0 - float(driver.final_standings_pos or 40)) * 1.0
    score += max(0.0, 25.0 - driver.avg_finish) * 0.40
    score += float(driver.wins) * 1.5
    score += float(driver.top10) * 0.20

    return score


def driver_value_for_series(driver: Driver, series_id: str) -> float:
    profile = SERIES_MARKET_PROFILE.get(series_id, SERIES_MARKET_PROFILE["cup"])

    overall = float(driver.overall())
    upside = upside_value(driver)
    youth = youth_value(driver)
    perf = recent_perf_value(driver)

    return (
        overall * profile["overall_weight"]
        + upside * profile["potential_weight"]
        + youth * profile["youth_weight"]
        + perf
    )


def team_offer_score_for_driver(driver: Driver, team, series_id: str) -> float:
    # how attractive the seat is to the driver
    score = (
        float(team.equipment) * 0.70 +
        float(team.reliability) * 0.30
    )

    # young drivers care a little more about getting any real seat
    if driver.age <= 22:
        score += 3.0

    # weaker/lower series slightly less attractive than top series
    series_bonus = {
        "cup": 20.0,
        "oreilly": 12.0,
        "trucks": 5.0,
        "arca": 0.0,
    }
    score += series_bonus.get(series_id, 0.0)

    return score

def market_score_breakdown(
    driver: Driver,
    target_series_id: str,
    team,
    source_series_id: str | None = None,
    rng: random.Random | None = None,
    include_random: bool = False,
) -> dict[str, float]:
    """
    Single source of truth for the world driver market score.

    Analysis scripts should call this instead of recreating the math, so their
    market values match the engine. Set include_random=True only when
    reproducing the actual market sort, because run_world_driver_market adds a
    small tie-breaker noise term.
    """
    driver_series_value = driver_value_for_series(driver, target_series_id)
    team_offer_score_raw = team_offer_score_for_driver(driver, team, target_series_id)
    team_offer_component = team_offer_score_raw * 0.35

    cup_readiness_bonus = 0.0
    age_penalty = 0.0
    prospect_bonus = 0.0
    move_adjustment = series_move_score(
        source_series_id or getattr(driver, "series_id", target_series_id),
        target_series_id,
        driver,
    )

    base_market_score = driver_series_value + team_offer_component + move_adjustment

    if target_series_id == "cup":
        cup_readiness_bonus = cup_readiness_score(driver)
        base_market_score += cup_readiness_bonus

        if driver.age >= 32 and driver.potential <= driver.overall() + 1:
            age_penalty = -10.0
            base_market_score += age_penalty

        if driver.age <= 27 and driver.potential >= 80:
            prospect_bonus = 8.0
            base_market_score += prospect_bonus

    random_component = 0.0
    if include_random:
        if rng is None:
            rng = random.Random()
        random_component = rng.uniform(-2.0, 2.0)

    total_score = base_market_score + random_component

    return {
        "driver_series_value": round(driver_series_value, 4),
        "team_offer_score_raw": round(team_offer_score_raw, 4),
        "team_offer_component": round(team_offer_component, 4),
        "cup_readiness_bonus": round(cup_readiness_bonus, 4),
        "age_penalty": round(age_penalty, 4),
        "prospect_bonus": round(prospect_bonus, 4),
        "series_move_adjustment": round(move_adjustment, 4),
        "base_market_score": round(base_market_score, 4),
        "random_component": round(random_component, 4),
        "total_score": round(total_score, 4),
    }


def move_driver_between_states(old_state, new_state, driver: Driver, new_team) -> None:
    old_state.release_driver(driver.id)
    old_state.drivers.pop(driver.id, None)

    driver.series_id = new_state.series_id
    new_team.series_id = new_state.series_id

    new_state.add_driver(driver)
    new_state.assign_driver_to_team(driver.id, new_team.id)


def choose_contract_years(driver: Driver, target_series_id: str, rng: random.Random) -> int:
    ovr = driver.overall()

    if target_series_id == "cup":
        if ovr >= 85:
            return rng.choice([1, 2, 2, 3, 3, 3])
        elif ovr >= 78:
            return rng.choice([1, 1, 2, 2, 2, 3])
        return 1

    if target_series_id == "oreilly":
        if driver.age <= 25 and driver.potential >= 78:
            return rng.choice([1, 1, 2])
        if ovr >= 70:
            return rng.choice([1, 2, 2, 3, 3, 3])
        elif ovr >= 60:
            return rng.choice([1, 1, 2, 2, 2, 3])
        else:
            return 1

    if target_series_id == "trucks":
        if driver.age <= 25 and driver.potential >= 78:
            return rng.choice([1, 1, 2])
        if ovr >= 65:
            return rng.choice([1, 2, 2, 3, 3, 3])
        elif ovr >= 55:
            return rng.choice([1, 1, 2, 2, 2, 3])
        else:
            return 1

    return 1


def run_world_driver_market(
    world: WorldState,
    seed: int | None = None,
    excluded_team_ids: set[str] | None = None,
) -> list[dict]:
    rng = random.Random(seed)
    signings = []
    excluded_team_ids = set(excluded_team_ids or set())

    open_teams = [
        row for row in world_open_teams(world)
        if row[2].id not in excluded_team_ids
    ]

    # strongest series fill first
    open_teams.sort(key=lambda row: (SERIES_RANK.get(row[0], 99), -row[2].equipment, -row[2].reliability))

    for target_series_id, target_state, team in open_teams:
        seats_open = team.seat_count - len(team.drivers)

        for _ in range(seats_open):
            fas = [
                row for row in world_free_agents(world)
                if is_series_move_allowed(row[0], target_series_id, row[2])
            ]
            if not fas:
                break

            def market_score(row, target_series_id, team, rng):
                driver = row[2]

                return market_score_breakdown(
                    driver,
                    target_series_id,
                    team,
                    source_series_id=row[0],
                    rng=rng,
                    include_random=True,
                )["total_score"]


            ranked = sorted(
                fas,
                key=lambda row: market_score(row, target_series_id, team, rng),
                reverse=True,
            )

            shortlist = ranked[: min(8, len(ranked))]
            old_series_id, old_state, chosen = shortlist[0]

            years = choose_contract_years(chosen, target_series_id, rng)
            chosen.contract_years = years

            move_driver_between_states(old_state, target_state, chosen, team)

            signings.append({
                "driver_id": chosen.id,
                "name": f"{chosen.first_name} {chosen.last_name}",
                "from_series": old_series_id,
                "to_series": target_series_id,
                "team_id": team.id,
                "team_name": team.organization,
                "years": years,
                "age": chosen.age,
                "overall": round(chosen.overall(), 2),
                "potential": chosen.potential,
            })

    return signings
