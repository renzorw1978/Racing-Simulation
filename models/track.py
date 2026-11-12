#track
"""
Track metadata:
type (intermediate, short, road, super)
chaos factor, DNF multiplier, pass difficulty, tire wear
Race parameters templates:
number of stages (if you care), length, points scheme overrides
"""

from __future__ import annotations
from dataclasses import dataclass

@dataclass(frozen=True)
class Track:
    #track metadata and randomness

    id: str
    name: str

    track_type: str

    #higher more randomness (0-1)
    chaos: float = 0.35

    #liklihood on mechanichal DNFs (1 normal, >1 more failure)
    reliability_mult: float = 1.0

    stage_count: int = 3
