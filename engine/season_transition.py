#transitions from season to season complete

from __future__ import annotations

from engine.season import assign_final_standings_positions

def build_season_summary(state) -> dict:
    standing_ids = assign_final_standings_positions(state)
    standings = [state.drivers[did] for did in standing_ids if state.drivers[did].starts > 0]
    
    champion = standings[0] if standings else None
    
    summary = {
        "year": state.year,
        "championship_format": getattr(state, "championship_format", "full_season"),
        "chase_field": list(getattr(state, "chase_driver_ids", [])),
        "playoff_field": list(getattr(state, "playoff_data", {}).get("field", [])),
        "champion_id": champion.id if champion else None,
        "champion_name": f"{champion.first_name} {champion.last_name}" if champion else None,
        "standings": [
            {
                "driver_id": d.id,
                "position": position,
                "name": f"{d.first_name} {d.last_name}",
                "team": (state.teams[d.team_id].organization or state.teams[d.team_id].name) if d.team_id in state.teams else None,
                "starts": d.starts,
                "dnfs": d.dnf_count,
                "points": d.points,
                "wins": d.wins,
                "top5": d.top5,
                "top10": d.top10,
                "avg_finish": round(d.avg_finish, 2) if d.starts > 0 else None,
            }
            for position, d in enumerate(standings, 1)
        ]
    }

    return summary
