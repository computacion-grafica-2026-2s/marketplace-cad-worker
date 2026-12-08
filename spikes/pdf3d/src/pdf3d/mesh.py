"""Triangle meshes per part: tessellation of OCP shapes, welding, decimation and crease splitting."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np
import numpy.typing as npt
from OCP.BRep import BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepTools import BRepTools
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Shape
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

FloatArray = npt.NDArray[np.float64]
IntArray = npt.NDArray[np.int64]


@dataclass
class Part:
    """One named, coloured leaf of the model tree, already in world coordinates (mm)."""

    name: str
    rgba: tuple[float, float, float, float]
    vertices: FloatArray
    faces: IntArray
    normals: FloatArray | None = None  # per-vertex normals, same length as vertices
    group: str = ""  # optional sub-assembly name under the model root ("" = directly under the root)

    @property
    def n_triangles(self) -> int:
        return int(self.faces.shape[0])


@dataclass
class Model:
    """A model is a named root group with a flat list of parts (enough for these products)."""

    name: str
    parts: list[Part] = field(default_factory=list)

    @property
    def n_triangles(self) -> int:
        return sum(p.n_triangles for p in self.parts)

    @property
    def n_vertices(self) -> int:
        return sum(int(p.vertices.shape[0]) for p in self.parts)

    def bounds(self) -> tuple[FloatArray, FloatArray]:
        allv = np.concatenate([p.vertices for p in self.parts])
        return allv.min(axis=0), allv.max(axis=0)


def tessellate(shape: TopoDS_Shape, linear_tol: float, angular_tol: float) -> tuple[FloatArray, IntArray]:
    """Mesh a B-rep with BRepMesh and return (vertices, faces) with one vertex block per B-rep face.

    linear_tol is the absolute chordal deflection in model units (mm); angular_tol is in radians.
    """
    BRepTools.Clean_s(shape)  # drop any previous triangulation so the tolerance is honoured
    BRepMesh_IncrementalMesh(shape, linear_tol, False, angular_tol, True)
    verts: list[FloatArray] = []
    tris: list[IntArray] = []
    offset = 0
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = TopoDS.Face(exp.Current())
        exp.Next()
        loc = TopLoc_Location()
        poly = BRep_Tool.Triangulation_s(face, loc)
        if poly is None:
            continue
        trsf = loc.Transformation()
        n_nodes = poly.NbNodes()
        pts = np.empty((n_nodes, 3))
        for i in range(n_nodes):
            p = poly.Node(i + 1).Transformed(trsf)
            pts[i] = (p.X(), p.Y(), p.Z())
        n_tri = poly.NbTriangles()
        idx = np.empty((n_tri, 3), dtype=np.int64)
        for i in range(n_tri):
            idx[i] = poly.Triangle(i + 1).Get()
        idx -= 1
        if face.Orientation() == TopAbs_REVERSED:
            idx = idx[:, ::-1]
        verts.append(pts)
        tris.append(idx + offset)
        offset += n_nodes
    if not verts:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64)
    return np.concatenate(verts), np.concatenate(tris)


def weld(vertices: FloatArray, faces: IntArray, quantum: float = 1e-4) -> tuple[FloatArray, IntArray]:
    """Merge coincident vertices (within `quantum` mm) and drop degenerate triangles."""
    keys = np.round(vertices / quantum).astype(np.int64)
    _, first, inverse = np.unique(keys, axis=0, return_index=True, return_inverse=True)
    new_faces = inverse.reshape(-1)[faces]
    ok = (
        (new_faces[:, 0] != new_faces[:, 1])
        & (new_faces[:, 1] != new_faces[:, 2])
        & (new_faces[:, 0] != new_faces[:, 2])
    )
    return vertices[first], new_faces[ok]


def decimate(vertices: FloatArray, faces: IntArray, reduction: float) -> tuple[FloatArray, IntArray]:
    """Quadric edge-collapse decimation (fast-simplification). reduction=0.75 keeps ~25% of triangles."""
    if reduction <= 0.0 or faces.shape[0] < 200:
        return vertices, faces
    import fast_simplification  # local import: optional stage

    v, f = fast_simplification.simplify(vertices.astype(np.float32), faces.astype(np.int32), reduction)
    return np.asarray(v, dtype=np.float64), np.asarray(f, dtype=np.int64)


def face_normals(vertices: FloatArray, faces: IntArray) -> tuple[FloatArray, FloatArray]:
    """Return (unit normals, areas) of each triangle."""
    a, b, c = (vertices[faces[:, i]] for i in range(3))
    cross = np.cross(b - a, c - a)
    norm = np.linalg.norm(cross, axis=1)
    unit = cross / np.maximum(norm, 1e-30)[:, None]
    return unit, 0.5 * norm


def crease_split(
    vertices: FloatArray, faces: IntArray, crease_deg: float = 30.0
) -> tuple[FloatArray, IntArray, FloatArray]:
    """Split vertices along edges sharper than `crease_deg` and compute smooth per-vertex normals.

    The corners of a vertex stay merged when their faces are joined, around the vertex, by edges
    whose dihedral angle is below the crease angle. Each resulting group becomes one output vertex.
    """
    n_f = faces.shape[0]
    fn, area = face_normals(vertices, faces)
    # Every directed edge occurrence: (face, local corner k) -> vertices (faces[f,k], faces[f,k+1]).
    f_idx = np.repeat(np.arange(n_f), 3)
    k_idx = np.tile(np.arange(3), n_f)
    v0 = faces[f_idx, k_idx]
    v1 = faces[f_idx, (k_idx + 1) % 3]
    c0 = 3 * f_idx + k_idx
    c1 = 3 * f_idx + (k_idx + 1) % 3
    lo = np.minimum(v0, v1)
    hi = np.maximum(v0, v1)
    c_lo = np.where(v0 < v1, c0, c1)
    c_hi = np.where(v0 < v1, c1, c0)
    order = np.lexsort((hi, lo))
    lo, hi, c_lo, c_hi, f_s = lo[order], hi[order], c_lo[order], c_hi[order], f_idx[order]
    same = (lo[1:] == lo[:-1]) & (hi[1:] == hi[:-1])
    # Group consecutive occurrences of the same undirected edge; only manifold edges
    # (exactly two occurrences) are candidates for smoothing.
    group = np.concatenate([[0], np.cumsum(~same)])
    sizes = np.bincount(group)
    i = np.nonzero(same)[0]
    i = i[sizes[group[i]] == 2]
    cos_t = np.cos(np.radians(crease_deg))
    smooth = np.einsum("ij,ij->i", fn[f_s[i]], fn[f_s[i + 1]]) >= cos_t
    i = i[smooth]
    rows = np.concatenate([c_lo[i], c_hi[i]])
    cols = np.concatenate([c_lo[i + 1], c_hi[i + 1]])
    n_c = 3 * n_f
    graph = coo_matrix((np.ones(rows.size, dtype=np.int8), (rows, cols)), shape=(n_c, n_c))
    _, labels = connected_components(graph, directed=False)
    # Corners of different original vertices can never be linked, so each label is one new vertex.
    uniq, first, new_ids = np.unique(labels, return_index=True, return_inverse=True)
    corner_vertex = faces.reshape(-1)
    new_vertices = vertices[corner_vertex[first]]
    new_faces = new_ids.reshape(n_f, 3)
    acc = np.zeros((uniq.size, 3))
    np.add.at(acc, new_ids, np.repeat(fn * area[:, None], 3, axis=0))
    nrm = acc / np.maximum(np.linalg.norm(acc, axis=1), 1e-30)[:, None]
    return new_vertices, new_faces, nrm


@dataclass(frozen=True)
class MeshOptions:
    linear_tol: float = 0.1  # mm, chordal deflection
    angular_tol: float = 0.5  # rad
    reduction: float = 0.0  # fraction of triangles removed by decimation (0 = off)
    crease_deg: float = 30.0


def prepare_part(
    name: str,
    rgba: tuple[float, float, float, float],
    shape: TopoDS_Shape,
    opt: MeshOptions,
    group: str = "",
) -> Part:
    """Tessellate, weld, optionally decimate, then split creases and compute normals."""
    v, f = tessellate(shape, opt.linear_tol, opt.angular_tol)
    v, f = weld(v, f)
    v, f = decimate(v, f, opt.reduction)
    v, f, n = crease_split(v, f, opt.crease_deg)
    return Part(name=name, rgba=rgba, vertices=v, faces=f, normals=n, group=group)


def without_normals(model: Model) -> Model:
    return replace(model, parts=[replace(p, normals=None) for p in model.parts])
