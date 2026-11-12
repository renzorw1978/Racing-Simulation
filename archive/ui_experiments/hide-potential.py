from pathlib import Path
root=Path(__file__).resolve().parents[2]
stage=Path(__file__).resolve().parent/'hide-potential';stage.mkdir(exist_ok=True)
presenter=(root/'market_presenter.py').read_text(encoding='utf-8')
anchor='    if mode != "manager" or not isinstance(value, (int, float)) or isinstance(value, bool):'
assert anchor in presenter
presenter=presenter.replace(anchor,'    if mode == "manager" and field.lower().replace("_", " ").strip() == "potential":\n        return "?"\n'+anchor)
(stage/'market_presenter.py').write_text(presenter,encoding='utf-8')
views=(root/'flask_views.py').read_text(encoding='utf-8').replace('"Potential": "?" if scouted else d.potential','"Potential": "?" if world.game_mode == "manager" else d.potential')
(stage/'flask_views.py').write_text(views,encoding='utf-8')
lookup=(root/'flask_ui/templates/_lookup.html').read_text(encoding='utf-8').replace('Free-agent potential remains unknown.','Driver potential remains unknown until scouting is available.')
(stage/'_lookup.html').write_text(lookup,encoding='utf-8')
