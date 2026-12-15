"""Generate one interior model at a chosen size and export it to STEP.

This is the demostrable piece of the parametric interior: give it a width and depth in cm and it
builds a model at exactly that size and writes a STEP file (real CAD geometry), plus an optional
PNG preview.

Usage (from tools/model-generators/interior):
    uv run python scripts/generate.py --largo 180 --ancho 70
    uv run python scripts/generate.py --cajon con --acabado nogal --largo 200 --ancho 90 --png

The ENUM options keep their meaning (cajon, acabado). `--largo` (desk width) and `--ancho` (desk
depth / fondo) are the parametric dimensions in centimetres; omit them to use the default size.
STEP needs only build123d (already a runtime dep). `--png` additionally needs the `preview` group
(numpy, vtk, pillow).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from build123d import export_step

from interior_models import build, key
from interior_models.catalog import NUMERIC_PARAMETERS

OUT_DIR = Path(__file__).resolve().parents[1] / "out"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cajon", default="con", choices=["sin", "con"])
    ap.add_argument("--acabado", default="roble", choices=["roble", "nogal", "blanco"])
    lo_l, hi_l, _ = NUMERIC_PARAMETERS["largo"]
    lo_a, hi_a, _ = NUMERIC_PARAMETERS["ancho"]
    ap.add_argument("--largo", type=float, default=None, help=f"desk width in cm ({lo_l:g}-{hi_l:g})")
    ap.add_argument("--ancho", type=float, default=None, help=f"desk depth in cm ({lo_a:g}-{hi_a:g})")
    ap.add_argument("--png", action="store_true", help="also render an isometric PNG preview")
    ap.add_argument("--out", type=Path, default=None, help="output STEP path")
    args = ap.parse_args()

    params: dict[str, str] = {"cajon": args.cajon, "acabado": args.acabado}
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
    step_path = args.out or OUT_DIR / f"interior-{combo_key}.step"
    export_step(root, str(step_path))
    print(f"STEP: {step_path}")

    if args.png:
        from scripts.preview import render  # imported lazily: optional heavy deps (numpy, vtk)

        png_path = OUT_DIR / f"interior-{combo_key}.png"
        render(params, (1200, 1020), "iso").save(png_path)
        print(f"PNG:  {png_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
