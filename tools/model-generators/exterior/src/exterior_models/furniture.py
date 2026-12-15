"""Table, seats and screw parts (macro PIEZAS 1 to 5). Each function returns one unmoved part."""

from __future__ import annotations

from build123d import Shape

from . import macro
from .macro import Layout
from .prims import cylinder, hexagon_points, polygon_prism, rect_prism, subtract, union


def table_base(lay: Layout) -> Shape:
    """PIEZA 1 `Base_Mesa`: foot disc, column and a top plate with through holes for the screws."""
    zp = lay.z_table_plate
    parts = [cylinder(38, 1.5), cylinder(6, zp)]
    if lay.hexagonal:
        parts.append(cylinder(18, macro.TABLE_PLATE_THICKNESS, z=zp))
    else:
        w = lay.plate_half_length
        hy = lay.table_plate_half_width
        parts.append(rect_prism(-w, -hy, w, hy, zp, macro.TABLE_PLATE_THICKNESS))
    body = union(parts)
    holes = [
        cylinder(macro.SCREW_RADIUS + 0.05, macro.TABLE_PLATE_THICKNESS, x, y, zp) for x, y in lay.table_bolts
    ]
    return subtract(body, holes)


def table_top(lay: Layout) -> Shape:
    """PIEZA 2 `Tablero_Mesa`: hexagon or rectangle, optional umbrella hole, blind holes underneath."""
    z = lay.z_top
    if lay.hexagonal:
        top = polygon_prism(hexagon_points(lay.hex_radius), z, macro.TOP_THICKNESS)
    else:
        top = rect_prism(
            -lay.table_length / 2,
            -lay.table_width / 2,
            lay.table_length / 2,
            lay.table_width / 2,
            z,
            macro.TOP_THICKNESS,
        )
    cuts = [cylinder(macro.SCREW_RADIUS, 2.2, x, y, z) for x, y in lay.table_bolts]
    if lay.umbrella_hole:
        cuts.append(cylinder(macro.UMBRELLA_HOLE_RADIUS, macro.TOP_THICKNESS, z=z))
    return subtract(top, cuts)


def screw() -> Shape:
    """PIEZA 3 `Tornillo_M10`: hexagonal head below Z=0 (0.7 cm), shank above (2.8 cm)."""
    head = polygon_prism(
        hexagon_points(macro.SCREW_HEAD_RADIUS), -macro.SCREW_HEAD_HEIGHT, macro.SCREW_HEAD_HEIGHT
    )
    shank = cylinder(macro.SCREW_RADIUS, macro.SCREW_LENGTH)
    return union([head, shank])


def seat_base(lay: Layout) -> Shape:
    """PIEZA 4 `Base_Silla`: round stool base, or two rectangular feet for the bench."""
    zp = lay.z_seat_plate
    t = macro.SEAT_PLATE_THICKNESS
    if lay.hexagonal:
        body = union([cylinder(16, 1), cylinder(3.5, zp), cylinder(11, t, z=zp)])
    else:
        x = lay.leg_x
        parts = []
        for sx in (-x, x):
            parts += [
                rect_prism(sx - 8, -14, sx + 8, 14, 0, 1),
                rect_prism(sx - 3, -8, sx + 3, 8, 0, zp),
                rect_prism(sx - 8, -11, sx + 8, 11, zp, t),
            ]
        body = union(parts)
    holes = [cylinder(macro.SCREW_RADIUS + 0.05, t, x, y, zp) for x, y in lay.seat_bolts]
    return subtract(body, holes)


def seat_top(lay: Layout) -> Shape:
    """PIEZA 5 `Asiento_Silla`: round seat (r 20) or bench plank (table length x 30)."""
    z = lay.z_seat
    if lay.hexagonal:
        seat = cylinder(20, macro.SEAT_THICKNESS, z=z)
    else:
        half = lay.table_length / 2
        seat = rect_prism(-half, -15, half, 15, z, macro.SEAT_THICKNESS)
    return subtract(seat, [cylinder(macro.SCREW_RADIUS, 2.2, x, y, z) for x, y in lay.seat_bolts])
