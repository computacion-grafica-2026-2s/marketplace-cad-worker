"""Write the per-part meshes as a binary glTF (GLB) for the web viewer.

Library choice: pygltflib (MIT, pure Python). The glTF JSON is a thin layer over arrays we already have,
and writing it directly gives exact control over node names, one PBR material per part, normals and
the hierarchy, with a deterministic output. trimesh would re-process meshes and fold nodes into a scene
graph of its own; build123d `export_gltf` goes back to the B-rep and would tessellate a second time, so
the GLB could differ from the PDF. Here both artefacts come from the very same triangles.

Conventions:
- One node per part, named exactly like the part (also the U3D node name). Parts that belong to a
  sub-assembly are children of a group node. The scene holds at most two levels: group > part.
- Units are metres, as glTF 2.0 requires: POSITION and its accessor min/max are the CAD millimetre value times
  0.001 (`MM_TO_M`). Normals are unit vectors and are not scaled. `asset.extras` records `units = "m"` and
  `source_units = "mm"`.
- CAD models are Z-up and glTF is Y-up: a CAD point (x, y, z) becomes (x, z, -y) * 0.001 (normals: (nx, nz, -ny)), a
  proper rotation, so winding is preserved and the model stands upright.
- Material: PBR metallic-roughness with the part colour as `baseColorFactor` (metallic 0, roughness 0.7).
- No Draco or meshopt compression: any viewer loads the file without extra decoders.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from pygltflib import (
    ARRAY_BUFFER,
    ELEMENT_ARRAY_BUFFER,
    FLOAT,
    GLTF2,
    UNSIGNED_INT,
    UNSIGNED_SHORT,
    VEC3,
    Accessor,
    Asset,
    Attributes,
    Buffer,
    BufferView,
    Material,
    Mesh,
    Node,
    PbrMetallicRoughness,
    Primitive,
    Scene,
)
from pygltflib import SCALAR as SCALAR_TYPE

from catalog_builder.mesh import Model, Part

GENERATOR = "catalog-builder"
MM_TO_M = 0.001  # CAD millimetres -> glTF metres


def _to_y_up(arr: np.ndarray) -> np.ndarray:
    out = np.empty_like(arr)
    out[:, 0] = arr[:, 0]
    out[:, 1] = arr[:, 2]
    out[:, 2] = -arr[:, 1]
    return out


class _Blob:
    """Accumulates buffer views with 4-byte alignment."""

    def __init__(self) -> None:
        self.data = bytearray()
        self.views: list[BufferView] = []

    def add(self, raw: bytes, target: int) -> int:
        while len(self.data) % 4:
            self.data.append(0)
        self.views.append(BufferView(buffer=0, byteOffset=len(self.data), byteLength=len(raw), target=target))
        self.data += raw
        return len(self.views) - 1


def _part_mesh(part: Part, blob: _Blob, accessors: list[Accessor], material: int) -> Mesh:
    verts = (_to_y_up(part.vertices) * MM_TO_M).astype(np.float32)
    attrs = Attributes()
    accessors.append(
        Accessor(
            bufferView=blob.add(verts.tobytes(), ARRAY_BUFFER),
            componentType=FLOAT,
            count=int(verts.shape[0]),
            type=VEC3,
            min=[float(x) for x in verts.min(axis=0)],
            max=[float(x) for x in verts.max(axis=0)],
        )
    )
    attrs.POSITION = len(accessors) - 1
    if part.normals is not None:
        normals = _to_y_up(part.normals).astype(np.float32)
        accessors.append(
            Accessor(
                bufferView=blob.add(normals.tobytes(), ARRAY_BUFFER),
                componentType=FLOAT,
                count=int(normals.shape[0]),
                type=VEC3,
            )
        )
        attrs.NORMAL = len(accessors) - 1
    small = verts.shape[0] <= 65535
    idx = part.faces.astype(np.uint16 if small else np.uint32).reshape(-1)
    accessors.append(
        Accessor(
            bufferView=blob.add(idx.tobytes(), ELEMENT_ARRAY_BUFFER),
            componentType=UNSIGNED_SHORT if small else UNSIGNED_INT,
            count=int(idx.shape[0]),
            type=SCALAR_TYPE,
            min=[int(idx.min())],
            max=[int(idx.max())],
        )
    )
    return Mesh(
        name=part.name,
        primitives=[Primitive(attributes=attrs, indices=len(accessors) - 1, material=material, mode=4)],
    )


def _build_gltf(model: Model) -> GLTF2:
    """Assemble the GLTF2 document (nodes, meshes, materials, accessors, binary blob) from the model."""
    blob = _Blob()
    accessors: list[Accessor] = []
    meshes: list[Mesh] = []
    materials: list[Material] = []
    nodes: list[Node] = []
    group_children: dict[str, list[int]] = {}
    top_level: list[tuple[str, int]] = []
    for part in model.parts:
        r, g, b, a = part.rgba
        materials.append(
            Material(
                name=part.name,
                pbrMetallicRoughness=PbrMetallicRoughness(
                    baseColorFactor=[r, g, b, a], metallicFactor=0.0, roughnessFactor=0.7
                ),
                alphaMode="BLEND" if a < 1.0 else "OPAQUE",
                doubleSided=False,
            )
        )
        meshes.append(_part_mesh(part, blob, accessors, len(materials) - 1))
        nodes.append(Node(name=part.name, mesh=len(meshes) - 1))
        if part.group:
            group_children.setdefault(part.group, []).append(len(nodes) - 1)
        else:
            top_level.append((part.name, len(nodes) - 1))
    # Group nodes come after the part nodes; the scene lists top-level nodes in model order.
    for group, children in group_children.items():
        nodes.append(Node(name=group, children=children))
        top_level.append((group, len(nodes) - 1))
    scene_roots = [index for _, index in top_level]
    gltf = GLTF2(
        asset=Asset(
            version="2.0",
            generator=GENERATOR,
            extras={
                "units": "m",
                "source_units": "mm",
                "model": model.name,
                "up_axis": "Y (CAD Z-up rotated)",
            },
        ),
        scene=0,
        scenes=[Scene(name=model.name, nodes=scene_roots)],
        nodes=nodes,
        meshes=meshes,
        materials=materials,
        accessors=accessors,
        bufferViews=blob.views,
        buffers=[Buffer(byteLength=len(blob.data))],
    )
    gltf.set_binary_blob(bytes(blob.data))
    return gltf


def write_glb(model: Model, path: Path) -> int:
    """Write the model to `path` and return the number of bytes written."""
    _build_gltf(model).save_binary(str(path))
    return path.stat().st_size


def write_glb_bytes(model: Model) -> bytes:
    """Serialise the model as a GLB in memory. Same bytes `write_glb` would write to disk."""
    return b"".join(_build_gltf(model).save_to_bytes())
