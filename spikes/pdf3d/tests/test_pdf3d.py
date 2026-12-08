from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from pdf3d.mesh import MeshOptions, crease_split, weld
from pdf3d.pipeline import Job, run
from pdf3d.verify import verify

NATIVE = Path(__file__).resolve().parents[1] / "native" / "install" / "bin"


def _cube() -> tuple[np.ndarray, np.ndarray]:
    v = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], dtype=float)
    f = np.array(
        [
            [0, 1, 3],
            [0, 3, 2],
            [4, 6, 7],
            [4, 7, 5],
            [0, 4, 5],
            [0, 5, 1],
            [2, 3, 7],
            [2, 7, 6],
            [0, 2, 6],
            [0, 6, 4],
            [1, 5, 7],
            [1, 7, 3],
        ]
    )
    return v, f


def test_weld_merges_duplicate_vertices() -> None:
    v, f = _cube()
    v2 = np.concatenate([v, v + 1e-6])  # every vertex duplicated within the welding quantum
    f2 = np.concatenate([f, f + 8])
    wv, wf = weld(v2, f2)
    assert wv.shape[0] == 8
    assert wf.shape[0] == 24


def test_crease_split_keeps_cube_edges_sharp() -> None:
    v, f = _cube()
    nv, nf, nn = crease_split(v, f, crease_deg=30.0)
    assert nv.shape[0] == 24  # 3 normals per corner
    assert nf.shape == f.shape
    assert np.allclose(np.linalg.norm(nn, axis=1), 1.0)
    smooth_v, _, _ = crease_split(v, f, crease_deg=120.0)
    assert smooth_v.shape[0] == 8


@pytest.mark.parametrize("fmt", ["u3d", "prc"])
def test_procedural_table_to_3d_pdf(tmp_path: Path, fmt: str) -> None:
    needed = "IDTFConverter" if fmt == "u3d" else "mesh2prc"
    if not (NATIVE / needed).exists():
        pytest.skip("native converters not built (run native/build.sh)")
    out = tmp_path / f"mesa.{fmt}.pdf"
    res = run(Job(source="table:6", out=out, fmt=fmt, mesh=MeshOptions(linear_tol=1.0), normals=fmt == "u3d"))  # type: ignore[arg-type]
    assert res.parts == 44
    report = verify(out)
    assert report["ok"], report["checks"]
    if fmt == "u3d":
        assert "Taburete_1" in report["u3d"]["groups"]
        assert report["u3d"]["faces_total"] == res.triangles
