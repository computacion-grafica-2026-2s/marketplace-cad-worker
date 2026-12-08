"""Generator of the `muebles_interior` group. Importing this package builds nothing."""

from .assembly import build
from .catalog import GROUP, OPTION_LABELS, PARAMETER_LABELS, PARAMETERS, TEMPLATE_ID, combinations, key

__all__ = [
    "GROUP",
    "OPTION_LABELS",
    "PARAMETERS",
    "PARAMETER_LABELS",
    "TEMPLATE_ID",
    "build",
    "combinations",
    "key",
]
