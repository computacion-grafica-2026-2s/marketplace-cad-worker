from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
from build123d import Box, Color, Compound, Location, export_step

from catalog_builder.groups.cajas_musicales import DESIGNS, PART_LABELS, SIZES
from catalog_builder.mesh import Model, Part, crease_split
from catalog_builder.u3d import converter_path

CUBE_VERTS = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], dtype=float)
CUBE_FACES = np.array(
    [
        *([0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1]),
        *([2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]),
    ]
)


def cube_part(
    name: str, rgba: tuple[float, float, float, float], group: str = "", shift: float = 0.0
) -> Part:
    v, f, n = crease_split(CUBE_VERTS * 10 + shift, CUBE_FACES, 30.0)
    return Part(name=name, rgba=rgba, vertices=v, faces=f, normals=n, group=group)


def two_part_model() -> Model:
    return Model(
        name="Modelo_Prueba",
        parts=[
            cube_part("Base", (0.2, 0.4, 0.6, 1.0)),
            cube_part("Tapa", (0.9, 0.1, 0.1, 1.0), group="Conjunto", shift=20),
            cube_part("Perilla", (0.1, 0.9, 0.1, 1.0), group="Conjunto", shift=40),
        ],
    )


@pytest.fixture(autouse=True)
def _git_sha(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CATALOG_GIT_SHA", "abc1234")


@pytest.fixture
def needs_u3d() -> None:
    try:
        converter_path()
    except FileNotFoundError:
        pytest.skip("IDTFConverter not available (run native/build.sh or use the Docker image)")


def write_tiny_box_step(path: Path, parts: dict[str, tuple[float, float, float]] | None = None) -> None:
    """A tiny assembly with the four music-box parts as labelled, coloured boxes."""
    parts = parts or {name: (0.2 + 0.1 * i, 0.4, 0.5) for i, name in enumerate(PART_LABELS)}
    children = []
    for i, (name, rgb) in enumerate(parts.items()):
        box = Box(10, 10, 5).moved(Location((0, 0, 6 * i)))
        box.label = name
        box.color = Color(*rgb)
        children.append(box)
    root = Compound(children=children)
    root.label = path.stem
    export_step(root, str(path))


@pytest.fixture(scope="session")
def tiny_sources(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """Fifteen tiny STEP files named like the real ones (generated here; never committed)."""
    root = tmp_path_factory.mktemp("sources")
    template = root / "template.step"
    write_tiny_box_step(template)
    data = template.read_bytes()
    template.unlink()
    for diseno in DESIGNS.values():
        for tamano in SIZES.values():
            (root / f"Caja_v2_{diseno}_{tamano}_1x1x1.step").write_bytes(data)
    yield root
