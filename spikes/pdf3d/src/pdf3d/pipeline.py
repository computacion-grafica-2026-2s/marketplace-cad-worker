"""End-to-end pipeline: source -> mesh -> U3D/PRC -> PDF, with timings."""

from __future__ import annotations

import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from pdf3d.mesh import MeshOptions, Model, without_normals
from pdf3d.pdf import DocText, Format, build_pdf
from pdf3d.prc import write_prc
from pdf3d.render import render_png
from pdf3d.sources import load_procedural, load_step
from pdf3d.u3d import write_u3d
from pdf3d.views import VIEWS


@dataclass(frozen=True)
class Job:
    source: str  # path to a STEP file, or "table:<capacity>" for the procedural hexagonal table
    out: Path
    fmt: Format = "u3d"
    mesh: MeshOptions = field(default_factory=MeshOptions)
    normals: bool = True  # store per-vertex normals (False lets the viewer compute them)
    u3d_position_quality: int = 1000
    prc_quantum: float = 0.0  # mm; 0 keeps full double precision
    keep_artwork: Path | None = None  # also copy the raw .u3d/.prc here


@dataclass
class Result:
    out: str
    fmt: str
    parts: int
    triangles: int
    vertices: int
    artwork_bytes: int
    pdf_bytes: int
    t_load_mesh: float
    t_artwork: float
    t_render: float
    t_pdf: float

    @property
    def t_total(self) -> float:
        return self.t_load_mesh + self.t_artwork + self.t_render + self.t_pdf

    def as_dict(self) -> dict[str, object]:
        d = asdict(self)
        d["t_total"] = round(self.t_total, 3)
        return d


def load(source: str, opt: MeshOptions) -> Model:
    if source.startswith("table:"):
        return load_procedural(opt, capacity=int(source.split(":", 1)[1]))
    return load_step(Path(source), opt)


def title_for(model: Model) -> DocText:
    return DocText(
        title=model.name.replace("_", " "), subtitle="Modelo 3D generado automáticamente (unidades: mm)"
    )


def run(job: Job) -> Result:
    t0 = time.perf_counter()
    model = load(job.source, job.mesh)
    t1 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="pdf3d-") as tmp:
        work = Path(tmp)
        art_model = model if job.normals else without_normals(model)
        if job.fmt == "u3d":
            art = write_u3d(art_model, work / "model.u3d", work, job.u3d_position_quality)
        else:
            art = write_prc(art_model, work / "model.prc", work, job.prc_quantum)
        t2 = time.perf_counter()
        png = render_png(model, VIEWS[0], work / "poster.png")
        t3 = time.perf_counter()
        job.out.parent.mkdir(parents=True, exist_ok=True)
        build_pdf(model, art, job.fmt, png, job.out, title_for(model))
        t4 = time.perf_counter()
        if job.keep_artwork is not None:
            job.keep_artwork.write_bytes(art.read_bytes())
        art_bytes = art.stat().st_size
    return Result(
        out=str(job.out),
        fmt=job.fmt,
        parts=len(model.parts),
        triangles=model.n_triangles,
        vertices=model.n_vertices,
        artwork_bytes=art_bytes,
        pdf_bytes=job.out.stat().st_size,
        t_load_mesh=round(t1 - t0, 3),
        t_artwork=round(t2 - t1, 3),
        t_render=round(t3 - t2, 3),
        t_pdf=round(t4 - t3, 3),
    )
