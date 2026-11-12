#race_sim
"""
Turns SeasonState + Track into a race result.
Responsibilities:
compute performance scores for each driver/team at this track
add randomness + “mistakes” (consistency) + incidents (chaos)
handle DNFs (driver consistency + team reliability + track risk)
output: finishing order + lapled (optional) + incidents summary
Should not update the whole season directly—return a RaceResult.
"""

from __future__ import annotations
from dataclasses import dataclass
import random
import math

from models.season_state import SeasonState
from models.track import Track

@dataclass
class RaceResult:
    track_id: str
    order: list[str]            #id finishing order
    dnfs: list[str]             #id dnfed
    scores: dict[str, float]    #id race score

    stage_orders: list[list[str]] #id order of the stage

SERIES_SIM_PROFILE = {
    "cup": {
        "equip_weight": 0.40,
        "pace_noise": 4.5,
        "finish_noise": 18.5,
        "mistake_scale": 18.0,
        "minor_penalty": (10.0, 18.0),
        "major_penalty": (20.0, 35.0),
        "winner_pool": 10,
    },
    "oreilly": {
        "equip_weight": 0.85,
        "pace_noise": 4.0,
        "finish_noise": 8.5,
        "mistake_scale": 10.0,
        "minor_penalty": (6.0, 12.0),
        "major_penalty": (14.0, 29.0),
        "winner_pool": 6,
    },
    "trucks": {
        "equip_weight": 0.92,
        "pace_noise": 3.8,
        "finish_noise": 8.0,
        "mistake_scale": 8.0,
        "minor_penalty": (4.0, 8.0),
        "major_penalty": (10.0, 25.0),
        "winner_pool": 4,
    },
    "arca": {
        "equip_weight": 1.04,
        "pace_noise": 3.2,
        "finish_noise": 5.0,
        "mistake_scale": 6.0,
        "minor_penalty": (1.0, 4.0),
        "major_penalty": (6.0, 21.0),
        "winner_pool": 2,
    },
}

COMMON_SIM_PROFILE = {
    "clutch_weight": 0.12,
    "race_day_init_sigma": 2.0,
    "race_day_stage_sigma": 3.0,
    "race_day_reversion": 0.55,
    "p_minor_base": 0.15,
    "p_major_base": 0.06,
    "dnf_base": 0.01,
    "dnf_chaos": 0.18,
    "dnf_rel": 0.05,
    "dnf_cons": 0.02,
}


def race_profile(series_id: str, overrides: dict | None = None) -> dict:
    """Resolve and validate a private profile without changing series defaults."""
    profile = {**COMMON_SIM_PROFILE, **SERIES_SIM_PROFILE[series_id]}
    if overrides is not None:
        if not isinstance(overrides, dict) or overrides.keys() - profile.keys():
            raise ValueError("Unknown race simulation setting")
        profile.update(overrides)
    for key, value in profile.items():
        if key in {"minor_penalty", "major_penalty"}:
            if not isinstance(value, (tuple, list)) or len(value) != 2:
                raise ValueError(f"{key} requires a minimum and maximum")
            values = value
        else:
            values = [value]
        if any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in values):
            raise ValueError(f"{key} must contain finite, non-negative numbers")
        if key in {"minor_penalty", "major_penalty"}:
            if value[0] > value[1]:
                raise ValueError(f"{key}: minimum cannot exceed maximum")
            profile[key] = tuple(value)
        if key == "winner_pool" and (type(value) is not int or not 1 <= value <= 43):
            raise ValueError("Winner pool must be a whole number from 1 to 43")
        if key in {"race_day_reversion", "p_minor_base", "p_major_base", "dnf_base", "dnf_chaos", "dnf_rel", "dnf_cons"} and value > 1:
            raise ValueError(f"{key} must be between 0 and 1")
    if profile["p_minor_base"] + profile["p_major_base"] > 1:
        raise ValueError("Minor and major incident base probabilities cannot total more than 1")
    return profile


def simulate_race(
    state: SeasonState,
    track: Track,
    seed: int | None = None,
    managed_team_id: str | None = None,
    team_strategy: str = "balanced",
) -> RaceResult:
    """
    race sim
    score = driver_track_rating + team_equipment + noise - mistake_penalty
    DNF chances increases w track chaos and low team reliability
    """

    rng = random.Random(seed)
    strategy_profiles = {
        "conservative": {"pace": -1.0, "mistake": 0.75, "dnf": 0.75},
        "balanced": {"pace": 0.0, "mistake": 1.0, "dnf": 1.0},
        "aggressive": {"pace": 2.0, "mistake": 1.20, "dnf": 1.20},
    }
    strategy = strategy_profiles.get(team_strategy, strategy_profiles["balanced"])

    #map driver_id -> team (assumes driver is on exactly one team)
    #puts ids of drivers to teams
    driver_to_team: dict[str, object] = {}
    for team in state.teams.values():
        for d in team.drivers:
            driver_to_team[d.id] = team

    #score is basically where you are gonna finish
    #simple yet effective
    driver_ids = state.active_driver_ids()

    scores: dict[str, float] = {did: 0.0 for did in driver_ids}
    stage_count = int(getattr(track, "stage_count", 3) or 3)
    stage_count = max(1, stage_count)
    if not state.stage_racing:
        stage_count = 1

    profile = race_profile(state.series_id, state.race_profile)
    
    #adjustable
    EQUIP_WEIGHT = profile["equip_weight"]     #how much equipment matters
    CLUTCH_WEIGHT = profile["clutch_weight"]
    PACE_NOISE = profile["pace_noise"]        #who can win noise
    FINISH_NOISE = profile["finish_noise"]     #where u finish noise
    MISTAKE_SCALE = profile["mistake_scale"]    #penalty magnitude from low consistency
    RACE_DAY_INIT_SIGMA = profile["race_day_init_sigma"]
    RACE_DAY_STAGE_SIGMA = profile["race_day_stage_sigma"]
    RACE_DAY_REVERSION = profile["race_day_reversion"]
    WINNER_POOL = profile["winner_pool"]         #winner pool size
    P_MINOR_BASE = profile["p_minor_base"]
    P_MAJOR_BASE = profile["p_major_base"]
    MINOR_PENALTY_RANGE = profile["minor_penalty"]
    MAJOR_PENALTY_RANGE = profile["major_penalty"]
    DNF_BASE = profile["dnf_base"]
    DNF_CHAOS = profile["dnf_chaos"]
    DNF_REL = profile["dnf_rel"]
    DNF_CONS = profile["dnf_cons"]

    dnfs: set[str] = set()
    dnf_stage: dict[str, int] = {}    

    race_day_form: dict[str, float] = {did: rng.gauss(0, RACE_DAY_INIT_SIGMA) for did in driver_ids} 
    stage_orders: list[list[str]] = []

    last_stage_pace: dict[str, float] = {did: float("-inf") for did in driver_ids}
    last_stage_finish: dict[str, float] = {did: float("-inf") for did in driver_ids}

    def team_info(did: str) -> tuple[float, float, float]:
        team = driver_to_team.get(did)
        if team is None:
            return 40.0, 40.0, 40.0
        return float(team.equipment), float(team.reliability), float(team.pit_crew)

    def sort_with_dnfs(score_map: dict[str, float]) -> list[str]:
        ordered = sorted(driver_ids, key=lambda did: (score_map.get(did, float("-inf")), rng.random()), reverse=True)
        non_dnfs = [d for d in ordered if d not in dnfs]
        dnf_list = [d for d in ordered if d in dnfs]

        # Late DNFs should be "best DNFs" (appear earlier among DNFs)
        dnf_list.sort(
            key=lambda did: (dnf_stage.get(did, 0), score_map.get(did, float("-inf"))),
            reverse=True
        )
        return non_dnfs + dnf_list

    #puts indivual items for the drivers in each stage
    for stage_index in range(stage_count):
        stage_num = stage_index + 1
        
        for did in driver_ids:
            if did in dnfs:
                continue
            
            race_day_form[did] = RACE_DAY_REVERSION * race_day_form[did] + rng.gauss(0, RACE_DAY_STAGE_SIGMA)

        pace_scores: dict[str, float] = {did: float("-inf") for did in driver_ids}
        finish_scores: dict[str, float] = {did: float("-inf") for did in driver_ids}

        for did in driver_ids:
            if did in dnfs:
                continue

            driver = state.drivers[did]
            team_equip, team_rel, team_pit = team_info(did)
            is_managed_team = driver.team_id == managed_team_id
            
            rating = float(driver.rating_for(track.track_type))

            base = rng.gauss(rating, 4.0)
            team_perf = rng.gauss(team_equip, 3.0)
            team_bonus = EQUIP_WEIGHT * team_perf


            #low inconsistency -> larger mistake penalty (random, always <= 0)
            inconsistency = (100.0 - float(driver.consistency)) / 100.0
            mistake_penalty = abs(rng.gauss(0, MISTAKE_SCALE * (0.6 + inconsistency))) #positive
            mistake_penalty *= (0.8 + track.chaos)
            if is_managed_team:
                mistake_penalty *= strategy["mistake"]
            
            clutch_effect = 0.0
            if stage_index == stage_count - 1:
                clutch_effect = (float(driver.clutch) - 85.0) * CLUTCH_WEIGHT

            #the method to find out where a driver finishes in a single race
            pace = base + team_bonus + rng.gauss(0, PACE_NOISE * (0.7 + track.chaos)) + float(driver.form) + clutch_effect
            if is_managed_team:
                pace += strategy["pace"]

            finish = pace + rng.gauss(0, FINISH_NOISE * (0.7 + track.chaos)) + race_day_form[did] - mistake_penalty
            if stage_index == stage_count - 1:
                finish += (team_pit - 70.0) * 0.05

            # Pit/penalty issues in final stage only (drop back without DNF)
            if stage_index == stage_count - 1:
                # Pressure factor: front runners make more errors/pit penalties
                # Use pace rank proxy (fast cars under pressure)
                # We'll approximate by comparing pace to field median later; simple now:
                front_factor = 1.0
                # higher pace -> slightly higher pressure chance
                if pace > rating + team_bonus:
                    front_factor = 1.15

                p_major = P_MAJOR_BASE * front_factor * (0.6 + track.chaos) * (0.7 + inconsistency)
                p_minor = P_MINOR_BASE * front_factor * (0.6 + track.chaos)

                roll = rng.random()
                if roll < p_major:
                    finish -= rng.uniform(*MAJOR_PENALTY_RANGE)
                elif roll < p_major + p_minor:
                    finish -= rng.uniform(*MINOR_PENALTY_RANGE)
            
            pace_scores[did] = pace
            finish_scores[did] = finish

            #DNF model
            #higher chaos + lower reliability + lower consistency -> more DNF's
            rel_risk = (100 - team_rel) / 100.0
            dnf_prob_race = (
                DNF_BASE
                + DNF_CHAOS * track.chaos
                + DNF_REL * rel_risk * track.reliability_mult
                + DNF_CONS * inconsistency
            )
            dnf_prob_stage = dnf_prob_race / stage_count
            if is_managed_team:
                dnf_prob_stage *= strategy["dnf"]
            if rng.random() < dnf_prob_stage:
                dnfs.add(did)
                dnf_stage[did] = stage_num

        stage_orders.append(sort_with_dnfs(finish_scores))

        if stage_index == stage_count - 1:
            last_stage_pace = pace_scores
            last_stage_finish = finish_scores

    running = [d for d in driver_ids if d not in dnfs]
    if not running:
        final_order = sort_with_dnfs(last_stage_finish)
        dnf_sorted = [d for d in final_order if d in dnfs]
        return RaceResult(track_id=track.id, order=final_order, dnfs=dnf_sorted, scores=last_stage_finish, stage_orders=stage_orders)
    
    pace_rank = sorted(running, key=lambda did: last_stage_pace.get(did, float("-inf")), reverse=True)
    winner_pool = pace_rank[:min(WINNER_POOL, len(pace_rank))]

    winner = max(winner_pool, key=lambda did: last_stage_finish.get(did, float("-inf")))

    finish_rank = sorted(running, key=lambda did: last_stage_finish.get(did, float("-inf")), reverse=True)
    if winner in finish_rank:
        finish_rank.remove(winner)
    final_running_order = [winner] + finish_rank

    dnf_order = [d for d in sort_with_dnfs(last_stage_finish) if d in dnfs]
    final_order = final_running_order + dnf_order

    dnf_sorted = [d for d in final_order if d in dnfs]    

    #RESULTS IS BASICALLY SCORE OF NON_DNFS + SCORE OF DNFS
    return RaceResult(track_id=track.id, order=final_order, dnfs=dnf_sorted, scores=scores, stage_orders=stage_orders,)
