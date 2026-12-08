"""Catalogue manifest (contract section 3, schema_version 1): construction and validation."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import jsonschema

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "catalog-manifest.schema.json"
VERSION_RE = re.compile(r"^(\d{8}T\d{6}Z)-([0-9a-f]{7})$")
TIME_FORMAT = "%Y%m%dT%H%M%SZ"
GENERATOR_NAME = "catalog-builder"
CURRENT_POINTER = "catalog/current.json"


class ManifestError(Exception):
    """The manifest does not follow the contract."""


@dataclass(frozen=True)
class FileRef:
    path: str  # relative to the bucket root
    size_bytes: int
    sha256: str

    def as_dict(self) -> dict[str, Any]:
        return {"path": self.path, "size_bytes": self.size_bytes, "sha256": self.sha256}


@dataclass(frozen=True)
class ModelEntry:
    group: str
    template_id: str
    parameters: Mapping[str, str]
    key: str
    pdf: FileRef
    glb: FileRef
    poster: FileRef
    parts: Sequence[tuple[str, str]]  # (name, label)
    triangles: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "group": self.group,
            "template_id": self.template_id,
            "parameters": dict(self.parameters),
            "key": self.key,
            "pdf": self.pdf.as_dict(),
            "glb": self.glb.as_dict(),
            "poster": self.poster.as_dict(),
            "parts": [{"name": n, "label": label} for n, label in self.parts],
            "triangles": self.triangles,
        }


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_ref(root: Path, relative: str) -> FileRef:
    """Describe the file `root/relative` with its size and sha256."""
    path = root / relative
    return FileRef(path=relative, size_bytes=path.stat().st_size, sha256=sha256_file(path))


def make_version(moment: datetime, git_sha: str) -> str:
    """`YYYYMMDDTHHMMSSZ-<sha7>` from a UTC time and a commit sha."""
    version = f"{moment.astimezone(UTC).strftime(TIME_FORMAT)}-{git_sha[:7].lower()}"
    if not VERSION_RE.fullmatch(version):
        raise ManifestError(f"invalid version {version!r}: the commit sha must be hexadecimal")
    return version


def parse_version(version: str) -> tuple[datetime, str]:
    match = VERSION_RE.fullmatch(version)
    if not match:
        raise ManifestError(f"invalid version {version!r}: expected YYYYMMDDTHHMMSSZ-<sha7>")
    return datetime.strptime(match.group(1), TIME_FORMAT).replace(tzinfo=UTC), match.group(2)


def model_paths(version: str, group: str, key: str) -> dict[str, str]:
    base = f"catalog/{version}/{group}/{key}"
    return {"pdf": f"{base}.pdf", "glb": f"{base}.glb", "poster": f"{base}.jpg"}


def build_manifest(version: str, entries: Sequence[ModelEntry]) -> dict[str, Any]:
    """Assemble and validate the manifest. Time and sha come from the version string."""
    moment, git_sha = parse_version(version)
    doc: dict[str, Any] = {
        "schema_version": 1,
        "version": version,
        "generated_at": moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generator": {"name": GENERATOR_NAME, "git_sha": git_sha},
        "models": [e.as_dict() for e in sorted(entries, key=lambda e: (e.group, e.key))],
    }
    validate_manifest(doc)
    return doc


def current_pointer(version: str) -> dict[str, Any]:
    return {"schema_version": 1, "version": version, "manifest": f"catalog/{version}/manifest.json"}


def load_schema() -> dict[str, Any]:
    schema: dict[str, Any] = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return schema


def validate_manifest(doc: Mapping[str, Any]) -> None:
    """Validate against the JSON Schema, then the rules a schema cannot express."""
    validator = jsonschema.Draft202012Validator(load_schema())
    errors = sorted(validator.iter_errors(doc), key=lambda e: list(e.absolute_path))
    if errors:
        lines = [f"{'/'.join(str(p) for p in e.absolute_path) or '<root>'}: {e.message}" for e in errors[:10]]
        raise ManifestError("manifest does not match the schema:\n  " + "\n  ".join(lines))
    version = doc["version"]
    _, sha = parse_version(version)
    if doc["generator"]["git_sha"] != sha:
        raise ManifestError("generator.git_sha does not match the version suffix")
    seen_keys: set[tuple[str, str]] = set()
    seen_params: set[tuple[str, str]] = set()
    for model in doc["models"]:
        ident = (model["group"], model["key"])
        if ident in seen_keys:
            raise ManifestError(f"duplicate combination {model['group']}/{model['key']}")
        seen_keys.add(ident)
        lookup = (model["template_id"], json.dumps(model["parameters"], sort_keys=True))
        if lookup in seen_params:
            raise ManifestError(f"duplicate (template_id, parameters) for {model['group']}/{model['key']}")
        seen_params.add(lookup)
        expected = model_paths(version, model["group"], model["key"])
        for kind, path in expected.items():
            if model[kind]["path"] != path:
                raise ManifestError(f"{model['key']}: {kind}.path must be {path!r}")
        names = [p["name"] for p in model["parts"]]
        if len(set(names)) != len(names):
            raise ManifestError(f"{model['key']}: duplicate part names")
