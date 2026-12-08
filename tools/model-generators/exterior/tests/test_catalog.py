from __future__ import annotations

import pytest

from exterior_models import GROUP, PARAMETERS, TEMPLATE_ID, build, combinations, key


def test_identity_and_domain() -> None:
    assert GROUP == "muebles_exterior"
    assert TEMPLATE_ID == "exterior-study"
    assert PARAMETERS == {
        "forma": ["rectangular", "hexagonal"],
        "capacidad": ["4", "6", "8"],
        "sombrilla": ["ninguna", "abierta", "cerrada"],
        "acabado": ["madera", "acero"],
    }
    assert list(PARAMETERS) == ["forma", "capacidad", "sombrilla", "acabado"]


def test_combinations_are_36_unique_strings() -> None:
    combos = combinations()
    keys = [key(p) for p in combos]
    assert len(combos) == 36
    assert len(set(keys)) == 36
    assert all(isinstance(v, str) for p in combos for v in p.values())
    assert keys[0] == "rectangular-4-ninguna-madera"
    assert "rectangular-6-abierta-madera" in keys


def test_key_format() -> None:
    p = {"forma": "rectangular", "capacidad": "6", "sombrilla": "abierta", "acabado": "madera"}
    assert key(p) == "rectangular-6-abierta-madera"


def test_invalid_params_rejected() -> None:
    with pytest.raises(ValueError, match="invalid value"):
        key({"forma": "redonda", "capacidad": "6", "sombrilla": "abierta", "acabado": "madera"})
    with pytest.raises(ValueError, match="exactly"):
        build({"forma": "rectangular"})
