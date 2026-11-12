"""All selectable ovals must load local geometry usable by the race engine."""
import json
import math
import unittest
from pathlib import Path
from live_race_web import race_world
from engine.live_traffic import traffic_geometry, lane_centers

FOLDER=Path(__file__).resolve().parent/'flask_ui/static/track_maps'


class TrackMapTests(unittest.TestCase):
    def test_every_selectable_oval_has_a_registered_map(self):
        tracks={t.id:t for s in race_world().series_states.values() for t in s.schedule if t and t.track_type!='road'}
        entries=json.loads((FOLDER/'manifest.json').read_text())
        maps={entry['id']:json.loads((FOLDER/entry['file']).read_text(encoding='utf-8')) for entry in entries}
        self.assertEqual(set(tracks)-set(maps),set())
        self.assertEqual(len(entries),len(maps))
        for ident,track in tracks.items():
            self.assertEqual(maps[ident]['name'],track.name)
            self.assertEqual(maps[ident]['racing_line'][0],maps[ident]['racing_line'][-1])

    def test_all_maps_resolve_engine_corners_and_pit_crossings(self):
        for entry in json.loads((FOLDER/'manifest.json').read_text()):
            with self.subTest(track=entry['id']):
                geometry=traffic_geometry(entry['id'])
                self.assertGreater(geometry['track_length'],500)
                self.assertGreaterEqual(len(lane_centers(geometry)),4)
                self.assertTrue(all(math.isfinite(x) and 0<=x<=1 for x in geometry['curve_profile']))
                self.assertGreater(max(geometry['curve_profile']),.2)
                for key in ['pit_entry','pit_exit']:
                    self.assertTrue(0<=geometry[key]<1)
                # An open pit road can meet the timing line at its exit.
                self.assertTrue(0<=geometry['pit_finish']<=1)


if __name__=='__main__':unittest.main()
