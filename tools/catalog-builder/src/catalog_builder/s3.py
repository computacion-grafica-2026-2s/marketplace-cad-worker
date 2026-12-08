"""S3 access shared by `upload` and by the `--sources s3://` download. Credentials come from the
environment only and are never printed."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import boto3
from botocore.config import Config

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

REQUIRED_VARS = ("S3_ENDPOINT", "S3_BUCKET", "S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY", "S3_REGION")


class ConfigError(Exception):
    """Missing or invalid configuration."""


@dataclass(frozen=True)
class S3Settings:
    endpoint: str
    bucket: str
    access_key_id: str = field(repr=False)
    secret_access_key: str = field(repr=False)
    region: str

    def __repr__(self) -> str:  # never show the keys, even in a traceback
        return f"S3Settings(endpoint={self.endpoint!r}, bucket={self.bucket!r}, region={self.region!r})"


def settings_from_env(env: Mapping[str, str] | None = None) -> S3Settings:
    env = os.environ if env is None else env
    missing = [name for name in REQUIRED_VARS if not env.get(name)]
    if missing:
        raise ConfigError("missing environment variables: " + ", ".join(missing))
    return S3Settings(
        endpoint=env["S3_ENDPOINT"],
        bucket=env["S3_BUCKET"],
        access_key_id=env["S3_ACCESS_KEY_ID"],
        secret_access_key=env["S3_SECRET_ACCESS_KEY"],
        region=env["S3_REGION"],
    )


def make_client(settings: S3Settings) -> S3Client:
    """boto3 client with its own retry layer disabled in favour of ours (explicit, capped, logged)."""
    return boto3.client(
        "s3",
        endpoint_url=settings.endpoint,
        region_name=settings.region,
        aws_access_key_id=settings.access_key_id,
        aws_secret_access_key=settings.secret_access_key,
        config=Config(
            retries={"max_attempts": 1, "mode": "standard"},
            connect_timeout=15,
            read_timeout=60,
            signature_version="s3v4",
        ),
    )
