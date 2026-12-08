"""Small geometry helpers. All values are millimetres."""

from __future__ import annotations

from build123d import Axis, Box, Cylinder, Part, Pos, Rot, fillet


def block(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float) -> Part:
    """Axis-aligned box given by its extents."""
    return Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * Box(x1 - x0, y1 - y0, z1 - z0)


def round_vertical_edges(part: Part, radius: float) -> Part:
    """Fillet the edges parallel to Z (the corners seen from above)."""
    return fillet(part.edges().filter_by(Axis.Z), radius)


def round_edges_above(part: Part, z: float, radius: float) -> Part:
    """Fillet every edge whose centre lies above height z."""
    return fillet([e for e in part.edges() if z < e.center().Z], radius)


def screw(x_face: float, y: float, z: float, outward: int, shank: float = 60.0) -> Part:
    """Pan-head screw (head r 6 x 4, shank r 3) along X, head on the plane x = x_face.

    `outward` is +1 when the head faces +X (right side of the desk) and -1 for -X.
    """
    head = Pos(0, 0, 2) * Cylinder(6.0, 4.0)
    body = Pos(0, 0, -shank / 2) * Cylinder(3.0, shank)
    along_x = Rot(Y=90 * outward) * (head + body)
    return Pos(x_face, y, z) * along_x
