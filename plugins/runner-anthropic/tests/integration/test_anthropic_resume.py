"""The Anthropic runner pauses on a pausing tool's call and carries the run on from the conversation
it wrote, against the fake Messages API (spec: anthropic-runner, "The Anthropic runner accepts
resume", "…writes its whole conversation when it pauses" and "…carries a conversation on";
runner-resume design D6, D9, D14)."""

import json
import uuid
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from anthropic_harness import TEST_LIMITS, Session
from fake_messages import FakeEndpoint, Reply, text_reply, tool_reply
from troupe_plugin_sdk import conversation as saved
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.events import EventNumbering, ResumedNumbering
from troupe_plugin_sdk.tools import ONE_PAUSE_PER_TURN, Tools
from troupe_runner_anthropic import NAME
from troupe_runner_anthropic.loop import Loop
from troupe_runner_anthropic.options import parse_options
from troupe_runner_anthropic.resumes import Carried
from troupe_runner_anthropic.runtime import Runtime
from troupe_runner_anthropic.service import Service

MODEL = "fake-model"
CANARY = "sk-ant-canary-0123456789"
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
WAITS = tool_reply([("c7", "wait", {"for": "15m"})])
GLOB = tool_reply([("g1", "Glob", {"pattern": "*"})])


def _start(
    tmp_path: Path, run_id: str, *, resume: p.Resume | None = None, part: int = 1
) -> p.RunStartParams:
    for made in ("workspace", "scratch", "state"):
        (tmp_path / made).mkdir(exist_ok=True)
    (tmp_path / "workspace" / "notes.md").write_text("the build is slow\n", encoding="utf-8")
    return p.RunStartParams(
        run_id=run_id,
        direction="Run the tests, wait for the build, then report.",
        workspace=str(tmp_path / "workspace"),
        options={},
        limits=p.StartLimits(event_max_bytes=65536),
        effects=p.EffectsDeclaration(write=[], delete=[], move=[]),
        scratch=str(tmp_path / "scratch"),
        on_context_full="fail",
        pausing=p.Pausing(tools=[WAIT], conversation=str(tmp_path / "state" / f"part{part}.json")),
        resume=resume,
    )


def _fail_on_context(event: object) -> None:
    raise AssertionError(f"an unexpected context event: {event}")


def _run(
    start: p.RunStartParams, script: Sequence[Reply], options: dict[str, Any] | None = None
) -> tuple[p.ResultEvent | None, list[p.RunEvent], FakeEndpoint]:
    events: list[p.RunEvent] = []
    resume = start.resume
    numbering = (
        EventNumbering(start.run_id, 65536, next_seq=1, send_context=_fail_on_context)
        if resume is None
        else ResumedNumbering(start.run_id, 65536, resume, send_context=_fail_on_context)
    )
    if resume is not None:
        numbering.take()  # init's seq, which the runner takes before the loop runs
    with FakeEndpoint(list(script)) as fake:
        runtime = Runtime.checked(fake.endpoint, MODEL, CANARY, None)
        service = Service(runtime)
        try:
            loop = Loop(
                runtime=runtime,
                options=parse_options(TEST_LIMITS if options is None else options),
                tools=Tools.for_run_start(start),
                numbering=numbering,
                open=service.stream,
                send=events.append,
                record=lambda kind, data: None,
                wait=lambda _: False,
                exchange_limits={"base_delay": 0.0},
                pause_to=None if start.pausing is None else start.pausing.conversation,
                carried=None if resume is None else Carried.read(resume.conversation),
            )
            result = loop.run(start.direction, start.character)
        finally:
            service.close()
    return result, events, fake


def _resume(call_id: str, seq: int, tmp_path: Path) -> p.Resume:
    return p.Resume(
        conversation=str(tmp_path / "state" / "part1.json"),
        call=p.ResumedCall(call_id=call_id, tool="wait"),
        result=p.CallResult(content=OUTPUT, is_error=False),
        seq=seq,
    )


def _bodies(fake: FakeEndpoint) -> list[dict[str, Any]]:
    return [request.json() for request in fake.requests]


def _written(tmp_path: Path) -> dict[str, Any]:
    data = saved.read(tmp_path / "state" / "part1.json", NAME)
    assert isinstance(data, dict)
    return data


def _wait_result() -> dict[str, Any]:
    return {"type": "tool_result", "tool_use_id": "c7", "content": OUTPUT}


# Requirement: The Anthropic runner accepts resume


def test_every_request_offers_the_file_tools_and_wait(tmp_path: Path) -> None:
    run_id = str(uuid.uuid4())
    paused, _, fake = _run(_start(tmp_path, run_id), [GLOB, WAITS])
    for body in _bodies(fake):
        assert [tool["name"] for tool in body["tools"]] == [*FILE_TOOLS, "wait"]
    assert paused is not None
    resume = _resume("c7", paused.seq + 1, tmp_path)
    _, _, again = _run(_start(tmp_path, run_id, resume=resume, part=2), [text_reply("done")])
    assert [tool["name"] for tool in _bodies(again)[0]["tools"]] == [*FILE_TOOLS, "wait"]


# Requirement: The Anthropic runner writes its whole conversation when it pauses


def test_pausing_on_wait_writes_the_conversation_and_sends_a_paused_result(
    tmp_path: Path,
) -> None:
    result, events, fake = _run(_start(tmp_path, str(uuid.uuid4())), [WAITS, text_reply("no")])
    assert len(fake.requests) == 1  # no further request
    assert [type(e) for e in events] == [p.ToolCallEvent]
    assert result is not None
    assert (result.status, result.message, result.turns) == ("paused", "paused on wait", 1)
    assert result.pause == p.PauseCall(call_id="c7", tool="wait", input={"for": "15m"})
    assert result.usage is not None
    assert result.outputs is None
    written = _written(tmp_path)
    assert (written["requests"], written["turn"], written["pendingIndex"]) == (1, 1, 0)
    assert (result.usage.input_tokens, result.usage.output_tokens) == (10, 5)
    assert written["tokens"] == 15
    # Every message as it would send it next, with no tool_result for the paused call yet.
    messages = written["messages"]
    assert messages[0] == {
        "role": "user",
        "content": "Run the tests, wait for the build, then report.",
    }
    assert [m["role"] for m in messages] == ["user", "assistant", "user"]
    assert messages[-1]["content"] == []


def test_the_reply_s_other_calls_run_before_the_pause_and_a_second_wait_is_refused(
    tmp_path: Path,
) -> None:
    reply = tool_reply(
        [("c7", "wait", {"for": "15m"}), ("g1", "Glob", {"pattern": "*"}), ("c8", "wait", {})]
    )
    result, events, _ = _run(_start(tmp_path, str(uuid.uuid4())), [reply])
    results = [e for e in events if isinstance(e, p.ToolResultEvent)]
    assert [(r.call_id, r.is_error) for r in results] == [("g1", False), ("c8", True)]
    assert results[1].output_summary == ONE_PAUSE_PER_TURN
    assert result is not None
    assert result.pause is not None
    assert result.pause.call_id == "c7"
    written = _written(tmp_path)
    assert [b["tool_use_id"] for b in written["messages"][-1]["content"]] == ["g1", "c8"]
    assert written["pendingIndex"] == 0


# Requirement: The Anthropic runner carries a conversation on


def test_carrying_on_after_wait_sends_every_earlier_message_unchanged_then_the_wait_s_result(
    tmp_path: Path,
) -> None:
    run_id = str(uuid.uuid4())
    paused, _, before = _run(_start(tmp_path, run_id), [GLOB, WAITS])
    assert paused is not None
    resume = _resume("c7", paused.seq + 1, tmp_path)
    result, events, after = _run(
        _start(tmp_path, run_id, resume=resume, part=2), [text_reply("all green")]
    )
    last, first = _bodies(before)[-1], _bodies(after)[0]
    carried = _written(tmp_path)["messages"]
    assert carried[: len(last["messages"])] == last["messages"]
    assert first["messages"] == [
        *carried[:-1],
        {"role": "user", "content": [_wait_result()]},
    ]
    assert {k: v for k, v in first.items() if k != "messages"} == {
        k: v for k, v in last.items() if k != "messages"
    }
    assert [type(e) for e in events] == [p.ToolResultEvent, p.TurnEvent]
    assert [e.seq for e in events] == [paused.seq + 2, paused.seq + 3]
    assert result is not None
    assert (result.status, result.message, result.turns) == ("ok", "all green", 1)


def test_a_read_beside_the_wait_keeps_its_place_and_the_wait_s_result_goes_back_in_its_own(
    tmp_path: Path,
) -> None:
    # The Messages API needs every tool_use of a turn answered in the next user message: the
    # Read before the wait and the Glob after it are answered there, and the wait's result goes
    # between them on resume, where it would have been without the pause.
    run_id = str(uuid.uuid4())
    reply = tool_reply(
        [
            ("r1", "Read", {"file_path": "notes.md"}),
            ("c7", "wait", {"for": "15m"}),
            ("g1", "Glob", {"pattern": "*"}),
        ]
    )
    paused, _, _ = _run(_start(tmp_path, run_id), [reply])
    assert paused is not None
    written = _written(tmp_path)
    assert [b["tool_use_id"] for b in written["messages"][-1]["content"]] == ["r1", "g1"]
    assert written["pendingIndex"] == 1
    resume = _resume("c7", paused.seq + 1, tmp_path)
    _, _, after = _run(_start(tmp_path, run_id, resume=resume, part=2), [text_reply("done")])
    answered = _bodies(after)[0]["messages"][-1]
    assert answered["role"] == "user"
    assert [b["tool_use_id"] for b in answered["content"]] == ["r1", "c7", "g1"]
    assert answered["content"][1] == _wait_result()
    assert "the build is slow" in answered["content"][0]["content"]


def test_the_compaction_bookkeeping_moves_the_blocks_after_the_wait_s_along_by_one(
    tmp_path: Path,
) -> None:
    # So compaction after a resume stubs the block it meant: the Glob's, now after the wait's.
    run_id = str(uuid.uuid4())
    reply = tool_reply([("c7", "wait", {"for": "15m"}), ("g1", "Glob", {"pattern": "*"})])
    paused, _, _ = _run(_start(tmp_path, run_id), [reply])
    assert paused is not None
    carried = Carried.read(_resume("c7", 0, tmp_path).conversation)
    messages, results = carried.answered(_wait_result())
    last = len(messages) - 1
    assert [(r.message, r.block, r.tool) for r in results] == [(last, 1, "Glob")]
    assert messages[last]["content"][1]["tool_use_id"] == "g1"


def test_the_turn_limit_counts_requests_across_the_pause(tmp_path: Path) -> None:
    run_id = str(uuid.uuid4())
    options = {"maxTurns": 3, "maxTotalTokens": 20_000}
    paused, _, _ = _run(_start(tmp_path, run_id), [GLOB, WAITS], options)
    assert paused is not None
    resume = _resume("c7", paused.seq + 1, tmp_path)
    result, _, fake = _run(_start(tmp_path, run_id, resume=resume, part=2), [GLOB, GLOB], options)
    assert len(fake.requests) == 1  # one more request, the third
    assert result is not None
    assert (result.status, result.reason) == ("error", "turn-limit")
    assert "The turn limit of 3 was reached" in result.message


def test_a_wait_whose_reply_filled_the_context_window_ends_the_run_rather_than_pausing(
    tmp_path: Path,
) -> None:
    """The reply that calls wait reaches the window (8,000 prompt and 300 output against 8,192):
    the run ends with context-length as any turn would, rather than pausing and sending a request
    over the window once it's carried on (review of ed3b206e)."""
    full = tool_reply([("c7", "wait", {"for": "15m"})], prompt=8000, completion=300)
    options = {**TEST_LIMITS, "contextWindow": 8192}
    result, _, fake = _run(_start(tmp_path, str(uuid.uuid4())), [full], options)
    assert len(fake.requests) == 1
    assert result is not None
    assert (result.status, result.reason) == ("error", "context-length")
    assert result.pause is None
    assert not (tmp_path / "state" / "part1.json").exists()


def test_the_token_budget_counts_tokens_across_the_pause(tmp_path: Path) -> None:
    # Each reply uses 15 tokens: two before the pause, then one more reaches a budget of 45.
    run_id = str(uuid.uuid4())
    options = {"maxTurns": 10, "maxTotalTokens": 45}
    paused, _, _ = _run(_start(tmp_path, run_id), [GLOB, WAITS], options)
    assert paused is not None
    resume = _resume("c7", paused.seq + 1, tmp_path)
    result, _, fake = _run(_start(tmp_path, run_id, resume=resume, part=2), [GLOB, GLOB], options)
    assert len(fake.requests) == 1
    assert result is not None
    assert (result.status, result.reason) == ("error", "budget")
    assert "used 45 tokens over 3 requests" in result.message


_WHOLE: dict[str, Any] = {
    "messages": [{"role": "user", "content": "Do it."}, {"role": "user", "content": []}],
    "requests": 1,
    "tokens": 15,
    "turn": 1,
    "results": [],
    "pendingIndex": 0,
}


@pytest.mark.parametrize(
    "written",
    [
        {"next": 3},
        {**_WHOLE, "tokens": -1},
        {**_WHOLE, "pendingIndex": 1},
        {**_WHOLE, "messages": [{"role": "user", "content": "Do it."}]},
        {**_WHOLE, "results": [{"message": 1, "block": 0}]},
        {
            **_WHOLE,
            "results": [
                {"message": 1, "block": 0, "tool": "Glob", "size": 1, "turn": 1, "stubbed": False}
            ],
        },
    ],
    ids=[
        "the scripted runner's shape",
        "a negative count",
        "a pending place past the end",
        "a last message without tool results",
        "a result that isn't one",
        "a result past its message's blocks",
    ],
)
def test_a_conversation_it_didn_t_write_is_refused(tmp_path: Path, written: dict[str, Any]) -> None:
    (tmp_path / "state").mkdir()
    saved.write(tmp_path / "state" / "part1.json", NAME, written)
    with pytest.raises(saved.ConversationError, match="isn't one it wrote"):
        Carried.read(str(tmp_path / "state" / "part1.json"))


def test_a_whole_conversation_is_read(tmp_path: Path) -> None:
    (tmp_path / "state").mkdir()
    saved.write(tmp_path / "state" / "part1.json", NAME, _WHOLE)
    assert Carried.read(str(tmp_path / "state" / "part1.json")).pending_index == 0


# The runner process: its handshake, and run/start with pausing and resume, over its pipes


@pytest.fixture
def sessions() -> Iterator[list[Session]]:
    made: list[Session] = []
    try:
        yield made
    finally:
        for session in made:
            session.kill()


def _session(sessions: list[Session], tmp_path: Path) -> Session:
    for made in ("workspace", "state"):
        (tmp_path / made).mkdir(exist_ok=True)
    session = Session(tmp_path / "workspace", CANARY, capabilities=["transcript-kinds", "resume"])
    sessions.append(session)
    return session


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
    first = _session(sessions, tmp_path)
    with FakeEndpoint([WAITS]) as fake:
        started = first.start(fake.endpoint, pausing=_pausing(tmp_path, 1))
        assert "result" in started, started
        events = _wire_events(first.until_result())
    assert [e["type"] for e in events] == ["init", "tool_call", "result"]
    paused = events[-1]
    assert paused["status"] == "paused"
    assert paused["pause"] == {"callId": "c7", "tool": "wait", "input": {"for": "15m"}}
    first.validate_all()
    second = _session(sessions, tmp_path)
    second.run_id = first.run_id
    resume = _resume("c7", paused["seq"] + 1, tmp_path).to_data()
    with FakeEndpoint([text_reply("done")]) as fake:
        started = second.start(fake.endpoint, pausing=_pausing(tmp_path, 2), resume=resume)
        assert "result" in started, started
        events = _wire_events(second.until_result())
    assert [e["type"] for e in events] == ["init", "tool_result", "turn", "result"]
    assert [e["seq"] for e in events] == list(range(paused["seq"] + 1, paused["seq"] + 5))
    assert events[-1]["status"] == "ok"
    second.validate_all()


def test_a_conversation_it_can_t_read_refuses_run_start_and_sends_no_event(
    sessions: list[Session], tmp_path: Path
) -> None:
    session = _session(sessions, tmp_path)
    (tmp_path / "state" / "part1.json").write_text("not a conversation", encoding="utf-8")
    resume = _resume("c7", 3, tmp_path).to_data()
    with FakeEndpoint([text_reply("never")]) as fake:
        answer = session.start(fake.endpoint, pausing=_pausing(tmp_path, 2), resume=resume)
        assert fake.requests == []
    assert answer["error"]["data"]["code"] == "runner.invalid-params"
    assert "part1.json" in answer["error"]["data"]["problem"]
    assert not any(m.get("method") == "run/event" for m in session.received)
    session.validate_all()
