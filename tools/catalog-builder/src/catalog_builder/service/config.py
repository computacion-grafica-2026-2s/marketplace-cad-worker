"""Configuration for the on-demand service, read from the environment and validated once.

Every problem is collected and raised together; messages name the variable and the rule, never a
value, so the shared API key cannot leak into a log or a traceback.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from catalog_builder.ondemand import ONDEMAND_TEMPLATES

_TEMPLATE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")


class ServiceConfigError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


class Secret:
    """Holds a credential and hides it from ``repr``, ``str`` and logging."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return "Secret('***')"

    __str__ = __repr__


@dataclass(frozen=True)
class ServiceConfig:
    api_key: Secret = field(repr=False)
    template_allowlist: frozenset[str]
    tolerance: float


def load_config(env: Mapping[str, str] | None = None) -> ServiceConfig:
    """Build the config from the environment (``ONDEMAND_*`` variables)."""
    env = os.environ if env is None else env
    problems: list[str] = []

    api_key = env.get("ONDEMAND_API_KEY", "").strip()
    if not api_key:
        problems.append("ONDEMAND_API_KEY is required")

    raw_allow = env.get("ONDEMAND_TEMPLATE_ALLOWLIST", ",".join(sorted(ONDEMAND_TEMPLATES))).strip()
    allowlist = frozenset(item.strip() for item in raw_allow.split(",") if item.strip())
    if not allowlist:
        problems.append("ONDEMAND_TEMPLATE_ALLOWLIST must list at least one template id")
    elif not all(_TEMPLATE_ID_RE.match(item) for item in allowlist):
        problems.append("ONDEMAND_TEMPLATE_ALLOWLIST entries must match ^[a-z0-9][a-z0-9._-]*$")
    elif "music-box" in allowlist:
        problems.append(
            "ONDEMAND_TEMPLATE_ALLOWLIST must not contain 'music-box' (it stays a standard model)"
        )

    tolerance = 0.1
    raw_tol = env.get("ONDEMAND_TOLERANCE", "0.1").strip()
    try:
        tolerance = float(raw_tol)
        if tolerance <= 0:
            problems.append("ONDEMAND_TOLERANCE must be greater than 0")
    except ValueError:
        problems.append("ONDEMAND_TOLERANCE must be a number")

    if problems:
        raise ServiceConfigError(problems)
    return ServiceConfig(
        api_key=Secret(api_key),
        template_allowlist=allowlist,
        tolerance=tolerance,
    )
