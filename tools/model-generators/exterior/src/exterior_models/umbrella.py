"""Umbrella (macro PIEZAS 6 a 10, `InstanciarSombrilla`, `MatrizXZ`, `MatrizXY`). Lengths in cm.

Frames: the macro builds the umbrella with +Z vertical and only later rotates the whole assembly so
+Y is up (`OrientarEnsamblajeVerticalY`). We keep +Z vertical, so that rotation is not ported.
"""

from __future__ import annotations

import math

from build123d import Compound, Location, Plane, Shape

from .colors import BLACK, FABRIC, color
from .prims import CM, cylinder, polygon_prism, rect_prism, union

S_N = 8  # number of ribs
S_ZT = 240.0  # height of the upper pivot (hub)
S_RMASTIL = 2.4
S_RHUB = 3.8
S_RP = 4.2  # radius at which ribs pivot
S_LV = 145.0  # rib length
S_D = 60.0  # pivot -> stretcher joint, measured on the rib
S_LT = 70.0  # stretcher length
S_DELTA = 1.1  # tangential offset of the stretcher from the rib
ANGLE_OPEN = 72.0  # degrees between rib and vertical
ANGLE_CLOSED = 2.0
PANEL_THICKNESS = 0.3


def angle_for(state: str) -> float:
    """Rib-to-vertical angle in radians for `abierta` / `cerrada`."""
    return math.radians(ANGLE_OPEN if state == "abierta" else ANGLE_CLOSED)


def slider_offset(theta: float) -> float:
    """Distance from the hub down to the slider (`sCorr`)."""
    return S_D * math.cos(theta) + math.sqrt(S_LT**2 - (S_D * math.sin(theta)) ** 2)


def panel_size(theta: float) -> tuple[float, float, float]:
    """(w0, w1, h) of the trapezoidal panel (`DimensionesPanel`)."""
    a = math.pi / S_N
    w0 = 2 * S_RP * math.sin(a)
    w1 = 2 * (S_RP + S_LV * math.sin(theta)) * math.sin(a)
    h = math.hypot(S_LV * math.sin(theta) * math.cos(a), S_LV * math.cos(theta))
    return w0, w1, h


# --- parts in their own frames -----------------------------------------------------------------


def mast() -> Shape:
    return union(
        [
            cylinder(S_RMASTIL, S_ZT + 3),
            cylinder(S_RHUB, 6, z=S_ZT - 3),
            cylinder(1.1, 5, z=S_ZT + 3),
        ]
    )


def slider() -> Shape:
    """Ring (r 2.45..3.2, 8 cm tall, centred on Z=0) with 8 tabs (6 cm tall)."""
    ring = cylinder(3.2, 8, z=-4).cut(cylinder(S_RMASTIL + 0.05, 8, z=-4))
    parts: list[Shape] = [ring]
    for k in range(S_N):
        parts.append(_oriented_tab(k * 2 * math.pi / S_N, 2.8, 4.6, S_DELTA - 0.5, S_DELTA + 0.5, -3, 6))
    return union(parts)


def _oriented_tab(ang: float, r1: float, r2: float, t1: float, t2: float, z: float, h: float) -> Shape:
    """Macro `DibujarRectOrientado`: rectangle r1..r2 radially, t1..t2 tangentially, rotated by ang."""
    ca, sa = math.cos(ang), math.sin(ang)
    corners = [(r1, t1), (r2, t1), (r2, t2), (r1, t2)]
    return polygon_prism([(r * ca - t * sa, r * sa + t * ca) for r, t in corners], z, h)


def rib() -> Shape:
    """Rib along +Z (1.2 x 1.0 cm section, 145 cm) plus a round tip cap."""
    return union([rect_prism(-0.6, -0.5, 0.6, 0.5, 0, S_LV), cylinder(0.8, 2.5, z=S_LV)])


def stretcher() -> Shape:
    return rect_prism(S_DELTA - 0.4, -0.4, S_DELTA + 0.4, 0.4, 0, S_LT)


def panel(w0: float, w1: float, h: float) -> Shape:
    """Trapezoid (w0 at y=0, w1 at y=h) in local XY, 0.3 cm thick, centred on its plane."""
    pts = [(-w0 / 2, 0.0), (w0 / 2, 0.0), (w1 / 2, h), (-w1 / 2, h)]
    return polygon_prism(pts, -PANEL_THICKNESS / 2, PANEL_THICKNESS)


# --- placement -----------------------------------------------------------------------------------


def _loc(
    origin: tuple[float, float, float], x: tuple[float, float, float], z: tuple[float, float, float]
) -> Location:
    """Location whose frame has origin, X axis x and Z axis z (Y = Z x X, as `MatrizXZ`)."""
    return Location(Plane(origin=tuple(c * CM for c in origin), x_dir=x, z_dir=z))


class UmbrellaNames:
    mast = "Sombrilla_Mastil"
    slider = "Sombrilla_Corredera"

    @staticmethod
    def rib(k: int) -> str:
        return f"Sombrilla_Varilla_{k}"

    @staticmethod
    def stretcher(k: int) -> str:
        return f"Sombrilla_Tensor_{k}"

    @staticmethod
    def panel(k: int) -> str:
        return f"Sombrilla_Panel_{k}"


def build_umbrella(state: str) -> Compound:
    """Complete umbrella sub-assembly (label `Sombrilla`) in `abierta` or `cerrada` state."""
    th = angle_for(state)
    sin_t, cos_t = math.sin(th), math.cos(th)
    a = math.pi / S_N
    s_corr = slider_offset(th)
    w0, w1, h = panel_size(th)

    def tag(shape: Shape, name: str, rgb: tuple[float, float, float]) -> Shape:
        shape.label = name
        shape.color = color(rgb)
        return shape

    rib_part, stretcher_part, panel_part = rib(), stretcher(), panel(w0, w1, h)
    children: list[Shape] = [
        tag(mast(), UmbrellaNames.mast, BLACK),
        tag(slider().moved(Location((0, 0, (S_ZT - s_corr) * CM))), UmbrellaNames.slider, BLACK),
    ]
    for k in range(1, S_N + 1):
        fi = (k - 1) * 2 * a
        cf, sf = math.cos(fi), math.sin(fi)
        tangent = (-sf, cf, 0.0)

        # Rib: pivots at radius RP on the hub, leans outwards and down.
        loc = _loc((S_RP * cf, S_RP * sf, S_ZT), tangent, (sin_t * cf, sin_t * sf, -cos_t))
        children.append(tag(rib_part.moved(loc), UmbrellaNames.rib(k), BLACK))

        # Stretcher: from the slider at RP up to the joint at distance S_D on the rib.
        d_r = S_D * sin_t
        d_z = s_corr - S_D * cos_t
        loc = _loc(
            (S_RP * cf, S_RP * sf, S_ZT - s_corr), tangent, ((d_r / S_LT) * cf, (d_r / S_LT) * sf, d_z / S_LT)
        )
        children.append(tag(stretcher_part.moved(loc), UmbrellaNames.stretcher(k), BLACK))

        # Panel: between ribs k and k+1; local X tangential, local Y down the slope.
        fm = fi + a
        cm, sm = math.cos(fm), math.sin(fm)
        vr = S_LV * sin_t * math.cos(a)
        vz = -S_LV * cos_t
        hh = math.hypot(vr, vz)
        x_axis = (-sm, cm, 0.0)
        y_axis = ((vr / hh) * cm, (vr / hh) * sm, vz / hh)
        z_axis = (
            x_axis[1] * y_axis[2] - x_axis[2] * y_axis[1],
            x_axis[2] * y_axis[0] - x_axis[0] * y_axis[2],
            x_axis[0] * y_axis[1] - x_axis[1] * y_axis[0],
        )
        loc = _loc((S_RP * math.cos(a) * cm, S_RP * math.cos(a) * sm, S_ZT), x_axis, z_axis)
        children.append(tag(panel_part.moved(loc), UmbrellaNames.panel(k), FABRIC))

    group = Compound(children=children)
    group.label = "Sombrilla"
    return group
