"""Cache on-demand GLBs in object storage so the same size is built only once.

An on-demand GLB lives under `catalog/ondemand/<group>/<key>.glb`. Before building we check whether
the object already exists and verifies (size + sha256); if it does, we return it as `cached`. On a miss
we build, upload with a read-back verification (the `_put_verified` pattern), and return it fresh.

Storage sits behind a tiny `ObjectStore` port so tests use an in-memory fake and never touch live S3.
The real adapter wraps a boto3 S3 client (`catalog_builder.s3`).
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

from botocore.exceptions import BotoCoreError, ClientError

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

GLB_CONTENT_TYPE = "model/gltf-binary"
PDF_CONTENT_TYPE = "application/pdf"
# On-demand objects are keyed by content (the key carries the exact size), so they can be cached hard.
GLB_CACHE_CONTROL = "public, max-age=31536000, immutable"
PDF_CACHE_CONTROL = GLB_CACHE_CONTROL


class CacheError(Exception):
    """The cache could not be read or written (storage error or a failed read-back verification)."""


@dataclass(frozen=True)
class StoredObject:
    body: bytes
    size_bytes: int
    sha256: str


class ObjectStore(Protocol):
    """The slice of object storage the on-demand cache needs: get a key, put a key."""

    def get(self, key: str) -> StoredObject | None:
        """Return the object at `key`, or None when it does not exist."""
        ...

    def put(self, key: str, body: bytes, content_type: str, cache_control: str) -> None:
        """Store `body` at `key`. Must read the object back and raise `CacheError` on a mismatch."""
        ...


@dataclass(frozen=True)
class CacheResult:
    key: str  # the bucket key, e.g. catalog/ondemand/muebles_interior/con-roble-l175-a90.glb
    glb: bytes
    cached: bool  # True when it was served from storage, False when it was just built


def _sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def get_or_build(
    store: ObjectStore,
    key: str,
    produce: Callable[[], bytes],
    content_type: str = GLB_CONTENT_TYPE,
    cache_control: str = GLB_CACHE_CONTROL,
) -> CacheResult:
    """Return the object at `key` from the store, or build it with `produce()`, cache it and return it.

    Defaults to the GLB content type and cache control (the Part-3 path is unchanged); the PDF path
    passes `PDF_CONTENT_TYPE`. A stored object is trusted only when its recorded size and sha256 match
    its bytes; a corrupt or truncated object is treated as a miss and rebuilt.
    """
    existing = store.get(key)
    if existing is not None and _verifies(existing):
        return CacheResult(key=key, glb=existing.body, cached=True)
    body = produce()
    store.put(key, body, content_type, cache_control)
    return CacheResult(key=key, glb=body, cached=False)


def _verifies(obj: StoredObject) -> bool:
    return obj.size_bytes == len(obj.body) and obj.sha256 == _sha256(obj.body)


class InMemoryObjectStore:
    """Test double: keeps objects in a dict, verifying the read-back exactly like the real adapter."""

    def __init__(self) -> None:
        self._objects: dict[str, StoredObject] = {}
        self.puts: list[str] = []
        self.gets: list[str] = []

    def get(self, key: str) -> StoredObject | None:
        self.gets.append(key)
        return self._objects.get(key)

    def put(self, key: str, body: bytes, content_type: str, cache_control: str) -> None:
        del content_type, cache_control  # recorded by the real adapter as object metadata
        self.puts.append(key)
        stored = StoredObject(body=body, size_bytes=len(body), sha256=_sha256(body))
        self._objects[key] = stored
        read_back = self._objects[key]
        if read_back.size_bytes != len(body) or read_back.sha256 != _sha256(body):
            raise CacheError(f"uploaded object differs from the built file: {key}")

    def seed(self, key: str, body: bytes) -> None:
        """Pre-populate the store (for a cache-hit test), bypassing the read-back check."""
        self._objects[key] = StoredObject(body=body, size_bytes=len(body), sha256=_sha256(body))


@dataclass
class S3ObjectStore:
    """Real adapter over a boto3 S3 client. Reads a key back after a PUT and compares size + sha256."""

    client: S3Client
    bucket: str
    puts: list[str] = field(default_factory=list)

    def get(self, key: str) -> StoredObject | None:
        try:
            obj = self.client.get_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in {"NoSuchKey", "404", "NotFound"}:
                return None
            raise CacheError(f"cannot read {key} from the cache: {exc}") from exc
        except BotoCoreError as exc:
            raise CacheError(f"cannot read {key} from the cache: {exc}") from exc
        body = obj["Body"].read()
        return StoredObject(body=body, size_bytes=len(body), sha256=_sha256(body))

    def put(self, key: str, body: bytes, content_type: str, cache_control: str) -> None:
        try:
            self.client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=body,
                ContentType=content_type,
                CacheControl=cache_control,
            )
            read_back = self.client.get_object(Bucket=self.bucket, Key=key)
        except (ClientError, BotoCoreError) as exc:
            raise CacheError(f"cannot write {key} to the cache: {exc}") from exc
        digest = hashlib.sha256()
        size = 0
        for chunk in read_back["Body"].iter_chunks(1 << 20):
            digest.update(chunk)
            size += len(chunk)
        if size != len(body) or digest.hexdigest() != _sha256(body):
            raise CacheError(f"uploaded object differs from the built file: {key}")
        self.puts.append(key)
