"""Mock executor: placeholder PDF and failure injection, no Inventor."""

from __future__ import annotations

import copy
import hashlib
import logging
import random
import tempfile
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Any

from mock_worker import __version__
from mock_worker.config import FailMode
from mock_worker.contract import CadJob, ErrorCategory, validate_result_document
from mock_worker.executor import ExecutionOutcome
from mock_worker.pdf import build_placeholder_pdf

logger = logging.getLogger(__name__)

NO_FAILURE = FailMode("none")
SLOW_DELAY_SECONDS = 120.0
CACHE_SIZE = 128
_PDF_FILE_NAME = "output.pdf"  # fixed name: nothing from the job is ever used in a path


def utc_now() -> datetime:
    return datetime.now(UTC)


def iso_z(moment: datetime) -> str:
    """Timezone-aware UTC timestamp with a trailing Z, whole seconds."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class MockExecutor:
    """Implements ``Executor`` without CAD software.

    Idempotency: successful outcomes are kept in a bounded in-memory cache keyed by ``idempotency_key``
    (``CACHE_SIZE`` entries, oldest evicted first). The cache lives in this process only: after a restart
    the same key produces a new PDF. Failures are not cached, so a job that the backend retries after a
    retryable failure gets a fresh attempt.
    """

    def __init__(
        self,
        *,
        worker_id: str,
        contract_version: str,
        template_allowlist: Iterable[str],
        delay_seconds: float = 2.0,
        fail_mode: FailMode = NO_FAILURE,
        sleep: Callable[[float], None] = time.sleep,
        random_source: Callable[[], float] | None = None,
        clock: Callable[[], datetime] = utc_now,
        work_root: Path | None = None,
        slow_delay_seconds: float = SLOW_DELAY_SECONDS,
    ) -> None:
        self._worker_id = worker_id
        self._contract_version = contract_version
        self._allowlist = frozenset(template_allowlist)
        self._delay = delay_seconds
        self._fail_mode = fail_mode
        self._sleep = sleep
        self._random = random_source if random_source is not None else random.SystemRandom().random
        self._clock = clock
        self._work_root = work_root
        self._slow_delay = slow_delay_seconds
        self._cache: OrderedDict[str, tuple[str, ExecutionOutcome]] = OrderedDict()
        self._cache_lock = Lock()

    def execute(self, job: CadJob) -> ExecutionOutcome:
        started = self._clock()
        # The only use of the request's template id: membership in the configured allowlist.
        if job.product.template_id not in self._allowlist:
            return self._failure(
                job,
                started,
                ErrorCategory.UNKNOWN_TEMPLATE,
                "Template is not available on this worker",
                retryable=False,
            )
        cached = self._cache_get(job)
        if cached is not None:
            logger.info("job %s: idempotent repeat, returning the earlier result", job.job_id)
            return cached

        self._sleep(self._slow_delay if self._fail_mode.kind == "slow" else self._delay)

        if self._fail_mode.kind == "retryable" or (
            self._fail_mode.kind == "random" and self._random() < self._fail_mode.probability
        ):
            return self._failure(
                job,
                started,
                ErrorCategory.TIMEOUT,
                "Simulated timeout (mock failure injection)",
                retryable=True,
            )
        if self._fail_mode.kind == "permanent":
            return self._failure(
                job,
                started,
                ErrorCategory.INVALID_GEOMETRY,
                "Simulated invalid geometry (mock failure injection)",
                retryable=False,
            )

        pdf, pages = self._render(job)
        if job.max_size_bytes is not None and len(pdf) > job.max_size_bytes:
            return self._failure(
                job,
                started,
                ErrorCategory.EXPORT_FAILED,
                "Generated PDF exceeds the requested maximum size",
                retryable=False,
            )
        result: dict[str, Any] = {
            "contract_version": self._contract_version,
            "job_id": job.job_id,
            "success": True,
            "pdf": {
                "size_bytes": len(pdf),
                "sha256": hashlib.sha256(pdf).hexdigest(),
                "page_count": pages,
            },
            "metadata": self._metadata(started),
        }
        validate_result_document(result)
        outcome = ExecutionOutcome(result=result, pdf=pdf)
        self._cache_put(job, outcome)
        return outcome

    def _render(self, job: CadJob) -> tuple[bytes, int]:
        # Per-job directory, removed on exit. The mock builds the PDF in memory but follows the same
        # structure a real executor needs (template copy, export, read back, clean up).
        with tempfile.TemporaryDirectory(prefix="mock-cad-", dir=self._work_root) as tmp:
            pdf, pages = build_placeholder_pdf(job)
            target = Path(tmp) / _PDF_FILE_NAME
            target.write_bytes(pdf)
            return target.read_bytes(), pages

    def _metadata(self, started: datetime) -> dict[str, str]:
        return {
            "worker_id": self._worker_id,
            "worker_version": __version__,
            "started_at": iso_z(started),
            "finished_at": iso_z(self._clock()),
        }

    def _failure(
        self,
        job: CadJob,
        started: datetime,
        category: ErrorCategory,
        message: str,
        *,
        retryable: bool,
    ) -> ExecutionOutcome:
        result: dict[str, Any] = {
            "contract_version": self._contract_version,
            "job_id": job.job_id,
            "success": False,
            "error": {"category": category.value, "message": message, "retryable": retryable},
            "metadata": self._metadata(started),
        }
        validate_result_document(result)
        return ExecutionOutcome(result=result, pdf=None)

    def _cache_get(self, job: CadJob) -> ExecutionOutcome | None:
        with self._cache_lock:
            entry = self._cache.get(job.idempotency_key)
            if entry is None or entry[0] != job.job_id:
                return None
            self._cache.move_to_end(job.idempotency_key)
            return ExecutionOutcome(result=copy.deepcopy(entry[1].result), pdf=entry[1].pdf)

    def _cache_put(self, job: CadJob, outcome: ExecutionOutcome) -> None:
        with self._cache_lock:
            self._cache[job.idempotency_key] = (job.job_id, outcome)
            self._cache.move_to_end(job.idempotency_key)
            while len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
