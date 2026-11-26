from __future__ import annotations

from typing import Any

import pytest

from conftest import job_payload, load_examples
from mock_worker.contract import (
    ContractViolation,
    declared_major,
    is_supported_version,
    parse_version,
    validate_job,
    validate_job_document,
    validate_result_document,
)

EXAMPLES = load_examples()


def _ids(cases: list[dict[str, Any]]) -> list[str]:
    return [c["reason"] for c in cases]


@pytest.mark.parametrize("payload", EXAMPLES["cad-job"]["valid"])
def test_valid_job_examples_are_accepted(payload: dict[str, Any]) -> None:
    validate_job_document(payload)
    job = validate_job(payload)
    assert job.product.template_id == payload["product"]["template_id"]
    assert [p.name for p in job.parameters] == [p["name"] for p in payload["parameters"]]


@pytest.mark.parametrize("case", EXAMPLES["cad-job"]["invalid"], ids=_ids(EXAMPLES["cad-job"]["invalid"]))
def test_invalid_job_examples_are_rejected(case: dict[str, Any]) -> None:
    with pytest.raises(ContractViolation):
        validate_job_document(case["payload"])
    with pytest.raises(ContractViolation):
        validate_job(case["payload"])


@pytest.mark.parametrize("payload", EXAMPLES["cad-result"]["valid"])
def test_valid_result_examples_are_accepted(payload: dict[str, Any]) -> None:
    validate_result_document(payload)


@pytest.mark.parametrize(
    "case", EXAMPLES["cad-result"]["invalid"], ids=_ids(EXAMPLES["cad-result"]["invalid"])
)
def test_invalid_result_examples_are_rejected(case: dict[str, Any]) -> None:
    with pytest.raises(ContractViolation):
        validate_result_document(case["payload"])


def test_violation_message_never_contains_values() -> None:
    payload = job_payload(idempotency_key="secret-value-" + "x" * 300)
    with pytest.raises(ContractViolation) as info:
        validate_job_document(payload)
    assert "secret-value" not in str(info.value)


def test_job_id_must_be_a_uuid() -> None:
    with pytest.raises(ContractViolation):
        validate_job_document(job_payload(job_id="not-a-uuid"))


def test_result_timestamps_must_be_date_time() -> None:
    result = EXAMPLES["cad-result"]["valid"][0] | {}
    result = {**result, "metadata": {**result["metadata"], "started_at": "yesterday"}}
    with pytest.raises(ContractViolation):
        validate_result_document(result)


def test_version_helpers() -> None:
    assert parse_version("1.12") == (1, 12)
    assert is_supported_version("1.7")
    assert not is_supported_version("2.0")
    assert declared_major({"contract_version": "2.3"}) == 2
    assert declared_major({"contract_version": "x"}) is None
    assert declared_major("nope") is None
    with pytest.raises(ContractViolation):
        parse_version("1")
