"""Parametric width/depth (largo, ancho): optional NUMBER parameters in centimetres."""

from __future__ import annotations

import re

import pytest
from build123d import Shape

from interior_models import NUMERIC_PARAMETERS, build, key
from interior_models.catalog import numeric_value, validate
from interior_models.tree import leaves, walk

TOL = 0.05  # mm
BASE = {"cajon": "sin", "acabado": "roble"}


def _find(root: Shape, name: str) -> Shape:
    matches = [n for _, n in walk(root) if n.label == name]
    assert len(matches) == 1, name
    return matches[0]


def test_numeric_domain_declared() -> None:
    assert NUMERIC_PARAMETERS == {
        "largo": (80.0, 200.0, 1.0),
        "ancho": (40.0, 100.0, 1.0),
    }


def test_key_without_numbers_is_the_enum_key() -> None:
    assert key(BASE) == "sin-roble"


def test_key_appends_numbers() -> None:
    assert key({**BASE, "largo": "175", "ancho": "90"}) == "sin-roble-l175-a90"
    assert re.fullmatch(r"[a-z0-9-]+", key({**BASE, "largo": "175"}))


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({**BASE, "largo": "79"}, "between 80 and 200"),
        ({**BASE, "largo": "201"}, "between 80 and 200"),
        ({**BASE, "ancho": "39"}, "between 40 and 100"),
        ({**BASE, "ancho": "101"}, "between 40 and 100"),
        ({**BASE, "largo": "100.5"}, "multiple of 1"),
        ({**BASE, "largo": "abc"}, "must be a number"),
        ({**BASE, "fondo": "60"}, "unknown parameters"),
    ],
)
def test_invalid_numeric_values_rejected(params: dict[str, str], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        validate(params)


def test_numeric_value_helper() -> None:
    assert numeric_value({**BASE, "largo": "175"}, "largo") == 175.0
    assert numeric_value(BASE, "largo") is None


def test_desk_respects_requested_width_and_depth() -> None:
    root, _ = build({**BASE, "largo": "200", "ancho": "100"})
    bb = _find(root, "Tablero_Escritorio").bounding_box()
    assert bb.size.X == pytest.approx(2000.0, abs=TOL)  # 200 cm wide
    assert bb.size.Y == pytest.approx(1000.0, abs=TOL)  # 100 cm deep


def test_default_size_when_numbers_absent() -> None:
    root, _ = build(BASE)  # default 160 cm wide, 60 cm deep
    bb = _find(root, "Tablero_Escritorio").bounding_box()
    assert bb.size.X == pytest.approx(1600.0, abs=TOL)
    assert bb.size.Y == pytest.approx(600.0, abs=TOL)


def test_chair_moves_out_with_a_deeper_desk() -> None:
    # The chair centre Y scales with the depth (about Y=0). Reference depth 60 cm -> centre -450 mm.
    deep = build({**BASE, "ancho": "100"})[0]  # 100 cm deep -> scale 100/60
    centre = _find(deep, "Silla").bounding_box().center().Y
    assert centre == pytest.approx(-450.0 * (1000.0 / 600.0), abs=1.0)
    shallow = build({**BASE, "ancho": "40"})[0]  # 40 cm deep -> scale 40/60
    centre_shallow = _find(shallow, "Silla").bounding_box().center().Y
    assert centre_shallow == pytest.approx(-450.0 * (400.0 / 600.0), abs=1.0)


def test_top_height_is_independent_of_size() -> None:
    root, _ = build({**BASE, "largo": "80", "ancho": "40"})
    top = _find(root, "Tablero_Escritorio").bounding_box()
    assert top.max.Z == pytest.approx(740.0, abs=TOL)
    assert top.size.Z == pytest.approx(25.0, abs=TOL)


def test_built_model_is_valid_with_numbers() -> None:
    root, _ = build({**BASE, "cajon": "con", "largo": "200", "ancho": "100"})
    for leaf in leaves(root):
        assert leaf.is_valid, leaf.label
        assert leaf.volume > 0, leaf.label
