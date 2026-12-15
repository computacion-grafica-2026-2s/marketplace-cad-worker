from __future__ import annotations

import json
from pathlib import Path

import pytest

from catalog_builder.check import verify_catalog
from catalog_builder.glb import write_glb
from catalog_builder.groups.base import BuildError, BuiltModel, Combination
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


def _break_demo_build(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every demo combination fail to build, to exercise the pipeline's error handling without
    depending on source files (cajas_musicales no longer reads STEP)."""
    from catalog_builder.groups.demo import DemoGroup

    def boom(self: DemoGroup, combination: Combination) -> BuiltModel:
        raise BuildError(f"forced failure for {combination.key}")

    monkeypatch.setattr(DemoGroup, "build", boom)


def test_failed_combination_writes_no_manifest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _break_demo_build(monkeypatch)
    report = build_catalog(["demo"], tmp_path, {}, VERSION, log=lambda _: None)
    assert len(report.errors) == 2  # the demo group has two combinations, both forced to fail
    assert not (tmp_path / "catalog" / "current.json").exists()
    assert not (tmp_path / "catalog" / VERSION / "manifest.json").exists()


@pytest.mark.usefixtures("needs_u3d")
def test_cajas_musicales_end_to_end(tmp_path: Path) -> None:
    """One real music-box combination through the whole pipeline (parametric, no source files)."""
    report = build_catalog(["cajas_musicales"], tmp_path, {}, VERSION, log=lambda _: None)
    assert not report.errors, report.errors
    assert len(report.entries) == 15
    entry = next(e for e in report.entries if e.key == "llamas-grande")
    assert entry.parameters == {"diseno": "llamas", "tamano": "grande"}
    assert [n for n, _ in entry.parts] == ["Caja", "Tapa_electronica", "Tapa_bisagra", "Pasador"]
    assert dict(entry.parts)["Tapa_bisagra"] == "Tapa con bisagra"
    assert verify_catalog(tmp_path).ok


@pytest.mark.usefixtures("needs_u3d")
def test_a_failed_build_removes_the_stale_pointer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ok = build_catalog(["demo"], tmp_path, {}, VERSION, tolerance=0.5, log=lambda _: None)
    assert not ok.errors
    pointer = tmp_path / "catalog" / "current.json"
    assert pointer.is_file()
    _break_demo_build(monkeypatch)
    failed = build_catalog(["demo"], tmp_path, {}, VERSION, log=lambda _: None)
    assert failed.errors
    assert not pointer.exists()  # `upload --out` cannot publish the previous version by mistake


@pytest.mark.usefixtures("needs_u3d")
def test_parallel_build_matches_the_sequential_one(tmp_path: Path) -> None:
    seq, par = tmp_path / "seq", tmp_path / "par"
    a = build_catalog(["demo"], seq, {}, VERSION, tolerance=0.5, jobs=1, log=lambda _: None)
    b = build_catalog(["demo"], par, {}, VERSION, tolerance=0.5, jobs=2, log=lambda _: None)
    assert not a.errors, a.errors
    assert not b.errors, b.errors
    assert sorted(e.key for e in b.entries) == ["caja", "cilindro"]
    man_a = json.loads((seq / "catalog" / VERSION / "manifest.json").read_text())
    man_b = json.loads((par / "catalog" / VERSION / "manifest.json").read_text())
    assert [(m["key"], m["triangles"], m["parts"]) for m in man_a["models"]] == [
        (m["key"], m["triangles"], m["parts"]) for m in man_b["models"]
    ]
    assert verify_catalog(par).ok


def test_a_failing_combination_in_a_parallel_build_is_reported(tmp_path: Path) -> None:
    # A monkeypatch would not reach the spawned workers (jobs=2 uses spawned processes), so force a real
    # failure inside each worker: put a FILE where the version folder should be, so build_one's mkdir of
    # catalog/<version>/demo/ raises. The top-level pointer (catalog/current.json) is unaffected. This
    # checks that worker errors are collected and that no pointer is written.
    (tmp_path / "catalog").mkdir()
    (tmp_path / "catalog" / VERSION).write_text("not a directory")
    report = build_catalog(["demo"], tmp_path, {}, VERSION, jobs=2, log=lambda _: None)
    assert len(report.errors) == 2  # both demo combinations fail in their worker
    assert not (tmp_path / "catalog" / "current.json").exists()


def test_glb_alone_is_deterministic(tmp_path: Path) -> None:
    a, b = tmp_path / "a.glb", tmp_path / "b.glb"
    write_glb(two_part_model(), a)
    write_glb(two_part_model(), b)
    assert a.read_bytes() == b.read_bytes()
