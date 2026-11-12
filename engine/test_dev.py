import copy
import random
import unittest

from engine.dev import apply_overall_delta, offseason_progress_driver, run_offseason_progression, trait_development_limits
from models.driver import Driver
from models.season_state import SeasonState
from persistence.save_load import _driver_from_dict, _driver_to_dict


def make_driver(**changes):
    values = dict(
        id="test", first_name="Test", last_name="Driver",
        ratings=dict.fromkeys(("intermediate", "short_intermediate", "short", "road", "speedway", "super"), 70),
        consistency=60, aggression=60, clutch=55, age=22, potential=85,
        peak_age_start=30, peak_age_end=40, dev_rate=2,
    )
    values.update(changes)
    return Driver(**values)


class DevelopmentTests(unittest.TestCase):
    def test_small_gains_and_losses_accumulate_across_saves(self):
        driver = make_driver()
        for _ in range(4):
            for key in ("road", "consistency", "clutch"):
                driver.apply_rating_development(key, 0.2)
            driver = _driver_from_dict(_driver_to_dict(driver))
        self.assertEqual((driver.ratings["road"], driver.consistency, driver.clutch), (71, 61, 56))
        for _ in range(4):
            driver.apply_rating_development("clutch", -0.2)
        self.assertEqual(driver.clutch, 55)

    def test_old_saves_default_to_empty_progress_and_no_ceiling(self):
        saved = _driver_to_dict(make_driver())
        saved.pop("development_progress")
        saved.pop("clutch_potential")
        driver = _driver_from_dict(saved)
        self.assertEqual(driver.development_progress, {})
        self.assertIsNone(driver.clutch_potential)

    def test_positive_development_never_reduces_traits(self):
        for seed in range(100):
            driver = make_driver()
            apply_overall_delta(driver, 3, random.Random(seed))
            self.assertGreaterEqual(driver.consistency, 61)
            self.assertGreaterEqual(driver.clutch, 56)

    def test_prime_driver_develops_clutch_independently_of_overall(self):
        driver = make_driver(age=32, potential=85, clutch_potential=80,
                             ratings=dict.fromkeys(make_driver().ratings, 90))
        state = SeasonState(year=2026)
        for year in range(6):
            offseason_progress_driver(state, driver, random.Random(year))
        self.assertGreater(driver.clutch, 57)
        self.assertLessEqual(driver.clutch, 80)

    def test_experience_depends_on_participation(self):
        state = SeasonState(year=2026, schedule=[object()] * 20)
        idle = make_driver(age=32)
        active = copy.deepcopy(idle)
        active.starts = 20
        for year in range(6):
            offseason_progress_driver(state, idle, random.Random(year))
            offseason_progress_driver(state, active, random.Random(year))
        self.assertGreater(active.consistency, idle.consistency)
        # Racing experience does not increase clutch growth in this version.
        self.assertEqual(active.clutch, idle.clutch)

    def test_decline_is_slower_for_experience_traits(self):
        driver = make_driver()
        apply_overall_delta(driver, -2, random.Random(0))
        self.assertAlmostEqual(driver.consistency + driver.development_progress["consistency"], 59.3)
        self.assertAlmostEqual(driver.clutch + driver.development_progress["clutch"], 54.1)

    def test_caps_discard_excess_progress(self):
        driver = make_driver(clutch=79, clutch_potential=80)
        for _ in range(5):
            driver.apply_rating_development("clutch", 5, ceiling=80)
        self.assertEqual(driver.clutch, 80)
        self.assertEqual(driver.development_progress["clutch"], 0)
        driver.apply_rating_development("clutch", -1)
        self.assertEqual(driver.clutch, 79)
        driver.apply_rating_development("clutch", -100)
        self.assertEqual(driver.clutch, 40)
        self.assertEqual(driver.development_progress["clutch"], 0)

    def test_reported_inflated_ratings_ease_toward_pace_limits(self):
        driver = make_driver(
            ratings=dict(zip(make_driver().ratings, (79, 76, 72, 81, 83, 80))),
            consistency=99, clutch=88, potential=86, clutch_potential=92,
        )
        self.assertEqual(trait_development_limits(driver), {"consistency": 84, "clutch": 83})
        for _ in range(5):
            apply_overall_delta(driver, 0, random.Random(0), consistency_bonus=0.4, clutch_growth=2)
        self.assertLess(driver.consistency, 94)
        self.assertLess(driver.clutch, 86)
        self.assertGreaterEqual(driver.consistency, 84)
        self.assertGreaterEqual(driver.clutch, 83)

    def test_experience_and_clutch_growth_cannot_outgrow_static_pace(self):
        driver = make_driver(consistency=70, clutch=70, clutch_potential=99)
        for _ in range(100):
            apply_overall_delta(driver, 0, random.Random(0), consistency_bonus=0.4, clutch_growth=2)
        self.assertLessEqual(driver.consistency, 75)
        self.assertLessEqual(driver.clutch, 74)
        self.assertGreater(driver.consistency, 70)
        self.assertGreater(driver.clutch, 70)

    def test_growth_tapers_near_trait_limit(self):
        behind = make_driver(consistency=60, clutch=55, clutch_potential=85)
        near = make_driver(consistency=74, clutch=73, clutch_potential=85)
        apply_overall_delta(behind, 0, random.Random(0), consistency_bonus=0.4, clutch_growth=2)
        apply_overall_delta(near, 0, random.Random(0), consistency_bonus=0.4, clutch_growth=2)
        for key, start_behind, start_near in (("consistency", 60, 74), ("clutch", 55, 73)):
            gain_behind = getattr(behind, key) + behind.development_progress[key] - start_behind
            gain_near = getattr(near, key) + near.development_progress[key] - start_near
            self.assertGreater(gain_behind, gain_near)

    def test_saved_season_progression_matches_uninterrupted_career(self):
        driver = make_driver()
        restored = copy.deepcopy(driver)
        first = SeasonState(year=2026, drivers={driver.id: driver})
        second = SeasonState(year=2026, drivers={restored.id: restored})
        for seed in range(20):
            run_offseason_progression(first, seed)
            run_offseason_progression(second, seed)
            second.drivers[driver.id] = _driver_from_dict(_driver_to_dict(second.drivers[driver.id]))
        self.assertEqual(_driver_to_dict(first.drivers[driver.id]), _driver_to_dict(second.drivers[driver.id]))


if __name__ == "__main__":
    unittest.main()
