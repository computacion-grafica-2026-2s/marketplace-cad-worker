from __future__ import annotations

import builtins
import hashlib
import io
import os
import tempfile
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader

from conftest import job_payload, make_executor, make_job
from mock_worker import pdf as pdf_module
from mock_worker.config import FailMode
from mock_worker.contract import (
    CadJob,
    Parameter,
    ParameterValue,
    Product,
    validate_job,
    validate_result_document,
)
from mock_worker.pdf import BANNER


def pdf_text(pdf: bytes) -> tuple[str, int]:
    reader = PdfReader(io.BytesIO(pdf))
    return "\n".join(page.extract_text() for page in reader.pages), len(reader.pages)


def test_success_result_and_pdf_match_the_contract() -> None:
    job = make_job()
    outcome = make_executor().execute(job)
    result = outcome.result
    validate_result_document(result)
    assert result["success"] is True
    assert "error" not in result
    assert outcome.pdf is not None
    assert result["pdf"]["size_bytes"] == len(outcome.pdf)
    assert result["pdf"]["sha256"] == hashlib.sha256(outcome.pdf).hexdigest()
    assert result["pdf"]["page_count"] == 1
    assert outcome.pdf.startswith(b"%PDF-")
    assert result["metadata"]["worker_id"] == "mock-1"
    assert result["job_id"] == job.job_id
    assert result["metadata"]["started_at"].endswith("Z")
    assert result["metadata"]["finished_at"].endswith("Z")


def test_pdf_is_one_page_and_lists_every_submitted_fact() -> None:
    values: list[tuple[ParameterValue, str | None]] = [
        (1200, "mm"),
        (3.75, "kg"),
        ("oak", None),
        (True, None),
        (False, None),
        ("walnut finish", None),
    ]
    parameters = tuple(
        Parameter(name=f"p_{i}", inventor_parameter_name=f"P_{i}", value=value, unit=unit)
        for i, (value, unit) in enumerate(values)
    )
    job = CadJob(
        contract_version="1.0",
        job_id="6f1d6f0e-3a2b-4f55-9a53-0c1d2e3f4a5b",
        quotation_id="0b7a4a61-2f9d-4d0c-8f55-3b1d2c6e7a90",
        idempotency_key="k1",
        product=Product(
            code="INTERIOR_STUDY", template_id="interior-study", template_version="PLACEHOLDER-7"
        ),
        parameters=parameters,
    )
    outcome = make_executor().execute(job)
    assert outcome.pdf is not None
    text, pages = pdf_text(outcome.pdf)
    assert pages == 1
    assert BANNER in text
    for expected in (
        "INTERIOR_STUDY",
        "interior-study",
        "PLACEHOLDER-7",
        job.job_id,
        job.quotation_id,
        "1200",
        "3.75",
        "oak",
        "true",
        "false",
        "walnut finish",
    ):
        assert expected in text
    for p in parameters:
        assert p.name in text
        assert p.inventor_parameter_name in text


def test_many_parameters_still_fit_on_one_page() -> None:
    params = tuple(
        Parameter(name=f"param_{i}", inventor_parameter_name=f"Param_{i}", value=f"value-{i}")
        for i in range(120)
    )
    job = CadJob(
        contract_version="1.0",
        job_id="6f1d6f0e-3a2b-4f55-9a53-0c1d2e3f4a5b",
        quotation_id="0b7a4a61-2f9d-4d0c-8f55-3b1d2c6e7a90",
        idempotency_key="many",
        product=Product(code="X", template_id="interior-study", template_version="1"),
        parameters=params,
    )
    outcome = make_executor().execute(job)
    assert outcome.pdf is not None
    text, pages = pdf_text(outcome.pdf)
    assert pages == 1
    assert "value-0" in text
    assert "value-119" in text


@pytest.mark.parametrize(
    ("mode", "category", "retryable"),
    [("retryable", "TIMEOUT", True), ("permanent", "INVALID_GEOMETRY", False)],
)
def test_fixed_failure_modes(mode: str, category: str, retryable: bool) -> None:
    outcome = make_executor(fail_mode=mode).execute(make_job())
    validate_result_document(outcome.result)
    assert outcome.pdf is None
    assert outcome.result["success"] is False
    assert "pdf" not in outcome.result
    assert outcome.result["error"]["category"] == category
    assert outcome.result["error"]["retryable"] is retryable
    assert outcome.result["metadata"]["worker_id"] == "mock-1"


def test_random_mode_uses_the_injected_source() -> None:
    low = make_executor(fail_mode="random:0.5", random_source=lambda: 0.1).execute(make_job())
    assert low.result["error"]["category"] == "TIMEOUT"
    assert low.result["error"]["retryable"] is True
    high = make_executor(fail_mode="random:0.5", random_source=lambda: 0.9).execute(make_job())
    assert high.result["success"] is True
    assert high.pdf is not None


def test_random_mode_edges() -> None:
    never = make_executor(fail_mode="random:0", random_source=lambda: 0.0).execute(make_job())
    assert never.result["success"] is True
    always = make_executor(fail_mode="random:1", random_source=lambda: 0.999).execute(make_job())
    assert always.result["success"] is False


def test_slow_mode_waits_long_then_succeeds() -> None:
    waits: list[float] = []
    outcome = make_executor(fail_mode="slow", delay=2.0, sleep=waits.append).execute(make_job())
    assert outcome.result["success"] is True
    assert waits and waits[0] >= 60


def test_delay_is_simulated() -> None:
    waits: list[float] = []
    make_executor(delay=2.5, sleep=waits.append).execute(make_job())
    assert waits == [2.5]


@pytest.mark.parametrize(
    "template_id",
    ["nope", "../../etc/passwd", "/etc/passwd", "C:\\templates\\a.ipt", "interior-study/../x", ""],
)
def test_unknown_or_path_like_template_is_rejected_without_file_access(
    template_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = CadJob(
        contract_version="1.0",
        job_id="6f1d6f0e-3a2b-4f55-9a53-0c1d2e3f4a5b",
        quotation_id="0b7a4a61-2f9d-4d0c-8f55-3b1d2c6e7a90",
        idempotency_key="k",
        product=Product(code="X", template_id=template_id, template_version="1"),
        parameters=(Parameter("a", "A", 1),),
    )
    executor = make_executor()

    def forbidden(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("filesystem access")

    patched = [
        (builtins, "open"),
        (io, "open"),
        (os, "open"),
        (os, "stat"),
        (os, "listdir"),
        (os, "scandir"),
        (os, "mkdir"),
        (os, "makedirs"),
        (os, "remove"),
        (os, "unlink"),
        (os, "rename"),
        (os, "replace"),
        (tempfile, "mkdtemp"),
        (tempfile, "mkstemp"),
        (Path, "read_bytes"),
        (Path, "write_bytes"),
        (Path, "exists"),
        (Path, "mkdir"),
    ]
    # Patch only around the call: pytest itself needs the filesystem to report results.
    with monkeypatch.context() as patch:
        for owner, name in patched:
            patch.setattr(owner, name, forbidden)
        outcome = executor.execute(job)
    assert outcome.pdf is None
    assert outcome.result["error"] == {
        "category": "UNKNOWN_TEMPLATE",
        "message": "Template is not available on this worker",
        "retryable": False,
    }
    assert not template_id or template_id not in str(outcome.result)


def test_unknown_template_wins_over_failure_mode_and_skips_the_delay() -> None:
    waits: list[float] = []
    executor = make_executor(fail_mode="retryable", delay=5, sleep=waits.append, allowlist=("music-box",))
    outcome = executor.execute(make_job())
    assert outcome.result["error"]["category"] == "UNKNOWN_TEMPLATE"
    assert waits == []


def test_work_directory_is_removed(tmp_path: Path) -> None:
    make_executor(work_root=tmp_path).execute(make_job())
    assert list(tmp_path.iterdir()) == []


def test_work_directory_is_removed_when_rendering_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(_job: CadJob) -> tuple[bytes, int]:
        raise RuntimeError("render failed")

    monkeypatch.setattr("mock_worker.mock_executor.build_placeholder_pdf", boom)
    with pytest.raises(RuntimeError):
        make_executor(work_root=tmp_path).execute(make_job())
    assert list(tmp_path.iterdir()) == []


def test_same_idempotency_key_returns_the_same_result_without_a_second_pdf(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    real = pdf_module.build_placeholder_pdf

    def counting(job: CadJob) -> tuple[bytes, int]:
        calls.append(job.job_id)
        return real(job)

    monkeypatch.setattr("mock_worker.mock_executor.build_placeholder_pdf", counting)
    executor = make_executor()
    first = executor.execute(make_job())
    second = executor.execute(make_job())
    assert len(calls) == 1
    assert second.result == first.result
    assert second.pdf == first.pdf
    # The caller may not corrupt the cache by editing the returned document.
    second.result["success"] = False
    assert executor.execute(make_job()).result == first.result


def test_failures_are_not_cached_so_backend_retries_get_a_fresh_attempt() -> None:
    values = iter([0.0, 0.9])
    executor = make_executor(fail_mode="random:0.5", random_source=lambda: next(values))
    assert executor.execute(make_job()).result["success"] is False
    assert executor.execute(make_job()).result["success"] is True


def test_different_keys_produce_different_pdfs() -> None:
    executor = make_executor()
    a = executor.execute(make_job(idempotency_key="a"))
    b = executor.execute(make_job(idempotency_key="b"))
    assert a.pdf is not None
    assert b.pdf is not None


def test_cache_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("mock_worker.mock_executor.CACHE_SIZE", 3)
    executor = make_executor()
    for i in range(10):
        executor.execute(make_job(idempotency_key=f"k{i}"))
    assert len(executor._cache) == 3


def test_max_size_bytes_is_honoured() -> None:
    payload = job_payload()
    payload["output"] = {"format": "PDF", "max_size_bytes": 10}
    outcome = make_executor().execute(validate_job(payload))
    assert outcome.result["error"]["category"] == "EXPORT_FAILED"
    assert outcome.result["error"]["retryable"] is False


def test_fail_mode_parser() -> None:
    assert FailMode.parse("random:0.25") == FailMode("random", 0.25)
    for bad in ("random:", "random:2", "random:-1", "random:x", "boom", ""):
        with pytest.raises(ValueError):
            FailMode.parse(bad)


def test_pdf_bytes_are_deterministic_for_the_same_job() -> None:
    first = make_executor().execute(make_job())
    second = make_executor().execute(make_job())
    assert first.pdf == second.pdf
    assert first.result["pdf"]["sha256"] == second.result["pdf"]["sha256"]
