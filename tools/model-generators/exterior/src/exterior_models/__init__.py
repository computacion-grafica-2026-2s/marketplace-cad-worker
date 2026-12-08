"""Generator of the `muebles_exterior` group. Importing this package builds nothing."""

from .assembly import build
from .catalog import GROUP, PARAMETERS, TEMPLATE_ID, combinations, key

__all__ = ["GROUP", "PARAMETERS", "TEMPLATE_ID", "build", "combinations", "key"]
