"""Optional elimination postseason, independent of the 2026 Chase."""

REGULAR_BONUSES = [15, 10, 8, 7, 6, 5, 4, 3, 2, 1]
PLAYOFF_CONFIG = {
    "cup": {"races": 10, "field_size": 16, "fields": [16, 12, 8, 4]},
    "oreilly": {"races": 7, "field_size": 12, "fields": [12, 8, 4]},
    "trucks": {"races": 7, "field_size": 10, "fields": [10, 8, 4]},
}


def enabled(state):
    return getattr(state, "championship_format", "full_season") == "playoffs" and state.series_id in PLAYOFF_CONFIG


def data(state):
    if not hasattr(state, "playoff_data"):
        state.playoff_data = {}
    return state.playoff_data


def bonus_breakdown(state, did):
    p = data(state)
    return (p.get("stage_bonus", {}).get(did, 0),
            p.get("win_bonus", {}).get(did, 0),
            p.get("regular_bonus", {}).get(did, 0))


def bonus_points(state, did):
    return sum(bonus_breakdown(state, did))


def points_order(state, ids):
    # Best finishes break points ties, then the stable driver ID.
    def finishes(did):
        return tuple(sorted(rec["order"].index(did) + 1 for rec in state.race_history if did in rec.get("order", [])))
    return sorted(ids, key=lambda did: (-state.drivers[did].points,
                  finishes(did), did))


def qualifying_order(state):
    eligible = points_order(state, state.active_driver_ids())
    if not eligible:
        return []
    # Regular-season champion is guaranteed a berth; excess winners are ranked
    # by wins then points. Remaining berths go to the points standings.
    winners = sorted((did for did in eligible[1:] if state.drivers[did].wins),
                     key=lambda did: (-state.drivers[did].wins, eligible.index(did)))
    return [eligible[0]] + winners + [did for did in eligible[1:] if did not in winners]


def status(state, did):
    p = data(state)
    if p.get("finished") and did in p.get("finalists", []):
        return "Champion" if did == p["finalists"][0] else "Finalist"
    if p.get("active"):
        if did in p.get("round_winners", []):
            return "Advanced (win)"
        if did in p["contenders"]:
            return "Championship 4" if p["round"] == len(PLAYOFF_CONFIG[state.series_id]["fields"]) - 1 else "In playoffs"
        return "Eliminated" if did in p["field"] else "Out"
    projected = qualifying_order(state)[:PLAYOFF_CONFIG[state.series_id]["field_size"]]
    return ("In on wins" if state.drivers[did].wins else "In on points") if did in projected else "Below cutoff"


def round_label(state):
    p = data(state)
    if p.get("finished"):
        return "Playoffs complete"
    if not p.get("active"):
        return "Regular season"
    size = PLAYOFF_CONFIG[state.series_id]["fields"][p["round"]]
    return "Championship 4" if size == 4 else f"Round of {size} · race {p['round_races'] + 1} of 3"


def round_order(state):
    """Advancement order: round winners, then points and best round finishes."""
    p = data(state)
    return sorted(p["contenders"], key=lambda did: (did not in p.get("round_winners", []),
                  -state.drivers[did].points,
                  tuple(sorted(p.get("round_finishes", {}).get(did, []))), did))


def championship_order(state):
    p = data(state)
    if not p.get("active"):
        return points_order(state, state.drivers)
    front = p.get("finalists") if p.get("finished") else round_order(state)
    eliminated = points_order(state, [did for did in p["field"] if did not in front])
    outside = points_order(state, [did for did in state.drivers if did not in p["field"]])
    return front + eliminated + outside


def process_race(state, result):
    """Called after race points and schedule advancement, including the cutoff race."""
    p = data(state)
    cfg = PLAYOFF_CONFIG[state.series_id]
    final_round = p.get("active") and p["round"] == len(cfg["fields"]) - 1
    finalists = p.get("contenders", []) if final_round else []
    stage_winners = [s[0] for s in result.stage_orders[:-1] if s] if state.stage_racing else []
    for key, winners, award in [("stage_bonus", stage_winners, 1),
                                ("win_bonus", result.order[:1], 5)]:
        bucket = p.setdefault(key, {})
        for did in winners:
            if did not in finalists:
                bucket[did] = bucket.get(did, 0) + award

    if not p.get("active"):
        remaining = sum(t is not None for t in state.schedule[state.race_index:])
        if remaining > cfg["races"]:
            return
        regular_order = points_order(state, state.active_driver_ids())
        p["regular_bonus"] = dict(zip(regular_order, REGULAR_BONUSES))
        field = qualifying_order(state)[:cfg["field_size"]]
        p.update(active=True, field=field, contenders=field[:], round=0,
                 round_races=0, round_winners=[], round_finishes={},
                 eliminated_points={did: 2000 + bonus_points(state, did) for did in field})
        for did in field:
            state.drivers[did].points = 2000 + bonus_points(state, did)
        return

    for did in p["field"]:
        p["eliminated_points"][did] += state.race_history[-1]["pts_breakdown"].get(did, {}).get("earned", 0)
        if did not in p["contenders"]:
            # Eliminated drivers retain the opening reset plus every playoff
            # race's points, irrespective of which round eliminated them.
            state.drivers[did].points = p["eliminated_points"][did]
    if final_round:
        p["finalists"] = sorted(finalists, key=lambda did: result.order.index(did) if did in result.order else len(result.order))
        p["finished"] = True
        return
    for did in p["contenders"]:
        p["round_finishes"].setdefault(did, []).append(result.order.index(did) + 1 if did in result.order else len(state.drivers) + 1)
    winner = result.order[0] if result.order else None
    if winner in p["contenders"] and winner not in p["round_winners"]:
        p["round_winners"].append(winner)
    p["round_races"] += 1
    if p["round_races"] < 3:
        return
    next_size = cfg["fields"][p["round"] + 1]
    ranked = round_order(state)
    p["contenders"] = ranked[:next_size]
    p["round"] += 1
    p.update(round_races=0, round_winners=[], round_finishes={})
    final_round = p["round"] == len(cfg["fields"]) - 1
    base = 5000 if final_round else (4000 if next_size == 8 else 3000)
    for did in p["field"]:
        state.drivers[did].points = (base + (0 if final_round else bonus_points(state, did))
                                    if did in p["contenders"] else p["eliminated_points"][did])
