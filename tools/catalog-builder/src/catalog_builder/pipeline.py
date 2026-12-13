"""Batch pipeline: group combinations -> meshes -> U3D/PDF + GLB + poster -> manifest, in one process."""

from __future__ import annotations

import json
import multiprocessing
import os
import resource
import subprocess
import tempfile
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from catalog_builder.drawing import (
    DetailView,
    Drawing,
    PlacedView,
    SheetInfo,
    choose_scale,
    detail_axes,
    detail_scale,
    envelope,
    part_rows,
    sheet_info,
)
from catalog_builder.glb import write_glb
from catalog_builder.groups import create_group
from catalog_builder.groups.base import BuildError, Combination, ModelGroup
from catalog_builder.manifest import (
    CURRENT_POINTER,
    ModelEntry,
    build_manifest,
    current_pointer,
    file_ref,
    make_version,
    model_paths,
    parse_version,
)
from catalog_builder.mesh import MeshOptions, Model
from catalog_builder.model import model_from_built
from catalog_builder.pdf import DocText, build_pdf, png_to_jpeg
from catalog_builder.render import render_ortho_png, render_png
from catalog_builder.u3d import write_u3d
from catalog_builder.verify import verify
from catalog_builder.views import ORTHO_FRONT, ORTHO_LEFT, ORTHO_TOP, VIEWS, camera_frame

DEFAULT_TOLERANCE = 0.1  # mm, chordal deflection of the tessellation
MAX_PDF_BYTES = 3_500_000  # contract: each PDF < 3.5 MB = 3,500,000 bytes (it is attached to an email)
GLB_TARGET_BYTES = 3_000_000  # contract: GLB target < 3 MB (reported, not enforced)


@dataclass(frozen=True)
class Stats:
    group: str
    key: str
    seconds: float
    triangles: int
    pdf_bytes: int
    glb_bytes: int
    poster_bytes: int


@dataclass
class BuildReport:
    version: str
    out: Path
    entries: list[ModelEntry] = field(default_factory=list)
    stats: list[Stats] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    seconds: float = 0.0
    peak_rss_mb: float = 0.0  # peak RSS of this process


def validate_combinations(group: ModelGroup) -> Sequence[Combination]:
    """Return the group's combinations, refusing duplicate keys or duplicate parameter sets."""
    combos = list(group.combinations())
    if not combos:
        raise BuildError(f"group {group.group!r} has no combinations")
    keys: set[str] = set()
    params: set[str] = set()
    for c in combos:
        signature = json.dumps(dict(c.params), sort_keys=True)
        if c.key in keys:
            raise BuildError(f"{group.group}: duplicate combination key {c.key!r}")
        if signature in params:
            raise BuildError(f"{group.group}: duplicate combination parameters {signature}")
        keys.add(c.key)
        params.add(signature)
    return combos


def resolve_git_sha(explicit: str | None = None) -> str:
    """Commit sha for the version: explicit value, CATALOG_GIT_SHA, or `git rev-parse` in the repo."""
    for candidate in (explicit, os.environ.get("CATALOG_GIT_SHA")):
        if candidate:
            return candidate.strip()[:7].lower()
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--short=7", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            cwd=Path(__file__).resolve().parent,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise BuildError("cannot determine the git sha: set CATALOG_GIT_SHA or pass --version") from exc
    return res.stdout.strip()


def resolve_version(explicit: str | None) -> str:
    if explicit:
        parse_version(explicit)  # validates the format
        return explicit
    return make_version(datetime.now(UTC), resolve_git_sha())


def build_one(
    group_name: str,
    key: str,
    sources_dir: str | None,
    out: str,
    version: str,
    tolerance: float,
) -> tuple[ModelEntry, Stats]:
    """Build every artefact of one combination. Top-level and picklable so workers can run it."""
    t0 = time.perf_counter()
    group = create_group(group_name, Path(sources_dir) if sources_dir else None)
    combo = next((c for c in validate_combinations(group) if c.key == key), None)
    if combo is None:
        raise BuildError(f"{group_name}: unknown combination {key!r}")
    built = group.build(combo)
    model = model_from_built(built, combo.key, MeshOptions(linear_tol=tolerance))
    paths = model_paths(version, group.group, combo.key)
    root = Path(out)
    for rel in paths.values():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
    pdf_path, glb_path, poster_path = (root / paths[k] for k in ("pdf", "glb", "poster"))
    moment, _sha = parse_version(version)
    info = sheet_info(group, combo.params, combo.key, version=version, date=moment.strftime("%Y-%m-%d"))
    _write_artifacts(model, pdf_path, glb_path, poster_path, info, built.part_labels)
    names = [p.name for p in model.parts]
    report = verify(
        pdf_path,
        MAX_PDF_BYTES,
        expected_parts=names,
        expected_triangles=model.n_triangles,
        expect_drawing=True,
    )
    if not report["ok"]:
        failed = [k for k, ok in report["checks"].items() if not ok]
        raise BuildError(f"{group_name}/{key}: the generated PDF failed verification: {failed}")
    entry = ModelEntry(
        group=group.group,
        template_id=group.template_id,
        parameters=dict(combo.params),
        key=combo.key,
        pdf=file_ref(root, paths["pdf"]),
        glb=file_ref(root, paths["glb"]),
        poster=file_ref(root, paths["poster"]),
        parts=[(n, built.part_labels[n]) for n in names],
        triangles=model.n_triangles,
    )
    stats = Stats(
        group=group.group,
        key=combo.key,
        seconds=round(time.perf_counter() - t0, 2),
        triangles=model.n_triangles,
        pdf_bytes=entry.pdf.size_bytes,
        glb_bytes=entry.glb.size_bytes,
        poster_bytes=entry.poster.size_bytes,
    )
    return entry, stats


# Raster density of the orthographic views: pixels per point at the chosen print scale.
DRAWING_PX_PER_PT = 4.0


def technical_drawing(
    model: Model, info: SheetInfo, part_labels: dict[str, str] | Any, poster_png: Path, work: Path
) -> Drawing:
    """Render the three orthographic views at the print scale and collect the sheet data."""
    scale_n = choose_scale(model)
    mm_per_px = 1.0 / ((72.0 / 25.4) / scale_n * DRAWING_PX_PER_PT)
    views: dict[str, PlacedView] = {}
    for slot, view in (("front", ORTHO_FRONT), ("top", ORTHO_TOP), ("left", ORTHO_LEFT)):
        image = render_ortho_png(model, view, work / f"{slot}.png", mm_per_px, margin_mm=4 * mm_per_px)
        left, up, _v = camera_frame(view.c2c)
        model_u, model_v = envelope(model, -left, up)
        views[slot] = PlacedView(
            view.name, image.path, image.mm_per_px, image.u_range, image.v_range, model_u, model_v
        )
    labels = dict(part_labels)
    details: list[DetailView] = []
    by_name = {p.name: p for p in model.parts}
    slots = {"front": ORTHO_FRONT, "top": ORTHO_TOP, "left": ORTHO_LEFT}
    for index, row in enumerate(part_rows(model, labels), start=1):
        slot, axes = detail_axes(row.size_mm)
        view = slots[slot]
        single = Model(name=row.codes[0], parts=[by_name[row.codes[0]]])
        left, up, _v = camera_frame(view.c2c)
        model_u, model_v = envelope(single, -left, up)
        n = detail_scale(model_u[1] - model_u[0], model_v[1] - model_v[0])
        px = 1.0 / ((72.0 / 25.4) / n * DRAWING_PX_PER_PT)
        image = render_ortho_png(single, view, work / f"detail-{index}.png", px, margin_mm=4 * px)
        placed = PlacedView(
            view.name, image.path, image.mm_per_px, image.u_range, image.v_range, model_u, model_v
        )
        details.append(DetailView(index=index, row=row, view=placed, axes=axes, scale_n=n))
    return Drawing(
        info=info, views=views, iso_png=poster_png, scale_n=scale_n, part_labels=labels, details=details
    )


def _write_artifacts(
    model: Model,
    pdf_path: Path,
    glb_path: Path,
    poster_path: Path,
    info: SheetInfo | None = None,
    part_labels: dict[str, str] | Any = None,
) -> None:
    with tempfile.TemporaryDirectory(prefix="catalog-builder-") as tmp:
        work = Path(tmp)
        u3d = write_u3d(model, work / "model.u3d", work)
        png = render_png(model, VIEWS[0], work / "poster.png")
        png_to_jpeg(png, poster_path)
        name = info.product_name if info is not None else model.name.replace("_", " ")
        title = DocText(
            title=f"Modelo 3D: {name}", subtitle="Modelo 3D generado automáticamente (unidades: mm)"
        )
        drawing = None
        if info is not None:
            drawing = technical_drawing(model, info, part_labels or {}, png, work)
        build_pdf(model, u3d, poster_path, pdf_path, title, drawing)
    write_glb(model, glb_path)


def _peak_rss_mb() -> float:
    """Peak RSS of this process (ru_maxrss, KiB on Linux). The converter runs as a short-lived child
    and is not added; scripts/measure_peak.py measures the whole process tree."""
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)


def build_catalog(
    group_names: Sequence[str],
    out: Path,
    sources: dict[str, Path | None],
    version: str,
    tolerance: float = DEFAULT_TOLERANCE,
    jobs: int = 1,
    log: Callable[[str], None] = print,
) -> BuildReport:
    """Build all combinations of the groups. Writes the manifest and `current.json` only if nothing failed."""
    started = time.perf_counter()
    report = BuildReport(version=version, out=out)
    # A pointer left by an earlier build must never survive a build that fails (`upload` would publish it).
    (out / CURRENT_POINTER).unlink(missing_ok=True)
    tasks: list[tuple[str, str, str | None]] = []
    for name in group_names:
        src = sources.get(name)
        group = create_group(name, src)
        tasks += [(name, c.key, str(src) if src else None) for c in validate_combinations(group)]
    log(f"building {len(tasks)} combinations of {len(group_names)} group(s), version {version}")

    def done(result: tuple[ModelEntry, Stats]) -> None:
        entry, stats = result
        report.entries.append(entry)
        report.stats.append(stats)
        log(
            f"  ok {stats.group}/{stats.key}: {stats.triangles} triangles, pdf {stats.pdf_bytes // 1024} KB, "
            f"glb {stats.glb_bytes // 1024} KB, {stats.seconds}s"
        )

    args = [(g, k, s, str(out), version, tolerance) for g, k, s in tasks]
    if jobs <= 1:
        for a in args:
            try:
                done(build_one(*a))
            except (BuildError, ValueError, RuntimeError, OSError) as exc:
                report.errors.append(f"{a[0]}/{a[1]}: {exc}")
                log(f"  FAILED {a[0]}/{a[1]}: {exc}")
    else:
        # spawn: workers start clean (OCP and VTK are not fork-safe). Each worker holds ~0.9 GB.
        ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=jobs, mp_context=ctx) as pool:
            futures = {pool.submit(build_one, *a): a for a in args}
            for fut in as_completed(futures):
                a = futures[fut]
                try:
                    done(fut.result())
                except Exception as exc:  # worker errors arrive pickled; report them all
                    report.errors.append(f"{a[0]}/{a[1]}: {exc}")
                    log(f"  FAILED {a[0]}/{a[1]}: {exc}")
    if not report.errors:
        write_manifest_files(out, version, report.entries)
    report.seconds = round(time.perf_counter() - started, 1)
    report.peak_rss_mb = _peak_rss_mb()
    return report


def write_manifest_files(out: Path, version: str, entries: Sequence[ModelEntry]) -> None:
    """Write `manifest.json`, then `current.json` (the pointer is always written last)."""
    manifest = build_manifest(version, entries)
    manifest_path = out / "catalog" / version / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    pointer = out / CURRENT_POINTER
    pointer.write_text(json.dumps(current_pointer(version), indent=2) + "\n", encoding="utf-8")
