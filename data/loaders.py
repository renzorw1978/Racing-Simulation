import csv
import json

from models.driver import Driver
from models.team import Team
from models.track import Track
from models.season_state import SeasonState
from models.sponsor import Sponsor
from models.charter import Charter
from models.car_entry import CarEntry
from engine.sponsors import initialize_sponsors_for_new_league
from engine.finances import series_budget_multiplier

def _split_affinity(value: str) -> list[str]:
    #converts 'a;b;c' to ['a','b','c']
    if not value or not value.strip():
        return []
    return [x.strip() for x in value.split(";") if x.strip()]

def _parse_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "y"}

def _load_json(path: str):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)
    
def load_tracks(tracks_json_path: str) -> dict[str, Track]:
    data = _load_json(tracks_json_path)
    tracks: dict[str, Track] = {}
    for t in data:
        tr = Track(
            id=t["id"],
            name=t["name"],
            track_type=t["track_type"],
            chaos=float(t.get("chaos", 0.35)),
            reliability_mult=float(t.get("reliability_mult", 1.0)),
        )
        tracks[tr.id] = tr
    return tracks
    
def load_schedule(schedule_json_path: str, tracks_by_id: dict[str, Track]) -> tuple[int, list[Track]]:
    data = _load_json(schedule_json_path)
    year = int(data.get("year", 2026))
    races = data["races"]

    schedule: list[Track] = []
    for r in races:
        tid = r["track_id"]
        if tid is None:
            schedule.append(None)
        else:
            schedule.append(tracks_by_id[tid])

    return year, schedule

def load_sponsors_from_csv(sponsor_csv_path: str) -> dict[str, Sponsor]:
    sponsors: dict[str, Sponsor] = {}

    with open(sponsor_csv_path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        
        for row in reader:
            sponsor = Sponsor(
                id=row["sponsor_id"],
                name=row["name"],
                tier=row["tier"],
                budget_per_race=float(row["budget_per_race"]),
                max_races=int(row["max_races"]),
                target_races=int(row["target_races"]),
                min_races=int(row["min_races"]),
                loyalty=float(row["loyalty"]),
                performance_bias=float(row["performance_bias"]),
                market_bias=float(row["market_bias"]),
                priority=int(row["priority"]),
                exclusive_affinity=_parse_bool(row.get("exclusive_affinity", False)),
                spread_preference=(row.get("spread_preference") or "balanced").strip().lower(),
                team_affinity=_split_affinity(row.get("team_affinity", "")),
                driver_affinity=_split_affinity(row.get("driver_affinity", "")),
            )
            sponsors[sponsor.id] = sponsor

    return sponsors

def load_charters_from_csv(charters_csv_path: str) -> dict[str, Charter]:
    charters: dict[str, Charter] = {}

    with open(charters_csv_path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        
        for row in reader:
            charter = Charter(
                id=row["charter_id"],
                owner_team_id=(row.get("owner_team_id") or "").strip() or None,
                charter_number=int(row.get("charter_number", 0) or 0),
                value=float(row.get("value", 20_000_000) or 20_000_000),
                leased_to_team_id=(row.get("leased_to_team_id") or "").strip() or None,
                lease_start_year=int(row["lease_start_year"]) if row.get("lease_start_year") else None,
                lease_end_year=int(row["lease_end_year"]) if row.get("lease_end_year") else None,
            )
            charters[charter.id] = charter

    return charters

def load_roster_from_csv(
    roster_csv_path: str,
) -> tuple[dict[str, Driver], dict[str, Team], dict[str, CarEntry]]:
    drivers: dict[str, Driver] = {}
    teams: dict[str, Team] = {}
    entries: dict[str, CarEntry] = {}

    with open(roster_csv_path, "r", encoding="cp1252", newline="") as f:
        reader = csv.DictReader(f)
        required = {
            "driver_id","first_name","last_name",
            "intermediate","short_intermediate","short",
            "road","speedway","super",
            "consistency","aggression","clutch","age",
            "potential","peak_age_start","peak_age_end",
            "dev_rate","contract_years"
        }
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"roster.csv missing columns: {sorted(missing)}")
        
        for row in reader:
            d = Driver(
                id=row["driver_id"],
                first_name=row["first_name"],
                last_name=row["last_name"],
                ratings={
                    "intermediate": int(row["intermediate"]),
                    "short_intermediate": int(row["short_intermediate"]),
                    "short": int(row["short"]),
                    "road": int(row["road"]),
                    "speedway": int(row["speedway"]),
                    "super": int(row["super"]),
                },
                consistency=int(row["consistency"]),
                aggression=int(row["aggression"]),
                clutch=int(row["clutch"]),
                age=int(row["age"]),
                potential=int(row["potential"]),
                dev_rate=int(row["dev_rate"]),
                peak_age_start=int(row["peak_age_start"]),
                peak_age_end=int(row["peak_age_end"]),
                contract_years=int(row.get("contract_years", 0) or 0)
            )

            d.marketability = int(row.get("marketability", 50) or 50)
            d.fan_popularity = int(row.get("fan_popularity", 50) or 50)
            d.brand_fit = int(row.get("brand_fit", 50) or 50)

            drivers[d.id] = d

            team_id = row["team_id"]

            if not team_id:
                d.team_id = None
                d.contract_years = 0
                continue

            if team_id not in teams:
                teams[team_id] = Team(
                    id=team_id,
                    name=row["team_name"],
                    organization=row.get("organization"),
                    car_number=row.get("car_number"),
                    equipment=int(row["equipment"]),
                    reliability=int(row["reliability"]),
                )

            teams[team_id].add_driver(d)
            car_number = str(row.get("car_number") or "").strip()
            entry_id = f"{team_id}_entry_{car_number}"
            if entry_id in entries:
                entry_id = f"{entry_id}_{len(entries) + 1}"
            d.entry_id = entry_id
            entries[entry_id] = CarEntry(
                id=entry_id,
                series_id=team_id.split("_", 1)[0],
                team_id=team_id,
                car_number=car_number,
                driver_id=d.id,
            )
    
    for team in teams.values():
        team.seat_count = len(team.drivers)
    
    return drivers, teams, entries

def load_league(
    tracks_json: str,
    schedule_json: str,
    roster_csv: str,
    sponsor_csv: str,
    charters_csv: str,
    series_id: str = "cup",
    series_name: str = "Cup Series",
    series_rank: int = 1,
    economy_enabled: bool = True,
) -> SeasonState:
    tracks_by_id = load_tracks(tracks_json)
    year, schedule = load_schedule(schedule_json, tracks_by_id)
    drivers, teams, entries = load_roster_from_csv(roster_csv)
    sponsors = load_sponsors_from_csv(sponsor_csv) if economy_enabled else {}
    if charters_csv is not None:
        charters = load_charters_from_csv(charters_csv)

    state = SeasonState(
        year=year,
        series_id=series_id,
        series_name=series_name,
        series_rank=series_rank,
    )
    for d in drivers.values():
        state.add_driver(d)
    for t in teams.values():
        state.add_team(t)
        scale = series_budget_multiplier(series_id)
        t.base_budget = int(round(t.base_budget * scale))
        t.current_budget = int(round(t.current_budget * scale))
    for entry in entries.values():
        state.add_entry(entry)
    for s in sponsors.values():
        state.add_sponsor(s)
    if charters_csv is not None:
        for c in charters.values():
            # Normalize legacy IDs (``t6``) to multi-series IDs (``cup_t6``).
            if c.owner_team_id not in state.teams:
                prefixed_owner = f"{series_id}_{c.owner_team_id}"
                if prefixed_owner in state.teams:
                    c.owner_team_id = prefixed_owner
            if c.leased_to_team_id and c.leased_to_team_id not in state.teams:
                prefixed_lessee = f"{series_id}_{c.leased_to_team_id}"
                if prefixed_lessee in state.teams:
                    c.leased_to_team_id = prefixed_lessee
            state.add_charter(c)
    state.sync_charter_entries()
    
    state.set_schedule(schedule)
    if economy_enabled:
        initialize_sponsors_for_new_league(state)
    else:
        state.disable_economy()
    return state
