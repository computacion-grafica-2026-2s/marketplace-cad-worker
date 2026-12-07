"""Render the same close-up of a model at several tessellation tolerances and tile them in one PNG.

usage: python scripts/detail_montage.py MODEL.step OUT.png [tol[:reduction] ...]
Used for the "what detail is lost" figure in INFORME.md.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from pdf3d.mesh import MeshOptions
from pdf3d.pipeline import load
from pdf3d.render import render_png
from pdf3d.views import View

CLOSE_UP = View("Detalle", (0.35, -1.0, 0.25))


def main() -> int:
    src, out = sys.argv[1], Path(sys.argv[2])
    specs = sys.argv[3:] or ["0.01", "0.05", "0.1", "0.2", "0.5", "1.0"]
    cases = [(float(s.split(":")[0]), float(s.split(":")[1]) if ":" in s else 0.0) for s in specs]
    tiles = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, (tol, red) in enumerate(cases):
            model = load(src, MeshOptions(linear_tol=tol, reduction=red))
            png = render_png(model, CLOSE_UP, Path(tmp) / f"{i}.png", size=(640, 460), zoom=2.6, edges=False)
            img = Image.open(png).convert("RGB")
            label = f"tol {tol} mm, decimacion {red:.0%} - {model.n_triangles} triangulos"
            ImageDraw.Draw(img).text((10, 10), label, fill=(0, 0, 0))
            tiles.append(img)
    cols = 3
    rows = (len(tiles) + cols - 1) // cols
    w, h = tiles[0].size
    sheet = Image.new("RGB", (cols * w, rows * h), "white")
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % cols) * w, (i // cols) * h))
    sheet.save(out)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
