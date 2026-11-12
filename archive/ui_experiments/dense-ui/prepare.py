from pathlib import Path
stage=Path(__file__).resolve().parent
root=stage.parents[2]
game=(root/'flask_ui/templates/game.html').read_text(encoding='utf-8')
def replace(old,new):
    global game
    assert old in game, old[:120]
    game=game.replace(old,new,1)
replace('{% macro table(records, columns=none, short=false, sid=none) -%}', '{% macro table(records, columns=none, short=false, sid=none, finish_columns=none) -%}')
replace('<td class="', '''<td class="{% if finish_columns and col in finish_columns %}{{ 'finish-dnf' if v=='DNF' else 'finish-empty' if v is not number else 'finish-win' if v==1 else 'finish-top5' if v<=5 else 'finish-top10' if v<=10 else 'finish-top20' if v<=20 else 'finish-top30' if v<=30 else 'finish-rest' }} {% endif %}''')
replace('data-sort-value="{{ v if v is not none else \'\' }}"', 'data-sort-value="{{ grade_order[v] if grade_order is defined and v is string and v in grade_order else v if v is not none else \'\' }}"')
start=game.index('<details><summary>Custom points</summary>')
end=game.index('</details>',start)+len('</details>')
game=game[:start]+"{% include '_points_editor.html' %}"+game[end:]
replace("{% elif view=='results' %}{{ table(result_rows) }}", """{% elif view=='results' %}<div class="result-legend"><span class="finish-win">1st</span><span class="finish-top5">2–5</span><span class="finish-top10">6–10</span><span class="finish-top20">11–20</span><span class="finish-top30">21–30</span><span class="finish-rest">31+</span><span class="finish-dnf">DNF</span></div><div class="results-matrix">{{ table(result_rows,finish_columns=finish_columns) }}</div>""")
start=game.index("{% elif view=='drivers' %}")
end=game.index("{% elif view=='bonus' %}",start)
game=game[:start]+"{% elif view in ['drivers','teams'] %}{% include '_lookup.html' %}\n"+game[end:]
start=game.index('<section class="card padded section-gap"><details open><summary>Global signings')
end=game.index('</section>',start)+len('</section>')
game=game[:start]+"{% include '_offseason_reports.html' %}"+game[end:]
# Historical season reports remain visible in columns, rather than collapsible.
replace("{% for sid,info in season.series.items() %}<details><summary>{{ configs[sid].series_name if sid in configs else sid }} · {{ info.champion_name }}</summary>{{ table(info.standings,sid=sid) }}</details>{% endfor %}", """<div class="recap-grid">{% for sid,info in season.series.items() %}<section class="card padded"><h3>{{ configs[sid].series_name if sid in configs else sid }} · {{ info.champion_name }}</h3>{{ table(info.standings,sid=sid) }}</section>{% endfor %}</div>""")
# Place final results and contract decisions alongside each other.
replace("{% elif page=='season' %}<h1>Season review · {{ world.year }}</h1>","{% elif page=='season' %}<h1>Season review · {{ world.year }}</h1><div class=\"season-review-grid\"><div>")
replace("{% if world.game_mode!='single_season' %}<section class=\"card padded section-gap\"><h3>Contract outlook</h3>","</div><div>{% if world.game_mode!='single_season' %}<section class=\"card padded\"><h3>Contract outlook</h3>")
start=game.index('<h3>Contract outlook</h3>')
end=game.index("{% elif page=='offseason' %}",start)
game=game[:end]+"</div></div>\n"+game[end:]
replace('</head>', '<link rel="stylesheet" href="{{ url_for(\'static\',filename=\'dense-ui.css\') }}"></head>')
replace('</body>', '<script src="{{ url_for(\'static\',filename=\'dense-ui.js\') }}" defer></script></body>')
(stage/'game.html').write_text(game,encoding='utf-8')
views=(root/'flask_views.py').read_text(encoding='utf-8')
views=views.replace('from market_presenter import market_rows','from market_presenter import market_rows, rating_grade')
views=views.replace('ctx["result_rows"], _ = build_season_results_rows(state)','ctx["result_rows"], ctx["finish_columns"] = build_season_results_rows(state)')
anchor='        elif view == "bonus":'
assert anchor in views
views=views.replace(anchor,'''        elif view in {"drivers", "teams"}:
            ctx.update(lookup_context(world, state, view))
'''+anchor)
views+='''

def lookup_context(world, state, view):
    """Dense lookup tables, preserving free-agent scouting visibility."""
    grades = {grade: 13 - index for index, grade in enumerate(
        ["A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "D-", "F"])}
    records = []
    if view == "drivers":
        rating_keys = list(dict.fromkeys(key for d in state.drivers.values() for key in d.ratings))
        labels = {key: key.replace("_", " ").title() for key in rating_keys}
        for d in state.drivers.values():
            team = state.teams.get(d.team_id)
            scouted = world.game_mode == "manager" and team is None
            display = rating_grade if scouted else lambda v: v
            row = {"_driver": d.id, "_team": d.team_id, "Driver": driver_name(d),
                   "Team": (team.organization or team.name) if team else "Free agent",
                   "Age": d.age, "Overall": display(round(d.overall()))}
            row.update({labels[key]: display(d.ratings[key]) if key in d.ratings else "—" for key in rating_keys})
            row.update({label: display(getattr(d, key)) for label, key in
                        [("Consistency", "consistency"), ("Aggression", "aggression"), ("Clutch", "clutch")]})
            row.update({"Potential": "?" if scouted else d.potential,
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
'''
(stage/'flask_views.py').write_text(views,encoding='utf-8')
