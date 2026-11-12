"""Shared game operations and reports, independent of web framework."""
from engine.world_factory import SERIES_CONFIG
from engine.sponsors import repair_sponsor_coverage
from engine.race_sim import simulate_race
from engine.season import apply_race_result, standings_order
from engine.world_season_transition import build_world_season_summary
from models.world_state import WorldState
from models.car_entry import CarEntry


def backfill_world(world: WorldState) -> None:
    if not hasattr(world, "phase"):
        world.phase = "season"
    if not hasattr(world, "last_world_offseason_summary"):
        world.last_world_offseason_summary = None
    if not hasattr(world, "past_world_seasons"):
        world.past_world_seasons = []
    if not hasattr(world, "game_mode"):
        world.game_mode = "sandbox"
    if not hasattr(world, "player_team_id"):
        world.player_team_id = None
    if not hasattr(world, "player_created_team_id"):
        world.player_created_team_id = None
    if not hasattr(world, "pending_expansion_offseason"):
        world.pending_expansion_offseason = None

    for series_id, state in world.series_states.items():
        if not hasattr(state, "series_id"):
            state.series_id = series_id
        if not hasattr(state, "series_name"):
            state.series_name = SERIES_CONFIG.get(series_id, {}).get("series_name", series_id.title())
        if not hasattr(state, "phase"):
            state.phase = "season"
        if not hasattr(state, "last_offseason_summary"):
            state.last_offseason_summary = None
        if not hasattr(state, "past_seasons"):
            state.past_seasons = []
        if not hasattr(state, "prize_money_awarded_year"):
            state.prize_money_awarded_year = None
        if not hasattr(state, "championship_format"):
            state.championship_format = "full_season"
        if series_id == "arca":
            state.championship_format = "full_season"
        if not hasattr(state, "chase_active"):
            state.chase_active = False
        if not hasattr(state, "chase_driver_ids"):
            state.chase_driver_ids = []
        if not hasattr(state, "chase_pre_reset_points"):
            state.chase_pre_reset_points = {}
        if not hasattr(state, "playoff_data"):
            state.playoff_data = {}
        if not hasattr(state, "entries"):
            state.entries = {}
            for team in state.teams.values():
                for index, driver in enumerate(team.drivers, start=1):
                    if not hasattr(driver, "entry_id"):
                        driver.entry_id = None
                    number = str(team.car_number) if index == 1 else f"TBD-{index}"
                    state.add_entry(
                        CarEntry(
                            id=f"{team.id}_entry_{index}",
                            series_id=series_id,
                            team_id=team.id,
                            car_number=number,
                            driver_id=driver.id,
                        )
                    )
            state.sync_charter_entries()
        for team in state.teams.values():
            if not hasattr(team, "season_operating_costs"):
                team.season_operating_costs = 0

        # Saves created before the sponsor fixes can contain partial schedules
        # (or no lower-series schedules). Preserve valid deals and fill gaps.
        if world.game_mode == "single_season":
            state.disable_economy()
            continue
        repair_seed = state.year + sum(ord(char) for char in series_id)
        excluded_teams = set()
        if world.game_mode == "manager" and world.player_team_id in state.teams:
            excluded_teams.add(world.player_team_id)
        repair_sponsor_coverage(state, seed=repair_seed, excluded_team_ids=excluded_teams)


def driver_season_results_table(state, driver_id: str):
    pts = {did: 0 for did in state.drivers.keys()}
    wins = {did: 0 for did in state.drivers.keys()}

    rows = []
    for rec in state.race_history:
        order = rec["order"]
        pb_all = rec.get("pts_breakdown", {})
        pb = pb_all.get(driver_id)

        if pb is None:
            continue

        for pos0, did in enumerate(order):
            race_pts_driver = pb_all.get(did, {}).get("earned", 0)
            if did in pts:
                pts[did] += race_pts_driver
                if pos0 == 0:
                    wins[did] += 1

        if "points_after" in rec:
            pts.update(rec["points_after"])
        elif rec.get("chase_started"):
            chase_field = rec.get("chase_field", [])
            for seed, did in enumerate(chase_field):
                if did in pts:
                    pts[did] = 2_000 + wins.get(did, 0) * 3 + max(0, len(chase_field) - seed - 1)

        standings = sorted(
            state.drivers.keys(),
            key=lambda did: (pts[did], wins[did]),
            reverse=True,
        )
        standings = rec.get("standings_after", standings)

        rows.append(
            {
                "Race": rec["round"],
                "Track": rec["track_name"],
                "Type": rec["track_type"],
                "Stage 1": pb["stage1_pos"] if pb["stage1_pos"] is not None else "—",
                "Stage 2": pb["stage2_pos"] if pb["stage2_pos"] is not None else "—",
                "Finish": pb["finish_pos"],
                "Race Pts": pb["earned"],
                "Total Pts": pts[driver_id],
                "Stand Pos": standings.index(driver_id) + 1 if driver_id in standings else None,
                "DNF": driver_id in rec.get("dnfs", []),
            }
        )
    return rows


def build_season_results_rows(state):
    order = standings_order(state)
    rows = []

    # fixed columns from full schedule
    race_columns = []
    used_codes = {}

    for i, track in enumerate(state.schedule, start=1):
        if track is None:
            continue
        else:
            base_code = (track.name or f"R{i}")[:3].upper()

        # avoid duplicate 3-letter track names
        used_codes[base_code] = used_codes.get(base_code, 0) + 1
        if used_codes[base_code] > 1:
            col_name = f"{base_code}{used_codes[base_code]}"
        else:
            col_name = base_code

        race_columns.append((i, col_name))

    # map completed rounds
    history_by_round = {rec["round"]: rec for rec in state.race_history}

    for rank, did in enumerate(order, start=1):
        d = state.drivers[did]
        if d.team_id is None:
            continue

        row = {
            "Rank": rank,
            "Driver": f"{d.first_name} {d.last_name}",
        }

        for round_num, col_name in race_columns:
            rec = history_by_round.get(round_num)

            if rec is None:
                row[col_name] = "—"
                continue

            order_list = rec.get("order", [])
            dnfs = set(rec.get("dnfs", []))

            if did in order_list:
                finish = order_list.index(did) + 1
                row[col_name] = "DNF" if did in dnfs else finish
            else:
                row[col_name] = "—"

        row["Avg"] = round(d.avg_finish, 2) if d.starts > 0 else 0
        row["Wins"] = d.wins
        row["Pts"] = d.points
        rows.append(row)

    return rows, [col_name for _, col_name in race_columns]


def simulate_next_week(world, strategy="balanced"):
    if world.phase != "season" or world.all_series_complete():
        return
    for sid, series_state in world.series_states.items():
        if series_state.phase != "season":
            continue

        if series_state.race_index >= len(series_state.schedule):
            series_state.phase = "season_complete"
            continue

        track = series_state.current_track()

        if track is None:
            # wash week / off week for this series
            series_state.race_index += 1
        else:
            managed_team_id = None
            team_strategy = "balanced"
            if (
                world.game_mode == "manager"
                and world.player_team_id in series_state.teams
            ):
                managed_team_id = world.player_team_id
                team_strategy = strategy

            result = simulate_race(
                series_state,
                track,
                managed_team_id=managed_team_id,
                team_strategy=team_strategy,
            )
            apply_race_result(series_state, result)
            if managed_team_id and series_state.race_history:
                series_state.race_history[-1]["manager_strategy"] = team_strategy

        if series_state.race_index >= len(series_state.schedule):
            series_state.phase = "season_complete"

    if world.all_series_complete():
        season_summary = build_world_season_summary(world)
        world.past_world_seasons.append(season_summary)
        world.phase = "season_complete"


