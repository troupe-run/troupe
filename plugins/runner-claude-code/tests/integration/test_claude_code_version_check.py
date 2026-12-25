"""A run that can pause starts only with a Claude Code new enough to pause (spec:
claude-code-pausing, "Pausing needs a Claude Code new enough to defer"; claude-code-resume D8)."""

import json
import os
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from claude_code_runner_shared import end_sessions, record_fixture  # noqa: F401
from claude_harness import FIXTURES, TIMEOUT, Session
from fake_claude import install
from troupe_runner_claude_code.command import ENGINE_ENVIRONMENT
from troupe_runner_claude_code.defaults import CLAUDE_STOP_GRACE_SECONDS, MIN_PAUSING_VERSION
from troupe_runner_claude_code.processes import claude_version

NEVER_ANSWERS_MS = str(int(2 * TIMEOUT * 1000))
"""How long the stand-in takes to answer ``--version`` when a test means it never does: twice the
allowance, so a bound of ``TIMEOUT`` still tells answering at once from waiting at any
TROUPE_TEST_ALLOWANCE."""

MINIMUM = ".".join(str(part) for part in MIN_PAUSING_VERSION)

WAIT = {
    "name": "wait",
    "description": "Wait for a length of time, then carry on.",
    "inputs": {
        "for": {
            "description": "How long to wait, such as 90s or 10m.",
            "required": True,
            "value": {"type": "duration"},
        }
    },
}


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    path = tmp_path / "workspace"
    path.mkdir()
    return path


@pytest.fixture
def sessions() -> Iterator[list[Session]]:
    """Each test's runners, killed at teardown; a stand-in claude left running fails the test."""
    started: list[Session] = []
    yield started
    end_sessions(started)


def _env(tmp_path: Path, record: Path, **fake: str) -> dict[str, str]:
    install(tmp_path / "bin")
    env = {"PATH": str(tmp_path / "bin"), "FAKE_CLAUDE_RECORD": str(record)}
    for name in ("COMSPEC", "PATHEXT", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR"):
        if name in os.environ:
            env[name] = os.environ[name]
    env.update({f"FAKE_CLAUDE_{name.upper()}": value for name, value in fake.items()})
    return env


def _pausing(tmp_path: Path) -> dict[str, Any]:
    return {"tools": [WAIT], "conversation": str(tmp_path / "conversation.json")}


def _start(
    tmp_path: Path, workspace: Path, record: Path, sessions: list[Session], **fake: str
) -> dict[str, Any]:
    session = Session(workspace, _env(tmp_path, record, **fake))
    sessions.append(session)
    return session.start(capabilities=["step-tools", "resume"], pausing=_pausing(tmp_path))


@pytest.mark.parametrize("found", ["2.1.200 (Claude Code)", "2.0.999", "1.9.400 (Claude Code)"])
def test_a_claude_code_older_than_the_minimum_is_refused_naming_both_versions(
    tmp_path: Path, workspace: Path, record: Path, sessions: list[Session], found: str
) -> None:
    answer = _start(tmp_path, workspace, record, sessions, version=found)
    data = answer["error"]["data"]
    assert data["code"] == "claude-code.cannot-pause"
    assert data["details"] == {"minimum": MINIMUM, "found": found}
    assert found in data["problem"]
    assert MINIMUM in data["fix"]
    assert not record.exists()  # the run's Claude Code never started


@pytest.mark.parametrize("found", ["", "Claude Code", "2.1", "2.1.336-beta", "v2.1.336"])
def test_a_version_the_runner_cant_read_is_refused(
    tmp_path: Path, workspace: Path, record: Path, sessions: list[Session], found: str
) -> None:
    answer = _start(tmp_path, workspace, record, sessions, version=found)
    data = answer["error"]["data"]
    assert data["code"] == "claude-code.cannot-pause"
    assert data["details"] == {"minimum": MINIMUM, "found": found}
    assert "isn't a version the runner can read" in data["problem"]


@pytest.mark.parametrize("found", [f"{MINIMUM} (Claude Code)", MINIMUM, "2.1.336 (Claude Code)"])
def test_the_minimum_and_newer_start(
    tmp_path: Path, workspace: Path, record: Path, sessions: list[Session], found: str
) -> None:
    lines = FIXTURES / "success-with-tools" / "recording.jsonl"
    answer = _start(tmp_path, workspace, record, sessions, version=found, fixture=str(lines))
    assert "result" in answer, answer


def test_a_run_without_pausing_starts_with_an_old_claude_code_and_never_asks_its_version(
    tmp_path: Path, workspace: Path, record: Path, sessions: list[Session]
) -> None:
    # S1: a run offered no pausing tool is as on main, whatever the version.
    lines = FIXTURES / "success-with-tools" / "recording.jsonl"
    session = Session(
        workspace,
        _env(
            tmp_path,
            record,
            version="garbage",
            fixture=str(lines),
            version_wait_ms=NEVER_ANSWERS_MS,
        ),
    )
    sessions.append(session)
    started = time.monotonic()
    answer = session.start(capabilities=["step-tools", "resume"])
    assert "result" in answer, answer
    assert time.monotonic() - started < TIMEOUT  # it didn't wait on --version
    session.until_result()
    assert json.loads(record.read_text(encoding="utf-8"))["argv"][0] != "--version"


def test_claude_version_reads_the_stand_ins_answer(tmp_path: Path) -> None:
    claude = install(tmp_path / "bin", {"FAKE_CLAUDE_VERSION": "2.1.336 (Claude Code)"})
    env = {**os.environ, **ENGINE_ENVIRONMENT}
    assert claude_version(claude, tmp_path, env, TIMEOUT, CLAUDE_STOP_GRACE_SECONDS) == (
        "2.1.336 (Claude Code)"
    )


def test_claude_version_that_doesnt_answer_in_time_is_none_and_stopped(tmp_path: Path) -> None:
    claude = install(tmp_path / "bin", {"FAKE_CLAUDE_VERSION_WAIT_MS": NEVER_ANSWERS_MS})
    started = time.monotonic()
    assert claude_version(claude, tmp_path, dict(os.environ), 1.0, 1.0) is None
    assert time.monotonic() - started < TIMEOUT


def test_claude_version_that_exits_non_zero_is_none(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    if sys.platform == "win32":
        claude = bin_dir / "claude.cmd"
        claude.write_text("@echo 2.1.336 (Claude Code)\r\n@exit /b 3\r\n", encoding="utf-8")
    else:
        claude = bin_dir / "claude"
        claude.write_text("#!/bin/sh\necho '2.1.336 (Claude Code)'\nexit 3\n", encoding="utf-8")
        claude.chmod(0o755)
    assert claude_version(claude, tmp_path, dict(os.environ), TIMEOUT, 1.0) is None


def test_claude_version_that_cant_start_is_none(tmp_path: Path) -> None:
    assert claude_version(tmp_path / "missing", tmp_path, dict(os.environ), TIMEOUT, 1.0) is None
