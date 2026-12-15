"""Generator of the `muebles_interior` group. Importing this package builds nothing."""

from .assembly import build
from .catalog import (
    DEFAULT_ANCHO,
    DEFAULT_LARGO,
    GROUP,
    NUMERIC_PARAMETERS,
    OPTION_LABELS,
    PARAMETER_LABELS,
    PARAMETERS,
    TEMPLATE_ID,
    combinations,
    key,
    numeric_value,
)

__all__ = [
    "DEFAULT_ANCHO",
    "DEFAULT_LARGO",
    "GROUP",
    "NUMERIC_PARAMETERS",
    "OPTION_LABELS",
    "PARAMETERS",
    "PARAMETER_LABELS",
    "TEMPLATE_ID",
    "build",
    "combinations",
    "key",
    "numeric_value",
]
