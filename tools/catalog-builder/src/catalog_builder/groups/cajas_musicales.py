"""Group `cajas_musicales`: 15 fixed STEP files (5 designs x 3 sizes), one product template `music-box`.

Files are named `Caja_v2_<Diseno>_<Tamano>_<LxAxH>.step` with "Pequena" written without the eñe.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from build123d import Compound, import_step

from catalog_builder.groups.base import BuildError, BuiltModel, Combination

DESIGNS = {  # parameter value -> file name token
    "abanico": "Abanico",
    "floral": "Floral",
    "llamas": "Llamas",
    "mandala": "Mandala",
    "rombos": "Rombos",
}
SIZES = {
    "pequeno": "Pequena",
    "mediano": "Mediana",
    "grande": "Grande",
}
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


class CajasMusicalesGroup:
    group = "cajas_musicales"
    template_id = "music-box"
    product_name = PRODUCT_NAME
    parameter_labels = PARAMETER_LABELS
    option_labels = OPTION_LABELS

    def __init__(self, sources_dir: Path | None = None) -> None:
        self.sources_dir = sources_dir

    def combinations(self) -> Sequence[Combination]:
        return [
            Combination({"diseno": diseno, "tamano": tamano}, f"{diseno}-{tamano}")
            for diseno in DESIGNS
            for tamano in SIZES
        ]

    def step_path(self, combination: Combination) -> Path:
        """Locate the STEP file of a combination. Exactly one file must match."""
        if self.sources_dir is None:
            raise BuildError("cajas_musicales needs the sources directory (--sources or CATALOG_SOURCES_DIR)")
        if not self.sources_dir.is_dir():
            raise BuildError(f"sources directory not found: {self.sources_dir}")
        diseno = DESIGNS[combination.params["diseno"]]
        tamano = SIZES[combination.params["tamano"]]
        pattern = f"Caja_v2_{diseno}_{tamano}_*.step"
        found = sorted(self.sources_dir.glob(pattern))
        if not found:
            raise BuildError(f"STEP file not found: {self.sources_dir}/{pattern}")
        if len(found) > 1:
            raise BuildError(f"ambiguous STEP files for {combination.key}: {[p.name for p in found]}")
        return found[0]

    def build(self, combination: Combination) -> BuiltModel:
        path = self.step_path(combination)
        try:
            shape = import_step(path)
        except Exception as exc:  # OCP raises assorted exception types on corrupt files
            raise BuildError(f"cannot read STEP file {path.name}: {exc}") from exc
        if not isinstance(shape, Compound) or not list(shape.children):
            raise BuildError(f"STEP file {path.name} has no assembly with parts")
        return BuiltModel(shape=shape, part_labels=dict(PART_LABELS))
