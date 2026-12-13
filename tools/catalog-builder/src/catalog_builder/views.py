"""Camera views shared by the PDF 3D views (C2W matrices) and the static fallback render."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from catalog_builder.mesh import FloatArray, Model

FOV_DEG = 30.0


@dataclass(frozen=True)
class View:
    name: str  # shown in Acrobat's view list
    c2c: tuple[float, float, float]  # direction from the centre of orbit towards the camera (world, Z up)


VIEWS = [
    View("Isometrica", (1.0, -1.2, 0.9)),
    View("Frontal", (0.0, -1.0, 0.0)),
    View("Superior", (0.0, 0.0, 1.0)),
    View("Lateral", (1.0, 0.0, 0.0)),
]


# Views of the technical drawing (parallel projection), first-angle method (ISO 128 / NTC 1777): the top view
# goes below the front view and the view from the left goes to the right of it.
ORTHO_FRONT = View("Vista frontal", (0.0, -1.0, 0.0))
ORTHO_TOP = View("Vista superior", (0.0, 0.0, 1.0))
ORTHO_LEFT = View("Vista lateral izquierda", (-1.0, 0.0, 0.0))


def orbit(model: Model) -> tuple[FloatArray, float]:
    """Centre of the bounding box and a camera distance that fits the bounding sphere in the FOV."""
    lo, hi = model.bounds()
    centre = (lo + hi) / 2
    radius = float(np.linalg.norm(hi - lo) / 2)
    distance = radius / np.sin(np.radians(FOV_DEG / 2)) * 1.05
    return centre, distance


def camera_frame(c2c: tuple[float, float, float]) -> tuple[FloatArray, FloatArray, FloatArray]:
    """(left, up, view) unit vectors, the PDF 3D camera axes (ISO 32000-1 13.6.4; same maths as media9)."""
    view = -np.asarray(c2c, dtype=float)
    view /= np.linalg.norm(view)
    if abs(view[0]) + abs(view[1]) < 1e-12:  # straight top or bottom view
        up = np.array([0.0, 1.0, 0.0]) if view[2] < 0 else np.array([0.0, -1.0, 0.0])
        left = np.array([-1.0, 0.0, 0.0])
    else:
        up = np.array([0.0, 0.0, 1.0]) - view[2] * view
        up /= np.linalg.norm(up)
        left = np.cross(up, view)
        left /= np.linalg.norm(left)
    return left, up, view


def c2w(model: Model, view: View) -> tuple[list[float], float]:
    """12-number camera-to-world matrix and the centre-of-orbit distance for a PDF 3D view."""
    centre, distance = orbit(model)
    left, up, v = camera_frame(view.c2c)
    trans = centre - distance * v
    return [float(x) for x in (*left, *up, *v, *trans)], float(distance)
