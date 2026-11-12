"""Managed-career rating presentation checks with temporary saves."""
from pathlib import Path
import re
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from test_flask_game import FlaskGameTests
from market_presenter import display_rating, rating_grade, rating_stars, rating_sort_value


class ManagerRatingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        FlaskGameTests.setUpClass()

    def setUp(self):
        self.game = FlaskGameTests()
        self.game.setUp()
        self.addCleanup(self.game.doCleanups)

    def test_formatter_preserves_stats_and_other_modes(self):
        for mode in ['sandbox', 'single_season']:
            self.assertEqual(display_rating(84.6, 'Overall', mode), 85)
            self.assertEqual(display_rating(84.4, 'Avg driver rating', mode), 84)
            for key in ['Overall', 'Equipment', 'Consistency', 'Potential', 'old_ovr']:
                self.assertEqual(display_rating(84, key, mode), 84)
        for key in ['Points', 'Age', 'Budget', 'Contract', 'Wins']:
            self.assertEqual(display_rating(84, key, 'manager'), 84)
        for key in ['Overall', 'old_ovr', 'new_ovr', 'Avg driver rating']:
            self.assertEqual(display_rating(84, key, 'manager'), rating_stars(84))
        for key in ['Equipment', 'Reliability', 'Pit crew', 'Short Intermediate', 'Clutch']:
            self.assertEqual(display_rating(84, key, 'manager'), 'B')
        self.assertEqual(display_rating('?', 'Potential', 'manager'), '?')
        for potential in [0, 84, 99, 'A+', None]:
            self.assertEqual(display_rating(potential, 'Potential', 'manager'), '?')
        self.assertLess(rating_sort_value('B+'), rating_sort_value('A-'))
        self.assertLess(rating_sort_value('★★★☆☆'), rating_sort_value('★★★★☆'))

    def test_profiles_rosters_and_lookups_by_mode(self):
        for mode in ['manager', 'sandbox', 'single_season']:
            with self.subTest(mode=mode):
                world=self.game.initial
                from copy import deepcopy
                world=deepcopy(world);world.game_mode=mode
                self.game.install(world)
                state=world.series_states['cup']
                team=next(iter(state.teams.values()))
                driver=team.drivers[0]
                profile=self.game.client.get('/game/driver?id='+driver.id).text
                key=next(iter(driver.ratings));label=key.replace('_',' ').title()
                actual=re.search(r'<dt>'+label+r'</dt><dd>(.*?)</dd>',profile).group(1)
                expected=rating_grade(driver.ratings[key]) if mode=='manager' else str(driver.ratings[key])
                self.assertEqual(actual,expected)
                if mode=='manager':
                    self.assertIn(rating_stars(driver.overall()),profile)
                    self.assertIn('<dt>Potential</dt><dd>?</dd>',profile)
                else:
                    self.assertIn(f'<dt>Potential</dt><dd>{driver.potential}</dd>',profile)
                team_profile=self.game.client.get('/game/team-profile?id='+team.id).text
                expected=rating_grade(team.equipment) if mode=='manager' else str(team.equipment)
                self.assertIn('<small>Equipment</small><strong>'+expected+'</strong>',team_profile)
                for view in ['drivers','teams']:
                    response=self.game.client.get('/game/competition?view='+view)
                    self.assertEqual(response.status_code,200)
                    if mode=='manager':
                        self.assertRegex(response.text,r'data-sort-value="[1-5]">\s*[★☆]{5}')
                        if view=='drivers':
                            from flask_views import lookup_context
                            entries=lookup_context(world,state,'drivers')['lookup_rows']
                            self.assertTrue(all(row['Potential']=='?' for row in entries))
                            self.assertIn('data-sort-value="?">',response.text)
                    else:
                        self.assertNotIn('★',response.text)

    def test_offseason_reports_and_upgrade_message(self):
        world=self.game.install()
        response=self.game.post('upgrade',area='equipment')
        self.assertIn('grade for $',response.text)
        self.assertNotRegex(response.text,r'Equipment improved to \d+')
        world.last_world_offseason_summary={'global_signings':[{'name':'Example','overall':84.25,'potential':92}], 'series':{'cup':{'progression':[{'name':'Example','old_ovr':82.1,'new_ovr':84.25,'delta':2.15}]}}}
        world.phase='offseason_complete';self.game.install(world)
        report=self.game.client.get('/game/offseason').text
        self.assertIn(rating_stars(84.25),report)
        self.assertNotIn('84.25',report)
        self.assertNotIn('82.1',report)
        self.assertIn('Improved',report)
        self.assertRegex(report,r'data-sort-value="\?">\s*\?')


if __name__=='__main__':
    unittest.main()
