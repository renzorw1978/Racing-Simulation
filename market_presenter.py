"""Framework-independent driver market presentation data."""
from engine.manager_offseason import eligible_free_agents, free_agent_interest


def rating_grade(value):
    for threshold, grade in [(97, "A+"), (93, "A"), (90, "A-"), (87, "B+"),
                             (83, "B"), (80, "B-"), (77, "C+"), (73, "C"),
                             (70, "C-"), (67, "D+"), (63, "D"), (60, "D-")]:
        if value >= threshold:
            return grade
    return "F"


def market_rows(world, team_id, years=1):
    """Keep this offseason's original pool visible even after drivers sign."""
    pending = world.pending_expansion_offseason or {}
    summary = world.last_world_offseason_summary or {}
    context = pending.get("free_agent_context", summary.get("free_agent_context", {}))
    available = {d.id for _, _, d in eligible_free_agents(world, "")}
    pool = available | set(context)
    offered = {o["driver_id"] for o in pending.get("player_offers", [])}
    rows = []
    for series, state in world.series_states.items():
        for driver in state.drivers.values():
            if driver.id not in pool:
                continue
            origin = context.get(driver.id, {})
            team = state.teams.get(driver.team_id)
            signed = driver.id not in available
            chance = free_agent_interest(world, team_id, driver.id, years)["likelihood"] if not signed else 0
            if not signed and world.phase == "offseason_complete":
                chance = 100
            grades = {key.replace("_", " ").title(): rating_grade(value)
                      for key, value in driver.ratings.items()}
            grades.update({key.title(): rating_grade(getattr(driver, key))
                           for key in ("consistency", "aggression", "clutch")})
            destination = (team.organization or team.name) if team else "Unavailable"
            rows.append({
                "id": driver.id, "name": f"{driver.first_name} {driver.last_name}",
                "age": driver.age, "series": series.title(), "stars": rating_stars(driver.overall()),
                "grades": grades, "potential": "?", "chance": chance, "signed": signed,
                "status": f"Signed · {destination}" if signed else ("Offer pending" if driver.id in offered else "Free agent"),
                "previous": origin.get("team_name") or "Independent / rookie",
                "finish": f"P{origin['final_position']}" if origin.get("final_position") else "—",
                "wins": origin.get("wins", driver.wins),
            })
    return sorted(rows, key=lambda r: (r["signed"], -r["stars"].count("★"), r["name"]))




def rating_stars(value):
    """Use the same five-star buckets as free agency."""
    count = max(1, min(5, int(float(value) / 20 + .5)))
    return "★" * count + "☆" * (5 - count)


def display_rating(value, field, mode):
    """Format rating fields only; statistics, money and engine values stay intact."""
    if mode == "manager" and field.lower().replace("_", " ").strip() == "potential":
        return "?"
    if mode != "manager" and field.lower().replace("_", " ").strip() in {"overall", "old ovr", "new ovr", "ovr", "avg driver rating"} and isinstance(value, (int, float)) and not isinstance(value, bool):
        return round(value)
    if mode != "manager" or not isinstance(value, (int, float)) or isinstance(value, bool):
        return value
    key = field.lower().replace("_", " ").strip()
    if key in {"overall", "old ovr", "new ovr", "ovr", "avg driver rating"}:
        return rating_stars(value)
    if key in {"intermediate", "short intermediate", "short", "short track", "road", "road course",
               "super", "speedway", "superspeedway", "consistency", "aggression", "clutch",
               "potential", "equipment", "reliability", "pit crew"}:
        return rating_grade(value)
    if key in {"delta", "equipment change", "reliability change", "pit crew change"}:
        return "Improved" if value > 0 else "Declined" if value < 0 else "Unchanged"
    return value


def rating_sort_value(value):
    if isinstance(value, str):
        if "★" in value:
            return value.count("★")
        grades = ["F", "D-", "D", "D+", "C-", "C", "C+", "B-", "B", "B+", "A-", "A", "A+"]
        if value in grades:
            return grades.index(value)
    return value if value is not None else ""
