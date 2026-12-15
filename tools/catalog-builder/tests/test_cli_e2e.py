"""The real CLI, as a subprocess, against a simulated S3 server (moto) over HTTP. No STEP, no internet."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto.server import ThreadedMotoServer

from catalog_builder.cli import main
from catalog_builder.groups import BuildError

BUCKET = "catalog-e2e"
SECRET = "e2e-secret-key-value"


@pytest.fixture
def moto_endpoint() -> Iterator[str]:
    server = ThreadedMotoServer(port=0)
    server.start()
    host, port = server.get_host_and_port()
    try:
        yield f"http://{host}:{port}"
    finally:
        server.stop()


def run_cli(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    full_env = {**os.environ, **(env or {})}
    return subprocess.run(
        [sys.executable, "-m", "catalog_builder.cli", *args],
        capture_output=True,
        text=True,
        env=full_env,
        timeout=300,
        check=False,
    )


@pytest.mark.usefixtures("needs_u3d")
def test_demo_build_verify_upload_against_simulated_s3(tmp_path: Path, moto_endpoint: str) -> None:
    out = tmp_path / "out"
    version = "20261208T153000Z-abc1234"
    built = run_cli("build", "--group", "demo", "--out", str(out), "--tolerance", "0.5", "--version", version)
    assert built.returncode == 0, built.stderr
    assert "2 ok" in built.stdout

    checked = run_cli("verify", "--out", str(out))
    assert checked.returncode == 0, checked.stderr
    assert "2 models verified" in checked.stdout

    env = {
        "S3_ENDPOINT": moto_endpoint,
        "S3_BUCKET": BUCKET,
        "S3_ACCESS_KEY_ID": "e2e-access-key",
        "S3_SECRET_ACCESS_KEY": SECRET,
        "S3_REGION": "us-east-1",
    }
    client: Any = boto3.client(
        "s3",
        endpoint_url=moto_endpoint,
        region_name="us-east-1",
        aws_access_key_id="e2e-access-key",
        aws_secret_access_key=SECRET,
    )
    client.create_bucket(Bucket=BUCKET)
    uploaded = run_cli("upload", "--out", str(out), env=env)
    assert uploaded.returncode == 0, uploaded.stderr
    assert SECRET not in uploaded.stdout + uploaded.stderr

    keys = sorted(o["Key"] for o in client.list_objects_v2(Bucket=BUCKET)["Contents"])
    assert "catalog/current.json" in keys
    assert f"catalog/{version}/manifest.json" in keys
    assert f"catalog/{version}/demo/caja.pdf" in keys
    assert len(keys) == 2 * 3 + 2
    pointer = json.loads(client.get_object(Bucket=BUCKET, Key="catalog/current.json")["Body"].read())
    assert pointer["manifest"] == f"catalog/{version}/manifest.json"


def test_upload_reports_missing_variables_without_secrets(tmp_path: Path) -> None:
    env = {
        k: "" for k in ("S3_ENDPOINT", "S3_BUCKET", "S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY", "S3_REGION")
    }
    env["S3_SECRET_ACCESS_KEY"] = SECRET
    res = run_cli("upload", "--out", str(tmp_path), env=env)
    assert res.returncode == 2
    assert "S3_ENDPOINT" in res.stderr
    assert SECRET not in res.stdout + res.stderr


def test_list_and_argument_errors(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["list", "--group", "demo"]) == 0
    assert "demo (template_id=demo-template): 2 combinations" in capsys.readouterr().out
    assert main(["list"]) == 0
    assert "cajas_musicales (template_id=music-box): 15 combinations" in capsys.readouterr().out
    assert main(["list", "--group", "nope"]) == 2
    assert "unknown group" in capsys.readouterr().err
    assert main(["build", "--group", "demo", "--out", "x", "--jobs", "0"]) == 2
    assert "--jobs" in capsys.readouterr().err


def test_verify_fails_on_an_empty_folder(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["verify", "--out", str(tmp_path)]) == 1
    assert "current.json not found" in capsys.readouterr().err


def test_build_failure_exits_with_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # cajas_musicales is now parametric and needs no sources; force a build failure by making every demo
    # combination raise (the CLI runs the build in-process with --jobs 1, so a monkeypatch applies).
    from catalog_builder.groups.demo import DemoGroup

    def boom(self: DemoGroup, combination: object) -> object:
        raise BuildError("forced failure")

    monkeypatch.setattr(DemoGroup, "build", boom)
    code = main(["build", "--group", "demo", "--out", str(tmp_path), "--tolerance", "0.5"])
    assert code == 1
    err = capsys.readouterr().err
    assert "combination(s) failed" in err
    assert not (tmp_path / "catalog" / "current.json").exists()
