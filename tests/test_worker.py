from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from typing import Any

import httpx
import pytest

from conftest import API_KEY, FakeBackend, job_payload, make_executor, parse_multipart
from mock_worker.contract import CadJob, validate_result_document
from mock_worker.executor import ExecutionOutcome
from mock_worker.worker import EXIT_AUTH, EXIT_OK, Worker

POLL = 3.0


class Harness:
    def __init__(self, backend: FakeBackend, *, executor: Any = None, heartbeat: float = 30.0) -> None:
        self.backend = backend
        self.sleeps: list[float] = []
        self.stop = threading.Event()
        self.worker = Worker(
            client=backend.client(sleep=self.sleeps.append),
            executor=executor if executor is not None else make_executor(),
            worker_id="mock-1",
            contract_version="1.0",
            poll_interval=POLL,
            heartbeat_interval=heartbeat,
            stop=self.stop,
            sleep=self.sleeps.append,
        )

    def stop_after_claims(self, n: int) -> None:
        def hook() -> None:
            if len(self.backend.calls("/jobs/claim")) >= n:
                self.stop.set()

        self.backend.on_claim = hook

    def run(self) -> int:
        return self.worker.run()


def test_claim_execute_upload_multipart(backend: FakeBackend) -> None:
    payload = job_payload()
    backend.claims = [payload]
    h = Harness(backend)
    h.stop_after_claims(2)
    assert h.run() == EXIT_OK

    claim_body = json.loads(backend.calls("/jobs/claim")[0].content)
    assert claim_body == {"worker_id": "mock-1", "supported_contract_versions": ["1.0"]}

    (upload,) = backend.calls("/result")
    assert upload.url.path == f"/api/v1/internal/cad/jobs/{payload['job_id']}/result"
    parts = parse_multipart(upload)
    assert set(parts) == {"result", "pdf"}
    result = json.loads(parts["result"][1])
    validate_result_document(result)
    assert result["success"] is True
    assert result["metadata"]["worker_id"] == claim_body["worker_id"]
    pdf = parts["pdf"][1]
    assert pdf.startswith(b"%PDF-")
    assert result["pdf"]["sha256"] == hashlib.sha256(pdf).hexdigest()
    assert result["pdf"]["size_bytes"] == len(pdf)


def test_next_claim_follows_a_job_immediately(backend: FakeBackend) -> None:
    backend.claims = [job_payload()]
    h = Harness(backend)
    h.stop_after_claims(2)
    h.run()
    # Claim 1 returned a job (no wait), claim 2 returned 204 (one poll wait).
    assert h.sleeps == [POLL]


def test_204_waits_for_the_poll_interval(backend: FakeBackend) -> None:
    h = Harness(backend)
    h.stop_after_claims(3)
    assert h.run() == EXIT_OK
    assert h.sleeps == [POLL, POLL, POLL]
    assert backend.calls("/result") == []


def test_failure_result_has_no_pdf_part(backend: FakeBackend) -> None:
    backend.claims = [job_payload()]
    h = Harness(backend, executor=make_executor(fail_mode="permanent"))
    h.stop_after_claims(2)
    h.run()
    parts = parse_multipart(backend.calls("/result")[0])
    assert set(parts) == {"result"}
    result = json.loads(parts["result"][1])
    assert result["error"]["category"] == "INVALID_GEOMETRY"
    assert result["error"]["retryable"] is False


def test_upload_is_retried_on_connection_errors(backend: FakeBackend) -> None:
    backend.claims = [job_payload()]
    backend.result_answers = [httpx.ConnectError("down"), httpx.ReadTimeout("slow"), 200]
    h = Harness(backend)
    h.stop_after_claims(2)
    assert h.run() == EXIT_OK
    uploads = backend.calls("/result")
    assert len(uploads) == 3
    assert {u.content for u in uploads[:1]} != set()
    assert h.sleeps[:2] == [1.0, 2.0]  # exponential delay between the attempts


def test_upload_retries_on_5xx_and_gives_up_without_crashing(
    backend: FakeBackend, caplog: pytest.LogCaptureFixture
) -> None:
    backend.claims = [job_payload()]
    backend.result_answers = [503, 503, 503]
    h = Harness(backend)
    h.stop_after_claims(2)
    with caplog.at_level(logging.INFO):
        assert h.run() == EXIT_OK
    assert len(backend.calls("/result")) == 3
    assert "giving up" in caplog.text


def test_conflict_from_the_backend_is_logged_and_not_retried(
    backend: FakeBackend, caplog: pytest.LogCaptureFixture
) -> None:
    backend.claims = [job_payload()]
    backend.result_answers = [409]
    h = Harness(backend)
    h.stop_after_claims(2)
    with caplog.at_level(logging.INFO):
        assert h.run() == EXIT_OK
    assert len(backend.calls("/result")) == 1
    assert "409" in caplog.text


def test_401_on_claim_is_fatal(backend: FakeBackend, caplog: pytest.LogCaptureFixture) -> None:
    backend.claims = [401]
    h = Harness(backend)
    with caplog.at_level(logging.INFO):
        assert h.run() == EXIT_AUTH
    assert len(backend.calls("/jobs/claim")) == 1
    assert h.sleeps == []
    assert "CAD_WORKER_API_KEY" in caplog.text


def test_401_on_upload_is_fatal(backend: FakeBackend) -> None:
    backend.claims = [job_payload()]
    backend.result_answers = [401]
    h = Harness(backend)
    assert h.run() == EXIT_AUTH


def test_backoff_doubles_up_to_the_cap_and_resets(backend: FakeBackend) -> None:
    backend.claims = [
        500,
        httpx.ConnectError("x"),
        502,
        500,
        500,
        500,
        500,
        500,
        job_payload(),
        500,
        None,
    ]
    h = Harness(backend)
    h.stop_after_claims(12)
    h.run()
    # Failures 1..8 wait 1,2,4,8,16,30,30,30. The job resets the counter, so the next failure waits 1.
    # Claim 11 is a 204 (poll wait), then claim 12 sets the stop flag and gets 204 too.
    assert h.sleeps == [1, 2, 4, 8, 16, 30, 30, 30, 1, POLL, POLL]


def test_graceful_shutdown_finishes_the_current_job(backend: FakeBackend) -> None:
    backend.claims = [job_payload(), job_payload(idempotency_key="second")]
    h = Harness(backend)

    class StoppingExecutor:
        def __init__(self) -> None:
            self.inner = make_executor()

        def execute(self, job: CadJob) -> ExecutionOutcome:
            h.stop.set()  # SIGTERM arrives while the job runs
            return self.inner.execute(job)

    h.worker._executor = StoppingExecutor()
    assert h.run() == EXIT_OK
    assert len(backend.calls("/jobs/claim")) == 1  # no second claim
    assert len(backend.calls("/result")) == 1  # but the running job was uploaded


def test_stop_flag_set_before_start_returns_immediately(backend: FakeBackend) -> None:
    h = Harness(backend)
    h.stop.set()
    assert h.run() == EXIT_OK
    assert backend.requests == []


def test_unsupported_contract_major_is_ignored(
    backend: FakeBackend, caplog: pytest.LogCaptureFixture
) -> None:
    backend.claims = [job_payload(contract_version="2.0")]
    h = Harness(backend)
    h.stop_after_claims(2)
    with caplog.at_level(logging.INFO):
        assert h.run() == EXIT_OK
    assert backend.calls("/result") == []
    assert "unsupported contract version" in caplog.text


def test_higher_minor_of_a_supported_major_is_accepted(backend: FakeBackend) -> None:
    backend.claims = [job_payload(contract_version="1.9")]
    h = Harness(backend)
    h.stop_after_claims(2)
    h.run()
    assert len(backend.calls("/result")) == 1


def test_invalid_payload_is_reported_as_a_permanent_failure(backend: FakeBackend) -> None:
    backend.claims = [job_payload(parameters=[])]
    h = Harness(backend)
    h.stop_after_claims(2)
    h.run()
    result = json.loads(parse_multipart(backend.calls("/result")[0])["result"][1])
    validate_result_document(result)
    assert result["error"] == {
        "category": "INVALID_PARAMETER",
        "message": "Job payload does not follow the contract",
        "retryable": False,
    }


def test_executor_crash_becomes_a_retryable_internal_error(
    backend: FakeBackend, caplog: pytest.LogCaptureFixture
) -> None:
    backend.claims = [job_payload()]

    class Crashing:
        def execute(self, job: CadJob) -> ExecutionOutcome:
            raise RuntimeError("secret detail: " + str(job.parameters[0].value))

    h = Harness(backend, executor=Crashing())
    h.stop_after_claims(2)
    with caplog.at_level(logging.DEBUG):
        h.run()
    result = json.loads(parse_multipart(backend.calls("/result")[0])["result"][1])
    assert result["error"]["category"] == "INTERNAL"
    assert result["error"]["retryable"] is True
    assert "secret detail" not in json.dumps(result)
    assert "1200" not in "".join(r.getMessage() for r in caplog.records)


def test_heartbeats_are_sent_while_a_long_job_runs(backend: FakeBackend) -> None:
    backend.claims = [job_payload()]

    class Slow:
        def __init__(self) -> None:
            self.inner = make_executor()

        def execute(self, job: CadJob) -> ExecutionOutcome:
            time.sleep(0.4)
            return self.inner.execute(job)

    h = Harness(backend, executor=Slow(), heartbeat=0.05)
    h.stop_after_claims(2)
    h.run()
    beats = backend.calls("/heartbeat")
    assert len(beats) >= 3
    assert beats[0].url.path.endswith(f"/jobs/{job_payload()['job_id']}/heartbeat")
    assert json.loads(beats[0].content) == {"worker_id": "mock-1"}
    count = len(beats)
    time.sleep(0.2)
    assert len(backend.calls("/heartbeat")) == count  # the thread stopped with the job


def test_heartbeat_stops_after_the_lock_is_lost(backend: FakeBackend) -> None:
    backend.claims = [job_payload()]
    backend.heartbeat_status = 409

    class Slow:
        def __init__(self) -> None:
            self.inner = make_executor()

        def execute(self, job: CadJob) -> ExecutionOutcome:
            time.sleep(0.3)
            return self.inner.execute(job)

    h = Harness(backend, executor=Slow(), heartbeat=0.05)
    h.stop_after_claims(2)
    h.run()
    assert len(backend.calls("/heartbeat")) == 1


def test_heartbeat_errors_do_not_break_the_job(backend: FakeBackend) -> None:
    backend.claims = [job_payload()]
    backend.heartbeat_status = 500

    class Slow:
        def __init__(self) -> None:
            self.inner = make_executor()

        def execute(self, job: CadJob) -> ExecutionOutcome:
            time.sleep(0.2)
            return self.inner.execute(job)

    h = Harness(backend, executor=Slow(), heartbeat=0.05)
    h.stop_after_claims(2)
    h.run()
    assert len(backend.calls("/result")) == 1


def test_credential_is_sent_as_bearer_and_never_logged(
    backend: FakeBackend, caplog: pytest.LogCaptureFixture
) -> None:
    backend.claims = [job_payload(), 500, job_payload(idempotency_key="b")]
    backend.result_answers = [httpx.ConnectError("x"), 409]
    h = Harness(backend)
    h.stop_after_claims(5)
    with caplog.at_level(logging.DEBUG):
        h.run()
    assert all(r.headers["authorization"] == f"Bearer {API_KEY}" for r in backend.requests)
    assert API_KEY not in caplog.text


def test_parameter_values_are_not_logged_above_debug(
    backend: FakeBackend, caplog: pytest.LogCaptureFixture
) -> None:
    payload = job_payload()
    payload["parameters"][1]["value"] = "very-distinctive-wood"
    backend.claims = [payload, dict(payload, idempotency_key="again", parameters=[])]
    h = Harness(backend, executor=make_executor(fail_mode="retryable"))
    h.stop_after_claims(3)
    with caplog.at_level(logging.INFO):
        h.run()
    assert "very-distinctive-wood" not in caplog.text
    assert "1200" not in caplog.text
    assert payload["job_id"] in caplog.text
    assert payload["quotation_id"] in caplog.text
