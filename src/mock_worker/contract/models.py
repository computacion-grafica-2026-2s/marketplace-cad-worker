"""Typed view of a validated CAD job. Build it only through ``validation.validate_job``."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

ParameterValue = int | float | str | bool


class ErrorCategory(StrEnum):
    """``error.category`` of ``cad-result.schema.json``."""

    UNKNOWN_TEMPLATE = "UNKNOWN_TEMPLATE"
    INVALID_PARAMETER = "INVALID_PARAMETER"
    MODEL_REBUILD_FAILED = "MODEL_REBUILD_FAILED"
    INVALID_GEOMETRY = "INVALID_GEOMETRY"
    DRAWING_UPDATE_FAILED = "DRAWING_UPDATE_FAILED"
    EXPORT_FAILED = "EXPORT_FAILED"
    INVENTOR_UNAVAILABLE = "INVENTOR_UNAVAILABLE"
    TIMEOUT = "TIMEOUT"
    INTERNAL = "INTERNAL"


@dataclass(frozen=True, slots=True)
class Parameter:
    name: str
    inventor_parameter_name: str
    value: ParameterValue
    unit: str | None = None


@dataclass(frozen=True, slots=True)
class Product:
    code: str
    template_id: str
    template_version: str


@dataclass(frozen=True, slots=True)
class CadJob:
    contract_version: str
    job_id: str
    quotation_id: str
    idempotency_key: str
    product: Product
    parameters: tuple[Parameter, ...]
    correlation_id: str | None = None
    drawing_template_id: str | None = None
    max_size_bytes: int | None = None
