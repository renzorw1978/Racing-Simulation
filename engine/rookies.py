#generates rookies
from __future__ import annotations
import random
import csv

from models.driver import Driver


def load_names(csv_path):
    first_names = []
    last_names = []

    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            first = (row.get("first_name") or "").strip()
            last = (row.get("last_name") or "").strip()

            if first:
                first_names.append(first)
            if last:
                last_names.append(last)

    return first_names, last_names


ARCHETYPES = {
    "young_raw": {
        "age_range": (15, 19),
        "rating_range": (45, 60),
        "potential_range": (72, 88),
        "dev_weights": [30, 35, 25, 10],
    },
    "solid_local": {
        "age_range": (17, 23),
        "rating_range": (48, 62),
        "potential_range": (60, 75),
        "dev_weights": [45, 35, 15, 5],
    },
    "career_backmarker": {
        "age_range": (16, 27),
        "rating_range": (50, 62),
        "potential_range": (55, 67),
        "dev_weights": [60, 28, 10, 2],
    },
    "rare_bluechip": {
        "age_range": (15, 19),
        "rating_range": (56, 70),
        "potential_range": (85, 99),
        "dev_weights": [18, 32, 30, 20],
    },
}


def generate_rookie(rng: random.Random, index: int, archetype: str) -> Driver:
    first_names, last_names = load_names("data/names/names.csv")
    cfg = ARCHETYPES[archetype]

    first = rng.choice(first_names)
    last = rng.choice(last_names)

    age = rng.randint(*cfg["age_range"])
    base_rating = rng.randint(*cfg["rating_range"])
    potential = rng.randint(*cfg["potential_range"])
    dev_rate = rng.choices([1, 2, 3, 4], weights=cfg["dev_weights"], k=1)[0]

    sociable = rng.randint(35, 85)
    marketability = max(30, min(99, rng.randint(sociable - 5, sociable + 5)))
    brand_fit = max(30, min(95, rng.randint(sociable - 5, sociable + 5)))

    return Driver(
        id=f"lp_{index}",
        first_name=first,
        last_name=last,
        ratings={
            "intermediate": max(40, min(99, base_rating + rng.randint(-4, 4))),
            "short_intermediate": max(40, min(99, base_rating + rng.randint(-4, 4))),
            "short": max(40, min(99, base_rating + rng.randint(-4, 4))),
            "road": max(40, min(99, base_rating + rng.randint(-5, 5))),
            "speedway": max(40, min(99, base_rating + rng.randint(-5, 5))),
            "super": max(40, min(99, base_rating + rng.randint(-5, 5))),
        },
        consistency=rng.randint(45, 75),
        aggression=rng.randint(45, 90),
        clutch=rng.randint(40, 72),
        age=age,
        potential=potential,
        dev_rate=dev_rate,
        peak_age_start=rng.randint(28, 35),
        peak_age_end=rng.randint(38, 45),
        contract_years=0,
        team_id=None,
        marketability=marketability,
        fan_popularity=rng.randint(25, 99),
        brand_fit=brand_fit,
    )


def add_rookies(world, seed: int | None = None) -> list[dict]:
    rng = random.Random(seed)

    rookies = []
    next_index = world.year * 1000

    counts = {
        "young_raw": rng.randint(3, 8),
        "solid_local": rng.randint(10, 20),
        "career_backmarker": rng.randint(8, 18),
        "rare_bluechip": rng.randint(0, 2),
    }

    arca_state = world.series_states.get("arca")
    fallback_state = arca_state or next(iter(world.series_states.values()))

    for archetype, count in counts.items():
        for _ in range(count):
            driver = generate_rookie(rng, next_index, archetype)
            next_index += 1

            fallback_state.add_driver(driver)

            rookies.append({
                "driver_id": driver.id,
                "name": f"{driver.first_name} {driver.last_name}",
                "age": driver.age,
                "overall": round(driver.overall(), 2),
                "potential": driver.potential,
                "dev_rate": driver.dev_rate,
                "archetype": archetype,
            })

    return rookies
