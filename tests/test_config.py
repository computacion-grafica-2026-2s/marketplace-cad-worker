from __future__ import annotations

import logging
from pathlib import Path

import pytest

from conftest import API_KEY
from mock_worker import main as main_module
from mock_worker.config import ConfigError, FailMode, load_settings, read_env_file
from mock_worker.worker import EXIT_CONFIG

VALID = {
    "BACKEND_INTERNAL_URL": "http://backend:8000/api/v1/internal/cad/",
    "CAD_WORKER_API_KEY": API_KEY,
    "CAD_WORKER_ID": "mock-1",
}


def problems(env: dict[str, str]) -> list[str]:
    with pytest.raises(ConfigError) as info:
        load_settings(env)
    return info.value.problems


def test_defaults_with_the_required_values() -> None:
    s = load_settings(VALID)
    assert s.backend_internal_url == "http://backend:8000/api/v1/internal/cad"
    assert s.worker_mode == "mock"
    assert s.poll_interval_seconds == 3
    assert s.mock_delay_seconds == 2
    assert s.mock_fail_mode == FailMode("none")
    assert s.contract_version == "1.0"
    assert s.heartbeat_interval_seconds == 30
    assert "interior-study" in s.mock_template_allowlist


def test_example_env_file_is_loadable() -> None:
    env = read_env_file(Path(__file__).parent.parent / ".env.example")
    s = load_settings(env)
    assert s.worker_id == "mock-1"
    assert s.mock_fail_mode.kind == "none"


@pytest.mark.parametrize("name", ["BACKEND_INTERNAL_URL", "CAD_WORKER_API_KEY", "CAD_WORKER_ID"])
def test_missing_required_variable(name: str) -> None:
    env = {k: v for k, v in VALID.items() if k != name}
    assert problems(env) == [f"{name} is required"]


def test_blank_required_variable_counts_as_missing() -> None:
    assert problems({**VALID, "CAD_WORKER_API_KEY": "   "}) == ["CAD_WORKER_API_KEY is required"]


def test_all_problems_are_reported_together() -> None:
    assert len(problems({})) == 3


@pytest.mark.parametrize("mode", ["real", "inventor", ""])
def test_worker_mode_other_than_mock_is_refused(mode: str) -> None:
    (message,) = problems({**VALID, "WORKER_MODE": mode})
    assert "WORKER_MODE must be 'mock'" in message
    assert "C2" in message


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("POLL_INTERVAL_SECONDS", "0"),
        ("POLL_INTERVAL_SECONDS", "abc"),
        ("POLL_INTERVAL_SECONDS", "nan"),
        ("MOCK_CAD_DELAY_SECONDS", "-1"),
        ("HEARTBEAT_INTERVAL_SECONDS", "0"),
        ("MOCK_CAD_FAIL_MODE", "random:7"),
        ("MOCK_CAD_FAIL_MODE", "explode"),
        ("MOCK_TEMPLATE_ALLOWLIST", " , "),
        ("MOCK_TEMPLATE_ALLOWLIST", "ok,../etc"),
        ("CAD_CONTRACT_VERSION", "one"),
        ("CAD_CONTRACT_VERSION", "2.0"),
        ("BACKEND_INTERNAL_URL", "ftp://x"),
        ("BACKEND_INTERNAL_URL", "http://user:pw@host/x"),
        ("CAD_WORKER_ID", "has space"),
        ("LOG_LEVEL", "LOUD"),
    ],
)
def test_invalid_values(name: str, value: str) -> None:
    assert len(problems({**VALID, name: value})) == 1


def test_problems_never_contain_values() -> None:
    all_problems = problems(
        {**VALID, "CAD_WORKER_ID": "bad id", "BACKEND_INTERNAL_URL": "http://user:topsecret@h/x"}
    )
    assert "topsecret" not in " ".join(all_problems)


def test_secret_is_hidden_in_repr_and_str() -> None:
    s = load_settings(VALID)
    assert API_KEY not in repr(s)
    assert API_KEY not in str(s.api_key)
    assert API_KEY not in repr(s.api_key)
    assert s.api_key.reveal() == API_KEY


def test_read_env_file(tmp_path: Path) -> None:
    f = tmp_path / ".env"
    f.write_text("# comment\n\nA=1\nB = \"two words\"\nC='x'\nnoequals\n", encoding="utf-8")
    assert read_env_file(f) == {"A": "1", "B": "two words", "C": "x"}


def test_process_environment_wins_over_env_file(tmp_path: Path) -> None:
    f = tmp_path / ".env"
    f.write_text("A=file\nB=file\n", encoding="utf-8")
    assert main_module.environment({"A": "process"}, f) == {"A": "process", "B": "file"}
    assert main_module.environment({"A": "process"}, tmp_path / "missing") == {"A": "process"}


def test_main_exits_with_a_clear_message_on_bad_config(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)  # no .env here
    for key in ("BACKEND_INTERNAL_URL", "CAD_WORKER_API_KEY", "CAD_WORKER_ID"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("CAD_WORKER_API_KEY", API_KEY)
    monkeypatch.setenv("WORKER_MODE", "real")
    with caplog.at_level(logging.INFO):
        assert main_module.main() == EXIT_CONFIG
    assert "BACKEND_INTERNAL_URL is required" in caplog.text
    assert "CAD_WORKER_ID is required" in caplog.text
    assert "WORKER_MODE must be 'mock'" in caplog.text
    assert API_KEY not in caplog.text
