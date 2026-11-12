#save_load
"""
Serialize/deserialize SeasonState:
JSON early (simple)
SQLite later (best for long history)
Provide:
save_game(state, slot_name)
load_game(slot_name)
migration/versioning if your schema changes
"""

import json
import os

from models.world_state import WorldState
from models.season_state import SeasonState
from models.driver import Driver
from models.team import Team
from models.track import Track
from models.sponsor import Sponsor
from models.charter import Charter
from models.car_entry import CarEntry
from models.sponsor_deal import SponsorDeal

SAVE_DIR = "saves"

#puts driver data to the big dictionary
def _driver_to_dict(d: Driver) -> dict[str, any]:
    return{
        "id": d.id,
        "first_name": d.first_name,
        "last_name": d.last_name,
        "ratings": d.ratings,
        "consistency": d.consistency,
        "aggression": d.aggression,
        "clutch": d.clutch,
        "points": d.points,
        "wins": d.wins,
        "starts": d.starts,
        "top5": d.top5,
        "top10": d.top10,
        "finish_pos_sum": d.finish_pos_sum,
        "finish_history": d.finish_history,
        "dnf_count": d.dnf_count,
        "form": d.form,
        "morale": d.morale,
        "clutch": d.clutch,
        "age": d.age,
        "potential": d.potential,
        "dev_rate": d.dev_rate,
        "peak_age_start": d.peak_age_start,
        "peak_age_end": d.peak_age_end,
        "contract_years": d.contract_years,
        "marketability": d.marketability,
        "fan_popularity": d.fan_popularity,
        "brand_fit": d.brand_fit,
        "race_sponsors": d.race_sponsors,
        "team_id": d.team_id,
        "entry_id": d.entry_id,
        "series_id": d.series_id,
        "career_level": d.career_level,
        "is_prospect": d.is_prospect,
        "owner_team_id": d.owner_team_id,
        "development_progress": dict(d.development_progress),
        "clutch_potential": d.clutch_potential,
    }

#takes driver data from the big dictionary
def _driver_from_dict(x: dict[str, any]) -> Driver:
    d = Driver(
        id=x["id"],
        first_name=x["first_name"],
        last_name=x["last_name"],
        ratings=dict(x["ratings"]),
        consistency=int(x["consistency"]),
        aggression=int(x["aggression"]),
        clutch=int(x["clutch"]),
        age=int(x["age"]),
        potential=int(x["potential"]),
        dev_rate=int(x["dev_rate"]),
        peak_age_start=int(x["peak_age_start"]),
        peak_age_end=int(x["peak_age_end"]),
        contract_years=int(x.get("contract_years", 0)),
        team_id=x.get("team_id"),
        entry_id=x.get("entry_id"),
        marketability = int(x.get("marketability", 0)),
        fan_popularity = int(x.get("fan_popularity", 0)),
        brand_fit = int(x.get("brand_fit", 0)),
        series_id=x.get("series_id")
    )
    #restore stats
    d.points = int(x.get("points", 0))
    d.wins = int(x.get("wins", 0))
    d.starts = int(x.get("starts", 0))
    d.top5 = int(x.get("top5", 0))
    d.top10 = int(x.get("top10", 0))
    d.finish_pos_sum = int(x.get("finish_pos_sum", 0))
    d.finish_history = list(x.get("finish_history", []))
    d.dnf_count = int(x.get("dnf_count", 0))
    d.form = float(x.get("form", 0.0))
    d.morale = float(x.get("morale", 0.0))
    d.race_sponsors = {int(k): v for k, v in x.get("race_sponsors", {}).items()}
    d.career_level = int(x.get("career_level", 4))
    d.is_prospect = bool(x.get("is_prospect", False))
    d.owner_team_id = x.get("owner_team_id")
    d.development_progress = {
        key: float(value) for key, value in x.get("development_progress", {}).items()
    }
    d.clutch_potential = (
        int(x["clutch_potential"]) if x.get("clutch_potential") is not None else None
    )
    return d

#puts team data to the big dictionary
def _team_to_dict(t: Team) -> dict[str, any]:
    return {
        "id": t.id,
        "name": t.name,
        "organization": t.organization,
        "car_number": t.car_number,
        "series_id": t.series_id,
        "equipment": t.equipment,
        "reliability": t.reliability,
        "pit_crew": t.pit_crew,
        "seat_count": t.seat_count,
        "base_budget": t.base_budget,
        "current_budget": t.current_budget,
        "season_operating_costs": t.season_operating_costs,
        "sponsor_deals": [
            {
                "sponsor_id": deal.sponsor_id,
                "team_id": deal.team_id,
                "driver_id": deal.driver_id,
                "races": deal.races,
                "rounds": deal.rounds,
                "money_per_race": deal.money_per_race,
                "start_year": deal.start_year,
                "end_year": deal.end_year,
                "loyalty_modifier": deal.loyalty_modifier,
            }
            for deal in t.sponsor_deals
        ],
        #save only driver ids to avoid duplication
        "drivers": [d.id for d in t.drivers],
    }

#takes team from the big dictionary
def _team_from_dict(x: dict[str, any]) -> Team:
    t = Team(
        id=x["id"],
        name=x["name"],
        organization=x["organization"],
        car_number=x.get("car_number", ""),
        series_id=x.get("series_id", "cup"),
        equipment=int(x.get("equipment", 50)),
        reliability=int(x.get("reliability", 50)),
        pit_crew=int(x.get("pit_crew", 50)),
        seat_count=int(x.get("seat_count", 1)),
        base_budget=int(x.get("base_budget", 15_000_000)),
        current_budget=int(x.get("current_budget", 15_000_000)),
        season_operating_costs=int(x.get("season_operating_costs", 0)),
    )
    t.sponsor_deals = [
        SponsorDeal(
            sponsor_id=deal["sponsor_id"],
            team_id=deal["team_id"],
            driver_id=deal.get("driver_id"),
            races=int(deal["races"]),
            rounds=list(deal.get("rounds", [])),
            money_per_race=float(deal["money_per_race"]),
            start_year=int(deal["start_year"]),
            end_year=int(deal["end_year"]),
            loyalty_modifier=float(deal.get("loyalty_modifier", 0.0)),
        )
        for deal in x.get("sponsor_deals", [])
    ]
    return t

#puts track data to the big dictionary
def _track_to_dict(tr: Track) -> dict[str, any]:
    return {
        "id": tr.id,
        "name": tr.name,
        "track_type": tr.track_type,
        "chaos": tr.chaos,
        "reliability_mult": tr.reliability_mult,
        "stage_count": tr.stage_count,
    }

#takes track data from the big dictionary
def _track_from_dict(x: dict[str, any]) -> Track:
    return Track(
        id=x["id"],
        name=x["name"],
        track_type=x["track_type"],
        chaos=float(x.get("chaos", 0.35)),
        reliability_mult=float(x.get("reliability_mult", 1.0)),
        stage_count=int(x.get("stage_count", 3))
    )

#puts charter data to the big dictionary
def _charter_to_dict(c: Charter) -> dict[str, any]:
    return {
        "id": c.id,
        "owner_team_id": c.owner_team_id,
        "charter_number": c.charter_number,
        "value": c.value,
        "leased_to_team_id": c.leased_to_team_id,
        "lease_start_year": c.lease_start_year,
        "lease_end_year": c.lease_end_year,
        "history": c.history,
    }

#takes charter data from the big dictionary
def _charter_from_dict(x: dict[str, any]) -> Charter:
    c = Charter(
        id=x["id"],
        owner_team_id=x.get("owner_team_id"),
        charter_number=int(x.get("charter_number", 0)),
        value=float(x.get("value", 20_000_000)),
        leased_to_team_id=x.get("leased_to_team_id"),
        lease_start_year=x.get("lease_start_year"),
        lease_end_year=x.get("lease_end_year"),
    )
    c.history = list(x.get("history", []))
    return c

def _entry_to_dict(entry: CarEntry) -> dict[str, any]:
    return {
        "id": entry.id,
        "series_id": entry.series_id,
        "team_id": entry.team_id,
        "car_number": entry.car_number,
        "driver_id": entry.driver_id,
        "charter_id": entry.charter_id,
        "active": entry.active,
    }

def _entry_from_dict(x: dict[str, any]) -> CarEntry:
    return CarEntry(
        id=x["id"],
        series_id=x.get("series_id", "cup"),
        team_id=x["team_id"],
        car_number=str(x.get("car_number", "")),
        driver_id=x.get("driver_id"),
        charter_id=x.get("charter_id"),
        active=bool(x.get("active", True)),
    )

#puts sponsor data to the big dictionary
def _sponsor_to_dict(s: Sponsor) -> dict[str, any]:
    return {
        "id": s.id,
        "name": s.name,
        "tier": s.tier,
        "budget_per_race": s.budget_per_race,
        "min_races": s.min_races,
        "target_races": s.target_races,
        "max_races": s.max_races,
        "loyalty": s.loyalty,
        "performance_bias": s.performance_bias,
        "market_bias": s.market_bias,
        "team_affinity": s.team_affinity,
        "driver_affinity": s.driver_affinity,
        "priority": s.priority,
        "exclusive_affinity": s.exclusive_affinity,
        "spread_preference": s.spread_preference,
    }

#takes sponsors from the big dictionary
def _sponsor_from_dict(x: dict[str, any]) -> Sponsor:
    return Sponsor(
        id=x["id"],
        name=x["name"],
        tier=x["tier"],
        budget_per_race=float(x["budget_per_race"]),
        max_races=int(x["max_races"]),
        target_races=int(x["target_races"]),
        min_races=int(x["min_races"]),
        loyalty=float(x["loyalty"]),
        performance_bias=float(x["performance_bias"]),
        market_bias=float(x["market_bias"]),
        team_affinity=list(x.get("team_affinity", [])),
        driver_affinity=list(x.get("driver_affinity", [])),
        priority=int(x.get("priority", 0)),
        exclusive_affinity=(
            x.get("exclusive_affinity", False)
            if isinstance(x.get("exclusive_affinity", False), bool)
            else str(x.get("exclusive_affinity", "")).strip().lower()
            in {"1", "true", "yes", "y"}
        ),
        spread_preference=str(x.get("spread_preference", "balanced")),
    )

#state to big dictionary
def _state_to_dict(state: SeasonState) -> dict[str, any]:
    return {
        "year": state.year,
        "series_id": state.series_id,
        "series_name": state.series_name,
        "series_rank": state.series_rank,
        "race_index": state.race_index,
        "drivers": [_driver_to_dict(d) for d in state.drivers.values()],
        "teams": [_team_to_dict(t) for t in state.teams.values()],
        "schedule": [
            _track_to_dict(tr) if tr is not None else None
            for tr in state.schedule
        ],
        "charters": [_charter_to_dict(c) for c in state.charters.values()],
        "entries": [_entry_to_dict(entry) for entry in state.entries.values()],
        "last_race_results": list(state.last_race_results),
        "phase": state.phase,
        "race_history": state.race_history,
        "last_offseason_summary": state.last_offseason_summary,
        "past_seasons": state.past_seasons,
        "sponsors": [_sponsor_to_dict(s) for s in state.sponsors.values()],
        "prize_money_awarded_year": state.prize_money_awarded_year,
        "team_development_reference": dict(state.team_development_reference),
        "economy_enabled": state.economy_enabled,
        "stage_racing": state.stage_racing,
        "finish_points": state.finish_points,
        "stage_points": state.stage_points,
        "race_profile": state.race_profile,
        "championship_format": getattr(state, "championship_format", "full_season"),
        "chase_active": getattr(state, "chase_active", False),
        "chase_driver_ids": list(getattr(state, "chase_driver_ids", [])),
        "chase_pre_reset_points": dict(getattr(state, "chase_pre_reset_points", {})),
        "playoff_data": getattr(state, "playoff_data", {}),
    }

#state from big dictionary
def _state_from_dict(x: dict[str, any]) -> SeasonState:
    state = SeasonState(
        year=int(x["year"]),
        series_id=x.get("series_id", "cup"),
        series_name=x.get("series_name", "Cup Series"),
        series_rank=int(x.get("series_rank", 1)),
    )
    state.race_index = int(x.get("race_index", 0))
    state.last_race_results = list(x.get("last_race_results", []))
    state.phase = x.get("phase", "season")
    state.last_offseason_summary = x.get("last_offseason_summary")
    state.past_seasons = list(x.get("past_seasons", []))
    state.prize_money_awarded_year = x.get("prize_money_awarded_year")
    state.team_development_reference = {
        area: float(value) for area, value in x.get("team_development_reference", {}).items()
        if area in {"equipment", "reliability"}
    }
    state.economy_enabled = x.get("economy_enabled", True)
    state.stage_racing = x.get("stage_racing", True)
    state.finish_points = x.get("finish_points")
    state.stage_points = x.get("stage_points")
    state.race_profile = x.get("race_profile")
    state.championship_format = "full_season" if state.series_id == "arca" else x.get("championship_format", "full_season")
    state.chase_active = bool(x.get("chase_active", False))
    state.playoff_data = x.get("playoff_data", {})
    state.chase_driver_ids = list(x.get("chase_driver_ids", []))
    state.chase_pre_reset_points = {
        str(did): int(points) for did, points in x.get("chase_pre_reset_points", {}).items()
    }

    drivers = [_driver_from_dict(d) for d in x.get("drivers", [])]
    for d in drivers:
        state.add_driver(d)

    schedule = [
        _track_from_dict(tr) if tr is not None else None
        for tr in x.get("schedule", [])
    ]
    state.set_schedule(schedule)
    state.race_index = int(x.get("race_index", 0))

    for s in x.get("sponsors", []):
        state.add_sponsor(_sponsor_from_dict(s))

    teams_by_id = {}
    for tdict in x.get("teams", []):
        team = _team_from_dict(tdict)
        teams_by_id[team.id] = team
        state.add_team(team)

    for tdict in x.get("teams", []):
        team = teams_by_id[tdict["id"]]
        for did in tdict.get("drivers", []):
            if did in state.drivers:
                team.add_driver(state.drivers[did])

    entry_rows = x.get("entries", [])
    if entry_rows:
        for entry_dict in entry_rows:
            state.add_entry(_entry_from_dict(entry_dict))
    else:
        # Version 5 and older stored only one legacy number on each team. Keep
        # those saves playable and give every additional seat a visible TBD.
        for team in state.teams.values():
            for index, driver in enumerate(team.drivers, start=1):
                number = str(team.car_number) if index == 1 else f"TBD-{index}"
                entry = CarEntry(
                    id=f"{team.id}_entry_{index}",
                    series_id=state.series_id,
                    team_id=team.id,
                    car_number=number,
                    driver_id=driver.id,
                )
                state.add_entry(entry)

    for cdict in x.get("charters", []):
        state.add_charter(_charter_from_dict(cdict))
    state.sync_charter_entries()

    state.race_history = list(x.get("race_history", []))
    return state

#world to the big dictionary
def _world_to_dict(world: WorldState) -> dict[str, any]:
    return {
        "version": 9,
        "year": world.year,
        "phase": world.phase,
        "game_mode": getattr(world, "game_mode", "sandbox"),
        "player_team_id": getattr(world, "player_team_id", None),
        "player_created_team_id": getattr(world, "player_created_team_id", None),
        "pending_expansion_offseason": getattr(world, "pending_expansion_offseason", None),
        "last_world_offseason_summary": world.last_world_offseason_summary,
        "past_world_seasons": world.past_world_seasons,
        "series_states": {
            series_id: _state_to_dict(state)
            for series_id, state in world.series_states.items()
        },
    }

#world from the big dictionary
def _world_from_dict(x: dict[str, any]) -> WorldState:
    world = WorldState(
        year=int(x["year"]),
        phase=x.get("phase", "season"),
        game_mode=x.get("game_mode", "sandbox"),
        player_team_id=x.get("player_team_id"),
        player_created_team_id=x.get("player_created_team_id"),
        pending_expansion_offseason=x.get("pending_expansion_offseason"),
    )
    world.last_world_offseason_summary = x.get("last_world_offseason_summary")
    world.past_world_seasons = list(x.get("past_world_seasons", []))

    for series_id, state_dict in x.get("series_states", {}).items():
        world.add_series(series_id, _state_from_dict(state_dict))
        if world.game_mode == "single_season":
            world.series_states[series_id].disable_economy()

    return world

#saves data to file
def save_game(world: WorldState, slot: str) -> str:
    os.makedirs(SAVE_DIR, exist_ok=True)
    path = os.path.join(SAVE_DIR, f"{slot}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(_world_to_dict(world), f, indent=2)
    return path

#loads file to the big dictionary
def load_game(slot: str) -> WorldState:
    path = os.path.join(SAVE_DIR, f"{slot}.json")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return _world_from_dict(data)
