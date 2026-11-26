"""Integration test against a real backend. Skipped unless CAD_INTEGRATION_BASE_URL is set.

Needs the backend API and its quotation worker running on a migrated database seeded with
``APP_ENV=development``. The worker credential must be known. See "Integration test" in the README.

    CAD_INTEGRATION_BASE_URL=http://127.0.0.1:8000/api/v1 \\
    CAD_WORKER_API_KEY=... \\
    CAD_INTEGRATION_DATABASE_URL=postgresql://user:pw@127.0.0.1:5432/db \\
    uv run pytest -m integration

``CAD_INTEGRATION_DATABASE_URL`` is optional. With it the test also reads the ``jobs`` table and checks
that the CAD job succeeded and that a ``SEND_QUOTATION_EMAIL`` job exists.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest

BASE_URL = os.environ.get("CAD_INTEGRATION_BASE_URL", "").rstrip("/")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not BASE_URL, reason="set CAD_INTEGRATION_BASE_URL to run against a real backend"),
]

PASSWORD = "Integration-Test-Pw-1!"


def wait_for(predicate: Callable[[], Any], timeout: float = 60.0, interval: float = 0.5) -> Any:
    deadline = time.monotonic() + timeout
    while True:
        value = predicate()
        if value:
            return value
        if time.monotonic() > deadline:
            raise AssertionError("timed out waiting for the backend")
        time.sleep(interval)


def test_mock_worker_completes_a_real_quotation() -> None:
    quotation_id, status, _ = run_one_quotation("none")
    assert status == "SENDING_EMAIL"  # no email worker is running here, so it stays there
    database_url = os.environ.get("CAD_INTEGRATION_DATABASE_URL")
    if database_url:
        import psycopg

        with psycopg.connect(database_url) as conn:
            rows = conn.execute(
                "SELECT job_type, status FROM jobs WHERE quotation_id = %s ORDER BY created_at",
                (quotation_id,),
            ).fetchall()
        assert ("GENERATE_CAD_PDF", "SUCCEEDED") in rows, rows
        assert any(job_type == "SEND_QUOTATION_EMAIL" for job_type, _ in rows), rows


def test_permanent_failure_fails_the_quotation_with_the_category() -> None:
    _, status, reason = run_one_quotation("permanent")
    assert status == "FAILED"
    assert reason == "CAD_INVALID_GEOMETRY"


def run_one_quotation(fail_mode: str) -> tuple[str, str, str | None]:
    """Create a quotation, run the worker process until the quotation leaves CAD.

    Returns the quotation id, its final status and its failure reason."""
    api_key = os.environ["CAD_WORKER_API_KEY"]
    http = httpx.Client(base_url=BASE_URL, timeout=15)

    email = f"c1-{uuid.uuid4().hex[:12]}@example.test"
    registered = http.post("/auth/register", json={"name": "C1 Test", "email": email, "password": PASSWORD})
    assert registered.status_code == 201, registered.text
    login = http.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200, login.text
    auth = {"Authorization": f"Bearer {login.json()['access_token']}"}

    products = http.get("/products", headers=auth).json()
    product_id = next(p["id"] for p in products if p["code"] == "INTERIOR_STUDY")
    created = http.post(
        "/quotations",
        headers={**auth, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "product_id": product_id,
            "configuration": {"table_width": 1200, "wood_finish": "oak"},
            "destination": {
                "country_code": "CO",
                "city": "Bogota",
                "postal_code": "110111",
                "address_line": "Calle 1 # 2-3 (test)",
            },
        },
    )
    assert created.status_code == 202, created.text
    quotation_id = created.json()["id"]

    def status() -> str:
        response = http.get(f"/quotations/{quotation_id}/status", headers=auth)
        assert response.status_code == 200, response.text
        return str(response.json()["status"])

    # The quotation worker of the backend calculates the quotation and queues the CAD job.
    wait_for(lambda: status() == "GENERATING_CAD")

    # Run the real entry point, as the Docker image does, configured only through the environment.
    env = {
        **os.environ,
        "BACKEND_INTERNAL_URL": f"{BASE_URL}/internal/cad",
        "CAD_WORKER_API_KEY": api_key,
        "CAD_WORKER_ID": "integration-1",
        "POLL_INTERVAL_SECONDS": "0.2",
        "MOCK_CAD_DELAY_SECONDS": "0.3",
        "HEARTBEAT_INTERVAL_SECONDS": "0.1",
        "WORKER_MODE": "mock",
        "MOCK_CAD_FAIL_MODE": fail_mode,
    }
    process = subprocess.Popen(
        [sys.executable, "-m", "mock_worker"], env=env, stderr=subprocess.PIPE, text=True
    )
    try:
        final = wait_for(lambda: status() in {"SENDING_EMAIL", "SENT", "FAILED"})
        assert final is True
    finally:
        process.send_signal(signal.SIGTERM)
        try:
            _, stderr = process.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            process.kill()
            _, stderr = process.communicate()
    assert process.returncode == 0, stderr
    assert api_key not in stderr
    reason = http.get(f"/quotations/{quotation_id}/status", headers=auth).json()["failure_reason"]
    return quotation_id, status(), reason
