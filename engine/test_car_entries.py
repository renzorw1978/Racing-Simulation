import unittest

from engine.charter_market import sell_charter
from models.car_entry import CarEntry
from models.charter import Charter
from models.driver import Driver
from models.season_state import SeasonState
from models.team import Team
from models.world_state import WorldState
from persistence.save_load import _world_from_dict, _world_to_dict


def make_team(team_id: str, number: str, budget: int = 50_000_000) -> Team:
    return Team(
        id=team_id,
        name=team_id,
        organization=team_id,
        car_number=number,
        equipment=80,
        reliability=80,
        seat_count=1,
        current_budget=budget,
    )


def make_driver(driver_id: str) -> Driver:
    return Driver(
        id=driver_id,
        first_name="Test",
        last_name=driver_id,
        ratings={},
        consistency=70,
        aggression=70,
        clutch=70,
        age=25,
        potential=80,
        peak_age_start=28,
        peak_age_end=34,
        dev_rate=2,
    )


class CarEntryTests(unittest.TestCase):
    def test_number_stays_with_entry_when_driver_changes(self):
        state = SeasonState(year=2026, series_id="trucks")
        team = make_team("trucks_t1", "21")
        state.add_team(team)
        state.add_entry(CarEntry("trucks_t1_entry_21", "trucks", team.id, "21"))

        first = make_driver("d1")
        second = make_driver("d2")
        state.add_driver(first)
        state.add_driver(second)
        state.assign_driver_to_team(first.id, team.id)
        state.release_driver(first.id)
        state.assign_driver_to_team(second.id, team.id)

        self.assertEqual(state.car_number_for_driver(second.id), "21")
        self.assertIsNone(first.entry_id)

    def test_lower_series_entry_cannot_keep_charter_link(self):
        state = SeasonState(year=2026, series_id="oreilly")
        team = make_team("oreilly_t1", "8")
        state.add_team(team)
        entry = CarEntry("oreilly_t1_entry_8", "oreilly", team.id, "8", charter_id="c1")

        state.add_entry(entry)

        self.assertIsNone(entry.charter_id)
        self.assertEqual(state.available_charter_slots(team.id), 0)

    def test_charter_sale_moves_link_but_not_car_number(self):
        state = SeasonState(year=2026, series_id="cup")
        seller = make_team("cup_hms", "48", budget=5_000_000)
        buyer = make_team("cup_wbr", "21", budget=100_000_000)
        state.add_team(seller)
        state.add_team(buyer)
        seller_entry = CarEntry("hms_48", "cup", seller.id, "48")
        buyer_entry = CarEntry("wbr_21", "cup", buyer.id, "21")
        state.add_entry(seller_entry)
        state.add_entry(buyer_entry)
        charter = Charter("c1", seller.id)
        state.add_charter(charter)

        result = sell_charter(state, charter.id, buyer.id, 10_000_000)

        self.assertIsNotNone(result)
        self.assertIsNone(seller_entry.charter_id)
        self.assertEqual(buyer_entry.charter_id, charter.id)
        self.assertEqual(buyer_entry.car_number, "21")

    def test_entries_survive_save_round_trip(self):
        state = SeasonState(year=2026, series_id="cup")
        team = make_team("cup_hms", "48")
        driver = make_driver("d48")
        state.add_team(team)
        state.add_driver(driver)
        state.add_entry(CarEntry("hms_48", "cup", team.id, "48", driver_id=driver.id))
        state.add_charter(Charter("c48", team.id))
        world = WorldState(year=2026)
        world.add_series("cup", state)

        restored = _world_from_dict(_world_to_dict(world)).get_series("cup")

        self.assertEqual(restored.car_number_for_driver(driver.id), "48")
        self.assertEqual(restored.entries["hms_48"].charter_id, "c48")


if __name__ == "__main__":
    unittest.main()
