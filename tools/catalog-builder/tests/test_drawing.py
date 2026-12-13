"""Technical drawing sheets (plano general, lista de piezas, despiece) of the catalogue PDF."""

from __future__ import annotations

from pathlib import Path

import pytest
from pypdf import PdfReader

from catalog_builder.drawing import (
    PT_PER_MM,
    STANDARD_SCALES,
    choose_scale,
    detail_axes,
    fit_text,
    fmt_mm,
    fmt_ratio,
    overall_size,
    part_rows,
    sheet_info,
    text_width,
)
from catalog_builder.groups import create_group, group_names
from catalog_builder.mesh import Model
from catalog_builder.pdf import DocText, build_pdf, png_to_jpeg
from catalog_builder.pipeline import technical_drawing
from catalog_builder.render import render_ortho_png, render_png
from catalog_builder.u3d import write_u3d
from catalog_builder.verify import verify
from catalog_builder.views import ORTHO_FRONT, VIEWS

from .conftest import cube_part, two_part_model

LABELS = {"Base": "Base del modelo", "Tapa": "Tapa", "Perilla": "Perilla"}


def legs_model() -> Model:
    """A 10 mm top cube and four identical 10 mm legs with indexed names and position labels."""
    parts = [cube_part("Tablero", (0.4, 0.3, 0.2, 1.0))]
    parts += [cube_part(f"Pata_{i}", (0.1, 0.1, 0.1, 1.0), group="Mesa", shift=20 * i) for i in range(1, 5)]
    return Model(name="Mesa_Prueba", parts=parts)


def test_millimetres_are_written_with_a_decimal_comma_and_no_trailing_zero() -> None:
    assert [fmt_mm(v) for v in (1200, 1200.0, 11.94, 0.05, 3085.21)] == [
        "1200",
        "1200",
        "11,9",
        "0,1",
        "3085,2",
    ]
    assert fmt_ratio(20) == "1:20" and fmt_ratio(2.5) == "1:2,5" and fmt_ratio(0.5) == "2:1"


def test_text_width_and_truncation() -> None:
    assert text_width("ii", 10) < text_width("MM", 10)
    assert text_width("Cajón", 10) == text_width("Cajon", 10)
    short = fit_text("Larguero lateral izquierdo del escritorio", 8, 60)
    assert short.endswith("…") and text_width(short, 8) <= 60


def test_identical_parts_are_counted_in_one_row_with_a_shared_label() -> None:
    labels = {
        "Tablero": "Tablero de la mesa",
        "Pata_1": "Pata delantera izquierda de la mesa",
        "Pata_2": "Pata delantera derecha de la mesa",
        "Pata_3": "Pata trasera izquierda de la mesa",
        "Pata_4": "Pata trasera derecha de la mesa",
    }
    rows = part_rows(legs_model(), labels)
    assert [(r.label, r.quantity, r.group) for r in rows] == [
        ("Tablero de la mesa", 1, ""),
        ("Pata de la mesa", 4, "Mesa"),
    ]
    assert rows[1].codes == ("Pata_1", "Pata_2", "Pata_3", "Pata_4")
    assert rows[1].size_mm == (10.0, 10.0, 10.0)


def test_parts_of_different_size_are_not_merged() -> None:
    small = cube_part("Tornillo_1", (0.5, 0.5, 0.5, 1.0))
    big = cube_part("Tornillo_2", (0.5, 0.5, 0.5, 1.0))
    big.vertices = big.vertices * 2
    rows = part_rows(Model("x", [small, big]), {})
    assert [r.quantity for r in rows] == [1, 1]


def test_overall_size_and_a_standard_scale_that_fits_a4() -> None:
    model = two_part_model()  # cubes of 10 mm at 0, 20 and 40 along the diagonal: 50 mm per axis
    assert overall_size(model) == (50.0, 50.0, 50.0)
    n = choose_scale(model)
    assert n in STANDARD_SCALES and n == 1  # small enough for 1:1
    big = Model("big", [cube_part("A", (1, 1, 1, 1))])
    big.parts[0].vertices = big.parts[0].vertices * 300  # 3 m cube
    n_big = choose_scale(big)
    assert n_big in STANDARD_SCALES and (3000 * 2 * PT_PER_MM / n_big) < 760


def test_the_detail_view_looks_along_the_thinnest_axis() -> None:
    assert detail_axes((600, 400, 25)) == ("top", (0, 1, 2))  # board: seen from above
    assert detail_axes((50, 50, 715))[0] == "front"  # leg: X and Z, Y last (ties keep the higher axis)
    assert detail_axes((25, 505, 80)) == ("left", (1, 2, 0))  # side rail: seen from the side


@pytest.mark.parametrize("name", [n for n in group_names() if n != "demo"])
def test_every_production_group_labels_all_its_parameters_and_options(name: str) -> None:
    group = create_group(name)
    combos = group.combinations()
    assert getattr(group, "product_name", "")
    for combo in combos:
        info = sheet_info(group, combo.params, combo.key)
        raw = set(combo.params) | set(combo.params.values())
        assert all(label not in raw for label, _value in info.configuration), (name, info.configuration)
        assert all(value not in raw for _label, value in info.configuration), (name, info.configuration)


def test_sheet_info_falls_back_to_raw_values() -> None:
    info = sheet_info(object(), {"forma": "caja"}, "caja", version="v", date="2026-12-13")
    assert info.configuration == (("forma", "caja"),)
    assert info.product_name == "caja" and info.date == "2026-12-13"


def test_orthographic_pixels_map_exactly_to_millimetres(tmp_path: Path) -> None:
    model = two_part_model()
    image = render_ortho_png(model, ORTHO_FRONT, tmp_path / "f.png", mm_per_px=0.25, margin_mm=1.0)
    assert image.mm_per_px == 0.25
    assert image.width_px == round(52 / 0.25) and image.height_px == round(52 / 0.25)
    assert image.u_range[1] - image.u_range[0] == pytest.approx(image.width_px * 0.25)
    assert image.u_range[0] == pytest.approx(-1.0) and image.v_range[0] == pytest.approx(-1.0)


@pytest.mark.usefixtures("needs_u3d")
def test_the_pdf_starts_with_the_drawing_and_ends_with_the_3d_model(tmp_path: Path) -> None:
    model = two_part_model()
    group = create_group("demo")
    info = sheet_info(group, {"forma": "caja"}, "caja", version="20261208T153000Z-abc1234", date="2026-12-08")
    u3d = write_u3d(model, tmp_path / "m.u3d", tmp_path)
    png = render_png(model, VIEWS[0], tmp_path / "p.png", size=(400, 300))
    jpg = png_to_jpeg(png, tmp_path / "p.jpg")
    drawing = technical_drawing(model, info, LABELS, png, tmp_path)
    pdf = build_pdf(model, u3d, jpg, tmp_path / "m.pdf", DocText("Modelo 3D: Demo"), drawing)

    report = verify(
        pdf, expected_parts=["Base", "Tapa", "Perilla"], expected_triangles=36, expect_drawing=True
    )
    assert report["ok"], report["checks"]
    reader = PdfReader(str(pdf))
    pages = [p.extract_text() or "" for p in reader.pages]
    assert len(pages) == 4  # general sheet, parts list, one detail sheet, 3D page
    assert report["page_3d"] == 4
    general = pages[0]
    for text in ("Plano general", "Modelo de demostración", "Forma:", "Caja", "1:1", "Primer diedro", "50"):
        assert text in general, text
    assert "Hoja 1 de 4" in general.replace("\n", " ")
    assert "Lista de piezas" in pages[1] and "Base del modelo" in pages[1] and "Total: 3 piezas" in pages[1]
    assert "Despiece" in pages[2] and "Base del modelo" in pages[2] and "Escala" in pages[2]
    assert "Hoja 4 de 4" in pages[3]


@pytest.mark.usefixtures("needs_u3d")
def test_the_verifier_refuses_a_pdf_without_the_drawing_when_it_is_expected(tmp_path: Path) -> None:
    model = two_part_model()
    u3d = write_u3d(model, tmp_path / "m.u3d", tmp_path)
    jpg = png_to_jpeg(render_png(model, VIEWS[0], tmp_path / "p.png", size=(200, 150)), tmp_path / "p.jpg")
    pdf = build_pdf(model, u3d, jpg, tmp_path / "m.pdf", DocText("x"))
    assert verify(pdf)["ok"]  # the old layout is still valid on its own
    report = verify(pdf, expect_drawing=True)
    assert not report["ok"]
    assert not report["checks"]["drawing_general_sheet"]
    assert not report["checks"]["drawing_parts_list"]
