"""FastAPI app for the on-demand service.

Endpoints:
- ``GET /health`` -> ``{"status": "ok"}`` (no credential).
- ``POST /ondemand/model`` with ``{"template_id", "parameters"}`` and ``Authorization: Bearer <key>``
  -> ``{"key", "group", "glb_path", "cached", "parts"}``.

Error messages are safe diagnostics: they never contain file paths, the API key or storage details.
"""

from __future__ import annotations

import hmac
from collections.abc import Callable, Mapping

from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field

from catalog_builder.ondemand import (
    BuiltGlb,
    OnDemandError,
    build_single,
    ondemand_key,
)
from catalog_builder.ondemand_cache import CacheError, ObjectStore, get_or_build
from catalog_builder.service.config import ServiceConfig

Builder = Callable[[str, Mapping[str, str], float], BuiltGlb]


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
    builder: Builder = build_single,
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
        # The allowlist is the service's own config; the builder additionally enforces the hard-coded
        # on-demand allowlist (music-box excluded) and validates the parameters.
        if request.template_id not in config.template_allowlist:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="unknown template")
        try:
            built = builder(request.template_id, request.parameters, config.tolerance)
        except OnDemandError as exc:
            message = str(exc)
            if message.startswith("invalid parameters"):
                raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="invalid parameters") from None
            if "cannot be built on demand" in message:
                raise HTTPException(status.HTTP_404_NOT_FOUND, detail="unknown template") from None
            raise HTTPException(
                status.HTTP_500_INTERNAL_SERVER_ERROR, detail="cannot build the model"
            ) from None

        key = ondemand_key(built.group, built.key)
        try:
            store = store_factory()
            result = get_or_build(store, key, lambda: built.glb)
        except CacheError:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail="model storage is unavailable") from None
        return ModelResponse(
            key=built.key,
            group=built.group,
            glb_path=result.key,
            cached=result.cached,
            parts=[PartOut(name=p.name, label=p.label) for p in built.parts],
        )

    return app


def _constant_time_eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())
