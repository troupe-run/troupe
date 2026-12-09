"""What the runner's process tests share."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from claude_harness import Session


def keeps_session(argv: list[str]) -> bool:
    """Whether Claude Code was launched to keep a session on disk: without
    ``--no-session-persistence``."""
    return "--no-session-persistence" not in argv


def has_pause_hook(settings: str | None) -> bool:
    """Whether the runner's settings file gives Claude Code a hook (only a run offered pausing
    tools has one: claude-code-resume design D1)."""
    if settings is None:
        return False
    data = json.loads(settings)
    return isinstance(data, dict) and bool(data.get("hooks"))


def check_session_kept_only_with_pausing(record: Path) -> None:
    """Design S2: a run whose launch has no pause hook keeps no session, so nothing lands in the
    person's Claude Code config directory; and a run that keeps one has the hook."""
    if not record.exists():
        return
    data = json.loads(record.read_text(encoding="utf-8"))
    argv = data.get("argv")
    if not isinstance(argv, list):
        return  # the stand-in was stopped before it read its standard input
    settings = data.get("files", {}).get("--settings")
    assert keeps_session(argv) == has_pause_hook(settings), (
        f"Claude Code was launched with {argv!r}: a session is kept exactly when the runner's "
        "pause hook is set"
    )


@pytest.fixture(name="record")
def record_fixture(tmp_path: Path) -> Iterator[Path]:
    path = tmp_path / "record.json"
    yield path
    check_session_kept_only_with_pausing(path)


def end_sessions(started: list[Session]) -> None:
    """Kill each test's runners at teardown as troupe would. A stand-in claude still running after
    that fails the test (reap-fake-claude design D2)."""
    for session in started:  # every one first, so a check that raises can't leave one running
        session.kill()
    left = []
    for session in started:
        if (pid := session.stand_in_left_running()) is not None:
            left.append(f"stand-in claude {pid} (workspace {session.workspace})")
    if left:
        pytest.fail(
            "A stand-in claude was still running after its runner was killed. End the runner as "
            "troupe does (kill its process group): " + "; ".join(left),
            pytrace=False,
        )
