"""Full assembly: desk, optional drawer unit and chair."""

from __future__ import annotations

from build123d import Compound, Shape

from . import furniture as f
from .catalog import DEFAULT_ANCHO, DEFAULT_LARGO, GROUP, TEMPLATE_ID, numeric_value, validate
from .colors import BLACK_METAL, FABRIC, FINISH, PLYWOOD, RGB, STEEL, color

__all__ = ["GROUP", "TEMPLATE_ID", "build"]

SIDES = ("izquierda", "derecha")


def build(params: dict[str, str]) -> tuple[Compound, dict[str, str]]:
    """Build one combination.

    Returns the assembly (millimetres, +Z up, origin on the floor at the centre of the desk) and a map
    node name -> Spanish label. Hierarchy: root -> `Escritorio`, `Cajon` (only if cajon=con), `Silla` -> leaves.

    `largo` (desk width, X) and `ancho` (desk depth / fondo, Y) are optional numbers in cm; when absent
    they fall back to the default size.
    """
    validate(params)
    largo_cm = numeric_value(params, "largo")
    ancho_cm = numeric_value(params, "ancho")
    width = (largo_cm if largo_cm is not None else DEFAULT_LARGO) * 10.0
    depth = (ancho_cm if ancho_cm is not None else DEFAULT_ANCHO) * 10.0
    dims = f.DeskDims(width=width, depth=depth)
    finish = FINISH[params["acabado"]]
    labels: dict[str, str] = {}

    def leaf(shape: Shape, name: str, label: str, rgb: RGB) -> Shape:
        shape.label = name
        shape.color = color(rgb)
        labels[name] = label
        return shape

    def group(name: str, label: str, children: list[Shape]) -> Compound:
        sub = Compound(children=children)
        sub.label = name
        labels[name] = label
        return sub

    # Desk.
    desk: list[Shape] = [leaf(f.desk_top(dims), "Tablero_Escritorio", "Tablero del escritorio", finish)]
    corners = ("delantera izquierda", "delantera derecha", "trasera izquierda", "trasera derecha")
    for i, shape in enumerate(f.desk_legs(dims), start=1):
        desk.append(leaf(shape, f"Pata_Escritorio_{i}", f"Pata {corners[i - 1]} del escritorio", finish))
    for i, shape in enumerate(f.desk_side_rails(dims)):
        desk.append(
            leaf(shape, f"Larguero_Lateral_{i + 1}", f"Larguero lateral {SIDES[i]} del escritorio", finish)
        )
    desk.append(leaf(f.desk_back_rail(dims), "Larguero_Trasero", "Larguero trasero del escritorio", finish))
    for i, shape in enumerate(f.desk_screws(dims), start=1):
        desk.append(leaf(shape, f"Tornillo_M6_{i}", f"Tornillo M6 del escritorio {i}", STEEL))
    children: list[Shape] = [group("Escritorio", "Escritorio", desk)]

    # Optional drawer unit.
    if params["cajon"] == "con":
        drw = f.drawer_unit(dims)
        children.append(
            group(
                "Cajon",
                "Cajón",
                [
                    leaf(drw.carcass, "Estructura_Cajon", "Estructura del cajón", finish),
                    leaf(drw.front, "Frente_Cajon", "Frente del cajón", finish),
                    leaf(drw.box, "Caja_Cajon", "Caja interior del cajón", PLYWOOD),
                    leaf(drw.handle, "Tirador_Cajon", "Tirador del cajón", STEEL),
                ],
            )
        )

    # Chair.
    chair: list[Shape] = [leaf(f.chair_seat(dims), "Asiento_Silla", "Asiento de la silla", FABRIC)]
    for i, shape in enumerate(f.chair_legs(dims), start=1):
        chair.append(leaf(shape, f"Pata_Silla_{i}", f"Pata {corners[i - 1]} de la silla", BLACK_METAL))
    for i, shape in enumerate(f.chair_back_posts(dims)):
        chair.append(
            leaf(shape, f"Poste_Silla_{i + 1}", f"Poste {SIDES[i]} del respaldo de la silla", BLACK_METAL)
        )
    chair.append(leaf(f.chair_backrest(dims), "Respaldo_Silla", "Respaldo de la silla", FABRIC))
    children.append(group("Silla", "Silla", chair))

    root = Compound(children=children)
    root.label = f"Interior_{width:g}x{depth:g}_{params['cajon']}_{params['acabado']}"
    return root, labels
