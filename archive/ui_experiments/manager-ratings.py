from pathlib import Path
root=Path(__file__).resolve().parents[2]
stage=Path(__file__).resolve().parent/'manager-ratings'
stage.mkdir(exist_ok=True)
presenter=(root/'market_presenter.py').read_text(encoding='utf-8')
presenter+='''

def rating_stars(value):
    """Use the same five-star buckets as free agency."""
    count = max(1, min(5, int(float(value) / 20 + .5)))
    return "★" * count + "☆" * (5 - count)


def display_rating(value, field, mode):
    """Format rating fields only; statistics, money and engine values stay intact."""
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
'''
# One shared star definition for the market and every other view.
presenter=presenter.replace('"stars": "★" * stars + "☆" * (5 - stars),','"stars": rating_stars(driver.overall()),')
presenter=presenter.replace('            stars = max(1, min(5, int(driver.overall() / 20 + .5)))\n','')
(stage/'market_presenter.py').write_text(presenter,encoding='utf-8')
views=(root/'flask_views.py').read_text(encoding='utf-8')
views=views.replace('            display = rating_grade if scouted else lambda v: v','            display = lambda v: v  # Mode-specific formatting is shared by all templates.')
(stage/'flask_views.py').write_text(views,encoding='utf-8')
app=(root/'flask_game.py').read_text(encoding='utf-8')
app=app.replace('from market_presenter import rating_grade','from market_presenter import rating_grade, display_rating, rating_sort_value')
app=app.replace('name=driver_name, grade=rating_grade)', 'name=driver_name, grade=rating_grade, rating_display=display_rating, rating_sort=rating_sort_value)')
old='''            success, message = purchase_upgrade(team, body.get("area"))
            if not success:
                raise ValueError(message)
            target = "team"'''
new='''            budget_before = team.current_budget
            success, message = purchase_upgrade(team, body.get("area"))
            if not success:
                raise ValueError(message)
            if world.game_mode == "manager":
                area = body.get("area")
                message = f"{area.replace('_', ' ').title()} upgraded · {rating_grade(getattr(team, area))} grade for ${budget_before - team.current_budget:,.0f}."
            target = "team"'''
assert old in app;app=app.replace(old,new)
(stage/'flask_game.py').write_text(app,encoding='utf-8')
game=(root/'flask_ui/templates/game.html').read_text(encoding='utf-8')
game=game.replace('{% macro value(v) -%}','{% macro value(v, field="") -%}')
game=game.replace('{{ value(item) }}</span>','{{ value(item, key) }}</span>')
game=game.replace('{{ value(item) }}{% if not loop.last %}', '{{ value(item, field) }}{% if not loop.last %}')
game=game.replace("{{ '—' if v is none else v }}", "{{ '—' if v is none else rating_display(v,field,world.game_mode) }}",1)
game=game.replace('{% set v=row.get(col) %}', '{% set v=rating_display(row.get(col),col,world.game_mode) %}')
old="{{ grade_order[v] if grade_order is defined and v is string and v in grade_order else v if v is not none else '' }}"
assert old in game;game=game.replace(old,'{{ rating_sort(v) }}')
game=game.replace('{{ value(v) }}','{{ value(v,col) }}')
game=game.replace("{{ grade(v) if world.game_mode=='manager' and not driver_team else v }}", "{{ rating_display(v,key if key is defined else label,world.game_mode) }}",1)
# The second rating loop uses label, not the track-key loop variable.
game=game.replace("{{ grade(v) if world.game_mode=='manager' and not driver_team else v }}", "{{ rating_display(v,label,world.game_mode) }}")
game=game.replace("else driver.potential }}", "else rating_display(driver.potential,'Potential',world.game_mode) }}")
game=game.replace('<h3>Ratings</h3><dl class="ratings">','<h3>Ratings</h3><dl class="ratings"><dt>Overall</dt><dd>{{ rating_display(driver.overall(),\'Overall\',world.game_mode) }}</dd>')
game=game.replace('<small>{{ label }}</small><strong>{{ v }}</strong>', '<small>{{ label }}</small><strong>{{ rating_display(v,label,world.game_mode) }}</strong>')
game=game.replace('<strong>{{ item.rating }}</strong>', '<strong>{{ rating_display(item.rating,item.area,world.game_mode) }}</strong>')
(stage/'game.html').write_text(game,encoding='utf-8')
lookup=(root/'flask_ui/templates/_lookup.html').read_text(encoding='utf-8')
lookup=lookup.replace("'Free-agent ratings use scouting grades; their potential is unknown.' if view=='drivers' and world.game_mode=='manager'", "'Overall ratings use stars; specific ratings use A+–F grades. Free-agent potential remains unknown.' if world.game_mode=='manager'")
(stage/'_lookup.html').write_text(lookup,encoding='utf-8')
