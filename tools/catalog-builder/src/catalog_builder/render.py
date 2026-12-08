"""Static fallback image of the model, rendered off screen with VTK (BSD-3-Clause).

VTK picks an EGL or OSMesa off-screen context when there is no X display, so this runs headless.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import vtk
from vtk.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray

from catalog_builder.mesh import Model
from catalog_builder.views import FOV_DEG, View, camera_frame, orbit


def _polydata(vertices: np.ndarray, faces: np.ndarray, normals: np.ndarray | None) -> vtk.vtkPolyData:
    pd = vtk.vtkPolyData()
    pts = vtk.vtkPoints()
    pts.SetData(numpy_to_vtk(np.ascontiguousarray(vertices, dtype=np.float64), deep=True))
    pd.SetPoints(pts)
    cells = np.hstack([np.full((faces.shape[0], 1), 3, dtype=np.int64), faces.astype(np.int64)]).ravel()
    ca = vtk.vtkCellArray()
    ca.ImportLegacyFormat(numpy_to_vtkIdTypeArray(cells, deep=True))
    pd.SetPolys(ca)
    if normals is not None:
        pd.GetPointData().SetNormals(numpy_to_vtk(np.ascontiguousarray(normals, dtype=np.float64), deep=True))
    return pd


def render_png(
    model: Model,
    view: View,
    path: Path,
    size: tuple[int, int] = (1600, 1100),
    zoom: float = 1.0,
    edges: bool = False,
) -> Path:
    """Render one view. zoom > 1 moves the camera closer (for detail crops); edges draws the triangles."""
    ren = vtk.vtkRenderer()
    ren.SetBackground(1.0, 1.0, 1.0)
    for part in model.parts:
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputData(_polydata(part.vertices, part.faces, part.normals))
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        prop = actor.GetProperty()
        prop.SetColor(*part.rgba[:3])
        prop.SetOpacity(part.rgba[3])
        prop.SetAmbient(0.25)
        prop.SetDiffuse(0.8)
        prop.SetSpecular(0.15)
        if edges:
            prop.EdgeVisibilityOn()
            prop.SetEdgeColor(0.15, 0.15, 0.15)
            prop.SetLineWidth(0.5)
        ren.AddActor(actor)
    centre, distance = orbit(model)
    distance /= zoom
    _, up, v = camera_frame(view.c2c)
    cam = ren.GetActiveCamera()
    cam.SetFocalPoint(*centre)
    cam.SetPosition(*(centre - distance * v))
    cam.SetViewUp(*up)
    cam.SetViewAngle(FOV_DEG)
    ren.ResetCameraClippingRange()

    win = vtk.vtkRenderWindow()
    win.SetOffScreenRendering(1)
    win.SetMultiSamples(8)
    win.AddRenderer(ren)
    win.SetSize(*size)
    win.Render()
    grab = vtk.vtkWindowToImageFilter()
    grab.SetInput(win)
    grab.Update()
    writer = vtk.vtkPNGWriter()
    writer.SetFileName(str(path))
    writer.SetInputConnection(grab.GetOutputPort())
    writer.Write()
    win.Finalize()
    return path
