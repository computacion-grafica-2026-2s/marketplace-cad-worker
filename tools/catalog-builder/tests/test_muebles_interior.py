"""Adapter of the `muebles_interior` group: real geometry, end to end (U3D, PDF, GLB, manifest)."""

from __future__ import annotations

import json
from pathlib import Path

import interior_models as interior
import pytest

from catalog_builder.check import glb_summary, verify_catalog
from catalog_builder.groups import create_group
from catalog_builder.groups.base import BuildError, Combination
from catalog_builder.manifest import ModelEntry, validate_manifest
from catalog_builder.pipeline import MAX_PDF_BYTES, build_one, validate_combinations, write_manifest_files

VERSION = "20261208T153000Z-abc1234"

# The ENUM combinations enumerated by the catalogue (the desk size is a continuous, optional parameter
# that is NOT enumerated here): without drawer, and two finishes with drawer.
CASES = [
    {"cajon": "sin", "acabado": "roble"},
    {"cajon": "con", "acabado": "nogal"},
    {"cajon": "con", "acabado": "blanco"},
]
SUBASSEMBLIES = {"Escritorio", "Cajon", "Silla"}


def key_of(params: dict[str, str]) -> str:
    return "-".join(params[n] for n in ("cajon", "acabado"))


def test_the_group_lists_the_6_combinations_from_the_generator() -> None:
    group = create_group("muebles_interior")
    combos = validate_combinations(group)
    assert len(combos) == 6
    assert group.group == "muebles_interior"
    assert group.template_id == "interior-study"
    keys = {c.key for c in combos}
    assert all(key_of(p) in keys for p in CASES)
    # Only the ENUM parameters are enumerated; the numeric size (largo/ancho) stays continuous.
    assert all(set(c.params) == {"cajon", "acabado"} for c in combos)


def test_a_generator_value_error_becomes_a_build_error() -> None:
    group = create_group("muebles_interior")
    bad = Combination({"cajon": "sin", "acabado": "caoba"}, "sin-caoba")
    with pytest.raises(BuildError, match="caoba"):
        group.build(bad)


def test_part_labels_contain_only_the_leaves() -> None:
    group = create_group("muebles_interior")
    with_drawer = group.build(Combination(CASES[1], key_of(CASES[1])))
    without_drawer = group.build(Combination(CASES[0], key_of(CASES[0])))
    assert not SUBASSEMBLIES & set(with_drawer.part_labels)
    assert not SUBASSEMBLIES & set(without_drawer.part_labels)
    assert len(with_drawer.part_labels) > len(without_drawer.part_labels)
    assert all(with_drawer.part_labels.values())


def test_custom_size_builds_a_bigger_desk() -> None:
    """A free size (largo/ancho in cm) overrides the default dimensions; the geometry grows with it."""
    group = create_group("muebles_interior")
    default = group.build(Combination({"cajon": "con", "acabado": "roble"}, "con-roble"))
    big_params = {"cajon": "con", "acabado": "roble", "largo": "200", "ancho": "100"}
    big_key = "con-roble-l200-a100"
    assert interior.key(big_params) == big_key  # the numeric size is appended to the ENUM key
    big = group.build(Combination(big_params, big_key))
    assert set(big.part_labels) == set(default.part_labels)
    default_x = default.shape.bounding_box().size.X
    big_x = big.shape.bounding_box().size.X
    assert big_x > default_x  # 200 cm desk is wider than the 160 cm default


@pytest.mark.usefixtures("needs_u3d")
def test_three_real_combinations_end_to_end(tmp_path: Path) -> None:
    entries: list[ModelEntry] = []
    for params in CASES:
        entry, stats = build_one("muebles_interior", key_of(params), None, str(tmp_path), VERSION, 0.1)
        assert entry.parameters == params
        assert entry.template_id == "interior-study"
        assert entry.pdf.size_bytes < MAX_PDF_BYTES
        assert stats.triangles == entry.triangles > 1000
        assert all(label for _, label in entry.parts)
        assert not SUBASSEMBLIES & {name for name, _ in entry.parts}
        entries.append(entry)
    write_manifest_files(tmp_path, VERSION, entries)
    manifest = json.loads((tmp_path / "catalog" / VERSION / "manifest.json").read_text())
    validate_manifest(manifest)
    assert len(manifest["models"]) == 3
    result = verify_catalog(tmp_path)  # PDF verified (U3D, views, parts, faces), GLB, sizes and hashes
    assert result.ok, result.problems
    # The GLB is in metres: a desk with a chair spans between half a metre and a few metres.
    for model in manifest["models"]:
        summary = glb_summary(tmp_path / model["glb"]["path"])
        assert summary["units"] == "m"
        low, high = summary["bbox"]
        sizes = [h - lo for lo, h in zip(low, high, strict=True)]
        assert 0.5 < max(sizes) < 5.0, (model["key"], sizes)
        assert low[1] == pytest.approx(0.0, abs=1e-3)  # standing on the floor (Y up)
