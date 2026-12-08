"""`catalog-builder verify`: check a built output folder against its manifest, offline."""

from __future__ import annotations

import io
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image
from pygltflib import GLTF2

from catalog_builder.manifest import CURRENT_POINTER, ManifestError, sha256_file, validate_manifest
from catalog_builder.pipeline import GLB_TARGET_BYTES, MAX_PDF_BYTES
from catalog_builder.verify import verify

TRIANGLES_MODE = 4


@dataclass
class CheckResult:
    version: str = ""
    models: int = 0
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def glb_summary(path: Path) -> dict[str, Any]:
    """Read a GLB with pygltflib and describe its nodes, colours and triangle count."""
    gltf = GLTF2.load_binary(str(path))
    scene = gltf.scenes[gltf.scene or 0]
    parts: dict[str, dict[str, Any]] = {}
    depth = 0
    triangles = 0

    def walk(index: int, level: int) -> None:
        nonlocal depth, triangles
        depth = max(depth, level)
        node = gltf.nodes[index]
        for child in node.children or []:
            walk(child, level + 1)
        if node.mesh is not None:
            mesh = gltf.meshes[node.mesh]
            tris = 0
            color = None
            has_normals = True
            for prim in mesh.primitives:
                if prim.mode not in (None, TRIANGLES_MODE) or prim.indices is None:
                    continue
                tris += gltf.accessors[prim.indices].count // 3
                has_normals = has_normals and prim.attributes.NORMAL is not None
                if prim.material is not None:
                    pbr = gltf.materials[prim.material].pbrMetallicRoughness
                    color = [round(float(c), 4) for c in (pbr.baseColorFactor if pbr else None) or []]
            triangles += tris
            parts[str(node.name)] = {"triangles": tris, "color": color, "normals": has_normals}

    for root in scene.nodes:
        walk(root, 1)
    return {"parts": parts, "depth": depth, "triangles": triangles}


def verify_catalog(out: Path) -> CheckResult:
    res = CheckResult()
    pointer_path = out / CURRENT_POINTER
    if not pointer_path.is_file():
        res.problems.append(f"{CURRENT_POINTER} not found")
        return res
    pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
    manifest_path = out / pointer.get("manifest", "")
    if not manifest_path.is_file():
        res.problems.append(f"manifest not found: {pointer.get('manifest')}")
        return res
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    try:
        validate_manifest(manifest)
    except ManifestError as exc:
        res.problems.append(str(exc))
        return res
    res.version = manifest["version"]
    res.models = len(manifest["models"])
    if pointer.get("version") != manifest["version"]:
        res.problems.append("current.json and manifest.json disagree on the version")
    for model in manifest["models"]:
        name = f"{model['group']}/{model['key']}"
        before = len(res.problems)
        for kind in ("pdf", "glb", "poster"):
            ref = model[kind]
            path = out / ref["path"]
            if not path.is_file():
                res.problems.append(f"{name}: {kind} missing ({ref['path']})")
            elif path.stat().st_size != ref["size_bytes"]:
                res.problems.append(f"{name}: {kind} size differs from the manifest")
            elif sha256_file(path) != ref["sha256"]:
                res.problems.append(f"{name}: {kind} sha256 differs from the manifest")
        if len(res.problems) > before:
            continue
        parts = [p["name"] for p in model["parts"]]
        try:
            report = verify(
                out / model["pdf"]["path"],
                MAX_PDF_BYTES,
                expected_parts=parts,
                expected_triangles=model["triangles"],
            )
        except Exception as exc:  # unreadable PDF: report instead of aborting the whole check
            res.problems.append(f"{name}: unreadable PDF: {exc}")
            continue
        for check, ok in report["checks"].items():
            if not ok:
                res.problems.append(f"{name}: PDF check failed: {check}")
        try:
            glb = glb_summary(out / model["glb"]["path"])
        except Exception as exc:
            res.problems.append(f"{name}: unreadable GLB: {exc}")
            continue
        if sorted(glb["parts"]) != sorted(parts):
            res.problems.append(f"{name}: GLB node names differ from manifest parts")
        if glb["triangles"] != model["triangles"]:
            res.problems.append(
                f"{name}: GLB has {glb['triangles']} triangles, manifest {model['triangles']}"
            )
        if glb["depth"] > 2:
            res.problems.append(f"{name}: GLB hierarchy deeper than two levels")
        if not all(p["normals"] and p["color"] for p in glb["parts"].values()):
            res.problems.append(f"{name}: GLB part without normals or colour")
        if model["glb"]["size_bytes"] >= GLB_TARGET_BYTES:
            res.warnings.append(
                f"{name}: GLB is {model['glb']['size_bytes'] / 1048576:.2f} MB (target < 3 MB)"
            )
        try:
            with Image.open(io.BytesIO((out / model["poster"]["path"]).read_bytes())) as img:
                if img.format != "JPEG":
                    res.problems.append(f"{name}: poster is not a JPEG")
        except Exception as exc:
            res.problems.append(f"{name}: unreadable poster: {exc}")
    return res
