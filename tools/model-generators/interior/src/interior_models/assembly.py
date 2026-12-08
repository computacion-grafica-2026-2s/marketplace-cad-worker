"""Full assembly: desk, optional drawer unit and chair."""

from __future__ import annotations

from build123d import Compound, Shape

from . import furniture as f
from .catalog import GROUP, TEMPLATE_ID, validate
from .colors import BLACK_METAL, FABRIC, FINISH, PLYWOOD, RGB, STEEL, color

__all__ = ["GROUP", "TEMPLATE_ID", "build"]

SIDES = ("izquierda", "derecha")


def build(params: dict[str, str]) -> tuple[Compound, dict[str, str]]:
    """Build one combination.

    Returns the assembly (millimetres, +Z up, origin on the floor at the centre of the desk) and a map
    node name -> Spanish label. Hierarchy: root -> `Escritorio`, `Cajon` (only if cajon=con), `Silla` -> leaves.
    """
    validate(params)
    dims = f.DeskDims(width=float(params["ancho"]) * 10.0)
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
        d = f.drawer_unit(dims)
        children.append(
            group(
                "Cajon",
                "Cajón",
                [
                    leaf(d.carcass, "Estructura_Cajon", "Estructura del cajón", finish),
                    leaf(d.front, "Frente_Cajon", "Frente del cajón", finish),
                    leaf(d.box, "Caja_Cajon", "Caja interior del cajón", PLYWOOD),
                    leaf(d.handle, "Tirador_Cajon", "Tirador del cajón", STEEL),
                ],
            )
        )

    # Chair.
    chair: list[Shape] = [leaf(f.chair_seat(), "Asiento_Silla", "Asiento de la silla", FABRIC)]
    for i, shape in enumerate(f.chair_legs(), start=1):
        chair.append(leaf(shape, f"Pata_Silla_{i}", f"Pata {corners[i - 1]} de la silla", BLACK_METAL))
    for i, shape in enumerate(f.chair_back_posts()):
        chair.append(
            leaf(shape, f"Poste_Silla_{i + 1}", f"Poste {SIDES[i]} del respaldo de la silla", BLACK_METAL)
        )
    chair.append(leaf(f.chair_backrest(), "Respaldo_Silla", "Respaldo de la silla", FABRIC))
    children.append(group("Silla", "Silla", chair))

    root = Compound(children=children)
    root.label = f"Interior_{params['ancho']}_{params['cajon']}_{params['acabado']}"
    return root, labels
