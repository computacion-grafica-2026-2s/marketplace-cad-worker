"""Settings from environment variables, validated once at startup.

``load_settings`` collects every problem and raises ``ConfigError`` with one message per variable. Messages
name the variable and the rule, never a value, so the credential cannot leak into the output.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from mock_worker.contract import SUPPORTED_MAJORS, ContractViolation, parse_version

_WORKER_ID_RE = re.compile(r"^[\x21-\x7e]{1,200}$")  # same rule as the backend's WorkerId
_TEMPLATE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")  # same rule as cad-job.schema.json
_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})


class ConfigError(Exception):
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


@dataclass(frozen=True, slots=True)
class FailMode:
    """``MOCK_CAD_FAIL_MODE``: ``none``, ``retryable``, ``permanent``, ``random:<p>`` or ``slow``."""

    kind: str
    probability: float = 0.0

    @classmethod
    def parse(cls, raw: str) -> FailMode:
        value = raw.strip().lower()
        if value in {"none", "retryable", "permanent", "slow"}:
            return cls(value)
        if value.startswith("random:"):
            try:
                probability = float(value.removeprefix("random:"))
            except ValueError:
                raise ValueError("random:<p> needs a number") from None
            if not 0.0 <= probability <= 1.0:
                raise ValueError("random:<p> needs p between 0 and 1")
            return cls("random", probability)
        raise ValueError("must be none, retryable, permanent, slow or random:<p>")


@dataclass(frozen=True, slots=True)
class Settings:
    backend_internal_url: str
    api_key: Secret = field(repr=False)
    worker_id: str
    contract_version: str
    poll_interval_seconds: float
    worker_mode: str
    mock_delay_seconds: float
    mock_fail_mode: FailMode
    mock_template_allowlist: frozenset[str]
    heartbeat_interval_seconds: float
    log_level: str


def _parse_float(
    env: Mapping[str, str],
    name: str,
    default: str,
    problems: list[str],
    *,
    minimum: float,
    inclusive: bool,
) -> float:
    """Finite float with a lower bound. On a problem, records it and returns the default."""
    fallback = float(default)
    try:
        value = float(env.get(name, default).strip())
    except ValueError:
        problems.append(f"{name} must be a number")
        return fallback
    if not math.isfinite(value):
        problems.append(f"{name} must be a finite number")
    elif value < minimum or (value == minimum and not inclusive):
        problems.append(f"{name} must be {'at least' if inclusive else 'greater than'} {minimum:g}")
    else:
        return value
    return fallback


def load_settings(env: Mapping[str, str]) -> Settings:
    problems: list[str] = []

    def required(name: str) -> str:
        value = env.get(name, "").strip()
        if not value:
            problems.append(f"{name} is required")
        return value

    url = required("BACKEND_INTERNAL_URL")
    if url:
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            problems.append("BACKEND_INTERNAL_URL must be an http(s) URL with a host")
        elif parts.username or parts.password:
            problems.append("BACKEND_INTERNAL_URL must not contain credentials")
    api_key = required("CAD_WORKER_API_KEY")
    worker_id = required("CAD_WORKER_ID")
    if worker_id and not _WORKER_ID_RE.match(worker_id):
        problems.append("CAD_WORKER_ID must be 1 to 200 printable ASCII characters without spaces")

    contract_version = env.get("CAD_CONTRACT_VERSION", "1.0").strip()
    try:
        if parse_version(contract_version)[0] not in SUPPORTED_MAJORS:
            problems.append("CAD_CONTRACT_VERSION has a MAJOR this worker does not support")
    except ContractViolation:
        problems.append("CAD_CONTRACT_VERSION must look like MAJOR.MINOR")

    poll = _parse_float(env, "POLL_INTERVAL_SECONDS", "3", problems, minimum=0, inclusive=False)
    delay = _parse_float(env, "MOCK_CAD_DELAY_SECONDS", "2", problems, minimum=0, inclusive=True)
    heartbeat = _parse_float(env, "HEARTBEAT_INTERVAL_SECONDS", "30", problems, minimum=0, inclusive=False)

    mode = env.get("WORKER_MODE", "mock").strip().lower()
    if mode != "mock":
        problems.append(
            "WORKER_MODE must be 'mock': the real Inventor executor is not implemented yet (task C2)"
        )

    fail_mode = FailMode("none")
    try:
        fail_mode = FailMode.parse(env.get("MOCK_CAD_FAIL_MODE", "none"))
    except ValueError as exc:
        problems.append(f"MOCK_CAD_FAIL_MODE {exc}")

    allowlist = frozenset(
        item.strip()
        for item in env.get(
            "MOCK_TEMPLATE_ALLOWLIST", "interior-study,exterior-study,music-box,drone-chassis"
        ).split(",")
        if item.strip()
    )
    if not allowlist:
        problems.append("MOCK_TEMPLATE_ALLOWLIST must list at least one template id")
    elif not all(_TEMPLATE_ID_RE.match(item) for item in allowlist):
        problems.append("MOCK_TEMPLATE_ALLOWLIST entries must match ^[a-z0-9][a-z0-9._-]*$")

    log_level = env.get("LOG_LEVEL", "INFO").strip().upper()
    if log_level not in _LOG_LEVELS:
        problems.append("LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR or CRITICAL")

    if problems:
        raise ConfigError(problems)
    return Settings(
        backend_internal_url=url.rstrip("/"),
        api_key=Secret(api_key),
        worker_id=worker_id,
        contract_version=contract_version,
        poll_interval_seconds=poll,
        worker_mode=mode,
        mock_delay_seconds=delay,
        mock_fail_mode=fail_mode,
        mock_template_allowlist=allowlist,
        heartbeat_interval_seconds=heartbeat,
        log_level=log_level,
    )


def read_env_file(path: Path) -> dict[str, str]:
    """Minimal ``KEY=VALUE`` reader for a local ``.env`` (comments, optional matching quotes)."""
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        values[key.strip()] = value
    return values
