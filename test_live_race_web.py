"""Live race HTTP boundaries: CSRF, isolation, stale tabs, validation and lifecycle."""
from copy import deepcopy
import unittest

from flask_game import create_app
from live_race_web import race_world
from persistence.save_load import _world_to_dict


class LiveRaceWebTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'TESTING': True})
        self.client = self.app.test_client()
        self.assertEqual(self.client.get('/single-race').status_code, 200)
        with self.client.session_transaction() as s:
            self.token = s['csrf']
        s = race_world().series_states['cup']
        self.setup = dict(action='start', series='cup', track='charlotte',
                          driver=s.active_driver_ids()[0], laps=40, seed=42)

    def post(self, body, client=None):
        return (client or self.client).post('/api/single-race', json=body,
            headers={'X-CSRF-Token': self.token})

    def test_page_assets_and_navigation_without_career(self):
        self.assertIn('Single Race', self.client.get('/').text)
        self.assertIn('Take the headset', self.client.get('/single-race').text)
        for file in ['single_race.css', 'single_race.js']:
            response = self.client.get('/static/' + file)
            self.assertEqual(response.status_code, 200)
            response.close()

    def test_csrf_validation_and_session_isolation(self):
        self.assertEqual(self.client.post('/api/single-race', json=self.setup).status_code, 403)
        self.assertEqual(self.post(self.setup).status_code, 200)
        other = self.app.test_client()
        self.assertIsNone(other.get('/api/single-race').json['state'])
        self.assertIsNotNone(self.client.get('/api/single-race').json['state'])
        self.assertEqual(self.post({**self.setup, 'track':'missing'}).status_code, 409)

    def test_full_field_caution_exposes_and_accepts_restart_lane_preference(self):
        state=self.post(self.setup).json['state']
        count=len(race_world().series_states['cup'].active_driver_ids())
        self.assertEqual(state['field_size'],count)
        state=self.post(dict(action='test-caution',race_id=state['race_id'],revision=state['revision'])).json['state']
        self.assertTrue(state['caution'])
        self.assertEqual(len(state['caution_order']),count)
        result=self.post(dict(action='choose',lane='outside',race_id=state['race_id'],revision=state['revision']))
        self.assertEqual(result.status_code,200)
        updated=result.json['state']
        player=next(c for c in updated['cars'] if c['id']==updated['player_id'])
        self.assertEqual(player['restart_preference'],'outside')
        self.assertIsNone(player['restart_lane'])
        invalid=self.post(dict(action='choose',lane='middle',race_id=updated['race_id'],revision=updated['revision']))
        self.assertEqual(invalid.status_code,400)
        self.assertEqual(self.client.get('/api/single-race').json['state'],updated)

    def test_charlotte_400_lap_setup_exposes_full_tank_pit_target(self):
        state=self.post({**self.setup,'laps':400}).json['state']
        self.assertEqual(state['laps'],400)
        self.assertEqual(state['fuel_capacity'],55)
        self.assertTrue(all(c['fuel']==55 for c in state['cars']))
        call=self.post(dict(action='pit',tires='four',fuel=55,adjust='none',
                            race_id=state['race_id'],revision=state['revision']))
        self.assertEqual(call.status_code,200)
        player=next(c for c in call.json['state']['cars'] if c['id']==state['player_id'])
        self.assertEqual(player['pit_plan']['fuel'],55)

    def test_track_maps_available_with_sources_and_matching_track_ids(self):
        response = self.client.get('/static/track_maps/manifest.json')
        self.assertEqual(response.status_code, 200)
        entries = response.json
        response.close()
        series=race_world().series_states
        expected={t.id for s in series.values() for t in s.schedule if t and t.track_type!='road'}
        self.assertEqual({e['id'] for e in entries}, expected)
        for entry in entries:
            response = self.client.get('/static/track_maps/' + entry['file'])
            self.assertEqual(response.status_code, 200)
            data = response.json
            response.close()
            self.assertEqual(data['id'], entry['id'])
            self.assertEqual(data['racing_line'][0], data['racing_line'][-1])
            if entry['id']=='illinois':
                self.assertEqual(data['source']['provider'],'Illinois State Fair')
                self.assertIn('approximate',data['source']['modifications'])
            else:
                self.assertTrue(data['source']['racing_way_ids'])
                self.assertEqual(data['source']['license'], 'ODbL-1.0')
            sid=next(sid for sid,s in series.items() if any(t and t.id==entry['id'] for t in s.schedule))
            state = self.post({**self.setup, 'series':sid,'driver':series[sid].active_driver_ids()[0],
                'track':entry['id']}).json['state']
            self.assertEqual(state['track_id'], entry['id'])
            self.assertEqual(state['track'], data['name'])
            self.setup.update(race_id=state['race_id'], revision=state['revision'])

    def test_stale_revision_rejected_and_race_id_changes(self):
        initial = self.post(self.setup).json['state']
        fields = dict(race_id=initial['race_id'], revision=initial['revision'])
        response = self.post(dict(action='advance', seconds=10, **fields))
        self.assertEqual(response.status_code, 200)
        current = response.json['state']
        stale = self.post(dict(action='advance', seconds=10, **fields))
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json['state'], current)
        new = self.post({**self.setup, 'race_id':current['race_id'], 'revision':current['revision']}).json['state']
        self.assertNotEqual(initial['race_id'], new['race_id'])
        self.assertEqual(self.post(dict(action='mode', mode='push', **fields)).status_code, 409)

    def test_invalid_inputs_are_atomic(self):
        for bad in [{'laps':0}, {'laps':True}, {'laps':401}, {'caution_laps':3},{'caution_laps':True}, {'series':'bogus'}, {'track':'missing'},
                    {'seed':-1}, {'driver':'missing'}, {'seed':1.5}]:
            self.assertEqual(self.post({**self.setup, **bad}).status_code, 400, bad)
        state = self.post(self.setup).json['state']
        fields = dict(race_id=state['race_id'], revision=state['revision'])
        for body in [dict(action='advance', seconds=181), dict(action='mode', mode='bad'),
                     dict(action='pit', tires='four', fuel=56, adjust='none')]:
            self.assertEqual(self.post({**body, **fields}).status_code, 400)
            self.assertEqual(state, self.client.get('/api/single-race').json['state'])

    def test_complete_http_race_leaves_world_unchanged(self):
        before = deepcopy(_world_to_dict(race_world()))
        state = self.post({**self.setup, 'laps':10}).json['state']
        for _ in range(12):
            response = self.post(dict(action='advance', seconds=180,
                                      race_id=state['race_id'], revision=state['revision']))
            self.assertEqual(response.status_code, 200)
            state = response.json['state']
            if state['finished']:
                break
        self.assertTrue(state['finished'])
        self.assertEqual(before, _world_to_dict(race_world()))


if __name__ == '__main__':
    unittest.main()
