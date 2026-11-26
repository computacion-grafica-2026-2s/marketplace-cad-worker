from __future__ import annotations

import httpx
import pytest

from conftest import API_KEY, BASE_URL, FakeBackend, job_payload
from mock_worker.client import (
    AuthenticationError,
    BackendClient,
    RejectedByBackend,
    TransientBackendError,
    backoff_delay,
)


def test_backoff_delay_schedule() -> None:
    assert [backoff_delay(n) for n in range(0, 9)] == [0, 1, 2, 4, 8, 16, 30, 30, 30]
    assert backoff_delay(10_000) == 30


def test_claim_200_returns_the_payload(backend: FakeBackend) -> None:
    payload = job_payload()
    backend.claims = [payload]
    assert backend.client().claim() == payload
    assert backend.requests[0].url == httpx.URL(f"{BASE_URL}/jobs/claim")


def test_claim_204_returns_none(backend: FakeBackend) -> None:
    assert backend.client().claim() is None


def test_claim_401_is_an_authentication_error(backend: FakeBackend) -> None:
    backend.claims = [401]
    with pytest.raises(AuthenticationError) as info:
        backend.client().claim()
    assert API_KEY not in str(info.value)


@pytest.mark.parametrize("status", [500, 502, 503, 429])
def test_claim_5xx_is_transient(backend: FakeBackend, status: int) -> None:
    backend.claims = [status]
    with pytest.raises(TransientBackendError):
        backend.client().claim()


def test_claim_connection_error_is_transient_and_hides_the_url(backend: FakeBackend) -> None:
    backend.claims = [httpx.ConnectError("cannot reach http://backend.test/secret-path")]
    with pytest.raises(TransientBackendError) as info:
        backend.client().claim()
    assert "secret-path" not in str(info.value)


def test_claim_other_4xx_is_rejected(backend: FakeBackend) -> None:
    backend.claims = [404]
    with pytest.raises(RejectedByBackend) as info:
        backend.client().claim()
    assert info.value.status_code == 404


def test_claim_with_a_non_json_body_is_transient() -> None:
    client = BackendClient(
        base_url=BASE_URL,
        api_key=API_KEY,
        worker_id="w",
        supported_contract_versions=["1.0"],
        http=httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, text="<html>"))),
    )
    with pytest.raises(TransientBackendError):
        client.claim()


def test_heartbeat_results(backend: FakeBackend) -> None:
    client = backend.client()
    assert client.heartbeat("j1") is True
    backend.heartbeat_status = 409
    assert client.heartbeat("j1") is False
    backend.heartbeat_status = 404
    with pytest.raises(RejectedByBackend):
        client.heartbeat("j1")


def test_upload_returns_the_backend_status(backend: FakeBackend) -> None:
    assert backend.client().upload_result("j1", {"a": 1}, b"%PDF-1") == "RECORDED"


def test_upload_gives_up_after_the_configured_attempts(backend: FakeBackend) -> None:
    backend.result_answers = [httpx.ConnectError("x")] * 4
    sleeps: list[float] = []
    with pytest.raises(TransientBackendError):
        backend.client(sleep=sleeps.append, attempts=4).upload_result("j1", {}, None)
    assert len(backend.calls("/result")) == 4
    assert sleeps == [1, 2, 4]


def test_upload_409_raises_with_the_error_code(backend: FakeBackend) -> None:
    backend.result_answers = [409]
    with pytest.raises(RejectedByBackend) as info:
        backend.client().upload_result("j1", {}, None)
    assert info.value.code == "CAD_RESULT_CONFLICT"
    assert len(backend.calls("/result")) == 1
