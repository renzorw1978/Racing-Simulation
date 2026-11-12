#dev
"""
Progression/decline system:
yearly changes to ratings based on:
age curve
potential
coaching/team facilities (optional)
performance streaks (confidence)
injuries recovery / rust
This is basically “training + aging + form” like FM.
"""
from __future__ import annotations
import random

from models.driver import Driver
from models.season_state import SeasonState

DEV_MULTIPLIER = {
    1: 0.55,    #slow
    2: 0.85,    #normal
    3: 1.45,    #fast
    4: 1.85     #elite
}

SERIES_DEV_PROFILE = {
    "cup": {
        "series_mult": 1.0,
    },
    "oreilly": {
        "series_mult": 1.25,
    },
    "trucks": {
        "series_mult": 1.50,
    },
    "arca": {
        "series_mult": 1.75,
    },
}

def trait_development_limits(driver: Driver) -> dict[str, int]:
    """Use actual pace so consistency cannot inflate its own growth limit."""
    keys = ("intermediate", "short_intermediate", "short", "road", "speedway", "super")
    pace = sum(driver.ratings.get(key, 40) for key in keys) / len(keys)
    return {
        "consistency": max(40, min(99, driver.potential + 2, int(pace + 5.5))),
        "clutch": max(40, min(99, driver.potential, int(pace + 4.5),
                             driver.clutch_potential if driver.clutch_potential is not None else 99)),
    }


def _apply_trait_development(driver: Driver, key: str, delta: float, ceiling: int) -> None:
    current = getattr(driver, key) + driver.development_progress.get(key, 0.0)
    if current > ceiling:
        # Gradually rebalance inflated saves instead of abruptly resetting ratings.
        delta = min(delta, -min(1.5, (current - ceiling) * 0.2))
    elif delta > 0:
        delta *= min(1.0, max(0.0, (ceiling - current) / 10.0))
    driver.apply_rating_development(key, delta, ceiling=ceiling)


def apply_overall_delta(
    driver: Driver, delta: float, rng: random.Random,
    consistency_bonus: float = 0.0, clutch_growth: float = 0.0,
) -> None:
    #spreads development across ratings
    keys = ["intermediate", "short_intermediate", "short", "road", "speedway", "super"]

    base_weights = {}
    total = 0.0

    for k in keys:
        #strong categories get larger gain
        w = 1.0 + (driver.ratings[k] - 70) * 0.015
        w = max(0.6, w)
        w *= rng.uniform(0.90, 1.10)
        base_weights[k] = w
        total += w

    for k in keys:
        share = base_weights[k] / total
        driver.apply_rating_development(k, delta * share * 4.0)

    if driver.clutch_potential is None:
        # Individual ceilings survive saves and do not depend on current overall.
        driver.clutch_potential = max(driver.clutch, min(99, driver.potential + rng.randint(-6, 6)))

    if delta >= 0:
        consistency_delta = delta * rng.uniform(0.5, 0.75)
        clutch_delta = max(delta * rng.uniform(0.4, 0.65), clutch_growth)
    else:
        # Experience traits decline more slowly than raw pace.
        consistency_delta = delta * 0.35
        clutch_delta = max(delta * 0.45, clutch_growth) if clutch_growth > 0 else delta * 0.45

    limits = trait_development_limits(driver)
    # Development and experience share the same taper and limit.
    _apply_trait_development(driver, "consistency", consistency_delta + consistency_bonus, limits["consistency"])
    _apply_trait_development(driver, "clutch", clutch_delta, limits["clutch"])

    #agression changes
    driver.aggression += rng.gauss(-0.5, 2.0)

    driver.clamp_ratings()

def offseason_progress_driver(state: SeasonState, driver: Driver, rng: random.Random | None = None) -> dict:
    #progress regress one driver for one offseason, returns a summary of the development

    dev_by_series = SERIES_DEV_PROFILE.get(state.series_id, SERIES_DEV_PROFILE["cup"])

    if rng is None:
        rng = random.Random()

    old_overall = driver.overall()
    old_consistency, old_clutch = driver.consistency, driver.clutch
    dev_mult = DEV_MULTIPLIER.get(driver.dev_rate, 1.0)

    gap = (driver.potential - old_overall) / 4.0

    delta = 0.0

    #growth phase
    if driver.age < driver.peak_age_start:
        #larger gap -> more growth
        delta = gap * 1.0 * dev_mult * dev_by_series["series_mult"]
        delta += rng.gauss(0, 0.35)

        #keep growth reasonable
        delta = max(-0.25, min(delta, 5.0))

    #driver prime
    elif driver.age <= driver.peak_age_end:
        #stable but tiny drifts
        delta = rng.gauss(0, 0.60)

        #if still very below potential, growth possible
        if gap > 2:
            delta += gap * 0.03 * dev_mult

        delta = max(-0.70, min(delta, 0.90))

    #decline
    else:
        years_past_peak = driver.age - driver.peak_age_end
        decline = 0.35 + 0.18 * years_past_peak

        #high potential / fast dev ages better
        soften = 0.05 * (dev_mult - 1.0)
        delta = -(decline - soften) + rng.gauss(0, 0.25)

        delta = max(-2.0, min(delta, 0.15))

    if driver.clutch_potential is None:
        driver.clutch_potential = max(driver.clutch, min(99, driver.potential + rng.randint(-6, 6)))

    # Only actual starts grant experience; shorter schedules still count fully.
    scheduled_races = sum(track is not None for track in state.schedule)
    participation = min(1.0, max(0, driver.starts) / max(1, scheduled_races)) if scheduled_races else 0.0
    young = driver.age < driver.peak_age_start
    past_peak = driver.age > driver.peak_age_end
    experience_rate = 0.05 if past_peak else (0.4 if young else 0.2)
    consistency_bonus = participation * experience_rate

    clutch_limit = trait_development_limits(driver)["clutch"]
    clutch_gap = max(0.0, clutch_limit - driver.clutch - driver.development_progress.get("clutch", 0.0))
    clutch_growth = 0.0 if past_peak else min(
        2.0 if young else 0.6,
        clutch_gap / 16.0 * dev_mult * (dev_by_series["series_mult"] if young else 1.0),
    )
    apply_overall_delta(driver, delta, rng, consistency_bonus, clutch_growth)

    new_overall = driver.overall()

    return {
        "driver_id": driver.id,
        "name": f"{driver.first_name} {driver.last_name}",
        "age": driver.age,
        "old_ovr": round(old_overall, 2), #maybe change 2 to None
        "new_ovr": round(new_overall, 2),
        "delta": round(new_overall - old_overall, 2),
        "consistency_delta": driver.consistency - old_consistency,
        "clutch_delta": driver.clutch - old_clutch,
    }

def run_offseason_progression(state: SeasonState, seed: int | None = None) -> list[dict]:
    #age driver by 1 year and apply offseason progression

    rng = random.Random(seed)
    summaries: list[dict] = []

    for driver in state.drivers.values():
        driver.age += 1
        summaries.append(offseason_progress_driver(state, driver, rng))

    return summaries
