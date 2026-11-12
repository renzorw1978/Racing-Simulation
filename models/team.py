#team
"""
Team/car identity + resources:
equipment rating, pit crew rating, budget
“department” strengths (aero/engine/strategy/reliability)
Roster / seats:
list of drivers in seats, affiliates/reserves

Helper methods:
team_strength_for(track) (optional)
budget adjustments from sponsors/prize money
"""

from __future__ import annotations
from dataclasses import dataclass, field

from .driver import Driver

@dataclass
class Team:
    #team/car data
    id: str
    name: str               #team_name number
    organization: str      #team_name
    # Kept for old saves and callers. CarEntry.car_number is canonical.
    car_number: str

    equipment: int          #pace from car
    reliability: int        #dnfs/mechanical risk
    pit_crew: int = 50

    seat_count: int = 1
    drivers: list[Driver] = field(default_factory=list)

    base_budget: int = 15_000_000
    current_budget: int = 15_000_000
    season_operating_costs: int = 0
    sponsor_deals: list = field(default_factory=list)
    
    series_id: str = "cup"
    
    def add_driver(self, driver: Driver) -> None:
        self.drivers.append(driver)
        driver.team_id = self.id

    def remove_driver(self, driver_id: str) -> None:
        self.drivers = [d for d in self.drivers if d.id != driver_id]
