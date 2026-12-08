from __future__ import annotations

import copy
from datetime import UTC, datetime
from typing import Any

import pytest

from catalog_builder.manifest import (
    FileRef,
    ManifestError,
    ModelEntry,
    build_manifest,
    current_pointer,
    make_version,
    model_paths,
    parse_version,
    validate_manifest,
)

VERSION = "20261208T153000Z-ab12cd3"


def _entry(key: str = "llamas-grande", group: str = "cajas_musicales", **over: Any) -> ModelEntry:
    paths = model_paths(VERSION, group, key)
    ref = {k: FileRef(path=p, size_bytes=100, sha256="a" * 64) for k, p in paths.items()}
    base: dict[str, Any] = {
        "group": group,
        "template_id": "music-box",
        "parameters": {"diseno": "llamas", "tamano": "grande"},
        "key": key,
        "pdf": ref["pdf"],
        "glb": ref["glb"],
        "poster": ref["poster"],
        "parts": [("Caja", "Caja"), ("Tapa_electronica", "Tapa electrónica")],
        "triangles": 39428,
    }
    base.update(over)
    return ModelEntry(**base)


def test_version_format_and_roundtrip() -> None:
    version = make_version(datetime(2026, 12, 8, 15, 30, 0, tzinfo=UTC), "AB12CD3EFF")
    assert version == VERSION
    moment, sha = parse_version(version)
    assert moment == datetime(2026, 12, 8, 15, 30, tzinfo=UTC)
    assert sha == "ab12cd3"
    with pytest.raises(ManifestError):
        parse_version("2026-12-08-ab12cd3")
    with pytest.raises(ManifestError):
        make_version(datetime.now(UTC), "zzzzzzz")


def test_manifest_matches_contract_shape() -> None:
    doc = build_manifest(VERSION, [_entry()])
    assert doc["schema_version"] == 1
    assert doc["generated_at"] == "2026-12-08T15:30:00Z"
    assert doc["generator"] == {"name": "catalog-builder", "git_sha": "ab12cd3"}
    model = doc["models"][0]
    assert list(model) == [
        "group",
        "template_id",
        "parameters",
        "key",
        "pdf",
        "glb",
        "poster",
        "parts",
        "triangles",
    ]
    assert model["pdf"]["path"] == f"catalog/{VERSION}/cajas_musicales/llamas-grande.pdf"
    assert model["poster"]["path"].endswith(".jpg")
    assert model["parts"][1] == {"name": "Tapa_electronica", "label": "Tapa electrónica"}
    assert current_pointer(VERSION) == {
        "schema_version": 1,
        "version": VERSION,
        "manifest": f"catalog/{VERSION}/manifest.json",
    }


def test_models_are_sorted_for_stable_output() -> None:
    doc = build_manifest(VERSION, [_entry("b", parameters={"x": "2"}), _entry("a", parameters={"x": "1"})])
    assert [m["key"] for m in doc["models"]] == ["a", "b"]


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(schema_version=2),
        lambda d: d.update(version="latest"),
        lambda d: d.update(extra=1),
        lambda d: d["models"][0]["pdf"].update(sha256="xyz"),
        lambda d: d["models"][0]["pdf"].update(size_bytes=0),
        lambda d: d["models"][0]["parameters"].update(capacidad=6),  # numbers must be strings
        lambda d: d["models"][0]["parts"][0].update(name="Tapa electrónica"),
        lambda d: d["models"][0].update(key="Llamas Grande"),
        lambda d: d["models"][0].pop("triangles"),
        lambda d: d.update(models=[]),
        lambda d: d["generator"].update(git_sha="ab12"),
    ],
)
def test_schema_rejects_invalid_manifests(mutate: Any) -> None:
    doc = copy.deepcopy(build_manifest(VERSION, [_entry()]))
    mutate(doc)
    with pytest.raises(ManifestError):
        validate_manifest(doc)


def test_duplicate_combinations_are_rejected() -> None:
    with pytest.raises(ManifestError, match="duplicate combination"):
        build_manifest(VERSION, [_entry(), _entry()])
    with pytest.raises(ManifestError, match=r"duplicate .*parameters"):
        build_manifest(VERSION, [_entry("a"), _entry("b")])  # same template_id and parameters


def test_paths_must_match_version_group_and_key() -> None:
    doc = build_manifest(VERSION, [_entry()])
    doc["models"][0]["glb"]["path"] = "catalog/20200101T000000Z-aaaaaaa/cajas_musicales/llamas-grande.glb"
    with pytest.raises(ManifestError, match=r"glb\.path"):
        validate_manifest(doc)


def test_schema_file_is_valid_json_schema() -> None:
    import jsonschema

    from catalog_builder.manifest import load_schema

    jsonschema.Draft202012Validator.check_schema(load_schema())
