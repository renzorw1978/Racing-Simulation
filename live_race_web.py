"""Session-isolated live-race routes, separate from career save transactions."""
from collections import OrderedDict
from functools import lru_cache
from secrets import compare_digest, token_hex
from threading import RLock

from flask import Blueprint, jsonify, render_template, request, session

from engine.live_race import LiveRace
from engine.world_factory import build_new_world, SERIES_CONFIG


@lru_cache(maxsize=1)
def race_world():
    # Used read-only. LiveRace copies every mutable race attribute into its cars.
    return build_new_world()


def register_live_race(app):
    bp = Blueprint('live_race', __name__)
    races = OrderedDict()
    lock = RLock()

    def identity():
        session.setdefault('live_race_key', token_hex(24))
        session.setdefault('csrf', token_hex(24))
        return session['live_race_key']

    def current():
        key = identity()
        if key in races:
            races.move_to_end(key)
        return races.get(key)

    def payload(race):
        data = race.snapshot()
        data['race_id'] = race.web_id
        return data

    @bp.get('/single-race')
    def screen():
        with lock:
            identity()
            world = race_world()
            choices = {}
            for sid, state in world.series_states.items():
                tracks = {t.id: t for t in state.schedule if t and t.track_type != 'road'}
                choices[sid] = dict(name=SERIES_CONFIG[sid]['series_name'],
                    tracks=[dict(id=t.id, name=t.name,
                        race_type='superspeedway' if t.track_type in {'super', 'superspeedway'} else
                                  'short' if t.track_type in {'short', 'short_intermediate'} else 'speedway')
                            for t in sorted(tracks.values(), key=lambda t: t.name)],
                    drivers=[dict(id=did, name=f'{state.drivers[did].first_name} {state.drivers[did].last_name}')
                             for did in sorted(state.active_driver_ids(), key=lambda did: state.drivers[did].last_name)])
            return render_template('single_race.html', choices=choices, csrf=session['csrf'])

    @bp.get('/api/single-race')
    def state():
        with lock:
            race = current()
            return jsonify(state=payload(race) if race else None)

    @bp.post('/api/single-race')
    def action():
        with lock:
            key = identity()
            token = request.headers.get('X-CSRF-Token', '')
            if not compare_digest(token.encode('utf-8'), session['csrf'].encode('utf-8')):
                return jsonify(error='Your page has expired. Refresh and try again.'), 403
            body = request.get_json(silent=True)
            if not isinstance(body, dict):
                return jsonify(error='Expected a JSON object.'), 400
            try:
                operation = body.get('action')
                race = current()
                if operation == 'start':
                    # Prevent a second stale tab from silently replacing a newer race.
                    if race and (body.get('race_id') != race.web_id or body.get('revision') != race.revision):
                        return jsonify(error='Race changed in another tab. Latest state loaded.', state=payload(race)), 409
                    sid = body.get('series', 'cup')
                    if sid not in SERIES_CONFIG:
                        raise ValueError('Choose a listed series.')
                    state = race_world().series_states[sid]
                    tracks = {t.id: t for t in state.schedule if t and t.track_type != 'road'}
                    if body.get('track') not in tracks:
                        raise ValueError('Choose a listed oval track.')
                    seed = body.get('seed', 1)
                    if type(seed) is not int or not 0 <= seed <= 999999999:
                        raise ValueError('Seed must be a whole number from 0 to 999999999.')
                    race = LiveRace(state, tracks[body['track']], body.get('driver'), body.get('laps', 40), seed,
                                    body.get('caution_laps',4))
                    race.web_id = token_hex(12)
                    races[key] = race
                    races.move_to_end(key)
                    while len(races) > 32:
                        races.popitem(last=False)
                else:
                    if race is None:
                        return jsonify(error='No active race. Start a new race.', state=None), 409
                    if body.get('race_id') != race.web_id or body.get('revision') != race.revision:
                        return jsonify(error='Race changed in another tab. Latest state loaded.', state=payload(race)), 409
                    if operation == 'advance':
                        race.advance(body.get('seconds', .5), until_event=body.get('until_event') is True)
                    else:
                        race.command(operation, body)
                    race.revision += 1
                return jsonify(state=payload(race))
            except (ValueError, TypeError, KeyError) as exc:
                return jsonify(error=str(exc)), 400

    app.register_blueprint(bp)
