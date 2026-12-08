from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import trimesh
from pygltflib import GLTF2

from catalog_builder.check import glb_summary
from catalog_builder.glb import write_glb
from catalog_builder.mesh import crease_split, weld

from .conftest import CUBE_FACES, CUBE_VERTS, cube_part, two_part_model


def test_weld_merges_duplicate_vertices() -> None:
    v2 = np.concatenate([CUBE_VERTS, CUBE_VERTS + 1e-6])  # duplicated within the welding quantum
    f2 = np.concatenate([CUBE_FACES, CUBE_FACES + 8])
    wv, wf = weld(v2, f2)
    assert wv.shape[0] == 8
    assert wf.shape[0] == 24


def test_crease_split_keeps_cube_edges_sharp() -> None:
    nv, nf, nn = crease_split(CUBE_VERTS, CUBE_FACES, crease_deg=30.0)
    assert nv.shape[0] == 24  # three normals per corner
    assert nf.shape == CUBE_FACES.shape
    assert np.allclose(np.linalg.norm(nn, axis=1), 1.0)
    smooth_v, _, _ = crease_split(CUBE_VERTS, CUBE_FACES, crease_deg=120.0)
    assert smooth_v.shape[0] == 8


def test_glb_nodes_colors_triangles_and_hierarchy(tmp_path: Path) -> None:
    model = two_part_model()
    path = tmp_path / "m.glb"
    size = write_glb(model, path)
    assert size == path.stat().st_size < 10_000

    gltf = GLTF2.load_binary(str(path))
    assert gltf.asset.extras["units"] == "m"
    assert gltf.asset.extras["source_units"] == "mm"
    names = {n.name for n in gltf.nodes}
    assert names == {"Base", "Tapa", "Perilla", "Conjunto"}
    scene_nodes = [gltf.nodes[i].name for i in gltf.scenes[0].nodes]
    assert sorted(scene_nodes) == ["Base", "Conjunto"]  # two levels at most: group > part
    conjunto = next(n for n in gltf.nodes if n.name == "Conjunto")
    assert sorted(gltf.nodes[i].name for i in conjunto.children) == ["Perilla", "Tapa"]

    summary = glb_summary(path)
    assert summary["depth"] == 2
    assert summary["triangles"] == model.n_triangles == 36
    assert summary["parts"]["Tapa"]["color"] == pytest.approx([0.9, 0.1, 0.1, 1.0], abs=1e-4)
    assert all(p["normals"] for p in summary["parts"].values())
    # every part has its own PBR material named after it
    assert sorted(m.name for m in gltf.materials) == ["Base", "Perilla", "Tapa"]
    assert all(m.pbrMetallicRoughness.metallicFactor == 0.0 for m in gltf.materials)


def test_glb_is_y_up_and_readable_by_trimesh(tmp_path: Path) -> None:
    """An independent reader (trimesh) sees the same node names, colours and an upright model."""
    model = two_part_model()
    path = tmp_path / "m.glb"
    write_glb(model, path)
    scene = trimesh.load(str(path))
    assert sorted(scene.geometry) == ["Base", "Perilla", "Tapa"]
    colours = {n: g.visual.material.baseColorFactor.tolist() for n, g in scene.geometry.items()}
    assert colours["Base"] == [51, 102, 153, 255]
    assert sum(len(g.faces) for g in scene.geometry.values()) == 36
    # the CAD cube spans [0, 10] mm in x, y and z; in glTF it is metres and Y is up:
    # x -> x, z -> y, -y -> z, all times 0.001
    base = scene.geometry["Base"]
    assert base.bounds[:, 0].tolist() == pytest.approx([0.0, 0.010])
    assert base.bounds[:, 1].tolist() == pytest.approx([0.0, 0.010])
    assert base.bounds[:, 2].tolist() == pytest.approx([-0.010, 0.0])
    assert np.allclose(np.linalg.norm(base.vertex_normals, axis=1), 1.0, atol=1e-3)


def test_glb_uses_16_bit_indices_for_small_meshes(tmp_path: Path) -> None:
    path = tmp_path / "one.glb"
    from catalog_builder.mesh import Model

    write_glb(Model(name="Uno", parts=[cube_part("Solo", (1, 1, 1, 0.5))]), path)
    gltf = GLTF2.load_binary(str(path))
    assert gltf.accessors[2].componentType == 5123  # UNSIGNED_SHORT
    assert gltf.materials[0].alphaMode == "BLEND"


def test_glb_is_in_metres_with_matching_accessor_bounds(tmp_path: Path) -> None:
    """Whole-model bounding box in metres, and POSITION min/max equal to the real data."""
    model = two_part_model()  # cubes of 10 mm shifted 0, 20 and 40 mm along x, y and z
    path = tmp_path / "m.glb"
    write_glb(model, path)
    scene = trimesh.load(str(path))
    low, high = scene.bounds
    # CAD box: x in [0, 50], y in [0, 50], z in [0, 50] mm; glTF: (x, z, -y) * 0.001
    assert low.tolist() == pytest.approx([0.0, 0.0, -0.050])
    assert high.tolist() == pytest.approx([0.050, 0.050, 0.0])
    gltf = GLTF2.load_binary(str(path))
    for mesh in gltf.meshes:
        accessor = gltf.accessors[mesh.primitives[0].attributes.POSITION]
        geometry = scene.geometry[mesh.name]
        assert accessor.min == pytest.approx(geometry.bounds[0].tolist(), abs=1e-7)
        assert accessor.max == pytest.approx(geometry.bounds[1].tolist(), abs=1e-7)
    # normals stay unit vectors (they are not scaled)
    assert all(
        np.allclose(np.linalg.norm(g.vertex_normals, axis=1), 1.0, atol=1e-3) for g in scene.geometry.values()
    )
    summary = glb_summary(path)
    assert summary["units"] == "m"
    assert summary["bbox"][1] == pytest.approx([0.050, 0.050, 0.0])
