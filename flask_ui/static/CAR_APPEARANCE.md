# Car markers and traffic boxes

Edit `flask_ui/static/car_appearance.json` to change car colors. For example:

The current default is solid grey for every car, with no per-car overrides.
Add overrides only if you want to restore individual colors.

```json
"cars": {
  "cup:5": "#589cff",
  "cup:9": "#f4cc43",
  "trucks:99": "#de443b"
}
```

Keys are `series:car-number`. Supported series IDs are `cup`, `oreilly`,
`trucks`, and `arca`. Car numbers are strings; preserve leading zeros if used.
Colors must be six-digit hexadecimal values. They stay fixed across races,
positions and player selection. The player gets a white outline.

`teams` can override colors by the exact organization/team display name. A car
override takes precedence over a team override. Otherwise the palette is indexed
by a stable hash of series and car number. The timing board uses the same colors.
Refresh the page after a color edit; no race restart is needed.

`length`, `width` and `clearance` use SVG map units. These also configure the
race engine's traffic boxes, so **start a new race after editing dimensions**.
Supported lengths are 6–24, widths 3–10, clearance 0.5–4. Tracks must fit two
cars plus margins; start is rejected if the dimensions do not fit.

Rectangles rotate along the local track tangent.
The front of each rectangle is its timing point; the body trails behind it, so
the nose reaching the thin start/finish marker triggers the displayed lap.
Collision spacing is enforced
in the engine's track-distance/lateral coordinates, including lapped traffic at
start/finish. Cars slow when blocked and reserve the corridor while changing
lanes. These are conservative on-track boxes, not a rigid-body crash physics
system. Cars may overlap on the visual pit road under caution, as permitted by
the pit-road display model. Caution pit visits advance along the road by distance;
green-flag pit stops retain the earlier service-time model.
