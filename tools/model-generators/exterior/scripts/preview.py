"""Render a contact sheet of the 36 combinations (VTK off screen) into out/.

Usage (from tools/model-generators/exterior):
    uv sync --group preview
    uv run python scripts/preview.py                       # out/contact_sheet.png
    uv run python scripts/preview.py --key hexagonal-6-abierta-madera --size 1400 --view side
    uv run python scripts/preview.py --key hexagonal-6-abierta-madera --size 1400 --view top

Needs numpy, vtk and pillow (dependency group `preview`). Not imported by the package.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import vtk
from PIL import Image, ImageDraw
from vtk.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray, vtk_to_numpy

from exterior_models import build, combinations, key
from exterior_models.meshing import tessellate
from exterior_models.tree import leaves

OUT_DIR = Path(__file__).resolve().parents[1] / "out"

# Camera directions (from the target towards the camera), +Z up.
VIEWS: dict[str, tuple[float, float, float]] = {
    "iso": (1.0, -1.1, 0.85),
    "side": (1.0, -0.001, 0.05),
    "top": (0.001, -0.001, 1.0),
}


def _polydata(vertices: np.ndarray, triangles: np.ndarray) -> vtk.vtkPolyData:
    pd = vtk.vtkPolyData()
    pts = vtk.vtkPoints()
    pts.SetData(numpy_to_vtk(np.ascontiguousarray(vertices, dtype=np.float64), deep=True))
    pd.SetPoints(pts)
    cells = np.hstack([np.full((len(triangles), 1), 3, dtype=np.int64), triangles.astype(np.int64)]).ravel()
    ca = vtk.vtkCellArray()
    ca.ImportLegacyFormat(numpy_to_vtkIdTypeArray(cells, deep=True))
    pd.SetPolys(ca)
    return pd


def render(params: dict[str, str], size: tuple[int, int], view: str) -> Image.Image:
    root, _ = build(params)
    ren = vtk.vtkRenderer()
    ren.SetBackground(1.0, 1.0, 1.0)
    lo = np.full(3, np.inf)
    hi = np.full(3, -np.inf)
    for leaf in leaves(root):
        mesh = tessellate(leaf)
        if not mesh.triangles:
            continue
        v = np.array(mesh.vertices)
        t = np.array(mesh.triangles)
        lo, hi = np.minimum(lo, v.min(axis=0)), np.maximum(hi, v.max(axis=0))
        normals = vtk.vtkPolyDataNormals()
        normals.SetInputData(_polydata(v, t))
        normals.SetFeatureAngle(40.0)
        normals.SetSplitting(True)
        normals.ConsistencyOff()
        normals.AutoOrientNormalsOff()
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputConnection(normals.GetOutputPort())
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        prop = actor.GetProperty()
        r, g, b, _a = tuple(leaf.color) if leaf.color is not None else (0.7, 0.7, 0.7, 1.0)
        prop.SetColor(r, g, b)
        prop.SetAmbient(0.3)
        prop.SetDiffuse(0.8)
        prop.SetSpecular(0.1)
        prop.BackfaceCullingOff()
        ren.AddActor(actor)

    centre = (lo + hi) / 2
    radius = float(np.linalg.norm(hi - lo)) / 2
    direction = np.array(VIEWS[view])
    direction = direction / np.linalg.norm(direction)
    cam = ren.GetActiveCamera()
    cam.SetFocalPoint(*centre)
    cam.SetViewAngle(30)
    distance = radius / np.sin(np.radians(15)) * (1.05 if view == "iso" else 0.95)
    cam.SetPosition(*(centre + direction * distance))
    cam.SetViewUp(0, 0, 1) if view != "top" else cam.SetViewUp(0, 1, 0)
    ren.ResetCameraClippingRange()

    win = vtk.vtkRenderWindow()
    win.SetOffScreenRendering(1)
    win.SetMultiSamples(4)
    win.AddRenderer(ren)
    win.SetSize(*size)
    win.Render()
    grab = vtk.vtkWindowToImageFilter()
    grab.SetInput(win)
    grab.Update()
    img = grab.GetOutput()
    w, h, _ = img.GetDimensions()
    arr = vtk_to_numpy(img.GetPointData().GetScalars()).reshape(h, w, -1)
    win.Finalize()
    return Image.fromarray(np.ascontiguousarray(np.flipud(arr[:, :, :3])))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--key", help="render only this combination (default: contact sheet of all 36)")
    ap.add_argument("--size", type=int, default=420, help="cell width in px (height = 0.85 * width)")
    ap.add_argument("--view", choices=sorted(VIEWS), default="iso")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()

    OUT_DIR.mkdir(exist_ok=True)
    w, h = args.size, int(args.size * 0.85)
    combos = combinations()
    if args.key:
        combos = [p for p in combos if key(p) == args.key]
        if not combos:
            print(f"unknown key: {args.key}", file=sys.stderr)
            return 2
        target = args.out or OUT_DIR / f"{args.key}-{args.view}.png"
        render(combos[0], (w, h), args.view).save(target)
        print(target)
        return 0

    # Rows: forma x capacidad; columns: sombrilla x acabado (the order of combinations()).
    cols = 6
    label_h = 22
    sheet = Image.new("RGB", (cols * w, (len(combos) // cols) * (h + label_h)), "white")
    draw = ImageDraw.Draw(sheet)
    for i, params in enumerate(combos):
        x, y = (i % cols) * w, (i // cols) * (h + label_h)
        sheet.paste(render(params, (w, h), args.view), (x, y))
        draw.text((x + 6, y + h + 4), key(params), fill=(0, 0, 0))
    target = args.out or OUT_DIR / "contact_sheet.png"
    sheet.save(target)
    print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
