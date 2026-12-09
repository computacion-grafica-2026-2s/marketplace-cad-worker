"""Explicit registry of model groups. Adding a group is one import and one line in GROUPS."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from catalog_builder.groups.base import (
    BuildError,
    BuiltModel,
    Combination,
    GroupFactory,
    ModelGroup,
)
from catalog_builder.groups.cajas_musicales import CajasMusicalesGroup
from catalog_builder.groups.demo import DemoGroup
from catalog_builder.groups.muebles_exterior import MueblesExteriorGroup
from catalog_builder.groups.muebles_interior import MueblesInteriorGroup

# One line per group. Each entry is a class (or any callable) with `group`, `template_id` and a
# constructor that takes the sources directory (None when the group needs no source files).
GROUPS: Sequence[GroupFactory] = [
    CajasMusicalesGroup,
    MueblesExteriorGroup,
    MueblesInteriorGroup,
    DemoGroup,
]

# The demo group is for tests and CI; "all" does not build it (production catalogues must not contain it).
EXCLUDED_FROM_ALL = frozenset({DemoGroup.group})

__all__ = [
    "EXCLUDED_FROM_ALL",
    "GROUPS",
    "BuildError",
    "BuiltModel",
    "Combination",
    "ModelGroup",
    "create_group",
    "group_names",
    "resolve_group_names",
]


def group_names() -> list[str]:
    names = [g.group for g in GROUPS]
    if len(set(names)) != len(names):
        raise RuntimeError(f"duplicate group names in the registry: {names}")
    return names


def resolve_group_names(selector: str) -> list[str]:
    """`all` -> every production group; otherwise a comma-separated list of registered names."""
    known = group_names()
    if selector == "all":
        return [n for n in known if n not in EXCLUDED_FROM_ALL]
    wanted = [s.strip() for s in selector.split(",") if s.strip()]
    unknown = [w for w in wanted if w not in known]
    if unknown or not wanted:
        raise ValueError(f"unknown group(s) {unknown or selector!r}; registered: {', '.join(known)}")
    return list(dict.fromkeys(wanted))


def create_group(name: str, sources_dir: Path | None = None) -> ModelGroup:
    for factory in GROUPS:
        if factory.group == name:
            group: ModelGroup = factory(sources_dir)
            return group
    raise ValueError(f"unknown group {name!r}; registered: {', '.join(group_names())}")
