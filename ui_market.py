"""Managed-career recruiting board and contract controls."""
import streamlit as st

from engine.manager_offseason import (
    FREE_AGENCY_WEEKS, eligible_free_agents, driver_signing_cost,
    free_agent_interest, make_free_agent_offer, sign_free_agent,
)


from market_presenter import market_rows


MARKET_JS = """
export default function(component) {
    const {parentElement: root, data, setTriggerValue} = component;
    const make = (tag, text, cls) => {
        const el = document.createElement(tag); el.textContent = text;
        if (cls) el.className = cls; return el;
    };
    const preview = root.querySelector('.preview');
    function show(row) {
        preview.replaceChildren();
        preview.append(make('small', 'DRIVER PREVIEW'), make('h3', row.name));
        preview.append(make('div', `${row.stars}  ·  Age ${row.age}  ·  Potential ?`, 'stars'));
        preview.append(make('p', `${row.previous} · Last finish ${row.finish} · ${row.wins} wins`));
        const grades = make('div', '', 'grades');
        Object.entries(row.grades).forEach(([label, grade]) => {
            const item = make('span', label + ' '); item.append(make('b', grade)); grades.append(item);
        });
        preview.append(grades);
    }
    const selected = data.rows.find(r => r.id === data.selected) || data.rows[0];
    if (selected) show(selected);
    const body = root.querySelector('tbody'); body.replaceChildren();
    data.rows.forEach(row => {
        const tr = document.createElement('tr');
        tr.className = row.id === data.selected ? 'selected' : '';
        tr.onmouseenter = () => show(row);
        tr.onmouseleave = () => { if(selected) show(selected); };
        const name = document.createElement('td');
        const select = make('button', row.name, 'driver');
        select.onclick = () => setTriggerValue('selected', row.id);
        select.onfocus = () => show(row);
        select.onblur = () => { if(selected) show(selected); };
        select.setAttribute('aria-pressed', String(row.id === data.selected));
        name.append(select, make('small', row.series + ' · Age ' + row.age)); tr.append(name);
        tr.append(make('td', row.stars, 'stars'), make('td', '?'));
        const ratings = document.createElement('td');
        ['Short', 'Road', 'Consistency'].forEach(label => ratings.append(make('small', `${label} ${row.grades[label] || '—'}`)));
        tr.append(ratings);
        const chance = document.createElement('td');
        if (row.signed) { chance.textContent = '—'; }
        else {
            const track = make('div', '', 'track');
            track.setAttribute('role', 'meter'); track.setAttribute('aria-label', 'Signing likelihood');
            track.setAttribute('aria-valuenow', row.chance); track.setAttribute('aria-valuemin', '0'); track.setAttribute('aria-valuemax', '100');
            const fill = make('div', '', 'fill'); fill.style.width = row.chance + '%';
            fill.style.background = row.chance < 40 ? '#ce4444' : row.chance < 65 ? '#b88018' : '#249764';
            track.append(fill); chance.append(track, make('small', row.chance + '%'));
        }
        tr.append(chance, make('td', row.status, 'status'));
        const action = document.createElement('td'); const button = make('button', row.signed ? 'Signed' : 'Offer');
        button.disabled = row.signed || row.status === 'Offer pending' || !data.canOffer;
        button.onclick = () => setTriggerValue('selected', row.id); action.append(button); tr.append(action);
        body.append(tr);
    });
}
"""

_market_board = st.components.v2.component(
    "racing_driver_market",
    html='<section class="preview" aria-label="Driver preview"></section><p class="hint">Hover or focus a name to preview all ratings. Select a driver to prepare an offer.</p><div class="scroll" tabindex="0" role="region" aria-label="Free agents"><table><thead><tr><th>Driver</th><th>Overall</th><th>Potential</th><th>Ratings</th><th>Likelihood</th><th>Status / team</th><th>Contract</th></tr></thead><tbody></tbody></table></div>',
    css="""
    :host {font-family:var(--st-font,sans-serif);color:var(--st-text-color,#233349);}
    .preview {border:1px solid #dce4ee;border-radius:10px;padding:16px;background:var(--st-secondary-background-color,#f4f7fb);min-height:155px;}
    h3 {margin:6px 0;font-size:23px;} p {margin:9px 0;font-size:13px;}
    small {font-size:11px;} .hint {color:#63748b;} .stars {color:#bd861c;white-space:nowrap;letter-spacing:1px;}
    .grades {display:flex;flex-wrap:wrap;gap:8px 16px;font-size:12px;}
    .grades b {margin-left:5px;} .scroll {max-height:360px;overflow:auto;border-block:1px solid #dce4ee;}
    table {width:100%;border-collapse:collapse;font-size:12px;text-align:left;}
    th {position:sticky;top:0;background:var(--st-secondary-background-color,#f4f7fb);z-index:1;white-space:nowrap;}
    th,td {padding:10px 8px;border-bottom:1px solid #e4eaf1;} td small {display:block;margin-top:3px;}
    tr.selected {background:var(--st-secondary-background-color,#edf4ff);} tbody tr:hover {background:var(--st-secondary-background-color,#f4f7fb);}
    button {font:inherit;border:1px solid #cbd8e9;border-radius:5px;padding:6px 10px;background:var(--st-background-color,white);color:var(--st-primary-color,#2563c7);cursor:pointer;}
    button.driver {border:0;padding:0;text-align:left;min-width:115px;font-weight:600;background:transparent;}
    button:disabled {opacity:.5;cursor:default;} button:focus-visible {outline:2px solid #3278d8;outline-offset:2px;}
    .track {width:75px;height:6px;border-radius:5px;background:#f0dedb;overflow:hidden;} .fill {height:100%;border-radius:5px;}
    .status {min-width:105px;max-width:170px;}
    """, js=MARKET_JS,
)


def render_market(world, series_id, state, team, save):
    pending = world.pending_expansion_offseason or {}
    staged = world.phase == "offseason_decisions"
    week = int(pending.get("market_week", 1))
    open_seats = sum(e.driver_id is None for e in state.entries_for_team(team.id))
    rows = market_rows(world, team.id)
    if not rows:
        st.info("No drivers are available in this market.")
        return
    selection_key = f"manager_free_agent_{team.id}"
    ids = {r["id"] for r in rows}
    if st.session_state.get(selection_key) not in ids:
        st.session_state[selection_key] = rows[0]["id"]
    selected = st.session_state[selection_key]
    left, right = st.columns([2.3, 1], gap="medium")
    with right:
        with st.container(border=True):
            row = next(r for r in rows if r["id"] == selected)
            st.markdown("#### Contract offer")
            st.write(row["name"])
            if row["signed"]:
                st.info(row["status"])
                st.button("Offer unavailable", disabled=True, key=f"locked_offer_{team.id}")
                years = 1
            else:
                driver = next(d for _, _, d in eligible_free_agents(world, series_id) if d.id == selected)
                years = st.select_slider("Contract length", options=[1, 2, 3], value=1,
                                         key=f"manager_contract_years_{team.id}")
                base = driver_signing_cost(driver, series_id, years)
                percent = st.slider("Offer (% of asking price)", 75, 125, 100, step=5,
                                    key=f"market_pay_{team.id}_{selected}") if staged else 100
                cost = round(base * percent / 100) if staged else base
                st.write(f"**Your offer: ${cost:,}**")
                st.caption(f"Asking: ${base:,} · {years} year(s). Total upfront cost, charged only when signed.")
                if staged:
                    interest = free_agent_interest(world, team.id, selected, years, cost)
                    chance = interest["likelihood"]
                    st.progress(chance / 100, text=f"{chance}% signing likelihood")
                    st.caption(f"Pay adjustment: {interest['pay_bonus']:+d} percentage points (maximum ±5).")
                else:
                    st.caption("The weekly market has ended. Remaining free agents can be signed directly at their asking price.")
                blocked = row["status"] == "Offer pending" or open_seats <= 0 or team.current_budget < cost or (staged and week > FREE_AGENCY_WEEKS)
                if open_seats <= 0:
                    st.caption("Buy another car to open a driver seat.")
                elif team.current_budget < cost:
                    st.caption("Your budget cannot cover this offer.")
                if row["status"] == "Offer pending":
                    st.caption("An offer is already pending for this driver.")
                label = f"Make Week {week} offer · ${cost:,}" if staged else f"Sign driver · ${cost:,}"
                key = f"offer_driver_{team.id}" if staged else f"sign_driver_{team.id}"
                if st.button(label, key=key, disabled=blocked, type="primary"):
                    action = make_free_agent_offer if staged else sign_free_agent
                    success, message = action(world, team.id, selected, years, offer_cost=cost)
                    if success:
                        save(world, st.session_state.slot)
                        st.rerun()
                    else:
                        st.warning(message)
    with left:
        st.caption("Overall: ★–★★★★★ · Ratings: A+ to F · Potential is unknown.")
        if staged:
            st.caption("Table odds use the asking price and selected contract length.")
        rows = market_rows(world, team.id, years)
        result = _market_board(data={"rows": rows, "selected": selected,
                                    "canOffer": open_seats > 0 and (not staged or week <= FREE_AGENCY_WEEKS)},
                               key=f"market_board_{team.id}", on_selected_change=lambda: None)
        if result.selected in ids and result.selected != selected:
            st.session_state[selection_key] = result.selected
            st.rerun()
