"""A Claude Code run pauses on a pausing call, keeps its session in troupe's conversation file, and
is carried on from it (spec: claude-code-pausing, "A deferred call maps to a paused result", "The
session is kept only in troupe's store", "A resumed run carries Claude Code's session on" and
"Each part reports only its own cost"; claude-code-resume design D3 to D7).

Claude Code is the stand-in, in its defer mode: it runs the runner's real pause hook and MCP
server, and keeps its session under a CLAUDE_CONFIG_DIR of the test's own."""

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from claude_code_runner_shared import end_sessions, record_fixture  # noqa: F401
from claude_harness import Session, wait_for_record
from fake_claude import install
from troupe_plugin_sdk import conversation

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
RESULT = {"content": '{"waited":"1m"}', "isError": False}
ASK = json.loads(
    (
        Path(__file__).resolve().parents[4] / "packages/troupe-plugin-sdk/tests/ask_pausing.json"
    ).read_text(encoding="utf-8")
)
"""ask as troupe's run start offers it (troupe's own tests keep this file current)."""
QUESTION = {
    "headline": "Keep the v1 flag or drop it?",
    "synopsis": "Nothing has read it since 0.4.",
    "answer": {"type": "choice", "options": [{"label": "keep"}, {"label": "drop"}]},
    "recommendation": {"answer": "drop", "rationale": "Nothing reads it."},
}
ANSWER = {"content": '{"answer":"keep"}', "isError": False}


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
    env = {
        "PATH": str(tmp_path / "bin"),
        "FAKE_CLAUDE_RECORD": str(record),
        "CLAUDE_CONFIG_DIR": str(tmp_path / "config"),
    }
    for name in ("COMSPEC", "PATHEXT", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR"):
        if name in os.environ:
            env[name] = os.environ[name]
    env.update({f"FAKE_CLAUDE_{name.upper()}": value for name, value in fake.items()})
    return env


def _sessions_in_config(tmp_path: Path) -> list[Path]:
    return sorted((tmp_path / "config").glob("projects/*/*"))


def _run(
    tmp_path: Path,
    workspace: Path,
    record: Path,
    sessions: list[Session],
    name: str,
    resume: dict[str, Any] | None = None,
    tools: tuple[dict[str, Any], ...] = (WAIT,),
    **fake: str,
) -> tuple[Session, list[dict[str, Any]], Path]:
    """One part, offered ``tools``: its events up to the result, and its conversation file's
    path."""
    state = tmp_path / name
    state.mkdir()
    session = Session(workspace, _env(tmp_path, record, **fake))
    sessions.append(session)
    pausing = {"tools": list(tools), "conversation": str(state / "conversation.json")}
    answer = session.start(capabilities=["step-tools", "resume"], pausing=pausing, resume=resume)
    assert "result" in answer, answer
    events = [m["params"] for m in session.until_result() if m.get("method") == "run/event"]
    session.close_stdin()
    session.wait()
    session.validate_all()
    return session, events, state / "conversation.json"


def _result(events: list[dict[str, Any]]) -> dict[str, Any]:
    return events[-1]


def _resume(
    conversation_file: Path,
    seq: int,
    call_id: str = "toolu_wait",
    tool: str = "wait",
    result: dict[str, Any] = RESULT,
) -> dict[str, Any]:
    return {
        "conversation": str(conversation_file),
        "call": {"callId": call_id, "tool": tool},
        "result": result,
        "seq": seq,
    }


def test_a_pausing_call_pauses_the_run_and_keeps_its_session_in_troupes_file(
    tmp_path: Path, workspace: Path, record: Path, sessions: list[Session]
) -> None:
    _, events, kept = _run(
        tmp_path, workspace, record, sessions, "one", defer='["wait", {"for": "1m"}]'
    )
    [call] = [e for e in events if e["type"] == "tool_call"]
    assert (call["callId"], call["tool"]) == ("toolu_wait", "wait")
    result = _result(events)
    assert result["status"] == "paused"
    assert result["pause"] == {"callId": "toolu_wait", "tool": "wait", "input": {"for": "1m"}}
    assert result["costUsd"] == 0.01
    data = conversation.read(kept, "claude-code")
    assert isinstance(data, dict)
    argv = json.loads(record.read_text(encoding="utf-8"))["argv"]
    assert data["sessionId"] == argv[argv.index("--session-id") + 1]
    assert data["costUsd"] == 0.01
    assert data["pause"] == {"callId": "toolu_wait", "tool": "wait", "input": {"for": "1m"}}
    assert [json.loads(line)["type"] for line in data["session"]] == ["user", "assistant", "cost"]
    assert json.loads(data["session"][0])["message"]["content"] == "say hi"
    assert _sessions_in_config(tmp_path) == []


def test_a_paused_run_is_carried_on_from_its_session(
    tmp_path: Path, workspace: Path, record: Path, sessions: list[Session]
) -> None:
    _, first, kept = _run(
        tmp_path, workspace, record, sessions, "one", defer='["wait", {"for": "1m"}]'
    )
    seq = first[-1]["seq"] + 1
    _, events, _ = _run(
        tmp_path,
        workspace,
        record,
        sessions,
        "two",
        resume=_resume(kept, seq),
        defer='["wait", {"for": "1m"}]',
    )
    assert [e["type"] for e in events[:2]] == ["init", "tool_result"]
    assert events[0]["seq"] == seq
    assert events[1]["seq"] == seq + 1
    assert events[1]["callId"] == "toolu_wait"
    assert events[1]["outputSummary"] == RESULT["content"]
    # The MCP server answered the deferred call with troupe's result, and the run went on.
    turns = [e["text"] for e in events if e["type"] == "turn"]
    assert turns == [f"carried on after {RESULT['content']}"]
    assert not [e for e in events if e["type"] == "log" and "never reported" in e["message"]]
    result = _result(events)
    assert result["status"] == "ok"
    assert result["costUsd"] == pytest.approx(0.01)  # 0.02 in all, less the first part's 0.01
    recorded = json.loads(record.read_text(encoding="utf-8"))
    argv = recorded["argv"]
    resumed = Path(argv[argv.index("--resume") + 1])
    assert resumed.name == f"{conversation.read(kept, 'claude-code')['sessionId']}.jsonl"  # type: ignore[index]
    assert "--session-id" not in argv
    assert recorded["stdin"] == ""
    assert argv[argv.index("--max-budget-usd") + 1] == "5"
    assert _sessions_in_config(tmp_path) == []


def test_a_second_pause_keeps_the_session_with_both_parts(
    tmp_path: Path, workspace: Path, record: Path, sessions: list[Session]
) -> None:
    _, first, kept = _run(
        tmp_path, workspace, record, sessions, "one", defer='["wait", {"for": "1m"}]'
    )
    _, second, kept_again = _run(
        tmp_path,
        workspace,
        record,
        sessions,
        "two",
        resume=_resume(kept, first[-1]["seq"] + 1),
        defer='["wait", {"for": "1m"}]',
        defer_again='["wait", {"for": "2m"}]',
    )
    result = _result(second)
    assert result["status"] == "paused"
    assert result["pause"] == {"callId": "toolu_again", "tool": "wait", "input": {"for": "2m"}}
    data = conversation.read(kept_again, "claude-code")
    before = conversation.read(kept, "claude-code")
    assert isinstance(data, dict)
    assert isinstance(before, dict)
    assert data["session"][: len(before["session"])] == before["session"]
    assert data["costUsd"] == pytest.approx(0.02)
    assert data["sessionId"] == before["sessionId"]
    assert result["costUsd"] == pytest.approx(0.01)


def test_an_ask_pauses_the_run_with_its_question_as_any_pausing_call_does(
    tmp_path: Path, workspace: Path, record: Path, sessions: list[Session]
) -> None:
    # mid-step-ask: ask reaches Claude Code through the same hook as wait, checked by the SDK.
    _, events, kept = _run(
        tmp_path,
        workspace,
        record,
        sessions,
        "one",
        tools=(ASK,),
        defer=json.dumps(["ask", QUESTION]),
    )
    result = _result(events)
    assert result["status"] == "paused"
    assert result["pause"] == {"callId": "toolu_wait", "tool": "ask", "input": QUESTION}
    data = conversation.read(kept, "claude-code")
    assert isinstance(data, dict)
    assert data["pause"] == result["pause"]


def test_an_answered_ask_carries_the_run_on_with_the_answer(
    tmp_path: Path, workspace: Path, record: Path, sessions: list[Session]
) -> None:
    asked = json.dumps(["ask", QUESTION])
    _, first, kept = _run(tmp_path, workspace, record, sessions, "one", tools=(ASK,), defer=asked)
    resume = _resume(kept, first[-1]["seq"] + 1, tool="ask", result=ANSWER)
    _, events, _ = _run(
        tmp_path, workspace, record, sessions, "two", resume=resume, tools=(ASK,), defer=asked
    )
    assert [e["type"] for e in events[:2]] == ["init", "tool_result"]
    assert (events[1]["callId"], events[1]["outputSummary"]) == ("toolu_wait", ANSWER["content"])
    assert [e["text"] for e in events if e["type"] == "turn"] == [
        f"carried on after {ANSWER['content']}"
    ]
    assert _result(events)["status"] == "ok"
    assert _sessions_in_config(tmp_path) == []


def test_a_malformed_ask_is_an_error_result_the_agent_can_fix_and_the_run_goes_on(
    tmp_path: Path, workspace: Path, record: Path, sessions: list[Session]
) -> None:
    unrecommended = {name: value for name, value in QUESTION.items() if name != "recommendation"}
    _, events, kept = _run(
        tmp_path,
        workspace,
        record,
        sessions,
        "one",
        tools=(ASK,),
        defer=json.dumps(["ask", unrecommended]),
    )
    [answer] = [e for e in events if e["type"] == "tool_result"]
    assert answer["isError"] is True
    assert "Fix it and call ask again" in answer["outputSummary"]
    assert "recommendation" in answer["outputSummary"]
    assert _result(events)["status"] == "ok"
    assert not kept.exists()


WAIT_FOR = json.loads(
    (
        Path(__file__).resolve().parents[4]
        / "packages/troupe-plugin-sdk/tests/wait_for_pausing.json"
    ).read_text(encoding="utf-8")
)
"""wait-for as troupe's run start offers it (troupe's own tests keep this file current)."""
PR_12 = {"source": "github", "pr": 12, "transition": "merged"}
SEEN = {"content": '{"by":"ada","transition":"merged"}', "isError": False}
MISSING = {"content": "wait-for can't wait for PR #99: it isn't there.", "isError": True}


def test_a_wait_for_pauses_the_run_as_any_pausing_call_does(
    tmp_path: Path, workspace: Path, record: Path, sessions: list[Session]
) -> None:
    # wait-for: it reaches Claude Code through the same hook as wait and ask (wait-for D11).
    called = json.dumps(["wait-for", PR_12])
    _, events, kept = _run(
        tmp_path, workspace, record, sessions, "one", tools=(WAIT_FOR,), defer=called
    )
    result = _result(events)
    assert result["status"] == "paused"
    assert result["pause"] == {"callId": "toolu_wait", "tool": "wait-for", "input": PR_12}
    data = conversation.read(kept, "claude-code")
    assert isinstance(data, dict)
    assert data["pause"] == result["pause"]


@pytest.mark.parametrize("given", [SEEN, MISSING], ids=["what troupe saw", "an error"])
def test_a_wait_for_carries_the_run_on_with_its_result(
    tmp_path: Path,
    workspace: Path,
    record: Path,
    sessions: list[Session],
    given: dict[str, Any],
) -> None:
    called = json.dumps(["wait-for", PR_12])
    _, first, kept = _run(
        tmp_path, workspace, record, sessions, "one", tools=(WAIT_FOR,), defer=called
    )
    resume = _resume(kept, first[-1]["seq"] + 1, tool="wait-for", result=given)
    _, events, _ = _run(
        tmp_path,
        workspace,
        record,
        sessions,
        "two",
        resume=resume,
        tools=(WAIT_FOR,),
        defer=called,
    )
    [carried] = [e for e in events if e["type"] == "tool_result"]
    assert (carried["callId"], carried["outputSummary"]) == ("toolu_wait", given["content"])
    assert carried["isError"] is given["isError"]
    assert _result(events)["status"] == "ok"


def test_a_wait_for_with_no_pr_is_an_error_result_and_the_run_goes_on(
    tmp_path: Path, workspace: Path, record: Path, sessions: list[Session]
) -> None:
    unnumbered = {name: value for name, value in PR_12.items() if name != "pr"}
    _, events, kept = _run(
        tmp_path,
        workspace,
        record,
        sessions,
        "one",
        tools=(WAIT_FOR,),
        defer=json.dumps(["wait-for", unnumbered]),
    )
    [answer] = [e for e in events if e["type"] == "tool_result"]
    assert answer["isError"] is True
    assert answer["outputSummary"] == "wait-for needs pr."
    assert _result(events)["status"] == "ok"
    assert not kept.exists()


def test_a_run_that_ends_without_pausing_leaves_no_session_and_no_conversation(
    tmp_path: Path, workspace: Path, record: Path, sessions: list[Session]
) -> None:
    # A malformed call isn't deferred: the server answers with the SDK's error, and the run ends.
    _, events, kept = _run(
        tmp_path, workspace, record, sessions, "one", defer='["wait", {"for": "soon"}]'
    )
    assert _result(events)["status"] == "ok"
    [answer] = [e for e in events if e["type"] == "tool_result"]
    assert answer["isError"] is True
    assert not kept.exists()
    assert _sessions_in_config(tmp_path) == []


@pytest.mark.parametrize("how", ["cancel", "input-lost"])
def test_a_cancelled_run_leaves_no_session(
    tmp_path: Path, workspace: Path, record: Path, sessions: list[Session], how: str
) -> None:
    session = Session(workspace, _env(tmp_path, record, defer='["wait", {"for": "1m"}]', hang="1"))
    sessions.append(session)
    pausing = {"tools": [WAIT], "conversation": str(tmp_path / "conversation.json")}
    session.start(capabilities=["step-tools", "resume"], pausing=pausing)
    wait_for_record(record, "argv")
    session.message()  # init: the stand-in has written its session
    assert len(_sessions_in_config(tmp_path)) == 1
    if how == "cancel":
        session.send("run/cancel", {"runId": session.run_id})
    else:
        session.close_stdin()
    session.wait()
    assert _sessions_in_config(tmp_path) == []
    assert not (tmp_path / "conversation.json").exists()


@pytest.mark.parametrize(
    ("written", "says"),
    [
        ({"runner": "ollama", "format": 1, "data": {}}, "'ollama' runner"),
        ({"runner": "claude-code", "format": 2, "data": {}}, "format 2"),
        ({"runner": "claude-code", "format": 1, "data": {"messages": []}}, "Claude Code session"),
    ],
)
def test_a_conversation_this_runner_didnt_write_is_refused_before_claude_starts(
    tmp_path: Path,
    workspace: Path,
    record: Path,
    sessions: list[Session],
    written: dict[str, Any],
    says: str,
) -> None:
    kept = tmp_path / "theirs.json"
    kept.write_text(json.dumps(written), encoding="utf-8")
    session = Session(workspace, _env(tmp_path, record, defer='["wait", {"for": "1m"}]'))
    sessions.append(session)
    pausing = {"tools": [WAIT], "conversation": str(tmp_path / "c.json")}
    answer = session.start(
        capabilities=["step-tools", "resume"], pausing=pausing, resume=_resume(kept, 5)
    )
    data = answer["error"]["data"]
    assert data["code"] == "runner.invalid-params"
    assert says in data["problem"]
    assert not record.exists()


# The committed pausing fixtures, replayed through the runner (claude-code-resume task 9.1): the
# stand-in writes their real Claude Code lines, and runs the runner's hook for the deferred call.

PAUSING_FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "claude-code-pausing"


def _fixture_lines(name: str) -> list[dict[str, Any]]:
    text = (PAUSING_FIXTURES / name / "recording.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def _replayed(
    tmp_path: Path,
    workspace: Path,
    record: Path,
    sessions: list[Session],
    name: str,
    resume: dict[str, Any] | None = None,
) -> tuple[list[tuple[str, dict[str, Any]]], Path]:
    """One fixture's part through the runner: every notification, without runId and seq (init
    names the fixtures' runner version), and its conversation file's path."""
    state = tmp_path / name
    state.mkdir()
    fixture = str(PAUSING_FIXTURES / name / "recording.jsonl")
    session = Session(workspace, _env(tmp_path, record, fixture=fixture))
    sessions.append(session)
    pausing = {"tools": [WAIT], "conversation": str(state / "conversation.json")}
    answer = session.start(capabilities=["step-tools", "resume"], pausing=pausing, resume=resume)
    assert "result" in answer, answer
    messages = session.until_result()
    session.close_stdin()
    messages += session.rest()
    assert session.wait() == 0
    session.validate_all()
    got = []
    for message in messages:
        if "method" not in message:
            continue
        params = {k: v for k, v in message["params"].items() if k not in ("runId", "seq")}
        if message["method"] == "run/event" and params["type"] == "init":
            params["runner"] = {"name": "claude-code", "version": "unreleased"}
        got.append((message["method"], params))
    return got, state / "conversation.json"


def _want(name: str) -> list[tuple[str, dict[str, Any]]]:
    return [
        ("run/transcript", {"record": line["transcript"]})
        if "transcript" in line
        else ("run/event", line["event"])
        for line in _fixture_lines(name)
    ]


def test_the_pausing_fixtures_replay_through_the_runner_as_one_paused_and_resumed_run(
    tmp_path: Path, workspace: Path, record: Path, sessions: list[Session]
) -> None:
    first, kept = _replayed(tmp_path, workspace, record, sessions, "pause-on-wait")
    assert first == _want("pause-on-wait")
    assert _sessions_in_config(tmp_path) == []  # kept in troupe's file, not Claude Code's
    data = conversation.read(kept, "claude-code")
    assert isinstance(data, dict)
    # The stand-in wrote the fixture's real lines as its session: kept byte for byte (task 7.1).
    natives = [
        line["transcript"] for line in _fixture_lines("pause-on-wait") if "transcript" in line
    ]
    assert data["session"] == natives
    assert data["pause"] == {"callId": "toolu_capture_wait", "tool": "wait", "input": {"for": "1s"}}
    expected = json.loads(
        (PAUSING_FIXTURES / "resume-after-wait" / "expected.json").read_text(encoding="utf-8")
    )
    assert data["costUsd"] == expected["pausing"]["carriedCostUsd"]
    resume = {
        "conversation": str(kept),
        "call": {"callId": "toolu_capture_wait", "tool": "wait"},
        "result": expected["pausing"]["result"],
        "seq": 1 + sum(1 for method, _ in first if method == "run/event"),
    }
    second, _ = _replayed(tmp_path, workspace, record, sessions, "resume-after-wait", resume)
    assert second == _want("resume-after-wait")
