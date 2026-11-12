"""Career archive participation, cross-series links and retired profiles."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from test_flask_game import FlaskGameTests
from engine.career_history import clean_world_history, driver_career, resolve_driver, all_time_leaderboard
from engine.season_transition import build_season_summary
from persistence.save_load import _world_to_dict, _world_from_dict


class CareerHistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        FlaskGameTests.setUpClass()

    def setUp(self):
        self.world=deepcopy(FlaskGameTests.initial)

    def archive(self, year, sid, rows):
        self.world.past_world_seasons.append({'year':year,'series':{sid:{'year':year,'champion_name':rows[0]['name'],'standings':rows}}})

    def row(self, identity='retired-id', **extra):
        return dict(driver_id=identity,name='Archived Driver',points=200,wins=2,top5=4,top10=7,avg_finish=12.5,**extra)

    def test_new_summary_excludes_nonparticipants_but_keeps_zero_points(self):
        state=self.world.series_states['cup']
        drivers=list(state.drivers.values())
        for d in drivers:d.starts=0;d.points=0
        drivers[0].starts=2;drivers[0].finish_pos_sum=20;drivers[0].points=10
        drivers[1].starts=1;drivers[1].finish_pos_sum=30
        summary=build_season_summary(state)
        self.assertEqual(len(summary['standings']),2)
        zero=next(r for r in summary['standings'] if r['driver_id']==drivers[1].id)
        self.assertEqual(zero['points'],0);self.assertEqual(zero['starts'],1)
        self.assertIn('dnfs',zero);self.assertIn('team',zero)

    def test_legacy_cleanup_is_read_only(self):
        active=self.row();zero=self.row('zero-id');zero.update(points=0,wins=0,top5=0,top10=0,avg_finish=30)
        free=dict(driver_id='free-id',name='Never raced',points=0,wins=0,top5=0,top10=0,avg_finish=None)
        self.archive(2026,'cup',[active,zero,free])
        before=deepcopy(self.world.past_world_seasons)
        rows=clean_world_history(self.world)[0]['series']['cup']['standings']
        self.assertEqual([r['driver_id'] for r in rows],['retired-id','zero-id'])
        self.assertEqual(self.world.past_world_seasons,before)

    def test_career_groups_missing_stats_and_no_double_count(self):
        d=next(iter(self.world.series_states['cup'].drivers.values()))
        self.archive(self.world.year,'cup',[self.row(d.id,starts=12,dnfs=1)])
        self.archive(self.world.year-1,'trucks',[self.row(d.id)])
        self.world.series_states['cup'].past_seasons=[self.world.past_world_seasons[0]['series']['cup']]
        d.starts=12;d.wins=2;d.points=200
        groups=driver_career(self.world,d.id)
        cup=next(g for g in groups if g['series']=='cup');trucks=next(g for g in groups if g['series']=='trucks')
        self.assertEqual(len(cup['rows']),1);self.assertEqual(cup['totals']['Starts'],12)
        self.assertIsNone(trucks['totals']['Starts'])
        self.assertEqual(cup['totals']['Wins'],2)
        self.assertEqual(driver_career(_world_from_dict(_world_to_dict(self.world)),d.id),groups)

    def test_transferred_and_retired_driver_routes(self):
        d=next(iter(self.world.series_states['cup'].drivers.values()))
        self.archive(2025,'cup',[self.row(d.id),self.row()])
        self.world.series_states['cup'].drivers.pop(d.id)
        target=next(s for s in self.world.series_states if s!='cup')
        self.world.series_states[target].drivers[d.id]=d;d.team_id=None
        self.assertEqual(resolve_driver(self.world,d.id,'cup')['profile_series'],target)
        self.assertTrue(resolve_driver(self.world,'retired-id','cup')['archived_driver'])
        game=FlaskGameTests();game.setUp();self.addCleanup(game.doCleanups);game.install(self.world)
        for identity in [d.id,'retired-id']:
            response=game.client.get('/game/driver?series=cup&view=career&id='+identity)
            self.assertEqual(response.status_code,200)
            self.assertIn('Career stats',response.text);self.assertIn('2025',response.text)
        self.assertEqual(game.client.get('/game/driver?id=nonexistent').status_code,404)
        self.assertIn('Archived Driver',game.client.get('/game/driver?id=retired-id').text)

    def test_existing_recap_routes_filter_legacy_rows(self):
        self.archive(2025,'cup',[self.row(),dict(driver_id='free-id',name='Never raced',points=0,wins=0,top5=0,top10=0,avg_finish=None)])
        game=FlaskGameTests();game.setUp();self.addCleanup(game.doCleanups);game.install(self.world)
        for route in ['history','season']:
            response=game.client.get('/game/'+route)
            self.assertEqual(response.status_code,200)
            self.assertNotIn('Never raced',response.text)
            self.assertIn('id=retired-id',response.text)
            self.assertIn('view=career',response.text)

    def test_leaderboard_combines_current_and_archives_without_duplicates(self):
        state = self.world.series_states['cup']
        d = next(iter(state.drivers.values()))
        self.archive(state.year-1, 'cup', [self.row(d.id, starts=10, dnfs=1)])
        state.past_seasons = [deepcopy(self.world.past_world_seasons[0]['series']['cup'])]
        self.archive(state.year-1, 'trucks', [self.row(d.id, starts=30, dnfs=8)])
        d.starts=2; d.wins=1; d.top5=1; d.top10=2; d.points=60; d.finish_pos_sum=10; d.dnf_count=0
        before = _world_to_dict(self.world)
        rows = all_time_leaderboard(self.world, 'cup', 'Wins')
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row['Championships'], row['Seasons'], row['Starts'], row['Wins']), (1, 2, 12, 3))
        self.assertEqual((row['Top 5'], row['Top 10'], row['Points'], row['DNFs']), (5, 9, 260, 1))
        self.assertEqual(row['Avg finish'], 11.25)
        self.assertEqual((row['Win %'], row['Top 5 %'], row['Top 10 %'], row['DNF %']), (25, 41.67, 75, 8.33))
        self.assertEqual(_world_to_dict(self.world), before)
        self.archive(state.year, 'cup', [self.row(d.id, starts=2, dnfs=0)])
        row = all_time_leaderboard(self.world, 'cup')[0]
        self.assertEqual((row['Starts'], row['Wins'], row['Championships']), (12, 4, 2))

    def test_leaderboard_legacy_unknowns_retirees_ties_and_ranking(self):
        legacy=self.row('legacy')
        fast=self.row('fast', starts=10, dnfs=0); fast.update(wins=4, avg_finish=5)
        tied=self.row('tied', starts=20, dnfs=2); tied.update(wins=4, avg_finish=10)
        free=dict(driver_id='free', name='Never raced', starts=0, points=0)
        self.archive(2025,'cup',[legacy,fast,tied,free])
        rows=all_time_leaderboard(self.world,'cup','Wins')
        self.assertEqual([r['driver_id'] for r in rows], ['fast','tied','legacy'])
        self.assertEqual([r['Rank'] for r in rows], [1,1,3])
        legacy_row=rows[-1]
        for stat in ['Starts','DNFs','Avg finish','Win %','Top 5 %','Top 10 %','DNF %']:
            self.assertIsNone(legacy_row[stat])
        self.assertEqual(legacy_row['Championships'],1)
        rows=all_time_leaderboard(self.world,'cup','Avg finish')
        self.assertEqual([r['driver_id'] for r in rows], ['fast','tied','legacy'])
        self.assertIsNone(rows[-1]['Rank'])
        self.assertEqual(all_time_leaderboard(self.world,'cup','bad-stat'), all_time_leaderboard(self.world,'cup'))
        self.assertEqual(all_time_leaderboard(self.world,'arca'), [])

    def test_leaderboard_history_route_and_series_filter(self):
        self.archive(2025,'cup',[self.row(starts=10,dnfs=1)])
        game=FlaskGameTests();game.setUp();self.addCleanup(game.doCleanups);game.install(self.world)
        response=game.client.get('/game/history?series=cup&stat=Wins')
        self.assertEqual(response.status_code,200)
        self.assertIn('data-panel="all-time-leaderboard"', response.text)
        self.assertIn('id="all-time-leaderboard"', response.text)
        self.assertIn('value="Wins" selected', response.text)
        self.assertIn('id=retired-id', response.text)
        self.assertIn('Top 10 %', response.text)
        self.assertEqual(game.client.get('/game/history?stat=unknown').status_code,200)
        response=game.client.get('/game/history?series=arca')
        self.assertIn('No recorded starts in this series yet.', response.text)
        leaderboard_html=response.text.split('<section id="all-time-leaderboard"',1)[1]
        self.assertNotIn('id=retired-id', leaderboard_html)


if __name__=='__main__':unittest.main()
