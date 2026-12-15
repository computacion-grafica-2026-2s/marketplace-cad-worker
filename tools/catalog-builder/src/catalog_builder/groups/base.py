"""Plugin interface for model groups.

A group knows its own combinations and how to build the 3D model of each one. The core (meshing, U3D,
PDF, GLB, manifest, upload) never imports a concrete group. To add a group, write a class that satisfies
`ModelGroup` and add it to the list in `catalog_builder/groups/__init__.py`.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from build123d import Compound

KEY_RE = re.compile(r"^[a-z0-9-]+$")
GROUP_RE = re.compile(r"^[a-z][a-z0-9_]*$")
PART_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")


class BuildError(Exception):
    """A combination could not be built (missing or corrupt source, invalid part names, ...)."""


@dataclass(frozen=True)
class Combination:
    """One catalogue entry of a group.

    `params` maps parameter names to string values (enum values, or canonical decimal strings for
    numbers). `key` identifies the combination inside the group and is used in the bucket paths.
    """

    params: Mapping[str, str]
    key: str

    def __post_init__(self) -> None:
        if not KEY_RE.fullmatch(self.key):
            raise ValueError(f"invalid combination key {self.key!r}: only [a-z0-9-] is allowed")
        if not self.params:
            raise ValueError(f"combination {self.key!r} has no parameters")
        bad = {k: v for k, v in self.params.items() if not isinstance(k, str) or not isinstance(v, str)}
        if bad:
            raise ValueError(f"combination {self.key!r}: parameter names and values must be strings: {bad}")


@dataclass(frozen=True)
class BuiltModel:
    """The 3D model of one combination.

    `shape` is a build123d Compound whose children are labelled (label = part name, only
    [A-Za-z0-9_-]) and coloured, the same type `build123d.import_step` returns. At most one level of
    sub-assemblies is kept (children of children become a group node). `part_labels` maps every part
    name to its Spanish label for the interface.
    """

    shape: Compound
    part_labels: Mapping[str, str]


class ModelGroup(Protocol):
    """A catalogue group. Implementations are created with the sources directory (or None)."""

    group: str  # bucket folder, e.g. "cajas_musicales"
    template_id: str  # product template id used by the backend lookup
    # Continuous (NUMBER) parameters in centimetres: name -> (min, max, step). Empty when the group
    # has none. These never multiply the enumerated catalogue; they drive on-demand builds only.
    numeric_parameters: Mapping[str, tuple[float, float, float]]

    def combinations(self) -> Sequence[Combination]:
        """All valid combinations of the group, in a stable order. Must not need source files."""
        ...

    def build(self, combination: Combination) -> BuiltModel:
        """Build one combination. Raise `BuildError` with a clear message when it cannot be built."""
        ...


class GroupFactory(Protocol):
    """What the registry stores: a callable that creates the group from its sources directory."""

    group: str
    template_id: str

    def __call__(self, sources_dir: Path | None = None) -> Any: ...
