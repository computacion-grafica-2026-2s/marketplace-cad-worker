"""Where the source files (STEP) of the groups come from: a local folder or the bucket."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from catalog_builder.s3 import ConfigError, make_client, settings_from_env

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

S3_PREFIX = "sources"
S3_SCHEME = "s3://"


def sources_argument(cli_value: str | None) -> str | None:
    """`--sources` wins over CATALOG_SOURCES_DIR."""
    return cli_value or os.environ.get("CATALOG_SOURCES_DIR") or None


def local_sources_for(base: Path, group: str) -> Path:
    """`base/<group>` when it exists, else `base` itself (a folder that holds the group's files)."""
    nested = base / group
    return nested if nested.is_dir() else base


def _source_name(key: str, prefix: str) -> str | None:
    """File name of `key` inside `prefix` (`sources/<group>/`), None for entries to skip.

    Folder markers (`prefix` itself) and nested keys (`prefix` + `a/b.step`) are skipped: sources are a
    flat folder. Keys that try to leave the prefix are an error, never silently ignored.
    """
    if not key.startswith(prefix):
        raise ConfigError(f"source key outside {prefix!r}: {key!r}")
    name = key[len(prefix) :]
    if not name:
        return None
    segments = name.split("/")
    if segments[-1] == "":  # a folder marker such as `<prefix>sub/`
        segments = segments[:-1]
    if any(s in ("", ".", "..") or "\\" in s or "\x00" in s for s in segments):
        raise ConfigError(f"unsafe source key (empty, '.' or '..' segment): {key!r}")
    if len(segments) != 1 or name.endswith("/"):
        return None
    return name


def download_group_sources(client: S3Client, bucket: str, group: str, dest: Path) -> Path | None:
    """Download `sources/<group>/` into `dest/<group>`. Returns None when the prefix is empty."""
    prefix = f"{S3_PREFIX}/{group}/"
    target = dest / group
    count = 0
    paginator = client.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            key = obj["Key"]
            name = _source_name(key, prefix)
            if name is None:
                continue
            target.mkdir(parents=True, exist_ok=True)
            client.download_file(bucket, key, str(target / name))
            count += 1
    return target if count else None


def prepare_sources(
    argument: str | None,
    groups: Sequence[str],
    log: Callable[[str], None] = print,
) -> tuple[dict[str, Path | None], tempfile.TemporaryDirectory[str] | None]:
    """Resolve the source folder of each group. For `s3://` the caller must keep the returned temporary
    directory alive until the build ends."""
    if argument is None:
        return dict.fromkeys(groups), None
    if argument.startswith(S3_SCHEME):
        if argument.rstrip("/") != S3_SCHEME.rstrip("/"):
            raise ConfigError(
                "--sources s3:// takes no bucket or prefix: it uses S3_BUCKET and sources/<group>/"
            )
        settings = settings_from_env()
        client = make_client(settings)
        tmp = tempfile.TemporaryDirectory(prefix="catalog-sources-")
        result: dict[str, Path | None] = {}
        for group in groups:
            result[group] = download_group_sources(client, settings.bucket, group, Path(tmp.name))
            log(
                f"sources of {group}: {'downloaded from the bucket' if result[group] else 'none in the bucket'}"
            )
        return result, tmp
    base = Path(argument)
    if not base.is_dir():
        raise ConfigError(f"sources directory not found: {base}")
    return {g: local_sources_for(base, g) for g in groups}, None
