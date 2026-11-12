"""Presentation and in-session navigation for the racing management app."""
from html import escape

import streamlit as st

from engine.finances import projected_end_season_budget
from engine.news import generate_news_feed
from engine.season import postseason_config, standings_order, standings_movement
from engine import playoffs


def apply_style():
    st.markdown("""<style>
    .block-container {padding-top:1.7rem; padding-bottom:2rem; max-width:1600px;}
    [data-testid="stSidebar"] {min-width:225px; max-width:245px;}
    [data-testid="stSidebar"] .block-container {padding-top:2rem;}
    h1 {font-size:2.25rem !important; letter-spacing:-.045em; padding-bottom:.25rem !important;}
    h3 {font-size:1.05rem !important; letter-spacing:.025em;}
    [data-testid="stVerticalBlock"] {gap:.7rem;}
    [data-testid="stVerticalBlockBorderWrapper"] {background:var(--secondary-background-color, #fff); border-radius:12px;}
    [data-testid="stMetricValue"] {font-size:1.8rem;}
    button[kind="tertiary"] {color:#2469d8; text-align:left; justify-content:flex-start; min-height:1.8rem; padding:.1rem 0;}
    button[kind="tertiary"]:hover {text-decoration:underline;}
    .sim-eyebrow {font-size:.75rem; font-weight:750; letter-spacing:.12em; color:#60718a; margin:0;}
    .sim-track {font-size:1.7rem; font-weight:750; letter-spacing:-.035em; margin:.3rem 0;}
    .sim-brand {font-size:1.4rem; font-weight:850; font-style:italic; margin-bottom:1rem;}
    .sim-brand span {color:#2469d8;}
    .sim-cut {border-top:2px dashed #2469d8; margin:4px 0;}
    [class*="st-key-points_header_"] [data-testid="stMarkdown"] {flex-wrap:nowrap; white-space:nowrap;}
    [class*="st-key-points_header_"] [data-testid="stMarkdownContainer"] {flex-shrink:0; white-space:nowrap;}
    [class*="st-key-points_header_"] [data-testid="stTooltipIcon"] {flex-shrink:0;}
    @media(max-width:760px){.block-container{padding:1rem;}h1{font-size:1.8rem !important;}}
    </style>""", unsafe_allow_html=True)


def route():
    return st.session_state.setdefault("route", {"page": "Home", "series": "cup"})


def navigate(page, series=None, entity=None, view=None, remember=False):
    current = dict(route())
    if remember:
        st.session_state.setdefault("route_history", []).append(current)
    else:
        st.session_state.route_history = []
    st.session_state.route = {"page": page, "series": series or current["series"],
                              "entity": entity, "view": view}


def go_back():
    history = st.session_state.get("route_history", [])
    st.session_state.route = history.pop() if history else {"page": "Home", "series": route()["series"]}


def nav_button(label, page, *, key, series=None, entity=None, view=None, remember=False, primary=False):
    st.button(label, key=key, type="primary" if primary else "tertiary",
              on_click=navigate, args=(page, series, entity, view, remember))


def name(driver):
    return f"{driver.first_name} {driver.last_name}"


def short_name(driver):
    first = driver.first_name.strip()
    return f"{first[0]}. {driver.last_name}" if first else driver.last_name


def movement_text(value):
    return "—" if value is None else f"{value:+d}" if value else "0"


def change_standings_sort(column):
    current = route()
    previous = current.get("standings_sort", ("Position", False))
    descending = not previous[1] if previous[0] == column else column in {
        "+/−", "Points", "Wins", "Top 5", "Top 10", "DNFs", "Overall", "Contract"}
    current["standings_sort"] = (column, descending)


def linked_drivers(state, driver_ids, key, *, columns=("Position", "Points", "Last race"), positions=None,
                   sortable=False, show_movement=None, compact_names=False):
    """Real Streamlit buttons keep navigation in the current, unsaved session."""
    ids = [did for did in driver_ids if did in state.drivers]
    if not ids:
        st.caption("No drivers to show yet.")
        return
    ranks = {did: i for i, did in enumerate(standings_order(state), 1)}
    movement = standings_movement(state)
    if show_movement is None:
        show_movement = "Position" in columns
    latest = state.race_history[-1].get("order", []) if state.race_history else []
    def value(did, column):
        d = state.drivers[did]
        team = state.teams.get(d.team_id)
        return {"+/−": movement.get(did), "Driver": name(d).casefold(), "Team": (team.organization or team.name).casefold() if team else "",
                "Position": ranks.get(did, 0), "Points": d.points, "Wins": d.wins,
                "Top 5": d.top5, "Top 10": d.top10, "Avg finish": d.avg_finish if d.starts else None,
                "DNFs": d.dnf_count, "Postseason": playoffs.status(state, did) if playoffs.enabled(state) else "Chase" if did in state.chase_driver_ids else
                ("Out" if state.chase_active else "Eligible")}.get(column)
    sort_column, descending = route().get("standings_sort", ("Position", False))
    if sortable:
        # Stable ties retain championship order; missing averages always go last.
        present = [did for did in ids if value(did, sort_column) is not None]
        absent = [did for did in ids if value(did, sort_column) is None]
        ids = sorted(present, key=lambda did: value(did, sort_column), reverse=descending) + absent
    sizes = [2.3, 2.1] + [1.2 if c in {"Avg finish", "Postseason"} else 1 for c in columns]
    labels = ["Driver", "Team", *columns]
    if show_movement:
        sizes.insert(1, .7)
        labels.insert(1, "+/−")
    for col, label in zip(st.columns(sizes), labels):
        if sortable:
            arrow = (" ↓" if descending else " ↑") if sort_column == label else ""
            col.button(label + arrow, key=f"{key}_sort_{label}", type="tertiary",
                       help=f"Sort by {label}", on_click=change_standings_sort, args=(label,))
        else:
            col.caption(label)
    for index, did in enumerate(ids):
        d = state.drivers[did]
        team = state.teams.get(d.team_id)
        entry = state.entry_for_driver(did)
        row = st.columns(sizes, vertical_alignment="center")
        with row[0]:
            label = short_name(d) if compact_names else f"#{entry.car_number} {name(d)}" if entry else name(d)
            nav_button(label, "Driver Profile",
                       key=f"{key}_d_{index}", series=state.series_id, entity=did, remember=True)
        if show_movement:
            row[1].write(movement_text(movement.get(did)))
        with row[2 if show_movement else 1]:
            if team:
                nav_button(team.organization or team.name, "Team Profile", key=f"{key}_t_{index}",
                           series=state.series_id, entity=team.id, remember=True)
            else:
                st.caption("Free agent")
        values = {"Position": f"P{ranks[did]}" if did in ranks else "—", "Points": d.points,
                  "Last race": f"P{latest.index(did)+1}" if did in latest else "—",
                  "Wins": d.wins, "Top 5": d.top5, "Top 10": d.top10,
                  "Avg finish": f"{d.avg_finish:.1f}" if d.starts else "—", "DNFs": d.dnf_count,
                  "Finish": (positions or {}).get(did, "—"), "Overall": round(d.overall()),
                  "Contract": f"{d.contract_years} yr", "Postseason": value(did, "Postseason")}
        for col, label in zip(row[3 if show_movement else 2:], columns):
            col.write(str(values.get(label, "—")))


def render_points_rows(state, driver_ids, leader_id, movement):
    leader_points = state.drivers[leader_id].points
    widths = [3, 1, 1.2, 1.2]
    with st.container(key=f"points_header_{driver_ids[0]}"):
        a, change, b, c = st.columns(widths)
        a.caption("Driver")
        change.caption("+/−", help="Places gained or lost since the previous week")
        b.caption("Points")
        c.caption("Gap", help="Points behind the championship leader")
    for did in driver_ids:
        d = state.drivers[did]
        a, change, b, c = st.columns(widths, vertical_alignment="center")
        with a:
            nav_button(short_name(d), "Driver Profile", key=f"leader_{did}",
                       series=state.series_id, entity=did, remember=True)
        b.write(str(d.points))
        change.write(movement_text(movement.get(did)))
        c.write("—" if did == leader_id else str(d.points - leader_points))


def render_playoff_round(state, key="playoff_home"):
    p = playoffs.data(state)
    st.subheader("Final standings" if p.get("finished") else playoffs.round_label(state))
    order = [did for did in standings_order(state) if did in p["field"]]
    if p.get("finished"):
        if not order:
            return
        leader_points = state.drivers[order[0]].points
        midpoint = (len(order) + 1) // 2
        for panel, start, end in zip(st.columns(2, gap="medium"), (0, midpoint), (midpoint, len(order))):
            with panel:
                if start == end:
                    continue
                a, b, c = st.columns([3, 1.2, 1.2])
                a.caption("Driver")
                b.caption("Points")
                c.caption("Gap", help="Points behind the champion")
                for index in range(start, end):
                    did = order[index]
                    a, b, c = st.columns([3, 1.2, 1.2], vertical_alignment="center")
                    with a:
                        nav_button(f"{index + 1}. {short_name(state.drivers[did])}", "Driver Profile",
                                   key=f"{key}_final_{did}", series=state.series_id, entity=did, remember=True)
                    b.write(str(state.drivers[did].points))
                    c.write("—" if index == 0 else str(state.drivers[did].points - leader_points))
                    if index + 1 == len(p["finalists"]):
                        st.markdown('<div style="border-top:2px solid #60718a;margin:10px 0" aria-label="Championship 4 boundary"></div>', unsafe_allow_html=True)
        return
    contenders = [did for did in order if did in p["contenders"]]
    eliminated = [did for did in order if did not in p["contenders"]]
    fields = playoffs.PLAYOFF_CONFIG[state.series_id]["fields"]
    cutoff = fields[p["round"] + 1] if p["round"] + 1 < len(fields) and not p.get("finished") else None
    ranks = {did: i for i, did in enumerate(order, 1)}
    movement = standings_movement(state)

    def render_columns(ids, section, show_cutoff=False, split=True):
        if not ids:
            return
        midpoint = (len(ids) + 1) // 2
        panels = (zip(st.columns(2, gap="medium"), (0, midpoint), (midpoint, len(ids)))
                  if split else [(st.container(), 0, len(ids))])
        for panel, start, end in panels:
            with panel:
                if start == end:
                    continue
                widths = [3, 1.2, 1, 1.2] if section == "eliminated" else [3, 1, 1.6]
                header = st.columns(widths)
                a, b, c = header[:3]
                a.caption("Driver")
                b.caption("Points")
                if section == "eliminated":
                    c.caption("+/−", help="Places gained or lost since the previous week")
                    header[3].caption("Gap", help="Points behind the highest-ranked eliminated driver")
                else:
                    c.caption("Status / gap" if show_cutoff else "Status")
                for index in range(start, end):
                    if show_cutoff and index == cutoff:
                        st.markdown('<div style="border-top:2px dotted #2469d8;margin:6px 0" aria-label="Advancement cutoff"></div>', unsafe_allow_html=True)
                        st.caption(f"Below top {cutoff} cutoff")
                    did = ids[index]
                    row = st.columns(widths, vertical_alignment="center")
                    a, b, c = row[:3]
                    with a:
                        nav_button(f"{ranks[did]}. {short_name(state.drivers[did])}", "Driver Profile",
                                   key=f"{key}_{section}_{did}", series=state.series_id, entity=did, remember=True)
                    b.write(str(state.drivers[did].points))
                    label = playoffs.status(state, did)
                    if section == "eliminated":
                        label = movement_text(movement.get(did))
                        gap = state.drivers[did].points - state.drivers[ids[0]].points
                        row[3].write("—" if did == ids[0] else str(gap))
                    if show_cutoff and did not in p.get("round_winners", []) and cutoff < len(ids):
                        reference = ids[cutoff] if index < cutoff else ids[cutoff - 1]
                        gap = state.drivers[did].points - state.drivers[reference].points
                        label = f"{gap:+d}"
                    c.write(label)

    if cutoff is not None:
        st.caption(f"Top {cutoff} advance · Round winners listed first · Dotted line marks the projected cutoff")
    if p["round"] >= 1 and eliminated:
        left, right = st.columns(2, gap="medium")
        with left:
            st.subheader("Playoff standings")
            render_columns(contenders, "active", cutoff is not None, split=False)
        with right:
            st.subheader("Eliminated standings")
            st.markdown('<div style="border-top:2px solid #60718a;margin:10px 0" aria-label="Eliminated drivers"></div>', unsafe_allow_html=True)
            render_columns(eliminated, "eliminated", split=False)
            st.caption("Opening playoff points plus all race and stage points earned since the playoffs began")
        return
    render_columns(contenders, "active", cutoff is not None)
    if eliminated:
        st.markdown('<div style="border-top:2px solid #60718a;margin:10px 0" aria-label="Eliminated drivers"></div>', unsafe_allow_html=True)
        st.caption("Eliminated · Opening playoff points plus all race and stage points earned since the playoffs began")
        render_columns(eliminated, "eliminated")


def render_cutoff(state):
    if playoffs.enabled(state) and playoffs.data(state).get("active"):
        render_playoff_round(state)
        nav_button("Full standings →", "Competition", key="home_standings", view="Standings")
        return
    eligible = [did for did in standings_order(state) if state.drivers[did].team_id in state.teams]
    cfg = postseason_config(state)
    if not eligible:
        st.caption("Standings will appear once the field is ready.")
        return
    show_cutoff = cfg and not state.chase_active and len(eligible) > cfg["field_size"]
    movement = standings_movement(state)
    if cfg is None or state.chase_active:
        field_ids = ([did for did in standings_order(state) if did in state.chase_driver_ids]
                     if cfg else eligible[:16])
        st.subheader("Chase standings" if cfg else "Top 16 in points")
        if field_ids:
            midpoint = (len(field_ids) + 1) // 2
            left, right = st.columns(2, gap="medium")
            with left:
                st.caption(f"Positions 1–{midpoint}")
                render_points_rows(state, field_ids[:midpoint], field_ids[0], movement)
            with right:
                if field_ids[midpoint:]:
                    st.caption(f"Positions {midpoint + 1}–{len(field_ids)}")
                    render_points_rows(state, field_ids[midpoint:], field_ids[0], movement)
        else:
            st.caption("No Chase drivers available.")
        nav_button("Full standings →", "Competition", key="home_standings", view="Standings")
        return
    panels = st.columns(2, gap="medium") if show_cutoff else [st.container()]
    with panels[0]:
        st.subheader("Top 8 in points")
        st.caption("Championship leaders")
        render_points_rows(state, eligible[:8], eligible[0], movement)
        if cfg and not show_cutoff:
            st.caption("All entered drivers fit within the playoff field." if playoffs.enabled(state)
                       else "All entered drivers fit within the Chase field.")
    if show_cutoff:
        with panels[1]:
            render_chase_bubble(state, eligible, cfg)
    nav_button("Full standings →", "Competition", key="home_standings", view="Standings")


def render_chase_bubble(state, eligible, cfg):
    size = cfg["field_size"]
    elimination = playoffs.enabled(state)
    if elimination:
        eligible = playoffs.qualifying_order(state)
    label = "Playoff" if elimination else "Chase"
    st.subheader(f"{label} cutoff · top {size}")
    remaining = sum(t is not None for t in state.schedule[state.race_index:])
    st.caption(f"{max(0, remaining-cfg['races'])} races until the {'playoffs' if elimination else 'Chase'}")
    movement = standings_movement(state)
    widths = [3, 1, 1.2]
    with st.container(key="points_header_cutoff"):
        a, change, b = st.columns(widths)
        a.caption("Driver")
        change.caption("+/−", help="Places gained or lost since the previous week")
        b.caption("Status / gap" if elimination else "Gap")
    inside = state.drivers[eligible[size-1]].points
    outside = state.drivers[eligible[size]].points
    start = max(0, min(size - 4, len(eligible) - 8))
    for i in range(start, min(len(eligible), start + 8)):
        if i == size:
            st.markdown('<div class="sim-cut"></div>', unsafe_allow_html=True)
        d = state.drivers[eligible[i]]
        a, change, b = st.columns(widths, vertical_alignment="center")
        with a:
            nav_button(short_name(d), "Driver Profile", key=f"cut_{d.id}",
                       series=state.series_id, entity=d.id, remember=True)
        gap = d.points-outside if i < size else d.points-inside
        change.write(movement_text(movement.get(d.id)))
        if elimination and d.wins:
            b.write("In on wins" if i < size else "Out on wins")
        elif elimination and state.drivers[eligible[size - 1]].wins:
            b.write("Needs win" if i >= size else "Points leader")
        else:
            b.write(f"{gap:+d}")
    if elimination:
        st.caption("Projected qualification includes wins. Dashed line separates drivers in and out. Point gaps compare the last in and first out; ties follow qualifying order.")
    else:
        st.caption("Inside: lead over first out. Outside: gap to last in. Ties follow standings order.")


def render_home(world, state, simulate):
    found = world.find_team(world.player_team_id) if world.game_mode == "manager" else None
    team = found[2] if found and found[0] == state.series_id else None
    st.title(team.organization or team.name if team else f"{state.series_name} headquarters")
    st.caption("Your week at a glance" if team else "The season at a glance")
    if found and not team:
        nav_button(f"Return to {found[2].organization or found[2].name} →", "Home", key="return_managed", series=found[0])
    left, right = st.columns([1.15, 1.4], gap="medium")
    with left:
        with st.container(border=True):
            if world.phase == "season":
                track = state.current_track()
                st.markdown('<p class="sim-eyebrow">NEXT RACE</p>', unsafe_allow_html=True)
                label = track.name if track else ("Series complete" if state.race_index >= len(state.schedule) else "Off week")
                st.markdown(f'<p class="sim-track">{escape(label)}</p>', unsafe_allow_html=True)
                if track:
                    st.caption(track.track_type.replace("_", " ").title())
                a, b = st.columns([1, 1], vertical_alignment="bottom")
                with a:
                    if found:
                        st.selectbox("Race approach", ["balanced", "conservative", "aggressive"],
                                     key="manager_strategy", format_func=str.title,
                                     help="Aggressive increases pace and risk; conservative reduces both. Applies to your managed team.")
                    else:
                        st.caption("Advance the entire racing world.")
                with b:
                    st.button("Simulate next week →", type="primary", width="stretch", on_click=simulate,
                              args=(world,), disabled=world.all_series_complete())
                st.caption("Advances every series by one week · Progress is saved automatically")
                if found and not team:
                    st.caption(f"Race approach applies to {found[2].organization or found[2].name} in {found[1].series_name}.")
            else:
                st.subheader("Your next step")
                if world.phase == "season_complete":
                    st.write("Single season complete. Review your final results." if world.game_mode == "single_season"
                             else "The season is complete. Review the results and enter the offseason.")
                    nav_button("Review season →", "Season Complete", key="next_season", primary=True)
                elif world.phase == "offseason_decisions":
                    st.write("Build your roster and secure sponsors before completing the market.")
                    nav_button("Open Owner's Office →", "Owner's Office", key="next_office", primary=True)
                else:
                    st.write("Review the offseason recap and prepare for the new season.")
                    nav_button("Review offseason →", "Offseason", key="next_offseason", primary=True)
        with st.container(border=True):
            st.subheader("Your drivers" if team else "Latest race" if state.race_history else "Leading drivers")
            if team:
                ids = [d.id for d in team.drivers]
            else:
                ids = (state.race_history[-1]["order"] if state.race_history else standings_order(state))[:5]
            linked_drivers(state, ids, "home", columns=("Position", "Points", "Last race"),
                           show_movement=bool(team) or not state.race_history,
                           compact_names=not team and bool(state.race_history))
            if team:
                nav_button("Manage team →", "My Team", key="home_team")
            else:
                nav_button("All race results →", "Competition", key="home_results", view="Race Results")
        if team:
            with st.container(border=True):
                st.subheader("Team finances")
                forecast = projected_end_season_budget(state, team, include_upcoming_sponsors=world.phase == "offseason_decisions")
                a, b = st.columns(2)
                a.metric("Available budget", f"${team.current_budget / 1_000_000:,.2f}M")
                b.metric("Projected season end", f"${forecast['projected_budget'] / 1_000_000:,.2f}M")
                expiring = [name(d) for d in team.drivers if d.contract_years == 1]
                if expiring:
                    st.caption("Contracts end this season: " + ", ".join(expiring))
                if forecast["projected_budget"] < 0:
                    st.warning("Projected spending exceeds your available season budget.")
                nav_button("Finances & upgrades →", "My Team", key="home_finance")
    with right:
        with st.container(border=True):
            render_cutoff(state)
        with st.container(border=True):
            st.subheader("Latest news")
            for story in generate_news_feed(world, state, managed_team_id=team.id if team else None, limit=3)[:3]:
                st.caption(story["kind"].upper())
                st.markdown(f"**{story['headline']}**")
                st.write(story["body"])
            nav_button("All news →", "News", key="home_news")
