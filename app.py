import streamlit as st
import pandas as pd
from pathlib import Path
import csv

from ui import apply_style, route, navigate, go_back, nav_button, linked_drivers, render_home, render_playoff_round
from ui_tabs import page_tabs
from ui_market import render_market

from game_service import backfill_world, driver_season_results_table, build_season_results_rows
from persistence.save_load import save_game, load_game
from engine.race_sim import simulate_race, race_profile
from engine.season import apply_race_result, standings_order
from engine.world_offseason import run_world_offseason
from engine.world_season_transition import build_world_season_summary
from engine.finances import projected_end_season_budget
from engine.news import generate_news_feed
from engine.season import postseason_config, POINTS, STAGE_POINTS
from engine import playoffs
from engine.team_management import UPGRADES, purchase_upgrade, upgrade_cost
from engine.manager_offseason import (
    FREE_AGENCY_WEEKS,
    STARTING_BUDGETS,
    advance_free_agency_week,
    car_purchase_cost,
    complete_manager_offseason,
    create_expansion_team,
    eligible_free_agents,
    initial_car_cost,
    prepare_manager_offseason,
    purchase_car,
    scaled_starting_budget,
    simulate_to_first_offseason,
    sign_sponsor,
    sponsor_offers,
)
from engine.world_factory import SERIES_CONFIG, build_new_world, restart_single_season
from models.world_state import WorldState


st.set_page_config(page_title="NASCAR Sim", layout="wide")


def ensure_session_defaults() -> None:
    if "slot" not in st.session_state:
        st.session_state.slot = None
    if "world" not in st.session_state:
        st.session_state.world = None
    if "results_round_by_series" not in st.session_state:
        st.session_state.results_round_by_series = {}


def get_world() -> WorldState | None:
    return st.session_state.world


def set_world(world: WorldState) -> None:
    st.session_state.world = world


def simulate_next_week(world):
    if world.phase != "season" or world.all_series_complete():
        return
    for sid, series_state in world.series_states.items():
        if series_state.phase != "season":
            continue

        if series_state.race_index >= len(series_state.schedule):
            series_state.phase = "season_complete"
            continue

        track = series_state.current_track()

        if track is None:
            # wash week / off week for this series
            series_state.race_index += 1
        else:
            managed_team_id = None
            team_strategy = "balanced"
            if (
                world.game_mode == "manager"
                and world.player_team_id in series_state.teams
            ):
                managed_team_id = world.player_team_id
                team_strategy = st.session_state.get("manager_strategy", "balanced")

            result = simulate_race(
                series_state,
                track,
                managed_team_id=managed_team_id,
                team_strategy=team_strategy,
            )
            apply_race_result(series_state, result)
            if managed_team_id and series_state.race_history:
                series_state.race_history[-1]["manager_strategy"] = team_strategy

        if series_state.race_index >= len(series_state.schedule):
            series_state.phase = "season_complete"

    if world.all_series_complete():
        season_summary = build_world_season_summary(world)
        world.past_world_seasons.append(season_summary)
        world.phase = "season_complete"

    save_game(world, st.session_state.slot)



def render_standings_tab(state):
    if playoffs.enabled(state):
        points_tab, bonus_tab = st.tabs(["Championship standings", "Playoff bonus points"])
        with points_tab:
            if playoffs.data(state).get("active") and not playoffs.data(state).get("finished"):
                render_playoff_round(state, key="playoff_standings")
                with st.expander("Full standings and statistics"):
                    render_championship_standings(state)
            else:
                render_championship_standings(state)
        with bonus_tab:
            st.caption("Stage win: +1 · Race win: +5. Regular-season top 10: 15, 10, 8, 7, 6, 5, 4, 3, 2, 1.")
            st.caption("Bonuses carry into each elimination round. The Championship 4 resets equally with no bonuses or stage points for finalists.")
            if not playoffs.data(state).get("active"):
                st.caption("Regular-season bonuses are awarded after the final regular-season race.")
            rows = []
            for did in state.active_driver_ids():
                stage, wins, regular = playoffs.bonus_breakdown(state, did)
                d = state.drivers[did]
                rows.append({"Driver": f"{d.first_name} {d.last_name}", "Stage win bonus": stage,
                             "Race win bonus": wins, "Regular-season bonus": regular,
                             "Playoff bonus points": stage + wins + regular})
            st.dataframe(sorted(rows, key=lambda row: -row["Playoff bonus points"]), hide_index=True, width="stretch")
    else:
        render_championship_standings(state)


def render_championship_standings(state):
    order = standings_order(state)

    st.subheader("Standings")
    cfg = postseason_config(state)
    if playoffs.enabled(state):
        if not playoffs.data(state).get("finished"):
            st.caption(playoffs.round_label(state))
            st.caption("Wins earn playoff berths; remaining places go by points. The regular-season champion qualifies automatically. Excess winners are ranked by wins, then points.")
            st.caption("Round wins advance contenders automatically. Remaining places go by round points, with best round finishes breaking ties.")
    elif cfg:
        if state.chase_active:
            st.caption(f"Chase active · {len(state.chase_driver_ids)} drivers · {cfg['races']} postseason races")
        else:
            remaining = sum(track is not None for track in state.schedule[state.race_index:])
            regular_left = max(0, remaining - cfg["races"])
            st.caption(f"Chase format · {regular_left} regular-season races until the {cfg['field_size']}-driver field is set")
    elif state.series_id == "arca":
        st.caption("Full-season championship · ARCA does not use a postseason")
    else:
        st.caption("Full-season championship")
    columns = ("Position", "Points", "Wins", "Top 5", "Top 10", "Avg finish", "DNFs")
    if cfg:
        columns += ("Postseason",)
    st.caption("Click a heading to sort; click it again to reverse. Position always shows championship rank.")
    linked_drivers(state, [did for did in order if state.drivers[did].team_id in state.teams],
                   "standings", columns=columns, sortable=True)

def render_season_results_tab(state):
    st.subheader("Season Results")

    if not state.race_history:
        st.write("No races completed yet.")
        return

    rows, finish_cols = build_season_results_rows(state)

    def style_finish(val):
        if val == "DNF":
            return "background-color: #111111; color: #ff4b4b; font-weight: 700;"
        if val == "—":
            return "background-color: #1a1a1a; color: #777777;"

        if isinstance(val, int):
            if val == 1:
                return "background-color: #fdffaf; color: black; font-weight: 700;"
            if val <= 5:
                return "background-color: #d9d9d9; color: black;"
            if val <= 10:
                return "background-color: #fce5c6; color: black;"
            if val <= 20:
                return "background-color: #d9ead3; color: black;"
            if val <= 30:
                return "background-color: #c9daf8; color: black;"
            if val > 30:
                return "background-color: #d9d2e9; color: black;"
            return "background-color: #f5c2c7; color: black;"

        return ""

    df = pd.DataFrame(rows)

    styled = df.style.map(style_finish, subset=finish_cols)

    st.dataframe(styled, width="stretch", height=700)

def render_race_results_tab(state):
    st.subheader("Race Results")
    max_round = len(state.race_history)

    if max_round == 0:
        st.write("No races completed yet.")
        return

    series_key = state.series_id
    current_round = st.session_state.results_round_by_series.get(series_key, max_round)
    current_round = max(1, min(current_round, max_round))
    st.session_state.results_round_by_series[series_key] = current_round

    left, mid, right = st.columns([1, 3, 1])

    if left.button("◀ Prev", width="stretch", disabled=(current_round <= 1), key=f"race_prev_{series_key}"):
        st.session_state.results_round_by_series[series_key] = current_round - 1
        st.rerun()

    mid.markdown(
        f"<h4 style='text-align:center;margin:0;'>Week {current_round} / {max_round}</h4>",
        unsafe_allow_html=True,
    )

    if right.button("Next ▶", width="stretch", disabled=(current_round >= max_round), key=f"race_next_{series_key}"):
        st.session_state.results_round_by_series[series_key] = current_round + 1
        st.rerun()

    rec = state.race_history[st.session_state.results_round_by_series[series_key] - 1]
    st.write(f"**{rec['track_name']}** ({rec['track_type']})")

    dnfs = set(rec.get("dnfs", []))
    driver_sponsors = rec.get("driver_sponsors", {})

    full_rows = []
    for i, did in enumerate(rec["order"], start=1):
        driver = state.drivers.get(did)
        if driver is None:
            continue

        sponsor_name = driver_sponsors.get(did, {}).get("sponsor_name", "")
        full_rows.append(
            {
                "Pos": i,
                "Driver": f"{driver.first_name} {driver.last_name}",
                "Sponsor": sponsor_name,
                "DNF": did in dnfs,
            }
        )

    left_col, right_col = st.columns([2, 1])

    with left_col:
        st.write("**Race Finish**")
        linked_drivers(state, rec["order"], f"race_{current_round}", columns=("Finish",),
                       positions={did: f"P{i}" + (" · DNF" if did in dnfs else "")
                                  for i, did in enumerate(rec["order"], 1)})
        if state.economy_enabled:
            with st.expander("Sponsor details"):
                st.dataframe(full_rows, width="stretch", hide_index=True)

    with right_col:
        if not state.stage_racing:
            st.caption("Stage racing is disabled for this season.")
            return
        stage_top10 = rec.get("stage_top10", [])
        stage1 = stage_top10[0] if len(stage_top10) > 0 else []
        stage2 = stage_top10[1] if len(stage_top10) > 1 else []

        s1_rows = [
            {"Pos": i, "Driver": f"{state.drivers[did].first_name} {state.drivers[did].last_name}"}
            for i, did in enumerate(stage1, start=1)
            if did in state.drivers
        ]
        s2_rows = [
            {"Pos": i, "Driver": f"{state.drivers[did].first_name} {state.drivers[did].last_name}"}
            for i, did in enumerate(stage2, start=1)
            if did in state.drivers
        ]

        st.write("**Stage 1 Top 10**")
        st.table(s1_rows if s1_rows else [{"Pos": "", "Driver": "—"}])

        st.write("**Stage 2 Top 10**")
        st.table(s2_rows if s2_rows else [{"Pos": "", "Driver": "—"}])


def render_driver_profile_tab(state):
    ids = sorted(state.drivers, key=lambda did: f"{state.drivers[did].first_name} {state.drivers[did].last_name}")
    if not ids:
        st.info("No drivers in this series.")
        return
    selected = route().get("entity")
    did = st.selectbox("Select driver", ids, index=ids.index(selected) if selected in ids else 0,
                       format_func=lambda did: f"{state.drivers[did].first_name} {state.drivers[did].last_name}",
                       key=f"profile_driver_{state.series_id}_{selected}")
    route()["entity"] = did
    d = state.drivers[did]
    st.title(f"{d.first_name} {d.last_name}")
    team = state.teams.get(d.team_id)
    if team:
        nav_button(team.organization or team.name, "Team Profile", key="driver_team_link",
                   series=state.series_id, entity=team.id, remember=True)
    else:
        st.caption("Free agent")
    st.caption(f"Age {d.age} · Overall {round(d.overall())} · Contract {d.contract_years} year(s)")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Points", d.points)
    c2.metric("Wins", d.wins)
    c3.metric("Average finish", f"{d.avg_finish:.2f}" if d.starts else "—")
    c4.metric("DNFs", d.dnf_count)
    left, right = st.columns([2, 1])
    with left, st.container(border=True):
        st.subheader("Season results")
        rows = driver_season_results_table(state, d.id)
        if rows:
            st.dataframe(rows, width="stretch", hide_index=True)
        else:
            st.caption("No races completed yet.")
    with right, st.container(border=True):
        st.subheader("Driver ratings")
        ratings = {key.replace("_", " ").title(): value for key, value in d.ratings.items()}
        ratings.update({"Consistency": d.consistency, "Aggression": d.aggression,
                        "Clutch": d.clutch, "Potential": d.potential})
        st.dataframe([{"Attribute": k, "Rating": round(v)} for k, v in ratings.items() if v is not None],
                     hide_index=True, width="stretch")


def render_team_profile_tab(state):
    ids = sorted(state.teams, key=lambda tid: state.teams[tid].organization or state.teams[tid].name)
    if not ids:
        st.info("No teams in this series.")
        return
    selected = route().get("entity")
    tid = st.selectbox("Select team", ids, index=ids.index(selected) if selected in ids else 0,
                       format_func=lambda tid: state.teams[tid].organization or state.teams[tid].name,
                       key=f"profile_team_{state.series_id}_{selected}")
    route()["entity"] = tid
    team = state.teams[tid]
    st.title(team.organization or team.name)
    st.caption(state.series_name)
    profile_columns = st.columns(4 if state.economy_enabled else 3)
    c1, c2, c3 = profile_columns[:3]
    c1.metric("Equipment", team.equipment)
    c2.metric("Reliability", team.reliability)
    c3.metric("Pit crew", team.pit_crew)
    if state.economy_enabled:
        profile_columns[3].metric("Budget", f"${team.current_budget:,.0f}")
    with st.container(border=True):
        st.subheader("Drivers")
        linked_drivers(state, [d.id for d in team.drivers], "team_profile",
                       columns=("Position", "Points", "Overall", "Contract"))


def render_team_hq_tab(world: WorldState):
    found = world.find_team(world.player_team_id)
    if found is None:
        st.error("Your managed team is no longer available in this save.")
        return

    series_id, state, team = found
    st.subheader(f"{team.organization or team.name} Team HQ")
    st.caption(f"{state.series_name} · Manager career")

    standings = standings_order(state)
    active_team_drivers = [d for d in team.drivers if d.id in state.drivers]
    best_rank = min(
        (standings.index(d.id) + 1 for d in active_team_drivers if d.id in standings),
        default=None,
    )
    team_wins = sum(d.wins for d in active_team_drivers)
    forecast = projected_end_season_budget(
        state,
        team,
        include_upcoming_sponsors=world.phase == "offseason_decisions",
    )

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Budget", f"${team.current_budget:,.0f}")
    c1.caption(f"Projected season-end: ${forecast['projected_budget']:,.0f}")
    c2.metric("Best points position", f"P{best_rank}" if best_rank else "—")
    c3.metric("Team wins", team_wins)
    c4.metric("Cars", len(state.entries_for_team(team.id)))

    st.markdown("### Departments")
    department_cols = st.columns(3)
    for col, area in zip(department_cols, ("equipment", "reliability", "pit_crew")):
        label = UPGRADES[area]["label"]
        cost = upgrade_cost(team, area)
        rating = int(getattr(team, area))
        with col:
            st.metric(label, rating)
            disabled = rating >= 99 or team.current_budget < cost
            if st.button(
                f"Upgrade · ${cost / 1_000_000:.1f}M",
                key=f"upgrade_{team.id}_{area}",
                disabled=disabled,
                width="stretch",
            ):
                success, message = purchase_upgrade(team, area)
                if success:
                    save_game(world, st.session_state.slot)
                    st.success(message)
                    st.rerun()
                else:
                    st.warning(message)


    st.markdown("### Roster")
    roster_rows = []
    for driver in sorted(active_team_drivers, key=lambda d: d.points, reverse=True):
        entry = state.entry_for_driver(driver.id)
        roster_rows.append(
            {
                "Car": entry.car_number if entry else "—",
                "Charter": (
                    entry.charter_id if entry and entry.charter_id
                    else "Unchartered" if state.series_id == "cup"
                    else "N/A"
                ),
                "Driver": f"{driver.first_name} {driver.last_name}",
                "Overall": round(driver.overall()),
                "Points Pos": standings.index(driver.id) + 1 if driver.id in standings else "—",
                "Points": driver.points,
                "Wins": driver.wins,
                "Avg Finish": round(driver.avg_finish, 2) if driver.starts else "—",
                "Contract": f"{driver.contract_years} yr" if driver.contract_years == 1 else f"{driver.contract_years} yrs",
            }
        )
    linked_drivers(state, [d.id for d in active_team_drivers], "hq_roster",
                   columns=("Position", "Points", "Overall", "Contract"))
    with st.expander("Car and charter details"):
        st.dataframe(roster_rows, width="stretch", hide_index=True)


    st.markdown("### Recent team results")
    recent_rows = []
    team_driver_ids = {d.id for d in active_team_drivers}
    for rec in state.race_history[-5:][::-1]:
        for did in rec.get("order", []):
            if did not in team_driver_ids:
                continue
            driver = state.drivers.get(did)
            recent_rows.append(
                {
                    "Round": rec.get("round"),
                    "Track": rec.get("track_name"),
                    "Driver": f"{driver.first_name} {driver.last_name}" if driver else did,
                    "Finish": rec["order"].index(did) + 1,
                    "DNF": did in rec.get("dnfs", []),
                    "Approach": rec.get("manager_strategy", "—").title(),
                }
            )

    if recent_rows:
        st.dataframe(recent_rows, width="stretch", hide_index=True)
    else:
        st.write("No races completed yet.")


def render_news_tab(world: WorldState, state) -> None:
    st.subheader("News & Social")
    managed_team_id = world.player_team_id if world.player_team_id in state.teams else None
    if managed_team_id:
        team = state.teams[managed_team_id]
        st.caption(f"Public conversation around {team.organization or team.name} and {state.series_name}")
    else:
        st.caption(f"Latest stories from {state.series_name}")

    for story in generate_news_feed(world, state, managed_team_id=managed_team_id):
        icon = "??" if story["sentiment"] == "Favorable" else "??" if story["sentiment"] == "Critical" else "??"
        st.markdown(f"#### {icon} {story['headline']}")
        st.write(story["body"])
        st.caption(f"{story['kind']} ? Public perception: {story['sentiment']} ({story['perception']}/100)")
        st.divider()


def render_history_tab(state):
    st.subheader("Race History")
    if not state.race_history:
        st.write("No races completed yet.")
        return

    rows = []
    for rec in state.race_history[::-1]:
        winner_id = rec.get("winner_id")
        winner_name = ""
        if winner_id and winner_id in state.drivers:
            winner = state.drivers[winner_id]
            winner_name = f"{winner.first_name} {winner.last_name}"

        stage_winners = rec.get("stage_winners", [])
        s1 = ""
        s2 = ""
        if len(stage_winners) > 0 and stage_winners[0] in state.drivers:
            d1 = state.drivers[stage_winners[0]]
            s1 = f"{d1.first_name} {d1.last_name}"
        if len(stage_winners) > 1 and stage_winners[1] in state.drivers:
            d2 = state.drivers[stage_winners[1]]
            s2 = f"{d2.first_name} {d2.last_name}"

        rows.append(
            {
                "Round": rec["round"],
                "Track": rec["track_name"],
                "Winner": winner_name,
                "Stage 1": s1,
                "Stage 2": s2,
                "DNFs": len(rec.get("dnfs", [])),
            }
        )

    st.table(rows)


def render_world_history_tab(world: WorldState):
    st.subheader("World History")
    if not world.past_world_seasons:
        st.write("No completed seasons yet.")
        return

    for season in reversed(world.past_world_seasons):
        st.markdown(f"### {season.get('year', 'Unknown Year')}")
        champs = season.get("series", {})
        rows = []
        for series_id, info in champs.items():
            rows.append(
                {
                    "Series": info.get("series_name", series_id.title()),
                    "Champion": info.get("champion_name", ""),
                }
            )
        st.table(rows)


def render_season_complete_tab(world: WorldState, state):
    st.subheader("Season Complete")

    latest_world_summary = world.past_world_seasons[-1] if world.past_world_seasons else None
    if latest_world_summary:
        state_summary = latest_world_summary.get("series", {}).get(state.series_id)
        if state_summary:
            st.markdown(f"### {state_summary['year']} Champion: {state_summary['champion_name']}")
            st.dataframe(state_summary["standings"], width="stretch")

    if world.game_mode == "single_season":
        st.info("Single season complete. Run it again with the same settings, or start fresh with a new setup.")
        if world.phase == "season_complete":
            st.divider()
            replay, fresh = st.columns(2)
            with replay:
                st.caption("Same roster, schedule, year, and rules. Resets the results in this save.")
                if st.button("Run same season again", key="single_replay", type="primary", width="stretch"):
                    restarted = restart_single_season(world)
                    save_game(restarted, st.session_state.slot)
                    set_world(restarted)
                    reset_career_navigation(restarted)
                    st.rerun()
            with fresh:
                st.caption("Return to Single Season setup to choose a new series, roster, and settings.")
                if st.button("Start fresh", key="single_start_fresh", width="stretch"):
                    save_game(world, st.session_state.slot)
                    for key in list(st.session_state):
                        if key.startswith("single_") and key not in {"single_replay", "single_start_fresh"}:
                            del st.session_state[key]
                    st.session_state.new_game_mode = "Single Season"
                    st.session_state.world = None
                    st.session_state.results_round_by_series = {}
                    navigate("Home")
                    st.rerun()
        return

    st.markdown("### Contract Outlook")

    expiring_rows = []
    free_agent_rows = []

    for drv in state.drivers.values():
        overall = round(drv.overall(), 2) if hasattr(drv, "overall") else None

        if getattr(drv, "team_id", None) is not None and getattr(drv, "contract_years", 0) == 1:
            expiring_rows.append(
                {
                    "Driver": f"{drv.first_name} {drv.last_name}",
                    "Team": drv.team_id,
                    "Age": getattr(drv, "age", None),
                    "Potential": getattr(drv, "potential", None),
                    "Dev Rate": getattr(drv, "dev_rate", None),
                    "Overall": overall,
                    "Yrs Left": drv.contract_years,
                }
            )

        if getattr(drv, "team_id", None) is None or getattr(drv, "contract_years", 0) <= 0:
            free_agent_rows.append(
                {
                    "Driver": f"{drv.first_name} {drv.last_name}",
                    "Age": getattr(drv, "age", None),
                    "Potential": getattr(drv, "potential", None),
                    "Dev Rate": getattr(drv, "dev_rate", None),
                    "Overall": overall,
                }
            )

    c1, c2 = st.columns(2)
    with c1:
        st.write("**Expiring After This Season**")
        if expiring_rows:
            st.dataframe(expiring_rows, width="stretch")
        else:
            st.write("No contracts expiring this offseason.")

    with c2:
        st.write("**Current Free Agents**")
        if free_agent_rows:
            st.dataframe(free_agent_rows, width="stretch")
        else:
            st.write("No current free agents.")

    if world.phase == "season_complete":
        if st.button("Run Offseason", width="stretch"):
            manager_market = (
                world.game_mode == "manager"
                and world.find_team(world.player_team_id) is not None
            )
            summary = (
                prepare_manager_offseason(world)
                if manager_market
                else run_world_offseason(world)
            )
            world.last_world_offseason_summary = summary
            for series_id, series_summary in summary.get("series", {}).items():
                if series_id in world.series_states:
                    world.series_states[series_id].last_offseason_summary = series_summary
            save_game(world, st.session_state.slot)
            set_world(world)
            navigate("Owner's Office" if manager_market else "Offseason")
            st.rerun()


def render_manager_offseason_controls(world: WorldState) -> None:
    if world.game_mode != "manager" or world.phase not in {"offseason_decisions", "offseason_complete"}:
        return

    st.markdown("## Owner's Office")
    st.caption("Build the organization before starting the next season. Every commitment comes from your team budget.")

    if not world.player_team_id and not world.player_created_team_id and world.past_world_seasons:
        with st.expander("Create an expansion team", expanded=False):
            expansion_series = st.selectbox(
                "Series",
                list(SERIES_CONFIG),
                format_func=lambda sid: SERIES_CONFIG[sid]["series_name"],
                key="expansion_series",
            )
            expansion_name = st.text_input("Organization name", key="expansion_name")
            budget_level = st.selectbox(
                "Starting capital",
                list(STARTING_BUDGETS),
                format_func=lambda level: f"{level} · ${scaled_starting_budget(expansion_series, level):,}",
                key="expansion_budget_level",
            )
            expansion_number = st.text_input("First car number", value="00", key="expansion_car_number")
            first_car_cost = initial_car_cost(expansion_series)
            st.info(
                f"The first entry costs ${first_car_cost:,}. Better-funded teams begin with stronger departments; "
                "the remainder stays available for drivers, operations, and upgrades."
            )
            if st.button("Launch Expansion Team", type="primary", key="launch_expansion_team"):
                success, message, new_team = create_expansion_team(
                    world,
                    expansion_series,
                    expansion_name,
                    budget_level,
                    expansion_number,
                )
                if success:
                    navigate("Owner's Office", expansion_series)
                    save_game(world, st.session_state.slot)
                    st.success(message)
                    st.rerun()
                else:
                    st.warning(message)

    found = world.find_team(world.player_team_id)
    if found is None:
        st.warning("Select or create a managed team to make offseason decisions.")
        return

    series_id, state, team = found
    st.markdown(f"### {team.organization or team.name} · {state.series_name}")
    c1, c2, c3 = st.columns(3)
    c1.metric("Available budget", f"${team.current_budget:,.0f}")
    c2.metric("Cars", len(state.entries_for_team(team.id)))
    c3.metric("Open seats", sum(entry.driver_id is None for entry in state.entries_for_team(team.id)))

    fleet_tab, drivers_tab, sponsors_tab = st.tabs(["Cars", "Driver Market", "Sponsors"])

    with fleet_tab:
        entries = state.entries_for_team(team.id)
        st.dataframe(
            [
                {
                    "Car": f"#{entry.car_number}",
                    "Driver": (
                        f"{state.drivers[entry.driver_id].first_name} {state.drivers[entry.driver_id].last_name}"
                        if entry.driver_id in state.drivers else "Open"
                    ),
                    "Charter": entry.charter_id or ("Unchartered" if state.series_id == "cup" else "N/A"),
                }
                for entry in entries
            ],
            width="stretch",
            hide_index=True,
        )
        next_car_cost = car_purchase_cost(team)
        new_car_number = st.text_input("New car number", key=f"new_car_number_{team.id}")
        if st.button(
            f"Buy another car · ${next_car_cost:,}",
            key=f"buy_car_{team.id}",
            disabled=team.current_budget < next_car_cost or len(entries) >= 4,
        ):
            success, message, _ = purchase_car(state, team, new_car_number)
            if success:
                save_game(world, st.session_state.slot)
                st.success(message)
                st.rerun()
            else:
                st.warning(message)
        if state.series_id == "cup":
            st.caption("New Cup cars begin unchartered. Charter acquisition remains part of the charter market.")

    with drivers_tab:
        open_seats = sum(entry.driver_id is None for entry in state.entries_for_team(team.id))
        candidates = eligible_free_agents(world, series_id)
        pending_market = world.pending_expansion_offseason or {}
        market_week = int(pending_market.get("market_week", 1))
        staged_market = world.phase == "offseason_decisions"
        if staged_market:
            if market_week <= FREE_AGENCY_WEEKS:
                st.markdown(f"#### Free Agency Week {market_week} of {FREE_AGENCY_WEEKS}")
                st.caption(
                    "Submit offers now. Drivers decide when you advance the week; declined drivers can be approached again."
                )
            else:
                st.success(
                    "Your three-week recruiting window is complete. AI teams will enter the market when you finish the offseason."
                )
        render_market(world, series_id, state, team, save_game)

        if staged_market and pending_market.get("player_offers"):
            st.write("**Offers awaiting this week's decisions**")
            st.dataframe(
                [
                    {
                        "Driver": offer["driver_name"],
                        "Years": offer["years"],
                        "Cost": offer["cost"],
                        "Likelihood": f"{offer['likelihood']}%",
                    }
                    for offer in pending_market["player_offers"]
                ],
                width="stretch",
                hide_index=True,
            )
        if staged_market and pending_market.get("player_offer_history"):
            st.write("**Offer results**")
            st.dataframe(
                [
                    {
                        "Week": result["week"],
                        "Driver": result["driver_name"],
                        "Offer": f"{result['years']} year(s)",
                        "Likelihood": f"{result['likelihood']}%",
                        "Decision": result["status"],
                    }
                    for result in reversed(pending_market["player_offer_history"])
                ],
                width="stretch",
                hide_index=True,
            )

    with sponsors_tab:
        roster = [driver for driver in team.drivers if driver.id in state.drivers]
        if not roster:
            st.info("Sign a driver before approaching sponsors.")
        else:
            sponsor_driver = st.selectbox(
                "Car/driver",
                roster,
                format_func=lambda driver: (
                    f"#{state.car_number_for_driver(driver.id) or '?'} · {driver.first_name} {driver.last_name}"
                ),
                key=f"sponsor_driver_{team.id}",
            )
            offers = sponsor_offers(state, team, sponsor_driver)
            uncovered = len(state.schedule) - len(sponsor_driver.race_sponsors)
            st.write(f"**Uncovered races:** {uncovered}")
            if not offers:
                st.info("This car has no compatible sponsor offers with enough open races.")
            else:
                offer_by_id = {row["sponsor"].id: row for row in offers}
                sponsor_id = st.selectbox(
                    "Sponsor offer",
                    list(offer_by_id),
                    format_func=lambda sid: (
                        f"{offer_by_id[sid]['sponsor'].name} · Fit {offer_by_id[sid]['fit']:.0f} · "
                        f"${offer_by_id[sid]['money_per_race']:,.0f}/race"
                    ),
                    key=f"sponsor_offer_{team.id}_{sponsor_driver.id}",
                )
                offer = offer_by_id[sponsor_id]
                min_races = int(offer["min_races"])
                max_races = int(offer["max_races"])
                if min_races == max_races:
                    sponsor_races = min_races
                    st.caption(f"Offer length: {sponsor_races} races")
                else:
                    sponsor_races = st.slider(
                        "Races",
                        min_value=min_races,
                        max_value=max_races,
                        value=max(min_races, min(int(offer["sponsor"].target_races), max_races)),
                        key=f"sponsor_races_{team.id}_{sponsor_driver.id}_{sponsor_id}",
                    )
                sponsor_years = st.select_slider(
                    "Deal length",
                    options=[1, 2, 3],
                    value=1,
                    key=f"sponsor_years_{team.id}_{sponsor_driver.id}_{sponsor_id}",
                )
                projected = int(round(offer["money_per_race"] * sponsor_races))
                sponsor_button_label = (
                    f"Secure sponsor · ${projected:,} for next season"
                    if world.phase == "offseason_decisions"
                    else f"Accept sponsor · +${projected:,}"
                )
                if st.button(
                    sponsor_button_label,
                    key=f"sign_sponsor_{team.id}_{sponsor_driver.id}_{sponsor_id}",
                ):
                    success, message = sign_sponsor(
                        state,
                        team.id,
                        sponsor_driver.id,
                        sponsor_id,
                        sponsor_races,
                        sponsor_years,
                        seed=world.year + len(team.sponsor_deals),
                        credit_income=world.phase != "offseason_decisions",
                    )
                    if success:
                        save_game(world, st.session_state.slot)
                        st.success(message)
                        st.rerun()
                    else:
                        st.warning(message)

    if world.phase == "offseason_decisions":
        st.divider()
        pending_market = world.pending_expansion_offseason or {}
        market_week = int(pending_market.get("market_week", 1))
        if market_week <= FREE_AGENCY_WEEKS:
            if st.button(
                f"Advance Free Agency Week {market_week}",
                type="primary",
                width="stretch",
                key=f"advance_free_agency_{market_week}",
            ):
                advance_free_agency_week(world)
                save_game(world, st.session_state.slot)
                st.rerun()
        else:
            no_drivers = len(team.drivers) == 0
            if no_drivers:
                st.warning("Sign at least one driver before allowing the AI teams to finish the market.")
            if st.button(
                "Finish Offseason and Let AI Teams Sign",
                type="primary",
                width="stretch",
                disabled=no_drivers,
            ):
                with st.spinner("Completing the driver, sponsor, and charter markets..."):
                    complete_manager_offseason(world)
                save_game(world, st.session_state.slot)
                navigate("Offseason")
                st.rerun()

    st.divider()


def render_offseason_tab(world: WorldState, state):
    st.subheader("Offseason Recap")
    summary = world.last_world_offseason_summary or {}
    state_summary = summary.get("series", {}).get(state.series_id, {})

    top1, top2 = st.columns(2)
    with top1:
        st.write("**Global Rookie Pool Additions**")
        if summary.get("rookies_added", []):
            st.dataframe(summary.get("rookies_added", []), width="stretch")
        else:
            st.write("No generated drivers.")

    with top2:
        st.write("**Global Signings**")
        if summary.get("global_signings", []):
            st.dataframe(summary.get("global_signings", []), width="stretch")
        else:
            st.write("No signings.")


    tab_names = ["Progression", "Retirements", "Expirations", "Re-Signings", "Sponsors", "Budgets"]
    if state.series_id == "cup":
        tab_names.extend(["Charter Values", "Charter Sales", "Charter Leases", "Lease Expirations"])

    tabs = st.tabs(tab_names)
    tab_map = dict(zip(tab_names, tabs))

    with tab_map["Progression"]:
        if state_summary.get("progression"):
            st.dataframe(state_summary.get("progression", []), width="stretch")
        else:
            st.write("No progression data.")

    with tab_map["Retirements"]:
        if state_summary.get("retired"):
            st.dataframe(state_summary.get("retired", []), width="stretch")
        else:
            st.write("No retirement data.")

    with tab_map["Expirations"]:
        if state_summary.get("expired_contracts", []):
            st.dataframe(state_summary.get("expired_contracts", []), width="stretch")
        else:
            st.write("No expired contracts.")

    with tab_map["Re-Signings"]:
        if state_summary.get("re_signings", []):
            st.dataframe(state_summary.get("re_signings", []), width="stretch")
        else:
            st.write("No re-signings.")

    with tab_map["Sponsors"]:
        st.write("**Renewed**")
        if state_summary.get("sponsor_renewed", []):
            st.dataframe(state_summary.get("sponsor_renewed", []), width="stretch")
        else:
            st.write("No sponsor renewals.")

        st.write("**Expired**")
        if state_summary.get("sponsor_expired"):
            st.dataframe(state_summary.get("sponsor_expired", []), width="stretch")
        else:
            st.write("No sponsor expirations.")
    
        st.write("**New Signings**")
        if state_summary.get("sponsor_new_signings", []):
            st.dataframe(state_summary.get("sponsor_new_signings", []), width="stretch")
        else:
            st.write("No sponsor signings.")

    with tab_map["Budgets"]:
        st.caption("Net change covers offseason transactions. Racing cash flow includes race costs, prize money and upcoming sponsorship, excluding car, driver and charter transactions. The operating reserve sets aside next season's estimated race costs when assessing development funding.")
        if state_summary.get("budgets"):
            st.dataframe(state_summary.get("budgets", []), width="stretch")
        else:
            st.write("No budget changes.")

    if state.series_id == "cup":
        with tab_map["Charter Values"]:
            if state_summary.get("charter_values", []):
                st.dataframe(state_summary.get("charter_values", []), width="stretch")
            else:
                st.write("No charter value updates.")
        
        with tab_map["Charter Sales"]:
            if state_summary.get("charter_sales", []):
                st.dataframe(state_summary.get("charter_sales", []), width="stretch")
            else:
                st.write("No charter sales.")
        
        with tab_map["Charter Leases"]:
            if state_summary.get("charter_leases", []):
                st.dataframe(state_summary.get("charter_leases", []), width="stretch")
            else:
                st.write("No charter leases.")
        
        with tab_map["Lease Expirations"]:
            if state_summary.get("charter_lease_expirations", []):
                st.dataframe(state_summary.get("charter_lease_expirations", []), width="stretch") 
            else:
                st.write("No lease expirations.")
        


    start_disabled = False
    if world.game_mode == "manager":
        managed = world.find_team(world.player_team_id)
        if managed is not None:
            _, _, managed_team = managed
            start_disabled = len(managed_team.drivers) == 0
            if start_disabled:
                st.warning("Sign at least one driver before starting the season.")

    if st.button("Start New Season", width="stretch", disabled=start_disabled):
        world.phase = "season"
        for series_state in world.series_states.values():
            series_state.phase = "season"
        save_game(world, st.session_state.slot)
        set_world(world)
        navigate("Home")
        st.rerun()



def render_race_settings(series_id):
    defaults = race_profile(series_id)
    key_prefix = f"single_race_{series_id}_"
    if st.button("Reset race settings to series defaults", key="single_reset_race_settings"):
        for key in list(st.session_state):
            if key.startswith(key_prefix):
                del st.session_state[key]
        st.rerun()
    groups = {
        "Pace and finishing": [
            ("equip_weight", "Equipment influence", "Higher values give team equipment more influence on pace."),
            ("pace_noise", "Pace variation", "Higher values add more random variation to pace."),
            ("finish_noise", "Finish variation", "Higher values make finishing performance more unpredictable."),
            ("mistake_scale", "Mistake severity", "Higher values increase time lost to driver mistakes."),
            ("clutch_weight", "Clutch influence", "Weight of the driver's clutch rating in the final stage."),
            ("winner_pool", "Winner candidate pool", "Number of the fastest remaining drivers eligible to win, capped by the available field."),
        ],
        "Race-day form": [
            ("race_day_init_sigma", "Starting form variation", "Random form variation at the start of a race."),
            ("race_day_stage_sigma", "Stage form variation", "New random form variation each stage."),
            ("race_day_reversion", "Form carried between stages", "Fraction of the previous stage's form retained: 0 carries none, 1 carries all."),
        ],
        "Incidents and DNFs": [
            ("p_minor_base", "Minor incident base probability", "0.15 means a 15% base chance; track chaos and front-running pressure modify it."),
            ("p_major_base", "Major incident base probability", "Base chance modified by track chaos, pressure, and driver consistency."),
            ("dnf_base", "Base DNF risk", "Race-level base probability before other risk factors. 0.01 means 1%."),
            ("dnf_chaos", "Track chaos DNF influence", "Additional DNF risk weighted by track chaos."),
            ("dnf_rel", "Reliability DNF influence", "Additional DNF risk from poor reliability and the track reliability multiplier."),
            ("dnf_cons", "Consistency DNF influence", "Additional DNF risk from low driver consistency. Set all four DNF values to 0 to disable DNFs."),
        ],
    }
    settings = {}
    bounded = {"race_day_reversion", "p_minor_base", "p_major_base", "dnf_base", "dnf_chaos", "dnf_rel", "dnf_cons"}
    for group, fields in groups.items():
        with st.expander(group, expanded=group == "Pace and finishing"):
            columns = st.columns(2)
            for index, (key, label, help_text) in enumerate(fields):
                integer = key == "winner_pool"
                settings[key] = columns[index % 2].number_input(
                    label, min_value=1 if integer else 0.0,
                    max_value=43 if integer else 1.0 if key in bounded else None,
                    value=defaults[key], step=1 if integer else 0.01,
                    key=key_prefix + key, help=help_text)
            if group == "Incidents and DNFs":
                for key, label in (("minor_penalty", "Minor incident penalty"), ("major_penalty", "Major incident penalty")):
                    settings[key] = [columns[i].number_input(
                        f"{label} {bound}", min_value=0.0, value=float(defaults[key][i]), step=0.5,
                        key=key_prefix + key + bound, help="Performance score deducted when this incident occurs.")
                        for i, bound in enumerate(("minimum", "maximum"))]
    return race_profile(series_id, settings)


def render_career_controls():
    st.header("Career")
    saves = sorted(path.stem for path in Path("saves").glob("*.json"))
    if saves:
        chosen = st.selectbox("Existing careers", saves, key="career_existing")
    else:
        chosen = st.session_state.slot or "my_save"
    slot = st.text_input("Save slot", value=chosen, key=f"career_slot_{chosen}")
    if not slot.strip() or Path(slot).name != slot or any(c in slot for c in '/\\:') or slot in {".", ".."}:
        st.warning("Enter a save name without folders or path separators.")
        return
    if st.button("Load Save", width="stretch"):
        try:
            loaded_world = load_game(slot)
        except (OSError, ValueError, KeyError) as exc:
            st.error(f"Could not load this career: {exc}")
            return
        set_world(loaded_world)
        st.session_state.slot = slot
        reset_career_navigation(loaded_world)
        st.rerun()

    st.divider()
    st.subheader("New Career")
    new_mode_label = st.radio(
        "Mode",
        ["Create Expansion Team", "Manage Existing Team", "World Sandbox", "Single Season"],
        key="new_game_mode",
        help=(
            "Expansion mode simulates the first season automatically and begins in the following offseason. "
            "You can also manage an existing team or simulate the world without a controlled team."
        ),
    )
    expansion_career = new_mode_label == "Create Expansion Team"
    single_season = new_mode_label == "Single Season"
    new_mode = "single_season" if single_season else "sandbox" if new_mode_label == "World Sandbox" else "manager"
    setup_tab, advanced_tab = st.tabs(["Setup", "Advanced settings"])
    roster_csv = schedule_json = selected_series = None
    roster_ready = True
    stage_racing = True
    finish_points = stage_points = None
    custom_race_profile = None
    race_settings_valid = True
    with setup_tab:
        if single_season:
            selected_series = st.selectbox(
                "Season series", list(SERIES_CONFIG),
                format_func=lambda sid: SERIES_CONFIG[sid]["series_name"],
                key="single_season_series",
            )
            st.caption("Run one championship with this series' matching roster and schedule. The save ends after the final race.")
        else:
            st.caption("All four series run together throughout your career.")
    with advanced_tab:
        championship_label = st.radio(
            "Championship format",
            ["Chase", "Elimination Playoffs", "Full Season"],
            disabled=selected_series == "arca",
            help="Chase: Cup 10, O'Reilly 9, Trucks 7 races. Elimination playoffs: Cup 10, O'Reilly and Trucks 7 races. ARCA always uses full-season points.",
        )
        st.caption("ARCA always uses full-season points.")
        if single_season:
            config = SERIES_CONFIG[selected_series]
            roster_source = st.radio("Roster", ["Default series roster", "Custom roster"],
                                     key=f"single_roster_source_{selected_series}")
            if roster_source == "Default series roster":
                st.caption(f"Uses the included {config['series_name']} roster.")
            else:
                default_rosters = {Path(series["roster_csv"]).resolve() for series in SERIES_CONFIG.values()}
                custom_rosters = [p.as_posix() for p in sorted(Path("data/rosters").glob("*.csv"))
                                  if p.resolve() not in default_rosters]
                roster_ready = bool(custom_rosters)
                if roster_ready:
                    roster_csv = st.selectbox("Custom roster file", custom_rosters,
                                               format_func=lambda p: Path(p).name,
                                               key=f"single_custom_roster_{selected_series}")
                else:
                    st.info("No custom rosters found. Add a separate CSV file to data/rosters to use a custom roster.")
                st.caption("Custom rosters exclude the default Cup, O'Reilly, Truck, and ARCA roster files.")
            default = config["schedule_json"]
            choices = [default] + [p.as_posix() for p in sorted(Path("data/schedules").glob("*.json")) if p.as_posix() != default]
            schedule_json = st.selectbox("Schedule", choices, format_func=lambda p: Path(p).name,
                                         key=f"single_schedule_{selected_series}")
            st.subheader("Points settings")
            stage_racing = st.checkbox("Stage racing", value=True, key="single_stage_racing",
                                       help="Award points for the first two stages. Turn off to score race finishes only.")
            if st.checkbox("Custom points", key="single_custom_points"):
                st.caption("Whole numbers, including 0. Positions beyond 43 score 0. Stage points apply to each of the first two stages.")
                default_finish = POINTS + [0] * (43 - len(POINTS))
                if championship_label == "Elimination Playoffs" and selected_series != "arca":
                    default_finish = [40] + default_finish[1:]
                default_roster = pd.read_csv(config["roster_csv"], encoding="cp1252", dtype=str)
                assigned = default_roster["team_id"].fillna("").str.strip().ne("")
                default_field_size = max(1, min(43, default_roster.loc[assigned, "driver_id"].nunique()))
                for label, defaults, prefix in (
                    ("Race finish points", default_finish, "finish"),
                    ("Stage points", STAGE_POINTS + [0] * 33, "stage"),
                ):
                    if prefix == "stage" and not stage_racing:
                        continue
                    with st.expander(label, expanded=prefix == "finish"):
                        count_key = f"single_{prefix}_position_count_{selected_series}_{championship_label}"
                        position_count = st.session_state.get(count_key, default_field_size if prefix == "finish" else 10)
                        values = []
                        for start in range(0, position_count, 5):
                            columns = st.columns(5)
                            for pos in range(start, min(start + 5, position_count)):
                                values.append(columns[pos - start].number_input(
                                    f"P{pos + 1}", min_value=0, value=defaults[pos], step=1,
                                    key=f"single_points_{prefix}_{championship_label}_{pos + 1}"))
                        if st.button("+ Add position", key=f"single_add_{prefix}_position", disabled=position_count >= 43,
                                     help=f"Add P{position_count + 1}" if position_count < 43 else "All 43 positions are shown"):
                            st.session_state[count_key] = position_count + 1
                            st.rerun()
                        if prefix == "finish":
                            st.caption(f"Starts with {default_field_size} drivers from the default {config['series_name']} roster. Positions not shown score 0. Add positions up to P43.")
                        else:
                            st.caption("Positions not shown score 0 stage points. Add positions up to P43.")
                    if prefix == "finish":
                        finish_points = values + [0] * (43 - len(values))
                    else:
                        stage_points = values + [0] * (43 - len(values))
                if championship_label != "Full Season" and selected_series != "arca":
                    st.caption("Championship resets and advancement rules still apply. Elimination playoffs retain +5 race-win and +1 stage-win bonuses (when stages are enabled); finalists receive no stage points in the final race.")
            st.subheader("Race simulation settings")
            if st.checkbox("Custom race settings", key="single_custom_race_settings"):
                st.caption(f"Starts with the {config['series_name']} simulation profile. These settings apply to every race in this season.")
                try:
                    custom_race_profile = render_race_settings(selected_series)
                except ValueError as exc:
                    st.error(str(exc))
                    race_settings_valid = False
    championship_format = {"Chase": "chase", "Elimination Playoffs": "playoffs", "Full Season": "full_season"}[championship_label]
    new_player_team_id = None
    new_series_id = "cup"

    if new_mode_label == "Manage Existing Team":
        new_series_id = st.selectbox(
            "Starting series",
            list(SERIES_CONFIG),
            format_func=lambda sid: SERIES_CONFIG[sid]["series_name"],
            key="new_manager_series",
        )
        roster_df = pd.read_csv(SERIES_CONFIG[new_series_id]["roster_csv"], encoding="cp1252")
        team_rows = (
            roster_df.dropna(subset=["team_id"])
            .drop_duplicates(subset=["team_id"])
            .sort_values(["organization", "team_name"])
        )
        team_labels = {
            row.team_id: (row.organization if pd.notna(row.organization) else row.team_name)
            for row in team_rows.itertuples()
        }
        new_player_team_id = st.selectbox(
            "Team",
            list(team_labels),
            format_func=lambda team_id: team_labels[team_id],
            key="new_manager_team",
        )

    overwrite = Path("saves", f"{slot}.json").exists()
    confirmed = st.checkbox("Replace the existing save in this slot", value=False) if overwrite else True
    if st.button("Create Single Season" if single_season else "Create New Career", disabled=not confirmed or not roster_ready or not race_settings_valid, type="primary", width="stretch"):
        try:
            new_world = build_new_world(
                new_mode,
                new_player_team_id,
                championship_format=championship_format,
                series_id=selected_series,
                roster_csv=roster_csv,
                schedule_json=schedule_json,
                stage_racing=stage_racing,
                finish_points=finish_points,
                stage_points=stage_points,
                race_profile=custom_race_profile,
            )
        except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
            st.error(f"Could not create this save: {exc}")
            return
        if expansion_career:
            with st.spinner("Simulating the inaugural season and offseason..."):
                simulate_to_first_offseason(new_world)
        set_world(new_world)
        st.session_state.slot = slot
        save_game(new_world, slot)
        reset_career_navigation(new_world)
        st.rerun()


def reset_career_navigation(world):
    found = world.find_team(world.player_team_id) if world.player_team_id else None
    series = found[0] if found else next(iter(world.series_states))
    navigate("Home", series)
    st.session_state.results_round_by_series = {}
    st.session_state.manager_strategy = "balanced"


def change_series():
    navigate("Home", st.session_state.browse_series)


def main() -> None:
    ensure_session_defaults()
    apply_style()
    # These values outlive their widgets when users open a different page.
    st.session_state.manager_strategy = st.session_state.get("manager_strategy", "balanced")
    world = get_world()
    if world is None:
        st.markdown('<p class="sim-eyebrow">BUILD · MANAGE · COMPETE</p>', unsafe_allow_html=True)
        st.title("NASCAR Sim")
        st.caption("Your team. Your decisions. A world of racing.")
        with st.container(border=True):
            render_career_controls()
        return
    backfill_world(world)
    current = route()
    if current["series"] not in world.series_states:
        current["series"] = next(iter(world.series_states))
    page = current["page"]
    with st.sidebar:
        st.markdown('<div class="sim-brand"><span>///</span> NASCAR SIM</div>', unsafe_allow_html=True)
        pages = [("Home", ":material/home:"), ("My Team", ":material/groups:"),
                 ("Competition", ":material/flag:"), ("News", ":material/newspaper:"),
                 ("History", ":material/history:"), ("Career & saves", ":material/save:")]
        if world.game_mode != "manager":
            pages = [p for p in pages if p[0] != "My Team"]
        for label, icon in pages:
            st.button(label, key=f"nav_{label}", icon=icon, width="stretch",
                      type="primary" if page == label else "secondary", on_click=navigate, args=(label,))
        st.divider()
        st.session_state.browse_series = current["series"]
        st.selectbox("Series", list(world.series_states), key="browse_series", on_change=change_series,
                     format_func=lambda sid: world.series_states[sid].series_name)
        if world.player_team_id:
            found = world.find_team(world.player_team_id)
            if found:
                st.caption("MANAGING")
                st.write(found[2].organization or found[2].name)
        st.caption(f"Save: {st.session_state.slot}")
        if st.button("Save progress", width="stretch"):
            save_game(world, st.session_state.slot)
            st.toast("Progress saved.")
    state = world.series_states[current["series"]]
    week = min(state.race_index + 1, len(state.schedule))
    phase = world.phase.replace("_", " ").title()
    st.caption(f"{state.series_name}  /  {world.year}  /  Week {week} of {len(state.schedule)}  /  {phase}")
    if page in {"Driver Profile", "Team Profile"}:
        st.button("← Back", on_click=go_back)
    if page == "Home":
        render_home(world, state, simulate_next_week)
    elif page == "Career & saves":
        nav_button("Continue career →", "Home", key="continue_career", primary=True)
        render_career_controls()
    elif page == "My Team":
        if world.phase in {"offseason_decisions", "offseason_complete"}:
            nav_button("Offseason decisions →", "Owner's Office", key="my_team_office", primary=True)
        if world.player_team_id:
            render_team_hq_tab(world)
        else:
            render_manager_offseason_controls(world)
    elif page == "News":
        render_news_tab(world, state)
    elif page == "Driver Profile":
        render_driver_profile_tab(state)
    elif page == "Team Profile":
        render_team_profile_tab(state)
    elif page == "Owner's Office":
        render_manager_offseason_controls(world)
        if world.phase == "offseason_complete":
            nav_button("Offseason recap & start season →", "Offseason", key="office_recap", primary=True)
    elif page == "Season Complete":
        render_season_complete_tab(world, state)
    elif page == "Offseason":
        render_offseason_tab(world, state)
    elif page in {"Competition", "History"}:
        views = (["Standings", "Race Results", "Season Results", "Driver Profile", "Team Profile"]
                 if page == "Competition" else ["Series History", "World History"])
        if page == "History" and world.phase in {"season_complete", "offseason_complete"}:
            views.append("Season Complete")
        if page == "History" and world.phase == "offseason_complete":
            views.append("Offseason")
        selected_view = page_tabs(views, key=f"views_{page}")
        renderers = {"Standings": lambda: render_standings_tab(state),
                     "Race Results": lambda: render_race_results_tab(state),
                     "Season Results": lambda: render_season_results_tab(state),
                     "Driver Profile": lambda: render_driver_profile_tab(state),
                     "Team Profile": lambda: render_team_profile_tab(state),
                     "Series History": lambda: render_history_tab(state),
                     "World History": lambda: render_world_history_tab(world),
                     "Season Complete": lambda: render_season_complete_tab(world, state),
                     "Offseason": lambda: render_offseason_tab(world, state)}
        renderers[selected_view]()


if __name__ == "__main__":
    main()
