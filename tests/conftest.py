from __future__ import annotations

import copy
import json
from collections.abc import Callable
from email import message_from_bytes
from email.message import Message
from pathlib import Path
from typing import Any

import httpx
import pytest

from mock_worker.client import BackendClient
from mock_worker.config import FailMode
from mock_worker.contract import CadJob, validate_job
from mock_worker.mock_executor import MockExecutor

DATA = Path(__file__).parent / "data"
API_KEY = "test-key-0123456789-do-not-log"
BASE_URL = "http://backend.test/api/v1/internal/cad"
JOB_ID = "6f1d6f0e-3a2b-4f55-9a53-0c1d2e3f4a5b"
QUOTATION_ID = "0b7a4a61-2f9d-4d0c-8f55-3b1d2c6e7a90"


def load_examples() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((DATA / "examples.json").read_text("utf-8"))
    return data


def job_payload(**changes: Any) -> dict[str, Any]:
    payload: dict[str, Any] = copy.deepcopy(load_examples()["cad-job"]["valid"][0])
    payload.update(changes)
    return payload


def make_job(**changes: Any) -> CadJob:
    return validate_job(job_payload(**changes))


def make_executor(
    *,
    fail_mode: str = "none",
    delay: float = 0.0,
    allowlist: tuple[str, ...] = ("interior-study", "music-box"),
    sleep: Callable[[float], None] | None = None,
    random_source: Callable[[], float] | None = None,
    work_root: Path | None = None,
) -> MockExecutor:
    return MockExecutor(
        worker_id="mock-1",
        contract_version="1.0",
        template_allowlist=allowlist,
        delay_seconds=delay,
        fail_mode=FailMode.parse(fail_mode),
        sleep=sleep if sleep is not None else (lambda _s: None),
        random_source=random_source,
        work_root=work_root,
    )


def parse_multipart(request: httpx.Request) -> dict[str, tuple[str | None, bytes]]:
    """Parts of a multipart request as ``{name: (filename, content)}``."""
    content_type = request.headers["content-type"]
    assert content_type.startswith("multipart/form-data")
    message: Message = message_from_bytes(
        b"Content-Type: " + content_type.encode() + b"\r\nMIME-Version: 1.0\r\n\r\n" + request.content
    )
    parts: dict[str, tuple[str | None, bytes]] = {}
    subparts = message.get_payload()
    assert isinstance(subparts, list)
    for part in subparts:
        assert isinstance(part, Message)
        name = part.get_param("name", header="content-disposition")
        payload = part.get_payload(decode=True)
        assert isinstance(name, str)
        assert isinstance(payload, bytes)
        parts[name] = (part.get_filename(), payload)
    return parts


class FakeBackend:
    """Scriptable stand-in for the internal CAD API, used through ``httpx.MockTransport``.

    ``claims`` is a list consumed one entry per claim call: a payload dict (200), None (204), an int
    (that status), or an exception instance (raised, for connection errors). When the list is empty
    the answer is 204. ``result_answers`` works the same for result uploads (default 200 RECORDED).
    """

    def __init__(self) -> None:
        self.claims: list[dict[str, Any] | int | Exception | None] = []
        self.result_answers: list[int | Exception] = []
        self.heartbeat_status = 200
        self.requests: list[httpx.Request] = []
        self.on_claim: Callable[[], None] | None = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        assert request.headers["authorization"] == f"Bearer {API_KEY}"
        path = request.url.path
        if path.endswith("/jobs/claim"):
            if self.on_claim is not None:
                self.on_claim()
            item = self.claims.pop(0) if self.claims else None
            if isinstance(item, Exception):
                raise item
            if item is None:
                return httpx.Response(204)
            if isinstance(item, int):
                return httpx.Response(item, json={"error": {"code": "X"}})
            return httpx.Response(200, json=item)
        if path.endswith("/heartbeat"):
            return httpx.Response(self.heartbeat_status, json={"job_id": JOB_ID, "lock_expires_at": "x"})
        if path.endswith("/result"):
            answer = self.result_answers.pop(0) if self.result_answers else 200
            if isinstance(answer, Exception):
                raise answer
            if answer == 200:
                return httpx.Response(
                    200, json={"job_id": JOB_ID, "job_status": "SUCCEEDED", "status": "RECORDED"}
                )
            return httpx.Response(answer, json={"error": {"code": "CAD_RESULT_CONFLICT"}})
        return httpx.Response(404)

    def calls(self, suffix: str) -> list[httpx.Request]:
        return [r for r in self.requests if r.url.path.endswith(suffix)]

    def client(
        self,
        *,
        sleep: Callable[[float], None] | None = None,
        attempts: int = 3,
        worker_id: str = "mock-1",
    ) -> BackendClient:
        return BackendClient(
            base_url=BASE_URL,
            api_key=API_KEY,
            worker_id=worker_id,
            supported_contract_versions=["1.0"],
            http=httpx.Client(transport=httpx.MockTransport(self.handler)),
            upload_attempts=attempts,
            sleep=sleep if sleep is not None else (lambda _s: None),
        )


@pytest.fixture
def backend() -> FakeBackend:
    return FakeBackend()
