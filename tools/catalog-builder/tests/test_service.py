"""On-demand HTTP service: credential check, allowlist, caching and error contract."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping

import pytest
from fastapi.testclient import TestClient

from catalog_builder.ondemand import BuildPlan, BuiltGlb, OnDemandError, PartLabel
from catalog_builder.ondemand_cache import InMemoryObjectStore
from catalog_builder.service.__main__ import DEFAULT_PORT, resolve_port
from catalog_builder.service.app import create_app
from catalog_builder.service.config import Secret, ServiceConfig, ServiceConfigError, load_config

API_KEY = "test-shared-key"
FAKE_PDF = b"%PDF-fake"
FAKE_PDF_SHA256 = hashlib.sha256(FAKE_PDF).hexdigest()


class _FakePlanner:
    """Stand-in for `plan_build`: no build123d, but the same validation, key and lazy-build behaviour.

    `builds` records every GLB build that actually ran, so a test can assert that a cache HIT never
    triggers a build. Resolving the plan (validation + key) happens eagerly, like the real planner; the
    GLB build is deferred to `plan.build()`, which the cache calls only on a miss.
    """

    def __init__(self) -> None:
        self.builds: list[str] = []

    def __call__(
        self,
        template_id: str,
        params: Mapping[str, str],
        tolerance: float,
        *,
        with_pdf: bool = False,
    ) -> BuildPlan:
        del tolerance
        if template_id == "music-box":
            raise OnDemandError(f"template {template_id!r} cannot be built on demand")
        if "largo" not in params:
            raise OnDemandError(f"invalid parameters for {template_id!r}: largo is required")
        group = "muebles_interior" if template_id == "interior-study" else "muebles_exterior"
        key = f"con-roble-l{params['largo']}-a{params.get('ancho', '90')}"

        def produce() -> BuiltGlb:
            self.builds.append(key)
            return BuiltGlb(
                group=group,
                key=key,
                glb=b"glTF-fake",
                parts=[PartLabel("Tablero", "Tablero")],
                pdf=b"%PDF-fake" if with_pdf else None,
            )

        return BuildPlan(group=group, key=key, _produce=produce)


@pytest.fixture
def planner() -> _FakePlanner:
    return _FakePlanner()


@pytest.fixture
def store() -> InMemoryObjectStore:
    return InMemoryObjectStore()


@pytest.fixture
def client(planner: _FakePlanner, store: InMemoryObjectStore) -> TestClient:
    config = ServiceConfig(
        api_key=Secret(API_KEY),
        template_allowlist=frozenset({"interior-study", "exterior-study"}),
        tolerance=0.1,
    )
    app = create_app(config, store_factory=lambda: store, planner=planner)
    app.state.store = store  # expose for assertions
    return TestClient(app)


def _auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {API_KEY}"}


def test_health_needs_no_credential(client: TestClient) -> None:
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_valid_interior_request_returns_the_contract(client: TestClient) -> None:
    res = client.post(
        "/ondemand/model",
        headers=_auth(),
        json={
            "template_id": "interior-study",
            "parameters": {"cajon": "con", "acabado": "roble", "largo": "175", "ancho": "90"},
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body == {
        "key": "con-roble-l175-a90",
        "group": "muebles_interior",
        "glb_path": "catalog/ondemand/muebles_interior/con-roble-l175-a90.glb",
        "cached": False,
        "parts": [{"name": "Tablero", "label": "Tablero"}],
        "pdf_path": "catalog/ondemand/muebles_interior/con-roble-l175-a90.pdf",
        "pdf_size_bytes": len(FAKE_PDF),
        "pdf_sha256": FAKE_PDF_SHA256,
    }


def test_second_request_for_the_same_key_is_cached(
    client: TestClient, planner: _FakePlanner, store: InMemoryObjectStore
) -> None:
    payload = {"template_id": "exterior-study", "parameters": {"largo": "200", "ancho": "120"}}
    first = client.post("/ondemand/model", headers=_auth(), json=payload)
    assert first.json()["cached"] is False
    # The miss built exactly once (one mesh) and uploaded BOTH the GLB and the PDF.
    assert planner.builds == ["con-roble-l200-a120"]
    assert store.puts == [
        "catalog/ondemand/muebles_exterior/con-roble-l200-a120.glb",
        "catalog/ondemand/muebles_exterior/con-roble-l200-a120.pdf",
    ]
    assert first.json()["pdf_path"] == "catalog/ondemand/muebles_exterior/con-roble-l200-a120.pdf"

    second = client.post("/ondemand/model", headers=_auth(), json=payload)
    assert second.status_code == 200
    assert second.json()["cached"] is True
    assert second.json()["glb_path"] == "catalog/ondemand/muebles_exterior/con-roble-l200-a120.glb"
    # The hit served both artefacts WITHOUT rebuilding: no new build, no new upload.
    assert planner.builds == ["con-roble-l200-a120"]
    assert store.puts == [
        "catalog/ondemand/muebles_exterior/con-roble-l200-a120.glb",
        "catalog/ondemand/muebles_exterior/con-roble-l200-a120.pdf",
    ]
    assert second.json()["pdf_path"] == "catalog/ondemand/muebles_exterior/con-roble-l200-a120.pdf"
    assert second.json()["pdf_sha256"] == FAKE_PDF_SHA256


def test_a_cache_hit_does_not_rebuild_and_returns_no_parts(
    client: TestClient, planner: _FakePlanner, store: InMemoryObjectStore
) -> None:
    """A cache HIT must return instantly WITHOUT running the build (the blocking-issue regression test).

    Pre-seed the store (BOTH the GLB and the PDF) so the very first request is a hit for both artefacts;
    the planner's build callback must never run and no upload must happen. On a pure hit there is no
    built model, so `parts` is empty while the rest of the contract (key, group, glb_path, cached) is
    intact, and the PDF is served from storage (its size+sha256 come from the cached bytes).
    """
    key = "catalog/ondemand/muebles_interior/con-roble-l175-a90.glb"
    pdf_key = "catalog/ondemand/muebles_interior/con-roble-l175-a90.pdf"
    store.seed(key, b"glTF-already-cached")
    store.seed(pdf_key, FAKE_PDF)
    payload = {
        "template_id": "interior-study",
        "parameters": {"cajon": "con", "acabado": "roble", "largo": "175", "ancho": "90"},
    }

    res = client.post("/ondemand/model", headers=_auth(), json=payload)

    assert res.status_code == 200, res.text
    assert planner.builds == []  # the build123d builder was NOT invoked on a hit
    assert store.puts == []  # nothing was uploaded
    assert res.json() == {
        "key": "con-roble-l175-a90",
        "group": "muebles_interior",
        "glb_path": key,
        "cached": True,
        "parts": [],
        "pdf_path": pdf_key,
        "pdf_size_bytes": len(FAKE_PDF),
        "pdf_sha256": FAKE_PDF_SHA256,
    }


def test_missing_credential_is_401(client: TestClient) -> None:
    res = client.post(
        "/ondemand/model",
        json={"template_id": "interior-study", "parameters": {"largo": "175"}},
    )
    assert res.status_code == 401
    assert res.json()["detail"] == "invalid or missing credentials"


def test_wrong_credential_is_401(client: TestClient) -> None:
    res = client.post(
        "/ondemand/model",
        headers={"Authorization": "Bearer wrong"},
        json={"template_id": "interior-study", "parameters": {"largo": "175"}},
    )
    assert res.status_code == 401


def test_unknown_template_is_404(client: TestClient) -> None:
    res = client.post(
        "/ondemand/model",
        headers=_auth(),
        json={"template_id": "drone-chassis", "parameters": {"largo": "175"}},
    )
    assert res.status_code == 404
    assert res.json()["detail"] == "unknown template"


def test_music_box_is_refused(client: TestClient) -> None:
    # It is not in the service allowlist, so the request is rejected before any build.
    res = client.post(
        "/ondemand/model",
        headers=_auth(),
        json={"template_id": "music-box", "parameters": {"diseno": "llamas", "tamano": "grande"}},
    )
    assert res.status_code == 404


def test_invalid_parameters_is_400(client: TestClient) -> None:
    res = client.post(
        "/ondemand/model",
        headers=_auth(),
        json={"template_id": "interior-study", "parameters": {"acabado": "roble"}},
    )
    assert res.status_code == 400
    assert res.json()["detail"] == "invalid parameters"


def test_safe_error_messages_leak_nothing(client: TestClient) -> None:
    res = client.post(
        "/ondemand/model",
        headers=_auth(),
        json={"template_id": "interior-study", "parameters": {"acabado": "roble"}},
    )
    assert API_KEY not in res.text
    assert "/" not in res.json()["detail"]


def test_config_requires_the_api_key() -> None:
    with pytest.raises(ServiceConfigError, match="ONDEMAND_API_KEY is required"):
        load_config({})


def test_config_refuses_the_music_box_in_the_allowlist() -> None:
    with pytest.raises(ServiceConfigError, match="must not contain 'music-box'"):
        load_config({"ONDEMAND_API_KEY": "k", "ONDEMAND_TEMPLATE_ALLOWLIST": "interior-study,music-box"})


def test_config_defaults_to_the_ondemand_templates() -> None:
    config = load_config({"ONDEMAND_API_KEY": "k"})
    assert config.template_allowlist == frozenset({"interior-study", "exterior-study"})
    assert config.tolerance == 0.1
    assert "k" not in repr(config)  # the key never shows in a repr


def test_resolve_port_prefers_ondemand_port_over_port() -> None:
    # ONDEMAND_PORT stays authoritative when both are set (explicit beats the injected default).
    assert resolve_port({"ONDEMAND_PORT": "8081", "PORT": "9099"}) == 8081


def test_resolve_port_falls_back_to_railway_port() -> None:
    # Railway only injects PORT; the service must listen there.
    assert resolve_port({"PORT": "9099"}) == 9099


def test_resolve_port_defaults_when_nothing_is_set() -> None:
    assert resolve_port({}) == DEFAULT_PORT
    # An empty/blank value is treated as unset, so PORT still wins over the default.
    assert resolve_port({"ONDEMAND_PORT": "  ", "PORT": "9099"}) == 9099


def test_resolve_port_rejects_a_non_integer() -> None:
    with pytest.raises(ValueError, match="PORT must be an integer"):
        resolve_port({"PORT": "abc"})
    with pytest.raises(ValueError, match="ONDEMAND_PORT must be an integer"):
        resolve_port({"ONDEMAND_PORT": "abc"})
