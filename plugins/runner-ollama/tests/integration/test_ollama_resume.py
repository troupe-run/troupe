"""The Ollama runner pauses on a pausing tool's call and carries the run on from the conversation it
wrote, against the fake Ollama (spec: ollama-runner, "The Ollama runner accepts resume", "…writes
its whole conversation when it pauses" and "…carries a conversation on"; runner-resume design D6,
D9, D14)."""

import json
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from fake_ollama import Answer, FakeOllama, Settings, calls, final, serving, tool_call
from ollama_conversation_shared import WINDOW
from ollama_harness import TIMEOUT, Recorder, Session, runtime
from troupe_plugin_sdk import conversation as saved
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.tools import ONE_PAUSE_PER_TURN
from troupe_runner_ollama import NAME
from troupe_runner_ollama.client import Client
from troupe_runner_ollama.conversation import Conversation, encode
from troupe_runner_ollama.options import Options

FILE_TOOLS = ["Read", "Write", "Edit", "Glob", "Grep", "Delete", "Move"]
WAIT = p.PausingTool.from_data(
    {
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
)
OUTPUT = json.dumps(
    {
        "for": {"type": "duration", "value": 900},
        "due": {"type": "datetime", "value": "2026-12-09T09:15:00+11:00"},
        "resumed": {"type": "datetime", "value": "2026-12-09T09:15:02+11:00"},
        "early": {"type": "yes-no", "value": "no"},
    },
    separators=(",", ":"),
)
"""The wait's outputs, as troupe gives them to the runner on resume."""


def _start(
    tmp_path: Path, run_id: str, *, resume: p.Resume | None = None, part: int = 1
) -> p.RunStartParams:
    workspace = tmp_path / "workspace"
    scratch = tmp_path / "scratch"
    for made in (workspace, scratch, tmp_path / "state"):
        made.mkdir(exist_ok=True)
    return p.RunStartParams(
        run_id=run_id,
        direction="Run the tests, wait for the build, then report.",
        workspace=str(workspace),
        options={},
        limits=p.StartLimits(event_max_bytes=65536),
        effects=p.EffectsDeclaration(write=[], delete=[], move=[]),
        scratch=str(scratch),
        on_context_full="fail",
        character="You are tester.",
        pausing=p.Pausing(tools=[WAIT], conversation=str(tmp_path / "state" / f"part{part}.json")),
        resume=resume,
    )


def _run(
    start: p.RunStartParams, answers: Sequence[Answer], options: Options | None = None
) -> tuple[Recorder, FakeOllama]:
    sink = Recorder()
    with serving(answers) as fake:
        Conversation(
            start=start,
            options=options or Options(),
            model="fake",
            window=WINDOW,
            engine_version="0.40.14",
            client=Client(fake.url, idle_timeout=TIMEOUT),
            sink=sink,
        ).run()
    return sink, fake


def _paused(
    tmp_path: Path, answers: Sequence[Answer], options: Options | None = None
) -> tuple[str, Recorder, FakeOllama]:
    run_id = str(uuid.uuid4())
    sink, fake = _run(_start(tmp_path, run_id), answers, options)
    return run_id, sink, fake


def _resume(call_id: str, seq: int, tmp_path: Path) -> p.Resume:
    return p.Resume(
        conversation=str(tmp_path / "state" / "part1.json"),
        call=p.ResumedCall(call_id=call_id, tool="wait"),
        result=p.CallResult(content=OUTPUT, is_error=False),
        seq=seq,
    )


def _carried_on(
    tmp_path: Path,
    run_id: str,
    paused: Recorder,
    answers: Sequence[Answer],
    options: Options | None = None,
) -> tuple[Recorder, FakeOllama]:
    (result,) = paused.of(p.ResultEvent)
    assert result.pause is not None
    resume = _resume(result.pause.call_id, result.seq + 1, tmp_path)
    return _run(_start(tmp_path, run_id, resume=resume, part=2), answers, options)


WAITS = calls(tool_call("wait", {"for": "15m"}))


# Requirement: The Ollama runner accepts resume


def test_every_request_offers_the_file_tools_and_wait(tmp_path: Path) -> None:
    run_id, sink, fake = _paused(tmp_path, [calls(tool_call("Glob", {"pattern": "*"})), WAITS])
    init = sink.events[0]
    assert isinstance(init, p.InitEvent)
    assert init.tools == [*FILE_TOOLS, "wait"]
    for chat in fake.chats():
        assert [tool["function"]["name"] for tool in chat["tools"]] == [*FILE_TOOLS, "wait"]
    [offered] = [t["function"] for t in fake.chats()[0]["tools"] if t["function"]["name"] == "wait"]
    assert offered["parameters"]["required"] == ["for"]
    later, again = _carried_on(tmp_path, run_id, sink, [final("done")])
    assert [t["function"]["name"] for t in again.chats()[0]["tools"]] == [*FILE_TOOLS, "wait"]
    init = later.events[0]
    assert isinstance(init, p.InitEvent)
    assert init.tools == [*FILE_TOOLS, "wait"]


# Requirement: The Ollama runner writes its whole conversation when it pauses


def test_pausing_on_wait_writes_the_conversation_and_sends_a_paused_result(
    tmp_path: Path,
) -> None:
    _, sink, fake = _paused(tmp_path, [WAITS, final("never asked")])
    assert len(fake.chats()) == 1  # no further request
    events = sink.events
    assert [type(event) for event in events] == [p.InitEvent, p.ToolCallEvent, p.ResultEvent]
    (result,) = sink.of(p.ResultEvent)
    assert result.status == "paused"
    assert result.message == "paused on wait"
    assert result.pause == p.PauseCall(call_id="call-1-0", tool="wait", input={"for": "15m"})
    assert result.turns == 1
    assert result.outputs is None
    written = saved.read(tmp_path / "state" / "part1.json", NAME)
    assert isinstance(written, dict)
    assert written["requests"] == 1
    # Every message as it would send it next: the character, the direction and the answer, with
    # no result for the paused call yet.
    assert [m["role"] for m in written["messages"]] == ["system", "user", "assistant"]
    assert written["messages"][-1]["tool_calls"][0]["function"]["name"] == "wait"


def test_the_answer_s_other_calls_run_before_the_pause_and_a_second_wait_is_refused(
    tmp_path: Path,
) -> None:
    (tmp_path / "workspace").mkdir()
    (tmp_path / "workspace" / "notes.txt").write_text("ready\n", encoding="utf-8")
    answer = calls(
        tool_call("wait", {"for": "15m"}, 0),
        tool_call("Read", {"file_path": "notes.txt"}, 1),
        tool_call("wait", {"for": "1h"}, 2),
    )
    _, sink, _ = _paused(tmp_path, [answer])
    results = sink.of(p.ToolResultEvent)
    assert [r.call_id for r in results] == ["call-1-1", "call-1-2"]
    assert results[0].is_error is False
    assert results[1].is_error is True
    assert results[1].output_summary == ONE_PAUSE_PER_TURN
    (paused,) = sink.of(p.ResultEvent)
    assert paused.pause is not None
    assert paused.pause.call_id == "call-1-0"
    written = saved.read(tmp_path / "state" / "part1.json", NAME)
    assert isinstance(written, dict)
    assert [m["role"] for m in written["messages"]] == [
        "system",
        "user",
        "assistant",
        "tool",
        "tool",
    ]


# Requirement: The Ollama runner carries a conversation on


def test_carrying_on_after_wait_sends_every_earlier_message_unchanged_then_the_wait_s_result(
    tmp_path: Path,
) -> None:
    (tmp_path / "workspace").mkdir()
    (tmp_path / "workspace" / "notes.txt").write_text("ready é\n", encoding="utf-8")
    answer = calls(
        tool_call("Read", {"file_path": "notes.txt"}, 0), tool_call("wait", {"for": "15m"}, 1)
    )
    run_id, paused, before = _paused(tmp_path, [answer])
    later, after = _carried_on(tmp_path, run_id, paused, [final("all green")])
    # What it would have sent next without pausing: the last request's messages, the answer, the
    # Read's result, then the wait's, each encoded as the runner encodes it, and the same fields.
    last = before.chat_bodies()[-1]
    sent = [encode(m) for m in json.loads(last)["messages"]]
    head = b'{"messages":[' + b",".join(sent) + b"],"
    assert last.startswith(head)
    written = saved.read(tmp_path / "state" / "part1.json", NAME)
    assert isinstance(written, dict)
    added = [encode(m) for m in written["messages"][len(sent) :]]
    wait = encode({"role": "tool", "tool_name": "wait", "content": OUTPUT})
    expected = b'{"messages":[' + b",".join([*sent, *added, wait]) + b"]," + last[len(head) :]
    assert after.chat_bodies()[0] == expected
    events = later.events
    assert [type(e) for e in events] == [
        p.InitEvent,
        p.ToolResultEvent,
        p.TurnEvent,
        p.ResultEvent,
    ]
    (result,) = paused.of(p.ResultEvent)
    assert [e.seq for e in events] == list(range(result.seq + 1, result.seq + 5))
    tool_result = events[1]
    assert isinstance(tool_result, p.ToolResultEvent)
    assert (tool_result.call_id, tool_result.is_error) == ("call-1-1", False)
    (ended,) = later.of(p.ResultEvent)
    assert (ended.status, ended.message, ended.turns) == ("ok", "all green", 1)


def test_the_turn_limit_counts_requests_across_the_pause(tmp_path: Path) -> None:
    options = Options(max_turns=3)
    glob = calls(tool_call("Glob", {"pattern": "*"}))
    run_id, paused, _ = _paused(tmp_path, [glob, WAITS], options)
    later, fake = _carried_on(tmp_path, run_id, paused, [glob, glob], options)
    assert len(fake.chats()) == 1  # one more request, the third
    (ended,) = later.of(p.ResultEvent)
    assert ended.status == "error"
    assert ended.reason == "turn-limit"
    assert "stopped after 3 turns (maxTurns)" in ended.message


@pytest.mark.parametrize(
    "written",
    [
        {"next": 3},
        {"messages": [], "requests": -1, "turn": 0, "results": []},
        {"messages": [{"role": "user"}], "requests": 1, "turn": 0, "results": [{"index": 4}]},
    ],
    ids=["the scripted runner's shape", "a negative count", "a result that isn't one"],
)
def test_a_conversation_it_didn_t_write_is_refused_before_anything_is_sent(
    tmp_path: Path, written: dict[str, Any]
) -> None:
    run_id = str(uuid.uuid4())
    _start(tmp_path, run_id)
    saved.write(tmp_path / "state" / "part1.json", NAME, written)
    with pytest.raises(saved.ConversationError, match="isn't one it wrote"):
        _run(_start(tmp_path, run_id, resume=_resume("call-1-0", 3, tmp_path), part=2), [])


def test_another_runner_s_conversation_is_refused(tmp_path: Path) -> None:
    run_id = str(uuid.uuid4())
    _start(tmp_path, run_id)
    saved.write(tmp_path / "state" / "part1.json", "scripted", {"next": 3})
    with pytest.raises(saved.ConversationError):
        _run(_start(tmp_path, run_id, resume=_resume("call-1-0", 3, tmp_path), part=2), [])


# The runner process: its handshake, and run/start with pausing and resume, over its pipes


def _session(sessions: list[Session], tmp_path: Path) -> Session:
    workspace = tmp_path / "workspace"
    workspace.mkdir(exist_ok=True)
    (tmp_path / "state").mkdir(exist_ok=True)
    session = Session(workspace, capabilities=["transcript-kinds", "resume"])
    sessions.append(session)
    return session


@pytest.fixture
def sessions() -> Any:  # noqa: ANN401 - a fixture's generator
    made: list[Session] = []
    try:
        yield made
    finally:
        for session in made:
            session.kill()


def _pausing(tmp_path: Path, part: int) -> dict[str, Any]:
    return {"tools": [WAIT.to_data()], "conversation": str(tmp_path / "state" / f"part{part}.json")}


def _wire_events(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [m["params"] for m in messages if m.get("method") == "run/event"]


def test_its_handshake_names_transcript_kinds_and_resume(
    sessions: list[Session], tmp_path: Path
) -> None:
    session = _session(sessions, tmp_path)
    assert session.initialize()["result"]["capabilities"] == ["transcript-kinds", "resume"]
    session.validate_all()


def test_a_run_pauses_and_carries_on_over_the_runner_s_pipes(
    sessions: list[Session], tmp_path: Path
) -> None:
    models = Settings(models={"fake": {"capabilities": ["completion", "tools"]}})
    first = _session(sessions, tmp_path)
    with serving([WAITS], settings=models) as fake:
        started = first.start(runtime=runtime(fake.url, "fake"), pausing=_pausing(tmp_path, 1))
        assert "result" in started, started
        paused = _wire_events(first.until_result())[-1]
    assert paused["status"] == "paused"
    assert paused["pause"] == {"callId": "call-1-0", "tool": "wait", "input": {"for": "15m"}}
    first.validate_all()
    second = _session(sessions, tmp_path)
    second.run_id = first.run_id
    resume = _resume("call-1-0", paused["seq"] + 1, tmp_path).to_data()
    with serving([final("done")], settings=models) as fake:
        started = second.start(
            runtime=runtime(fake.url, "fake"), pausing=_pausing(tmp_path, 2), resume=resume
        )
        assert "result" in started, started
        events = _wire_events(second.until_result())
    assert [e["type"] for e in events] == ["init", "tool_result", "turn", "result"]
    assert events[0]["seq"] == paused["seq"] + 1
    assert events[-1]["status"] == "ok"
    second.validate_all()


def test_a_conversation_it_can_t_read_refuses_run_start_and_sends_no_event(
    sessions: list[Session], tmp_path: Path
) -> None:
    session = _session(sessions, tmp_path)
    (tmp_path / "state" / "part1.json").write_text("not a conversation", encoding="utf-8")
    models = Settings(models={"fake": {"capabilities": ["completion", "tools"]}})
    resume = _resume("call-1-0", 3, tmp_path).to_data()
    with serving([final("never")], settings=models) as fake:
        answer = session.start(
            runtime=runtime(fake.url, "fake"), pausing=_pausing(tmp_path, 2), resume=resume
        )
        assert fake.chats() == []
    assert answer["error"]["data"]["code"] == "runner.invalid-params"
    assert "part1.json" in answer["error"]["data"]["problem"]
    session.close_stdin()
    assert session.wait() == 0
    assert not any(m.get("method") == "run/event" for m in session.received)
    session.validate_all()
