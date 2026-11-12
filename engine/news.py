"""Generate lightweight news and social reactions from current season results."""

from __future__ import annotations


def _driver_name(driver) -> str:
    return f"{driver.first_name} {driver.last_name}"


def _expected_position(state, driver) -> int:
    ranked = sorted(state.active_drivers(), key=lambda d: d.overall(), reverse=True)
    return ranked.index(driver) + 1 if driver in ranked else len(ranked)


def _perception(driver, performance_delta: float) -> tuple[str, int]:
    attention = (driver.fan_popularity + driver.marketability) / 2
    score = int(round(50 + performance_delta * 4 + (attention - 50) * 0.12))
    score = max(0, min(100, score))
    label = "Favorable" if score >= 63 else "Critical" if score <= 38 else "Mixed"
    return label, score


def generate_news_feed(world, state, managed_team_id: str | None = None, limit: int = 10) -> list[dict]:
    if not state.race_history:
        return [{
            "kind": "League News",
            "headline": f"{state.series_name} prepares for the {state.year} season",
            "body": "Expectations are forming, but the first race will define the early conversation.",
            "sentiment": "Neutral",
            "perception": 50,
        }]

    stories = []
    latest = state.race_history[-1]
    winner = state.drivers.get(latest.get("winner_id"))
    if winner is not None:
        label, score = _perception(winner, 5)
        stories.append({
            "kind": "Breaking",
            "headline": f"{_driver_name(winner)} wins at {latest['track_name']}",
            "body": f"The victory gives {_driver_name(winner)} {winner.wins} win(s) this season and drives a wave of positive attention.",
            "sentiment": label,
            "perception": score,
        })

    drivers = (
        [d for d in state.active_drivers() if d.team_id == managed_team_id]
        if managed_team_id else state.active_drivers()
    )
    for driver in drivers:
        recent = driver.finish_history[-5:]
        if len(recent) < 3:
            continue
        recent_avg = sum(recent) / len(recent)
        expected = _expected_position(state, driver)
        delta = expected - recent_avg
        label, score = _perception(driver, delta)
        name = _driver_name(driver)

        if delta <= -5:
            stories.append({
                "kind": "Trending",
                "headline": f"Pressure builds as {name}'s slump continues",
                "body": f"A {recent_avg:.1f} average finish over the last {len(recent)} races trails the roughly P{expected} expectation. Fan sentiment is turning {label.lower()}.",
                "sentiment": label,
                "perception": score,
            })
        elif delta >= 5:
            stories.append({
                "kind": "Trending",
                "headline": f"{name} is outperforming expectations",
                "body": f"A {recent_avg:.1f} recent average against a P{expected} expectation has social media calling this one of the paddock's hottest runs.",
                "sentiment": label,
                "perception": score,
            })

        if driver.id in latest.get("dnfs", []):
            stories.append({
                "kind": "Social",
                "headline": f"Fans react to another difficult day for {name}",
                "body": f"A DNF at {latest['track_name']} has renewed debate about the driver, equipment, and the team's recent form.",
                "sentiment": "Critical" if score < 50 else "Mixed",
                "perception": max(0, score - 8),
            })

    stories.sort(key=lambda row: (row["kind"] == "Breaking", abs(row["perception"] - 50)), reverse=True)
    return stories[:limit]
