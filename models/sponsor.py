from __future__ import annotations
from dataclasses import dataclass, field

@dataclass
class Sponsor:
    id: str
    name: str

    tier: str                   #primary 20-36, major 10-20, associate 1-10
    budget_per_race: float

    min_races: int
    target_races: int
    max_races: int

    loyalty: float              #0.0-1.0
    performance_bias: float     #wants results
    market_bias: float          #wants popular driver

    team_affinity: list[str] = field(default_factory=list)
    driver_affinity: list[str] = field(default_factory=list)

    priority: int = 0
    exclusive_affinity: bool = False
    spread_preference: str = "balanced"