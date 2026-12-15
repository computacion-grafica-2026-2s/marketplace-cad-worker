"""Geometry of the desk, its optional drawer and the chair. Millimetres, +Z up.

Frame: origin on the floor at the centre of the desk footprint. X runs along the desk width, the user sits
on the -Y side (the "front" of the desk), the back of the desk is at +Y.

The desk width (X) follows `DeskDims.width` and the depth (Y, "fondo") follows `DeskDims.depth`. Every
Y coordinate below is written for the reference depth `REF_DEPTH` and scaled to the requested depth
through `DeskDims.sy`, so the whole piece stays proportioned at any depth.
"""

from __future__ import annotations

from dataclasses import dataclass

from build123d import Part

from .prims import block, round_edges_above, round_vertical_edges, screw

# Desk (ergonomic reference height: 740 mm to the top surface).
DESK_HEIGHT = 740.0
TOP_THICKNESS = 25.0
REF_DEPTH = 600.0  # reference desk depth the Y constants below are written for
LEG = 50.0  # square leg section
LEG_INSET = 20.0  # leg outer face to the edge of the top, along X
RAIL = 25.0  # rail thickness
RAIL_HEIGHT = 80.0
Y_FRONT_LEG = (-280.0, -230.0)
Y_BACK_LEG = (200.0, 250.0)
UNDER_TOP = DESK_HEIGHT - TOP_THICKNESS  # 715

# Drawer unit hung under the top, on the right (+X) side.
UNIT_WIDTH = 300.0
UNIT_HEIGHT = 170.0
UNIT_Y = (-280.0, 220.0)
WALL = 16.0
FRONT_THICKNESS = 18.0

# Chair (seat surface at 450 mm, overall height 850 mm).
SEAT_HEIGHT = 450.0
CHAIR_WIDTH = 380.0
CHAIR_Y = (-640.0, -260.0)  # front edge 40 mm under the desk top (at the reference depth)
CHAIR_BACK_HEIGHT = 850.0
CHAIR_LEG = 30.0


@dataclass(frozen=True)
class DeskDims:
    width: float  # total width of the top, along X (mm)
    depth: float = REF_DEPTH  # total depth of the top, along Y (mm)

    @property
    def half(self) -> float:
        return self.width / 2

    @property
    def half_depth(self) -> float:
        return self.depth / 2

    @property
    def depth_scale(self) -> float:
        return self.depth / REF_DEPTH

    def sy(self, y: float) -> float:
        """Scale a Y coordinate written for REF_DEPTH to the requested depth (about the centre Y=0)."""
        return y * self.depth_scale

    @property
    def leg_x_outer(self) -> float:
        return self.half - LEG_INSET

    @property
    def leg_x_inner(self) -> float:
        return self.leg_x_outer - LEG

    @property
    def rail_x_inner(self) -> float:
        return self.leg_x_inner - RAIL


def desk_top(d: DeskDims) -> Part:
    top = block(-d.half, d.half, -d.half_depth, d.half_depth, UNDER_TOP, DESK_HEIGHT)
    return round_vertical_edges(top, 15.0)


def desk_legs(d: DeskDims) -> list[Part]:
    """Four legs, numbered 1 (front left), 2 (front right), 3 (back left), 4 (back right)."""
    legs: list[Part] = []
    for y0, y1 in (Y_FRONT_LEG, Y_BACK_LEG):
        ya, yb = d.sy(y0), d.sy(y1)
        for sign in (-1, 1):
            xa, xb = sorted((sign * d.leg_x_inner, sign * d.leg_x_outer))
            legs.append(block(xa, xb, ya, yb, 0.0, UNDER_TOP))
    return legs


def desk_side_rails(d: DeskDims) -> list[Part]:
    """Left and right rails, between the front and back legs, on the inner side of the legs."""
    z0 = UNDER_TOP - RAIL_HEIGHT
    y0, y1 = d.sy(Y_FRONT_LEG[0]), d.sy(Y_BACK_LEG[0] + 25.0)
    left = block(-d.leg_x_inner, -d.rail_x_inner, y0, y1, z0, UNDER_TOP)
    right = block(d.rail_x_inner, d.leg_x_inner, y0, y1, z0, UNDER_TOP)
    return [left, right]


def desk_back_rail(d: DeskDims) -> Part:
    y0 = d.sy(Y_BACK_LEG[0] + 25.0)
    y1 = d.sy(Y_BACK_LEG[1])
    return block(-d.leg_x_inner, d.leg_x_inner, y0, y1, UNDER_TOP - RAIL_HEIGHT, UNDER_TOP)


def desk_screws(d: DeskDims) -> list[Part]:
    """Four screws through the legs into the side rails (front and back leg on each side)."""
    z = UNDER_TOP - RAIL_HEIGHT / 2
    out: list[Part] = []
    for sign in (-1, 1):
        for y in (d.sy(sum(Y_FRONT_LEG) / 2), d.sy(Y_BACK_LEG[0] + 12.0)):
            out.append(screw(sign * d.leg_x_outer, y, z, outward=sign))
    return out


@dataclass(frozen=True)
class DrawerParts:
    carcass: Part
    front: Part
    box: Part
    handle: Part


def drawer_unit(d: DeskDims) -> DrawerParts:
    """Open-front carcass against the right side rail, a drawer box and its front with a bar handle."""
    x1 = d.rail_x_inner
    x0 = x1 - UNIT_WIDTH
    y0, y1 = d.sy(UNIT_Y[0]), d.sy(UNIT_Y[1])
    z0, z1 = UNDER_TOP - UNIT_HEIGHT, UNDER_TOP
    outer = block(x0, x1, y0, y1, z0, z1)
    # Cavity open at the front (y < y0) so the drawer can slide in.
    cavity = block(x0 + WALL, x1 - WALL, y0 - 1.0, y1 - WALL, z0 + WALL, z1 - WALL)
    carcass = outer - cavity

    front = block(x0, x1, y0 - FRONT_THICKNESS, y0, z0 + 10.0, z1 - 10.0)

    bx0, bx1 = x0 + WALL + 4.0, x1 - WALL - 4.0
    bz0 = z0 + WALL + 4.0
    box_outer = block(bx0, bx1, y0, y1 - WALL - 30.0, bz0, bz0 + 110.0)
    box_inner = block(bx0 + 12.0, bx1 - 12.0, y0 + 12.0, y1 - WALL - 42.0, bz0 + 12.0, bz0 + 111.0)
    box = box_outer - box_inner

    xm, zm = (x0 + x1) / 2, (z0 + z1) / 2
    handle = block(
        xm - 70.0, xm + 70.0, y0 - FRONT_THICKNESS - 12.0, y0 - FRONT_THICKNESS, zm - 7.0, zm + 7.0
    )
    return DrawerParts(carcass, front, box, handle)


def chair_seat(d: DeskDims) -> Part:
    cx = CHAIR_WIDTH / 2
    seat = block(-cx, cx, d.sy(CHAIR_Y[0]), d.sy(CHAIR_Y[1]), SEAT_HEIGHT - 40.0, SEAT_HEIGHT)
    return round_edges_above(round_vertical_edges(seat, 25.0), SEAT_HEIGHT - 5.0, 8.0)


def chair_legs(d: DeskDims) -> list[Part]:
    """Four steel legs, numbered 1 (front left), 2 (front right), 3 (back left), 4 (back right)."""
    cx = CHAIR_WIDTH / 2
    xs = (cx - 10.0 - CHAIR_LEG, cx - 10.0)
    ys_front = (d.sy(CHAIR_Y[1] - 10.0 - CHAIR_LEG), d.sy(CHAIR_Y[1] - 10.0))
    ys_back = (d.sy(CHAIR_Y[0] + 10.0), d.sy(CHAIR_Y[0] + 10.0 + CHAIR_LEG))
    legs: list[Part] = []
    for ys in (ys_front, ys_back):
        legs.append(block(-xs[1], -xs[0], ys[0], ys[1], 0.0, SEAT_HEIGHT - 40.0))
        legs.append(block(xs[0], xs[1], ys[0], ys[1], 0.0, SEAT_HEIGHT - 40.0))
    return legs


def chair_back_posts(d: DeskDims) -> list[Part]:
    """Two posts rising from the seat at the rear legs."""
    cx = CHAIR_WIDTH / 2
    xs = (cx - 10.0 - CHAIR_LEG, cx - 10.0)
    ys = (d.sy(CHAIR_Y[0] + 10.0), d.sy(CHAIR_Y[0] + 10.0 + CHAIR_LEG))
    z0 = SEAT_HEIGHT
    return [
        block(-xs[1], -xs[0], ys[0], ys[1], z0, CHAIR_BACK_HEIGHT),
        block(xs[0], xs[1], ys[0], ys[1], z0, CHAIR_BACK_HEIGHT),
    ]


def chair_backrest(d: DeskDims) -> Part:
    cx = CHAIR_WIDTH / 2 - 10.0 - CHAIR_LEG
    y0 = d.sy(CHAIR_Y[0] + 10.0)
    return block(-cx, cx, y0, y0 + 20.0, 590.0, 810.0)
