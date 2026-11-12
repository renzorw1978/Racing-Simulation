#handles charters changing including sales, leases, and cleaning

from __future__ import annotations
import random

POOR_TEAM_BUDGET = 10_000_000
RICH_TEAM_BUDGET = 100_000_000
MIN_LEASE_BUDGET = 20_000_000

#changes value of charters
def update_charter_values(state) -> list[dict]:
    rows = []

    #goes thru every charter and assigns a value to it
    for charter in state.charters.values():
        owner = state.teams.get(charter.owner_team_id) if charter.owner_team_id else None

        base = 50000000  #figure out ways to increment this value over time
        equip_bonus = owner.equipment**2 * 2_500 if owner else 0
        rel_bonus = owner.reliability**2 * 2_000 if owner else 0

        charter.value = base + equip_bonus + rel_bonus

        rows.append({
            "charter_id": charter.id,
            "owner_team_id": charter.owner_team_id,
            "value": charter.value,
        })

    return rows

#expires leases
def expire_old_leases(state) -> list[dict]:
    expired = []

    for charter in state.charters.values():
        if charter.leased_to_team_id is None:
            continue

        if charter.lease_end_year is not None and charter.lease_end_year < state.year + 1:
            old_entry = next(
                (entry for entry in state.entries.values() if entry.charter_id == charter.id),
                None,
            )
            expired.append({
                "charter_id": charter.id,
                "owner_team_id": charter.owner_team_id,
                "leased_to_team_id": charter.leased_to_team_id,
                "entry_id": old_entry.id if old_entry else None,
                "car_number": old_entry.car_number if old_entry else None,
            })
            charter.leased_to_team_id = None
            charter.lease_start_year = None
            charter.lease_end_year = None
            state.assign_charter_to_team(charter.id, charter.owner_team_id)

    return expired

#asks if a team can use more charters based on team size
def team_can_use_more_charters(state, team_id: str) -> bool:
    return state.available_charter_slots(team_id) > 0

#tranfer of charters between one team and another
def sell_charter(state, charter_id: str, buyer_team_id: str, price: int) -> dict | None:
    charter = state.charters.get(charter_id)
    buyer = state.teams.get(buyer_team_id)

    if charter is None or buyer is None or price <= 0:
        return None
    if charter.owner_team_id == buyer_team_id:
        return None
    if charter.leased_to_team_id is not None:
        return None
    if not team_can_use_more_charters(state, buyer_team_id):
        return None
    if buyer.current_budget < price:
        return None
    
    seller = state.teams.get(charter.owner_team_id) if charter.owner_team_id else None
    if seller is None:
        return None
    
    seller.current_budget += price
    buyer.current_budget -= price

    old_owner = charter.owner_team_id
    charter.owner_team_id = buyer_team_id
    charter.value = price
    entry = state.assign_charter_to_team(charter.id, buyer_team_id)
    charter.history.append({
        "year": state.year,
        "type": "sale",
        "from_team_id": old_owner,
        "to_team_id": buyer_team_id,
        "price": price,
        "entry_id": entry.id if entry else None,
        "car_number": entry.car_number if entry else None,
    })

    return {
        "charter_id": charter.id,
        "seller_team_id": old_owner,
        "buyer_team_id": buyer_team_id,
        "price": price,
        "entry_id": entry.id if entry else None,
        "car_number": entry.car_number if entry else None,
    }

#allows teams to lease charters to another team
def lease_charter(state, charter_id: str, lessee_team_id: str, fee: int, years: int = 1) -> dict | None:
    charter = state.charters.get(charter_id)
    lessee = state.teams.get(lessee_team_id)

    if charter is None or lessee is None or fee <= 0 or years <= 0:
        return None
    if charter.owner_team_id == lessee_team_id:
        return None
    if charter.leased_to_team_id is not None:
        return None
    if not team_can_use_more_charters(state, lessee_team_id):
        return None
    if lessee.current_budget < fee:
        return None
    
    seller = state.teams.get(charter.owner_team_id) if charter.owner_team_id else None
    if seller is None:
        return None
    
    seller.current_budget += fee
    lessee.current_budget -= fee

    charter.leased_to_team_id = lessee_team_id
    charter.lease_start_year = state.year + 1
    charter.lease_end_year = state.year + years #years will always be 1
    entry = state.assign_charter_to_team(charter.id, lessee_team_id)
    charter.history.append({
        "year": state.year,
        "type": "lease",
        "from_team_id": charter.owner_team_id,
        "to_team_id": lessee_team_id,
        "price": fee,
        "years": years,
        "entry_id": entry.id if entry else None,
        "car_number": entry.car_number if entry else None,
    })

    return {
        "charter_id": charter.id,
        "owner_team_id": charter.owner_team_id,
        "lessee_team_id": lessee_team_id,
        "fee": fee,
        "years": years,
        "entry_id": entry.id if entry else None,
        "car_number": entry.car_number if entry else None,
    }

def run_charter_market(state, seed: int | None = None) -> dict:
    rng = random.Random(seed)

    lease_expirations = expire_old_leases(state)
    values = update_charter_values(state)

    sales = []
    leases = []
    teams_that_sold = set()

    rich_teams = [t for t in state.teams.values() if t.current_budget >= RICH_TEAM_BUDGET]
    poor_teams = [t for t in state.teams.values() if t.current_budget <= POOR_TEAM_BUDGET]

    #sells charter if the team is struggling financially
    for seller in poor_teams:
        sale_candidates = [
            charter
            for charter in state.owned_charters(seller.id)
            if charter.leased_to_team_id is None
        ]
        if not sale_candidates:
            continue
        # Selling the least valuable available charter gives a struggling team
        # cash while preserving its strongest assets when possible. A one-car
        # team may sell its only charter and continue as an unchartered entry.
        charter = min(sale_candidates, key=lambda c: (c.value, c.id))

        #a team that has the funds for a team
        buyers = [t for t in rich_teams if t.id != seller.id and team_can_use_more_charters(state, t.id)]
        if not buyers:
            continue

        buyer = max(buyers, key=lambda t: (t.current_budget, t.equipment, rng.random()))
        price = int(round((charter.value * rng.uniform(1, 1.30))/50000) * 50000)

        result = sell_charter(state, charter.id, buyer.id, price)
        if result:
            sales.append(result)
            teams_that_sold.add(seller.id)

    for owner in state.teams.values():
        unleased_owned = [
            charter
            for charter in state.owned_charters(owner.id)
            if charter.leased_to_team_id is None
        ]
        leased_in_count = sum(
            charter.leased_to_team_id == owner.id
            for charter in state.charters.values()
        )
        owned_capacity = max(0, owner.seat_count - leased_in_count)
        extra_unleased = unleased_owned[owned_capacity:]

        for charter in extra_unleased:
            lessees = [
                t for t in state.teams.values()
                if t.id != owner.id
                and t.id not in teams_that_sold
                and team_can_use_more_charters(state, t.id)
                and t.current_budget >= MIN_LEASE_BUDGET
            ]
            if not lessees:
                continue

            lessee = max(lessees, key=lambda t: (t.current_budget, t.equipment, rng.random()))
            fee = int(round((charter.value * rng.uniform(0.20, 0.30))/50000) * 50000)

            result = lease_charter(state, charter.id, lessee.id, fee, years=1)
            if result:
                leases.append(result)

    return {
        "lease_expirations": lease_expirations,
        "values": values,
        "sales": sales,
        "leases": leases,
    }
