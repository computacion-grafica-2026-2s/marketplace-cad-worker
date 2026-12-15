"""Parametric length/width (largo, ancho): optional NUMBER parameters in centimetres."""

from __future__ import annotations

import re

import pytest
from build123d import Shape

from exterior_models import NUMERIC_PARAMETERS, build, key
from exterior_models.catalog import numeric_value, validate
from exterior_models.tree import walk

TOL = 0.05  # mm
BASE = {"forma": "rectangular", "capacidad": "6", "sombrilla": "ninguna", "acabado": "madera"}


def _find(root: Shape, name: str) -> Shape:
    matches = [n for _, n in walk(root) if n.label == name]
    assert len(matches) == 1, name
    return matches[0]


def test_numeric_domain_declared() -> None:
    assert NUMERIC_PARAMETERS == {
        "largo": (120.0, 300.0, 10.0),
        "ancho": (90.0, 200.0, 10.0),
    }


def test_key_without_numbers_is_the_enum_key() -> None:
    assert key(BASE) == "rectangular-6-ninguna-madera"


def test_key_appends_numbers() -> None:
    assert key({**BASE, "largo": "200", "ancho": "120"}) == "rectangular-6-ninguna-madera-l200-a120"
    # Only [a-z0-9-] is allowed in a combination key.
    assert re.fullmatch(r"[a-z0-9-]+", key({**BASE, "largo": "200"}))


@pytest.mark.parametrize(
    "params, message",
    [
        ({**BASE, "largo": "119"}, "between 120 and 300"),
        ({**BASE, "largo": "310"}, "between 120 and 300"),
        ({**BASE, "ancho": "80"}, "between 90 and 200"),
        ({**BASE, "ancho": "210"}, "between 90 and 200"),
        ({**BASE, "largo": "125"}, "multiple of 10"),
        ({**BASE, "largo": "abc"}, "must be a number"),
        ({**BASE, "lado": "200"}, "unknown parameters"),
    ],
)
def test_invalid_numeric_values_rejected(params: dict[str, str], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        validate(params)


def test_numeric_value_helper() -> None:
    assert numeric_value({**BASE, "largo": "200"}, "largo") == 200.0
    assert numeric_value(BASE, "largo") is None


def test_table_respects_requested_length_and_width() -> None:
    root, _ = build({**BASE, "largo": "260", "ancho": "150"})
    bb = _find(root, "Tablero_Mesa").bounding_box()
    assert bb.size.X == pytest.approx(2600.0, abs=TOL)  # 260 cm
    assert bb.size.Y == pytest.approx(1500.0, abs=TOL)  # 150 cm


def test_default_size_matches_capacity_when_numbers_absent() -> None:
    root, _ = build(BASE)  # capacity 6 -> 180 cm long, default 90 cm wide
    bb = _find(root, "Tablero_Mesa").bounding_box()
    assert bb.size.X == pytest.approx(1800.0, abs=TOL)
    assert bb.size.Y == pytest.approx(900.0, abs=TOL)


def test_benches_move_out_with_a_wider_table() -> None:
    root, _ = build({**BASE, "ancho": "150"})
    ys = sorted(_find(root, f"Asiento_Banca_{n}").bounding_box().center().Y for n in (1, 2))
    # offset = ancho/2 + 25 cm = 100 cm -> +-1000 mm (default 90 cm gives +-700).
    assert ys == pytest.approx([-1000.0, 1000.0], abs=TOL)


def test_built_model_is_valid_with_numbers() -> None:
    root, _ = build({**BASE, "forma": "rectangular", "largo": "300", "ancho": "200"})
    from exterior_models.tree import leaves

    for leaf in leaves(root):
        assert leaf.is_valid, leaf.label
        assert leaf.volume > 0, leaf.label
