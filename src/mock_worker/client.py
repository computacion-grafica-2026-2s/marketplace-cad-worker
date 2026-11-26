"""HTTP client of the backend internal CAD API (bearer credential, timeouts, retries)."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import httpx

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
BACKOFF_CAP_SECONDS = 30.0


class BackendError(Exception):
    """Base class of client errors. Messages never contain the credential or request bodies."""


class AuthenticationError(BackendError):
    """401: the worker credential is wrong. Retrying cannot help."""


class TransientBackendError(BackendError):
    """Connection problem, timeout, 5xx or 429. The same request may work later."""


class RejectedByBackend(BackendError):
    """The backend refused the request (4xx other than 401 and 429). Retrying the same request is useless."""

    def __init__(self, status_code: int, code: str | None) -> None:
        super().__init__(f"backend answered {status_code} {code or ''}".strip())
        self.status_code = status_code
        self.code = code


def backoff_delay(failures: int, *, initial: float = 1.0, cap: float = BACKOFF_CAP_SECONDS) -> float:
    """Exponential delay after ``failures`` consecutive failures (1 gives ``initial``), capped."""
    if failures <= 0:
        return 0.0
    return float(min(cap, initial * 2 ** min(failures - 1, 30)))


def _error_code(response: httpx.Response) -> str | None:
    try:
        body = response.json()
    except ValueError:
        return None
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict) and isinstance(error.get("code"), str):
            return str(error["code"])
    return None


class BackendClient:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        worker_id: str,
        supported_contract_versions: Sequence[str],
        http: httpx.Client | None = None,
        upload_attempts: int = 5,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._worker_id = worker_id
        self._versions = list(supported_contract_versions)
        self._attempts = upload_attempts
        self._sleep = sleep
        self._http = http if http is not None else httpx.Client(timeout=DEFAULT_TIMEOUT)
        self._base = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}"}

    def close(self) -> None:
        self._http.close()

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            response = self._http.request(method, f"{self._base}{path}", headers=self._headers, **kwargs)
        except httpx.HTTPError as exc:
            # Only the exception type: the message may echo the URL.
            raise TransientBackendError(f"connection problem ({type(exc).__name__})") from None
        if response.status_code == 401:
            raise AuthenticationError("backend rejected the worker credential (401)")
        if response.status_code >= 500 or response.status_code == 429:
            raise TransientBackendError(f"backend answered {response.status_code}")
        return response

    def claim(self) -> dict[str, Any] | None:
        """POST /jobs/claim. Returns the job payload (200) or None (204)."""
        response = self._request(
            "POST",
            "/jobs/claim",
            json={"worker_id": self._worker_id, "supported_contract_versions": self._versions},
        )
        if response.status_code == 204:
            return None
        if response.status_code != 200:
            raise RejectedByBackend(response.status_code, _error_code(response))
        try:
            payload = response.json()
        except ValueError:
            raise TransientBackendError("claim answer is not JSON") from None
        if not isinstance(payload, dict):
            raise TransientBackendError("claim answer is not a JSON object")
        return payload

    def heartbeat(self, job_id: str) -> bool:
        """POST /jobs/{id}/heartbeat. False when the lock is no longer held (409). Other problems raise."""
        response = self._request("POST", f"/jobs/{job_id}/heartbeat", json={"worker_id": self._worker_id})
        if response.status_code == 200:
            return True
        if response.status_code == 409:
            return False
        raise RejectedByBackend(response.status_code, _error_code(response))

    def upload_result(self, job_id: str, result: Mapping[str, Any], pdf: bytes | None) -> str:
        """POST /jobs/{id}/result as multipart. Returns the backend status (RECORDED or DUPLICATE).

        Connection errors, 5xx and 429 are retried (``upload_attempts`` tries, exponential delay): the
        backend treats a repeated identical result as ``DUPLICATE``. A 4xx raises ``RejectedByBackend``.
        """
        files: dict[str, tuple[str | None, bytes, str]] = {
            "result": (None, json.dumps(result).encode("utf-8"), "application/json"),
        }
        if pdf is not None:
            files["pdf"] = ("output.pdf", pdf, "application/pdf")
        last: TransientBackendError | None = None
        for attempt in range(1, self._attempts + 1):
            try:
                response = self._request("POST", f"/jobs/{job_id}/result", files=files)
            except TransientBackendError as exc:
                last = exc
                logger.warning("result upload attempt %d of %d failed: %s", attempt, self._attempts, exc)
                if attempt < self._attempts:
                    self._sleep(backoff_delay(attempt))
                continue
            if response.status_code == 200:
                try:
                    status = response.json().get("status", "")
                except (ValueError, AttributeError):
                    status = ""
                return str(status)
            raise RejectedByBackend(response.status_code, _error_code(response))
        assert last is not None  # noqa: S101  (attempts >= 1)
        raise last
