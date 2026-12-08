"""Colours (RGB floats 0-1). Visual estimates chosen for this model; there is no reference library."""

from __future__ import annotations

from build123d import Color

RGB = tuple[float, float, float]

FINISH: dict[str, RGB] = {
    "roble": (0.72, 0.53, 0.32),
    "nogal": (0.36, 0.23, 0.14),
    "blanco": (0.93, 0.93, 0.91),
}
STEEL = (0.66, 0.68, 0.70)  # screws, drawer handle
BLACK_METAL = (0.12, 0.12, 0.13)  # chair frame
FABRIC = (0.25, 0.32, 0.42)  # chair seat and backrest upholstery
PLYWOOD = (0.80, 0.68, 0.50)  # drawer box (unfinished birch plywood)


def color(rgb: RGB) -> Color:
    return Color(*rgb)
