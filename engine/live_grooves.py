"""Editable racing-groove preferences, independent of paved track width.

These are gameplay profiles, not a banking or tire-contact physics model.
Positions run from 0 (bottom) to 1 (top) across the usable road.
"""
import json
from pathlib import Path


def groove_profile(track):
    data=json.loads((Path(__file__).resolve().parents[1]/'data/live_grooves.json').read_text(encoding='utf-8'))
    return data['tracks'].get(track.id, data['defaults'].get(track.track_type, data['defaults']['speedway']))


def groove_effect(profile, position, corner, exit_run):
    """Seconds/lap-equivalent benefit; negative means off-groove time loss.

    Most of the penalty occurs through the turn. A small straight weighting
    encourages drivers to prepare for the next corner without forcing a lane.
    """
    groove=max(gain-profile['off_groove_loss']*min(1,((position-center)/profile['width'])**2)
               for center,gain in zip(profile['positions'],profile['gains']))
    return groove*(.08+.92*corner)+(1-position)*corner*.20+position*exit_run*.38


def groove_status(profile, position):
    center=min(profile['positions'],key=lambda value:abs(value-position))
    if abs(center-position)>profile['width']*.6:
        return 'Off groove'
    return 'Bottom groove' if center<.2 else 'Upper groove' if center>.6 else 'Middle groove'


def racing_position(profile, groove_index, progress, curve):
    """Outside setup, anticipatory turn-in, chosen corner groove, then track out.

    The target is continuous across the circuit; the traffic solver still owns
    actual lateral travel and can refuse a move into an occupied corridor.
    """
    corner=max(curve(progress),curve(progress+.04),curve(progress+.08))
    corner=max(0,min(1,corner))
    groove=profile['positions'][groove_index%len(profile['positions'])]
    return .96*(1-corner)+groove*corner
