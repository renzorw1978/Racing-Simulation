#renewals
#sponsor deals
#driver sponsor attraction
#team budgets

from __future__ import annotations
import random

from models.sponsor import Sponsor
from models.sponsor_deal import SponsorDeal
from engine.finances import race_operating_cost, series_budget_multiplier, sponsor_income_for_season

def sponsor_fit_score(sponsor: Sponsor, team, driver) -> float:
    #attractive driver team combo
    score = 0.0

    score += team.equipment * sponsor.performance_bias * 0.45
    score += team.reliability * sponsor.performance_bias * 0.15

    score += getattr(driver, "marketability", 50) * sponsor.market_bias * 0.25
    score += getattr(driver, "fan_popularity", 50) * 0.15
    score += getattr(driver, "brand_fit", 50) * 0.10

    if team.id in sponsor.team_affinity:
        score += 60.0

    if driver.id in sponsor.driver_affinity:
        score += 140.0

    score += sponsor.priority * 8.0

    return score

#picks rounds for a sponsor to run
def pick_balanced_rounds(open_rounds: list[int], count: int, rng: random.Random) -> list[int]:
    open_rounds = sorted(open_rounds)

    if count <= 0:
        return []
    if count >= len(open_rounds):
        return open_rounds[:]
    
    # Pick one random race from each slice of the remaining schedule. This keeps
    # appearances spread out while avoiding the same contiguous blocks each year.
    picks = []
    total = len(open_rounds)
    for i in range(count):
        left = i * total // count
        right = (i + 1) * total // count
        picks.append(rng.choice(open_rounds[left:right]))

    return sorted(picks)

def pick_sponsor_rounds(
    sponsor: Sponsor,
    open_rounds: list[int],
    count: int,
    rng: random.Random,
) -> list[int]:
    preference = sponsor.spread_preference.lower()
    if preference == "random":
        return sorted(rng.sample(open_rounds, min(count, len(open_rounds))))
    if preference == "clustered" and count < len(open_rounds):
        start = rng.randrange(0, len(open_rounds) - count + 1)
        return open_rounds[start:start + count]
    return pick_balanced_rounds(open_rounds, count, rng)

#assign sponsor_id to a chunk of rounds for driver
def assign_sponsor_to_rounds(driver, sponsor_id: str, rounds: list[int]) -> int:
    assigned = 0

    for rnd in rounds:
        if rnd not in driver.race_sponsors:
            driver.race_sponsors[rnd] = sponsor_id
            assigned += 1

    return assigned


def should_renew_sponsor(sponsor: Sponsor, team, driver, loyalty_modifier: float, rng: random.Random) -> bool:
    #renew sponsor

    score = sponsor_fit_score(sponsor, team, driver)
    score += sponsor.loyalty * 25.0
    score += loyalty_modifier * 10.0
    score += rng.uniform(-8.0, 8.0)

    return score >= 80.0

def sponsor_driver_bonus(driver) -> float:
    #how much sponsor appeal a driver adds in the market

    return (
        getattr(driver, "marketability", 50) * 0.25 +
        getattr(driver, "fan_popularity", 50) * 0.20 +
        getattr(driver, "brand_fit", 50) * 0.15
    )

def choose_race_count(sponsor: Sponsor, open_rounds: list[int], rng: random.Random) -> int:
    if not open_rounds:
        return 0
    
    low = max(1, sponsor.min_races)
    high = min(sponsor.max_races, len(open_rounds))
    if high < low:
        return 0
    
    choices = list(range(low, high + 1))
    weights = []

    for n in choices:
        dist = abs(n - sponsor.target_races)
        weights.append(max(1, 12 - dist * 2))

    return rng.choices(choices, weights=weights, k=1)[0]

def update_team_budget(team, season_year: int) -> int:
    sponsor_money = sponsor_income_for_season(team, season_year)
    team.current_budget += sponsor_money
    return sponsor_money

def _budget_development_proposal(
    team, rng: random.Random | None = None, *, operating_reserve: int = 0,
) -> dict[str, float]:
    """Propose one team's development; the offseason balances the whole field.

    Funding and seasonal results affect both relative competitiveness and a
    smaller field-wide trend, with long-term drift controlled at field level.
    """
    if rng is None:
        rng = random.Random()
    scale = series_budget_multiplier(getattr(team, "series_id", "cup"))
    # Sponsorship is prepaid: money committed to racing is not development
    # funding. Larger organizations must support every car with their cash.
    cars = max(1, team.seat_count, len(team.drivers))
    available_per_car = (team.current_budget - operating_reserve) / cars
    equipment_change = 0
    reliability_change = 0

    if available_per_car >= 60_000_000 * scale:
        equipment_change = 2
        reliability_change = 1
    elif available_per_car >= 35_000_000 * scale:
        equipment_change = 1
    elif available_per_car < 0:
        equipment_change = -2
        reliability_change = -2
    elif available_per_car < 10_000_000 * scale:
        equipment_change = -1
        reliability_change = -1

    season_result = rng.gauss(0, 1.2)
    return {
        "equipment": equipment_change + season_result + rng.gauss(0, 1.2),
        "reliability": reliability_change + season_result + rng.gauss(0, 1.2),
    }


def apply_budget_effects(
    team, rng: random.Random | None = None, *, operating_reserve: int = 0,
) -> dict[str, int]:
    """Apply a standalone proposal; full offseasons use field balancing below."""
    proposal = _budget_development_proposal(team, rng, operating_reserve=operating_reserve)
    old_equipment = team.equipment
    old_reliability = team.reliability
    equipment_change = round(proposal["equipment"])
    reliability_change = round(proposal["reliability"])
    equipment_change = max(-4, min(4, equipment_change))
    reliability_change = max(-4, min(4, reliability_change))
    team.equipment = max(40, min(99, team.equipment + equipment_change))
    team.reliability = max(40, min(99, team.reliability + reliability_change))
    return {
        "equipment_change": team.equipment - old_equipment,
        "reliability_change": team.reliability - old_reliability,
    }


def apply_field_budget_effects(
    teams, rng: random.Random, operating_reserves: dict[str, int],
    reference_means: dict[str, float] | None = None,
) -> dict:
    """Allow modest field-wide drift while damping long-term rating inflation.

    Center proposed changes, respecting both the rating bounds and the annual
    four-point limit. Integer corrections minimize deviation from the centered
    proposals; seeded tie-breaking avoids favoring teams by roster order.
    """
    teams = sorted(teams, key=lambda team: team.id)
    if not teams:
        return {}
    if reference_means is None:
        reference_means = {}
    before = {team.id: (team.equipment, team.reliability) for team in teams}
    proposals = {
        team.id: _budget_development_proposal(team, rng, operating_reserve=operating_reserves.get(team.id, 0))
        for team in teams
    }
    for index, area in enumerate(("equipment", "reliability")):
        old = [before[team.id][index] for team in teams]
        # Center before clipping: equal funding must not penalize a team merely
        # because its rating has less headroom below 99.
        changes = [proposals[team.id][area] for team in teams]
        average = sum(changes) / len(changes)
        current_mean = sum(old) / len(old)
        reference = reference_means.setdefault(area, current_mean)
        # Common funding trends pass through at 20% strength. A gentle pull
        # toward the saved reference prevents that small drift accumulating
        # forever; shared seasonal variation still allows good and bad eras.
        mean_change = 0.20 * average - 0.20 * (current_mean - reference) + rng.gauss(0, 0.35)
        targets = [change - average + mean_change for change in changes]
        lower = [max(-4, 40 - rating) for rating in old]
        upper = [min(4, 99 - rating) for rating in old]
        changes = [max(lo, min(hi, round(target))) for target, lo, hi in zip(targets, lower, upper)]
        ties = [rng.random() for _ in teams]
        target_total = max(sum(lower), min(sum(upper), round(len(teams) * mean_change)))
        residual = sum(changes) - target_total
        while residual:
            step = -1 if residual > 0 else 1
            candidates = [i for i in range(len(teams)) if lower[i] <= changes[i] + step <= upper[i]]
            chosen = min(candidates, key=lambda i: (
                (changes[i] + step - targets[i]) ** 2 - (changes[i] - targets[i]) ** 2,
                ties[i],
            ))
            changes[chosen] += step
            residual += step
        for team, rating, change in zip(teams, old, changes):
            setattr(team, area, rating + change)
    return {
        team.id: {
            "equipment_change": team.equipment - before[team.id][0],
            "reliability_change": team.reliability - before[team.id][1],
        }
        for team in teams
    }

def clear_driver_sponsor_schedule(driver) -> None:
    driver.race_sponsors = {}

def choose_deal_length_years(sponsor: Sponsor, rng: random.Random) -> int:
    if sponsor.loyalty >= 0.85:
        return rng.choice([2, 3, 3])
    elif sponsor.loyalty >= 0.65:
        return rng.choice([1, 2, 2])
    else:
        return 1
    
def assign_sponsors_for_driver(
    state,
    team,
    driver,
    sponsors: list[Sponsor],
    year: int,
    rng: random.Random,
    sponsor_usage: dict[str, int] | None = None,
) -> list[dict]:
    #fill sponsor inventory for one team up to 36 races
    #primary sponsors can cover large chunks
    #major/associate fill gaps
    #deals are stored on the team
    #race by race schedule is stored in the driver

    signings = []

    open_rounds = rebuild_driver_schedule_from_deals(state, team, driver)
    if sponsor_usage is None:
        sponsor_usage = {}
        for existing_team in state.teams.values():
            for deal in existing_team.sponsor_deals:
                sponsor_usage[deal.sponsor_id] = sponsor_usage.get(deal.sponsor_id, 0) + 1

    existing_sponsor_ids = {
        deal.sponsor_id
        for deal in team.sponsor_deals
        if deal.driver_id == driver.id
    }

    affinity_first = []
    team_affinity = []
    general = []

    for sponsor in sponsors:
        if driver.id in sponsor.driver_affinity:
            affinity_first.append(sponsor)
        elif team.id in sponsor.team_affinity:
            team_affinity.append(sponsor)
        else:
            general.append(sponsor)

    def ranked(group: list[Sponsor]) -> list[Sponsor]:
        # Prefer brands used by fewer cars, then choose the best fit. Without
        # this inventory pressure, the same highest-scoring sponsor signs with
        # virtually every driver in a series.
        return sorted(
            group,
            key=lambda s: (sponsor_usage.get(s.id, 0), -sponsor_fit_score(s, team, driver)),
        )

    sponsor_groups = [ranked(affinity_first), ranked(team_affinity), ranked(general)]

    for group in sponsor_groups:
        for sponsor in group:
            if not open_rounds:
                break

            if sponsor.id in existing_sponsor_ids:
                continue

            if (
                sponsor.exclusive_affinity
                and driver.id not in sponsor.driver_affinity
                and team.id not in sponsor.team_affinity
            ):
                continue

            desired = choose_race_count(sponsor, open_rounds, rng)

            if desired <= 0:
                continue

            rounds = pick_sponsor_rounds(sponsor, open_rounds, desired, rng)
            assigned = assign_sponsor_to_rounds(driver, sponsor.id, rounds)

            if assigned <= 0:
                continue

            years = choose_deal_length_years(sponsor, rng)

            deal = SponsorDeal(
                sponsor_id=sponsor.id,
                team_id=team.id,
                driver_id=driver.id,
                races=assigned,
                rounds=rounds,
                money_per_race=sponsor.budget_per_race,
                start_year=year,
                end_year=year+years-1,
                loyalty_modifier=0.0,
            )

            team.sponsor_deals.append(deal)
            existing_sponsor_ids.add(sponsor.id)
            sponsor_usage[sponsor.id] = sponsor_usage.get(sponsor.id, 0) + 1

            for rnd in rounds:
                if rnd in open_rounds:
                    open_rounds.remove(rnd)

            signings.append({
                "team_id": team.id,
                "team_name": team.name,
                "driver_id": driver.id,
                "driver_name": f"{driver.first_name} {driver.last_name}",
                "sponsor_id": sponsor.id,
                "sponsor_name": sponsor.name,
                "tier": sponsor.tier,
                "races": assigned,
                "money_per_race": sponsor.budget_per_race,
                "years": years,
            })

    return signings

def process_sponsor_renewals(state, sponsor_pool: list[Sponsor], seed: int | None = None) -> dict:
    #sponsors whose deal ends decide whether to renew
    #others are active

    rng = random.Random(seed)

    sponsor_by_id = {s.id: s for s in sponsor_pool}

    renewed = []
    expired = []

    for team in state.teams.values():
        retained_deals = []

        for deal in team.sponsor_deals:
            sponsor = sponsor_by_id.get(deal.sponsor_id)
            driver = None
            if deal.driver_id and deal.driver_id in state.drivers:
                driver = state.drivers[deal.driver_id]

            # Driver-market moves happen before sponsor processing. A deal left
            # on the old team must return to the market instead of becoming a
            # ghost deal attached to a driver on another team.
            if sponsor is None or driver is None or driver.team_id != team.id:
                expired.append({
                    "team_id": team.id,
                    "team_name": team.name,
                    "sponsor_id": deal.sponsor_id,
                    "sponsor_name": deal.sponsor_id,
                    "driver_id": deal.driver_id,
                    "driver_name": None,
                    "races": deal.races,
                    "money_per_race": deal.money_per_race,
                })
                continue

            if deal.end_year > state.year:
                retained_deals.append(deal)
                continue

            if should_renew_sponsor(sponsor, team, driver, deal.loyalty_modifier, rng):
                years = choose_deal_length_years(sponsor, rng)

                renewed_deal = SponsorDeal(
                    sponsor_id=deal.sponsor_id,
                    team_id=team.id,
                    driver_id=driver.id,
                    races=deal.races,
                    rounds=list(deal.rounds),
                    money_per_race=deal.money_per_race,
                    start_year=state.year + 1,
                    end_year=state.year + years,
                    loyalty_modifier=min(1.0, deal.loyalty_modifier + 0.1),
                )
                retained_deals.append(renewed_deal)

                renewed.append({
                    "team_id": team.id,
                    "team_name": team.name,
                    "driver_id": driver.id,
                    "driver_name": f"{driver.first_name} {driver.last_name}",
                    "sponsor_id": sponsor.id,
                    "sponsor_name": sponsor.name,
                    "races": deal.races,
                    "money_per_race": deal.money_per_race,
                    "years": years,
                })
            else:
                expired.append({
                    "team_id": team.id,
                    "team_name": team.name,
                    "driver_id": driver.id,
                    "driver_name": f"{driver.first_name} {driver.last_name}",
                    "sponsor_id": sponsor.id,
                    "sponsor_name": sponsor.name,
                    "races": deal.races,
                    "money_per_race": deal.money_per_race,
                })

        team.sponsor_deals = retained_deals   

    return {
        "renewed": renewed,
        "expired": expired,
    }

def open_sponsor_rounds(state, driver) -> list[int]:
    """Only race weeks have sponsorship inventory; keep calendar round IDs."""
    return [
        rnd for rnd, track in enumerate(state.schedule, start=1)
        if track is not None and rnd not in driver.race_sponsors
    ]


def rebuild_driver_schedule_from_deals(state, team, driver) -> list[int]:
    clear_driver_sponsor_schedule(driver)

    taken = set()
    for deal in team.sponsor_deals:
        if deal.driver_id != driver.id:
            continue

        valid_rounds = []
        for rnd in getattr(deal, "rounds", []):
            if (rnd < 1 or rnd > len(state.schedule) or rnd in taken
                    or state.schedule[rnd - 1] is None):
                continue
            driver.race_sponsors[rnd] = deal.sponsor_id
            taken.add(rnd)
            valid_rounds.append(rnd)

        deal.rounds = valid_rounds
        deal.races = len(valid_rounds)

    return open_sponsor_rounds(state, driver)


def run_sponsor_offseason(
    state,
    seed: int | None = None,
    excluded_autofill_team_ids: set[str] | None = None,
) -> dict:
    """
    flow
    1. renew or expire existing deals
    2. fill uncovered races w sponsors
    3. update budgets
    4. apply budget effects
    """
    sponsor_pool = list(state.sponsors.values())
    rng = random.Random(seed)
    excluded_autofill_team_ids = set(excluded_autofill_team_ids or set())

    renewals = process_sponsor_renewals(state, sponsor_pool, seed=seed)
    new_signings = []
    sponsor_usage = {}
    for team in state.teams.values():
        for deal in team.sponsor_deals:
            sponsor_usage[deal.sponsor_id] = sponsor_usage.get(deal.sponsor_id, 0) + 1

    for team in state.teams.values():
        if team.id in excluded_autofill_team_ids:
            for driver in team.drivers:
                rebuild_driver_schedule_from_deals(state, team, driver)
            continue
        for driver in team.drivers:
            #start from whatever survived renuals
            open_rounds = rebuild_driver_schedule_from_deals(state, team, driver)

            if not open_rounds:
                continue

            driver_signings = assign_sponsors_for_driver(
                state=state,
                team=team,
                driver=driver,
                sponsors=sponsor_pool,
                year=state.year + 1,
                rng=rng,
                sponsor_usage=sponsor_usage,
            )
            new_signings.extend(driver_signings)

    budget_rows = []
    operating_reserves = {}
    sponsor_incomes = {}
    for team in state.teams.values():
        sponsor_incomes[team.id] = update_team_budget(team, state.year + 1)
        race_count = sum(track is not None for track in state.schedule)
        cars = max(1, team.seat_count, len(team.drivers))
        operating_reserves[team.id] = race_count * cars * race_operating_cost(team)
    changes = apply_field_budget_effects(
        state.teams.values(), rng, operating_reserves, state.team_development_reference,
    )
    for team in state.teams.values():
        cars = max(1, team.seat_count, len(team.drivers))
        operating_reserve = operating_reserves[team.id]

        budget_rows.append({
            "team_id": team.id,
            "team_name": team.name,
            "base_budget": team.base_budget,
            "current_budget": team.current_budget,
            "sponsor_income": sponsor_incomes[team.id],
            "operating_costs": team.season_operating_costs,
            "operating_reserve": operating_reserve,
            "development_cash_per_car": int((team.current_budget - operating_reserve) / cars),
            "equipment": team.equipment,
            "reliability": team.reliability,
            **changes[team.id],
            "sponsor_races": sum(deal.races for deal in team.sponsor_deals),
        })

    return {
        "renewed": renewals["renewed"],
        "expired": renewals["expired"],
        "new_signings": new_signings,
        "budgets": budget_rows,
    }

def repair_sponsor_coverage(
    state,
    seed: int | None = None,
    excluded_team_ids: set[str] | None = None,
) -> list[dict]:
    """Fill missing race sponsorship in an existing save without replacing deals."""
    if not state.sponsors or not state.schedule:
        return []

    rng = random.Random(seed)
    excluded_team_ids = set(excluded_team_ids or set())
    sponsor_pool = list(state.sponsors.values())
    sponsor_usage: dict[str, int] = {}
    money_before_by_team = {}
    for team in state.teams.values():
        money_before_by_team[team.id] = sponsor_income_for_season(team, state.year)
        for deal in team.sponsor_deals:
            sponsor_usage[deal.sponsor_id] = sponsor_usage.get(deal.sponsor_id, 0) + 1

    signings = []
    for team in state.teams.values():
        if team.id in excluded_team_ids:
            continue
        for driver in team.drivers:
            signings.extend(
                assign_sponsors_for_driver(
                    state=state,
                    team=team,
                    driver=driver,
                    sponsors=sponsor_pool,
                    year=state.year,
                    rng=rng,
                    sponsor_usage=sponsor_usage,
                )
            )

    # New-game initialization already funds its own deals. This helper is only
    # for incomplete loaded saves, so credit only the net new sponsorship.
    for team in state.teams.values():
        money_after = sponsor_income_for_season(team, state.year)
        added_money = max(0.0, money_after - money_before_by_team[team.id])
        team.current_budget += int(round(added_money))

    return signings

def initialize_sponsors_for_new_league(state, seed: int | None = None) -> dict:
    #initial sponor schedules and budgets for new league
    #year 1 before offseason
    rng = random.Random(seed)

    #clear existing deals/schedules
    for team in state.teams.values():
        team.sponsor_deals = []

    for driver in state.drivers.values():
        driver.race_sponsors = {}

    signings = []
    sponsor_pool = list(state.sponsors.values())
    sponsor_usage: dict[str, int] = {}

    for team in state.teams.values():
        for driver in team.drivers:
            signings.extend(
                assign_sponsors_for_driver(
                    state=state,
                    team=team,
                    driver=driver,
                    sponsors=sponsor_pool,
                    year=state.year,
                    rng=rng,
                    sponsor_usage=sponsor_usage,
                )
            )
        
    budgets = []
    for team in state.teams.values():
        sponsor_income = update_team_budget(team, state.year)
        budgets.append({
            "team_id": team.id,
            "team_name": team.name,
            "base_budget": team.base_budget,
            "current_budget": team.current_budget,
            "sponsor_income": sponsor_income,
            "sponsor_races": sum(deal.races for deal in team.sponsor_deals),
        })

    return {
        "initial_signings": signings,
        "budgets": budgets,
    }
