"""JSON Schema validation of jobs and results, and contract version handling."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from functools import cache
from importlib import resources
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from mock_worker.contract.models import CadJob, Parameter, ParameterValue, Product

# MAJOR versions of the contract this worker can execute. A job with another MAJOR is refused.
SUPPORTED_MAJORS: frozenset[int] = frozenset({1})

_VERSION_RE = re.compile(r"^([0-9]+)\.([0-9]+)$")


class ContractViolation(ValueError):
    """A document does not follow the contract. The message names fields and rules, never values."""


@cache
def _validator(schema_file: str) -> Draft202012Validator:
    text = resources.files("mock_worker.contract").joinpath("schemas", schema_file).read_text("utf-8")
    schema = json.loads(text)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


def _check(schema_file: str, document: object) -> None:
    errors = sorted(_validator(schema_file).iter_errors(document), key=lambda e: e.json_path)
    if errors:
        # error.message embeds the offending value, so only the path and the rule are reported.
        summary = "; ".join(f"{e.json_path}: {e.validator}" for e in errors[:10])
        raise ContractViolation(f"{schema_file} violated at {summary}")


def parse_version(version: str) -> tuple[int, int]:
    match = _VERSION_RE.match(version)
    if match is None:
        raise ContractViolation("contract version is not MAJOR.MINOR")
    return int(match.group(1)), int(match.group(2))


def declared_major(payload: object) -> int | None:
    """MAJOR of ``payload['contract_version']``, or None when it is missing or malformed."""
    if not isinstance(payload, Mapping):
        return None
    version = payload.get("contract_version")
    if not isinstance(version, str):
        return None
    match = _VERSION_RE.match(version)
    return int(match.group(1)) if match else None


def is_supported_version(version: str) -> bool:
    return parse_version(version)[0] in SUPPORTED_MAJORS


def validate_job_document(payload: object) -> None:
    """Raise ``ContractViolation`` unless ``payload`` matches ``cad-job.schema.json``."""
    _check("cad-job.schema.json", payload)


def validate_result_document(result: object) -> None:
    """Raise ``ContractViolation`` unless ``result`` matches ``cad-result.schema.json``."""
    _check("cad-result.schema.json", result)


def validate_job(payload: Mapping[str, Any]) -> CadJob:
    """Validate a raw job payload and return the typed job."""
    validate_job_document(payload)
    product = payload["product"]
    output = payload["output"]
    parameters = tuple(
        Parameter(
            name=p["name"],
            inventor_parameter_name=p["inventor_parameter_name"],
            value=_value(p["value"]),
            unit=p.get("unit"),
        )
        for p in payload["parameters"]
    )
    return CadJob(
        contract_version=payload["contract_version"],
        job_id=payload["job_id"],
        quotation_id=payload["quotation_id"],
        idempotency_key=payload["idempotency_key"],
        correlation_id=payload.get("correlation_id"),
        product=Product(
            code=product["code"],
            template_id=product["template_id"],
            template_version=product["template_version"],
        ),
        parameters=parameters,
        drawing_template_id=output.get("drawing_template_id"),
        max_size_bytes=output.get("max_size_bytes"),
    )


def _value(raw: object) -> ParameterValue:
    assert isinstance(raw, int | float | str | bool)  # guaranteed by the schema  # noqa: S101
    return raw
