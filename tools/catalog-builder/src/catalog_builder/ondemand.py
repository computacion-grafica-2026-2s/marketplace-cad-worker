"""Build a single model on demand (GLB only) and resolve the group from a template id.

The backend has no build123d; it asks the cad-worker to build the GLB of the exact size the user
picked. This reuses the catalogue's build + mesh + GLB path (`group.build` -> `model_from_built` ->
`write_glb`), so an on-demand GLB is byte-for-byte what the batch pipeline would produce for the same
combination. Only the GLB is produced here: the PDF/plano on-demand is a later task.

The canonical on-demand bucket key is `catalog/ondemand/<group>/<key>.glb`. The key comes from the
generator's own `key(params)`, so the numeric suffix (`-lNNN-aNNN`) is applied and stays in `[a-z0-9-]`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from catalog_builder.glb import write_glb_bytes
from catalog_builder.groups import create_group, group_names
from catalog_builder.groups.base import BuildError, Combination, ModelGroup
from catalog_builder.mesh import MeshOptions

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
    """The result of an on-demand build: the GLB bytes, its canonical key and the part labels."""

    group: str
    key: str
    glb: bytes
    parts: Sequence[PartLabel]

    @property
    def bucket_key(self) -> str:
        return ondemand_key(self.group, self.key)


def ondemand_key(group: str, key: str) -> str:
    """Canonical on-demand bucket key for a GLB: `catalog/ondemand/<group>/<key>.glb`."""
    return f"catalog/ondemand/{group}/{key}.glb"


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


def build_single(
    template_id: str,
    params: Mapping[str, str],
    tolerance: float = DEFAULT_TOLERANCE,
) -> BuiltGlb:
    """Build one model's GLB from `(template_id, params)`.

    The group is resolved through the on-demand allowlist (`group_for_template`), the combination key
    comes from the generator's `key(params)` (which validates the parameters and applies the numeric
    suffix), and the GLB is produced from the very same triangles as the batch pipeline.
    """
    group = group_for_template(template_id)
    try:
        combo = Combination(dict(params), _key_for(group, params))
    except (ValueError, BuildError) as exc:
        raise OnDemandError(f"invalid parameters for {template_id!r}: {exc}") from exc
    try:
        built = group.build(combo)
    except BuildError as exc:
        raise OnDemandError(f"cannot build {template_id!r}: {exc}") from exc
    from catalog_builder.model import model_from_built

    model = model_from_built(built, combo.key, MeshOptions(linear_tol=tolerance))
    glb = write_glb_bytes(model)
    parts = [PartLabel(name=p.name, label=built.part_labels[p.name]) for p in model.parts]
    return BuiltGlb(group=group.group, key=combo.key, glb=glb, parts=parts)


def _key_for(group: ModelGroup, params: Mapping[str, str]) -> str:
    """The generator's canonical key for these params (applies the numeric suffix and validates)."""
    if group.template_id == "interior-study":
        import interior_models as interior

        return str(interior.key(dict(params)))
    if group.template_id == "exterior-study":
        import exterior_models as exterior

        return str(exterior.key(dict(params)))
    raise OnDemandError(f"template {group.template_id!r} cannot be built on demand")
