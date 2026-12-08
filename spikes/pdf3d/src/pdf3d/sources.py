"""Model sources: a STEP assembly (via build123d/OCP XCAF) or a procedural build123d assembly."""

from __future__ import annotations

import math
from collections.abc import Iterator
from pathlib import Path

from build123d import (
    Align,
    Color,
    Compound,
    Cylinder,
    Location,
    Plane,
    RegularPolygon,
    Shape,
    extrude,
    import_step,
)

from pdf3d.mesh import MeshOptions, Model, prepare_part

DEFAULT_RGBA = (0.7, 0.7, 0.7, 1.0)


def _rgba(color: Color | None) -> tuple[float, float, float, float]:
    if color is None:
        return DEFAULT_RGBA
    r, g, b, a = tuple(color)
    return (float(r), float(g), float(b), float(a))


def _leaves(node: Shape, group: str = "") -> Iterator[tuple[str, str, Shape]]:
    """Yield (group, name, shape) for every leaf; one nesting level is kept as the group name."""
    children = list(node.children)
    if not children:
        yield group, node.label or "part", node
        return
    for child in children:
        sub = group or ""
        if child.children and not group:
            sub = child.label or "group"
        yield from _leaves(child, sub)


def _unique(name: str, seen: dict[str, int]) -> str:
    n = seen.get(name, 0)
    seen[name] = n + 1
    return name if n == 0 else f"{name}_{n + 1}"


def load_step(path: Path, opt: MeshOptions) -> Model:
    root = import_step(path)
    model = Model(name=root.label or path.stem)
    seen: dict[str, int] = {}
    for group, name, shape in _leaves(root):
        # The colour can sit on the leaf or be inherited from its parent component.
        color = shape.color
        parent = shape.parent
        while color is None and parent is not None:
            color = parent.color
            parent = parent.parent
        model.parts.append(prepare_part(_unique(name, seen), _rgba(color), shape.wrapped, opt, group))
    return model


# --------------------------------------------------------------------------------------------
# Procedural outdoor set: hexagonal table for 6 with stools, approximating the Inventor macro
# (MacroMuebleYPlanos.txt, Forma=2, Capacidad=6, no umbrella). Macro units are cm; here mm.
# --------------------------------------------------------------------------------------------
CM = 10.0
OAK = Color(0.72, 0.53, 0.32)
BLACK = Color(0.12, 0.12, 0.13)
STEEL = Color(0.72, 0.72, 0.75)


def _disk(radius_cm: float, height_cm: float, z_cm: float) -> Shape:
    return Cylinder(radius_cm * CM, height_cm * CM, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
        Location((0, 0, z_cm * CM))
    )


def _holes(points_cm: list[tuple[float, float]], radius_cm: float, depth_cm: float, z_cm: float) -> Shape:
    return Compound(
        [
            Cylinder(radius_cm * CM, depth_cm * CM, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                Location((x * CM, y * CM, z_cm * CM))
            )
            for x, y in points_cm
        ]
    )


def _screw() -> Shape:
    """Tornillo_M10: hexagonal head below the plate plus a shank going up (macro PIEZA 3)."""
    head = extrude(
        RegularPolygon(0.95 * CM, 6, major_radius=True).moved(Location((0, 0, -0.7 * CM))), 0.7 * CM
    )
    shank = Cylinder(0.5 * CM, 2.8 * CM, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return head + shank


def build_hex_table(capacity: int = 6) -> Compound:
    """Return a labelled, coloured build123d assembly. One sub-assembly per stool."""
    radius_hex = {4: 75.0, 6: 95.0, 8: 115.0}[capacity]
    table_h, top_t, plate_t = 75.0, 4.0, 0.8
    seat_h, seat_t, plate_s_t = 45.0, 3.0, 0.6
    z_plate = table_h - top_t - plate_t
    z_top = table_h - top_t
    z_seat = seat_h - seat_t
    z_plate_s = z_seat - plate_s_t
    table_bolts = [(14 * math.cos(i * math.pi / 3), 14 * math.sin(i * math.pi / 3)) for i in range(6)]
    seat_bolts = [(-6.0, -6.0), (6.0, -6.0), (6.0, 6.0), (-6.0, 6.0)]

    base = _disk(38, 1.5, 0) + _disk(6, z_plate, 0) + _disk(18, plate_t, z_plate)
    base = base - _holes(table_bolts, 0.55, plate_t, z_plate)
    base.label, base.color = "Base_Mesa", BLACK

    top_sketch = RegularPolygon(radius_hex * CM, 6, major_radius=True)
    top = extrude(Plane.XY.offset(z_top * CM) * top_sketch, top_t * CM)
    top = top - _holes(table_bolts, 0.5, 2.2, z_top)
    top.label, top.color = "Tablero_Mesa", OAK

    screw = _screw()
    children: list[Shape] = [base, top]
    for i, (x, y) in enumerate(table_bolts, start=1):
        s = screw.moved(Location((x * CM, y * CM, z_plate * CM)))
        s.label, s.color = f"Tornillo_Mesa_{i}", STEEL
        children.append(s)

    stool_base = _disk(16, 1, 0) + _disk(3.5, z_plate_s, 0) + _disk(11, plate_s_t, z_plate_s)
    stool_base = stool_base - _holes(seat_bolts, 0.55, plate_s_t, z_plate_s)
    seat = _disk(20, seat_t, z_seat) - _holes(seat_bolts, 0.5, 2.2, z_seat)
    dist = radius_hex + 24
    for i in range(capacity):
        ang = i * 2 * math.pi / capacity + math.pi / 6
        loc = Location((dist * math.cos(ang) * CM, dist * math.sin(ang) * CM, 0))
        b = stool_base.moved(loc)
        b.label, b.color = "Base_Silla", BLACK
        a = seat.moved(loc)
        a.label, a.color = "Asiento_Silla", OAK
        parts: list[Shape] = [b, a]
        for j, (x, y) in enumerate(seat_bolts, start=1):
            s = screw.moved(loc * Location((x * CM, y * CM, z_plate_s * CM)))
            s.label, s.color = f"Tornillo_{j}", STEEL
            parts.append(s)
        stool = Compound(children=parts)
        stool.label = f"Taburete_{i + 1}"
        children.append(stool)

    assy = Compound(children=children)
    assy.label = f"Mesa_Hexagonal_{capacity}"
    return assy


def load_procedural(opt: MeshOptions, capacity: int = 6) -> Model:
    root = build_hex_table(capacity)
    model = Model(name=root.label)
    for group, name, shape in _leaves(root):
        full = f"{group}_{name}" if group else name
        model.parts.append(prepare_part(full, _rgba(shape.color), shape.wrapped, opt, group))
    return model
