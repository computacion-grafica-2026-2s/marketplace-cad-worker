"""Build a single model on demand (GLB, and optionally the technical-drawing PDF) and resolve the group.

The backend has no build123d; it asks the cad-worker to build the artefacts of the exact size the user
picked. This reuses the catalogue's build + mesh path (`group.build` -> `model_from_built`), so an
on-demand GLB is byte-for-byte what the batch pipeline would produce for the same combination, and the
PDF is produced by the very same `technical_drawing` + `build_pdf` code path (plano general acotado,
lista de piezas, despiece y el modelo 3D U3D) as the batch pipeline, from the SAME meshed model.

The canonical on-demand bucket keys are `catalog/ondemand/<group>/<key>.glb` and, for the plano técnico,
`catalog/ondemand/<group>/<key>.pdf`. The key comes from the generator's own `key(params)`, so the
numeric suffix (`-lNNN-aNNN`) is applied and stays in `[a-z0-9-]`.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from catalog_builder.glb import write_glb_bytes
from catalog_builder.groups import create_group, group_names
from catalog_builder.groups.base import BuildError, Combination, ModelGroup
from catalog_builder.mesh import MeshOptions, Model

DEFAULT_TOLERANCE = 0.1  # mm, chordal deflection (same default as the batch pipeline)

# Template ids that may be built on demand. The music box stays a standard ENUM catalogue product and
# is never built to a free size, so it is intentionally absent.
ONDEMAND_TEMPLATES = frozenset({"interior-study", "exterior-study"})


class OnDemandError(Exception):
    """A request cannot be served: unknown/forbidden template or invalid parameters."""


@dataclass(frozen=True)
class PartLabel:
    name: str
    label: str


@dataclass(frozen=True)
class BuiltGlb:
    """The result of an on-demand build: the GLB bytes, the canonical key, the part labels and,
    when the build was asked to produce it, the technical-drawing PDF bytes.

    `pdf` stays `None` for the Part-3 GLB-only path (the service's GLB callers and tests are
    unaffected); it holds the plano técnico bytes when the build produced both artefacts together.
    """

    group: str
    key: str
    glb: bytes
    parts: Sequence[PartLabel]
    pdf: bytes | None = None

    @property
    def bucket_key(self) -> str:
        return ondemand_key(self.group, self.key)

    @property
    def pdf_bucket_key(self) -> str:
        return ondemand_pdf_key(self.group, self.key)


def _ondemand_object_key(group: str, key: str, ext: str) -> str:
    """Canonical on-demand bucket key for `ext` (e.g. `glb`, `pdf`): `catalog/ondemand/<group>/<key>.<ext>`."""
    return f"catalog/ondemand/{group}/{key}.{ext}"


def ondemand_key(group: str, key: str) -> str:
    """Canonical on-demand bucket key for a GLB: `catalog/ondemand/<group>/<key>.glb`."""
    return _ondemand_object_key(group, key, "glb")


def ondemand_pdf_key(group: str, key: str) -> str:
    """Canonical on-demand bucket key for the plano técnico PDF: `catalog/ondemand/<group>/<key>.pdf`."""
    return _ondemand_object_key(group, key, "pdf")


def group_for_template(template_id: str) -> ModelGroup:
    """Resolve the group whose `template_id` matches, limited to the on-demand allowlist.

    Raises `OnDemandError` (not `KeyError`) with a safe message for an unknown or forbidden template.
    """
    if template_id not in ONDEMAND_TEMPLATES:
        raise OnDemandError(f"template {template_id!r} cannot be built on demand")
    for name in group_names():
        group = create_group(name)
        if group.template_id == template_id:
            return group
    raise OnDemandError(f"template {template_id!r} cannot be built on demand")


@dataclass(frozen=True)
class BuildPlan:
    """A resolved-but-not-yet-built on-demand request.

    Resolving the plan validates the parameters and computes the canonical group/key WITHOUT running
    build123d, so the caller can derive the cache key and consult the store first. The expensive mesh +
    GLB build happens only when `build()` is invoked (the cache's lazy `produce` callback), which is what
    keeps a cache hit instant and stops concurrent requests for the same new size from each rebuilding.

    `_produce` is the zero-argument build step. `plan_build` wires it to the real build123d pipeline;
    tests can build a plan with a fake `_produce` to avoid build123d while still exercising the
    build-only-on-miss ordering.
    """

    group: str
    key: str
    _produce: Callable[[], BuiltGlb]

    @property
    def bucket_key(self) -> str:
        return ondemand_key(self.group, self.key)

    @property
    def pdf_bucket_key(self) -> str:
        return ondemand_pdf_key(self.group, self.key)

    def build(self) -> BuiltGlb:
        """Run the build and produce the artefacts. Only call this on a cache miss."""
        return self._produce()


def plan_build(
    template_id: str,
    params: Mapping[str, str],
    tolerance: float = DEFAULT_TOLERANCE,
    *,
    with_pdf: bool = False,
) -> BuildPlan:
    """Resolve `(template_id, params)` to a `BuildPlan` without building the model.

    The group is resolved through the on-demand allowlist (`group_for_template`) and the combination key
    comes from the generator's `key(params)` (which validates the parameters and applies the numeric
    suffix). No build123d runs here, so the key is available to form the cache keys before any build; the
    returned plan's `build()` is what runs the mesh + GLB (+ PDF) pipeline, only when the cache misses.

    When `with_pdf` is true a single build produces BOTH artefacts from one mesh: the GLB bytes and the
    technical-drawing PDF bytes come from the same `model_from_built` result, so a cache miss builds once
    and caches both. When false the Part-3 GLB-only path is preserved exactly (`BuiltGlb.pdf` is None).
    """
    group = group_for_template(template_id)
    try:
        combo = Combination(dict(params), _key_for(group, params))
    except (ValueError, BuildError) as exc:
        raise OnDemandError(f"invalid parameters for {template_id!r}: {exc}") from exc

    def produce() -> BuiltGlb:
        try:
            built = group.build(combo)
        except BuildError as exc:
            raise OnDemandError(f"cannot build {template_id!r}: {exc}") from exc
        from catalog_builder.model import model_from_built

        model = model_from_built(built, combo.key, MeshOptions(linear_tol=tolerance))
        glb = write_glb_bytes(model)
        parts = [PartLabel(name=p.name, label=built.part_labels[p.name]) for p in model.parts]
        pdf = _render_pdf_bytes(group, combo, model, built.part_labels) if with_pdf else None
        return BuiltGlb(group=group.group, key=combo.key, glb=glb, parts=parts, pdf=pdf)

    return BuildPlan(group=group.group, key=combo.key, _produce=produce)


def _render_pdf_bytes(
    group: ModelGroup,
    combo: Combination,
    model: Model,
    part_labels: Mapping[str, str],
) -> bytes:
    """Build the plano técnico PDF for `model` reusing the batch pipeline, and return its bytes.

    `build_pdf` writes to a file path, so (exactly like `pipeline._write_artifacts`) we build into a
    `tempfile.TemporaryDirectory` and read the bytes back. The PDF comes from the SAME meshed `model` as
    the GLB (passed in already tessellated), through the same `technical_drawing` + `build_pdf` path (U3D
    + plano general acotado + lista de piezas + despiece). An on-demand model has no catalogue version;
    we pass version='' and today's date for the title block, consistent with how the batch pipeline calls
    `sheet_info`.
    """
    # Imported lazily so the GLB-only path (and its tests) never pull in pikepdf/VTK/render.
    from catalog_builder.drawing import sheet_info
    from catalog_builder.pipeline import _write_artifacts

    date = datetime.now(UTC).strftime("%Y-%m-%d")
    info = sheet_info(group, dict(combo.params), combo.key, version="", date=date)
    with tempfile.TemporaryDirectory(prefix="ondemand-pdf-") as tmp:
        work = Path(tmp)
        pdf_path = work / "model.pdf"
        _write_artifacts(
            model,
            pdf_path,
            work / "model.glb",
            work / "poster.jpg",
            info,
            dict(part_labels),
        )
        return pdf_path.read_bytes()


def build_single(
    template_id: str,
    params: Mapping[str, str],
    tolerance: float = DEFAULT_TOLERANCE,
) -> BuiltGlb:
    """Build one model's GLB from `(template_id, params)`.

    Eager convenience wrapper over `plan_build(...).build()`: it validates, resolves the key AND builds
    in one call. The on-demand service does not use this directly (it needs the lazy split so a cache hit
    avoids the build); it stays for callers and tests that want the whole thing at once. The GLB is
    produced from the very same triangles as the batch pipeline.
    """
    return plan_build(template_id, params, tolerance).build()


def _key_for(group: ModelGroup, params: Mapping[str, str]) -> str:
    """The generator's canonical key for these params (applies the numeric suffix and validates)."""
    if group.template_id == "interior-study":
        import interior_models as interior

        return str(interior.key(dict(params)))
    if group.template_id == "exterior-study":
        import exterior_models as exterior

        return str(exterior.key(dict(params)))
    raise OnDemandError(f"template {group.template_id!r} cannot be built on demand")
