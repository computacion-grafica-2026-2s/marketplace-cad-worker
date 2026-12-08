"""Write the model as IDTF text and convert it to U3D (ECMA-363) with IDTFConverter (Apache-2.0)."""

from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np

from catalog_builder.mesh import Model, Part

IDENTITY_TM = """\t\t\tPARENT_TM {
\t\t\t\t1.000000 0.000000 0.000000 0.000000
\t\t\t\t0.000000 1.000000 0.000000 0.000000
\t\t\t\t0.000000 0.000000 1.000000 0.000000
\t\t\t\t0.000000 0.000000 0.000000 1.000000
\t\t\t}"""


def safe_name(name: str) -> str:
    """IDTF/U3D node names: keep ASCII letters, digits, '_' and '-' (names show in Acrobat's model tree)."""
    return re.sub(r"[^A-Za-z0-9_\-]", "_", name) or "node"


def _node(kind: str, name: str, parent: str, resource: str | None) -> str:
    res = f'\tRESOURCE_NAME "{resource}"\n' if resource else ""
    return (
        f'NODE "{kind}" {{\n\tNODE_NAME "{name}"\n\tPARENT_LIST {{\n\t\tPARENT_COUNT 1\n'
        f'\t\tPARENT 0 {{\n\t\t\tPARENT_NAME "{parent}"\n{IDENTITY_TM}\n\t\t}}\n\t}}\n{res}}}\n\n'
    )


def _rows(arr: np.ndarray, fmt: str) -> str:
    buf = io.StringIO()
    np.savetxt(buf, arr, fmt=fmt, delimiter=" ", newline="\n\t\t\t\t")
    return "\t\t\t\t" + buf.getvalue().rstrip("\t")


def _mesh_resource(i: int, res_name: str, part: Part) -> str:
    n_f = part.n_triangles
    n_v = int(part.vertices.shape[0])
    has_n = part.normals is not None
    out = [
        f'\tRESOURCE {i} {{\n\t\tRESOURCE_NAME "{res_name}"\n\t\tMODEL_TYPE "MESH"\n\t\tMESH {{\n',
        f"\t\t\tFACE_COUNT {n_f}\n\t\t\tMODEL_POSITION_COUNT {n_v}\n",
        f"\t\t\tMODEL_NORMAL_COUNT {n_v if has_n else 0}\n",
        "\t\t\tMODEL_DIFFUSE_COLOR_COUNT 0\n\t\t\tMODEL_SPECULAR_COLOR_COUNT 0\n",
        "\t\t\tMODEL_TEXTURE_COORD_COUNT 0\n\t\t\tMODEL_BONE_COUNT 0\n\t\t\tMODEL_SHADING_COUNT 1\n",
        "\t\t\tMODEL_SHADING_DESCRIPTION_LIST {\n\t\t\t\tSHADING_DESCRIPTION 0 {\n",
        "\t\t\t\t\tTEXTURE_LAYER_COUNT 0\n\t\t\t\t\tSHADER_ID 0\n\t\t\t\t}\n\t\t\t}\n",
        "\t\t\tMESH_FACE_POSITION_LIST {\n",
        _rows(part.faces, "%d"),
        "}\n",
    ]
    if has_n:
        out += ["\t\t\tMESH_FACE_NORMAL_LIST {\n", _rows(part.faces, "%d"), "}\n"]
    out += [
        "\t\t\tMESH_FACE_SHADING_LIST {\n",
        _rows(np.zeros((n_f, 1), dtype=np.int64), "%d"),
        "}\n",
        "\t\t\tMODEL_POSITION_LIST {\n",
        _rows(part.vertices, "%.4f"),
        "}\n",
    ]
    if part.normals is not None:
        out += ["\t\t\tMODEL_NORMAL_LIST {\n", _rows(part.normals, "%.4f"), "}\n"]
    out.append("\t\t}\n\t}\n")
    return "".join(out)


def write_idtf(model: Model, path: Path) -> None:
    root = safe_name(model.name)
    names = [safe_name(p.name) for p in model.parts]
    groups = sorted({safe_name(p.group) for p in model.parts if p.group})
    with path.open("w", encoding="ascii") as fh:
        fh.write('FILE_FORMAT "IDTF"\nFORMAT_VERSION 100\n\n')
        fh.write(_node("GROUP", root, "<NULL>", None))
        for g in groups:
            fh.write(_node("GROUP", g, root, None))
        for p, n in zip(model.parts, names, strict=True):
            fh.write(_node("MODEL", n, safe_name(p.group) if p.group else root, f"R_{n}"))
        fh.write(f'RESOURCE_LIST "MODEL" {{\n\tRESOURCE_COUNT {len(names)}\n')
        for i, (p, n) in enumerate(zip(model.parts, names, strict=True)):
            fh.write(_mesh_resource(i, f"R_{n}", p))
        fh.write("}\n\n")
        fh.write(f'RESOURCE_LIST "SHADER" {{\n\tRESOURCE_COUNT {len(names)}\n')
        for i, n in enumerate(names):
            fh.write(
                f'\tRESOURCE {i} {{\n\t\tRESOURCE_NAME "S_{n}"\n\t\tSHADER_MATERIAL_NAME "M_{n}"\n'
                "\t\tSHADER_ACTIVE_TEXTURE_COUNT 0\n\t}\n"
            )
        fh.write("}\n\n")
        fh.write(f'RESOURCE_LIST "MATERIAL" {{\n\tRESOURCE_COUNT {len(names)}\n')
        for i, (p, n) in enumerate(zip(model.parts, names, strict=True)):
            r, gr, b, a = p.rgba
            fh.write(
                f'\tRESOURCE {i} {{\n\t\tRESOURCE_NAME "M_{n}"\n'
                f"\t\tMATERIAL_AMBIENT {0.25 * r:.4f} {0.25 * gr:.4f} {0.25 * b:.4f}\n"
                f"\t\tMATERIAL_DIFFUSE {r:.4f} {gr:.4f} {b:.4f}\n"
                "\t\tMATERIAL_SPECULAR 0.1500 0.1500 0.1500\n"
                "\t\tMATERIAL_EMISSIVE 0.0000 0.0000 0.0000\n"
                "\t\tMATERIAL_REFLECTIVITY 0.100000\n"
                f"\t\tMATERIAL_OPACITY {a:.4f}\n\t}}\n"
            )
        fh.write("}\n\n")
        for n in names:
            fh.write(
                f'MODIFIER "SHADING" {{\n\tMODIFIER_NAME "{n}"\n\tPARAMETERS {{\n'
                "\t\tSHADER_LIST_COUNT 1\n\t\tSHADER_LIST_LIST {\n\t\t\tSHADER_LIST 0 {\n"
                f'\t\t\t\tSHADER_COUNT 1\n\t\t\t\tSHADER_NAME_LIST {{\n\t\t\t\t\tSHADER 0 NAME: "S_{n}"\n'
                "\t\t\t\t}\n\t\t\t}\n\t\t}\n\t}\n}\n\n"
            )


def converter_path() -> str:
    env = os.environ.get("CATALOG_IDTF_CONVERTER")
    if env:
        return env
    local = Path(__file__).resolve().parents[2] / "native" / "install" / "bin" / "IDTFConverter"
    if local.exists():
        return str(local)
    found = shutil.which("IDTFConverter")
    if not found:
        raise FileNotFoundError("IDTFConverter not found: run native/build.sh or set CATALOG_IDTF_CONVERTER")
    return found


def idtf_to_u3d(idtf: Path, u3d: Path, position_quality: int = 1000, exclude_normals: bool = False) -> None:
    cmd = [
        converter_path(),
        "-en",
        "1" if exclude_normals else "0",
        "-pq",
        str(position_quality),
        "-input",
        str(idtf),
        "-output",
        str(u3d),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    # IDTFConverter prints "Exit code = 0" on success and a hex IFX code otherwise.
    log = res.stdout + res.stderr
    if not u3d.exists() or "Exit code = 0" not in log:
        hint = ""
        if "Exit code = 80000000" in log and "Converting" not in log:
            # The U3D runtime hard-codes setlocale(LC_CTYPE, "en_US.UTF-8") before anything else.
            hint = " (is the en_US.UTF-8 locale installed? e.g. locale-gen en_US.UTF-8)"
        raise RuntimeError(f"IDTFConverter failed{hint}: {log[-500:]}")


def write_u3d(model: Model, u3d: Path, workdir: Path, position_quality: int = 1000) -> Path:
    idtf = workdir / (u3d.stem + ".idtf")
    write_idtf(model, idtf)
    idtf_to_u3d(idtf, u3d, position_quality, exclude_normals=all(p.normals is None for p in model.parts))
    return u3d
