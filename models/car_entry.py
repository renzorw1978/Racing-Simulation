from __future__ import annotations

from dataclasses import dataclass


@dataclass
class CarEntry:
    """A persistent car/seat belonging to a team organization.

    Car numbers belong to entries, not drivers.  Cup entries may be linked to
    a charter; entries in the lower series intentionally leave ``charter_id``
    unset.
    """

    id: str
    series_id: str
    team_id: str
    car_number: str
    driver_id: str | None = None
    charter_id: str | None = None
    active: bool = True

