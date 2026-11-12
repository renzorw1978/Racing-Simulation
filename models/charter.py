from __future__ import annotations
from dataclasses import dataclass, field

@dataclass
class Charter:
    id: str
    owner_team_id: str | None
    charter_number: int = 0
    value: int = 30_000_000

    leased_to_team_id: str | None = None
    lease_start_year: int | None = None
    lease_end_year: int | None = None

    history: list[dict] = field(default_factory=list)

    def controlled_by_team_id(self) -> str | None:
        return self.leased_to_team_id or self.owner_team_id
    
    def is_leased(self, year: int | None = None) -> bool:
        if self.leased_to_team_id is None:
            return False
        if year is None:
            return True
        if self.lease_start_year is None or self.lease_end_year is None:
            return True
        return self.lease_start_year <= year <= self.lease_end_year
    