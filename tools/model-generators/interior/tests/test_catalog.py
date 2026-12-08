"""Catalogue identity, domain, labels, keys and strict validation."""

from __future__ import annotations

import re

import pytest

from interior_models import (
    GROUP,
    OPTION_LABELS,
    PARAMETER_LABELS,
    PARAMETERS,
    TEMPLATE_ID,
    build,
    combinations,
    key,
)

GOOD = {"ancho": "140", "cajon": "con", "acabado": "roble"}


def test_identity_and_count() -> None:
    assert GROUP == "muebles_interior"
    assert TEMPLATE_ID == "interior-study"
    combos = combinations()
    assert len(combos) == 18
    assert 12 <= len(combos) <= 48
    assert all(isinstance(v, str) for c in combos for v in c.values())
    assert len({tuple(c.items()) for c in combos}) == 18


def test_keys_are_unique_and_well_formed() -> None:
    keys = [key(c) for c in combinations()]
    assert len(set(keys)) == len(keys)
    assert all(re.fullmatch(r"[a-z0-9-]+", k) for k in keys)
    assert key(GOOD) == "140-con-roble"


def test_labels_cover_the_domain() -> None:
    assert set(PARAMETER_LABELS) == set(PARAMETERS) == set(OPTION_LABELS)
    for name, values in PARAMETERS.items():
        assert set(OPTION_LABELS[name]) == set(values)
        assert PARAMETER_LABELS[name]
        assert all(OPTION_LABELS[name][v] for v in values)


BAD: list[tuple[object, str]] = [
    ({"ancho": "150", "cajon": "con", "acabado": "roble"}, "invalid value '150'"),
    ({"ancho": "140", "cajon": "con", "acabado": "caoba"}, "invalid value 'caoba'"),
    ({"ancho": 140, "cajon": "con", "acabado": "roble"}, "must be a string"),
    ({"ancho": "140", "cajon": True, "acabado": "roble"}, "must be a string"),
    ({"ancho": "140", "cajon": "con"}, r"missing \['acabado'\]"),
    ({"ancho": "140", "cajon": "con", "acabado": "roble", "color": "rojo"}, r"unexpected \['color'\]"),
    ({"ancho": "140", "cajon": "CON", "acabado": "roble"}, "invalid value 'CON'"),
    ({}, "missing"),
    (["140", "con", "roble"], "must be a dict"),
    (None, "must be a dict"),
]


@pytest.mark.parametrize(("params", "message"), BAD)
def test_build_and_key_reject_invalid_parameters(params, message) -> None:
    with pytest.raises(ValueError, match=message):
        build(params)
    with pytest.raises(ValueError, match=message):
        key(params)
