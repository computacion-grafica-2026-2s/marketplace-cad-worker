"""Run the on-demand service with uvicorn.

    catalog-ondemand-service   (or: python -m catalog_builder.service)

Host comes from ONDEMAND_HOST (default 0.0.0.0). The port is ONDEMAND_PORT if set, otherwise PORT
(the variable Railway and other PaaS inject), otherwise 8081; that order keeps an explicit
ONDEMAND_PORT authoritative while letting Railway bind the service to the port it assigns. The
service needs ONDEMAND_API_KEY and the S3_* variables (see .env.example).
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping

from catalog_builder.service.app import create_app
from catalog_builder.service.config import ServiceConfigError, load_config

DEFAULT_PORT = 8081


def resolve_port(env: Mapping[str, str]) -> int:
    """Pick the listen port: ONDEMAND_PORT if set, else PORT (Railway), else the default.

    Raises ValueError if the chosen variable holds something that is not an integer; the caller
    reports the offending variable name.
    """
    for name in ("ONDEMAND_PORT", "PORT"):
        raw = env.get(name, "").strip()
        if raw:
            try:
                return int(raw)
            except ValueError as exc:
                raise ValueError(f"{name} must be an integer") from exc
    return DEFAULT_PORT


def main() -> int:
    try:
        config = load_config()
    except ServiceConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    import uvicorn

    host = os.environ.get("ONDEMAND_HOST", "0.0.0.0").strip()  # noqa: S104 (containerised service)
    try:
        port = resolve_port(os.environ)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    uvicorn.run(create_app(config), host=host, port=port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
