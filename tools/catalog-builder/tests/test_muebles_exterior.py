"""Adapter of the `muebles_exterior` group: real geometry, end to end (U3D, PDF, GLB, manifest)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from catalog_builder.check import glb_summary, verify_catalog
from catalog_builder.groups import create_group
from catalog_builder.groups.base import BuildError, Combination
from catalog_builder.manifest import ModelEntry, validate_manifest
from catalog_builder.pipeline import MAX_PDF_BYTES, build_one, validate_combinations, write_manifest_files

VERSION = "20261208T153000Z-abc1234"

# One hexagonal table without parasol, and a rectangular one with the parasol open and closed.
CASES = [
    {"forma": "hexagonal", "capacidad": "4", "sombrilla": "ninguna", "acabado": "acero"},
    {"forma": "rectangular", "capacidad": "6", "sombrilla": "abierta", "acabado": "madera"},
    {"forma": "rectangular", "capacidad": "8", "sombrilla": "cerrada", "acabado": "acero"},
]


def key_of(params: dict[str, str]) -> str:
    return "-".join(params[n] for n in ("forma", "capacidad", "sombrilla", "acabado"))


def test_the_group_lists_the_36_combinations_from_the_generator() -> None:
    group = create_group("muebles_exterior")
    combos = validate_combinations(group)
    assert len(combos) == 36
    assert group.template_id == "exterior-study"
    keys = {c.key for c in combos}
    assert all(key_of(p) in keys for p in CASES)
    assert all(set(c.params) == {"forma", "capacidad", "sombrilla", "acabado"} for c in combos)


def test_a_generator_value_error_becomes_a_build_error() -> None:
    group = create_group("muebles_exterior")
    bad = Combination(
        {"forma": "ovalada", "capacidad": "4", "sombrilla": "ninguna", "acabado": "acero"}, "ovalada-4"
    )
    with pytest.raises(BuildError, match="ovalada"):
        group.build(bad)


@pytest.mark.usefixtures("needs_u3d")
def test_three_real_combinations_end_to_end(tmp_path: Path) -> None:
    entries: list[ModelEntry] = []
    for params in CASES:
        entry, stats = build_one("muebles_exterior", key_of(params), None, str(tmp_path), VERSION, 0.1)
        assert entry.parameters == params
        assert entry.template_id == "exterior-study"
        assert entry.pdf.size_bytes < MAX_PDF_BYTES
        assert stats.triangles == entry.triangles > 1000
        assert all(label for _, label in entry.parts)
        entries.append(entry)
    write_manifest_files(tmp_path, VERSION, entries)
    manifest = json.loads((tmp_path / "catalog" / VERSION / "manifest.json").read_text())
    validate_manifest(manifest)
    assert len(manifest["models"]) == 3
    result = verify_catalog(tmp_path)  # PDF verified (U3D, views, parts, faces), GLB, sizes and hashes
    assert result.ok, result.problems
    # The GLB is in metres: a patio table with parasol spans between half a metre and a few metres.
    for model in manifest["models"]:
        summary = glb_summary(tmp_path / model["glb"]["path"])
        assert summary["units"] == "m"
        low, high = summary["bbox"]
        sizes = [h - lo for lo, h in zip(low, high, strict=True)]
        assert 0.5 < max(sizes) < 5.0, (model["key"], sizes)
        assert low[1] == pytest.approx(0.0, abs=1e-3)  # standing on the ground (Y up)
