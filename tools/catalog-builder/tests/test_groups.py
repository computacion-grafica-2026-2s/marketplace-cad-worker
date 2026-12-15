from __future__ import annotations

from collections.abc import Mapping, Sequence

import pytest
from build123d import Box, Color, Compound, Location

from catalog_builder.groups import (
    GROUPS,
    BuildError,
    BuiltModel,
    Combination,
    create_group,
    group_names,
    resolve_group_names,
)
from catalog_builder.groups.cajas_musicales import CajasMusicalesGroup
from catalog_builder.mesh import MeshOptions
from catalog_builder.model import model_from_built
from catalog_builder.pipeline import validate_combinations

OPT = MeshOptions(linear_tol=1.0)


def _box(label: str | None, z: float = 0.0) -> Box:
    b = Box(5, 5, 5).moved(Location((0, 0, z)))
    if label is not None:
        b.label = label
    b.color = Color(0.5, 0.5, 0.5)
    return b


def _built(children: list[Box], labels: Mapping[str, str]) -> BuiltModel:
    root = Compound(children=children)
    root.label = "Raiz"
    return BuiltModel(shape=root, part_labels=labels)


def test_registry_is_consistent() -> None:
    names = group_names()
    assert names == ["cajas_musicales", "muebles_exterior", "muebles_interior", "demo"]
    for factory in GROUPS:
        group = factory(None)
        assert group.group and group.template_id
        validate_combinations(group)
    assert resolve_group_names("all") == [
        "cajas_musicales",
        "muebles_exterior",
        "muebles_interior",
    ]  # demo never goes into production
    assert resolve_group_names("demo,cajas_musicales") == ["demo", "cajas_musicales"]
    with pytest.raises(ValueError, match="unknown group"):
        resolve_group_names("exterior")


def test_cajas_musicales_has_the_15_contract_combinations() -> None:
    group = create_group("cajas_musicales")
    combos = group.combinations()
    assert group.template_id == "music-box"
    assert len(combos) == 15
    assert combos[0].params == {"diseno": "abanico", "tamano": "pequeno"}
    assert {c.key for c in combos} >= {"llamas-grande", "mandala-pequeno", "rombos-mediano"}
    assert all(c.key == f"{c.params['diseno']}-{c.params['tamano']}" for c in combos)


def test_demo_builds_without_sources() -> None:
    group = create_group("demo")
    for combo in group.combinations():
        built = group.build(combo)
        model = model_from_built(built, combo.key, OPT)
        assert [p.name for p in model.parts] == ["Base", "Cuerpo", "Perilla"]
        assert model.parts[2].group == "Accesorios"
        assert model.n_triangles > 0


def test_cajas_musicales_builds_one_combination_parametrically() -> None:
    """The parametric path builds the four coloured parts, no source files needed.

    Building at the real sizes takes seconds per combination; one combination is enough to exercise
    the CadQuery build and the CadQuery->build123d conversion. The full 5x3 matrix is validated by
    the slower end-to-end build (docker/CI), not here.
    """
    group = CajasMusicalesGroup()
    combo = Combination({"diseno": "rombos", "tamano": "pequeno"}, "rombos-pequeno")
    built = group.build(combo)
    model = model_from_built(built, combo.key, OPT)
    assert [p.name for p in model.parts] == ["Caja", "Tapa_electronica", "Tapa_bisagra", "Pasador"]
    assert model.n_triangles > 0
    # Colours come from caja_parametrica.COLORES (RGB 0..1).
    assert model.parts[0].rgba[:3] == pytest.approx((0.80, 0.62, 0.40), abs=1e-3)
    assert built.part_labels["Tapa_electronica"] == "Tapa electrónica"
    assert built.part_labels["Tapa_bisagra"] == "Tapa con bisagra"


def test_cajas_musicales_rejects_unknown_parameter_values() -> None:
    group = CajasMusicalesGroup()
    with pytest.raises(BuildError, match="unknown diseno"):
        group.build(Combination({"diseno": "espiral", "tamano": "pequeno"}, "espiral-pequeno"))
    with pytest.raises(BuildError, match="unknown tamano"):
        group.build(Combination({"diseno": "rombos", "tamano": "enorme"}, "rombos-enorme"))


@pytest.mark.parametrize("bad", ["Tapa electrónica", "Caja/1", "ñandú", "a.b"])
def test_invalid_part_name_is_rejected(bad: str) -> None:
    built = _built([_box(bad)], {bad: "x"})
    with pytest.raises(BuildError, match="invalid part name"):
        model_from_built(built, "k", OPT)


def test_part_without_label_and_duplicate_names_are_rejected() -> None:
    with pytest.raises(BuildError, match="without a label"):
        model_from_built(_built([_box(None)], {}), "k", OPT)
    with pytest.raises(BuildError, match="duplicate part name"):
        model_from_built(_built([_box("A"), _box("A", 10)], {"A": "A"}), "k", OPT)


def test_missing_label_for_a_part_is_rejected() -> None:
    with pytest.raises(BuildError, match="without label: \\['B'\\]"):
        model_from_built(_built([_box("A"), _box("B", 10)], {"A": "A"}), "k", OPT)


def test_nested_assemblies_are_flattened_to_two_levels() -> None:
    inner = Compound(children=[_box("Hoja", 20)])
    inner.label = "Interior"
    middle = Compound(children=[_box("Tornillo", 10), inner])
    middle.label = "Medio"
    root = Compound(children=[_box("Base"), middle])
    root.label = "Raiz"
    labels = {"Base": "Base", "Tornillo": "Tornillo", "Hoja": "Hoja"}
    model = model_from_built(BuiltModel(root, labels), "k", OPT)
    assert {p.name: p.group for p in model.parts} == {"Base": "", "Tornillo": "Medio", "Hoja": "Medio"}


def test_invalid_combination_key_and_params() -> None:
    for key in ("Llamas-Grande", "llamas grande", "", "ñ"):
        with pytest.raises(ValueError, match="invalid combination key"):
            Combination({"a": "b"}, key)
    with pytest.raises(ValueError, match="no parameters"):
        Combination({}, "k")
    with pytest.raises(ValueError, match="must be strings"):
        Combination({"capacidad": 6}, "k")  # type: ignore[dict-item]


class _DuplicateGroup:
    group = "dup"
    template_id = "dup-template"

    def __init__(self, keys: Sequence[tuple[str, str]]) -> None:
        self.numeric_parameters: Mapping[str, tuple[float, float, float]] = {}
        self.keys = keys

    def combinations(self) -> Sequence[Combination]:
        return [Combination({"p": p}, k) for k, p in self.keys]

    def build(self, combination: Combination) -> BuiltModel:
        raise NotImplementedError


def test_duplicate_combinations_are_rejected() -> None:
    with pytest.raises(BuildError, match="duplicate combination key"):
        validate_combinations(_DuplicateGroup([("a", "1"), ("a", "2")]))
    with pytest.raises(BuildError, match="duplicate combination parameters"):
        validate_combinations(_DuplicateGroup([("a", "1"), ("b", "1")]))
    with pytest.raises(BuildError, match="no combinations"):
        validate_combinations(_DuplicateGroup([]))
