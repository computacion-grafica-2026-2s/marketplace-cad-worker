"""Process entry point: settings, logging, signals, wiring."""

from __future__ import annotations

import logging
import os
import signal
import sys
from collections.abc import Mapping
from pathlib import Path
from types import FrameType

from mock_worker.client import BackendClient
from mock_worker.config import ConfigError, Settings, load_settings, read_env_file
from mock_worker.mock_executor import MockExecutor
from mock_worker.worker import EXIT_CONFIG, EXIT_CRASH, Worker

logger = logging.getLogger("mock_worker")


def build_worker(settings: Settings) -> Worker:
    client = BackendClient(
        base_url=settings.backend_internal_url,
        api_key=settings.api_key.reveal(),
        worker_id=settings.worker_id,
        supported_contract_versions=[settings.contract_version],
    )
    executor = MockExecutor(
        worker_id=settings.worker_id,
        contract_version=settings.contract_version,
        template_allowlist=settings.mock_template_allowlist,
        delay_seconds=settings.mock_delay_seconds,
        fail_mode=settings.mock_fail_mode,
    )
    return Worker(
        client=client,
        executor=executor,
        worker_id=settings.worker_id,
        contract_version=settings.contract_version,
        poll_interval=settings.poll_interval_seconds,
        heartbeat_interval=settings.heartbeat_interval_seconds,
    )


def environment(base: Mapping[str, str], env_file: Path = Path(".env")) -> dict[str, str]:
    """Process environment, with a local ``.env`` filling in what is not set (the process wins)."""
    merged = dict(read_env_file(env_file)) if env_file.is_file() else {}
    merged.update(base)
    return merged


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        stream=sys.stderr,
    )
    try:
        settings = load_settings(environment(os.environ))
    except ConfigError as exc:
        for problem in exc.problems:
            logger.error("configuration error: %s", problem)
        return EXIT_CONFIG
    logging.getLogger().setLevel(settings.log_level)
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    logger.info(
        "mode=%s worker_id=%s backend=%s fail_mode=%s",
        settings.worker_mode,
        settings.worker_id,
        settings.backend_internal_url,
        settings.mock_fail_mode.kind,
    )
    try:
        worker = build_worker(settings)

        def request_stop(signum: int, _frame: FrameType | None) -> None:
            logger.info(
                "signal %s received: finishing the current job, then exiting",
                signal.Signals(signum).name,
            )
            worker.stop.set()

        signal.signal(signal.SIGTERM, request_stop)
        signal.signal(signal.SIGINT, request_stop)
        return worker.run()
    except Exception as exc:
        logger.critical("unexpected failure (%s)", type(exc).__name__)
        logger.debug("details", exc_info=True)
        return EXIT_CRASH
