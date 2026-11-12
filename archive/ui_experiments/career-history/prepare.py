from pathlib import Path
stage=Path(__file__).resolve().parent;root=stage.parents[2]
views=(root/'flask_views.py').read_text(encoding='utf-8')
views='from engine.career_history import clean_world_history, resolve_driver, driver_career\n'+views
start=views.index('    if page == "driver":')
end=views.index('    if page == "team-profile":',start)
views=views[:start]+'''    if page in {"history", "season"}:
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
'''+views[end:]
(stage/'flask_views.py').write_text(views,encoding='utf-8')
game=(root/'flask_ui/templates/game.html').read_text(encoding='utf-8')
game=game.replace('sid=none, finish_columns=none)', 'sid=none, finish_columns=none, driver_view=none)')
game=game.replace("id=row.get('_driver') or row.get('driver_id'))", "id=row.get('_driver') or row.get('driver_id'),view=driver_view)")
start=game.index("{% elif page=='driver' %}");end=game.index("{% elif page=='team-profile' %}",start)
game=game[:start]+"{% elif page=='driver' %}\n{% include '_driver_profile.html' %}\n"+game[end:]
start=game.index('<section id="world-history"');end=game.index("{% elif page=='office' %}",start)
game=game[:start]+'''<section id="world-history" class="tab-panel" hidden>{% include '_world_history.html' %}</section>
'''+game[end:]
game=game.replace("{% if world.past_world_seasons %}{% set summary=world.past_world_seasons[-1].series.get(series,{}) %}", "{% if season_history %}{% set summary=season_history[0].series.get(series,{}) %}")
game=game.replace("{{ table(summary.get('standings',[])) }}", "{{ table(summary.get('standings',[]),['position','name','starts','points','wins','top5','top10','avg_finish','dnfs'],driver_view='career') }}")
(stage/'game.html').write_text(game,encoding='utf-8')
css=(root/'flask_ui/static/dense-ui.css').read_text(encoding='utf-8')+'''
/* Four consistent series reports per year, with local scrolling. */
.year-history-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.year-history-grid>section{height:320px;min-width:0;display:flex;flex-direction:column;overflow:hidden}
.year-history-grid h3{min-height:48px;flex-shrink:0;margin:0 0 8px}
.year-history-grid h3 small{display:block;margin-top:5px}
.year-history-grid .table-scroll{flex:1;min-height:0;max-height:none;overflow:auto;overscroll-behavior:contain}
.year-history-grid .report-scroll th{position:sticky;top:0;z-index:2}
.career-history-grid{display:grid;gap:12px}.career-history-grid>section{min-width:0}
.career-history-grid .home-summary{margin:8px 0;gap:8px 18px}
@media(min-width:1700px){.year-history-grid{grid-template-columns:repeat(4,minmax(0,1fr))}}
@media(max-width:700px){.year-history-grid{grid-template-columns:1fr}}
'''
(stage/'dense-ui.css').write_text(css,encoding='utf-8')
