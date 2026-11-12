import unittest

from engine.charter_market import lease_charter, run_charter_market, sell_charter
from models.charter import Charter
from models.season_state import SeasonState
from models.team import Team


def make_team(team_id: str, seats: int, budget: int) -> Team:
    return Team(
        id=team_id,
        name=team_id,
        organization=team_id,
        car_number="",
        equipment=70,
        reliability=70,
        seat_count=seats,
        current_budget=budget,
    )


class CharterMarketTests(unittest.TestCase):
    def test_legacy_team_ids_are_resolved_when_charter_is_added(self):
        state = SeasonState(year=2026, series_id="cup")
        state.add_team(make_team("cup_t1", seats=1, budget=20_000_000))

        charter = Charter(id="c1", owner_team_id="t1")
        state.add_charter(charter)

        self.assertEqual(charter.owner_team_id, "cup_t1")
        self.assertEqual(state.charter_count("cup_t1"), 1)

    def test_cash_strapped_one_car_team_can_sell_final_charter(self):
        state = SeasonState(year=2026)
        seller = make_team("cup_seller", seats=1, budget=5_000_000)
        buyer = make_team("cup_buyer", seats=1, budget=150_000_000)
        lessor = make_team("cup_lessor", seats=0, budget=30_000_000)
        state.add_team(seller)
        state.add_team(buyer)
        state.add_team(lessor)
        state.add_charter(Charter(id="c1", owner_team_id=seller.id, value=60_000_000))
        state.add_charter(Charter(id="extra", owner_team_id=lessor.id, value=60_000_000))

        summary = run_charter_market(state, seed=7)

        self.assertEqual(len(summary["sales"]), 1)
        self.assertEqual(state.charters["c1"].owner_team_id, buyer.id)
        self.assertEqual(state.unchartered_seat_count(seller.id), 1)
        self.assertEqual(state.available_charter_slots(buyer.id), 0)
        self.assertIsNone(state.charters["extra"].leased_to_team_id)

    def test_direct_sale_and_lease_respect_seat_capacity(self):
        state = SeasonState(year=2026)
        owner = make_team("cup_owner", seats=2, budget=10_000_000)
        full_team = make_team("cup_full", seats=1, budget=200_000_000)
        state.add_team(owner)
        state.add_team(full_team)
        state.add_charter(Charter(id="owner_c1", owner_team_id=owner.id))
        state.add_charter(Charter(id="owner_c2", owner_team_id=owner.id))
        state.add_charter(Charter(id="full_c1", owner_team_id=full_team.id))

        self.assertIsNone(sell_charter(state, "owner_c1", full_team.id, 1_000_000))
        self.assertIsNone(lease_charter(state, "owner_c2", full_team.id, 1_000_000))
        self.assertEqual(owner.current_budget, 10_000_000)
        self.assertEqual(full_team.current_budget, 200_000_000)

    def test_expired_lease_is_replaced_for_next_season(self):
        state = SeasonState(year=2026)
        owner = make_team("cup_owner", seats=1, budget=50_000_000)
        lessee = make_team("cup_lessee", seats=1, budget=50_000_000)
        state.add_team(owner)
        state.add_team(lessee)
        state.add_charter(Charter(id="owner_primary", owner_team_id=owner.id))
        state.add_charter(
            Charter(
                id="c1",
                owner_team_id=owner.id,
                leased_to_team_id=lessee.id,
                lease_start_year=2026,
                lease_end_year=2026,
            )
        )

        summary = run_charter_market(state, seed=3)

        self.assertEqual(len(summary["lease_expirations"]), 1)
        self.assertEqual(len(summary["leases"]), 1)
        self.assertEqual(state.charters["c1"].leased_to_team_id, lessee.id)
        self.assertEqual(state.charters["c1"].lease_start_year, 2027)
        self.assertEqual(state.charters["c1"].lease_end_year, 2027)


if __name__ == "__main__":
    unittest.main()
