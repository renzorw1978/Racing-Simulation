"""Render a static contact sheet of editable track maps for visual inspection."""
import json
import math
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]


def main():
    folder = ROOT / 'flask_ui/static/track_maps'
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    rows = max(1, math.ceil((len(manifest) + 1) / 2))
    fig, axes = plt.subplots(rows, 2, figsize=(14, rows * 4), facecolor='#f3f6fa', squeeze=False)
    for ax, entry in zip(axes.flat, manifest):
        data = json.loads((folder / entry['file']).read_text(encoding='utf-8'))
        ax.set_facecolor('#222b30')
        xs, ys = zip(*data['racing_line'])
        px, py = zip(*data['pit_lane'])
        ax.plot(px, py, color='#58636b', linewidth=3)
        ax.plot(xs, ys, color='#596167', linewidth=(data['track_width']+8)*.45, solid_joinstyle='round')
        ax.plot(xs, ys, color='#353e45', linewidth=data['track_width']*.45, solid_joinstyle='round')
        x, y = data['racing_line'][0]
        ax.plot(x, y, '|', color='#d6d9dc', markersize=10)
        ax.set_title(data['name'], loc='left', fontweight='bold')
        ax.set(xlim=(0,800), ylim=(430,0), aspect='equal')
        ax.set_xticks([]); ax.set_yticks([])
    for ax in list(axes.flat)[len(manifest):]:
        ax.axis('off')
        ax.text(.05,.65,'31 outlines: © OpenStreetMap contributors\nODbL 1.0\nIllinois: official venue-plan approximation\n\nWhite tick: approximate start/finish\nInset line: pit road (some schematic)', fontsize=12, color='#20324a', transform=ax.transAxes)
    fig.tight_layout(pad=2)
    output = ROOT / 'output/track-maps-preview.png'
    output.parent.mkdir(exist_ok=True)
    fig.savefig(output, dpi=130)
    print(output)


if __name__ == '__main__':
    main()
