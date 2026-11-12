"""Player-facing team management decisions."""

from __future__ import annotations

from engine.finances import series_budget_multiplier

UPGRADES = {
    "equipment": {"label": "Equipment", "base_cost": 3_000_000},
    "reliability": {"label": "Reliability", "base_cost": 2_500_000},
    "pit_crew": {"label": "Pit crew", "base_cost": 1_500_000},
}


def upgrade_cost(team, area: str) -> int:
    """Higher-rated departments cost more to improve."""
    if area not in UPGRADES:
        raise ValueError(f"Unknown upgrade area: {area}")
    rating = int(getattr(team, area))
    multiplier = 1.0 + max(0, rating - 70) / 30.0
    series_scale = series_budget_multiplier(getattr(team, "series_id", "cup"))
    return int(round(UPGRADES[area]["base_cost"] * multiplier * series_scale / 50_000) * 50_000)


def purchase_upgrade(team, area: str) -> tuple[bool, str]:
    if area not in UPGRADES:
        return False, "Unknown department."

    rating = int(getattr(team, area))
    label = UPGRADES[area]["label"]
    if rating >= 99:
        return False, f"{label} is already maxed out."

    cost = upgrade_cost(team, area)
    if team.current_budget < cost:
        return False, f"You need ${cost:,} to upgrade {label.lower()}."

    team.current_budget -= cost
    setattr(team, area, rating + 1)
    return True, f"{label} improved to {rating + 1} for ${cost:,}."
