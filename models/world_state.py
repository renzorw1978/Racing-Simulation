#world for the entire series
from __future__ import annotations
from dataclasses import dataclass, field

from models.season_state import SeasonState

@dataclass
class WorldState:
    year: int
    series_states: dict[str, SeasonState] = field(default_factory=dict)
    phase: str = "season"   #season, season_complete, offseason

    # A sandbox save has no controlled team. Manager saves keep the selected
    # team at world level so the UI can follow it throughout the career.
    game_mode: str = "sandbox"
    player_team_id: str | None = None
    player_created_team_id: str | None = None
    pending_expansion_offseason: dict | None = None

    last_world_offseason_summary: dict | None = None
    past_world_seasons: list[dict] = field(default_factory=list)

    def add_series(self, series_id: str, state: SeasonState) -> None:
        self.series_states[series_id] = state

    def get_series(self, series_id: str) -> SeasonState:
        return self.series_states[series_id]
    
    def all_series_complete(self) -> bool:
        return all(s.race_index >= len(s.schedule) for s in self.series_states.values())

    def find_team(self, team_id: str | None):
        """Return (series_id, state, team) for a team in the world."""
        if not team_id:
            return None

        for series_id, state in self.series_states.items():
            team = state.teams.get(team_id)
            if team is not None:
                return series_id, state, team
        return None
    
    
