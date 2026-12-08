from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from catalog_builder.manifest import FileRef, ModelEntry, model_paths, sha256_file
from catalog_builder.pipeline import write_manifest_files
from catalog_builder.s3 import ConfigError, make_client, settings_from_env
from catalog_builder.sources import (
    _source_name,
    download_group_sources,
    local_sources_for,
    prepare_sources,
)
from catalog_builder.upload import UploadError, upload_catalog

VERSION = "20261208T153000Z-abc1234"
BUCKET = "catalog-test"
ENV = {
    "S3_ENDPOINT": "http://localhost:9",
    "S3_BUCKET": BUCKET,
    "S3_ACCESS_KEY_ID": "AKIATESTSECRETID",
    "S3_SECRET_ACCESS_KEY": "super-secret-value",
    "S3_REGION": "us-east-1",
}


def make_catalog(root: Path, keys: tuple[str, ...] = ("uno", "dos")) -> None:
    """A catalogue with small fake files (the upload does not look inside them)."""
    entries = []
    for i, key in enumerate(keys):
        paths = model_paths(VERSION, "demo", key)
        refs = {}
        for kind, rel in paths.items():
            f = root / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(f"{kind}-{key}".encode() * (50 + i))
            refs[kind] = FileRef(rel, f.stat().st_size, sha256_file(f))
        entries.append(
            ModelEntry(
                "demo",
                "demo-template",
                {"n": key},
                key,
                refs["pdf"],
                refs["glb"],
                refs["poster"],
                [("A", "A")],
                12,
            )
        )
    write_manifest_files(root, VERSION, entries)


@pytest.fixture
def s3(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        yield client


class Recorder:
    """Records the mutating S3 calls in order through botocore events."""

    def __init__(self, client: Any) -> None:
        self.puts: list[str] = []
        self.events: list[str] = []
        client.meta.events.register("before-parameter-build.s3.PutObject", self._put)
        client.meta.events.register("before-parameter-build.s3.GetObject", self._get)

    def _put(self, params: dict[str, Any], **_: Any) -> None:
        self.puts.append(params["Key"])
        self.events.append(f"put {params['Key']}")

    def _get(self, params: dict[str, Any], **_: Any) -> None:
        self.events.append(f"get {params['Key']}")


def test_upload_order_current_json_is_the_last_write(s3: Any, tmp_path: Path) -> None:
    make_catalog(tmp_path)
    rec = Recorder(s3)
    version = upload_catalog(s3, BUCKET, tmp_path, log=lambda _: None)
    assert version == VERSION
    assert len(rec.puts) == 2 * 3 + 2  # 3 files per model, manifest, current.json
    assert rec.puts[-1] == "catalog/current.json"
    assert rec.puts[-2] == f"catalog/{VERSION}/manifest.json"
    assert rec.puts.count("catalog/current.json") == 1
    # nothing is written after the pointer; the only call after its put is the read-back check
    assert rec.events[-2:] == ["put catalog/current.json", "get catalog/current.json"]

    pointer = json.loads(s3.get_object(Bucket=BUCKET, Key="catalog/current.json")["Body"].read())
    assert pointer["version"] == VERSION
    for rel in (f"catalog/{VERSION}/demo/uno.pdf", f"catalog/{VERSION}/demo/dos.glb"):
        body = s3.get_object(Bucket=BUCKET, Key=rel)["Body"].read()
        assert hashlib.sha256(body).hexdigest() == sha256_file(tmp_path / rel)
    head = s3.head_object(Bucket=BUCKET, Key=f"catalog/{VERSION}/demo/uno.glb")
    assert head["ContentType"] == "model/gltf-binary"
    assert s3.head_object(Bucket=BUCKET, Key="catalog/current.json")["CacheControl"] == "no-cache"


def test_failure_never_writes_current_json(s3: Any, tmp_path: Path) -> None:
    make_catalog(tmp_path)
    broken = tmp_path / f"catalog/{VERSION}/demo/dos.glb"
    broken.write_bytes(b"tampered")  # no longer matches the manifest
    with pytest.raises(UploadError, match="does not match the manifest"):
        upload_catalog(s3, BUCKET, tmp_path, log=lambda _: None)
    assert "Contents" not in s3.list_objects_v2(Bucket=BUCKET)  # nothing at all was uploaded


class FlakyClient:
    """Wraps a real client; fails the first N put_object calls with a transient error."""

    def __init__(self, inner: Any, failures: int, code: str = "InternalError") -> None:
        self.inner, self.failures, self.code, self.calls = inner, failures, code, 0

    def put_object(self, **kwargs: Any) -> Any:
        self.calls += 1
        if self.failures > 0:
            self.failures -= 1
            raise ClientError({"Error": {"Code": self.code, "Message": "boom"}}, "PutObject")
        return self.inner.put_object(**kwargs)

    def get_object(self, **kwargs: Any) -> Any:
        return self.inner.get_object(**kwargs)

    def list_objects_v2(self, **kwargs: Any) -> Any:
        return self.inner.list_objects_v2(**kwargs)


def test_transient_errors_are_retried_with_backoff(s3: Any, tmp_path: Path) -> None:
    make_catalog(tmp_path, ("uno",))
    flaky = FlakyClient(s3, failures=2)
    delays: list[float] = []
    upload_catalog(flaky, BUCKET, tmp_path, retries=4, log=lambda _: None, sleep=delays.append)  # type: ignore[arg-type]
    assert delays == [1.0, 2.0]
    assert flaky.calls == 2 + 5
    assert s3.head_object(Bucket=BUCKET, Key="catalog/current.json")


def test_retries_are_capped_and_current_json_is_not_written(s3: Any, tmp_path: Path) -> None:
    make_catalog(tmp_path, ("uno",))
    flaky = FlakyClient(s3, failures=100)
    with pytest.raises(UploadError, match="after 3 attempt"):
        upload_catalog(flaky, BUCKET, tmp_path, retries=3, log=lambda _: None, sleep=lambda _: None)  # type: ignore[arg-type]
    assert flaky.calls == 3
    assert "Contents" not in s3.list_objects_v2(Bucket=BUCKET)


def test_fatal_errors_are_not_retried(s3: Any, tmp_path: Path) -> None:
    make_catalog(tmp_path, ("uno",))
    flaky = FlakyClient(s3, failures=100, code="AccessDenied")
    with pytest.raises(UploadError, match="after 1 attempt"):
        upload_catalog(flaky, BUCKET, tmp_path, retries=4, log=lambda _: None, sleep=lambda _: None)  # type: ignore[arg-type]
    assert flaky.calls == 1


class CorruptingClient(FlakyClient):
    """Stores a different body than the one sent, to prove the read-back check catches it."""

    def put_object(self, **kwargs: Any) -> Any:
        self.calls += 1
        kwargs["Body"] = b"x" + kwargs["Body"][1:]
        return self.inner.put_object(**kwargs)


def test_read_back_detects_a_corrupted_object(s3: Any, tmp_path: Path) -> None:
    make_catalog(tmp_path, ("uno",))
    with pytest.raises(UploadError, match="differs from the local file"):
        upload_catalog(
            CorruptingClient(s3, 0),  # type: ignore[arg-type]
            BUCKET,
            tmp_path,
            retries=2,
            log=lambda _: None,
            sleep=lambda _: None,
        )
    with pytest.raises(ClientError):
        s3.head_object(Bucket=BUCKET, Key="catalog/current.json")


def test_upload_without_build_output(s3: Any, tmp_path: Path) -> None:
    with pytest.raises(UploadError, match="run `catalog-builder build` first"):
        upload_catalog(s3, BUCKET, tmp_path)


def test_settings_never_expose_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = settings_from_env(ENV)
    assert "super-secret-value" not in repr(settings)
    assert "AKIATESTSECRETID" not in repr(settings)
    with pytest.raises(ConfigError, match="S3_REGION") as err:
        settings_from_env({k: v for k, v in ENV.items() if k != "S3_REGION"})
    assert "super-secret-value" not in str(err.value)


def test_make_client_uses_the_given_endpoint() -> None:
    client = make_client(settings_from_env(ENV))
    assert client.meta.endpoint_url == "http://localhost:9"


def test_download_group_sources_from_the_bucket(s3: Any, tmp_path: Path) -> None:
    s3.put_object(Bucket=BUCKET, Key="sources/cajas_musicales/a.step", Body=b"A")
    s3.put_object(Bucket=BUCKET, Key="sources/cajas_musicales/sub/b.step", Body=b"B")  # nested: ignored
    s3.put_object(Bucket=BUCKET, Key="sources/otro/c.step", Body=b"C")
    folder = download_group_sources(s3, BUCKET, "cajas_musicales", tmp_path)
    assert folder == tmp_path / "cajas_musicales"
    assert [p.name for p in folder.iterdir()] == ["a.step"]
    assert download_group_sources(s3, BUCKET, "vacio", tmp_path) is None


def test_prepare_sources_s3_and_local(s3: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s3.put_object(Bucket=BUCKET, Key="sources/cajas_musicales/a.step", Body=b"A")
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("S3_ENDPOINT")  # moto intercepts the default AWS endpoint
    monkeypatch.setenv("S3_ENDPOINT", "https://s3.us-east-1.amazonaws.com")
    sources, tmp = prepare_sources("s3://", ["cajas_musicales", "demo"], log=lambda _: None)
    try:
        assert tmp is not None
        assert (sources["cajas_musicales"] or Path("x")).joinpath("a.step").read_bytes() == b"A"
        assert sources["demo"] is None
    finally:
        assert tmp is not None
        tmp.cleanup()
    with pytest.raises(ConfigError, match="takes no bucket"):
        prepare_sources("s3://otro/prefijo", ["demo"])
    with pytest.raises(ConfigError, match="not found"):
        prepare_sources(str(tmp_path / "nope"), ["demo"])
    (tmp_path / "cajas_musicales").mkdir()
    local, none = prepare_sources(str(tmp_path), ["cajas_musicales", "demo"])
    assert none is None
    assert local["cajas_musicales"] == tmp_path / "cajas_musicales"
    assert local["demo"] == tmp_path
    assert local_sources_for(tmp_path, "otro") == tmp_path


class FailOnKeyClient(FlakyClient):
    """Fails every put of one object key with a transient error; everything else works."""

    def __init__(self, inner: Any, bad_key: str) -> None:
        super().__init__(inner, 0)
        self.bad_key = bad_key

    def put_object(self, **kwargs: Any) -> Any:
        self.calls += 1
        if kwargs["Key"] == self.bad_key:
            raise ClientError({"Error": {"Code": "InternalError", "Message": "boom"}}, "PutObject")
        return self.inner.put_object(**kwargs)


def test_manifest_failure_leaves_current_json_unwritten(s3: Any, tmp_path: Path) -> None:
    make_catalog(tmp_path, ("uno",))
    client = FailOnKeyClient(s3, f"catalog/{VERSION}/manifest.json")
    with pytest.raises(UploadError, match=r"manifest.json failed after 2 attempt"):
        upload_catalog(client, BUCKET, tmp_path, retries=2, log=lambda _: None, sleep=lambda _: None)  # type: ignore[arg-type]
    keys = {o["Key"] for o in s3.list_objects_v2(Bucket=BUCKET)["Contents"]}
    assert f"catalog/{VERSION}/demo/uno.pdf" in keys  # the model files went up first
    assert "catalog/current.json" not in keys
    assert f"catalog/{VERSION}/manifest.json" not in keys


def test_an_existing_version_is_never_overwritten(s3: Any, tmp_path: Path) -> None:
    make_catalog(tmp_path, ("uno",))
    upload_catalog(s3, BUCKET, tmp_path, log=lambda _: None)
    before = {o["Key"]: o["ETag"] for o in s3.list_objects_v2(Bucket=BUCKET)["Contents"]}
    rec = Recorder(s3)
    with pytest.raises(UploadError, match="already exists"):
        upload_catalog(s3, BUCKET, tmp_path, log=lambda _: None)
    assert rec.puts == []  # not a single write, `current.json` included
    assert {o["Key"]: o["ETag"] for o in s3.list_objects_v2(Bucket=BUCKET)["Contents"]} == before


def test_a_partial_earlier_upload_also_blocks_the_version(s3: Any, tmp_path: Path) -> None:
    make_catalog(tmp_path, ("uno",))
    s3.put_object(Bucket=BUCKET, Key=f"catalog/{VERSION}/demo/uno.pdf", Body=b"leftover")
    with pytest.raises(UploadError, match="already exists"):
        upload_catalog(s3, BUCKET, tmp_path, log=lambda _: None)
    assert s3.get_object(Bucket=BUCKET, Key=f"catalog/{VERSION}/demo/uno.pdf")["Body"].read() == b"leftover"


@pytest.mark.parametrize(
    "manifest",
    [
        "catalog/20200101T000000Z-aaaaaaa/manifest.json",  # another version
        f"catalog/{VERSION}/demo/uno.pdf",  # another file of the same version
        f"catalog/{VERSION}/../{VERSION}/manifest.json",
        f"/catalog/{VERSION}/manifest.json",
        "../manifest.json",
        f"catalog/{VERSION}/manifest.json/",
    ],
)
def test_the_pointer_must_name_exactly_the_manifest_of_its_version(
    s3: Any, tmp_path: Path, manifest: str
) -> None:
    make_catalog(tmp_path, ("uno",))
    pointer_path = tmp_path / "catalog" / "current.json"
    pointer = json.loads(pointer_path.read_text())
    pointer["manifest"] = manifest
    pointer_path.write_text(json.dumps(pointer))
    with pytest.raises(UploadError, match="manifest must be exactly"):
        upload_catalog(s3, BUCKET, tmp_path, log=lambda _: None)
    assert "Contents" not in s3.list_objects_v2(Bucket=BUCKET)


def test_the_pointer_version_must_be_well_formed(s3: Any, tmp_path: Path) -> None:
    make_catalog(tmp_path, ("uno",))
    pointer_path = tmp_path / "catalog" / "current.json"
    pointer_path.write_text(
        json.dumps({"schema_version": 1, "version": "../x", "manifest": "../x/manifest.json"})
    )
    with pytest.raises(UploadError, match="invalid version"):
        upload_catalog(s3, BUCKET, tmp_path, log=lambda _: None)


@pytest.mark.parametrize(
    "key",
    [
        "sources/g/..",
        "sources/g/../x.step",
        "sources/g/./x.step",
        "sources/g//x.step",
        "sources/g/a//b.step",
        "sources/g/..\\x.step",
    ],
)
def test_unsafe_source_keys_are_rejected(key: str) -> None:
    with pytest.raises(ConfigError, match="unsafe source key"):
        _source_name(key, "sources/g/")


def test_source_keys_outside_the_group_prefix_are_rejected() -> None:
    with pytest.raises(ConfigError, match="outside"):
        _source_name("sources/other/x.step", "sources/g/")


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("sources/g/", None),  # folder marker created by consoles
        ("sources/g/sub/", None),
        ("sources/g/sub/b.step", None),  # nested: flat folders only
        ("sources/g/Caja_v2.step", "Caja_v2.step"),
    ],
)
def test_safe_source_keys(key: str, expected: str | None) -> None:
    assert _source_name(key, "sources/g/") == expected


class _FakePaginator:
    def __init__(self, keys: list[str]) -> None:
        self.keys = keys

    def paginate(self, **_: Any) -> list[dict[str, Any]]:
        return [{"Contents": [{"Key": k} for k in self.keys]}]


class _FakeClient:
    def __init__(self, keys: list[str]) -> None:
        self.keys = keys
        self.downloads: list[str] = []

    def get_paginator(self, _: str) -> _FakePaginator:
        return _FakePaginator(self.keys)

    def download_file(self, bucket: str, key: str, dest: str) -> None:
        self.downloads.append(key)
        Path(dest).write_bytes(b"x")


def test_a_malicious_key_aborts_the_download_before_writing_it(tmp_path: Path) -> None:
    client = _FakeClient(["sources/g/ok.step", "sources/g/../escape.step"])
    with pytest.raises(ConfigError, match="unsafe source key"):
        download_group_sources(client, BUCKET, "g", tmp_path)  # type: ignore[arg-type]
    assert "sources/g/../escape.step" not in client.downloads
    assert not (tmp_path / "escape.step").exists()
