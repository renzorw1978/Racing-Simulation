"""Shared conventions for engine-backed offline analyses."""

from __future__ import annotations

import csv
import random
import argparse
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

from engine.race_sim import simulate_race
from engine.season import apply_race_result, assign_final_standings_positions


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "analysis" / "output"
FORMAT_VERSION = 2

CONTRACT_DEBUG_FIELDS = (
    "team_wants", "team_score", "team_threshold", "expected_finish",
    "actual_finish", "underperformance", "driver_wants", "driver_score",
    "driver_threshold", "driver_team_strength_view", "loyalty_bonus",
    "performance_bonus", "morale_bonus", "ambition_penalty",
)


def output_path(filename: str) -> Path:
    return OUTPUT_DIR / filename


def positive_int(value: str) -> int:
    """Argparse type for simulation counts."""
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return parsed


def write_csv(rows: Iterable[Mapping[str, Any]], path: str | Path) -> None:
    """Write every key present in the rows, in first-seen column order."""
    materialized = [dict(row) for row in rows]
    if not materialized:
        print(f"No rows to write for {path}")
        return

    fieldnames: list[str] = []
    seen: set[str] = set()
    for row in materialized:
        for field in row:
            if field not in seen:
                seen.add(field)
                fieldnames.append(field)

    destination = Path(path)
    if not destination.is_absolute():
        destination = PROJECT_ROOT / destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="raise")
        writer.writeheader()
        writer.writerows(materialized)


def stable_seed(*parts: Any) -> int:
    """Return a deterministic seed independent of Python's randomized hash."""
    text = "|".join(str(part) for part in parts)
    value = 2166136261
    for character in text:
        value ^= ord(character)
        value = (value * 16777619) & 0xFFFFFFFF
    return value


def contract_decision_debug(state, driver, rng: random.Random) -> dict[str, Any]:
    """Return the current engine's team and driver contract-score components."""
    from engine.driver_market import does_driver_want_to_stay, should_team_resign_driver

    team = state.teams.get(getattr(driver, "team_id", None))
    if team is None:
        return dict.fromkeys(CONTRACT_DEBUG_FIELDS)

    team_result = should_team_resign_driver(driver, team, rng, debug=True)
    driver_result = does_driver_want_to_stay(driver, team, rng, debug=True)
    return {
        "team_wants": team_result["decision"],
        "team_score": team_result["score"],
        "team_threshold": team_result["threshold"],
        "expected_finish": team_result["expected_finish"],
        "actual_finish": team_result["actual_finish"],
        "underperformance": team_result["underperformance"],
        "driver_wants": driver_result["decision"],
        "driver_score": driver_result["score"],
        "driver_threshold": driver_result["threshold"],
        "driver_team_strength_view": driver_result["team_strength"],
        "loyalty_bonus": driver_result.get("loyalty_bonus"),
        "performance_bonus": driver_result.get("performance_bonus"),
        "morale_bonus": driver_result.get("morale_bonus"),
        "ambition_penalty": driver_result.get("ambition_penalty"),
    }


def driver_entry_context(state, driver) -> dict[str, Any]:
    """Return the current car-entry identity for a driver."""
    entry = state.entry_for_driver(driver.id)
    return {
        "entry_id": entry.id if entry else getattr(driver, "entry_id", None),
        "car_number": entry.car_number if entry else None,
    }


def simulate_world_season(
    world,
    seed: int | None = None,
    race_seed_factory: Callable[[Any], int] | None = None,
    on_race_complete: Callable[[Any, int], None] | None = None,
) -> None:
    """Run the current season through the public race and season engines."""
    rng = random.Random(seed)
    for state in world.series_states.values():
        while state.race_index < len(state.schedule):
            track = state.current_track()
            if track is None:
                state.race_index += 1
                continue
            race_seed = (
                race_seed_factory(state)
                if race_seed_factory is not None
                else rng.randrange(10_000_000_000)
            )
            apply_race_result(state, simulate_race(state, track, seed=race_seed))
            if on_race_complete is not None:
                on_race_complete(state, race_seed)
        assign_final_standings_positions(state)


def simulate_seeded_world_season(world, sim_seed: int, season_index: int) -> None:
    """Use the same per-race seeds for both free-agent analysis views."""
    simulate_world_season(
        world,
        race_seed_factory=lambda state: stable_seed(
            sim_seed, season_index, state.series_id, state.year, state.race_index
        ),
    )


def team_name(team) -> str | None:
    if team is None:
        return None
    return team.organization or team.name


def find_driver(world, driver_id: str):
    for series_id, state in world.series_states.items():
        if driver_id in state.drivers:
            return series_id, state, state.drivers[driver_id]
    return None, None, None


def build_re_sign_map(summary: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}

    for series_summary in summary.get("series", {}).values():
        for row in series_summary.get("re_signings", []):
            driver_id = row.get("driver_id")
            if driver_id:
                out[driver_id] = row

    return out


def build_expired_map(summary: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}

    for series_summary in summary.get("series", {}).values():
        for row in series_summary.get("expired_contracts", []):
            driver_id = row.get("driver_id")
            if driver_id:
                out[driver_id] = row

    return out


def build_global_signing_map(summary: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}

    for row in summary.get("global_signings", []):
        driver_id = row.get("driver_id")
        if driver_id:
            out[driver_id] = row

    return out
