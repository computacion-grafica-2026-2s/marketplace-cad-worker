"""Turn a group's build123d assembly into per-part meshes, validating names, labels and geometry."""

from __future__ import annotations

from collections.abc import Iterator

from build123d import Color, Shape

from catalog_builder.groups.base import PART_NAME_RE, BuildError, BuiltModel
from catalog_builder.mesh import MeshOptions, Model, prepare_part

DEFAULT_RGBA = (0.7, 0.7, 0.7, 1.0)


def _rgba(color: Color | None) -> tuple[float, float, float, float]:
    if color is None:
        return DEFAULT_RGBA
    r, g, b, a = tuple(color)
    return (float(r), float(g), float(b), float(a))


def _check_name(name: str | None, what: str) -> str:
    if not name:
        raise BuildError(f"{what} without a label: every part needs a name")
    if not PART_NAME_RE.fullmatch(name):
        raise BuildError(f"invalid {what} name {name!r}: only [A-Za-z0-9_-] is allowed")
    return name


def _leaves(node: Shape) -> Iterator[tuple[str, Shape]]:
    """Yield (group, leaf) for every leaf. Only one sub-assembly level is kept: deeper levels are
    flattened into the first-level group, so the hierarchy has at most two levels (group > part)."""
    children = list(node.children)
    if not children:
        yield "", node
        return
    seen_groups: set[str] = set()
    for child in children:
        if child.children:
            group = _check_name(child.label, "group")
            if group in seen_groups:
                raise BuildError(f"duplicate group name {group!r}")
            seen_groups.add(group)
            yield from _flatten(child, group)
        else:
            yield "", child


def _flatten(node: Shape, group: str) -> Iterator[tuple[str, Shape]]:
    for child in node.children:
        if child.children:
            yield from _flatten(child, group)
        else:
            yield group, child


def _inherited_color(shape: Shape) -> Color | None:
    color = shape.color
    parent = shape.parent
    while color is None and parent is not None:
        color = parent.color
        parent = parent.parent
    return color


def model_from_built(built: BuiltModel, fallback_name: str, opt: MeshOptions) -> Model:
    """Mesh every leaf of `built.shape`. Raises BuildError on any naming or geometry problem."""
    root = built.shape
    model = Model(name=root.label or fallback_name)
    seen: set[str] = set()
    groups: set[str] = set()
    for group, leaf in _leaves(root):
        name = _check_name(leaf.label if leaf is not root else (leaf.label or fallback_name), "part")
        if name in seen:
            raise BuildError(f"duplicate part name {name!r}")
        seen.add(name)
        if group:
            groups.add(group)
        part = prepare_part(name, _rgba(_inherited_color(leaf)), leaf.wrapped, opt, group)
        if part.n_triangles == 0:
            raise BuildError(f"part {name!r} produced an empty mesh")
        model.parts.append(part)
    if not model.parts:
        raise BuildError("the model has no parts")
    clash = groups & seen
    if clash:
        raise BuildError(f"group and part names must differ: {sorted(clash)}")
    missing = sorted(seen - set(built.part_labels))
    extra = sorted(set(built.part_labels) - seen)
    if missing or extra:
        raise BuildError(f"part_labels do not match the parts (without label: {missing}; unknown: {extra})")
    return model
