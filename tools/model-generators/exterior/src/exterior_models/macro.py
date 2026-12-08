"""Constants and per-combination layout taken from `MacroMuebleYPlanos.txt` (all lengths in cm)."""

from __future__ import annotations

import math
from dataclasses import dataclass

# Table / seat constants (macro `GenerarEnsamblajeTotalAtornillado`).
TABLE_HEIGHT = 75.0
TOP_THICKNESS = 4.0
TABLE_PLATE_THICKNESS = 0.8
SEAT_HEIGHT = 45.0
SEAT_THICKNESS = 3.0
SEAT_PLATE_THICKNESS = 0.6
SCREW_RADIUS = 0.5  # M10
SCREW_LENGTH = 2.8
SCREW_HEAD_RADIUS = 0.95  # hexagon circumradius
SCREW_HEAD_HEIGHT = 0.7
TABLE_WIDTH = 90.0  # rectangular table
UMBRELLA_HOLE_RADIUS = 2.5

Point = tuple[float, float]


@dataclass(frozen=True)
class Layout:
    """Everything the macro derives from (forma, capacidad, sombrilla)."""

    hexagonal: bool
    capacity: int
    hex_radius: float  # 0 for rectangular
    table_length: float  # 0 for hexagonal
    table_bolts: tuple[Point, ...]
    seat_bolts: tuple[Point, ...]
    plate_half_length: float  # rectangular table plate half length (x)
    seat_count: int  # stools (hex) or benches (rect)
    umbrella_hole: bool

    @property
    def z_table_plate(self) -> float:
        return TABLE_HEIGHT - TOP_THICKNESS - TABLE_PLATE_THICKNESS

    @property
    def z_top(self) -> float:
        return TABLE_HEIGHT - TOP_THICKNESS

    @property
    def z_seat(self) -> float:
        return SEAT_HEIGHT - SEAT_THICKNESS

    @property
    def z_seat_plate(self) -> float:
        return self.z_seat - SEAT_PLATE_THICKNESS

    @property
    def leg_x(self) -> float:
        """Rectangular bench: |x| of each foot (`xPata`)."""
        return self.table_length / 2 - 18

    @property
    def screw_count(self) -> int:
        """Total screws, as the macro computes `TotalTornillos`."""
        return len(self.table_bolts) + self.seat_count * len(self.seat_bolts)


def layout(forma: str, capacidad: str, sombrilla: str) -> Layout:
    cap = int(capacidad)
    hexagonal = forma == "hexagonal"
    if hexagonal:
        radius = {4: 75.0, 6: 95.0, 8: 115.0}[cap]
        length = 0.0
        table_bolts = tuple(
            (14 * math.cos(i * math.pi / 3), 14 * math.sin(i * math.pi / 3)) for i in range(6)
        )
        seat_bolts: tuple[Point, ...] = ((-6, -6), (6, -6), (6, 6), (-6, 6))
        seats = cap
    else:
        radius = 0.0
        length = {4: 120.0, 6: 180.0, 8: 240.0}[cap]
        if cap == 8:
            table_bolts = ((-20, -8), (0, -8), (20, -8), (-20, 8), (0, 8), (20, 8))
        else:
            table_bolts = ((-11, -8), (11, -8), (11, 8), (-11, 8))
        x = length / 2 - 18
        seat_bolts = (
            (-x - 5, -8),
            (-x + 5, -8),
            (-x + 5, 8),
            (-x - 5, 8),
            (x - 5, -8),
            (x + 5, -8),
            (x + 5, 8),
            (x - 5, 8),
        )
        seats = 2
    return Layout(
        hexagonal=hexagonal,
        capacity=cap,
        hex_radius=radius,
        table_length=length,
        table_bolts=table_bolts,
        seat_bolts=seat_bolts,
        plate_half_length=25.0 if cap == 8 else 15.0,
        seat_count=seats,
        umbrella_hole=sombrilla != "ninguna",
    )


def seat_positions(lay: Layout) -> list[Point]:
    """Stool centres (hex: ring at RadioHex+24, first at 30 deg) or bench centres (rect: y = +-70)."""
    if lay.hexagonal:
        dist = lay.hex_radius + 24
        return [
            (
                dist * math.cos(i * 2 * math.pi / lay.capacity + math.pi / 6),
                dist * math.sin(i * 2 * math.pi / lay.capacity + math.pi / 6),
            )
            for i in range(lay.capacity)
        ]
    offset = TABLE_WIDTH / 2 + 25
    return [(0.0, -offset), (0.0, offset)]
