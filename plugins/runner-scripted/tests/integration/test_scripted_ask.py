"""A script asks mid-step: a valid ask call pauses the run, and the run carries on with the
answer it's resumed with, checked against the step's `resumed`; a malformed one is an error
result the step can expect, and the run doesn't pause (spec: scripted-runner, "A script can ask
mid-step"; mid-step-ask design D11)."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from scripted_harness import Session

ROOT = Path(__file__).resolve().parents[4]
ASK = json.loads(
    (ROOT / "packages/troupe-plugin-sdk/tests/ask_pausing.json").read_text(encoding="utf-8")
)
"""ask as troupe's run start offers it (troupe's own tests keep this file current)."""
INIT = {"type": "init", "runner": {"name": "scripted", "version": "0.0.1"}, "tools": ["ask"]}
OK = {"type": "result", "status": "ok", "message": "done"}
QUESTION = {
    "headline": "Keep the v1 flag or drop it?",
    "synopsis": "Nothing in the theatre reads --v1 any more.",
    "answer": {"type": "choice", "options": [{"label": "keep"}, {"label": "drop"}]},
    "recommendation": {"answer": "drop", "rationale": "nobody passes it"},
}
ANSWER = {
    "answer": {"type": "choice", "value": ["drop"]},
    "by": "human:ada@example.com",
    "role": "director",
    "reason": "nobody uses it",
}
"""The call's result once ada answers drop, as troupe gives it to the runner."""


@pytest.fixture
def sessions() -> Iterator[list[Session]]:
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


def _script(question: dict[str, Any], **tool: Any) -> dict[str, Any]:  # noqa: ANN401
    # As JSON text: a script's input object takes only text, numbers and true or false.
    ask = {"name": "ask", "input": json.dumps(question), "callId": "c3", **tool}
    return {"steps": [{"event": INIT}, {"tool": ask}, {"event": OK}]}


def _play(
    sessions: list[Session],
    tmp_path: Path,
    script: dict[str, Any],
    **start: Any,  # noqa: ANN401
) -> list[dict[str, Any]]:
    session = _session(sessions, tmp_path / "work")
    started = session.play(
        script,
        capabilities=["resume"],
        pausing={"tools": [ASK], "conversation": str(tmp_path / "state" / "c.json")},
        **start,
    )
    assert "result" in started, started
    events = [m["params"] for m in session.until_result() if m.get("method") == "run/event"]
    session.validate_all()
    return events


def _resumed(
    sessions: list[Session], tmp_path: Path, script: dict[str, Any]
) -> list[dict[str, Any]]:
    (tmp_path / "state").mkdir()
    paused = _play(sessions, tmp_path, script)
    assert [e["type"] for e in paused] == ["init", "tool_call", "result"]
    assert paused[-1]["status"] == "paused"
    assert paused[-1]["pause"]["tool"] == "ask"
    return _play(
        sessions,
        tmp_path,
        script,
        resume={
            "conversation": str(tmp_path / "state" / "c.json"),
            "call": {"callId": "c3", "tool": "ask"},
            "result": {"content": json.dumps(ANSWER), "isError": False},
            "seq": 3,
        },
    )


def test_a_valid_ask_pauses_and_carries_on_with_the_answer_the_step_expects(
    sessions: list[Session], tmp_path: Path
) -> None:
    script = _script(QUESTION, resumed={"answer": ["drop"], "by": "human:ada@example.com"})
    events = _resumed(sessions, tmp_path, script)
    assert [e["type"] for e in events] == ["init", "tool_result", "result"]
    assert events[-1]["status"] == "ok"


@pytest.mark.parametrize(
    ("field", "expected"),
    [("answer", ["keep"]), ("answer", "drop"), ("role", "writer"), ("reason", "it's old")],
    ids=["another answer", "the label, not the typed value", "another role", "another reason"],
)
def test_an_answer_the_step_doesnt_expect_ends_the_run_with_an_error_naming_it(
    sessions: list[Session],
    tmp_path: Path,
    field: str,
    expected: Any,  # noqa: ANN401
) -> None:
    events = _resumed(sessions, tmp_path, _script(QUESTION, resumed={field: expected}))
    result = events[-1]
    assert result["status"] == "error"
    assert "tool step 1:" in result["message"]
    assert field in result["message"]


def test_a_malformed_ask_is_an_error_result_the_step_expects_and_the_run_doesnt_pause(
    sessions: list[Session], tmp_path: Path
) -> None:
    question = {key: value for key, value in QUESTION.items() if key != "recommendation"}
    events = _play(sessions, tmp_path, _script(question, isError=True))
    assert [e["type"] for e in events] == ["init", "tool_call", "tool_result", "result"]
    assert events[2]["isError"] is True
    assert "recommendation" in events[2]["outputSummary"]
    assert events[-1]["status"] == "ok"


def test_a_malformed_ask_where_the_step_expects_no_error_ends_the_run_with_an_error(
    sessions: list[Session], tmp_path: Path
) -> None:
    question = {key: value for key, value in QUESTION.items() if key != "recommendation"}
    events = _play(sessions, tmp_path, _script(question, isError=False))
    assert [e["type"] for e in events] == ["init", "tool_call", "tool_result", "result"]
    assert events[-1]["status"] == "error"
