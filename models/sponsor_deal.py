from __future__ import annotations
from dataclasses import dataclass, field

@dataclass
class SponsorDeal:
    sponsor_id: str
    team_id: str
    driver_id: str | None

    races: int
    rounds: list[int] = field(default_factory=list)

    money_per_race: float = 0.0

    start_year: int = 0
    end_year: int = 0

    loyalty_modifier: float = 0.0