"""Full Flask career checks using temporary saves only."""
from copy import deepcopy
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from flask_game import create_app, setup_teams
from engine.world_factory import build_new_world
from engine.manager_offseason import prepare_manager_offseason
from persistence.save_load import _world_to_dict, _world_from_dict


class FlaskGameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.initial = build_new_world('manager', setup_teams()['cup'][0]['id'], championship_format='chase')

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.app = create_app({'TESTING':True, 'SAVE_DIR':self.root})
        self.client = self.app.test_client()
        self.client.get('/')

    def fields(self, client=None):
        client = client or self.client
        response = client.get('/game/career')
        with client.session_transaction() as session:
            token = session['csrf']
        revision = re.search(r'name="revision" value="(\d+)"', response.text).group(1)
        return {'csrf':token, 'revision':revision}

    def post(self, action, **data):
        return self.client.post('/action', data={**self.fields(), 'action':action, **data}, follow_redirects=True)

    def install(self, world=None, slot='test'):
        world = deepcopy(world or self.initial)
        (self.root / (slot+'.json')).write_text(json.dumps(_world_to_dict(world)), encoding='utf-8')
        response = self.post('load', slot=slot)
        self.assertEqual(response.status_code, 200)
        self.assertIn('Career loaded.', response.text)
        return world

    def saved(self):
        return _world_from_dict(json.loads((self.root/'test.json').read_text(encoding='utf-8')))

    def market_action(self, action, **kwargs):
        fields = self.fields()
        return self.client.post('/market-action', json={'action':action, 'revision':fields['revision'], **kwargs}, headers={'X-CSRF-Token':fields['csrf']})

    def test_all_screens_and_profiles(self):
        self.install()
        self.post('simulate', strategy='aggressive')
        for series in self.initial.series_states:
            for page in ['home','team','competition','news','history','office','season','offseason','career']:
                self.assertEqual(self.client.get(f'/game/{page}?series={series}').status_code, 200, (page,series))
            for view in ['standings','races','results','schedule','drivers','teams','bonus']:
                self.assertEqual(self.client.get(f'/game/competition?series={series}&view={view}').status_code,200)
            state = self.initial.series_states[series]
            for page, identity in [('driver',next(iter(state.drivers))),('team-profile',next(iter(state.teams)))]:
                self.assertEqual(self.client.get(f'/game/{page}?series={series}&id={identity}').status_code,200)
        self.assertEqual(self.client.get('/game/driver?id=missing').status_code,404)
        self.assertEqual(self.client.get('/game/not-a-page').status_code,404)
        for asset in ('game.js','game.css','market.js','market.css'):
            response = self.client.get('/static/'+asset)
            self.assertEqual(response.status_code,200)
            response.close()

    def test_simulation_strategy_and_reload(self):
        self.install()
        self.post('simulate', strategy='conservative')
        saved = self.saved()
        for sid,state in saved.series_states.items():
            self.assertEqual(state.race_index, self.initial.series_states[sid].race_index+1)
        self.assertEqual(saved.series_states['cup'].race_history[-1]['manager_strategy'],'conservative')
        self.post('load',slot='test')
        self.post('simulate',strategy='balanced')
        self.assertEqual(self.saved().series_states['cup'].race_index,2)

    def test_duplicate_submission_and_external_save_conflict(self):
        self.install()
        fields = {**self.fields(),'action':'simulate'}
        self.client.post('/action',data=fields)
        response = self.client.post('/action',data=fields,follow_redirects=True)
        self.assertIn('out of date',response.text)
        self.assertEqual(self.saved().series_states['cup'].race_index,1)
        path=self.root/'test.json'
        data=json.loads(path.read_text());data['year']=2099;path.write_text(json.dumps(data))
        response=self.post('simulate')
        self.assertIn('changed elsewhere',response.text)
        self.assertEqual(json.loads(path.read_text())['year'],2099)

    def test_csrf_paths_and_modes(self):
        self.assertEqual(self.client.post('/action',data={'action':'new'}).status_code,403)
        for slot in ['../escape','CON','bad/name','bad.']:
            response=self.post('new',slot=slot,mode='sandbox')
            self.assertNotIn('Career created.',response.text)
        self.assertEqual(list(self.root.glob('*.json')),[])
        self.post('new',slot='test',mode='sandbox',format='playoffs',series='cup')
        self.assertEqual(self.saved().game_mode,'sandbox')
        self.assertIn('requires a manager career',self.post('upgrade',area='equipment').text)
        self.assertIn('already exists',self.post('new',slot='test',mode='sandbox').text)

    def test_single_season_custom_scoring_replay_and_no_offseason(self):
        response=self.post('new',slot='test',mode='single_season',series='arca',format='playoffs',finish_points='10,5,1',stage_points='0')
        self.assertIn('Career created.',response.text)
        world=self.saved();state=world.series_states['arca']
        self.assertEqual(state.finish_points[:4],[10,5,1,0])
        self.assertFalse(state.stage_racing)
        self.assertFalse(state.economy_enabled)
        self.assertEqual(state.championship_format,'full_season')
        state.schedule=state.schedule[:2]
        self.install(world)
        self.post('simulate');self.post('simulate')
        self.assertEqual(self.saved().phase,'season_complete')
        self.assertIn('only available',self.post('offseason').text)
        self.post('restart')
        self.assertEqual(self.saved().phase,'season')
        self.assertEqual(self.saved().series_states['arca'].race_index,0)
        self.assertEqual(self.saved().series_states['arca'].finish_points[:3],[10,5,1])

    def test_manager_market_offseason_and_start(self):
        world=deepcopy(self.initial)
        for driver in world.find_team(world.player_team_id)[2].drivers:
            driver.contract_years=1
        prepare_manager_offseason(world,seed=42)
        world.find_team(world.player_team_id)[2].current_budget=100_000_000
        self.install(world)
        response=self.client.get('/market')
        self.assertEqual(response.status_code,200)
        data=json.loads(re.search(r'<script id="initial-data" type="application/json">(.*?)</script>',response.text,re.S).group(1))
        row=next(r for r in data['rows'] if not r['signed'])
        result=self.market_action('offer',driver=row['id'],years=2,percent=110)
        self.assertEqual(result.status_code,200)
        with patch('engine.manager_offseason.random.Random') as rng:
            rng.return_value.randint.return_value=1
            self.assertEqual(self.market_action('advance').status_code,200)
        self.assertEqual(self.saved().find_team(world.player_team_id)[2].current_budget,100_000_000-row['quotes']['2']['offers']['110']['cost'])
        self.market_action('advance');self.market_action('advance')
        self.assertEqual(self.post('finish_market').status_code,200)
        self.assertEqual(self.saved().phase,'offseason_complete')
        self.assertEqual(self.client.get('/market').status_code,200)
        self.assertEqual(self.client.get('/game/offseason').status_code,200)
        self.post('start_season')
        self.assertEqual(self.saved().phase,'season')
        self.assertEqual(self.client.get('/market').status_code,302)

    def test_sandbox_season_transition(self):
        world=deepcopy(self.initial);world.game_mode='sandbox';world.player_team_id=None
        for state in world.series_states.values():
            state.schedule=[next(t for t in state.schedule if t)]
        self.install(world)
        self.post('simulate')
        self.assertEqual(self.saved().phase,'season_complete')
        self.post('offseason')
        self.assertEqual(self.saved().phase,'offseason_complete')
        for sid in world.series_states:
            self.assertEqual(self.client.get('/game/offseason?series='+sid).status_code,200)
        self.post('start_season')
        self.assertEqual(self.saved().phase,'season')

    def test_upgrades_sponsors_and_cars(self):
        world=deepcopy(self.initial)
        team=world.find_team(world.player_team_id)[2]
        team.current_budget=100_000_000
        self.install(world)
        before=team.equipment
        self.post('upgrade',area='equipment')
        self.assertEqual(self.saved().find_team(team.id)[2].equipment,before+1)
        self.assertIn('only available',self.post('car',number='99').text)

    def test_sessions_do_not_share_a_loaded_world(self):
        self.install()
        other=self.app.test_client()
        self.assertIn('Create a new career',other.get('/').text)
        self.assertNotIn('test.json',other.get('/').text)
        response=other.post('/action',data={**self.fields(other),'action':'simulate'},follow_redirects=True)
        self.assertIn('Load or create',response.text)

    def test_shared_header_simulation_keeps_page_and_profile(self):
        self.install()
        home = self.client.get('/game/home').text
        self.assertNotIn('class="header-sim-form"', home)
        for page in ['team','competition','news','history','career','driver','team-profile','office']:
            html = self.client.get('/game/'+page).text
            self.assertIn('class="header-sim-form"',html,page)
            self.assertIn('aria-label="Main navigation"',html,page)
        did=next(iter(self.initial.series_states['cup'].drivers))
        response=self.post('simulate', return_page='driver', return_query=f'series=cup&id={did}')
        self.assertIn('DRIVER PROFILE',response.text)
        self.assertEqual(self.saved().series_states['cup'].race_index,1)
        response=self.post('simulate', return_page='competition', return_query='series=arca&view=races')
        self.assertEqual(response.request.args.get('view'),'races')
        self.assertEqual(self.saved().series_states['arca'].race_index,2)
        self.assertIn('ARCA',response.text)

    def test_live_market_uses_shared_shell_and_all_grades(self):
        world=deepcopy(self.initial)
        prepare_manager_offseason(world, seed=42)
        self.install(world)
        response=self.client.get('/market')
        self.assertEqual(response.status_code,200)
        self.assertIn('aria-label="Main navigation"',response.text)
        self.assertIn('class="header-sim-form"',response.text)
        self.assertIn('disabled title="Race simulation resumes',response.text)
        self.assertIn('id="market-headers"',response.text)
        self.assertIn('market_sort.js',response.text)
        data=json.loads(re.search(r'<script id="initial-data" type="application/json">(.*?)</script>',response.text,re.S).group(1))
        expected={'Intermediate','Short Intermediate','Short','Road','Speedway','Super','Consistency','Aggression','Clutch'}
        self.assertTrue(data['rows'])
        for row in data['rows']:
            self.assertTrue(expected <= set(row['grades']))
            self.assertEqual(row['potential'],'?')


if __name__=='__main__':
    unittest.main()
