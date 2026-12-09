"""Command line: build, verify, upload, list, check-domain."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from catalog_builder.domain import DomainError
from catalog_builder.groups import BuildError, create_group, resolve_group_names
from catalog_builder.manifest import ManifestError
from catalog_builder.s3 import ConfigError


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="catalog-builder", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="generate PDF 3D, GLB, poster and manifest for the groups")
    build.add_argument("--group", required=True, help="group name, comma-separated list, or `all`")
    build.add_argument("--out", required=True, type=Path, help="output folder (mirrors the bucket layout)")
    build.add_argument(
        "--tolerance", type=float, default=0.1, help="tessellation deflection in mm (default 0.1)"
    )
    build.add_argument("--jobs", type=int, default=1, help="worker processes (each needs ~0.9 GB); default 1")
    build.add_argument(
        "--sources", help="folder with the source files, or `s3://` (default: CATALOG_SOURCES_DIR)"
    )
    build.add_argument("--version", help="fixed version YYYYMMDDTHHMMSSZ-<sha7> (default: now + git sha)")

    check = sub.add_parser("verify", help="check an output folder against its manifest (offline)")
    check.add_argument("--out", required=True, type=Path)

    up = sub.add_parser("upload", help="upload an output folder to the S3 bucket (S3_* variables)")
    up.add_argument("--out", required=True, type=Path)
    up.add_argument("--retries", type=int, default=4, help="attempts per object (default 4)")

    ls = sub.add_parser("list", help="list the combinations of each group")
    ls.add_argument("--group", default="all", help="group name, comma-separated list, or `all`")
    ls.add_argument(
        "--json", action="store_true", help="print the domain (templates, parameters, values) as JSON"
    )
    dom = sub.add_parser(
        "check-domain", help="compare the builder domain with another file in the `list --json` format"
    )
    dom.add_argument("--domains", required=True, type=Path, help="JSON file to compare against")
    return parser


def _cmd_list(args: argparse.Namespace) -> int:
    if args.json:
        from catalog_builder.domain import builder_domain, dumps

        sys.stdout.write(dumps(builder_domain(args.group)))
        return 0
    for name in resolve_group_names(args.group):
        group = create_group(name)
        combos = group.combinations()
        print(f"{group.group} (template_id={group.template_id}): {len(combos)} combinations")
        for c in combos:
            params = " ".join(f"{k}={v}" for k, v in c.params.items())
            print(f"  {c.key}  {params}")
    return 0


def _cmd_check_domain(args: argparse.Namespace) -> int:
    from catalog_builder.domain import builder_domain, compare_domains, load_domain, order_warnings

    other = load_domain(args.domains)
    mine = builder_domain()
    name = str(args.domains)
    for line in order_warnings(mine, other, name):
        print(f"warning: {line}")
    problems = compare_domains(mine, other, name)
    if problems:
        print(f"domain mismatch between the builder and {name}:", file=sys.stderr)
        for line in problems:
            print(f"  - {line}", file=sys.stderr)
        return 1
    count = sum(entry["combinations"] for entry in mine.values())
    print(f"ok: {len(mine)} templates, {count} combinations match {name}")
    return 0


def _cmd_build(args: argparse.Namespace) -> int:
    from catalog_builder.pipeline import build_catalog, resolve_version
    from catalog_builder.sources import prepare_sources, sources_argument

    if args.tolerance <= 0 or args.jobs < 1:
        raise ConfigError("--tolerance must be > 0 and --jobs >= 1")
    names = resolve_group_names(args.group)
    version = resolve_version(args.version)
    sources, tmp = prepare_sources(sources_argument(args.sources), names)
    try:
        report = build_catalog(names, args.out, sources, version, args.tolerance, args.jobs)
    finally:
        if tmp is not None:
            tmp.cleanup()
    if report.stats:
        pdfs = [s.pdf_bytes for s in report.stats]
        glbs = [s.glb_bytes for s in report.stats]
        print(
            f"{len(report.stats)} ok in {report.seconds}s, peak RSS ~{report.peak_rss_mb} MB; "
            f"PDF {min(pdfs) // 1024}-{max(pdfs) // 1024} KB, GLB {min(glbs) // 1024}-{max(glbs) // 1024} KB"
        )
    if report.errors:
        print(f"{len(report.errors)} combination(s) failed; no manifest was written:", file=sys.stderr)
        for line in report.errors:
            print(f"  {line}", file=sys.stderr)
        return 1
    print(f"manifest: {args.out}/catalog/{version}/manifest.json")
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    from catalog_builder.check import verify_catalog

    res = verify_catalog(args.out)
    for w in res.warnings:
        print(f"warning: {w}")
    if not res.ok:
        for p in res.problems:
            print(f"problem: {p}", file=sys.stderr)
        return 1
    print(f"ok: version {res.version}, {res.models} models verified")
    return 0


def _cmd_upload(args: argparse.Namespace) -> int:
    from catalog_builder.s3 import make_client, settings_from_env
    from catalog_builder.upload import UploadError, upload_catalog

    settings = settings_from_env()
    print(f"uploading to bucket {settings.bucket!r} at {settings.endpoint}")
    try:
        upload_catalog(make_client(settings), settings.bucket, args.out, retries=max(1, args.retries))
    except UploadError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    handlers = {
        "build": _cmd_build,
        "verify": _cmd_verify,
        "upload": _cmd_upload,
        "list": _cmd_list,
        "check-domain": _cmd_check_domain,
    }
    try:
        return handlers[args.command](args)
    except (ConfigError, ValueError, BuildError, ManifestError, DomainError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
