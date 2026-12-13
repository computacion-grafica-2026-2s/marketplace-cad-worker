"""Static fallback image of the model, rendered off screen with VTK (BSD-3-Clause).

VTK picks an EGL or OSMesa off-screen context when there is no X display, so this runs headless.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import vtk
from vtk.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray

from catalog_builder.mesh import FloatArray, Model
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


@dataclass(frozen=True)
class OrthoImage:
    """A parallel-projection render whose pixels map exactly to model millimetres.

    The image covers ``u_range`` x ``v_range`` (mm, along the image right and up axes) plus nothing else, so
    a point at ``u`` mm is ``(u - u_range[0]) / mm_per_px`` pixels from the left edge.
    """

    path: Path
    width_px: int
    height_px: int
    mm_per_px: float
    u_range: tuple[float, float]
    v_range: tuple[float, float]


def _extent(model: Model, axis: FloatArray) -> tuple[float, float]:
    allv = np.concatenate([p.vertices for p in model.parts])
    proj = allv @ axis
    return float(proj.min()), float(proj.max())


def render_ortho_png(
    model: Model,
    view: View,
    path: Path,
    mm_per_px: float,
    margin_mm: float = 0.0,
    max_px: int = 3000,
) -> OrthoImage:
    """Technical view: parallel projection, light faces in the part colour, black crease and silhouette lines.

    ``mm_per_px`` is raised when the image would exceed ``max_px`` on either side; the returned value is the
    one actually used.
    """
    left, up, v = camera_frame(view.c2c)
    right = -left
    u_lo, u_hi = _extent(model, right)
    v_lo, v_hi = _extent(model, up)
    u_lo, u_hi, v_lo, v_hi = u_lo - margin_mm, u_hi + margin_mm, v_lo - margin_mm, v_hi + margin_mm
    width_mm, height_mm = max(u_hi - u_lo, 1e-6), max(v_hi - v_lo, 1e-6)
    mm_per_px = max(mm_per_px, width_mm / max_px, height_mm / max_px)
    width_px = max(2, round(width_mm / mm_per_px))
    height_px = max(2, round(height_mm / mm_per_px))
    # Recentre on the rounded pixel grid so the mapping stays exact.
    u_mid, v_mid = (u_lo + u_hi) / 2, (v_lo + v_hi) / 2
    u_lo, u_hi = u_mid - width_px * mm_per_px / 2, u_mid + width_px * mm_per_px / 2
    v_lo, v_hi = v_mid - height_px * mm_per_px / 2, v_mid + height_px * mm_per_px / 2

    ren = vtk.vtkRenderer()
    ren.SetBackground(1.0, 1.0, 1.0)
    cam = ren.GetActiveCamera()
    centre, distance = orbit(model)
    # The focal point is the centre of the image, moved along the view direction to the model centre.
    depth = float(centre @ v)
    focal = right * u_mid + up * v_mid + v * depth
    cam.ParallelProjectionOn()
    cam.SetFocalPoint(*focal)
    cam.SetPosition(*(focal - 2 * distance * v))
    cam.SetViewUp(*up)
    cam.SetParallelScale(height_px * mm_per_px / 2)
    for part in model.parts:
        pd = _polydata(part.vertices, part.faces, part.normals)
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputData(pd)
        mapper.SetResolveCoincidentTopologyToPolygonOffset()
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        prop = actor.GetProperty()
        # Part colour washed towards white: parts stay distinguishable and the lines dominate.
        prop.SetColor(*(0.25 * np.asarray(part.rgba[:3]) + 0.75))
        prop.SetAmbient(0.55)
        prop.SetDiffuse(0.45)
        prop.SetSpecular(0.0)
        ren.AddActor(actor)

        edges = vtk.vtkFeatureEdges()
        edges.SetInputData(pd)
        edges.BoundaryEdgesOn()
        edges.FeatureEdgesOn()
        edges.SetFeatureAngle(25.0)
        edges.ManifoldEdgesOff()
        edges.NonManifoldEdgesOff()
        silhouette = vtk.vtkPolyDataSilhouette()
        silhouette.SetInputData(pd)
        silhouette.SetCamera(cam)
        silhouette.SetEnableFeatureAngle(0)
        for source in (edges, silhouette):
            line_mapper = vtk.vtkPolyDataMapper()
            line_mapper.SetInputConnection(source.GetOutputPort())
            line_mapper.ScalarVisibilityOff()
            line_actor = vtk.vtkActor()
            line_actor.SetMapper(line_mapper)
            line_prop = line_actor.GetProperty()
            line_prop.SetColor(0.05, 0.05, 0.05)
            line_prop.SetLineWidth(1.5)
            line_prop.LightingOff()
            ren.AddActor(line_actor)
    ren.ResetCameraClippingRange()

    win = vtk.vtkRenderWindow()
    win.SetOffScreenRendering(1)
    win.SetMultiSamples(8)
    win.AddRenderer(ren)
    win.SetSize(width_px, height_px)
    win.Render()
    grab = vtk.vtkWindowToImageFilter()
    grab.SetInput(win)
    grab.Update()
    writer = vtk.vtkPNGWriter()
    writer.SetFileName(str(path))
    writer.SetInputConnection(grab.GetOutputPort())
    writer.Write()
    win.Finalize()
    return OrthoImage(path, width_px, height_px, mm_per_px, (u_lo, u_hi), (v_lo, v_hi))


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
