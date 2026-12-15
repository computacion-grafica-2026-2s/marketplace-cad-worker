from __future__ import annotations

import numpy as np
import pytest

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
