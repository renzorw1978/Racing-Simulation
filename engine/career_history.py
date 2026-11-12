"""Read-only career reports, including legacy season summaries and retired drivers."""
from copy import deepcopy


LEADERBOARD_STATS = (
    'Championships', 'Wins', 'Starts', 'Top 5', 'Top 10', 'Points',
    'Avg finish', 'Win %', 'Top 5 %', 'Top 10 %', 'DNFs', 'DNF %', 'Seasons',
)


def all_time_leaderboard(world, series, stat='Championships'):
    """Rank recorded career results in one series, including the unarchived season."""
    if stat not in LEADERBOARD_STATS:
        stat = 'Championships'
    archives = season_archives(world)
    seasons = [(year, info) for (year, sid), info in sorted(archives.items()) if sid == series]
    state = world.series_states[series]
    if (state.year, series) not in archives:
        seasons.append((state.year, {'current': True, 'standings': [
            {'driver_id': d.id, 'name': f'{d.first_name} {d.last_name}',
             'starts': d.starts, 'wins': d.wins, 'top5': d.top5, 'top10': d.top10,
             'points': d.points, 'dnfs': d.dnf_count,
             'avg_finish': d.avg_finish if d.starts else None}
            for d in state.drivers.values() if d.starts > 0]}))
    drivers = {}
    fields = {'Starts': 'starts', 'Wins': 'wins', 'Top 5': 'top5',
              'Top 10': 'top10', 'Points': 'points', 'DNFs': 'dnfs'}
    for _, info in seasons:
        participants = [row for row in info.get('standings', []) if participated(row)]
        for position, row in enumerate(participants, 1):
            did = row.get('driver_id')
            if not did:
                continue
            total = drivers.setdefault(did, dict(driver_id=did, Driver=row.get('name', did),
                Championships=0, Seasons=0, **{label: 0 for label in fields},
                _finish_sum=0, _finish_known=True))
            total['Driver'] = row.get('name') or total['Driver']
            total['Seasons'] += 1
            total['Championships'] += int(position == 1 and not info.get('current'))
            for label, field in fields.items():
                value = row.get(field)
                total[label] = total[label] + value if total[label] is not None and value is not None else None
            if row.get('starts') is not None and row.get('avg_finish') is not None:
                total['_finish_sum'] += row['starts'] * row['avg_finish']
            else:
                total['_finish_known'] = False
    rows = list(drivers.values())
    for row in rows:
        starts = row['Starts']
        finish_sum = row.pop('_finish_sum')
        finish_known = row.pop('_finish_known')
        row['Avg finish'] = round(finish_sum / starts, 2) if starts and finish_known else None
        for label, numerator in [('Win %', 'Wins'), ('Top 5 %', 'Top 5'),
                                 ('Top 10 %', 'Top 10'), ('DNF %', 'DNFs')]:
            row[label] = round(100 * row[numerator] / starts, 2) if starts and row[numerator] is not None else None
    lower_is_better = stat in {'Avg finish', 'DNFs', 'DNF %'}
    rows.sort(key=lambda row: (row[stat] is None,
        (row[stat] if lower_is_better else -row[stat]) if row[stat] is not None else 0,
        row['Driver'].casefold(), row['driver_id']))
    last_value = None
    rank = None
    for position, row in enumerate(rows, 1):
        if row[stat] is not None and (rank is None or row[stat] != last_value):
            rank = position
        row['Rank'] = rank if row[stat] is not None else None
        last_value = row[stat]
    return rows


def participated(row):
    if row.get('starts') is not None:
        return row['starts'] > 0
    # Old summaries omitted starts but recorded average finish only for participants.
    return row.get('avg_finish') is not None or any(row.get(k, 0) for k in ('points', 'wins', 'top5', 'top10'))


def season_archives(world):
    """Combine world and legacy series archives once per year/series without editing saves."""
    archive = {}
    for season in world.past_world_seasons:
        for sid, info in season.get('series', {}).items():
            archive[(season['year'], sid)] = info
    for sid, state in world.series_states.items():
        for info in state.past_seasons:
            archive.setdefault((info.get('year', state.year), sid), info)
    return archive


def clean_world_history(world):
    years = {}
    for (year, sid), original in sorted(season_archives(world).items(), reverse=True):
        info = deepcopy(original)
        rows = [dict(row) for row in info.get('standings', []) if participated(row)]
        for position, row in enumerate(rows, 1):
            row['position'] = position
        info['standings'] = rows
        info['champion_id'] = rows[0].get('driver_id') if rows else None
        info['champion_name'] = rows[0].get('name') if rows else None
        years.setdefault(year, {'year': year, 'series': {}})['series'][sid] = info
    # Retain the game's series order in each year.
    for season in years.values():
        season['series'] = dict(sorted(season['series'].items(), key=lambda x: list(world.series_states).index(x[0]) if x[0] in world.series_states else len(world.series_states)))
    return list(years.values())


def resolve_driver(world, driver_id, preferred_series):
    """An ID stays valid across series transfers and after retirement."""
    series_order = [preferred_series] + [sid for sid in world.series_states if sid != preferred_series]
    for sid in series_order:
        state = world.series_states.get(sid)
        if state and driver_id in state.drivers:
            d = state.drivers[driver_id]
            return {'driver': d, 'profile_series': sid, 'profile_name': f'{d.first_name} {d.last_name}', 'archived_driver': False}
    for (_, sid), info in sorted(season_archives(world).items(), reverse=True):
        for row in info.get('standings', []):
            if row.get('driver_id') == driver_id:
                return {'driver': None, 'profile_series': sid, 'profile_name': row.get('name', driver_id), 'archived_driver': True}
    raise ValueError('Driver not found in current rosters or career history.')


def driver_career(world, driver_id):
    records = {}
    for (year, sid), info in season_archives(world).items():
        participants = [r for r in info.get('standings', []) if participated(r)]
        for position, row in enumerate(participants, 1):
            if row.get('driver_id') == driver_id:
                records[(sid, year)] = {'Year': year, 'Status': 'Complete', 'Team': row.get('team') or '—',
                    'Rank': position, 'Starts': row.get('starts'), 'Wins': row.get('wins', 0),
                    'Top 5': row.get('top5', 0), 'Top 10': row.get('top10', 0),
                    'Avg finish': row.get('avg_finish'), 'DNFs': row.get('dnfs'), 'Points': row.get('points', 0)}
    from engine.season import standings_order
    for sid, state in world.series_states.items():
        d = state.drivers.get(driver_id)
        if not d or d.starts == 0 or (sid, state.year) in records:
            continue
        team = state.teams.get(d.team_id)
        order = standings_order(state)
        records[(sid, state.year)] = {'Year': state.year, 'Status': 'Current',
            'Team': (team.organization or team.name) if team else '—',
            'Rank': order.index(driver_id) + 1 if driver_id in order else None,
            'Starts': d.starts, 'Wins': d.wins, 'Top 5': d.top5, 'Top 10': d.top10,
            'Avg finish': round(d.avg_finish, 2), 'DNFs': d.dnf_count, 'Points': d.points}
    groups = []
    all_series = list(world.series_states) + sorted({sid for sid, _ in records} - set(world.series_states))
    for sid in all_series:
        rows = [row for (series, _), row in sorted(records.items()) if series == sid]
        if not rows:
            continue
        totals = {'Seasons': len(rows)}
        for key in ['Starts', 'Wins', 'Top 5', 'Top 10', 'DNFs']:
            totals[key] = sum(row[key] for row in rows) if all(row[key] is not None for row in rows) else None
        totals['Championships'] = sum(row['Rank'] == 1 and row['Status'] == 'Complete' for row in rows)
        if totals['Starts'] and all(row['Avg finish'] is not None for row in rows):
            totals['Avg finish'] = round(sum(row['Avg finish'] * row['Starts'] for row in rows) / totals['Starts'], 2)
        else:
            totals['Avg finish'] = None
        groups.append({'series': sid, 'rows': rows, 'totals': totals})
    return groups
