"""Catalogue identity: group, template, parameter domain, labels, combinations and keys."""

from __future__ import annotations

import itertools

GROUP = "muebles_interior"
TEMPLATE_ID = "interior-study"

# Ordered ENUM domain; every value is a string (see CONTRATO_CATALOGO_3D.md, section 3).
PARAMETERS: dict[str, list[str]] = {
    "cajon": ["sin", "con"],
    "acabado": ["roble", "nogal", "blanco"],
}

# Numeric (continuous) parameters, in centimetres: (min, max, step). They are OPTIONAL. When absent,
# the dimension falls back to its default (the original fixed size). When present, they override the
# desk dimensions so the user gets a model at the exact size requested.
#   - `largo`: desk width (X).
#   - `ancho`: desk depth / fondo (Y).
NUMERIC_PARAMETERS: dict[str, tuple[float, float, float]] = {
    "largo": (80.0, 200.0, 1.0),
    "ancho": (40.0, 100.0, 1.0),
}

# Default size in cm when a numeric parameter is not given (matches the original fixed desk).
DEFAULT_LARGO = 160.0
DEFAULT_ANCHO = 60.0

# Spanish label of each parameter (for the seed and the UI).
PARAMETER_LABELS: dict[str, str] = {
    "largo": "Ancho del escritorio",
    "ancho": "Fondo del escritorio",
    "cajon": "Cajón",
    "acabado": "Acabado",
}

# Spanish label of each ENUM option, per parameter.
OPTION_LABELS: dict[str, dict[str, str]] = {
    "cajon": {"sin": "Sin cajón", "con": "Con cajón"},
    "acabado": {"roble": "Roble", "nogal": "Nogal", "blanco": "Blanco"},
}


def combinations() -> list[dict[str, str]]:
    """All 6 ENUM combinations, first parameter varying slowest.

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
    if not isinstance(params, dict):
        raise ValueError(f"parameters must be a dict, got {type(params).__name__}")
    enum_keys = set(params) & set(PARAMETERS)
    numeric_keys = set(params) & set(NUMERIC_PARAMETERS)
    extra = set(params) - set(PARAMETERS) - set(NUMERIC_PARAMETERS)
    if extra:
        raise ValueError(f"unknown parameters: {sorted(extra)}")
    if enum_keys != set(PARAMETERS):
        missing = sorted(set(PARAMETERS) - set(params))
        raise ValueError(f"parameters must include {sorted(PARAMETERS)}; missing {missing}")
    for name, allowed in PARAMETERS.items():
        value = params[name]
        if not isinstance(value, str):
            raise ValueError(f"value of {name!r} must be a string, got {type(value).__name__}: {value!r}")
        if value not in allowed:
            raise ValueError(f"invalid value {value!r} for {name!r}; allowed: {allowed}")
    for name in numeric_keys:
        _validate_numeric(name, params[name])


def numeric_value(params: dict[str, str], name: str) -> float | None:
    """The validated numeric value in cm, or None when the parameter was not given."""
    if name not in params:
        return None
    return _validate_numeric(name, params[name])


def key(params: dict[str, str]) -> str:
    """ENUM key `<cajon>-<acabado>`, e.g. `con-roble`.

    When numeric sizes are given they are appended so the key stays unique per model, e.g.
    `con-roble-l175-a90`. Decimals use `p` instead of `.` to keep [a-z0-9-].
    """
    validate(params)
    base = "-".join(params[name] for name in PARAMETERS)
    suffix = ""
    for short, name in (("l", "largo"), ("a", "ancho")):
        value = numeric_value(params, name)
        if value is not None:
            suffix += f"-{short}{f'{value:g}'.replace('.', 'p')}"
    return base + suffix
