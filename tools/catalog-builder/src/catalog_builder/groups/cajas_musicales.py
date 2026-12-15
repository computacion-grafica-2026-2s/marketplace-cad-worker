from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import ClassVar

from build123d import Color, Compound, Shape

from catalog_builder.groups.base import BuildError, BuiltModel, Combination
from catalog_builder.groups.caja_parametrica import COLORES, generar_caja

# Parameter value -> name token expected by generar_caja (first letter upper-case, as in DISENOS).
DESIGNS = {
    "abanico": "Abanico",
    "floral": "Floral",
    "llamas": "Llamas",
    "mandala": "Mandala",
    "rombos": "Rombos",
}
# Parameter value -> (largo, ancho, alto) in mm. Matches the backend seed option labels.
SIZES: dict[str, tuple[float, float, float]] = {
    "pequeno": (110.0, 80.0, 65.0),
    "mediano": (150.0, 110.0, 85.0),
    "grande": (200.0, 140.0, 105.0),
}
# Wall thickness (mm), fixed for every size.
ESPESOR = 3.0

PART_LABELS = {
    "Caja": "Caja",
    "Tapa_electronica": "Tapa electrónica",
    "Tapa_bisagra": "Tapa con bisagra",
    "Pasador": "Pasador",
}

# Texts of the technical drawing (title block). Same labels as the product in the backend seed.
PRODUCT_NAME = "Caja musical"
PARAMETER_LABELS = {"diseno": "Diseño", "tamano": "Tamaño"}
OPTION_LABELS = {
    "diseno": {
        "abanico": "Abanico",
        "floral": "Floral",
        "llamas": "Llamas",
        "mandala": "Mandala",
        "rombos": "Rombos",
    },
    "tamano": {
        "pequeno": "Pequeña (110 x 80 x 65 mm)",
        "mediano": "Mediana (150 x 110 x 85 mm)",
        "grande": "Grande (200 x 140 x 105 mm)",
    },
}


def _coloured(part: Shape, label: str) -> Shape:
    part.label = label
    part.color = Color(*COLORES[label])
    return part


class CajasMusicalesGroup:
    group = "cajas_musicales"
    template_id = "music-box"
    numeric_parameters: ClassVar[Mapping[str, tuple[float, float, float]]] = {}
    product_name = PRODUCT_NAME
    parameter_labels = PARAMETER_LABELS
    option_labels = OPTION_LABELS

    def __init__(self, sources_dir: Path | None = None) -> None:
        # The geometry comes from code, not from source files; the argument keeps the constructor
        # uniform with the other groups.
        del sources_dir

    def combinations(self) -> Sequence[Combination]:
        return [
            Combination({"diseno": diseno, "tamano": tamano}, f"{diseno}-{tamano}")
            for diseno in DESIGNS
            for tamano in SIZES
        ]

    def build(self, combination: Combination) -> BuiltModel:
        diseno = self._lookup(DESIGNS, combination.params, "diseno")
        largo, ancho, alto = self._size(combination.params)
        try:
            partes = generar_caja(diseno, largo, ancho, alto, ESPESOR)
        except ValueError as exc:
            raise BuildError(f"{self.group}/{combination.key}: {exc}") from exc
        except Exception as exc:  # OCP boolean/meshing failures surface as assorted exception types
            raise BuildError(f"{self.group}/{combination.key}: cannot build the model: {exc}") from exc

        children = []
        for name in PART_LABELS:  # stable order: Caja, Tapa_electronica, Tapa_bisagra, Pasador
            children.append(_coloured(partes[name], name))
        root = Compound(children=children)
        root.label = f"Caja_musical_{combination.key}"
        return BuiltModel(shape=root, part_labels=dict(PART_LABELS))

    @staticmethod
    def _lookup(table: Mapping[str, str], params: Mapping[str, str], name: str) -> str:
        value = params.get(name)
        if value is None or value not in table:
            raise BuildError(f"cajas_musicales: unknown {name} {value!r}")
        return table[value]

    @staticmethod
    def _size(params: Mapping[str, str]) -> tuple[float, float, float]:
        value = params.get("tamano")
        if value is None or value not in SIZES:
            raise BuildError(f"cajas_musicales: unknown tamano {value!r}")
        return SIZES[value]
