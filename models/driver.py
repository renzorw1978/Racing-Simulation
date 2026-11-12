#driver
"""
Driver identity + attributes:
ratings (oval, road, short, super, consistency, aggression, tire_mgmt, etc.)
age, potential, development curve
current form/confidence, morale
injury status, discipline

Helper methods:
skill_for(track) → weighted rating for a track type
update_form(event) (small adjustments only)
"""

from __future__ import annotations
from dataclasses import dataclass, field

@dataclass
class Driver:
    #driver data, ratings 0-100
    id: str
    first_name: str
    last_name: str

    #core ratings
    ratings: dict[str, int] #keys are intermediate, short track
    consistency: int
    aggression: int
    clutch: int
#    qualifying: int

    #attributes
    age: int
    potential: int
    peak_age_start: int
    peak_age_end: int
    dev_rate: int #1, 2, 3, 4

    #contract stuff
    contract_years: int = 1
    team_id: str | None = None
    entry_id: str | None = None

    #career/season stats
    points: int = 0
    wins: int = 0
    starts: int = 0
    top5: int = 0
    top10: int = 0
    finish_pos_sum: int = 0
    finish_history: list[int] = field(default_factory=list)
    final_standings_pos: int | None = None
    dnf_count: int = 0

    #stuff if i wanna include
    form: float = 0.0       #momentum -10..+10
    morale: float = 0.0     #happiness -10..+10

    marketability: int = 50
    fan_popularity: int = 50
    brand_fit: int = 50

    race_sponsors: dict[int, str] = field(default_factory=dict)

    series_id: str | None = None
    career_level: int = 4   #cup, oreilly, truck, arca
    is_prospect: bool = False

    owner_team_id: str | None = None

    # Keep visible ratings integral while carrying development between seasons.
    development_progress: dict[str, float] = field(default_factory=dict)
    clutch_potential: int | None = None

    def apply_rating_development(self, key: str, delta: float, ceiling: int = 99) -> None:
        current = self.ratings[key] if key in self.ratings else getattr(self, key)
        # A new ceiling never lowers an existing rating.
        upper = max(current, min(99, ceiling)) if delta > 0 else 99
        value = current + self.development_progress.get(key, 0.0) + delta
        value = max(40.0, min(float(upper), value))
        visible = int(round(value))
        self.development_progress[key] = value - visible
        if key in self.ratings:
            self.ratings[key] = visible
        else:
            setattr(self, key, visible)

    @property
    def avg_finish(self) -> float:
        return self.finish_pos_sum / self.starts if self.starts > 0 else 0.0

    def rating_for(self, track_type: str) -> int:
        #rating based on track type
        return int(self.ratings.get(track_type, 50))
    
    def overall(self) -> float:
        return (min(
                (self.ratings.get("intermediate", 40) * 0.25
                + self.ratings.get("short_intermediate", 40) * 0.12
                + self.ratings.get("short", 40) * 0.25
                + self.ratings.get("road", 40) * 0.12
                + self.ratings.get("superspeedway", 40) * 0.12
                + self.ratings.get("super", 40) * 0.12
                + self.consistency * 0.12), 99
            )
        )
    
    def reset_season_stats(self) -> None:
        self.points = 0
        self.wins = 0
        self.starts = 0
        self.top5 = 0
        self.top10 = 0
        self.finish_pos_sum = 0
        self.dnf_count = 0

    def clamp_ratings(self) -> None:
        for key in self.ratings:
            self.ratings[key] = max(40, min(99, int(round(self.ratings[key]))))

        self.consistency = max(40, min(99, int(round(self.consistency))))
        self.aggression = max(40, min(99, int(round(self.aggression))))
        self.clutch = max(40, min(99, int(round(self.clutch))))
