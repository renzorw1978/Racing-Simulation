"""Read models for the Flask screens."""
from engine.career_history import clean_world_history, resolve_driver, driver_career, all_time_leaderboard, LEADERBOARD_STATS
from engine import playoffs
from engine.season import standings_order, standings_movement, postseason_config
from engine.finances import projected_end_season_budget
from engine.news import generate_news_feed
from engine.team_management import UPGRADES, upgrade_cost
from engine.manager_offseason import eligible_free_agents, driver_signing_cost, free_agent_interest, sponsor_offers, car_purchase_cost
from market_presenter import market_rows, rating_stars
from game_service import driver_season_results_table, build_season_results_rows


def driver_name(driver):
    return f"{driver.first_name} {driver.last_name}"


def standings_rows(state, ids=None):
    order = standings_order(state)
    ranks = {did: i for i, did in enumerate(order, 1)}
    movement = standings_movement(state)
    leader = state.drivers[order[0]].points if order else 0
    rows = []
    for did in order if ids is None else ids:
        if did not in state.drivers:
            continue
        d = state.drivers[did]
        team = state.teams.get(d.team_id)
        if ids is None and team is None:
            continue
        change = movement.get(did)
        rows.append({"_driver": did, "_team": d.team_id, "Position": ranks.get(did),
                     "Driver": driver_name(d), "Team": (team.organization or team.name) if team else "Free agent",
                     "+/−": "—" if change is None else f"{change:+d}", "Points": d.points,
                     "Gap": d.points - leader, "Wins": d.wins, "Top 5": d.top5, "Top 10": d.top10,
                     "Avg finish": round(d.avg_finish, 2) if d.starts else "—", "DNFs": d.dnf_count,
                     "Postseason": playoffs.status(state, did) if playoffs.enabled(state) else
                     ("Chase" if did in state.chase_driver_ids else "—"),
                     "Overall": round(d.overall()), "Contract": d.contract_years})
    return rows


def home_panels(state):
    order = [d for d in standings_order(state) if state.drivers[d].team_id in state.teams]
    cfg = postseason_config(state)
    if not order:
        return []
    if playoffs.enabled(state) and playoffs.data(state).get("active"):
        p = playoffs.data(state)
        contenders = p.get("finalists", []) if p.get("finished") else playoffs.round_order(state)
        eliminated = [d for d in order if d in p.get("field", []) and d not in contenders]
        active_rows = standings_rows(state, contenders)
        fields = playoffs.PLAYOFF_CONFIG[state.series_id]["fields"]
        cutoff = fields[p["round"] + 1] if not p.get("finished") and p["round"] + 1 < len(fields) else None
        for i, row in enumerate(active_rows):
            row["Status / gap"] = row["Postseason"]
            if cutoff and cutoff < len(contenders):
                row["_cut"] = i == cutoff
                if row["_driver"] not in p.get("round_winners", []):
                    reference = contenders[cutoff] if i < cutoff else contenders[cutoff - 1]
                    gap = state.drivers[row["_driver"]].points - state.drivers[reference].points
                    row["Status / gap"] = f"{gap:+d}"
        eliminated_rows = standings_rows(state, eliminated)
        if eliminated_rows:
            top = state.drivers[eliminated[0]].points
            for row in eliminated_rows:
                row["Gap"] = row["Points"] - top
        if eliminated:
            return [(playoffs.round_label(state), active_rows), ("Eliminated", eliminated_rows)]
        middle = (len(contenders) + 1) // 2
        return [(playoffs.round_label(state), active_rows[:middle]), ("Contenders continued", active_rows[middle:])]
    if not cfg or state.chase_active:
        field = [d for d in order if d in state.chase_driver_ids] if cfg else order[:16]
        middle = (len(field) + 1) // 2
        label = "Chase standings" if cfg else "Top 16 in points"
        return [(label, standings_rows(state, field[:middle])), ("Standings continued", standings_rows(state, field[middle:]))]
    panels = [("Top 8 in points", standings_rows(state, order[:8]))]
    if playoffs.enabled(state):
        order = playoffs.qualifying_order(state)
    size = cfg["field_size"]
    if len(order) > size:
        start = max(0, min(size - 4, len(order) - 8))
        rows = standings_rows(state, order[start:start + 8])
        for i, row in enumerate(rows, start):
            row["Gap"] = state.drivers[row["_driver"]].points - state.drivers[order[size if i < size else size - 1]].points
            row["_cut"] = i == size
            if playoffs.enabled(state):
                if state.drivers[row["_driver"]].wins:
                    row["Gap"] = "In on wins" if i < size else "Out on wins"
                elif state.drivers[order[size - 1]].wins:
                    row["Gap"] = "Points leader" if i < size else "Needs win"
        panels.append((f"{'Playoff' if playoffs.enabled(state) else 'Chase'} cutoff · top {size}", rows))
    return panels


def race_rows(state, rec):
    rows = []
    for pos, did in enumerate(rec.get("order", []), 1):
        d = state.drivers.get(did)
        if not d:
            continue
        pb = rec.get("pts_breakdown", {}).get(did, {})
        rows.append({"_driver": did, "Finish": pos, "Driver": driver_name(d),
                     "Points": pb.get("earned", 0), "Stage 1": pb.get("stage1_pos") or "—",
                     "Stage 2": pb.get("stage2_pos") or "—", "DNF": "Yes" if did in rec.get("dnfs", []) else "",
                     "Sponsor": rec.get("driver_sponsors", {}).get(did, {}).get("sponsor_name", "")})
    return rows


def market_payload(world):
    series, state, team = world.find_team(world.player_team_id)
    pending = world.pending_expansion_offseason or {}
    rows = market_rows(world, team.id)
    drivers = {d.id: d for _, _, d in eligible_free_agents(world, series)}
    for row in rows:
        row["quotes"] = {}
        if row["signed"]:
            continue
        for years in (1, 2, 3):
            base = driver_signing_cost(drivers[row["id"]], series, years)
            row["quotes"][str(years)] = {"base": base, "offers": {
                str(percent): {"cost": round(base * percent / 100), "chance":
                               free_agent_interest(world, team.id, row["id"], years, round(base * percent / 100))["likelihood"]
                               if world.phase == "offseason_decisions" else 100}
                for percent in range(75, 126, 5)}}
    return {"rows": rows, "team": team.organization or team.name, "budget": team.current_budget,
            "seats": sum(e.driver_id is None for e in state.entries_for_team(team.id)),
            "week": pending.get("market_week", 1), "maxWeeks": 3,
            "offers": pending.get("player_offers", []), "history": pending.get("player_offer_history", []),
            "direct": world.phase == "offseason_complete"}


def page_context(world, series, page, args):
    state = world.series_states[series]
    found = world.find_team(world.player_team_id) if world.game_mode == "manager" else None
    ctx = {"state": state, "managed": found, "rows": standings_rows(state), "panels": home_panels(state),
           "championship": playoffs.round_label(state) if playoffs.enabled(state) else
           "Chase active" if state.chase_active else state.championship_format.replace('_', ' ').title()}
    if page == "home":
        ctx["latest"] = race_rows(state, state.race_history[-1])[:8] if state.race_history else []
    if page in {"home", "team", "office"} and found:
        sid, team_state, team = found
        ctx.update(team=team, team_state=team_state, team_series=sid,
                   roster=standings_rows(team_state, [d.id for d in team.drivers]),
                   forecast=projected_end_season_budget(team_state, team, include_upcoming_sponsors=world.phase == "offseason_decisions"),
                   upgrades=[dict(area=area, label=info["label"], rating=getattr(team, area), cost=upgrade_cost(team, area)) for area, info in UPGRADES.items()],
                   car_cost=car_purchase_cost(team),
                   cars=[{"Car": e.car_number, "Driver": driver_name(team_state.drivers[e.driver_id]) if e.driver_id in team_state.drivers else "Open seat",
                          "_driver": e.driver_id, "Charter": e.charter_id or "Unchartered"} for e in team_state.entries_for_team(team.id)])
        ctx["recent_team"] = [dict({"Week": rec["round"], "Track": rec["track_name"], "Approach": rec.get("manager_strategy", "—")}, **r)
                              for rec in reversed(team_state.race_history[-5:]) for r in race_rows(team_state, rec) if r["_driver"] in {d.id for d in team.drivers}]
        if page == "office":
            ctx["sponsor_choices"] = [(d, sponsor_offers(team_state, team, d)) for d in team.drivers]
    if page == "competition":
        view = args.get("view", "standings")
        ctx["view"] = view
        if view == "races":
            index = max(0, min(int(args.get("race", len(state.race_history))) - 1, len(state.race_history) - 1))
            rec = state.race_history[index] if state.race_history else None
            ctx.update(rec=rec, race_index=index + 1, race_results=race_rows(state, rec) if rec else [])
        elif view == "results":
            ctx["result_rows"], ctx["finish_columns"] = build_season_results_rows(state)
        elif view in {"drivers", "teams"}:
            ctx.update(lookup_context(world, state, view))
        elif view == "bonus":
            ctx["bonus"] = [{"_driver": did, "Driver": driver_name(state.drivers[did]), "Stage wins": (b := playoffs.bonus_breakdown(state, did))[0],
                             "Race wins": b[1], "Regular season": b[2], "Total bonus": sum(b)} for did in state.active_driver_ids()] if playoffs.enabled(state) else []
    if page in {"history", "season"}:
        ctx["season_history"] = clean_world_history(world)
    if page == "driver":
        did = args.get("id", next(iter(state.drivers), ""))
        resolved = resolve_driver(world, did, series)
        ctx.update(resolved)
        profile_state = world.series_states.get(resolved["profile_series"], state)
        d = resolved["driver"]
        ctx.update(profile_id=did, profile_view="career" if resolved["archived_driver"] or args.get("view") == "career" else "overview",
                   career_groups=driver_career(world, did),
                   driver_team=profile_state.teams.get(d.team_id) if d else None,
                   driver_results=driver_season_results_table(profile_state, did) if d else [],
                   series=resolved["profile_series"], state=profile_state)
    if page == "team-profile":
        team = state.teams.get(args.get("id", next(iter(state.teams), "")))
        if not team:
            raise ValueError("Team not found in this series.")
        ctx.update(profile_team=team, profile_roster=standings_rows(state, [d.id for d in team.drivers]))
    if page == "news":
        ctx["news"] = generate_news_feed(world, state, managed_team_id=found[2].id if found and found[0] == series else None)
    if page == "history":
        stat = args.get('stat', 'Championships')
        if stat not in LEADERBOARD_STATS:
            stat = 'Championships'
        ctx.update(leaderboard=all_time_leaderboard(world, series, stat),
                   leaderboard_stat=stat, leaderboard_stats=LEADERBOARD_STATS)
        ctx["race_history"] = [{"Week": rec["round"], "Track": rec["track_name"], "Winner": driver_name(state.drivers[rec["winner_id"]]) if rec.get("winner_id") in state.drivers else "—",
                                "DNFs": len(rec.get("dnfs", [])), "_race": i} for i, rec in reversed(list(enumerate(state.race_history, 1)))]
    if world.game_mode == "manager":
        for key, source in [("roster", ctx.get("team_state", state)), ("profile_roster", state)]:
            for row in ctx.get(key, []):
                driver = source.drivers.get(row.get("_driver"))
                if driver:
                    row["Overall"] = rating_stars(driver.overall())
    return ctx


def lookup_context(world, state, view):
    """Dense lookup tables, preserving free-agent scouting visibility."""
    grades = dict(zip(
        ["A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "D-", "F"],
        [97, 93, 90, 87, 83, 80, 77, 73, 70, 67, 63, 60, 0]))
    records = []
    if view == "drivers":
        rating_keys = list(dict.fromkeys(key for d in state.drivers.values() for key in d.ratings))
        labels = {key: key.replace("_", " ").title() for key in rating_keys}
        for d in state.drivers.values():
            team = state.teams.get(d.team_id)
            scouted = world.game_mode == "manager" and team is None
            display = lambda v: v  # Mode-specific formatting is shared by all templates.
            row = {"_driver": d.id, "_team": d.team_id, "Driver": driver_name(d),
                   "Team": (team.organization or team.name) if team else "Free agent",
                   "Age": d.age, "Overall": rating_stars(d.overall()) if world.game_mode == "manager" else round(d.overall())}
            row.update({labels[key]: display(d.ratings[key]) if key in d.ratings else "—" for key in rating_keys})
            row.update({label: display(getattr(d, key)) for label, key in
                        [("Consistency", "consistency"), ("Aggression", "aggression"), ("Clutch", "clutch")]})
            row.update({"Potential": "?" if world.game_mode == "manager" else d.potential,
                        "Contract": d.contract_years, "Points": d.points, "Wins": d.wins})
            records.append(row)
        columns = ["Driver", "Team", "Age", "Overall", *labels.values(), "Consistency", "Aggression", "Clutch", "Potential", "Contract", "Points", "Wins"]
    else:
        for team in state.teams.values():
            drivers = [d for d in team.drivers if d.id in state.drivers]
            row = {"_team": team.id, "Team": team.organization or team.name,
                   "Cars": len(state.entries_for_team(team.id)), "Drivers": len(drivers),
                   "Equipment": team.equipment, "Reliability": team.reliability, "Pit crew": team.pit_crew,
                   "Avg driver rating": round(sum(d.overall() for d in drivers) / len(drivers), 1) if drivers else "—",
                   "Points": sum(d.points for d in drivers), "Wins": sum(d.wins for d in drivers),
                   "Top 5": sum(d.top5 for d in drivers), "Top 10": sum(d.top10 for d in drivers)}
            if state.economy_enabled:
                row["Budget"] = round(team.current_budget)
            records.append(row)
        columns = ["Team", "Cars", "Drivers", "Equipment", "Reliability", "Pit crew", "Avg driver rating", "Points", "Wins", "Top 5", "Top 10"]
        if state.economy_enabled:
            columns.append("Budget")
    return {"lookup_rows": records, "lookup_columns": columns, "grade_order": grades}
