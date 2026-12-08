"""Tessellation helper used by tests and the preview script (OCP BRepMesh, no numpy)."""

from __future__ import annotations

from dataclasses import dataclass, field

from build123d import Shape
from OCP.BRep import BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepTools import BRepTools
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS

Vec3 = tuple[float, float, float]

LINEAR_TOLERANCE_MM = 0.1
ANGULAR_TOLERANCE_RAD = 0.5


@dataclass
class Mesh:
    vertices: list[Vec3] = field(default_factory=list)
    triangles: list[tuple[int, int, int]] = field(default_factory=list)
    faces_without_mesh: int = 0  # B-rep faces for which BRepMesh produced no triangulation


def tessellate(
    shape: Shape, linear: float = LINEAR_TOLERANCE_MM, angular: float = ANGULAR_TOLERANCE_RAD
) -> Mesh:
    """Mesh a shape in world coordinates (mm). Triangles follow the face orientation (outward normals)."""
    raw = shape.wrapped
    BRepTools.Clean_s(raw)
    BRepMesh_IncrementalMesh(raw, linear, False, angular, True)
    mesh = Mesh()
    exp = TopExp_Explorer(raw, TopAbs_FACE)
    while exp.More():
        face = TopoDS.Face(exp.Current())
        exp.Next()
        loc = TopLoc_Location()
        poly = BRep_Tool.Triangulation_s(face, loc)
        if poly is None:
            mesh.faces_without_mesh += 1
            continue
        trsf = loc.Transformation()
        offset = len(mesh.vertices)
        for i in range(1, poly.NbNodes() + 1):
            p = poly.Node(i).Transformed(trsf)
            mesh.vertices.append((p.X(), p.Y(), p.Z()))
        reverse = face.Orientation() == TopAbs_REVERSED
        for i in range(1, poly.NbTriangles() + 1):
            a, b, c = (n - 1 + offset for n in poly.Triangle(i).Get())
            mesh.triangles.append((a, c, b) if reverse else (a, b, c))
    return mesh


def triangle_area(mesh: Mesh, tri: tuple[int, int, int]) -> float:
    (ax, ay, az), (bx, by, bz), (cx, cy, cz) = (mesh.vertices[i] for i in tri)
    ux, uy, uz = bx - ax, by - ay, bz - az
    vx, vy, vz = cx - ax, cy - ay, cz - az
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    return 0.5 * (nx * nx + ny * ny + nz * nz) ** 0.5
