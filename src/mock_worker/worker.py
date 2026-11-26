"""The main loop: claim, validate, execute, upload, repeat."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime
from types import TracebackType
from typing import Any

from mock_worker import __version__
from mock_worker.client import (
    AuthenticationError,
    BackendClient,
    BackendError,
    RejectedByBackend,
    TransientBackendError,
    backoff_delay,
)
from mock_worker.contract import (
    CadJob,
    ContractViolation,
    ErrorCategory,
    declared_major,
    is_supported_version,
    validate_job,
    validate_result_document,
)
from mock_worker.executor import ExecutionOutcome, Executor
from mock_worker.mock_executor import iso_z, utc_now

logger = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_CRASH = 1
EXIT_CONFIG = 2
EXIT_AUTH = 3


class Heartbeat:
    """Context manager that calls the heartbeat endpoint every ``interval`` seconds in a thread."""

    def __init__(self, client: BackendClient, job_id: str, interval: float) -> None:
        self._client = client
        self._job_id = job_id
        self._interval = interval
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="heartbeat", daemon=True)
        self.beats = 0

    def __enter__(self) -> Heartbeat:
        self._thread.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._stop.set()
        self._thread.join(timeout=10)

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                if self._client.heartbeat(self._job_id):
                    self.beats += 1
                else:
                    logger.warning(
                        "job %s: heartbeat says this worker no longer holds the lock", self._job_id
                    )
                    return
            except BackendError as exc:
                logger.warning("job %s: heartbeat failed: %s", self._job_id, exc)


class Worker:
    def __init__(
        self,
        *,
        client: BackendClient,
        executor: Executor,
        worker_id: str,
        contract_version: str,
        poll_interval: float,
        heartbeat_interval: float = 30.0,
        stop: threading.Event | None = None,
        sleep: Callable[[float], None] | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._client = client
        self._executor = executor
        self._worker_id = worker_id
        self._contract_version = contract_version
        self._poll = poll_interval
        self._heartbeat_interval = heartbeat_interval
        self.stop = stop if stop is not None else threading.Event()
        # The default sleep wakes up as soon as shutdown is requested.
        self._sleep = sleep if sleep is not None else self.stop.wait
        self._clock = clock

    def run(self) -> int:
        """Poll until ``stop`` is set. Returns the process exit code."""
        logger.info("worker %s started (version %s)", self._worker_id, __version__)
        failures = 0
        while not self.stop.is_set():
            try:
                payload = self._client.claim()
            except AuthenticationError:
                logger.critical(
                    "the backend rejected CAD_WORKER_API_KEY (401). Fix the credential and restart. Exiting."
                )
                return EXIT_AUTH
            except BackendError as exc:
                failures += 1
                delay = backoff_delay(failures)
                logger.warning("claim failed (%s). Retrying in %.1f s", exc, delay)
                self._sleep(delay)
                continue
            failures = 0
            if payload is None:
                logger.debug("no job available")
                self._sleep(self._poll)
                continue
            try:
                self.handle(payload)
            except AuthenticationError:
                logger.critical("the backend rejected CAD_WORKER_API_KEY (401). Exiting.")
                return EXIT_AUTH
        logger.info("worker %s stopped", self._worker_id)
        return EXIT_OK

    def handle(self, payload: dict[str, Any]) -> None:
        """Process one claimed job. Raises only ``AuthenticationError``."""
        major = declared_major(payload)
        version = payload.get("contract_version")
        if not isinstance(version, str) or major is None or not is_supported_version(version):
            # The backend filters by MAJOR, so this should not happen. Report nothing: the job's lock
            # times out and the backend requeues it.
            logger.warning("ignoring a claimed job with an unsupported contract version")
            return
        try:
            job = validate_job(payload)
        except ContractViolation as exc:
            logger.error("claimed job does not follow the contract: %s", exc)
            self._report_invalid(payload)
            return

        logger.info("job %s (quotation %s): started", job.job_id, job.quotation_id)
        with Heartbeat(self._client, job.job_id, self._heartbeat_interval):
            outcome = self._execute(job)
            self._upload(job, outcome)

    def _execute(self, job: CadJob) -> ExecutionOutcome:
        try:
            outcome = self._executor.execute(job)
            validate_result_document(outcome.result)
            return outcome
        except Exception as exc:
            # Only the type is logged: messages could carry parameter values.
            logger.error("job %s: executor crashed (%s)", job.job_id, type(exc).__name__)
            logger.debug("executor crash details", exc_info=True)
            return ExecutionOutcome(
                result=self._failure_document(
                    job.job_id,
                    ErrorCategory.INTERNAL,
                    "Unexpected worker error",
                    retryable=True,
                ),
                pdf=None,
            )

    def _upload(self, job: CadJob, outcome: ExecutionOutcome) -> None:
        success = bool(outcome.result.get("success"))
        try:
            status = self._client.upload_result(job.job_id, outcome.result, outcome.pdf)
        except AuthenticationError:
            raise
        except RejectedByBackend as exc:
            logger.error("job %s: backend refused the result (%s)", job.job_id, exc)
        except TransientBackendError as exc:
            # The job stays PROCESSING and returns to the queue when its lock times out.
            logger.error("job %s: result upload failed, giving up on it (%s)", job.job_id, exc)
        else:
            logger.info(
                "job %s (quotation %s): finished, success=%s, backend status=%s",
                job.job_id,
                job.quotation_id,
                success,
                status,
            )

    def _report_invalid(self, payload: dict[str, Any]) -> None:
        job_id = payload.get("job_id")
        if not isinstance(job_id, str):
            return
        document = self._failure_document(
            job_id,
            ErrorCategory.INVALID_PARAMETER,
            "Job payload does not follow the contract",
            retryable=False,
        )
        try:
            validate_result_document(document)  # fails when job_id is not a UUID: then nothing to report
            self._client.upload_result(job_id, document, None)
        except ContractViolation:
            logger.error("claimed job has no usable id, nothing reported")
        except AuthenticationError:
            raise
        except BackendError as exc:
            logger.error("could not report the invalid job: %s", exc)

    def _failure_document(
        self, job_id: str, category: ErrorCategory, message: str, *, retryable: bool
    ) -> dict[str, Any]:
        now = iso_z(self._clock())
        return {
            "contract_version": self._contract_version,
            "job_id": job_id,
            "success": False,
            "error": {"category": category.value, "message": message, "retryable": retryable},
            "metadata": {
                "worker_id": self._worker_id,
                "worker_version": __version__,
                "started_at": now,
                "finished_at": now,
            },
        }
