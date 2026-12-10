"""A script calls wait-for mid-step: the call pauses the run, and the run carries on with what
troupe saw, checked against the step's `resumed`, or with the error troupe gave the call, checked
against its `resumedError` (spec: scripted-runner, "A script can check the result it was carried on
with", "A script can expect the error it was carried on with"; wait-for design D7, D11)."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from scripted_harness import Session

ROOT = Path(__file__).resolve().parents[4]
WAIT_FOR = json.loads(
    (ROOT / "packages/troupe-plugin-sdk/tests/wait_for_pausing.json").read_text(encoding="utf-8")
)
"""wait-for as troupe's run start offers it (troupe's own tests keep this file current)."""
INIT = {"type": "init", "runner": {"name": "scripted", "version": "0.0.1"}, "tools": ["wait-for"]}
OK = {"type": "result", "status": "ok", "message": "done"}
CALL = {"source": "github", "pr": 12, "transition": "merged"}
SEEN = {
    "pr": {"type": "number", "value": 12},
    "repo": {"type": "text", "value": "troupe-run/troupe"},
    "transition": {"type": "choice", "value": ["merged"]},
    "at": {"type": "datetime", "value": "2026-12-05T10:31:00+00:00"},
    "by": {"type": "text", "value": "ada"},
}
"""The call's result once troupe sees PR 12 merged by ada, as troupe gives it to the runner."""
MISSING = (
    "wait-for can't wait for PR #99: there's no pull request #99 in troupe-run/troupe. Check the "
    "number, or name the repository with repo."
)
"""The error troupe gives the call when the pull request isn't there."""


@pytest.fixture
def sessions() -> Iterator[list[Session]]:
    made: list[Session] = []
    try:
        yield made
    finally:
        for session in made:
            session.kill()


def _script(**tool: Any) -> dict[str, Any]:  # noqa: ANN401
    call = {"name": "wait-for", "input": CALL, "callId": "c3", **tool}
    return {"steps": [{"event": INIT}, {"tool": call}, {"event": OK}]}


def _play(
    sessions: list[Session],
    tmp_path: Path,
    script: dict[str, Any],
    **start: Any,  # noqa: ANN401
) -> list[dict[str, Any]]:
    workspace = tmp_path / "work"
    workspace.mkdir(exist_ok=True)
    session = Session(workspace)
    sessions.append(session)
    started = session.play(
        script,
        capabilities=["resume"],
        pausing={"tools": [WAIT_FOR], "conversation": str(tmp_path / "state" / "c.json")},
        **start,
    )
    assert "result" in started, started
    events = [m["params"] for m in session.until_result() if m.get("method") == "run/event"]
    session.validate_all()
    return events


def _resumed(
    sessions: list[Session], tmp_path: Path, script: dict[str, Any], content: str, *, error: bool
) -> list[dict[str, Any]]:
    (tmp_path / "state").mkdir()
    paused = _play(sessions, tmp_path, script)
    assert [e["type"] for e in paused] == ["init", "tool_call", "result"]
    assert paused[-1]["status"] == "paused"
    assert paused[-1]["pause"]["tool"] == "wait-for"
    return _play(
        sessions,
        tmp_path,
        script,
        resume={
            "conversation": str(tmp_path / "state" / "c.json"),
            "call": {"callId": "c3", "tool": "wait-for"},
            "result": {"content": content, "isError": error},
            "seq": 3,
        },
    )


def test_a_wait_for_pauses_and_carries_on_with_what_troupe_saw(
    sessions: list[Session], tmp_path: Path
) -> None:
    script = _script(resumed={"by": "ada", "transition": ["merged"]})
    events = _resumed(sessions, tmp_path, script, json.dumps(SEEN), error=False)
    assert [e["type"] for e in events] == ["init", "tool_result", "result"]
    assert events[-1]["status"] == "ok"


def test_a_wait_for_carried_on_with_the_error_its_step_expects_ends_ok(
    sessions: list[Session], tmp_path: Path
) -> None:
    script = _script(resumedError="no pull request #99")
    events = _resumed(sessions, tmp_path, script, MISSING, error=True)
    assert [e["type"] for e in events] == ["init", "tool_result", "result"]
    assert events[1]["isError"] is True
    assert events[-1]["status"] == "ok"


def test_an_error_where_the_step_expects_outputs_ends_the_run_with_an_error_naming_it(
    sessions: list[Session], tmp_path: Path
) -> None:
    events = _resumed(sessions, tmp_path, _script(resumed={"by": "ada"}), MISSING, error=True)
    result = events[-1]
    assert result["status"] == "error"
    assert result["message"].startswith("tool step 1: it was carried on with an error")


@pytest.mark.parametrize(
    ("content", "error", "got"),
    [(MISSING.replace("#99", "#98"), True, "an error"), (json.dumps(SEEN), False, "a result")],
    ids=["another error", "outputs"],
)
def test_a_result_the_steps_resumed_error_doesnt_hold_ends_the_run_with_an_error(
    sessions: list[Session], tmp_path: Path, content: str, *, error: bool, got: str
) -> None:
    script = _script(resumedError="no pull request #99")
    events = _resumed(sessions, tmp_path, script, content, error=error)
    result = events[-1]
    assert result["status"] == "error"
    assert result["message"].startswith(f"tool step 1: it was carried on with {got}")
    assert "'no pull request #99'" in result["message"]
