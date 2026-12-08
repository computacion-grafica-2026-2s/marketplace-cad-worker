"""Checks of the 36 combinations against values computed by hand from MacroMuebleYPlanos.txt."""

from __future__ import annotations

import math
import re

import pytest
from build123d import Shape

from exterior_models.tree import leaves, walk

NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")
TOL = 0.05  # mm


def _find(root: Shape, name: str) -> Shape:
    matches = [n for _, n in walk(root) if n.label == name]
    assert len(matches) == 1, name
    return matches[0]


def _expected_counts(forma: str, cap: int, umbrella: bool) -> dict[str, int]:
    """Hand calculation from the VBA (lines 60-110 for bolt patterns, 417-421 for counts).

    Hexagonal: NumTornMesa = 6, seats = Capacidad stools, NumTornSilla = 4.
        leaves = Base_Mesa + Tablero_Mesa (2) + 6 table screws + cap * (base + seat + 4 screws).
    Rectangular: seats = 2 benches, NumTornSilla = 8, NumTornMesa = 6 if cap == 8 else 4.
        leaves = 2 + table screws + 2 * (base + seat + 8 screws).
    Umbrella: mast + slider + 8 ribs + 8 stretchers + 8 panels = 26 leaves.
    TotalTornillos = NumTornMesa + CantAsientos * NumTornSilla.
    """
    if forma == "hexagonal":
        table_screws, seats, seat_screws = 6, cap, 4
    else:
        table_screws, seats, seat_screws = (6 if cap == 8 else 4), 2, 8
    screws = table_screws + seats * seat_screws
    leaves_n = 2 + table_screws + seats * (2 + seat_screws) + (26 if umbrella else 0)
    return {"screws": screws, "seats": seats, "leaves": leaves_n}


def test_builds_valid_solids(built) -> None:
    for k, b in built.items():
        for leaf in leaves(b.root):
            assert leaf.is_valid, f"{k}/{leaf.label}"
            assert leaf.volume > 0, f"{k}/{leaf.label}"
            assert leaf.solids(), f"{k}/{leaf.label}"


def test_names_hierarchy_colors_and_labels(built) -> None:
    for k, b in built.items():
        names = [n.label for _, n in walk(b.root)]
        assert len(names) == len(set(names)), f"duplicate names in {k}"
        assert all(NAME_RE.match(n) for n in names), k
        assert max(d for d, _ in walk(b.root)) <= 2, k
        for leaf in leaves(b.root):
            assert leaf.color is not None, f"{k}/{leaf.label} has no colour"
        assert set(b.labels) == set(names), k
        assert all(isinstance(v, str) and v for v in b.labels.values())
    assert built["hexagonal-6-ninguna-madera"].labels["Base_Mesa"] == "Base de la mesa"


def test_part_and_screw_counts(built) -> None:
    for k, b in built.items():
        p = b.params
        exp = _expected_counts(p["forma"], int(p["capacidad"]), p["sombrilla"] != "ninguna")
        all_leaves = list(leaves(b.root))
        assert len(all_leaves) == exp["leaves"], k
        screws = [x for x in all_leaves if x.label.startswith("Tornillo_M10")]
        assert len(screws) == exp["screws"], k
        prefix = "Taburete_" if p["forma"] == "hexagonal" else "Banca_"
        groups = [n for d, n in walk(b.root) if d == 1 and n.label.startswith(prefix)]
        assert len(groups) == exp["seats"], k
        has_umbrella = any(n.label == "Sombrilla" for d, n in walk(b.root) if d == 1)
        assert has_umbrella == (p["sombrilla"] != "ninguna"), k


def test_heights(built) -> None:
    for k, b in built.items():
        top = _find(b.root, "Tablero_Mesa").bounding_box()
        assert top.max.Z == pytest.approx(750.0, abs=TOL), k
        assert top.min.Z == pytest.approx(710.0, abs=TOL), k  # 40 mm thick
        assert top.size.Z == pytest.approx(40.0, abs=TOL), k
        prefix = "Asiento_Taburete_" if b.params["forma"] == "hexagonal" else "Asiento_Banca_"
        seats = [n for _, n in walk(b.root) if n.label.startswith(prefix)]
        assert seats, k
        for s in seats:
            bb = s.bounding_box()
            assert bb.max.Z == pytest.approx(450.0, abs=TOL), k
            assert bb.size.Z == pytest.approx(30.0, abs=TOL), k
        assert _find(b.root, "Base_Mesa").bounding_box().min.Z == pytest.approx(0.0, abs=TOL)


def test_table_top_dimensions(built) -> None:
    length = {"4": 1200.0, "6": 1800.0, "8": 2400.0}
    radius = {"4": 750.0, "6": 950.0, "8": 1150.0}
    for k, b in built.items():
        bb = _find(b.root, "Tablero_Mesa").bounding_box()
        cap = b.params["capacidad"]
        if b.params["forma"] == "rectangular":
            assert bb.size.X == pytest.approx(length[cap], abs=TOL), k
            assert bb.size.Y == pytest.approx(900.0, abs=TOL), k
        else:
            # Vertices on +-X (DibujarHexagono starts at angle 0): width 2R, depth R*sqrt(3).
            assert bb.size.X == pytest.approx(2 * radius[cap], abs=TOL), k
            assert bb.size.Y == pytest.approx(radius[cap] * math.sqrt(3), abs=TOL), k


def test_seat_layout(built) -> None:
    for k, b in built.items():
        cap = int(b.params["capacidad"])
        if b.params["forma"] == "rectangular":
            length = {4: 1200.0, 6: 1800.0, 8: 2400.0}[cap]
            ys = sorted(_find(b.root, f"Asiento_Banca_{n}").bounding_box().center().Y for n in (1, 2))
            assert ys == pytest.approx([-700.0, 700.0], abs=TOL), k  # 45 + 25 cm from the axis
            bb = _find(b.root, "Asiento_Banca_1").bounding_box()
            assert bb.size.X == pytest.approx(length, abs=TOL), k
            assert bb.size.Y == pytest.approx(300.0, abs=TOL), k
        else:
            radius = {4: 750.0, 6: 950.0, 8: 1150.0}[cap] + 240.0
            for n in range(1, cap + 1):
                c = _find(b.root, f"Asiento_Taburete_{n}").bounding_box().center()
                assert math.hypot(c.X, c.Y) == pytest.approx(radius, abs=0.5), k
                ang = math.degrees(math.atan2(c.Y, c.X)) % 360
                assert ang == pytest.approx((30 + (n - 1) * 360 / cap) % 360, abs=0.1), k


def test_umbrella_hole_only_with_umbrella(built) -> None:
    pi_hole = math.pi * 25.0**2 * 40.0
    for k, b in built.items():
        top = _find(b.root, "Tablero_Mesa")
        twin_key = k.replace("-abierta-", "-ninguna-").replace("-cerrada-", "-ninguna-")
        if b.params["sombrilla"] == "ninguna":
            continue
        no_umbrella = _find(built[twin_key].root, "Tablero_Mesa")
        assert no_umbrella.volume - top.volume == pytest.approx(pi_hole, rel=1e-3), k


def test_umbrella_frames(built) -> None:
    """Guard against rotated ribs/panels: positions of the rib tips and panel centroids."""
    for k, b in built.items():
        state = b.params["sombrilla"]
        if state == "ninguna":
            continue
        theta = math.radians(72 if state == "abierta" else 2)
        mast = _find(b.root, "Sombrilla_Mastil").bounding_box()
        assert mast.max.Z == pytest.approx(2480.0, abs=TOL), k  # 240 + 3 + 5 cm
        for n in range(1, 9):
            fi = (n - 1) * math.pi / 4
            rib = _find(b.root, f"Sombrilla_Varilla_{n}").bounding_box()
            # Tip cap ends 25 mm beyond the 1450 mm rib, along the rib axis.
            tip_r = 42 + 1450 * math.sin(theta)
            tip_z = 2400 - 1450 * math.cos(theta)
            cx, cy = tip_r * math.cos(fi), tip_r * math.sin(fi)
            assert rib.min.Z < tip_z + 30 and rib.min.Z > tip_z - 60, k
            assert (cx - 40 <= rib.max.X + 1e-6 and rib.min.X <= cx + 40) or abs(cx) < 40, k
            assert (cy - 40 <= rib.max.Y + 1e-6 and rib.min.Y <= cy + 40) or abs(cy) < 40, k
            # Panel n sits between rib n and rib n+1 (22.5 deg further), below the hub.
            c = _find(b.root, f"Sombrilla_Panel_{n}").center()  # centre of mass
            ang = math.degrees(math.atan2(c.Y, c.X)) % 360
            assert ang == pytest.approx((n - 1) * 45 + 22.5, abs=1.0), k
            assert c.Z < 2400, k
            assert math.hypot(c.X, c.Y) > 42, k
        # The stretcher ends on the rib at 600 mm from the pivot.
        s_corr = 600 * math.cos(theta) + math.sqrt(700**2 - (600 * math.sin(theta)) ** 2)
        slider = _find(b.root, "Sombrilla_Corredera").bounding_box()
        assert slider.center().Z == pytest.approx(2400 - s_corr, abs=0.1), k
        if state == "abierta":
            assert max(_find(b.root, f"Sombrilla_Panel_{n}").bounding_box().max.X for n in range(1, 9)) > 1300
        else:
            assert max(_find(b.root, f"Sombrilla_Panel_{n}").bounding_box().size.X for n in range(1, 9)) < 100


def test_finish_changes_only_top_and_seats(built) -> None:
    wood = built["rectangular-6-ninguna-madera"].root
    steel = built["rectangular-6-ninguna-acero"].root
    changed = {
        a.label
        for a, b in zip(leaves(wood), leaves(steel), strict=True)
        if a.color is not None and b.color is not None and tuple(a.color) != tuple(b.color)
    }
    assert changed == {"Tablero_Mesa", "Asiento_Banca_1", "Asiento_Banca_2"}
