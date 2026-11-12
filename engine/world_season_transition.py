#season transition in the world

from __future__ import annotations

from engine.season_transition import build_season_summary

def build_world_season_summary(world) -> dict:
    return {
        "year": world.year,
        "series": {
            series_id: build_season_summary(state)
            for series_id, state in world.series_states.items()
        }
    }