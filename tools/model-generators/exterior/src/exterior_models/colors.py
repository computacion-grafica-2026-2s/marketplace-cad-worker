"""RGB approximations of the Inventor appearances used by the macro (`AplicarApariencia`).

The macro refers to the Autodesk Appearance Library by name. Without Inventor the real values
cannot be read, so these are visual estimates (0-1 floats) documented in the README.
"""

from __future__ import annotations

from build123d import Color

# Inventor appearance name -> estimated RGB.
BLACK = (0.10, 0.10, 0.11)  # "Black" (base plates, columns, umbrella metal parts)
STEEL_SATIN = (0.66, 0.68, 0.70)  # "Steel - Satin" (screws; table top and seats if acabado=acero)
OAK = (0.72, 0.53, 0.32)  # "Oak" (table top and seats if acabado=madera)
FABRIC = (0.93, 0.93, 0.89)  # first match of the fabric candidate list: "Fabric - White"


def color(rgb: tuple[float, float, float]) -> Color:
    return Color(*rgb)


def finish_rgb(acabado: str) -> tuple[float, float, float]:
    """Colour of table top and seats for the chosen finish."""
    return OAK if acabado == "madera" else STEEL_SATIN
