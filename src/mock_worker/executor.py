"""The executor interface. A real Inventor executor (task C2) replaces only this part."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from mock_worker.contract import CadJob


@dataclass(frozen=True, slots=True)
class ExecutionOutcome:
    """What an executor returns.

    ``result`` is a document that follows ``cad-result.schema.json``. ``pdf`` holds the PDF bytes when
    ``result['success']`` is true and is None otherwise.
    """

    result: dict[str, Any]
    pdf: bytes | None


class Executor(Protocol):
    def execute(self, job: CadJob) -> ExecutionOutcome:
        """Run one validated job. Must not raise for expected failures: return a failure result.

        Implementations resolve ``job.product.template_id`` only through their own configuration, work
        in a per-job temporary directory that they remove afterwards, and never write request data
        into a path.
        """
        ...
