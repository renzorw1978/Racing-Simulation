"""Construct a new multi-series world from the current game data.

Keeping this in the engine lets the UI, tests, and offline analyses start from
the exact same schedules, rosters, sponsors, charters, and series metadata.
"""

from __future__ import annotations
from copy import deepcopy

from data.loaders import load_league
from models.world_state import WorldState
from engine.race_sim import race_profile as resolve_race_profile


SERIES_CONFIG = {
    "cup": {
        "series_name": "Cup Series",
        "series_rank": 1,
        "tracks_json": "data/tracks.json",
        "schedule_json": "data/schedules/cup_schedule.json",
        "roster_csv": "data/rosters/cup_drivers_data.csv",
        "sponsor_csv": "data/sponsors/sponsor_data.csv",
        "charters_csv": "data/charters/charters.csv",
    },
    "oreilly": {
        "series_name": "O'Reilly Series",
        "series_rank": 2,
        "tracks_json": "data/tracks.json",
        "schedule_json": "data/schedules/oreilly_schedule.json",
        "roster_csv": "data/rosters/oreilly_drivers_data.csv",
        "sponsor_csv": "data/sponsors/sponsor_data.csv",
        "charters_csv": None,
    },
    "trucks": {
        "series_name": "Truck Series",
        "series_rank": 3,
        "tracks_json": "data/tracks.json",
        "schedule_json": "data/schedules/truck_schedule.json",
        "roster_csv": "data/rosters/truck_drivers_data.csv",
        "sponsor_csv": "data/sponsors/sponsor_data.csv",
        "charters_csv": None,
    },
    "arca": {
        "series_name": "ARCA",
        "series_rank": 4,
        "tracks_json": "data/tracks.json",
        "schedule_json": "data/schedules/arca_schedule.json",
        "roster_csv": "data/rosters/arca_drivers_data.csv",
        "sponsor_csv": "data/sponsors/sponsor_data.csv",
        "charters_csv": None,
    },
}


def build_new_world(
    game_mode: str = "sandbox",
    player_team_id: str | None = None,
    championship_format: str = "full_season",
    series_id: str | None = None,
    roster_csv: str | None = None,
    schedule_json: str | None = None,
    stage_racing: bool = True,
    finish_points: list[int] | None = None,
    stage_points: list[int] | None = None,
    race_profile: dict | None = None,
) -> WorldState:
    for table in (finish_points, stage_points):
        if table is not None and (len(table) != 43 or any(type(p) is not int or p < 0 for p in table)):
            raise ValueError("Points tables must contain 43 non-negative whole numbers")
    if game_mode != "single_season" and (not stage_racing or finish_points is not None or stage_points is not None):
        raise ValueError("Custom scoring requires single-season mode")
    if championship_format not in {"full_season", "chase", "playoffs"}:
        raise ValueError("Unknown championship format")
    if game_mode == "single_season":
        if series_id not in SERIES_CONFIG:
            raise ValueError("Choose a valid series for a single season")
        configs = {series_id: SERIES_CONFIG[series_id]}
    else:
        if series_id is not None or roster_csv is not None or schedule_json is not None:
            raise ValueError("Series, roster and schedule overrides require single-season mode")
        configs = SERIES_CONFIG
    world: WorldState | None = None
    if race_profile is not None:
        if game_mode != "single_season":
            raise ValueError("Custom race settings require single-season mode")
        race_profile = resolve_race_profile(series_id, race_profile)

    for series_id, config in configs.items():
        state = load_league(
            tracks_json=config["tracks_json"],
            schedule_json=schedule_json or config["schedule_json"],
            roster_csv=roster_csv if roster_csv is not None else config["roster_csv"],
            sponsor_csv=config["sponsor_csv"],
            charters_csv=config["charters_csv"],
            series_id=series_id,
            series_name=config["series_name"],
            series_rank=config["series_rank"],
            economy_enabled=game_mode != "single_season",
        )
        state.championship_format = (
            "full_season" if series_id == "arca" else championship_format
        )
        state.stage_racing = stage_racing
        state.finish_points = list(finish_points) if finish_points is not None else None
        state.stage_points = list(stage_points) if stage_points is not None else None
        state.race_profile = deepcopy(race_profile)
        if not state.schedule or not any(state.schedule):
            raise ValueError("The schedule must contain at least one race")
        if not state.active_driver_ids():
            raise ValueError("The roster must contain at least one assigned driver")

        if world is None:
            world = WorldState(
                year=state.year,
                game_mode=game_mode,
                player_team_id=player_team_id,
            )

        world.series_states[series_id] = state

    if world is None:
        raise ValueError("SERIES_CONFIG must contain at least one series")
    return world


def restart_single_season(world: WorldState) -> WorldState:
    """Replay the saved field and rules without re-reading roster files."""
    from engine.season import reset_for_new_season

    if world.game_mode != "single_season" or world.phase != "season_complete":
        raise ValueError("Only a completed single season can be restarted")
    restarted = deepcopy(world)
    restarted.phase = "season"
    restarted.past_world_seasons = []
    restarted.last_world_offseason_summary = None
    for state in restarted.series_states.values():
        reset_for_new_season(state)
        state.phase = "season"
        state.past_seasons = []
        state.last_offseason_summary = None
        state.prize_money_awarded_year = None
        state.disable_economy()
        for driver in state.drivers.values():
            driver.finish_history = []
            driver.final_standings_pos = None
    return restarted
