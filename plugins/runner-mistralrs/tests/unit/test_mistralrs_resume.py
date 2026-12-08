"""The mistral.rs runner pauses on a pausing tool's call and carries the run on from the
conversation it wrote, against the engine stand-in (spec: mistralrs-runner, "The mistral.rs runner
accepts resume", "…writes its whole conversation when it pauses" and "…carries a conversation on";
runner-resume design D6, D9, D14)."""

import json
import uuid
from pathlib import Path
from typing import Any

import pytest

from mistralrs_conversation_shared import Sink
from mistralrs_harness import CHECK_MODEL, drive, run_start, start_message
from stand_in import StandIn, response
from troupe_plugin_sdk import conversation as saved
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.tools import ONE_PAUSE_PER_TURN
from troupe_runner_mistralrs import NAME
from troupe_runner_mistralrs.conversation import Conversation
from troupe_runner_mistralrs.options import parse_options
from troupe_runner_mistralrs.port import ChatRequest, LoadSpec
from troupe_runner_mistralrs.resumes import Carried

FILE_TOOLS = ["Read", "Write", "Edit", "Glob", "Grep", "Delete", "Move"]
WAIT: dict[str, Any] = {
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
WAITS = response(calls=[("c7", "wait", {"for": "15m"})], finish="tool_calls")
GLOB = response(calls=[("g1", "Glob", {"pattern": "*"})], finish="tool_calls")
DIRECTION = "Run the tests, wait for the build, then report."


def _params(
    tmp_path: Path, run_id: str, part: int, resume: dict[str, Any] | None
) -> dict[str, Any]:
    for made in ("w", "s", "state"):
        (tmp_path / made).mkdir(exist_ok=True)
    params = run_start(tmp_path / "w", tmp_path / "s", str(CHECK_MODEL), direction=DIRECTION)
    params["runId"] = run_id
    conversation = str(tmp_path / "state" / f"part{part}.json")
    params["pausing"] = {"tools": [WAIT], "conversation": conversation}
    if resume is not None:
        params["resume"] = resume
    return params


def _resume(seq: int, tmp_path: Path, call_id: str = "c7") -> dict[str, Any]:
    return {
        "conversation": str(tmp_path / "state" / "part1.json"),
        "call": {"callId": call_id, "tool": "wait"},
        "result": {"content": OUTPUT, "isError": False},
        "seq": seq,
    }


def _converse(
    tmp_path: Path,
    run_id: str,
    script: list[dict[str, Any]],
    *,
    part: int = 1,
    resume: dict[str, Any] | None = None,
    options: dict[str, Any] | None = None,
) -> tuple[Sink, list[ChatRequest]]:
    stand_in = StandIn({"responses": script})
    sink = Sink()
    Conversation(
        start=p.RunStartParams.from_data(_params(tmp_path, run_id, part, resume)),
        options=parse_options(options or {}),
        model="/m.gguf",
        spec=LoadSpec(Path("/m.gguf")),
        engine_version="0.9.5",
        loader=stand_in.load,
        sink=sink,
    ).run()
    (engine,) = stand_in.engines
    return sink, engine.requests


def _written(tmp_path: Path) -> dict[str, Any]:
    data = saved.read(tmp_path / "state" / "part1.json", NAME)
    assert isinstance(data, dict)
    return data


def _names(request: ChatRequest) -> list[str]:
    return [tool["function"]["name"] for tool in request.tools]


# Requirement: The mistral.rs runner accepts resume


def test_every_request_offers_the_file_tools_and_wait(tmp_path: Path) -> None:
    run_id = str(uuid.uuid4())
    sink, before = _converse(tmp_path, run_id, [GLOB, WAITS])
    assert [_names(request) for request in before] == [[*FILE_TOOLS, "wait"]] * 2
    assert sink.of("init")[0]["tools"] == [*FILE_TOOLS, "wait"]
    resume = _resume(sink.result["seq"] + 1, tmp_path)
    _, after = _converse(tmp_path, run_id, [response("done")], part=2, resume=resume)
    assert _names(after[0]) == [*FILE_TOOLS, "wait"]


def test_its_handshake_names_transcript_kinds_and_resume() -> None:
    hello = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersions": [0], "capabilities": ["transcript-kinds", "resume"]},
    }
    (answer, *_) = drive([hello])
    assert answer["result"]["capabilities"] == ["transcript-kinds", "resume"]


# Requirement: The mistral.rs runner writes its whole conversation when it pauses


def test_pausing_on_wait_writes_the_conversation_and_sends_a_paused_result(
    tmp_path: Path,
) -> None:
    sink, requests = _converse(tmp_path, str(uuid.uuid4()), [WAITS, response("no")])
    assert len(requests) == 1  # no further request
    assert [e["type"] for e in sink.events] == ["init", "log", "tool_call", "result"]
    result = sink.result
    assert (result["status"], result["message"], result["turns"]) == (
        "paused",
        "paused on wait",
        1,
    )
    assert result["pause"] == {"callId": "c7", "tool": "wait", "input": {"for": "15m"}}
    assert "usage" in result
    assert "outputs" not in result
    written = _written(tmp_path)
    assert (written["requests"], written["turn"]) == (1, 1)
    # Every message as it would send it next, with no tool message for the paused call yet.
    assert written["messages"][0] == {"role": "user", "content": DIRECTION}
    assert [m["role"] for m in written["messages"]] == ["user", "assistant"]
    assert len(written["counts"]) == 2


def test_the_answer_s_other_calls_run_before_the_pause_and_a_second_wait_is_refused(
    tmp_path: Path,
) -> None:
    answer = response(
        calls=[
            ("c7", "wait", {"for": "15m"}),
            ("g1", "Glob", {"pattern": "*"}),
            ("c8", "wait", {}),
        ],
        finish="tool_calls",
    )
    sink, _ = _converse(tmp_path, str(uuid.uuid4()), [answer])
    results = sink.of("tool_result")
    assert [(r["callId"], r["isError"]) for r in results] == [("g1", False), ("c8", True)]
    assert results[1]["outputSummary"] == ONE_PAUSE_PER_TURN
    assert sink.result["pause"]["callId"] == "c7"
    tools = [m for m in _written(tmp_path)["messages"] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tools] == ["g1", "c8"]


# Requirement: The mistral.rs runner carries a conversation on


def test_carrying_on_after_wait_sends_every_earlier_message_unchanged_then_the_wait_s_result(
    tmp_path: Path,
) -> None:
    run_id = str(uuid.uuid4())
    paused, before = _converse(tmp_path, run_id, [GLOB, WAITS])
    seq = paused.result["seq"] + 1
    sink, after = _converse(
        tmp_path, run_id, [response("all green")], part=2, resume=_resume(seq, tmp_path)
    )
    carried = _written(tmp_path)["messages"]
    assert carried[: len(before[-1].messages)] == before[-1].messages
    wait = {"role": "tool", "tool_call_id": "c7", "content": OUTPUT}
    assert after[0].messages == [*carried, wait]
    assert after[0].tools == before[-1].tools
    # init takes resume.seq and the paused call's tool_result the next, before the model loads.
    assert [(e["type"], e["seq"]) for e in sink.events[:3]] == [
        ("init", seq),
        ("tool_result", seq + 1),
        ("log", seq + 2),
    ]
    assert sink.events[1]["callId"] == "c7"
    assert (sink.result["status"], sink.result["message"], sink.result["turns"]) == (
        "ok",
        "all green",
        1,
    )


def test_the_turn_limit_counts_requests_across_the_pause(tmp_path: Path) -> None:
    run_id = str(uuid.uuid4())
    options = {"maxTurns": 3}
    paused, _ = _converse(tmp_path, run_id, [GLOB, WAITS], options=options)
    resume = _resume(paused.result["seq"] + 1, tmp_path)
    sink, requests = _converse(
        tmp_path, run_id, [GLOB, GLOB], part=2, resume=resume, options=options
    )
    assert len(requests) == 1  # one more request, the third
    assert (sink.result["status"], sink.result["reason"], sink.result["turns"]) == (
        "error",
        "turn-limit",
        1,
    )
    assert "stopped after 3 turns (maxTurns)" in sink.result["message"]


_WHOLE: dict[str, Any] = {
    "messages": [{"role": "user", "content": "Do it."}, {"role": "tool", "content": "x"}],
    "counts": [5, 3],
    "requests": 1,
    "turn": 1,
    "results": [],
}


@pytest.mark.parametrize(
    "written",
    [
        {"next": 3},
        {**_WHOLE, "requests": -1},
        {**_WHOLE, "counts": [5]},
        {**_WHOLE, "messages": [{"role": "narrator"}, {"role": "tool"}]},
        {**_WHOLE, "results": [{"index": 1}]},
        {
            **_WHOLE,
            "results": [
                {
                    "index": 0,
                    "tool": "Glob",
                    "call_id": "g1",
                    "size": 1,
                    "turn": 1,
                    "stubbed": False,
                }
            ],
        },
    ],
    ids=[
        "the scripted runner's shape",
        "a negative count",
        "a count missing",
        "a role it doesn't send",
        "a result that isn't one",
        "a result that isn't a tool message",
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
    assert Carried.read(str(tmp_path / "state" / "part1.json")).counts == [5, 3]


def test_a_conversation_it_can_t_read_refuses_run_start_and_sends_no_event(
    tmp_path: Path,
) -> None:
    hello = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersions": [0], "capabilities": ["transcript-kinds", "resume"]},
    }
    params = _params(tmp_path, str(uuid.uuid4()), 2, _resume(3, tmp_path))
    (tmp_path / "state" / "part1.json").write_text("not a conversation", encoding="utf-8")
    messages = drive([hello, start_message(params)], script={"responses": [response("never")]})
    answer = next(m for m in messages if m.get("id") == 2)
    assert answer["error"]["data"]["code"] == "runner.invalid-params"
    assert "part1.json" in answer["error"]["data"]["problem"]
    assert not any(m.get("method") == "run/event" for m in messages)
