#season_state
"""
One place to hold everything:
current week/race index, schedule
standings, driver stats, team stats
contracts, free agents, injuries
finances, morale, storylines/news feed
This becomes the object you save/load.
"""

from __future__ import annotations
from dataclasses import dataclass, field

from .driver import Driver
from .team import Team
from .track import Track
from .sponsor import Sponsor
from .charter import Charter
from .car_entry import CarEntry


def _entry_number_key(entry: CarEntry) -> tuple[int, int | str, str]:
    number = str(entry.car_number).strip()
    if number.isdigit():
        return (0, int(number), entry.id)
    return (1, number, entry.id)

@dataclass
class SeasonState:
    #worldstate for save file
    year: int
    series_id: str = "cup"
    series_name: str = "Cup Series"
    series_rank: int = 1   #1=cup, 2=oreilly, 3=trucks, 4=arca
    race_index: int = 0

    #collections
    drivers: dict[str, Driver] = field(default_factory=dict)
    teams: dict[str, Team] = field(default_factory=dict)
    schedule: list[Track | None] = field(default_factory=list)
    charters: dict[str, Charter] = field(default_factory=dict)
    entries: dict[str, CarEntry] = field(default_factory=dict)

    last_race_results: list[str] = field(default_factory=list)

    phase: str = "season"
    race_history: list[dict[str, any]] = field(default_factory=list)
    last_offseason_summary: dict | None = None
    past_seasons: list[dict] = field(default_factory=list)

    sponsors: dict[str, Sponsor] = field(default_factory=dict)
    prize_money_awarded_year: int | None = None
    team_development_reference: dict[str, float] = field(default_factory=dict)
    economy_enabled: bool = True
    stage_racing: bool = True
    finish_points: list[int] | None = None
    stage_points: list[int] | None = None
    race_profile: dict | None = None

    def disable_economy(self) -> None:
        """Single-season saves only track competition, including older saves."""
        self.economy_enabled = False
        self.sponsors.clear()
        for driver in self.drivers.values():
            driver.race_sponsors.clear()
        for team in self.teams.values():
            team.sponsor_deals.clear()
            team.base_budget = 0
            team.current_budget = 0
            team.season_operating_costs = 0

    # Championship format. ARCA always remains full-season.
    championship_format: str = "full_season"
    chase_active: bool = False
    chase_driver_ids: list[str] = field(default_factory=list)
    chase_pre_reset_points: dict[str, int] = field(default_factory=dict)
    playoff_data: dict = field(default_factory=dict)

    def current_track(self):
        if 0 <= self.race_index < len(self.schedule):
            return self.schedule[self.race_index]
        return None
        
    def add_driver(self, driver: Driver) -> None:
        driver.series_id = self.series_id
        self.drivers[driver.id] = driver

    def remove_driver(self, driver_id: str) -> Driver | None:
        driver = self.drivers.get(driver_id)
        if driver is None:
            return None
        
        self.release_driver(driver_id)
        self.drivers.pop(driver_id, None)
        return driver
    def add_team(self, team: Team) -> None:
        team.series_id = self.series_id
        self.teams[team.id] = team

    def add_entry(self, entry: CarEntry) -> None:
        if entry.team_id not in self.teams:
            raise ValueError(f"Unknown team for entry {entry.id}: {entry.team_id}")
        if entry.series_id != self.series_id:
            entry.series_id = self.series_id
        if self.series_id != "cup":
            entry.charter_id = None
        self.entries[entry.id] = entry

        if entry.driver_id and entry.driver_id in self.drivers:
            driver = self.drivers[entry.driver_id]
            driver.entry_id = entry.id
            driver.team_id = entry.team_id

    def entries_for_team(self, team_id: str, active_only: bool = True) -> list[CarEntry]:
        return [
            entry for entry in self.entries.values()
            if entry.team_id == team_id and (entry.active or not active_only)
        ]

    def entry_for_driver(self, driver_id: str) -> CarEntry | None:
        driver = self.drivers.get(driver_id)
        if driver and driver.entry_id:
            entry = self.entries.get(driver.entry_id)
            if entry is not None:
                return entry
        return next((e for e in self.entries.values() if e.driver_id == driver_id), None)

    def release_driver(self, driver_id: str) -> None:
        driver = self.drivers.get(driver_id)
        if driver is None:
            return
        if driver.team_id and driver.team_id in self.teams:
            self.teams[driver.team_id].remove_driver(driver_id)
        entry = self.entry_for_driver(driver_id)
        if entry is not None:
            entry.driver_id = None
        driver.team_id = None
        driver.entry_id = None

    def assign_driver_to_team(self, driver_id: str, team_id: str) -> CarEntry:
        driver = self.drivers[driver_id]
        team = self.teams[team_id]
        current_entry = self.entry_for_driver(driver_id)
        if current_entry is not None and current_entry.team_id == team_id:
            return current_entry
        open_entries = [e for e in self.entries_for_team(team_id) if e.driver_id is None]
        if not open_entries and len(self.entries_for_team(team_id)) < team.seat_count:
            index = len(self.entries_for_team(team_id)) + 1
            number = str(team.car_number) if index == 1 else f"TBD-{index}"
            entry = CarEntry(
                id=f"{team.id}_entry_{index}",
                series_id=self.series_id,
                team_id=team.id,
                car_number=number,
            )
            self.add_entry(entry)
            open_entries = [entry]
        if not open_entries:
            raise ValueError(f"Team {team_id} has no open car entry")

        self.release_driver(driver_id)
        entry = sorted(open_entries, key=_entry_number_key)[0]
        entry.driver_id = driver.id
        driver.entry_id = entry.id
        team.add_driver(driver)
        return entry

    def assign_charter_to_team(self, charter_id: str, team_id: str) -> CarEntry | None:
        """Move a Cup charter link to one of the controlling team's entries."""
        if self.series_id != "cup" or not team_id:
            return None
        for entry in self.entries.values():
            if entry.charter_id == charter_id:
                entry.charter_id = None
        candidates = [
            entry for entry in self.entries_for_team(team_id)
            if entry.charter_id is None
        ]
        if not candidates:
            return None
        entry = sorted(candidates, key=_entry_number_key)[0]
        entry.charter_id = charter_id
        return entry

    def sync_charter_entries(self) -> None:
        """Reconcile Cup charter control with entry links after loading/transactions."""
        if self.series_id != "cup":
            for entry in self.entries.values():
                entry.charter_id = None
            return

        valid_ids = set(self.charters)
        seen: set[str] = set()
        for entry in self.entries.values():
            charter = self.charters.get(entry.charter_id) if entry.charter_id else None
            if (
                charter is None
                or entry.charter_id in seen
                or charter.controlled_by_team_id() != entry.team_id
            ):
                entry.charter_id = None
            else:
                seen.add(entry.charter_id)

        for charter in sorted(self.charters.values(), key=lambda c: (c.charter_number, c.id)):
            if charter.id not in seen and charter.id in valid_ids:
                entry = self.assign_charter_to_team(charter.id, charter.controlled_by_team_id())
                if entry is not None:
                    seen.add(charter.id)

    def car_number_for_driver(self, driver_id: str) -> str | None:
        entry = self.entry_for_driver(driver_id)
        return entry.car_number if entry else None

    def charter_for_driver(self, driver_id: str) -> Charter | None:
        entry = self.entry_for_driver(driver_id)
        if entry is None or entry.charter_id is None:
            return None
        return self.charters.get(entry.charter_id)

    def add_sponsor(self, sponsor: Sponsor) -> None:
        self.sponsors[sponsor.id] = sponsor

    def add_charter(self, charter: Charter) -> None:
        # Older charter data used IDs such as ``t6``.  Team IDs gained a
        # series prefix when multi-series support was added (``cup_t6``).
        # Resolve those legacy references here so both old saves and CSV data
        # continue to work.
        for attribute in ("owner_team_id", "leased_to_team_id"):
            team_id = getattr(charter, attribute)
            if team_id is None or team_id in self.teams:
                continue

            series_team_id = f"{self.series_id}_{team_id}"
            if series_team_id in self.teams:
                setattr(charter, attribute, series_team_id)

        self.charters[charter.id] = charter
        existing_entry = next(
            (entry for entry in self.entries.values() if entry.charter_id == charter.id),
            None,
        )
        if existing_entry is None and self.series_id == "cup":
            self.assign_charter_to_team(charter.id, charter.controlled_by_team_id())
    
    def set_schedule(self, tracks: list[Track]) -> None:
        self.schedule = tracks
        self.race_index = 0
    
    def active_drivers(self):
        return [
            d for d in self.drivers.values()
            if d.team_id is not None and d.team_id in self.teams
        ]
    
    def active_driver_ids(self):
        return [
            d.id for d in self.drivers.values()
            if d.team_id is not None and d.team_id in self.teams
        ]

    def free_agents(self):
        return [
            d for d in self.drivers.values() if d.team_id is None
        ]

    def owned_charters(self, team_id: str):
        return [c for c in self.charters.values() if c.owner_team_id == team_id]

    def controlled_charters(self, team_id: str):
        return [c for c in self.charters.values() if c.controlled_by_team_id() == team_id]
    
    def available_charter_slots(self, team_id: str) -> int:
        """Return how many additional charters the team's current seats can use."""
        if self.series_id != "cup":
            return 0
        team = self.teams.get(team_id)
        if team is None:
            return 0
        return max(0, team.seat_count - len(self.controlled_charters(team_id)))

    # Keep the original misspelling as an alias for old callers and saves.
    def avaliable_charter_slots(self, team_id: str) -> int:
        return self.available_charter_slots(team_id)

    def unchartered_seat_count(self, team_id: str) -> int:
        """Return the number of team seats that do not control a charter."""
        return self.available_charter_slots(team_id)
    
    def charter_count(self, team_id: str) -> int:
        return len(self.owned_charters(team_id))
    
