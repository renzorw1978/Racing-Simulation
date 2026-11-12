#season
"""
Applies a RaceResult to the season:
award points, update standings
update driver stats (wins, top5, avg finish)
update team stats
prize money distribution (if you’re tracking finances)
Also handles schedule progression:
advance_to_next_race(state)
playoffs logic (if enabled)
"""

from __future__ import annotations

from models.season_state import SeasonState
from engine.race_sim import RaceResult
from engine.finances import race_operating_cost
from engine import playoffs

#points table
POINTS = [55, 35, 34, 33, 32, 31, 30, 29, 28, 27,
          26, 25, 24, 23, 22, 21, 20, 19, 18, 17,
          16, 15, 14, 13, 12, 11, 10, 9, 8, 7,
          6, 5, 4, 3, 2, 1]

#positions 1-10
STAGE_POINTS = [10, 9, 8, 7, 6, 5, 4, 3, 2, 1]

POSTSEASON_CONFIG = {
    "cup": {"races": 10, "field_size": 16},
    "oreilly": {"races": 9, "field_size": 12},
    "trucks": {"races": 7, "field_size": 10},
}


def postseason_config(state: SeasonState) -> dict | None:
    if playoffs.enabled(state):
        return playoffs.PLAYOFF_CONFIG[state.series_id]
    if state.series_id == "arca" or getattr(state, "championship_format", "full_season") != "chase":
        return None
    return POSTSEASON_CONFIG.get(state.series_id)


def maybe_start_chase(state: SeasonState) -> bool:
    config = postseason_config(state)
    if config is None or state.chase_active or playoffs.enabled(state):
        return False
    remaining_races = sum(track is not None for track in state.schedule[state.race_index:])
    if remaining_races > config["races"]:
        return False

    eligible = [did for did in standings_order(state) if state.drivers[did].team_id in state.teams]
    qualifiers = eligible[: config["field_size"]]
    state.chase_pre_reset_points = {did: state.drivers[did].points for did in qualifiers}
    state.chase_driver_ids = qualifiers
    for seed, did in enumerate(qualifiers):
        driver = state.drivers[did]
        # 2026 Chase reset: 2100, 2075, 2065, then five fewer per seed.
        driver.points = 2_100 if seed == 0 else 2_075 if seed == 1 else 2_065 - (seed - 2) * 5
    state.chase_active = True
    return True

def apply_race_result(state: SeasonState, result: RaceResult) -> None:
    previous_order = standings_order(state)
    #update driver stats + points using finishing order
    state.last_race_results = result.order[:]

    scoring_stages = result.stage_orders[:-1] if state.stage_racing else []
    stage1_order = scoring_stages[0] if len(scoring_stages) > 0 else []
    stage2_order = scoring_stages[1] if len(scoring_stages) > 1 else []
    finish_table = state.finish_points if state.finish_points is not None else POINTS
    stage_table = state.stage_points if state.stage_points is not None else STAGE_POINTS

    def stage_pos_and_pts(stage_order: list[str], did: str):
        if did not in stage_order:
            return None, 0
        pos = stage_order.index(did) + 1
        pts = stage_table[pos - 1] if pos <= len(stage_table) else 0
        return pos, pts
    
    pts_breakdown = {} #driver_id -> dict

    for pos, driver_id in enumerate(result.order):
        driver = state.drivers[driver_id]
        team = state.teams[driver.team_id]
        if state.economy_enabled:
            operating_cost = race_operating_cost(team)
            team.current_budget -= operating_cost
            team.season_operating_costs += operating_cost

        driver.starts += 1

        if pos == 0:
            driver.wins += 1
        if pos < 5:
            driver.top5 += 1
        if pos < 10:
            driver.top10 += 1

        finish_pos = pos + 1

        #award points
        finish_pts = finish_table[pos] if pos < len(finish_table) else 0
        if pos == 0 and playoffs.enabled(state) and state.finish_points is None:
            finish_pts = 40
        driver.finish_pos_sum += finish_pos

        s1_pos, s1_pts = stage_pos_and_pts(stage1_order, driver_id)
        s2_pos, s2_pts = stage_pos_and_pts(stage2_order, driver_id)
        p = getattr(state, "playoff_data", {})
        if playoffs.enabled(state) and p.get("active") and p["round"] == len(playoffs.PLAYOFF_CONFIG[state.series_id]["fields"]) - 1 and driver_id in p["contenders"]:
            s1_pts = s2_pts = 0  # Championship 4 is decided by race finish.

        driver.finish_history.append(finish_pos)

        pts_breakdown[driver_id] = {
            "finish_pos": finish_pos,
            "finish_pts": finish_pts,
            "stage1_pos": s1_pos,
            "stage1_pts": s1_pts,
            "stage2_pos": s2_pos,
            "stage2_pts": s2_pts,
            "earned": finish_pts + s1_pts + s2_pts,
        }
        
        driver.points += pts_breakdown[driver_id].get('earned')

        if driver_id in result.dnfs:
            driver.dnf_count += 1

    round_num = state.race_index + 1
    driver_sponsors = {}

    for driver_id, driver in (state.drivers.items() if state.economy_enabled else []):
        sponsor_id = driver.race_sponsors.get(round_num)
        sponsor_name = ""

        if sponsor_id and sponsor_id in state.sponsors:
            sponsor_name = state.sponsors[sponsor_id].name

        driver_sponsors[driver_id] = {
            "sponsor_id": sponsor_id,
            "sponsor_name": sponsor_name,
        }

    track = state.schedule[state.race_index]
    winner_id = result.order[0] if result.order else None
    record = {
        "year": state.year,
        "round": state.race_index + 1,
        "track_id": track.id,
        "track_name": track.name,
        "track_type": track.track_type,
        "winner_id": winner_id,
        "order": result.order[:],
        "dnfs": result.dnfs[:],
        "stage_winners": [so[0] for so in scoring_stages if so],
        "stage_top10": [so[:10] for so in scoring_stages],
        "stage_orders": result.stage_orders if state.stage_racing else [],
        "pts_breakdown": pts_breakdown,
        "driver_sponsors": driver_sponsors,
    }
    state.race_history.append(record)

    #advance schedule
    state.race_index += 1
    if playoffs.enabled(state):
        playoffs.process_race(state, result)
    if maybe_start_chase(state):
        record["chase_started"] = True
        record["chase_field"] = list(state.chase_driver_ids)
    record["standings_before"] = previous_order
    record["standings_after"] = standings_order(state)
    record["points_after"] = {did: d.points for did, d in state.drivers.items()}

def standings_order(state: SeasonState) -> list[str]:
    if playoffs.enabled(state):
        return playoffs.championship_order(state)
    #returns a list of driver_ids sorted by pts (then wins)
    return sorted(
        state.drivers.keys(),
        key=lambda did: (state.drivers[did].points, state.drivers[did].wins),
        reverse=True,
    )


def standings_movement(state: SeasonState) -> dict[str, int | None]:
    """Places gained since the previous schedule week, including Chase resets."""
    order = standings_order(state)
    unknown = dict.fromkeys(order)
    if not state.race_history:
        return unknown
    latest = state.race_history[-1]
    if state.race_index > latest["round"]:
        return dict.fromkeys(order, 0)  # An off week leaves the standings unchanged.
    if len(state.race_history) < 2:
        return unknown  # No meaningful championship rank before the first race.
    if "standings_before" in latest:
        previous_rank = {did: rank for rank, did in enumerate(latest["standings_before"], 1)}
        return {did: previous_rank.get(did, rank) - rank for rank, did in enumerate(order, 1)}
    breakdown = latest.get("pts_breakdown", {})
    if not breakdown:
        return unknown
    before = {}
    for did, driver in state.drivers.items():
        points = driver.points
        if latest.get("chase_started") and did in latest.get("chase_field", []):
            # These totals were captured after the race, immediately before reseeding.
            if did not in state.chase_pre_reset_points:
                return unknown
            points = state.chase_pre_reset_points[did]
        before[did] = (points - breakdown.get(did, {}).get("earned", 0),
                       driver.wins - int(did == latest.get("winner_id")))
    previous = sorted(state.drivers, key=lambda did: before[did], reverse=True)
    previous_rank = {did: rank for rank, did in enumerate(previous, 1)}
    return {did: previous_rank[did] - rank for rank, did in enumerate(order, 1)}

def assign_final_standings_positions(state: SeasonState):
    standings = standings_order(state)

    for pos, driver in enumerate(standings, start=1):
        state.drivers[driver].final_standings_pos = pos

    return standings

def reset_for_new_season(state) -> None:
    state.race_index = 0
    state.last_race_results = []
    #archive race history
    state.race_history = []
    state.chase_active = False
    state.chase_driver_ids = []
    state.chase_pre_reset_points = {}
    state.playoff_data = {}

    for d in state.drivers.values():
        d.reset_season_stats()

