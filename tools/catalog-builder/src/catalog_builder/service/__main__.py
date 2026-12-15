"""Run the on-demand service with uvicorn.

    catalog-ondemand-service   (or: python -m catalog_builder.service)

Host and port come from ONDEMAND_HOST (default 0.0.0.0) and ONDEMAND_PORT (default 8081). The
service needs ONDEMAND_API_KEY and the S3_* variables (see .env.example).
"""

from __future__ import annotations

import os
import sys

from catalog_builder.service.app import create_app
from catalog_builder.service.config import ServiceConfigError, load_config


def main() -> int:
    try:
        config = load_config()
    except ServiceConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    import uvicorn

    host = os.environ.get("ONDEMAND_HOST", "0.0.0.0").strip()  # noqa: S104 (containerised service)
    try:
        port = int(os.environ.get("ONDEMAND_PORT", "8081"))
    except ValueError:
        print("error: ONDEMAND_PORT must be an integer", file=sys.stderr)
        return 2
    uvicorn.run(create_app(config), host=host, port=port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
