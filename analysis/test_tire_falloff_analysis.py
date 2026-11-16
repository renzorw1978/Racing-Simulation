import unittest

from analysis.tire_falloff_analysis import build_window_report, contiguous_stints


class TireFalloffAnalysisTests(unittest.TestCase):
    def test_stint_stops_at_first_gap_and_ignores_opening_stint(self):
        rows = [dict(sim=0, stint=1, lap=i, lap_time_s=30+i*.1,
                     clean_green=i not in (1,5)) for i in range(1,9)]
        rows.append(dict(sim=0, stint=0, lap=1, lap_time_s=30, clean_green=True))
        result = contiguous_stints(rows)
        self.assertEqual(result, {('0','1'):[30.2,30.3,30.4]})

    def test_same_long_stints_are_used_in_both_paired_windows(self):
        times = lambda count, rate: [30+i*rate for i in range(count)]
        old = {('0','1'):times(45,.05), ('0','2'):times(45,.05)}
        new = {('0','1'):times(45,.035), ('0','2'):times(35,.035)}
        real = {('Larson','1'):times(45,.04), ('Larson','2'):times(30,.04)}
        raw, summary = build_window_report(dict(reference=real, baseline_all=old,
            baseline_same_seeds=old, candidate=new))
        paired = [r for r in summary if r['cohort']=='paired_reached_40']
        self.assertEqual(len(paired),4)
        self.assertTrue(all(r['stints_used']==1 for r in paired))
        self.assertTrue(all(r['stint']=='1' for r in raw if r['cohort']=='paired_reached_40'))
        new26 = next(r for r in paired if r['dataset']=='candidate' and r['late_window']=='26-30')
        self.assertAlmostEqual(new26['falloff_s_median'],.77)
        self.assertAlmostEqual(new26['reference_falloff_s_median'],.88)


if __name__=='__main__':unittest.main()
