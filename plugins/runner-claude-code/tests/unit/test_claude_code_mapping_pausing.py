"""Mapping a part that can pause (spec: claude-code-pausing, "A deferred call maps to a paused
result", "A pausing tool's call is reported by troupe's name", "A resumed run carries Claude
Code's session on" and "Each part reports only its own cost"; claude-code-resume design D4, D6,
D7, D11).

The streams in tests/data/pausing are real Claude Code 2.1.336 output from the #655 spike, against
a stand-in API, with its paths shortened: one pause and its resume, and two pauses in a row."""

import json
from pathlib import Path
from typing import Any

import pytest

from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.events import ResumedNumbering
from troupe_runner_claude_code.mapping import Event, Mapper, Pausing, ResumedResult
from troupe_runner_claude_code.pause_hook import PauseRecord

DATA = Path(__file__).resolve().parents[1] / "data" / "pausing"
TOOLS = frozenset({"wait", "wait-until"})
RUN_ID = "00000000-0000-4000-8000-000000000000"


def _lines(name: str) -> list[bytes]:
    return [line.encode() for line in (DATA / f"{name}.jsonl").read_text().splitlines()]


def _record(call_id: str, given: dict[str, object] | None = None) -> PauseRecord:
    return PauseRecord(call_id, "wait", given or {"for": "1m"}, "/c/s.jsonl", "s")


def _map(mapper: Mapper, lines: list[bytes]) -> list[dict[str, Any] | str]:
    """The events, with ``RESUMED`` where the runner sends the resumed call's tool_result."""
    found: list[dict[str, Any] | str] = []
    for line in lines:
        for out in mapper.feed(line):
            if isinstance(out, Event):
                found.append(out.event)
            elif isinstance(out, ResumedResult):
                found.append("RESUMED")
    return found


def _pausing(
    pause: PauseRecord | None, carried: float = 0.0, resumed: str | None = None
) -> Pausing:
    return Pausing(TOOLS, lambda: pause, carried, resumed)


def _types(events: list[dict[str, Any] | str]) -> list[str]:
    return [e if isinstance(e, str) else e["type"] for e in events]


def _result(events: list[dict[str, Any] | str]) -> dict[str, Any]:
    [result] = [e for e in events if isinstance(e, dict) and e["type"] == "result"]
    return result


def test_a_deferred_result_matching_the_hooks_pause_is_paused(tmp_path: Path) -> None:
    mapper = Mapper("0.1", 65536, pausing=_pausing(_record("toolu_wait")))
    events = _map(mapper, _lines("one-pause-first"))
    assert _types(events) == ["init", "turn", "tool_call", "result"]
    call = events[2]
    assert isinstance(call, dict)
    assert (call["callId"], call["tool"]) == ("toolu_wait", "wait")
    result = _result(events)
    assert result["status"] == "paused"
    assert result["message"] == "paused on wait"
    assert result["pause"] == {"callId": "toolu_wait", "tool": "wait", "input": {"for": "1m"}}
    assert "reason" not in result
    assert result["costUsd"] == 0.02501
    assert result["turns"] == 1
    assert result["usage"]["outputTokens"] == 50000


def test_a_paused_result_carries_no_exit_even_when_one_was_chosen() -> None:
    # step-exits design D3: a paused part hasn't finished, so the exit Finish chose isn't sent.
    chosen = {"exit": "reject", "reason": "The tests fail."}
    mapper = Mapper(
        "0.1", 65536, pausing=_pausing(_record("toolu_wait")), exit_=lambda: dict(chosen)
    )
    result = _result(_map(mapper, _lines("one-pause-first")))
    assert result["status"] == "paused"
    assert "exit" not in result


def test_a_deferred_result_with_no_pause_file_is_an_error_saying_why() -> None:
    events = _map(Mapper("0.1", 65536, pausing=_pausing(None)), _lines("one-pause-first"))
    result = _result(events)
    assert (result["status"], result["reason"]) == ("error", "other")
    assert "toolu_wait" in result["message"]
    assert "pause" not in result
    logs = [e for e in events if isinstance(e, dict) and e["type"] == "log"]
    assert any(log["level"] == "error" and "settingSources" in log["message"] for log in logs)


def test_a_deferred_result_naming_another_call_is_an_error() -> None:
    mapper = Mapper("0.1", 65536, pausing=_pausing(_record("toolu_other")))
    result = _result(_map(mapper, _lines("one-pause-first")))
    assert (result["status"], result["reason"]) == ("error", "other")
    assert "deferred another call" in result["message"]


def test_a_deferred_result_in_a_run_without_pausing_is_an_error() -> None:
    result = _result(_map(Mapper("0.1", 65536), _lines("one-pause-first")))
    assert (result["status"], result["reason"]) == ("error", "other")


def test_a_pause_file_but_no_deferred_result_is_an_ok_run_with_a_warning() -> None:
    lines = _lines("one-pause-resumed")
    mapper = Mapper("0.1", 65536, pausing=_pausing(_record("toolu_x"), 0.02501, "toolu_wait"))
    events = _map(mapper, lines)
    assert _result(events)["status"] == "ok"
    assert any(
        isinstance(e, dict) and e["type"] == "log" and "didn't pause" in e["message"]
        for e in events
    )


def test_a_pausing_tool_is_reported_by_troupes_name_and_others_keep_claude_codes() -> None:
    init = {
        "type": "system",
        "subtype": "init",
        "tools": ["Read", "mcp__troupe__Delete", "mcp__troupe__wait", "mcp__troupe__nope"],
        "model": "m",
        "claude_code_version": "2.1.336",
    }
    assistant = {
        "type": "assistant",
        "message": {
            "model": "m",
            "content": [
                {"type": "tool_use", "id": "a", "name": "mcp__troupe__Delete", "input": {}},
                {"type": "tool_use", "id": "b", "name": "mcp__troupe__wait", "input": {}},
            ],
        },
    }
    mapper = Mapper("0.1", 65536, pausing=_pausing(None))
    events = _map(mapper, [json.dumps(init).encode(), json.dumps(assistant).encode()])
    first = events[0]
    assert isinstance(first, dict)
    assert first["tools"] == ["Read", "mcp__troupe__Delete", "wait", "mcp__troupe__nope"]
    assert [e["tool"] for e in events if isinstance(e, dict) and e["type"] == "tool_call"] == [
        "mcp__troupe__Delete",
        "wait",
    ]


def test_without_pausing_a_troupe_tool_named_wait_keeps_claude_codes_name() -> None:
    init = {"type": "system", "subtype": "init", "tools": ["mcp__troupe__wait"], "model": "m"}
    [event] = _map(Mapper("0.1", 65536), [json.dumps(init).encode()])
    assert isinstance(event, dict)
    assert event["tools"] == ["mcp__troupe__wait"]


def test_the_resumed_start_sends_init_then_troupes_tool_result_then_the_rest() -> None:
    mapper = Mapper("0.1", 65536, pausing=_pausing(None, 0.02501, "toolu_wait"))
    events = _map(mapper, _lines("one-pause-resumed"))
    # command_lifecycle and attachment come before init: each is one debug log, held for init.
    # Claude Code's replay of the resumed call's result maps to nothing, and warns of nothing;
    # the command_lifecycle record after the result, like any line after it, to no event.
    assert _types(events) == ["init", "RESUMED", "log", "log", "turn", "result"]
    logs = [e for e in events if isinstance(e, dict) and e["type"] == "log"]
    assert [log["level"] for log in logs] == ["debug", "debug"]
    assert "command_lifecycle" in logs[0]["message"]
    assert "attachment" in logs[1]["message"]
    assert not any("never reported calling" in log["message"] for log in logs)


def test_the_resumed_part_reports_only_its_own_cost() -> None:
    mapper = Mapper("0.1", 65536, pausing=_pausing(None, 0.02501, "toolu_wait"))
    result = _result(_map(mapper, _lines("one-pause-resumed")))
    assert result["status"] == "ok"
    assert result["costUsd"] == pytest.approx(0.05002 - 0.02501)


def test_a_total_below_the_carried_cost_is_reported_as_0_with_a_warning() -> None:
    mapper = Mapper("0.1", 65536, pausing=_pausing(None, 1.0, "toolu_wait"))
    events = _map(mapper, _lines("one-pause-resumed"))
    assert _result(events)["costUsd"] == 0
    assert any(
        isinstance(e, dict)
        and e["type"] == "log"
        and e["level"] == "warning"
        and "$1" in e["message"]
        for e in events
    )


def test_two_pauses_in_a_row_report_each_part_as_it_happened() -> None:
    """Pins what the runner reports for the second resume (design D11): if Claude Code changes
    how it rebuilds two deferred calls, this fails rather than changing silently."""
    first = Mapper("0.1", 65536, pausing=_pausing(_record("toolu_wait")))
    one = _map(first, _lines("two-pauses-first"))
    assert _result(one)["pause"] == {"callId": "toolu_wait", "tool": "wait", "input": {"for": "1m"}}
    second = Mapper(
        "0.1", 65536, pausing=_pausing(_record("toolu_wait2", {"for": "2m"}), 2e-05, "toolu_wait")
    )
    two = _map(second, _lines("two-pauses-resumed-1"))
    assert _types(two) == ["init", "RESUMED", "log", "log", "tool_call", "result"]
    assert _result(two)["pause"] == {
        "callId": "toolu_wait2",
        "tool": "wait",
        "input": {"for": "2m"},
    }
    assert _result(two)["costUsd"] == pytest.approx(2e-05)
    third = Mapper("0.1", 65536, pausing=_pausing(None, 4e-05, "toolu_wait2"))
    three = _map(third, _lines("two-pauses-resumed-2"))
    assert _types(three) == ["init", "RESUMED", "log", "log", "turn", "result"]
    assert _result(three)["status"] == "ok"
    assert _result(three)["costUsd"] == pytest.approx(2e-05)


def test_a_resumed_part_that_ends_before_init_still_sends_the_resumed_result() -> None:
    mapper = Mapper("0.1", 65536, pausing=_pausing(None, 0.0, "toolu_wait"))
    outs = mapper.finish(1)
    assert [type(out).__name__ for out in outs] == ["Event", "ResumedResult", "Event"]


# The committed pausing fixtures (claude-code-resume task 9.1): real Claude Code, captured through
# the runner's command and hook by tools/capture_claude.py, replayed with their run's pausing.

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "claude-code-pausing"
PAUSING_FIXTURES = sorted(path.name for path in FIXTURES.iterdir() if path.is_dir())


def _fixture_pausing(expected: dict[str, Any]) -> Pausing:
    given = expected["pausing"]
    pause = given["pause"]
    record = (
        None
        if pause is None
        else PauseRecord(pause["callId"], pause["tool"], pause["input"], "/c/s.jsonl", "s")
    )
    return Pausing(
        frozenset(given["tools"]), lambda: record, given["carriedCostUsd"], given["resumedCall"]
    )


def _resumed_event(expected: dict[str, Any]) -> dict[str, Any]:
    """The tool_result the runner sends for the resumed call: the plugin SDK's, from the result
    troupe gave."""
    given = expected["pausing"]
    resume = p.Resume.from_data(
        {
            "conversation": "/c/conversation.json",
            "call": {"callId": given["resumedCall"], "tool": given["tools"][0]},
            "result": given["result"],
            "seq": 7,
        }
    )
    numbering = ResumedNumbering(RUN_ID, 65536, resume, send_context=lambda _: None)
    event = numbering.tool_result().to_data()
    return {k: v for k, v in event.items() if k not in ("runId", "seq")}


def test_both_pausing_fixtures_are_committed() -> None:
    assert PAUSING_FIXTURES == ["pause-on-wait", "resume-after-wait"]


@pytest.mark.parametrize("name", PAUSING_FIXTURES)
def test_feeding_a_pausing_fixtures_native_lines_yields_exactly_its_transcript_and_events(
    name: str,
) -> None:
    expected = json.loads((FIXTURES / name / "expected.json").read_text(encoding="utf-8"))
    lines = [
        json.loads(line)
        for line in (FIXTURES / name / "recording.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    want: list[object] = []
    for line in lines:
        if "transcript" in line:
            want.append(("transcript", line["transcript"]))
        elif line.get("resumed"):
            assert line["event"] == _resumed_event(expected)
            want.append("RESUMED")
        else:
            want.append(line["event"])
    mapper = Mapper("unreleased", 65536, pausing=_fixture_pausing(expected))
    got: list[object] = []
    for line in lines:
        if "transcript" not in line:
            continue
        for out in mapper.feed(line["transcript"].encode("utf-8")):
            if isinstance(out, Event):
                got.append(out.event)
            elif isinstance(out, ResumedResult):
                got.append("RESUMED")
            else:
                got.append(("transcript", out.record))
    assert got == want


def test_the_pause_fixture_ends_paused_on_wait_with_its_own_cost() -> None:
    events = [
        json.loads(line)["event"]
        for line in (FIXTURES / "pause-on-wait" / "recording.jsonl").read_text().splitlines()
        if "event" in json.loads(line)
    ]
    result = events[-1]
    assert (result["status"], result["pause"]["tool"]) == ("paused", "wait")
    assert [e["tool"] for e in events if e["type"] == "tool_call"] == ["ToolSearch", "wait"]


def test_the_resumed_fixture_sends_the_calls_result_right_after_init_and_only_its_own_cost() -> (
    None
):
    lines = [
        json.loads(line)
        for line in (FIXTURES / "resume-after-wait" / "recording.jsonl").read_text().splitlines()
    ]
    events = [line for line in lines if "event" in line]
    assert events[0]["event"]["type"] == "init"
    assert events[1].get("resumed") is True
    natives = [json.loads(line["transcript"]) for line in lines if "transcript" in line]
    [native] = [record for record in natives if record.get("type") == "result"]
    expected = json.loads((FIXTURES / "resume-after-wait" / "expected.json").read_text())
    carried = expected["pausing"]["carriedCostUsd"]
    assert events[-1]["event"]["costUsd"] == pytest.approx(native["total_cost_usd"] - carried)
