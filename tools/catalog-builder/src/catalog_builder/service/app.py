"""FastAPI app for the on-demand service.

Endpoints:
- ``GET /health`` -> ``{"status": "ok"}`` (no credential).
- ``POST /ondemand/model`` with ``{"template_id", "parameters"}`` and ``Authorization: Bearer <key>``
  -> ``{"key", "group", "glb_path", "cached", "parts"}``.

The key/group are resolved (and the parameters validated) WITHOUT building; the S3 cache is consulted
first and the build123d build runs only on a cache miss, as the cache's lazy ``produce`` callback. So a
cache hit returns instantly and concurrent requests for the same new size do not each rebuild. Because
``parts`` come from the built model, a pure cache HIT returns ``parts: []`` (the GLB already carries the
geometry; the viewer needs no part labels to render). A cache MISS, which did build, returns the labels.

Error messages are safe diagnostics: they never contain file paths, the API key or storage details.
"""

from __future__ import annotations

import hmac
from collections.abc import Callable, Mapping

from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field

from catalog_builder.ondemand import (
    BuildPlan,
    BuiltGlb,
    OnDemandError,
    plan_build,
)
from catalog_builder.ondemand_cache import CacheError, ObjectStore, get_or_build
from catalog_builder.service.config import ServiceConfig

# A planner resolves (template_id, params, tolerance) to a BuildPlan WITHOUT building: the service needs
# the key before the build so a cache hit never pays the build123d cost. `plan_build` is the default.
Planner = Callable[[str, Mapping[str, str], float], BuildPlan]


class ModelRequest(BaseModel):
    template_id: str = Field(min_length=1)
    parameters: dict[str, str] = Field(default_factory=dict)


class PartOut(BaseModel):
    name: str
    label: str


class ModelResponse(BaseModel):
    key: str
    group: str
    glb_path: str
    cached: bool
    parts: list[PartOut]


def _default_store_factory() -> ObjectStore:
    from catalog_builder.ondemand_cache import S3ObjectStore
    from catalog_builder.s3 import make_client, settings_from_env

    settings = settings_from_env()
    return S3ObjectStore(client=make_client(settings), bucket=settings.bucket)


def create_app(
    config: ServiceConfig,
    store_factory: Callable[[], ObjectStore] = _default_store_factory,
    planner: Planner = plan_build,
) -> FastAPI:
    app = FastAPI(title="catalog on-demand service", docs_url=None, redoc_url=None, openapi_url=None)

    def require_bearer(authorization: str | None = Header(default=None)) -> None:
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not token or not _constant_time_eq(token, config.api_key.reveal()):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="invalid or missing credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/ondemand/model", response_model=ModelResponse, dependencies=[Depends(require_bearer)])
    def ondemand_model(request: ModelRequest) -> ModelResponse:
        # The allowlist is the service's own config; the planner additionally enforces the hard-coded
        # on-demand allowlist (music-box excluded) and validates the parameters.
        if request.template_id not in config.template_allowlist:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="unknown template")
        # Resolve the group/key (and validate the parameters) WITHOUT building. This gives us the cache
        # key so the store is consulted first; the build runs only on a miss.
        try:
            plan = planner(request.template_id, request.parameters, config.tolerance)
        except OnDemandError as exc:
            message = str(exc)
            if message.startswith("invalid parameters"):
                raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="invalid parameters") from None
            if "cannot be built on demand" in message:
                raise HTTPException(status.HTTP_404_NOT_FOUND, detail="unknown template") from None
            raise HTTPException(
                status.HTTP_500_INTERNAL_SERVER_ERROR, detail="cannot build the model"
            ) from None

        # `build()` is the lazy producer: `get_or_build` calls it only on a cache miss, so a hit returns
        # the stored bytes without paying the build123d cost. We capture the built model's part labels
        # when (and only when) a build actually happened.
        built: BuiltGlb | None = None

        def produce() -> bytes:
            nonlocal built
            built = plan.build()
            return built.glb

        try:
            store = store_factory()
            result = get_or_build(store, plan.bucket_key, produce)
        except OnDemandError:
            # A build failure surfaced from the lazy `produce` callback (bad source, etc.).
            raise HTTPException(
                status.HTTP_500_INTERNAL_SERVER_ERROR, detail="cannot build the model"
            ) from None
        except CacheError:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail="model storage is unavailable") from None

        # On a cache hit nothing was built, so there are no part labels to report (the GLB already carries
        # the geometry the viewer renders); on a miss we return the labels from the model we just built.
        parts = [PartOut(name=p.name, label=p.label) for p in built.parts] if built is not None else []
        return ModelResponse(
            key=plan.key,
            group=plan.group,
            glb_path=result.key,
            cached=result.cached,
            parts=parts,
        )

    return app


def _constant_time_eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())
