"""Generator of the `muebles_exterior` group. Importing this package builds nothing."""

from .assembly import build
from .catalog import (
    GROUP,
    NUMERIC_PARAMETERS,
    PARAMETERS,
    TEMPLATE_ID,
    combinations,
    key,
    numeric_value,
)

__all__ = [
    "GROUP",
    "NUMERIC_PARAMETERS",
    "PARAMETERS",
    "TEMPLATE_ID",
    "build",
    "combinations",
    "key",
    "numeric_value",
]
