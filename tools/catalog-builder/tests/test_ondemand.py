"""On-demand single-model builder (Fase B) and the S3 cache (Fase C)."""

from __future__ import annotations

import pytest

from catalog_builder.ondemand import (
    ONDEMAND_TEMPLATES,
    OnDemandError,
    build_single,
    group_for_template,
    ondemand_key,
    ondemand_pdf_key,
    plan_build,
)
from catalog_builder.ondemand_cache import (
    PDF_CACHE_CONTROL,
    PDF_CONTENT_TYPE,
    CacheError,
    CacheResult,
    InMemoryObjectStore,
    get_or_build,
)

GLB_MAGIC = b"glTF"
PDF_MAGIC = b"%PDF-"


def test_ondemand_allowlist_excludes_the_music_box() -> None:
    assert frozenset({"interior-study", "exterior-study"}) == ONDEMAND_TEMPLATES
    with pytest.raises(OnDemandError, match="cannot be built on demand"):
        group_for_template("music-box")
    with pytest.raises(OnDemandError, match="cannot be built on demand"):
        group_for_template("nope")


def test_group_for_template_resolves_the_furniture_groups() -> None:
    assert group_for_template("interior-study").group == "muebles_interior"
    assert group_for_template("exterior-study").group == "muebles_exterior"


def test_ondemand_key_is_canonical() -> None:
    assert ondemand_key("muebles_interior", "con-roble-l175-a90") == (
        "catalog/ondemand/muebles_interior/con-roble-l175-a90.glb"
    )


def test_ondemand_pdf_key_is_canonical() -> None:
    assert ondemand_pdf_key("muebles_interior", "con-roble-l175-a90") == (
        "catalog/ondemand/muebles_interior/con-roble-l175-a90.pdf"
    )


def test_build_single_interior_produces_a_glb_with_the_numeric_key() -> None:
    built = build_single(
        "interior-study", {"cajon": "con", "acabado": "roble", "largo": "175", "ancho": "90"}
    )
    assert built.group == "muebles_interior"
    assert built.key == "con-roble-l175-a90"
    assert built.bucket_key == "catalog/ondemand/muebles_interior/con-roble-l175-a90.glb"
    assert built.glb[:4] == GLB_MAGIC
    assert len(built.glb) > 1000
    assert all(p.name and p.label for p in built.parts)


def test_build_single_exterior_produces_a_glb_with_the_numeric_key() -> None:
    built = build_single(
        "exterior-study",
        {
            "forma": "rectangular",
            "capacidad": "6",
            "sombrilla": "ninguna",
            "acabado": "madera",
            "largo": "200",
            "ancho": "120",
        },
    )
    assert built.group == "muebles_exterior"
    assert built.key == "rectangular-6-ninguna-madera-l200-a120"
    assert built.glb[:4] == GLB_MAGIC


def test_plan_build_resolves_the_key_without_building() -> None:
    """`plan_build` validates and computes the group/key but does NOT run build123d yet.

    This is what lets the service form the cache key and consult the store before any (expensive) build;
    the build happens only when `plan.build()` is called, i.e. on a cache miss.
    """
    plan = plan_build("interior-study", {"cajon": "con", "acabado": "roble", "largo": "175", "ancho": "90"})
    assert plan.group == "muebles_interior"
    assert plan.key == "con-roble-l175-a90"
    assert plan.bucket_key == "catalog/ondemand/muebles_interior/con-roble-l175-a90.glb"
    # Only now does the build run and produce the GLB.
    built = plan.build()
    assert built.glb[:4] == GLB_MAGIC
    assert built.key == "con-roble-l175-a90"


def test_plan_build_with_pdf_produces_a_valid_pdf_from_the_same_model() -> None:
    """A `with_pdf=True` build produces both the GLB and a real plano técnico PDF from one mesh.

    This exercises the real pipeline (`technical_drawing` + `build_pdf`), so it needs the IDTFConverter
    (CATALOG_IDTF_CONVERTER). The GLB-only contract is unchanged: `pdf` is None without `with_pdf`.
    """
    glb_only = plan_build(
        "interior-study", {"cajon": "con", "acabado": "roble", "largo": "175", "ancho": "90"}
    ).build()
    assert glb_only.pdf is None  # Part-3 GLB-only path is untouched

    built = plan_build(
        "interior-study",
        {"cajon": "con", "acabado": "roble", "largo": "175", "ancho": "90"},
        with_pdf=True,
    ).build()
    assert built.glb[:4] == GLB_MAGIC
    assert built.pdf is not None
    assert built.pdf[:5] == PDF_MAGIC
    assert len(built.pdf) > 20_000  # a real multi-sheet plano técnico, not a stub
    assert built.pdf_bucket_key == "catalog/ondemand/muebles_interior/con-roble-l175-a90.pdf"


def test_pdf_is_cached_under_the_pdf_key_and_a_hit_does_not_rebuild() -> None:
    store = InMemoryObjectStore()
    plan = plan_build(
        "interior-study",
        {"cajon": "con", "acabado": "roble", "largo": "175", "ancho": "90"},
        with_pdf=True,
    )
    assert plan.pdf_bucket_key == "catalog/ondemand/muebles_interior/con-roble-l175-a90.pdf"

    built = plan.build()
    assert built.pdf is not None
    pdf_bytes = built.pdf
    miss = get_or_build(store, plan.pdf_bucket_key, lambda: pdf_bytes, PDF_CONTENT_TYPE, PDF_CACHE_CONTROL)
    assert miss.cached is False
    assert miss.glb[:5] == PDF_MAGIC  # `CacheResult.glb` carries the stored body of any artefact
    assert store.puts == [plan.pdf_bucket_key]

    def _rebuilt() -> bytes:
        raise AssertionError("rebuilt")

    hit = get_or_build(store, plan.pdf_bucket_key, _rebuilt, PDF_CONTENT_TYPE, PDF_CACHE_CONTROL)
    assert hit.cached is True
    assert hit.glb == pdf_bytes
    assert store.puts == [plan.pdf_bucket_key]  # no second upload


def test_plan_build_validates_before_building() -> None:
    with pytest.raises(OnDemandError, match="invalid parameters"):
        plan_build("interior-study", {"cajon": "con"})
    with pytest.raises(OnDemandError, match="cannot be built on demand"):
        plan_build("music-box", {"diseno": "llamas", "tamano": "grande"})


def test_build_single_rejects_the_music_box() -> None:
    with pytest.raises(OnDemandError, match="cannot be built on demand"):
        build_single("music-box", {"diseno": "llamas", "tamano": "grande"})


def test_build_single_rejects_invalid_parameters() -> None:
    with pytest.raises(OnDemandError, match="invalid parameters"):
        build_single("interior-study", {"cajon": "con", "acabado": "roble", "largo": "5"})
    with pytest.raises(OnDemandError, match="invalid parameters"):
        build_single("interior-study", {"cajon": "con"})


def test_cache_miss_builds_uploads_and_verifies() -> None:
    store = InMemoryObjectStore()
    key = "catalog/ondemand/muebles_interior/con-roble-l175-a90.glb"
    calls = 0

    def produce() -> bytes:
        nonlocal calls
        calls += 1
        return b"glTF-fake-model"

    result = get_or_build(store, key, produce)
    assert result == CacheResult(key=key, glb=b"glTF-fake-model", cached=False)
    assert calls == 1
    assert store.puts == [key]


def test_cache_hit_returns_without_rebuilding() -> None:
    store = InMemoryObjectStore()
    key = "catalog/ondemand/muebles_interior/con-roble-l175-a90.glb"
    store.seed(key, b"glTF-cached-model")

    def produce() -> bytes:  # must not be called on a hit
        raise AssertionError("produce() should not run on a cache hit")

    result = get_or_build(store, key, produce)
    assert result.cached is True
    assert result.glb == b"glTF-cached-model"
    assert store.puts == []  # nothing was uploaded


def test_corrupt_cached_object_is_rebuilt() -> None:
    store = InMemoryObjectStore()
    key = "catalog/ondemand/muebles_exterior/x.glb"
    # Poke a mismatching sha256 directly so the stored object fails verification.
    from catalog_builder.ondemand_cache import StoredObject

    store._objects[key] = StoredObject(body=b"real", size_bytes=4, sha256="deadbeef")
    result = get_or_build(store, key, lambda: b"fresh")
    assert result.cached is False
    assert result.glb == b"fresh"
    assert store.puts == [key]


def test_in_memory_store_round_trips_and_reports_metadata() -> None:
    store = InMemoryObjectStore()
    store.put("k", b"body", "model/gltf-binary", "immutable")
    obj = store.get("k")
    assert obj is not None
    assert obj.body == b"body"
    assert obj.size_bytes == 4
    assert store.gets == ["k"]


def test_s3_object_store_put_read_back_and_miss(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real adapter (over moto) returns None for a miss, stores + verifies on a put, then hits."""
    import boto3
    from moto import mock_aws

    from catalog_builder.ondemand_cache import S3ObjectStore, get_or_build

    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    bucket = "ondemand-test"
    key = "catalog/ondemand/muebles_interior/con-roble-l175-a90.glb"
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=bucket)
        store = S3ObjectStore(client=client, bucket=bucket)
        assert store.get(key) is None  # a miss

        first = get_or_build(store, key, lambda: b"glTF-body-123")
        assert first.cached is False
        assert store.puts == [key]
        head = client.head_object(Bucket=bucket, Key=key)
        assert head["ContentType"] == "model/gltf-binary"
        assert head["CacheControl"] == "public, max-age=31536000, immutable"

        second = get_or_build(store, key, lambda: (_ for _ in ()).throw(AssertionError("rebuilt")))
        assert second.cached is True
        assert second.glb == b"glTF-body-123"


def test_s3_object_store_surfaces_a_corrupting_put(monkeypatch: pytest.MonkeyPatch) -> None:
    import boto3
    from moto import mock_aws

    from catalog_builder.ondemand_cache import S3ObjectStore

    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket="ondemand-test")

        class Corrupting:
            def put_object(self, **kwargs: object) -> object:
                return client.put_object(**{**kwargs, "Body": b"tampered"})  # type: ignore[arg-type]

            def get_object(self, **kwargs: object) -> object:
                return client.get_object(**kwargs)  # type: ignore[arg-type]

        store = S3ObjectStore(client=Corrupting(), bucket="ondemand-test")  # type: ignore[arg-type]
        with pytest.raises(CacheError, match="differs from the built file"):
            store.put("k", b"original", "model/gltf-binary", "immutable")
