"""The CAD contract: job and result models and JSON Schema validation (schemas in ``schemas/``)."""

from mock_worker.contract.models import CadJob, ErrorCategory, Parameter, ParameterValue, Product
from mock_worker.contract.validation import (
    SUPPORTED_MAJORS,
    ContractViolation,
    declared_major,
    is_supported_version,
    parse_version,
    validate_job,
    validate_job_document,
    validate_result_document,
)

__all__ = [
    "SUPPORTED_MAJORS",
    "CadJob",
    "ContractViolation",
    "ErrorCategory",
    "Parameter",
    "ParameterValue",
    "Product",
    "declared_major",
    "is_supported_version",
    "parse_version",
    "validate_job",
    "validate_job_document",
    "validate_result_document",
]
