import csv
from pathlib import Path
import tempfile
import unittest

from analysis.lap_time_analysis import (
    ObservedRace, add_drop_off, build_summary_rows, read_real_laps,
    run_lap_time_analysis,
)
from engine.world_factory import build_new_world


class LapTimeAnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.state = build_new_world().series_states['cup']
        cls.track = next(t for t in cls.state.schedule if t and t.id == 'charlotte')

    def race(self):
        r = ObservedRace(self.state, self.track, 'cup_d11', 10, 42)
        r.cars = [r.player]
        r.rng.random = lambda: .5
        return r

    def test_observes_actual_crossings_and_automates_player_strategy(self):
        r = self.race(); c = r.player
        c.progress = 0; c.lap_started = 0
        r.advance(120)
        self.assertGreaterEqual(len(r.lap_rows), 3)
        self.assertEqual([row['lap'] for row in r.lap_rows], list(range(1, len(r.lap_rows)+1)))
        for row in r.lap_rows:
            self.assertAlmostEqual(row['lap_time_s'], row['lap_end_s']-row['lap_start_s'], places=5)
            self.assertTrue(row['clean_green'])
        self.assertAlmostEqual(r.lap_rows[-1]['lap_time_s'], c.last_lap, places=5)
        c.fuel = 1
        r.advance(.25)
        self.assertIsNotNone(c.pit_plan)

    def test_caution_lap_is_flagged_and_tire_service_resets_stint(self):
        r = self.race(); c = r.player
        c.progress = .99; c.lap_started = 0
        r.begin_caution('Analysis flag test'); r.advance(3)
        self.assertTrue(r.lap_rows[0]['yellow'])
        self.assertFalse(r.lap_rows[0]['clean_green'])
        self.assertIsNone(r.lap_rows[0]['green_tire_age'])
        r.green_age = 12
        c.service = dict(tires='four', fuel=55, adjust='none')
        r.apply_service(c)
        self.assertEqual((r.stint, r.green_age), (1, 0))
        c.service = dict(tires='none', fuel=55, adjust='none')
        r.apply_service(c)
        self.assertEqual(r.stint, 1)

    def test_actual_pit_crossings_are_excluded_from_the_degradation_curve(self):
        r = self.race(); c = r.player
        c.progress = 0; c.lap_started = 0; c.fuel = 1
        r.advance(160)
        self.assertGreater(c.stops, 0)
        self.assertTrue(any(row['pit'] for row in r.lap_rows))
        self.assertTrue(all(not row['clean_green'] for row in r.lap_rows if row['pit']))
        clean = [row for row in r.lap_rows if row['clean_green'] and row['stint']==1]
        self.assertTrue(clean)
        self.assertEqual(clean[0]['green_tire_age'], 0)

    def test_drop_off_excludes_flags_and_compares_clean_samples(self):
        rows = add_drop_off([dict(sim=0, lap=i+1, stint=0, lap_time_s=t,
            clean_green=i<4, green_tire_age=i if i<4 else None)
            for i,t in enumerate([30,31,32,33,90])])
        self.assertEqual(rows[3]['drop_off_s'], 2)
        self.assertIsNone(rows[4]['drop_off_s'])
        real = add_drop_off([dict(lap=4, stint=0, green_tire_age=3,
                                  lap_time_s=34, clean_green=None)])
        result = build_summary_rows(rows, [], real)
        lap = next(r for r in result if r['row_type']=='race_lap' and r['lap']==4)
        self.assertEqual(lap['real_minus_sim_lap_time_s'], 1)
        self.assertIsNone(lap['real_minus_sim_clean_lap_time_s'])
        age = next(r for r in result if r['row_type']=='tire_age' and r['green_tire_age']==3)
        self.assertEqual(age['real_clean_samples'], 0)

    def test_real_csv_requires_explicit_clean_flags_and_rejects_duplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'real.csv'
            path.write_text('lap,lap_time_s\n1,0:30.25\n2,31\n', encoding='utf-8')
            rows = read_real_laps(path)
            self.assertEqual(rows[0]['lap_time_s'], 30.25)
            self.assertIsNone(rows[0]['clean_green'])
            path.write_text('lap,lap_time_s\n1,30\n1,31\n', encoding='utf-8')
            with self.assertRaises(ValueError):read_real_laps(path)
            path.write_text('lap,lap_time_s\n1,nan\n', encoding='utf-8')
            with self.assertRaises(ValueError):read_real_laps(path)

    def test_invalid_late_relief_preserves_existing_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            paths=[Path(directory)/name for name in ('raw.csv','summary.csv','matrix.csv')]
            for path in paths:path.write_text('preserve me')
            for relief in (-.1,1.1,float('nan')):
                with self.assertRaisesRegex(ValueError,'late_tire_relief'):
                    run_lap_time_analysis(sims=1,laps=10,late_tire_relief=relief,
                        raw_output_path=paths[0],summary_output_path=paths[1],matrix_output_path=paths[2])
            self.assertTrue(all(path.read_text()=='preserve me' for path in paths))

    def test_short_limit_exports_blank_uncompleted_laps(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = [Path(directory)/name for name in ('raw.csv','summary.csv','matrix.csv')]
            run_lap_time_analysis(sims=1, laps=10, raw_output_path=paths[0],
                summary_output_path=paths[1], matrix_output_path=paths[2], max_hours=.001,
                tire_pace_loss_scale=.75)
            with paths[0].open(newline='') as handle:
                self.assertEqual(list(csv.DictReader(handle)), [])
            with paths[2].open(newline='') as handle:
                matrix = list(csv.DictReader(handle))
            self.assertEqual(matrix[0]['status'], 'time_limit')
            self.assertTrue(all(matrix[0][f'lap_{lap:03d}']=='' for lap in range(1,11)))
            with paths[1].open(newline='') as handle:
                summary = list(csv.DictReader(handle))
            self.assertEqual(summary[0]['missing_laps'], '10')
            self.assertEqual(float(summary[0]['late_tire_relief']),0)
            self.assertEqual(float(summary[0]['tire_pace_loss_scale']),.75)


if __name__ == '__main__':unittest.main()
