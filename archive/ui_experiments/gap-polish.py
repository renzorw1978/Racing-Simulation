from pathlib import Path
root=Path(__file__).resolve().parents[2]
stage=Path(__file__).resolve().parent/'gap-polish';stage.mkdir(exist_ok=True)
presenter=(root/'market_presenter.py').read_text(encoding='utf-8')
anchor='    if mode != "manager" or not isinstance(value, (int, float)) or isinstance(value, bool):'
assert anchor in presenter
presenter=presenter.replace(anchor,'''    if mode != "manager" and field.lower().replace("_", " ").strip() in {"overall", "old ovr", "new ovr", "ovr", "avg driver rating"} and isinstance(value, (int, float)) and not isinstance(value, bool):
        return round(value)
'''+anchor)
(stage/'market_presenter.py').write_text(presenter,encoding='utf-8')
game=(root/'flask_ui/templates/game.html').read_text(encoding='utf-8')
anchor="{% else %}{{ '—' if v is none else rating_display(v,field,world.game_mode) }}{% endif %}"
assert anchor in game
game=game.replace(anchor,"{% elif field in ['Gap','Status / gap'] and v|float > 0 %}+{{ v|string|replace('+','') }}\n"+anchor,1)
(stage/'game.html').write_text(game,encoding='utf-8')
css=(root/'flask_ui/static/dense-ui.css').read_text(encoding='utf-8')
css+='\n/* Cell borders win collapsed-table border conflicts at the qualifying cutoff. */\n.sortable tbody tr.cut-line>td{border-top:2px dotted var(--muted)}\n'
(stage/'dense-ui.css').write_text(css,encoding='utf-8')
