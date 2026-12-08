"""Catalogue identity: group, template, parameter domain, labels, combinations and keys."""

from __future__ import annotations

import itertools

GROUP = "muebles_interior"
TEMPLATE_ID = "interior-study"

# Ordered domain; every value is a string (see CONTRATO_CATALOGO_3D.md, section 3).
# `ancho` is the desk width in centimetres.
PARAMETERS: dict[str, list[str]] = {
    "ancho": ["120", "140", "160"],
    "cajon": ["sin", "con"],
    "acabado": ["roble", "nogal", "blanco"],
}

# Spanish label of each parameter (for the seed and the UI).
PARAMETER_LABELS: dict[str, str] = {
    "ancho": "Ancho del escritorio",
    "cajon": "Cajón",
    "acabado": "Acabado",
}

# Spanish label of each option, per parameter.
OPTION_LABELS: dict[str, dict[str, str]] = {
    "ancho": {"120": "120 cm", "140": "140 cm", "160": "160 cm"},
    "cajon": {"sin": "Sin cajón", "con": "Con cajón"},
    "acabado": {"roble": "Roble", "nogal": "Nogal", "blanco": "Blanco"},
}


def combinations() -> list[dict[str, str]]:
    """All 18 combinations, first parameter varying slowest."""
    names = list(PARAMETERS)
    return [dict(zip(names, values, strict=True)) for values in itertools.product(*PARAMETERS.values())]


def validate(params: dict[str, str]) -> None:
    """Raise ValueError unless params is a dict with exactly the declared names and declared string values."""
    if not isinstance(params, dict):
        raise ValueError(f"parameters must be a dict, got {type(params).__name__}")
    if set(params) != set(PARAMETERS):
        missing = sorted(set(PARAMETERS) - set(params))
        extra = sorted(set(params) - set(PARAMETERS))
        raise ValueError(
            f"parameters must be exactly {sorted(PARAMETERS)}; missing {missing}, unexpected {extra}"
        )
    for name, allowed in PARAMETERS.items():
        value = params[name]
        if not isinstance(value, str):
            raise ValueError(f"value of {name!r} must be a string, got {type(value).__name__}: {value!r}")
        if value not in allowed:
            raise ValueError(f"invalid value {value!r} for {name!r}; allowed: {allowed}")


def key(params: dict[str, str]) -> str:
    """`<ancho>-<cajon>-<acabado>`, e.g. `140-con-roble`."""
    validate(params)
    return "-".join(params[name] for name in PARAMETERS)
