"""Catalogue identity: group, template, parameter domain, combinations and keys."""

from __future__ import annotations

import itertools

GROUP = "muebles_exterior"
TEMPLATE_ID = "exterior-study"

# Ordered ENUM domain; every value is a string (see CONTRATO_CATALOGO_3D.md, section 3).
PARAMETERS: dict[str, list[str]] = {
    "forma": ["rectangular", "hexagonal"],
    "capacidad": ["4", "6", "8"],
    "sombrilla": ["ninguna", "abierta", "cerrada"],
    "acabado": ["madera", "acero"],
}

# Numeric (continuous) parameters, in centimetres: (min, max, step). They are OPTIONAL. When absent,
# the dimension is derived from `capacidad` (the original behaviour). When present, they override the
# table dimensions so the user gets a model at the exact size requested.
#   - `largo`: table length (X). Only meaningful for the rectangular table.
#   - `ancho`: table width (Y).
NUMERIC_PARAMETERS: dict[str, tuple[float, float, float]] = {
    "largo": (120.0, 300.0, 1.0),
    "ancho": (90.0, 200.0, 1.0),
}


def combinations() -> list[dict[str, str]]:
    """All 36 ENUM combinations, first parameter varying slowest.

    The numeric parameters (largo, ancho) are not enumerated: they are continuous. The catalogue of
    pre-generated combinations stays on the ENUM domain; the numeric sizes are for on-demand builds.
    """
    names = list(PARAMETERS)
    return [dict(zip(names, values, strict=True)) for values in itertools.product(*PARAMETERS.values())]


def _validate_numeric(name: str, raw: str) -> float:
    low, high, step = NUMERIC_PARAMETERS[name]
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{name!r} must be a number in cm, got {raw!r}") from None
    if not low <= value <= high:
        raise ValueError(f"{name!r} must be between {low:g} and {high:g} cm, got {value:g}")
    # Must sit on the min + k*step grid (tolerant to float noise).
    k = round((value - low) / step)
    if abs(low + k * step - value) > 1e-6:
        raise ValueError(f"{name!r} must be {low:g} plus a multiple of {step:g} cm, got {value:g}")
    return value


def validate(params: dict[str, str]) -> None:
    """Raise ValueError unless params holds the ENUM names with declared values.

    Numeric parameters (largo, ancho) are optional; when present they are range/step checked.
    """
    enum_keys = set(params) & set(PARAMETERS)
    numeric_keys = set(params) & set(NUMERIC_PARAMETERS)
    extra = set(params) - set(PARAMETERS) - set(NUMERIC_PARAMETERS)
    if extra:
        raise ValueError(f"unknown parameters: {sorted(extra)}")
    if enum_keys != set(PARAMETERS):
        raise ValueError(f"parameters must include exactly {sorted(PARAMETERS)}, got {sorted(params)}")
    for name, allowed in PARAMETERS.items():
        if params[name] not in allowed:
            raise ValueError(f"invalid value {params[name]!r} for {name!r}; allowed: {allowed}")
    for name in numeric_keys:
        _validate_numeric(name, params[name])


def numeric_value(params: dict[str, str], name: str) -> float | None:
    """The validated numeric value in cm, or None when the parameter was not given."""
    if name not in params:
        return None
    return _validate_numeric(name, params[name])


def key(params: dict[str, str]) -> str:
    """ENUM key `<forma>-<capacidad>-<sombrilla>-<acabado>`, e.g. `rectangular-6-abierta-madera`.

    When numeric sizes are given they are appended so the key stays unique per model, e.g.
    `rectangular-6-abierta-madera-l200-a120`. Decimals use `p` instead of `.` to keep [a-z0-9-].
    """
    validate(params)
    base = "-".join(params[name] for name in PARAMETERS)
    suffix = ""
    for short, name in (("l", "largo"), ("a", "ancho")):
        value = numeric_value(params, name)
        if value is not None:
            suffix += f"-{short}{f'{value:g}'.replace('.', 'p')}"
    return base + suffix
