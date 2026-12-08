"""Command line: `pdf3d build`, `pdf3d verify`, `pdf3d bench`."""

from __future__ import annotations

import argparse
import json
import resource
import sys
from pathlib import Path

from pdf3d.mesh import MeshOptions
from pdf3d.pipeline import Job, run


def _peak_rss_mb() -> dict[str, float]:
    # ru_maxrss is in KiB on Linux. Children = IDTFConverter / mesh2prc.
    self_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    child_kb = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    return {"peak_rss_mb": round(self_kb / 1024, 1), "peak_rss_children_mb": round(child_kb / 1024, 1)}


def cmd_build(a: argparse.Namespace) -> int:
    job = Job(
        source=a.source,
        out=Path(a.out),
        fmt=a.format,
        mesh=MeshOptions(linear_tol=a.tol, angular_tol=a.ang, reduction=a.reduce, crease_deg=a.crease),
        normals=not a.no_normals,
        u3d_position_quality=a.pq,
        prc_quantum=a.quantum,
        keep_artwork=Path(a.keep_artwork) if a.keep_artwork else None,
    )
    res = run(job)
    out = res.as_dict() | _peak_rss_mb()
    print(json.dumps(out))
    return 0


def cmd_render(a: argparse.Namespace) -> int:
    from pdf3d.pipeline import load
    from pdf3d.render import render_png
    from pdf3d.views import VIEWS

    model = load(a.source, MeshOptions(linear_tol=a.tol, angular_tol=a.ang, reduction=a.reduce))
    view = next(v for v in VIEWS if v.name == a.view)
    render_png(model, view, Path(a.out), size=(a.width, a.height), zoom=a.zoom, edges=a.edges)
    print(json.dumps({"out": a.out, "triangles": model.n_triangles}))
    return 0


def cmd_verify(a: argparse.Namespace) -> int:
    from pdf3d.verify import verify

    report = verify(Path(a.pdf), max_bytes=int(a.max_mb * 1024 * 1024))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["ok"] else 1


def cmd_bench(a: argparse.Namespace) -> int:
    from pdf3d.bench import bench

    return bench(Path(a.plan), Path(a.outdir))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="pdf3d", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="STEP file or procedural table -> 3D PDF")
    b.add_argument("source", help="path to a .step file, or table:6 for the procedural hexagonal table")
    b.add_argument("-o", "--out", required=True)
    b.add_argument("-f", "--format", choices=["u3d", "prc"], default="prc")
    b.add_argument("--tol", type=float, default=0.1, help="linear tessellation deflection, mm")
    b.add_argument("--ang", type=float, default=0.5, help="angular tessellation deflection, rad")
    b.add_argument("--reduce", type=float, default=0.0, help="decimation: fraction of triangles to remove")
    b.add_argument("--crease", type=float, default=30.0, help="crease angle for normals, degrees")
    b.add_argument("--no-normals", action="store_true", help="omit normals; the viewer computes them")
    b.add_argument("--pq", type=int, default=1000, help="U3D position quality (IDTFConverter -pq)")
    b.add_argument("--quantum", type=float, default=0.0, help="PRC: round coordinates to this step, mm")
    b.add_argument("--keep-artwork", help="also write the raw .u3d/.prc to this path")
    b.set_defaults(func=cmd_build)

    r = sub.add_parser("render", help="render a PNG of the tessellated model (to judge lost detail)")
    r.add_argument("source")
    r.add_argument("-o", "--out", required=True)
    r.add_argument("--tol", type=float, default=0.1)
    r.add_argument("--ang", type=float, default=0.5)
    r.add_argument("--reduce", type=float, default=0.0)
    r.add_argument("--view", default="Isometrica", choices=["Isometrica", "Frontal", "Superior", "Lateral"])
    r.add_argument("--zoom", type=float, default=1.0)
    r.add_argument("--edges", action="store_true")
    r.add_argument("--width", type=int, default=1200)
    r.add_argument("--height", type=int, default=900)
    r.set_defaults(func=cmd_render)

    v = sub.add_parser("verify", help="check the 3D structure of a PDF without Acrobat")
    v.add_argument("pdf")
    v.add_argument("--max-mb", type=float, default=3.5)
    v.set_defaults(func=cmd_verify)

    be = sub.add_parser("bench", help="run a JSON plan of builds, each in its own process")
    be.add_argument("plan")
    be.add_argument("outdir")
    be.set_defaults(func=cmd_bench)

    args = p.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
