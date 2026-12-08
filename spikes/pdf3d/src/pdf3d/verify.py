"""Structural verification of a 3D PDF without Acrobat.

The PDF is read with pypdf (a different library from the writer, pikepdf). The embedded U3D stream is
parsed with a small ECMA-363 block reader below; the PRC stream is checked for its signature and, when
native/install/bin/describePRC is present, dumped with Asymptote's independent PRC reader.
"""

from __future__ import annotations

import re
import struct
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from pypdf import PdfReader
from pypdf.generic import IndirectObject

U3D_GROUP, U3D_MODEL, U3D_CHAIN = 0xFFFFFF21, 0xFFFFFF22, 0xFFFFFF14
U3D_MESH_DECL, U3D_MATERIAL, U3D_HEADER = 0xFFFFFF31, 0xFFFFFF54, 0x00443355


def _r(obj: Any) -> Any:
    return obj.get_object() if isinstance(obj, IndirectObject) else obj


def _u3d_string(buf: bytes, pos: int) -> tuple[str, int]:
    (n,) = struct.unpack_from("<H", buf, pos)
    return buf[pos + 2 : pos + 2 + n].decode("latin-1"), pos + 2 + n


def parse_u3d(data: bytes) -> dict[str, Any]:
    """Walk the U3D block list (including blocks nested in modifier chains)."""
    out: dict[str, Any] = {"groups": [], "models": [], "materials": {}, "meshes": {}, "blocks": 0}

    def walk(buf: bytes, pos: int, end: int, limit: int | None = None) -> int:
        count = 0
        while pos + 12 <= end and (limit is None or count < limit):
            btype, dsize, msize = struct.unpack_from("<III", buf, pos)
            data_start = pos + 12
            data = buf[data_start : data_start + dsize]
            out["blocks"] += 1
            count += 1
            if btype == U3D_CHAIN:
                _, p = _u3d_string(data, 0)
                _ctype, attrs = struct.unpack_from("<II", data, p)
                p += 8 + (16 if attrs & 1 else 0) + (24 if attrs & 2 else 0)
                p += (-p) % 4
                (n_mod,) = struct.unpack_from("<I", data, p)
                walk(buf, data_start + p + 4, data_start + dsize, n_mod)
            elif btype in (U3D_GROUP, U3D_MODEL):
                name, p = _u3d_string(data, 0)
                (n_par,) = struct.unpack_from("<I", data, p)
                p += 4
                parents = []
                for _ in range(n_par):
                    pname, p = _u3d_string(data, p)
                    parents.append(pname)
                    p += 64  # 4x4 float matrix
                key = "groups" if btype == U3D_GROUP else "models"
                out[key].append({"name": name, "parents": parents})
            elif btype == U3D_MATERIAL:
                name, p = _u3d_string(data, 0)
                vals = struct.unpack_from("<I14f", data, p)
                out["materials"][name] = {"diffuse": [round(x, 3) for x in vals[4:7]], "opacity": vals[14]}
            elif btype == U3D_MESH_DECL:
                name, p = _u3d_string(data, 0)
                # chain index, then max mesh description: attributes, faces, positions, normals, ...
                _chain, _attrs, faces, positions, normals = struct.unpack_from("<5I", data, p)
                out["meshes"][name] = {"faces": faces, "positions": positions, "normals": normals}
            pos = data_start + dsize + (-dsize) % 4
            pos += msize + (-msize) % 4
        return pos

    walk(data, 0, len(data))
    return out


def _describe_prc(data: bytes) -> dict[str, Any] | None:
    tool = Path(__file__).resolve().parents[2] / "native" / "install" / "bin" / "describePRC"
    if not tool.exists():
        return None
    with tempfile.NamedTemporaryFile(suffix=".prc") as fh:
        fh.write(data)
        fh.flush()
        res = subprocess.run([str(tool), fh.name], capture_output=True, text=True, check=False)
    if res.returncode != 0:
        return {"error": res.stderr[-300:]}
    text = res.stdout
    colours = re.findall(r"R: ([\d.e-]+) G: ([\d.e-]+) B: ([\d.e-]+)", text)
    names = [n for n in re.findall(r'^\s*Name "([^"]+)"', text, flags=re.M) if n != "PRC file"]
    return {
        "names": names,
        "colours": [[round(float(c), 3) for c in rgb] for rgb in colours],
        "tessellations": text.count("size_of_sizes_triangulated"),
    }


def verify(pdf_path: Path, max_bytes: int = int(3.5 * 1024 * 1024)) -> dict[str, Any]:
    checks: dict[str, bool] = {}
    info: dict[str, Any] = {"file": str(pdf_path), "bytes": pdf_path.stat().st_size}
    reader = PdfReader(str(pdf_path))
    info["pdf_header"] = reader.pdf_header
    info["pages"] = len(reader.pages)
    checks["size_under_limit"] = info["bytes"] < max_bytes

    page1 = reader.pages[0]
    annots = [_r(a) for a in (_r(page1.get("/Annots")) or [])]
    a3d = [a for a in annots if a.get("/Subtype") == "/3D"]
    checks["page1_has_3d_annotation"] = len(a3d) == 1
    if not a3d:
        return {"ok": False, "checks": checks, **info}
    annot = a3d[0]
    stream = _r(annot["/3DD"])
    subtype = str(stream.get("/Subtype"))
    info["artwork_subtype"] = subtype
    checks["artwork_type_3d"] = stream.get("/Type") == "/3D"
    checks["artwork_subtype_u3d_or_prc"] = subtype in ("/U3D", "/PRC")
    data = stream.get_data()
    info["artwork_bytes_decoded"] = len(data)
    info["artwork_filter"] = str(stream.get("/Filter"))

    view = _r(annot.get("/3DV"))
    va = [_r(v) for v in (_r(stream.get("/VA")) or [])]
    info["views"] = [str(v.get("/XN")) for v in va]
    checks["initial_view_present"] = (
        view is not None and view.get("/Type") == "/3DView" and len(_r(view["/C2W"])) == 12
    )
    checks["named_views_present"] = len(va) >= 1
    act = _r(annot.get("/3DA")) or {}
    info["activation"] = {k: str(v) for k, v in act.items()}
    checks["activates_on_page_open"] = act.get("/A") == "/PO"
    ap = _r(annot.get("/AP"))
    poster = _r(ap.get("/N")) if ap else None
    xobjs = _r(_r(poster.get("/Resources")).get("/XObject")) if poster is not None else {}
    checks["poster_appearance_with_image"] = any(_r(x).get("/Subtype") == "/Image" for x in xobjs.values())

    if info["pages"] >= 2:
        res2 = _r(reader.pages[1].get("/Resources")) or {}
        x2 = _r(res2.get("/XObject")) or {}
        checks["fallback_page_with_image"] = any(_r(x).get("/Subtype") == "/Image" for x in x2.values())
    else:
        checks["fallback_page_with_image"] = False

    if subtype == "/U3D":
        checks["u3d_signature"] = data[:4] == b"U3D\x00"
        u3d = parse_u3d(data)
        info["u3d"] = {
            "groups": [g["name"] for g in u3d["groups"]],
            "models": [f"{m['name']} <- {','.join(m['parents'])}" for m in u3d["models"]],
            "materials": u3d["materials"],
            "faces_total": sum(m["faces"] for m in u3d["meshes"].values()),
            "blocks": u3d["blocks"],
        }
        checks["u3d_has_named_parts"] = len(u3d["models"]) >= 1
        checks["u3d_has_materials"] = len(u3d["materials"]) >= 1
    else:
        checks["prc_signature"] = data[:3] == b"PRC"
        desc = _describe_prc(data)
        if desc is not None:
            info["prc"] = desc
            checks["prc_has_named_parts"] = len(desc.get("names", [])) >= 1
            checks["prc_has_colours"] = len(desc.get("colours", [])) >= 1
    return {"ok": all(checks.values()), "checks": checks, **info}
