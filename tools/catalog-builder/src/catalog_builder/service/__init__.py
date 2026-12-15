"""On-demand HTTP service: build a GLB at a free size, cache it in S3 and return its key.

The backend (which has no build123d) calls `POST /ondemand/model` synchronously with a bearer
credential. The service resolves the template through an allowlist, validates the parameters, serves a
cached GLB when one exists and otherwise builds + caches it, then returns the canonical bucket key.
"""

from __future__ import annotations

from catalog_builder.service.app import create_app
from catalog_builder.service.config import ServiceConfig, ServiceConfigError, load_config

__all__ = ["ServiceConfig", "ServiceConfigError", "create_app", "load_config"]
