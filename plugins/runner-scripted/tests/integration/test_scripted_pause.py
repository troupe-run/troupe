"""The scripted runner pauses on a pausing tool's call and carries on from its place in the script
(spec: scripted-runner, "A script can pause on a pausing tool's call" and "A script can check the
result it was carried on with"; runner-resume design D6)."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from scripted_harness import Session

INIT = {"type": "init", "runner": {"name": "scripted", "version": "0.0.1"}, "tools": ["wait"]}
OK = {"type": "result", "status": "ok", "message": "done"}
WAIT = {
    "name": "wait",
    "description": "Wait for a length of time, then carry on.",
    "inputs": {
        "for": {"description": "How long.", "required": True, "value": {"type": "duration"}}
    },
}
DUE = "2026-12-09T09:15:00+11:00"
OUTPUT = {
    "for": {"type": "duration", "value": 900},
    "due": {"type": "datetime", "value": DUE},
    "resumed": {"type": "datetime", "value": DUE},
    "early": {"type": "yes-no", "value": "no"},
}
"""The wait's outputs when it's resumed once due, as troupe gives them to the runner."""


@pytest.fixture
def sessions(tmp_path: Path) -> Iterator[list[Session]]:
    made: list[Session] = []
    try:
        yield made
    finally:
        for session in made:
            session.kill()


def _session(sessions: list[Session], workspace: Path) -> Session:
    workspace.mkdir(exist_ok=True)
    session = Session(workspace)
    sessions.append(session)
    return session


def _script(*middle: dict[str, Any], resumed: dict[str, Any] | None = None) -> dict[str, Any]:
    wait = {"name": "wait", "input": {"for": "15m"}, "callId": "c7"}
    if resumed is not None:
        wait["resumed"] = resumed
    return {"steps": [{"event": INIT}, {"tool": wait}, *middle, {"event": OK}]}


def _paused(sessions: list[Session], tmp_path: Path, script: dict[str, Any]) -> Path:
    """Play ``script`` to its pause; the conversation it wrote."""
    conversation = tmp_path / "state" / "conversation.json"
    conversation.parent.mkdir()
    session = _session(sessions, tmp_path / "work")
    started = session.play(
        script,
        capabilities=["resume"],
        pausing={"tools": [WAIT], "conversation": str(conversation)},
    )
    assert "result" in started, started
    events = [m["params"] for m in session.until_result() if m.get("method") == "run/event"]
    assert [e["type"] for e in events] == ["init", "tool_call", "result"]
    assert events[-1]["status"] == "paused"
    assert events[-1]["pause"] == {"callId": "c7", "tool": "wait", "input": {"for": "15m"}}
    session.validate_all()
    return conversation


def _resumed(
    sessions: list[Session], tmp_path: Path, script: dict[str, Any], conversation: Path
) -> tuple[Session, list[dict[str, Any]]]:
    session = _session(sessions, tmp_path / "work")
    started = session.play(
        script,
        capabilities=["resume"],
        pausing={"tools": [WAIT], "conversation": str(tmp_path / "state" / "again.json")},
        resume={
            "conversation": str(conversation),
            "call": {"callId": "c7", "tool": "wait"},
            "result": {"content": json.dumps(OUTPUT, separators=(",", ":")), "isError": False},
            "seq": 3,
        },
    )
    assert "result" in started, started
    events = [m["params"] for m in session.until_result() if m.get("method") == "run/event"]
    session.validate_all()
    return session, events


def test_a_tester_that_waits_pauses_after_the_call_and_carries_on_from_the_next_step(
    sessions: list[Session], tmp_path: Path
) -> None:
    script = _script({"writeFile": {"path": "notes.txt", "content": "after the wait"}})
    conversation = _paused(sessions, tmp_path, script)
    assert not (tmp_path / "work" / "notes.txt").exists()
    _, events = _resumed(sessions, tmp_path, script, conversation)
    assert [(e["type"], e["seq"]) for e in events] == [
        ("init", 3),
        ("tool_result", 4),
        ("result", 5),
    ]
    assert events[1]["callId"] == "c7"
    assert events[1]["isError"] is False
    assert events[-1]["status"] == "ok"
    assert (tmp_path / "work" / "notes.txt").read_text(encoding="utf-8") == "after the wait"


def test_a_pausing_tool_that_isn_t_offered_is_an_unknown_tool_and_the_script_plays_on(
    sessions: list[Session], tmp_path: Path
) -> None:
    wait = {"name": "wait", "input": {"for": "15m"}, "callId": "c7", "isError": True}
    session = _session(sessions, tmp_path / "work")
    session.play({"steps": [{"event": INIT}, {"tool": wait}, {"event": OK}]})
    events = [m["params"] for m in session.until_result() if m.get("method") == "run/event"]
    assert [e["type"] for e in events] == ["init", "tool_call", "tool_result", "result"]
    assert events[2]["isError"] is True
    assert "wait" in events[2]["outputSummary"]
    assert events[-1]["status"] == "ok"
    session.validate_all()


def test_the_runner_accepts_resume_when_it_s_offered(
    sessions: list[Session], tmp_path: Path
) -> None:
    session = _session(sessions, tmp_path / "work")
    answer = session.initialize(["resume", "transcript-kinds"])
    assert answer["result"]["capabilities"] == ["resume"]
    session.validate_all()


def test_a_resume_whose_result_doesn_t_hold_what_the_step_expects_ends_with_an_error(
    sessions: list[Session], tmp_path: Path
) -> None:
    script = _script(resumed={"early": "yes"})
    conversation = _paused(sessions, tmp_path, script)
    _, events = _resumed(sessions, tmp_path, script, conversation)
    result = events[-1]
    assert result["type"] == "result"
    assert result["status"] == "error"
    assert "tool step 2" in result["message"]
    assert "early" in result["message"]


def test_a_resume_whose_result_holds_what_the_step_expects_plays_on(
    sessions: list[Session], tmp_path: Path
) -> None:
    script = _script(resumed={"early": "no", "due": DUE})
    conversation = _paused(sessions, tmp_path, script)
    _, events = _resumed(sessions, tmp_path, script, conversation)
    assert events[-1]["status"] == "ok"
