"""Tessellation checks at 0.1 mm and the complexity budget (< 100,000 triangles per combination)."""

from __future__ import annotations

from interior_models.meshing import tessellate, triangle_area
from interior_models.tree import leaves

MAX_TRIANGLES = 100_000
MIN_AREA_MM2 = 1e-8


def test_tessellation_has_no_degenerate_triangles_and_fits_budget(built) -> None:
    worst = (0, "")
    for k, b in built.items():
        total = 0
        for leaf in leaves(b.root):
            mesh = tessellate(leaf)  # BRepMesh_IncrementalMesh, 0.1 mm linear deflection
            assert mesh.faces_without_mesh == 0, f"{k}/{leaf.label}: face without triangulation"
            assert mesh.triangles, f"{k}/{leaf.label}: empty mesh"
            for tri in mesh.triangles:
                assert len(set(tri)) == 3, f"{k}/{leaf.label}: repeated vertex index"
                assert triangle_area(mesh, tri) > MIN_AREA_MM2, f"{k}/{leaf.label}: zero-area triangle"
            total += len(mesh.triangles)
        assert total < MAX_TRIANGLES, f"{k}: {total} triangles"
        worst = max(worst, (total, k))
    print(f"max triangles: {worst[0]} ({worst[1]})")


def test_build_time_report(built) -> None:
    key_, b = max(built.items(), key=lambda kv: kv[1].seconds)
    print(f"slowest build: {key_} {b.seconds:.2f} s")
    assert b.seconds < 60
