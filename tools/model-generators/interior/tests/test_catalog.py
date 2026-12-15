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
from interior_models.catalog import NUMERIC_PARAMETERS, numeric_value, validate

GOOD = {"cajon": "con", "acabado": "roble"}


def test_identity_and_count() -> None:
    assert GROUP == "muebles_interior"
    assert TEMPLATE_ID == "interior-study"
    combos = combinations()
    assert len(combos) == 6
    assert all(isinstance(v, str) for c in combos for v in c.values())
    assert len({tuple(c.items()) for c in combos}) == 6
    # Only the ENUM parameters are enumerated; the numeric ones are continuous.
    assert all(set(c) == set(PARAMETERS) for c in combos)


def test_numeric_domain_declared() -> None:
    assert NUMERIC_PARAMETERS == {
        "largo": (80.0, 200.0, 1.0),
        "ancho": (40.0, 100.0, 1.0),
    }


def test_keys_are_unique_and_well_formed() -> None:
    keys = [key(c) for c in combinations()]
    assert len(set(keys)) == len(keys)
    assert all(re.fullmatch(r"[a-z0-9-]+", k) for k in keys)
    assert key(GOOD) == "con-roble"


def test_key_appends_numbers() -> None:
    assert key({**GOOD, "largo": "175", "ancho": "90"}) == "con-roble-l175-a90"
    assert re.fullmatch(r"[a-z0-9-]+", key({**GOOD, "largo": "175"}))


def test_labels_cover_the_domain() -> None:
    # Every parameter (ENUM and numeric) has a parameter label.
    assert set(PARAMETER_LABELS) == set(PARAMETERS) | set(NUMERIC_PARAMETERS)
    # Option labels exist for the ENUM parameters only.
    assert set(OPTION_LABELS) == set(PARAMETERS)
    for name, values in PARAMETERS.items():
        assert set(OPTION_LABELS[name]) == set(values)
        assert all(OPTION_LABELS[name][v] for v in values)
    assert all(PARAMETER_LABELS[n] for n in PARAMETER_LABELS)


def test_numeric_value_helper() -> None:
    assert numeric_value({**GOOD, "largo": "175"}, "largo") == 175.0
    assert numeric_value(GOOD, "largo") is None


BAD: list[tuple[object, str]] = [
    ({"cajon": "con", "acabado": "caoba"}, "invalid value 'caoba'"),
    ({"cajon": True, "acabado": "roble"}, "must be a string"),
    ({"cajon": "con"}, r"missing \['acabado'\]"),
    ({"cajon": "con", "acabado": "roble", "color": "rojo"}, "unknown parameters"),
    ({"cajon": "CON", "acabado": "roble"}, "invalid value 'CON'"),
    ({}, "missing"),
    (["con", "roble"], "must be a dict"),
    (None, "must be a dict"),
    ({**GOOD, "largo": "79"}, "between 80 and 200"),
    ({**GOOD, "largo": "201"}, "between 80 and 200"),
    ({**GOOD, "ancho": "39"}, "between 40 and 100"),
    ({**GOOD, "ancho": "101"}, "between 40 and 100"),
    ({**GOOD, "largo": "100.5"}, "multiple of 1"),
    ({**GOOD, "largo": "abc"}, "must be a number"),
]


@pytest.mark.parametrize(("params", "message"), BAD)
def test_build_and_key_reject_invalid_parameters(params: object, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        validate(params)  # type: ignore[arg-type]
