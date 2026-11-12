"""Flask career application: routes, validated actions, and atomic save commits."""
from collections import OrderedDict
from copy import deepcopy
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from secrets import token_hex, compare_digest
from threading import RLock
import tempfile
from urllib.parse import parse_qsl

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, session, url_for

from engine.world_factory import SERIES_CONFIG, build_new_world, restart_single_season
from engine.race_sim import race_profile
from engine.season import POINTS, STAGE_POINTS
from engine.world_offseason import run_world_offseason
from engine.team_management import purchase_upgrade
from engine.manager_offseason import (
    STARTING_BUDGETS, prepare_manager_offseason, complete_manager_offseason,
    simulate_to_first_offseason, create_expansion_team, purchase_car,
    sign_sponsor, eligible_free_agents, driver_signing_cost, make_free_agent_offer,
    sign_free_agent, advance_free_agency_week,
)
from persistence.save_load import _world_from_dict, _world_to_dict
from game_service import backfill_world, simulate_next_week
from flask_views import page_context, market_payload, driver_name
from market_presenter import rating_grade, display_rating, rating_sort_value
from live_race_web import register_live_race

ROOT = Path(__file__).resolve().parent
PAGES = {"home", "career", "team", "competition", "driver", "team-profile", "news", "history", "office", "season", "offseason"}


@lru_cache(maxsize=1)
def setup_teams():
    world = build_new_world()
    return {sid: [{"id": t.id, "name": t.organization or t.name} for t in sorted(s.teams.values(), key=lambda t: t.organization or t.name)]
            for sid, s in world.series_states.items()}


def create_app(config=None):
    app = Flask(__name__, template_folder="flask_ui/templates", static_folder="flask_ui/static")
    app.config.update(SECRET_KEY=token_hex(32), SESSION_COOKIE_SAMESITE="Strict", SESSION_COOKIE_HTTPONLY=True,
                      MAX_CONTENT_LENGTH=65536, SAVE_DIR=ROOT / "saves")
    if config:
        app.config.update(config)
    register_live_race(app)
    sessions = OrderedDict()
    lock = RLock()

    def career():
        key = session.get("career")
        if key not in sessions:
            session["career"] = key = token_hex(24)
            sessions[key] = {"world": None, "slot": None, "stamp": None, "revision": 0, "strategy": "balanced"}
            if len(sessions) > 32:
                sessions.popitem(last=False)
        sessions.move_to_end(key)
        session.setdefault("csrf", token_hex(24))
        return sessions[key]

    def save_path(slot):
        if not isinstance(slot, str) or not re.fullmatch(r"[\w .-]{1,80}", slot) or slot.strip() != slot or slot.rstrip('. ') != slot or slot in {".", ".."}:
            raise ValueError("Use a save name of 1–80 letters, numbers, spaces, dashes or underscores.")
        if slot.split('.')[0].upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
            raise ValueError("Choose a different save name.")
        return Path(app.config["SAVE_DIR"]) / (slot + ".json")

    def stamp(path):
        return sha256(path.read_bytes()).hexdigest() if path.exists() else None

    def write_save(world, path, expected):
        # Check immediately before the atomic replacement as well as before work.
        path.parent.mkdir(parents=True, exist_ok=True)
        encoded = json.dumps(_world_to_dict(world), indent=2).encode('utf-8')
        fd, temp = tempfile.mkstemp(prefix=".career-", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, 'wb') as handle:
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            if stamp(path) != expected:
                raise ValueError("This save changed in another window or app. Load it again before continuing.")
            os.replace(temp, path)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)
        return sha256(encoded).hexdigest()

    def check_request(c):
        token = request.headers.get("X-CSRF-Token") or request.form.get("csrf", "")
        if not session.get("csrf") or not compare_digest(token, session["csrf"]):
            abort(403, "Your page has expired. Refresh and try again.")
        body = request.get_json(silent=True) if request.is_json else request.form
        if not isinstance(body, dict) and not hasattr(body, "get"):
            raise ValueError("Invalid request.")
        if str(body.get("revision")) != str(c["revision"]):
            raise ValueError("This page is out of date. Refresh before making another change.")
        return body

    def require_team(world, offseason=False):
        if world.game_mode != "manager":
            raise ValueError("This action requires a manager career.")
        found = world.find_team(world.player_team_id)
        if not found:
            raise ValueError("Create your expansion team first.")
        if offseason and world.phase not in {"offseason_decisions", "offseason_complete"}:
            raise ValueError("This action is only available in the offseason.")
        return found

    def points_table(text):
        if not text.strip():
            return None
        numbers = [int(v.strip()) for v in text.split(',')]
        if len(numbers) > 43 or not numbers or any(n < 0 for n in numbers):
            raise ValueError("Enter up to 43 non-negative whole numbers for the points table.")
        return numbers + [0] * (43 - len(numbers))

    def file_choices(folder, extension):
        return sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / 'data' / folder).glob('*.' + extension))

    def new_world(body):
        mode = body.get("mode", "manager")
        if mode not in {"manager", "expansion", "sandbox", "single_season"}:
            raise ValueError("Unknown career mode.")
        series = body.get("series", "cup")
        if series not in SERIES_CONFIG:
            raise ValueError("Unknown series.")
        single = mode == "single_season"
        team_id = body.get("team") if mode == "manager" else None
        if mode == "manager" and team_id not in {t['id'] for t in setup_teams()[series]}:
            raise ValueError("Select a team from the starting series.")
        overrides = {}
        if single:
            for field, folder, ext in [("roster", "rosters", "csv"), ("schedule", "schedules", "json")]:
                choice = body.get(field)
                if choice:
                    if choice not in file_choices(folder, ext):
                        raise ValueError("Select a listed roster or schedule.")
                    overrides['roster_csv' if field == 'roster' else 'schedule_json'] = str(ROOT / choice)
            overrides.update(series_id=series, stage_racing=body.get("stages") == "on",
                             finish_points=points_table(body.get("finish_points", "")), stage_points=points_table(body.get("stage_points", "")))
            if body.get('custom_race') == 'on':
                profile = race_profile(series)
                for key, value in profile.items():
                    if isinstance(value, (tuple, list)):
                        profile[key] = [float(body[f"setting_{key}_{i}"]) for i in (0, 1)]
                    else:
                        profile[key] = int(body[f"setting_{key}"]) if key == 'winner_pool' else float(body[f"setting_{key}"])
                overrides['race_profile'] = race_profile(series, profile)
        world = build_new_world("manager" if mode == "expansion" else mode, team_id,
                                championship_format=body.get("format", "chase"), **overrides)
        if mode == "expansion":
            simulate_to_first_offseason(world)
        return world

    def game_action(world, body, c):
        action = body.get("action")
        target = "home"
        message = "Progress saved."
        if action == "simulate":
            if world.phase != "season" or world.all_series_complete():
                raise ValueError("There are no races to simulate in this phase.")
            strategy = body.get("strategy", c["strategy"])
            if strategy not in {"balanced", "conservative", "aggressive"}:
                raise ValueError("Invalid race approach.")
            c["strategy"] = strategy
            simulate_next_week(world, strategy)
            target = "season" if world.phase == "season_complete" else "home"
        elif action == "upgrade":
            _, _, team = require_team(world)
            budget_before = team.current_budget
            success, message = purchase_upgrade(team, body.get("area"))
            if not success:
                raise ValueError(message)
            if world.game_mode == "manager":
                area = body.get("area")
                message = f"{area.replace('_', ' ').title()} upgraded · {rating_grade(getattr(team, area))} grade for ${budget_before - team.current_budget:,.0f}."
            target = "team"
        elif action == "offseason":
            if world.phase != "season_complete" or world.game_mode == "single_season":
                raise ValueError("An offseason is only available after a completed career season.")
            if world.game_mode == "manager" and world.find_team(world.player_team_id):
                prepare_manager_offseason(world)
                target = "office"
            else:
                run_world_offseason(world)
                target = "offseason"
        elif action == "expansion":
            if world.game_mode != "manager":
                raise ValueError("Expansion requires a manager career.")
            success, message, _ = create_expansion_team(world, body.get("series"), body.get("organization", ""), body.get("capital"), body.get("number", ""))
            if not success:
                raise ValueError(message)
            target = "office"
        elif action == "car":
            _, state, team = require_team(world, True)
            success, message, _ = purchase_car(state, team, body.get("number", ""))
            if not success:
                raise ValueError(message)
            target = "office"
        elif action == "sponsor":
            _, state, team = require_team(world, True)
            success, message = sign_sponsor(state, team.id, body.get("driver"), body.get("sponsor"),
                int(body.get("races", 0)), int(body.get("years", 1)), seed=world.year + len(team.sponsor_deals),
                credit_income=world.phase != "offseason_decisions")
            if not success:
                raise ValueError(message)
            target = "office"
        elif action in {"advance", "offer"}:
            sid, _, team = require_team(world, True)
            if action == "advance":
                results = advance_free_agency_week(world)
                message = f"Week complete: {sum(r['status'] == 'Accepted' for r in results)} accepted offer(s)."
            else:
                years, percent = body.get("years"), body.get("percent")
                if type(years) is not int or years not in (1, 2, 3) or type(percent) is not int or percent not in range(75, 126, 5):
                    raise ValueError("Choose a valid contract length and offer amount.")
                driver = next((d for _, _, d in eligible_free_agents(world, sid) if d.id == body.get("driver")), None)
                if driver is None:
                    raise ValueError("This driver is no longer available.")
                base = driver_signing_cost(driver, sid, years)
                cost = round(base * percent / 100) if world.phase == "offseason_decisions" else base
                method = make_free_agent_offer if world.phase == "offseason_decisions" else sign_free_agent
                success, message = method(world, team.id, driver.id, years, cost)
                if not success:
                    raise ValueError(message)
            target = "office"
        elif action == "finish_market":
            require_team(world, True)
            # Empty teams may proceed and recruit remaining free agents afterward.
            complete_manager_offseason(world)
            target = "offseason"
        elif action == "start_season":
            if world.phase != "offseason_complete":
                raise ValueError("Complete the offseason first.")
            if world.game_mode == "manager" and not require_team(world)[2].drivers:
                raise ValueError("Sign at least one driver before starting the season.")
            world.phase = "season"
            for state in world.series_states.values():
                state.phase = "season"
        elif action == "restart":
            world = restart_single_season(world)
        elif action != "save":
            raise ValueError("Unknown action.")
        return world, target, message

    @app.get("/")
    @app.get("/game/<page>")
    def screen(page="home"):
        with lock:
            c = career()
            if page not in PAGES:
                abort(404)
            world = c['world']
            if not world:
                page = 'career'
            series = request.args.get('series') or session.get('series') or (next(iter(world.series_states)) if world else 'cup')
            if world and series not in world.series_states:
                series = next(iter(world.series_states))
            session['series'] = series
            ctx = dict(page=page, world=world, series=series, c=c, csrf=session['csrf'], configs=SERIES_CONFIG,
                       budgets=STARTING_BUDGETS, name=driver_name, grade=rating_grade, rating_display=display_rating, rating_sort=rating_sort_value)
            if page == 'career':
                ctx.update(saves=sorted(p.stem for p in Path(app.config['SAVE_DIR']).glob('*.json')), setup_teams=setup_teams(),
                           rosters=file_choices('rosters','csv'), schedules=file_choices('schedules','json'),
                           profiles={sid:race_profile(sid) for sid in SERIES_CONFIG},
                           finish_defaults=','.join(map(str, POINTS)), stage_defaults=','.join(map(str, STAGE_POINTS)))
            if world:
                try:
                    ctx.update(page_context(world, series, page, request.args))
                except (ValueError, KeyError) as exc:
                    abort(404, str(exc))
            return render_template('game.html', **ctx)

    @app.get('/market')
    def market():
        with lock:
            c = career()
            if c['world'] is None:
                return redirect(url_for('screen', page='career'))
            try:
                require_team(c['world'], True)
            except ValueError as exc:
                flash(str(exc))
                return redirect(url_for('screen', page='office'))
            data = market_payload(c['world'])
            data.update(actionUrl='/market-action', revision=c['revision'], live=True)
            world = c['world']
            series = world.find_team(world.player_team_id)[0]
            return render_template('market.html', data=data, csrf=session['csrf'], live=True,
                                   world=world, c=c, series=series, page='market')

    @app.post('/action')
    @app.post('/market-action')
    def action():
        with lock:
            c = career()
            try:
                body = check_request(c)
                operation = body.get('action')
                if request.is_json and operation not in {'offer', 'advance'}:
                    raise ValueError('Unsupported market action.')
                updated = dict(c)
                if operation == 'load':
                    path = save_path(body.get('slot', ''))
                    raw = path.read_bytes()
                    world = _world_from_dict(json.loads(raw))
                    backfill_world(world)
                    updated.update(world=world, slot=path.stem, stamp=sha256(raw).hexdigest(), strategy='balanced')
                    target, message = 'home', 'Career loaded.'
                elif operation == 'new':
                    path = save_path(body.get('slot', ''))
                    expected = stamp(path)
                    if expected and body.get('overwrite') != 'on':
                        raise ValueError('That save already exists. Choose a new name or check Replace existing save.')
                    world = new_world(body)
                    updated.update(world=world, slot=path.stem, stamp=write_save(world, path, expected), strategy='balanced')
                    target, message = ('office' if world.phase == 'offseason_decisions' else 'home'), 'Career created.'
                else:
                    if c['world'] is None:
                        raise ValueError('Load or create a career first.')
                    path = save_path(c['slot'])
                    if stamp(path) != c['stamp']:
                        raise ValueError('This save changed elsewhere. Load it again before continuing.')
                    world, target, message = game_action(deepcopy(c['world']), body, updated)
                    updated.update(world=world, stamp=write_save(world, path, c['stamp']))
                updated['revision'] += 1
                c.update(updated)
                if operation in {'new', 'load'}:
                    found = c['world'].find_team(c['world'].player_team_id)
                    session['series'] = found[0] if found else next(iter(c['world'].series_states))
                if request.is_json:
                    data = market_payload(c['world'])
                    data.update(actionUrl='/market-action', revision=c['revision'], live=True)
                    return jsonify(data=data, message=message)
                flash(message)
                if operation in {'simulate', 'save'} and (operation == 'save' or c['world'].phase == 'season'):
                    origin = body.get('return_page')
                    if origin == 'market' and operation == 'save':
                        return redirect(url_for('market'), code=303)
                    if origin in PAGES:
                        query = {key: val for key, val in parse_qsl(body.get('return_query', ''))
                                 if key in {'series', 'id', 'view', 'race'}}
                        query.setdefault('series', session.get('series'))
                        return redirect(url_for('screen', page=origin, **query), code=303)
                return redirect(url_for('screen', page=target, series=session.get('series')), code=303)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                if request.is_json:
                    return jsonify(error=str(exc)), 400
                flash(str(exc), 'error')
                target = request.form.get('return_page', 'career')
                return redirect(url_for('screen', page=target if target in PAGES else 'career'), code=303)

    @app.template_filter('money')
    def money(value):
        return f"${value:,.0f}"

    return app
