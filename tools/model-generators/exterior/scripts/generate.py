"""Generate one exterior model at a chosen size and export it to STEP.

This is the demostrable piece of the parametric exterior: give it a length and width in cm and it
builds a model at exactly that size and writes a STEP file (real CAD geometry), plus an optional
PNG preview.

Usage (from tools/model-generators/exterior):
    uv run python scripts/generate.py --largo 200 --ancho 120
    uv run python scripts/generate.py --forma rectangular --capacidad 6 --sombrilla abierta \
        --acabado madera --largo 260 --ancho 150 --png

The ENUM options keep their meaning (forma, capacidad, sombrilla, acabado). `--largo` and `--ancho`
are the parametric dimensions in centimetres; omit them to use the size derived from `capacidad`.
STEP needs only build123d (already a runtime dep). `--png` additionally needs the `preview` group
(numpy, vtk, pillow).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from build123d import export_step

from exterior_models import build, key
from exterior_models.catalog import NUMERIC_PARAMETERS

OUT_DIR = Path(__file__).resolve().parents[1] / "out"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--forma", default="rectangular", choices=["rectangular", "hexagonal"])
    ap.add_argument("--capacidad", default="6", choices=["4", "6", "8"])
    ap.add_argument("--sombrilla", default="abierta", choices=["ninguna", "abierta", "cerrada"])
    ap.add_argument("--acabado", default="madera", choices=["madera", "acero"])
    lo_l, hi_l, _ = NUMERIC_PARAMETERS["largo"]
    lo_a, hi_a, _ = NUMERIC_PARAMETERS["ancho"]
    ap.add_argument("--largo", type=float, default=None, help=f"table length in cm ({lo_l:g}-{hi_l:g})")
    ap.add_argument("--ancho", type=float, default=None, help=f"table width in cm ({lo_a:g}-{hi_a:g})")
    ap.add_argument("--png", action="store_true", help="also render an isometric PNG preview")
    ap.add_argument("--out", type=Path, default=None, help="output STEP path")
    args = ap.parse_args()

    params: dict[str, str] = {
        "forma": args.forma,
        "capacidad": args.capacidad,
        "sombrilla": args.sombrilla,
        "acabado": args.acabado,
    }
    if args.largo is not None:
        params["largo"] = f"{args.largo:g}"
    if args.ancho is not None:
        params["ancho"] = f"{args.ancho:g}"

    try:
        combo_key = key(params)  # validates ranges/steps and builds the unique key
        root, _labels = build(params)
    except ValueError as exc:
        print(f"invalid configuration: {exc}", file=sys.stderr)
        return 2

    OUT_DIR.mkdir(exist_ok=True)
    step_path = args.out or OUT_DIR / f"exterior-{combo_key}.step"
    export_step(root, str(step_path))
    print(f"STEP: {step_path}")

    if args.png:
        from scripts.preview import render  # imported lazily: optional heavy deps (numpy, vtk)

        png_path = OUT_DIR / f"exterior-{combo_key}.png"
        render(params, (1200, 1020), "iso").save(png_path)
        print(f"PNG:  {png_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
