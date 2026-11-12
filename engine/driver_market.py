#market
"""
Silly season / contracts / transfers:
decide who becomes free agent
team needs (seat quality, budget, goals)
driver preferences (best ride, money, loyalty)
negotiation resolution
roster moves + mid-season replacements if you do them
Output: transactions log + updated contracts/lineups
"""
from __future__ import annotations
import random

from models.driver import Driver
from engine.sponsors import sponsor_driver_bonus

SERIES_DESIRABILITY_PROFILE = {
    "cup": {
        "team_strength_weight": 1.00,
        "driver_ovr_weight": 1.00,
        "promotion_pull": 0.0,
    },
    "oreilly": {
        "team_strength_weight": 0.78,
        "driver_ovr_weight": 0.78,
        "promotion_pull": 5.0,
    },
    "trucks": {
        "team_strength_weight": 0.62,
        "driver_ovr_weight": 0.72,
        "promotion_pull": 7.0,
    },
    "arca": {
        "team_strength_weight": 0.46,
        "driver_ovr_weight": 0.66,
        "promotion_pull": 9.0,
    },
}

def driver_series_value(driver, series_id: str) -> float:
    profile = SERIES_DESIRABILITY_PROFILE.get(
        series_id,
        SERIES_DESIRABILITY_PROFILE["cup"]
    )

    return float(driver.overall()) * profile["driver_ovr_weight"]

def team_series_desirability(team, series_id: str) -> float:
    profile = SERIES_DESIRABILITY_PROFILE.get(
        series_id,
        SERIES_DESIRABILITY_PROFILE["cup"]
    )

    raw = team_strength_score(team)
    return raw * profile["team_strength_weight"]

def driver_market_value(driver: Driver) -> float:
    #basic market value
    #overall + upside

    ovr = driver.overall()
    upside = (driver.potential * 0.15) * (max(0, driver.peak_age_start - driver.age) * 0.02)
    #need to figure out a way to have young guys who are potentially great have a bigger market 
    #advantage vs guys who are just young
    #ovr - potential -> 67 and 80 is the same value as 80 and 93
    #peak age start - driver age, values young drivers way too much
    #age shouldnt matter if they suck
    #too often a driver will get replaced by a driver -10 ovr and -5 potential bc theyre 19

    series_id = getattr(driver, "series_id", None)
    series_mult_map = {
        "cup": 1.00,
        "oreilly": 0.83,
        "trucks": 0.68,
        "arca": 0.52,
    }
    series_mult = series_mult_map.get(series_id, 0.75)

    #previous season value
    perf_bonus = 0.0
    if driver.starts > 0:
        perf_bonus += max(0.0, 40.0 - driver.final_standings_pos) * 1.0
        perf_bonus += max(0.0, 25.0 - driver.avg_finish) * 0.40
        perf_bonus += driver.wins * 1.5
        perf_bonus += driver.top10 * 0.20

    sponsor_bonus = sponsor_driver_bonus(driver)

    raw_value = (ovr * 1.05) + upside + perf_bonus + sponsor_bonus
    value = raw_value * series_mult
    
    if series_id == "cup":
        value += 50.0
    elif series_id == "oreilly":
        value += 25.0
    elif series_id == "trucks":
        value += 5.0
    if series_id == "arca":
        value -= 20.0

    if series_id == "cup" and ovr >= 68:
        value += 8.0 
    
    return round(value, 4)   

def team_strength_score(team) -> float:
    #desirable a team is
    #can include reputation, sponsors, morale, buget, etc

    return(
        team.equipment * 0.65 +
        team.reliability * 0.35
    )

def team_expected_finish(team) -> float:
    #expectation on team quality, lower better

    strength = team_strength_score(team)

    if strength >= 92:
        return 10.0
    elif strength >= 85:
        return 16.0
    elif strength >= 80:
        return 20.0
    elif strength >= 72:
        return 25.0
    else:
        return 34.0
    
def should_team_resign_driver(driver, team, rng: random.Random, debug: bool = False):
    #team re-sign decision
    #most teams keep decent drivers
    #bad underperformance can push driver out

    expected_finish = team_expected_finish(team)
    actual_finish = driver.final_standings_pos if driver.final_standings_pos is not None else 36.0
    ovr = driver.overall()

    #difference in expectation
    underperf = actual_finish - expected_finish #positive is worse

    score = 0.0

    #talent
    score += ovr * 0.65

    #upside for younger drivers
    score += driver.potential * 0.10 * (max(0.0, driver.peak_age_start - driver.age) * 0.50)

    #recent season matters
    score += max(0.0, 25.0 - driver.avg_finish)
    score += driver.wins * 5.5
    score += driver.top10 * 0.35

    #veterans lose security if they underperform
    if driver.age >= 38:
        score -= (driver.age - 37) * 0.5
    
    #strong penalty for underperformance
    if underperf > 0:
        score -= underperf * 3.5
        #if a driver underperforms and theyre winless its an even bigger strike
        if driver.wins == 0:
            score -= (100 - ovr) * 0.80

    #randomness
    rand_bonus = rng.uniform(-3.0, 3.0)
    score += rand_bonus

    #team specific threshold
    #stronger teams are pickier
    team_strength = team_strength_score(team)
    if team_strength >= 92:
        threshold = 55
    elif team_strength >= 85:
        threshold = 50
    elif team_strength >= 80:
        threshold = 45
    elif team_strength >= 72:
        threshold = 38
    else:
        threshold = 30

    decision = score >= threshold

    if not debug:
        return decision

    return {
        "decision": decision,
        "score": round(score, 4),
        "threshold": threshold,
        "expected_finish": expected_finish,
        "actual_finish": actual_finish,
        "underperformance": round(underperf, 4),
        "team_strength": round(team_strength, 4),
    }

def does_driver_want_to_stay(driver, team, rng: random.Random, debug: bool = False):
    #driver-side resign decision
    #good teams desirable but loyalty matters

    series_id = getattr(team, "series_id", "cup")
    profile = SERIES_DESIRABILITY_PROFILE.get(
        series_id,
        SERIES_DESIRABILITY_PROFILE["cup"]
    )
    
    team_value = team_series_desirability(team, series_id)
    driver_value = driver_series_value(driver, series_id)

    #if driver is better than the team the driver would want to leave
    desirability = team_value - driver_value

    #loyalty bonus for current team
    loyalty_bonus = 6.0 if driver.team_id == team.id else 0.0

    # Winning helps retention in Cup. In a development series, the same strong
    # season is evidence that the driver should test the next level instead.
    performance_bonus = 0.0
    if driver.starts > 0:
        performance_bonus += max(0.0, 22.0 - driver.final_standings_pos) * 0.6
        performance_bonus += driver.wins * 1.2

    morale_bonus = getattr(driver, "morale", 0.0) * 0.2
    rand_bonus = rng.uniform(-4.0, 4.0)

    # Whether or not a driver wants to move up the ladder.
    ambition_penalty = 0.0
    potential_gap = max(0.0, float(driver.potential) - float(driver.overall()))
    years_to_peak = max(0, driver.peak_age_start - driver.age)

    if driver.age <= 24:
        ambition_penalty += 5.0
    elif driver.age <= 27:
        ambition_penalty += 3.0

    if years_to_peak > 0:
        ambition_penalty += min(7.0, potential_gap * 0.35)

    if series_id != "cup":
        ambition_penalty += profile["promotion_pull"]
        if driver.starts > 0:
            ambition_penalty += max(0.0, 12.0 - float(driver.final_standings_pos or 40)) * 0.75
            ambition_penalty += float(driver.wins) * 1.5
        performance_bonus *= 0.35

    score = desirability + loyalty_bonus + performance_bonus + morale_bonus + rand_bonus - ambition_penalty
    threshold = 5.0

    #most decent situations are acceptable
    decision = score >= threshold

    if not debug:
        return decision

    return {
        "decision": decision,
        "score": round(score, 4),
        "threshold": threshold,
        "team_strength": round(desirability, 4),
        "loyalty_bonus": loyalty_bonus,
        "performance_bonus": round(performance_bonus, 4),
        "morale_bonus": morale_bonus,
        "ambition_penalty": round(ambition_penalty, 4),
    }

def choose_contract_years(driver, team, rng: random.Random) -> int:
    #contract length logic

    ovr = driver.overall()

    if ovr >= 85:
        return rng.choice([1, 2, 2, 3, 3, 3])
    elif ovr >= 78:
        return rng.choice([1, 1, 2, 2, 2, 3])
    else:
        return rng.choice([1, 1, 1, 1, 2, 2])

def process_contracts_and_resignings(
    state,
    seed: int | None = None,
    manual_team_ids: set[str] | None = None,
) -> dict:
    #handling decrementing contracts
    #resigning decisions for expiring deals
    #moving unsigned expiration into free agency

    rng = random.Random(seed)
    manual_team_ids = set(manual_team_ids or set())

    summary = {
        "re_signings": [],
        "expired_contracts": [],
        "released_drivers": [],
    }

    #step 1: decrement all active contracts
    for driver in state.drivers.values():
        if driver.contract_years > 0:
            driver.contract_years -= 1

    #step 2: process expirations
    for driver in list(state.drivers.values()):
        if driver.team_id is None:
            continue

        if driver.contract_years > 0:
            continue

        team = state.teams[driver.team_id]

        # Player-controlled teams make this decision in the Owner's Office.
        # An expired deal enters free agency instead of being auto-renewed.
        if team.id in manual_team_ids:
            old_team_id = team.id
            old_team_name = team.organization
            state.release_driver(driver.id)
            driver.contract_years = 0
            summary["expired_contracts"].append({
                "driver_id": driver.id,
                "name": f"{driver.first_name} {driver.last_name}",
                "old_team_id": old_team_id,
                "old_team_name": old_team_name,
            })
            continue

        team_wants = should_team_resign_driver(driver, team, rng)
        driver_wants = does_driver_want_to_stay(driver, team, rng)

        if team_wants and driver_wants:
            years = choose_contract_years(driver, team, rng)
            driver.contract_years = years

            summary["re_signings"].append({
                "driver_id": driver.id,
                "name": f"{driver.first_name} {driver.last_name}",
                "team_id": team.id,
                "team_name": team.organization,
                "years": years,
            })
        else:
            old_team_id = team.id
            old_team_name = team.organization

            state.release_driver(driver.id)
            driver.contract_years = 0

            summary["expired_contracts"].append({
                "driver_id": driver.id,
                "name": f"{driver.first_name} {driver.last_name}",
                "old_team_id": old_team_id,
                "old_team_name": old_team_name,
            })
            
    return summary
