"""The OpenAI runner pauses on a pausing tool's call and carries the run on from the conversation it
wrote, against the fake endpoint (spec: openai-runner, "The OpenAI runner accepts resume", "…writes
its whole conversation when it pauses" and "…carries a conversation on"; runner-resume design D6,
D9, D14)."""

import json
import uuid
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from fake_endpoint import FakeEndpoint, Reply, text_reply, tool_reply
from openai_harness import TEST_LIMITS, Session
from troupe_plugin_sdk import conversation as saved
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.events import EventNumbering, ResumedNumbering
from troupe_plugin_sdk.tools import ONE_PAUSE_PER_TURN, Tools
from troupe_runner_openai import NAME
from troupe_runner_openai.exchange import Open
from troupe_runner_openai.loop import Loop
from troupe_runner_openai.options import parse_options
from troupe_runner_openai.resumes import Carried
from troupe_runner_openai.runtime import Runtime
from troupe_runner_openai.service import Service, parse_endpoint

MODEL = "fake-model"
CANARY = "sk-canary-0123456789"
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


def _open(endpoint: str) -> Open:
    return Service(parse_endpoint(endpoint), CANARY).stream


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
        loop = Loop(
            runtime=Runtime.checked(fake.endpoint, MODEL, CANARY, None),
            options=parse_options(TEST_LIMITS if options is None else options),
            tools=Tools.for_run_start(start),
            numbering=numbering,
            send=events.append,
            record=lambda kind, data: None,
            wait=lambda _: False,
            open_=_open(fake.endpoint),
            exchange_limits={"base_delay": 0.0},
            pause_to=None if start.pausing is None else start.pausing.conversation,
            carried=None if resume is None else Carried.read(resume.conversation),
        )
        result = loop.run(start.direction, start.character)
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


# Requirement: The OpenAI runner accepts resume


def test_every_request_offers_the_file_tools_and_wait(tmp_path: Path) -> None:
    run_id = str(uuid.uuid4())
    paused, _, fake = _run(_start(tmp_path, run_id), [GLOB, WAITS])
    for body in _bodies(fake):
        assert [tool["name"] for tool in body["tools"]] == [*FILE_TOOLS, "wait"]
    assert paused is not None
    resume = _resume("c7", paused.seq + 1, tmp_path)
    _, _, again = _run(_start(tmp_path, run_id, resume=resume, part=2), [text_reply("done")])
    assert [tool["name"] for tool in _bodies(again)[0]["tools"]] == [*FILE_TOOLS, "wait"]


# Requirement: The OpenAI runner writes its whole conversation when it pauses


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
    assert (written["requests"], written["turn"]) == (1, 1)
    assert (result.usage.input_tokens, result.usage.output_tokens) == (10, 5)
    assert written["tokens"] == 15
    # Every item as it would send it next: the direction and the reply's call, with no output for
    # the paused call yet.
    assert written["conversation"][0] == {
        "role": "user",
        "content": "Run the tests, wait for the build, then report.",
    }
    assert [item.get("type") for item in written["conversation"][1:]] == ["function_call"]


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
    items = _written(tmp_path)["conversation"]
    outputs = [i for i in items if i.get("type") == "function_call_output"]
    assert [o["call_id"] for o in outputs] == ["g1", "c8"]


# Requirement: The OpenAI runner carries a conversation on


def test_carrying_on_after_wait_sends_every_earlier_item_unchanged_then_the_wait_s_output(
    tmp_path: Path,
) -> None:
    run_id = str(uuid.uuid4())
    reply = tool_reply([("g1", "Glob", {"pattern": "*"}), ("c7", "wait", {"for": "15m"})])
    paused, _, before = _run(_start(tmp_path, run_id), [reply])
    assert paused is not None
    resume = _resume("c7", paused.seq + 1, tmp_path)
    result, events, after = _run(
        _start(tmp_path, run_id, resume=resume, part=2), [text_reply("all green")]
    )
    last, first = _bodies(before)[-1], _bodies(after)[0]
    carried = _written(tmp_path)["conversation"]
    assert carried[: len(last["input"])] == last["input"]
    wait = {"type": "function_call_output", "call_id": "c7", "output": OUTPUT}
    assert first["input"] == [*carried, wait]
    assert {k: v for k, v in first.items() if k != "input"} == {
        k: v for k, v in last.items() if k != "input"
    }
    assert [type(e) for e in events] == [p.ToolResultEvent, p.TurnEvent]
    assert [e.seq for e in events] == [paused.seq + 2, paused.seq + 3]
    assert result is not None
    assert (result.status, result.message, result.turns) == ("ok", "all green", 1)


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


@pytest.mark.parametrize(
    "written",
    [
        {"next": 3},
        {"conversation": [], "requests": 1, "tokens": -1, "turn": 0, "outputs": []},
        {"conversation": [{}], "requests": 1, "tokens": 0, "turn": 0, "outputs": [{"index": 0}]},
    ],
    ids=["the scripted runner's shape", "a negative count", "an output that isn't one"],
)
def test_a_conversation_it_didn_t_write_is_refused(tmp_path: Path, written: dict[str, Any]) -> None:
    (tmp_path / "state").mkdir()
    saved.write(tmp_path / "state" / "part1.json", NAME, written)
    with pytest.raises(saved.ConversationError, match="isn't one it wrote"):
        Carried.read(str(tmp_path / "state" / "part1.json"))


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
