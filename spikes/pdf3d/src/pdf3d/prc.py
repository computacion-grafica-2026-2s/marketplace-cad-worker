"""Write the model as PRC (ISO 14739-1) through native/mesh2prc (Asymptote's PRC writer, LGPL-3.0+)."""

from __future__ import annotations

import os
import shutil
import struct
import subprocess
from pathlib import Path

import numpy as np

from pdf3d.mesh import Model


def _str(s: str) -> bytes:
    b = s.encode("utf-8")
    return struct.pack("<I", len(b)) + b


def write_m2p(model: Model, path: Path, quantum: float = 0.0, crease_deg: float = 30.0) -> None:
    """Serialise the model for mesh2prc. quantum > 0 rounds coordinates (mm) so zlib packs them better."""
    groups: list[str] = []
    for p in model.parts:
        if p.group and p.group not in groups:
            groups.append(p.group)
    # Parts of the same group must be contiguous for mesh2prc.
    parts = sorted(model.parts, key=lambda p: -1 if not p.group else groups.index(p.group))
    with path.open("wb") as fh:
        fh.write(b"M2P1" + _str(model.name))
        fh.write(struct.pack("<I", len(groups)))
        for g in groups:
            fh.write(_str(g))
        fh.write(struct.pack("<I", len(parts)))
        for p in parts:
            v = p.vertices
            if quantum > 0:
                v = np.round(v / quantum) * quantum
            has_n = p.normals is not None
            fh.write(_str(p.name))
            fh.write(struct.pack("<i", groups.index(p.group) if p.group else -1))
            fh.write(struct.pack("<4f", *p.rgba))
            fh.write(struct.pack("<If", 1 if has_n else 0, crease_deg))
            fh.write(struct.pack("<II", v.shape[0], p.faces.shape[0]))
            fh.write(np.ascontiguousarray(v, dtype="<f8").tobytes())
            if p.normals is not None:
                n = np.round(p.normals, 3) if quantum > 0 else p.normals
                fh.write(np.ascontiguousarray(n, dtype="<f8").tobytes())
            fh.write(np.ascontiguousarray(p.faces, dtype="<u4").tobytes())


def mesh2prc_path() -> str:
    env = os.environ.get("PDF3D_MESH2PRC")
    if env:
        return env
    local = Path(__file__).resolve().parents[2] / "native" / "install" / "bin" / "mesh2prc"
    if local.exists():
        return str(local)
    found = shutil.which("mesh2prc")
    if not found:
        raise FileNotFoundError("mesh2prc not found: run native/build.sh or set PDF3D_MESH2PRC")
    return found


def write_prc(model: Model, prc: Path, workdir: Path, quantum: float = 0.0) -> Path:
    m2p = workdir / (prc.stem + ".m2p")
    write_m2p(model, m2p, quantum)
    res = subprocess.run([mesh2prc_path(), str(m2p), str(prc)], capture_output=True, text=True, check=False)
    if res.returncode != 0 or not prc.exists():
        raise RuntimeError(f"mesh2prc failed: {res.stderr[-500:]}")
    return prc
