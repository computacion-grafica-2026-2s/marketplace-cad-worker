"""Integration test against a real backend. Skipped unless CAD_INTEGRATION_BASE_URL is set.

Needs: backend API and its quotation worker running on a migrated, seeded (APP_ENV=development) database,
with CAD_WORKER_API_KEY known. See "Integration test" in the README for the exact steps.

    CAD_INTEGRATION_BASE_URL=http://127.0.0.1:8000/api/v1 \
    CAD_WORKER_API_KEY=... \
    CAD_INTEGRATION_DATABASE_URL=postgresql://user:pw@127.0.0.1:55999/db   # optional, checks the email job
    uv run pytest -m integration
"""

from __future__ import annotations

import os
import threading
import time
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from mock_worker.client import BackendClient
from mock_worker.config import FailMode
from mock_worker.mock_executor import MockExecutor
from mock_worker.worker import EXIT_OK, Worker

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
    api_key = os.environ["CAD_WORKER_API_KEY"]
    http = httpx.Client(base_url=BASE_URL, timeout=15)

    email = f"c1-{uuid.uuid4().hex[:12]}@example.test"
    registered = http.post(
        "/auth/register", json={"email": email, "password": PASSWORD, "full_name": "C1 Test"}
    )
    assert registered.status_code in {200, 201}, registered.text
    login = http.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200, login.text
    auth = {"Authorization": f"Bearer {login.json()['access_token']}"}

    created = http.post(
        "/quotations",
        headers={**auth, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "product_code": "INTERIOR_STUDY",
            "parameters": {"table_width": 1200},
            "destination": {"country_code": "CO"},
        },
    )
    assert created.status_code in {200, 201, 202}, created.text
    quotation_id = created.json()["id"]

    def status() -> str:
        response = http.get(f"/quotations/{quotation_id}", headers=auth)
        assert response.status_code == 200, response.text
        return str(response.json()["status"])

    wait_for(lambda: status() == "GENERATING_CAD")

    worker_id = "integration-1"
    stop = threading.Event()
    client = BackendClient(
        base_url=f"{BASE_URL}/internal/cad",
        api_key=api_key,
        worker_id=worker_id,
        supported_contract_versions=["1.0"],
    )
    executor = MockExecutor(
        worker_id=worker_id,
        contract_version="1.0",
        template_allowlist=["interior-study", "exterior-study", "music-box", "drone-chassis"],
        delay_seconds=0.2,
        fail_mode=FailMode("none"),
    )
    worker = Worker(
        client=client,
        executor=executor,
        worker_id=worker_id,
        contract_version="1.0",
        poll_interval=0.2,
        heartbeat_interval=1.0,
        stop=stop,
    )
    # Run the worker once: stop it as soon as the quotation has left GENERATING_PDF.
    thread = threading.Thread(target=lambda: results.append(worker.run()))
    results: list[int] = []
    thread.start()
    try:
        wait_for(lambda: status() in {"SENDING_EMAIL", "SENT", "FAILED"})
    finally:
        stop.set()
        thread.join(timeout=30)
    assert results == [EXIT_OK]
    assert status() in {"SENDING_EMAIL", "SENT"}

    database_url = os.environ.get("CAD_INTEGRATION_DATABASE_URL")
    if database_url:
        import psycopg

        with psycopg.connect(database_url) as conn:
            rows = conn.execute(
                "SELECT job_type, status FROM jobs WHERE payload->>'quotation_id' = %s ORDER BY created_at",
                (quotation_id,),
            ).fetchall()
        types = {r[0] for r in rows}
        assert "SEND_QUOTATION_EMAIL" in types, rows
        assert any(r[0] == "GENERATE_CAD_PDF" and r[1] == "SUCCEEDED" for r in rows), rows
