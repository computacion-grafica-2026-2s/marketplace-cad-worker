from __future__ import annotations

import json
from pathlib import Path

import pytest

from catalog_builder.check import verify_catalog
from catalog_builder.glb import write_glb
from catalog_builder.manifest import validate_manifest
from catalog_builder.pdf import DocText, build_pdf, png_to_jpeg
from catalog_builder.pipeline import build_catalog
from catalog_builder.render import render_png
from catalog_builder.u3d import write_u3d
from catalog_builder.verify import verify
from catalog_builder.views import VIEWS

from .conftest import two_part_model

VERSION = "20261208T153000Z-abc1234"


@pytest.mark.usefixtures("needs_u3d")
def test_pdf_u3d_with_four_views_and_poster_passes_the_verifier(tmp_path: Path) -> None:
    model = two_part_model()
    u3d = write_u3d(model, tmp_path / "m.u3d", tmp_path)
    png = render_png(model, VIEWS[0], tmp_path / "p.png", size=(400, 300))
    jpg = png_to_jpeg(png, tmp_path / "p.jpg")
    pdf = build_pdf(model, u3d, jpg, tmp_path / "m.pdf", DocText("Modelo prueba"))
    report = verify(pdf, expected_parts=["Base", "Tapa", "Perilla"], expected_triangles=36)
    assert report["ok"], report["checks"]
    assert report["views"] == ["Isometrica", "Frontal", "Superior", "Lateral"]
    assert report["u3d"]["groups"] == ["Modelo_Prueba", "Conjunto"]
    assert "Tapa <- Conjunto" in report["u3d"]["models"]
    assert report["u3d"]["materials"]["M_Tapa"]["diffuse"] == pytest.approx([0.9, 0.1, 0.1], abs=1e-3)
    assert report["activation"]["/A"] == "/PO"


@pytest.mark.usefixtures("needs_u3d")
def test_verifier_detects_wrong_expectations(tmp_path: Path) -> None:
    model = two_part_model()
    u3d = write_u3d(model, tmp_path / "m.u3d", tmp_path)
    jpg = png_to_jpeg(render_png(model, VIEWS[0], tmp_path / "p.png", size=(200, 150)), tmp_path / "p.jpg")
    pdf = build_pdf(model, u3d, jpg, tmp_path / "m.pdf", DocText("x"))
    report = verify(pdf, expected_parts=["Base"], expected_triangles=1)
    assert not report["ok"]
    assert not report["checks"]["u3d_parts_match_expected"]
    assert not report["checks"]["u3d_faces_match_expected"]
    assert not verify(pdf, max_bytes=100)["checks"]["size_under_limit"]


@pytest.mark.usefixtures("needs_u3d")
def test_build_demo_end_to_end_then_verify(tmp_path: Path) -> None:
    messages: list[str] = []
    report = build_catalog(["demo"], tmp_path, {}, VERSION, tolerance=0.5, log=messages.append)
    assert not report.errors, report.errors
    assert [e.key for e in report.entries] == ["caja", "cilindro"]
    manifest = json.loads((tmp_path / "catalog" / VERSION / "manifest.json").read_text())
    validate_manifest(manifest)
    assert {m["template_id"] for m in manifest["models"]} == {"demo-template"}
    assert json.loads((tmp_path / "catalog" / "current.json").read_text())["version"] == VERSION
    result = verify_catalog(tmp_path)
    assert result.ok, result.problems
    assert result.models == 2

    # tampering with a file after the build is detected by `verify`
    glb = tmp_path / manifest["models"][0]["glb"]["path"]
    glb.write_bytes(glb.read_bytes() + b"\0")
    assert any("glb size differs" in p for p in verify_catalog(tmp_path).problems)


@pytest.mark.usefixtures("needs_u3d")
def test_failed_combination_writes_no_manifest(tmp_path: Path) -> None:
    report = build_catalog(["cajas_musicales"], tmp_path, {"cajas_musicales": tmp_path / "empty"}, VERSION)
    assert len(report.errors) == 15
    assert not (tmp_path / "catalog" / "current.json").exists()
    assert not (tmp_path / "catalog" / VERSION / "manifest.json").exists()


@pytest.mark.usefixtures("needs_u3d")
def test_cajas_musicales_end_to_end_with_tiny_steps(tmp_path: Path, tiny_sources: Path) -> None:
    messages: list[str] = []
    report = build_catalog(
        ["cajas_musicales"],
        tmp_path,
        {"cajas_musicales": tiny_sources},
        VERSION,
        tolerance=1.0,
        log=messages.append,
    )
    assert not report.errors, report.errors
    assert len(report.entries) == 15
    entry = next(e for e in report.entries if e.key == "llamas-grande")
    assert entry.parameters == {"diseno": "llamas", "tamano": "grande"}
    assert [n for n, _ in entry.parts] == ["Caja", "Tapa_electronica", "Tapa_bisagra", "Pasador"]
    assert dict(entry.parts)["Tapa_bisagra"] == "Tapa con bisagra"
    assert verify_catalog(tmp_path).ok


def test_glb_alone_is_deterministic(tmp_path: Path) -> None:
    a, b = tmp_path / "a.glb", tmp_path / "b.glb"
    write_glb(two_part_model(), a)
    write_glb(two_part_model(), b)
    assert a.read_bytes() == b.read_bytes()
