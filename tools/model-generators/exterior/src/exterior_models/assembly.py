"""Full assembly: table, seats, screws and optional umbrella (macro `ConstruirEnsamblaje`)."""

from __future__ import annotations

from build123d import Compound, Location, Shape

from . import macro
from .catalog import GROUP, TEMPLATE_ID, numeric_value, validate
from .colors import BLACK, STEEL_SATIN, color, finish_rgb
from .furniture import screw, seat_base, seat_top, table_base, table_top
from .macro import Layout
from .prims import CM
from .umbrella import S_N, UmbrellaNames, build_umbrella

__all__ = ["GROUP", "TEMPLATE_ID", "build"]


def _tag(shape: Shape, name: str, rgb: tuple[float, float, float] | None = None) -> Shape:
    shape.label = name
    if rgb is not None:
        shape.color = color(rgb)
    return shape


def _at(shape: Shape, x: float, y: float, z: float) -> Shape:
    """Copy of shape translated by (x, y, z) given in cm."""
    return shape.moved(Location((x * CM, y * CM, z * CM)))


def build(params: dict[str, str]) -> tuple[Compound, dict[str, str]]:
    """Build one combination.

    Returns the assembly (millimetres, +Z up, origin at the centre of the table foot on the floor)
    and a map node name -> Spanish label for the UI. Hierarchy below the root: top-level parts and
    sub-assemblies (`Taburete_n`, `Banca_n`, `Sombrilla`), whose children are the leaves.
    """
    validate(params)
    lay = macro.layout(
        params["forma"],
        params["capacidad"],
        params["sombrilla"],
        largo=numeric_value(params, "largo"),
        ancho=numeric_value(params, "ancho"),
    )
    labels: dict[str, str] = {}
    children: list[Shape] = []

    def add(shape: Shape, name: str, label: str, rgb: tuple[float, float, float] | None = None) -> Shape:
        labels[name] = label
        return _tag(shape, name, rgb)

    finish = finish_rgb(params["acabado"])
    bolt = screw()

    children.append(add(table_base(lay), "Base_Mesa", "Base de la mesa", BLACK))
    children.append(add(table_top(lay), "Tablero_Mesa", "Tablero de la mesa", finish))
    for i, (x, y) in enumerate(lay.table_bolts, start=1):
        children.append(
            add(
                _at(bolt, x, y, lay.z_table_plate),
                f"Tornillo_M10_{i:02d}",
                f"Tornillo M10 de la mesa {i}",
                STEEL_SATIN,
            )
        )

    base_part, top_part = seat_base(lay), seat_top(lay)
    for n, (cx, cy) in enumerate(macro.seat_positions(lay), start=1):
        children.append(_seat_group(lay, n, cx, cy, base_part, top_part, bolt, finish, labels))

    if lay.umbrella_hole:
        umbrella = build_umbrella(params["sombrilla"])
        labels[umbrella.label] = "Sombrilla"
        labels[UmbrellaNames.mast] = "Mástil de la sombrilla"
        labels[UmbrellaNames.slider] = "Corredera de la sombrilla"
        for k in range(1, S_N + 1):
            labels[UmbrellaNames.rib(k)] = f"Varilla {k} de la sombrilla"
            labels[UmbrellaNames.stretcher(k)] = f"Tensor {k} de la sombrilla"
            labels[UmbrellaNames.panel(k)] = f"Panel de tela {k} de la sombrilla"
        children.append(umbrella)

    root = Compound(children=children)
    root.label = f"Exterior_{params['forma']}_{params['capacidad']}_{params['sombrilla']}_{params['acabado']}"
    return root, labels


def _seat_group(
    lay: Layout,
    n: int,
    cx: float,
    cy: float,
    base_part: Shape,
    top_part: Shape,
    bolt: Shape,
    finish: tuple[float, float, float],
    labels: dict[str, str],
) -> Shape:
    """Stool (hexagonal) or bench (rectangular) number n as a sub-assembly centred at (cx, cy)."""
    if lay.hexagonal:
        group, noun, art, short = f"Taburete_{n}", "taburete", "del", "T"
        base_name, seat_name = f"Base_Taburete_{n}", f"Asiento_Taburete_{n}"
    else:
        group, noun, art, short = f"Banca_{n}", "banca", "de la", "B"
        base_name, seat_name = f"Base_Banca_{n}", f"Asiento_Banca_{n}"
    labels[group] = f"{noun.capitalize()} {n}"
    labels[base_name] = f"Base {art} {noun} {n}" if lay.hexagonal else f"Estructura de la banca {n}"
    labels[seat_name] = f"Asiento {art} {noun} {n}" if lay.hexagonal else f"Tablón de la banca {n}"

    leaves: list[Shape] = [
        _tag(_at(base_part, cx, cy, 0), base_name, BLACK),
        _tag(_at(top_part, cx, cy, 0), seat_name, finish),
    ]
    for j, (x, y) in enumerate(lay.seat_bolts, start=1):
        name = f"Tornillo_M10_{short}{n}_{j:02d}"
        labels[name] = f"Tornillo M10 {art} {noun} {n} ({j})"
        leaves.append(_tag(_at(bolt, cx + x, cy + y, lay.z_seat_plate), name, STEEL_SATIN))
    sub = Compound(children=leaves)
    sub.label = group
    return sub
