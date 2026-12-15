from __future__ import annotations

import argparse
import sys

from build123d import export_step, export_stl

from catalog_builder.groups.base import Combination
from catalog_builder.groups.cajas_musicales import DESIGNS, CajasMusicalesGroup

DISENOS = list(DESIGNS)  # abanico, floral, llamas, mandala, rombos
ESPERADAS = ["Caja", "Tapa_electronica", "Tapa_bisagra", "Pasador"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Prueba el generador de cajas musicales.")
    parser.add_argument("--tamano", default="pequeno", choices=["pequeno", "mediano", "grande"])
    parser.add_argument("--export", action="store_true", help="exporta un STEP y un STL de ejemplo")
    args = parser.parse_args()

    group = CajasMusicalesGroup()
    fallos = 0
    for diseno in DISENOS:
        combo = Combination({"diseno": diseno, "tamano": args.tamano}, f"{diseno}-{args.tamano}")
        try:
            built = group.build(combo)
            nombres = [child.label for child in built.shape.children]
            ok = nombres == ESPERADAS
            print(f"{'OK  ' if ok else 'RARO'} {diseno:8s} -> {nombres}")
            if not ok:
                fallos += 1
        except Exception as exc:  # queremos ver cualquier fallo de geometr a
            print(f"FALLA {diseno:8s} -> {type(exc).__name__}: {exc}")
            fallos += 1

    if args.export and fallos == 0:
        combo = Combination({"diseno": "llamas", "tamano": args.tamano}, f"llamas-{args.tamano}")
        shape = group.build(combo).shape
        export_step(shape, "caja_prueba.step")
        export_stl(shape, "caja_prueba.stl")
        print("Exportado: caja_prueba.step y caja_prueba.stl")

    print(f"\n{len(DISENOS) - fallos}/{len(DISENOS)} dise os construidos.")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
