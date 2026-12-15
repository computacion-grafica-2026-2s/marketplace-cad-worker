"""Synthetic `demo` group: a box and a cylinder built in code. No STEP files; used by tests and CI."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar

from build123d import Align, Box, Color, Compound, Cylinder, Location, Shape

from catalog_builder.groups.base import BuildError, BuiltModel, Combination

_LABELS = {
    "Base": "Base",
    "Cuerpo": "Cuerpo",
    "Accesorios": "Accesorios",
    "Perilla": "Perilla",
}


def _coloured(shape: Shape, label: str, rgb: tuple[float, float, float]) -> Shape:
    shape.label = label
    shape.color = Color(*rgb)
    return shape


class DemoGroup:
    group = "demo"
    template_id = "demo-template"
    numeric_parameters: ClassVar[dict[str, tuple[float, float, float]]] = {}
    product_name = "Modelo de demostración"
    parameter_labels: ClassVar[dict[str, str]] = {"forma": "Forma"}
    option_labels: ClassVar[dict[str, dict[str, str]]] = {"forma": {"caja": "Caja", "cilindro": "Cilindro"}}

    def __init__(self, sources_dir: Path | None = None) -> None:
        # The demo needs no sources; the argument keeps the constructor uniform with other groups.
        del sources_dir

    def combinations(self) -> Sequence[Combination]:
        return [
            Combination({"forma": "caja"}, "caja"),
            Combination({"forma": "cilindro"}, "cilindro"),
        ]

    def build(self, combination: Combination) -> BuiltModel:
        forma = combination.params["forma"]
        base = Box(60, 60, 4, align=(Align.CENTER, Align.CENTER, Align.MIN))
        if forma == "caja":
            body = Box(40, 40, 30, align=(Align.CENTER, Align.CENTER, Align.MIN))
        elif forma == "cilindro":
            body = Cylinder(20, 30, align=(Align.CENTER, Align.CENTER, Align.MIN))
        else:
            raise BuildError(f"demo: unknown forma {forma!r}")
        body = body.moved(Location((0, 0, 4)))
        knob = Cylinder(4, 8, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(Location((0, 0, 34)))
        accessories = Compound(children=[_coloured(knob, "Perilla", (0.8, 0.1, 0.1))])
        accessories.label = "Accesorios"
        root = Compound(
            children=[
                _coloured(base, "Base", (0.2, 0.2, 0.25)),
                _coloured(body, "Cuerpo", (0.2, 0.5, 0.8)),
                accessories,
            ]
        )
        root.label = f"Demo_{forma}"
        return BuiltModel(shape=root, part_labels={k: v for k, v in _LABELS.items() if k != "Accesorios"})
