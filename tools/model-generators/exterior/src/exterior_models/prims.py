"""Small solid-building helpers.

All arguments are in **centimetres** (the macro's unit, so the code reads like the VBA);
every returned shape is in **millimetres**. The vertical axis is +Z.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

from build123d import Compound, Face, Plane, Shape, Solid, Vector, Wire

CM = 10.0  # mm per macro unit


def cylinder(r: float, h: float, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> Solid:
    """Cylinder with its base disc centred at (x, y, z), axis +Z."""
    return Solid.make_cylinder(r * CM, h * CM, Plane(origin=(x * CM, y * CM, z * CM)))


def rect_prism(x0: float, y0: float, x1: float, y1: float, z: float, h: float) -> Solid:
    """Axis-aligned box from corner (x0, y0, z), height h (rectangle given by two opposite corners)."""
    return Solid.make_box(
        abs(x1 - x0) * CM,
        abs(y1 - y0) * CM,
        h * CM,
        Plane(origin=(min(x0, x1) * CM, min(y0, y1) * CM, z * CM)),
    )


def polygon_prism(points: Sequence[tuple[float, float]], z: float, h: float) -> Solid:
    """Closed polygon in the plane Z=z extruded by h along +Z."""
    wire = Wire.make_polygon([(x * CM, y * CM, z * CM) for x, y in points], close=True)
    return Solid.extrude(Face(wire), Vector(0, 0, h * CM))


def hexagon_points(radius: float) -> list[tuple[float, float]]:
    """Regular hexagon, circumradius `radius`, first vertex on +X (macro `DibujarHexagono`)."""
    return [(radius * math.cos(i * math.pi / 3), radius * math.sin(i * math.pi / 3)) for i in range(6)]


def as_leaf(shape: Shape) -> Shape:
    """Collapse a boolean result: one solid -> that Solid; several -> a Compound of solids."""
    solids = shape.solids()
    if len(solids) == 1:
        return solids[0]
    return Compound(list(solids))


def union(shapes: Iterable[Shape]) -> Shape:
    items = list(shapes)
    result = items[0]
    if len(items) > 1:
        result = result.fuse(*items[1:]).clean()
    return as_leaf(result)


def subtract(shape: Shape, tools: Iterable[Shape]) -> Shape:
    return as_leaf(shape.cut(*tools).clean())
