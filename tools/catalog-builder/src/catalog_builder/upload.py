"""Upload a built catalogue to S3.

Order: every model file (PDF, GLB, poster), then `manifest.json`, then, last of all, `catalog/current.json`
(the atomic switch of the active version). Each object is read back and compared (size and sha256)
before moving on, so `current.json` is only written when the whole version is intact in the bucket.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from botocore.exceptions import BotoCoreError, ClientError

from catalog_builder.manifest import (
    CURRENT_POINTER,
    ManifestError,
    parse_version,
    sha256_file,
    validate_manifest,
)

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

# Errors that retrying cannot fix (bad credentials, missing bucket, ...): fail at once.
FATAL_CODES = frozenset(
    {"AccessDenied", "InvalidAccessKeyId", "SignatureDoesNotMatch", "NoSuchBucket", "InvalidBucketName"}
)
CONTENT_TYPES = {".pdf": "application/pdf", ".glb": "model/gltf-binary", ".jpg": "image/jpeg"}


class UploadError(Exception):
    """The upload failed; nothing after the failing object (including `current.json`) was written."""


@dataclass(frozen=True)
class UploadItem:
    path: str  # key in the bucket, relative to the root
    size_bytes: int
    sha256: str
    content_type: str
    cache_control: str


def _items_from_manifest(root: Path, manifest: dict[str, Any]) -> list[UploadItem]:
    items = []
    for model in manifest["models"]:
        for kind in ("pdf", "glb", "poster"):
            ref = model[kind]
            items.append(
                UploadItem(
                    path=ref["path"],
                    size_bytes=ref["size_bytes"],
                    sha256=ref["sha256"],
                    content_type=CONTENT_TYPES[Path(ref["path"]).suffix],
                    cache_control="public, max-age=31536000, immutable",
                )
            )
    return items


def load_local_catalog(out: Path) -> tuple[dict[str, Any], dict[str, Any], list[UploadItem]]:
    """Read `current.json` and the manifest from the output folder and check local files against it."""
    pointer_path = out / CURRENT_POINTER
    if not pointer_path.is_file():
        raise UploadError(f"{pointer_path} not found: run `catalog-builder build` first")
    pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
    if not isinstance(pointer, dict) or not isinstance(pointer.get("version"), str):
        raise UploadError(f"{pointer_path} is not a valid pointer")
    try:
        parse_version(pointer["version"])
    except ManifestError as exc:
        raise UploadError(f"{pointer_path}: {exc}") from exc
    expected_manifest = f"catalog/{pointer['version']}/manifest.json"
    if pointer.get("manifest") != expected_manifest:
        raise UploadError(
            f"{pointer_path}: manifest must be exactly {expected_manifest!r}, got {pointer.get('manifest')!r}"
        )
    manifest_path = out / expected_manifest
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    try:
        validate_manifest(manifest)
    except ManifestError as exc:
        raise UploadError(str(exc)) from exc
    if pointer["version"] != manifest["version"]:
        raise UploadError("current.json and manifest.json disagree on the version")
    items = _items_from_manifest(out, manifest)
    for item in items:
        local = out / item.path
        if not local.is_file():
            raise UploadError(f"file listed in the manifest is missing: {item.path}")
        if local.stat().st_size != item.size_bytes or sha256_file(local) != item.sha256:
            raise UploadError(f"local file does not match the manifest (size or sha256): {item.path}")
    return pointer, manifest, items


def ensure_version_is_new(client: S3Client, bucket: str, version: str) -> None:
    """Versions are immutable: refuse to upload when anything already lives under `catalog/<version>/`."""
    prefix = f"catalog/{version}/"
    try:
        found = client.list_objects_v2(Bucket=bucket, Prefix=prefix, MaxKeys=1)
    except (ClientError, BotoCoreError) as exc:
        raise UploadError(f"cannot check whether {prefix} already exists: {exc}") from exc
    if found.get("KeyCount", 0) > 0:
        raise UploadError(
            f"version {version} already exists in the bucket ({prefix}); versions are immutable. "
            "Build again to get a new version (a partial upload also needs a new version)."
        )


def _is_fatal(exc: Exception) -> bool:
    return isinstance(exc, ClientError) and exc.response.get("Error", {}).get("Code") in FATAL_CODES


def _put_verified(
    client: S3Client, bucket: str, key: str, body: bytes, content_type: str, cache: str
) -> None:
    client.put_object(Bucket=bucket, Key=key, Body=body, ContentType=content_type, CacheControl=cache)
    obj = client.get_object(Bucket=bucket, Key=key)
    digest = hashlib.sha256()
    size = 0
    for chunk in obj["Body"].iter_chunks(1 << 20):
        digest.update(chunk)
        size += len(chunk)
    if size != len(body) or digest.hexdigest() != hashlib.sha256(body).hexdigest():
        raise UploadError(f"uploaded object differs from the local file: {key}")


def upload_catalog(
    client: S3Client,
    bucket: str,
    out: Path,
    retries: int = 4,
    log: Callable[[str], None] = print,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """Upload the catalogue found in `out`; returns the version. Each object gets up to `retries` attempts."""
    pointer, manifest, items = load_local_catalog(out)
    version: str = manifest["version"]
    ensure_version_is_new(client, bucket, version)
    manifest_key = pointer["manifest"]
    manifest_bytes = (out / manifest_key).read_bytes()
    pointer_bytes = (out / CURRENT_POINTER).read_bytes()

    def attempt(key: str, body: bytes, content_type: str, cache: str) -> None:
        for n in range(1, retries + 1):
            try:
                _put_verified(client, bucket, key, body, content_type, cache)
                return
            except (ClientError, BotoCoreError, UploadError) as exc:
                if _is_fatal(exc) or n == retries:
                    raise UploadError(f"upload of {key} failed after {n} attempt(s): {exc}") from exc
                delay = min(2.0 ** (n - 1), 8.0)
                log(f"  retry {n}/{retries - 1} for {key} in {delay:.0f}s: {type(exc).__name__}")
                sleep(delay)

    for item in items:
        attempt((item.path), (out / item.path).read_bytes(), item.content_type, item.cache_control)
    log(f"uploaded {len(items)} model files of version {version}")
    attempt(manifest_key, manifest_bytes, "application/json", "public, max-age=31536000, immutable")
    # The switch of the active version is the very last write.
    attempt(CURRENT_POINTER, pointer_bytes, "application/json", "no-cache")
    log(f"catalog/current.json now points to {version}")
    return version
