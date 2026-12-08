"""Catalogue identity: group, template, parameter domain, combinations and keys."""

from __future__ import annotations

import itertools

GROUP = "muebles_exterior"
TEMPLATE_ID = "exterior-study"

# Ordered domain; every value is a string (see CONTRATO_CATALOGO_3D.md, section 3).
PARAMETERS: dict[str, list[str]] = {
    "forma": ["rectangular", "hexagonal"],
    "capacidad": ["4", "6", "8"],
    "sombrilla": ["ninguna", "abierta", "cerrada"],
    "acabado": ["madera", "acero"],
}


def combinations() -> list[dict[str, str]]:
    """All 36 combinations, first parameter varying slowest."""
    names = list(PARAMETERS)
    return [dict(zip(names, values, strict=True)) for values in itertools.product(*PARAMETERS.values())]


def validate(params: dict[str, str]) -> None:
    """Raise ValueError unless params holds exactly the declared names with declared values."""
    if set(params) != set(PARAMETERS):
        raise ValueError(f"parameters must be exactly {sorted(PARAMETERS)}, got {sorted(params)}")
    for name, allowed in PARAMETERS.items():
        if params[name] not in allowed:
            raise ValueError(f"invalid value {params[name]!r} for {name!r}; allowed: {allowed}")


def key(params: dict[str, str]) -> str:
    """`<forma>-<capacidad>-<sombrilla>-<acabado>`, e.g. `rectangular-6-abierta-madera`."""
    validate(params)
    return "-".join(params[name] for name in PARAMETERS)
