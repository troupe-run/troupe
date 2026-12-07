"""The pausing tools a run start offers: their definitions, the check a call goes through before it
pauses, and one pausing call per answer (spec: runner-tools, "The tools are file tools, with no
shell", "A pausing tool's call is checked before it pauses", "A pausing call pauses after the rest
of its turn"; plugin-sdk, "The SDK's tools take the pausing tools from run start"; runner-resume
design D5)."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from runner_schemas import validate
from sdk_tools import RUN, no_context, workspace
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.declaration import Declaration
from troupe_plugin_sdk.events import EventNumbering
from troupe_plugin_sdk.tools import (
    FILE_TOOLS,
    ONE_PAUSE_PER_TURN,
    PauseStep,
    PendingPause,
    Tools,
    ToolStep,
)
from troupe_plugin_sdk.value_lists import given_schema
from troupe_plugin_sdk.values import Choice, DateTime, Duration, Number, Option, Time

WAIT: dict[str, Any] = {
    "name": "wait",
    "description": "Wait for a length of time, then carry on.",
    "inputs": {
        "for": {"description": "How long to wait.", "required": True, "value": {"type": "duration"}}
    },
}
WAIT_UNTIL: dict[str, Any] = {
    "name": "wait-until",
    "description": "Wait until a moment, then carry on.",
    "inputs": {
        "until": {
            "description": "When to carry on.",
            "required": True,
            "value": {"type": "datetime", "offset": "required"},
        }
    },
}
PAUSING = p.Pausing.from_data({"tools": [WAIT, WAIT_UNTIL], "conversation": "/state/c.json"})
NOW = datetime(2026, 12, 7, 3, 32, tzinfo=UTC)


def _numbering() -> EventNumbering:
    return EventNumbering(RUN, 65536, next_seq=1, send_context=no_context)


def _tools(tmp_path: Path, pausing: p.Pausing | None = PAUSING) -> Tools:
    return Tools(workspace(tmp_path, {"README.md": b"hello\n"}), pausing=pausing, clock=lambda: NOW)


def _valid(step: ToolStep | PauseStep) -> None:
    for event in step.events:
        validate(event.to_data(), "run-event.schema.json#/$defs/event", runner=None)


# Requirement: The tools are file tools, with no shell


def test_without_pausing_the_definitions_are_the_seven_file_tools(tmp_path: Path) -> None:
    tools = _tools(tmp_path, pausing=None)
    assert [tool.name for tool in tools.offered()] == list(FILE_TOOLS)
    assert tools.names() == list(FILE_TOOLS)


def test_with_pausing_the_definitions_add_each_pausing_tool_as_run_start_gave_it(
    tmp_path: Path,
) -> None:
    tools = _tools(tmp_path)
    offered = tools.offered()
    assert [tool.name for tool in offered] == [*FILE_TOOLS, "wait", "wait-until"]
    assert tools.names() == [*FILE_TOOLS, "wait", "wait-until"]
    wait = offered[-2]
    assert wait.description == WAIT["description"]
    assert wait.input_schema["additionalProperties"] is False
    assert wait.input_schema["required"] == ["for"]
    assert wait.input_schema["properties"]["for"]["type"] == "string"
    assert wait.input_schema["properties"]["for"]["description"].startswith("How long to wait.")
    assert "10m" in wait.input_schema["properties"]["for"]["description"]
    until = offered[-1].input_schema["properties"]["until"]
    assert "with an offset" in until["description"]


def test_a_shell_is_unknown_and_the_error_lists_the_pausing_tools_too(tmp_path: Path) -> None:
    step = _tools(tmp_path).call("c1", "Bash", {"command": "ls"}, _numbering())
    assert isinstance(step, ToolStep)
    assert step.is_error
    assert "'Bash'" in step.output
    assert "Move, wait, wait-until" in step.output


# Requirement: A pausing tool's call is checked before it pauses


@pytest.mark.parametrize(
    ("name", "arguments", "says"),
    [
        ("wait-until", {"until": "09:00"}, ["until", "with an offset", "2026-12-24T09:00+11:00"]),
        ("wait-until", {"until": "2026-12-08T09:00"}, ["has no offset", "2026-12-08T09:00+11:00"]),
        ("wait", {"for": "10 minutes"}, ["for", "isn't a duration", "90s, 10m, 1h30m or 2d"]),
        ("wait", {"for": 15}, ["for", "90s, 10m"]),
        ("wait", {"for": True}, ["for", "a string or a number", "90s, 10m"]),
        ("wait", {"for": ["15m"]}, ["for", "a string or a number"]),
        ("wait", {}, ["wait needs for"]),
        ("wait", {"for": "15m", "why": "build"}, ["wait doesn't take why", "It takes for"]),
        ("wait", '{"for": "15m",', ["isn't valid JSON"]),
        ("wait", "[1]", ["must be a JSON object"]),
    ],
)
def test_a_malformed_pausing_call_is_an_error_result_and_nothing_pauses(
    tmp_path: Path, name: str, arguments: object, says: list[str]
) -> None:
    step = _tools(tmp_path).call("c1", name, arguments, _numbering())  # type: ignore[arg-type]
    assert isinstance(step, ToolStep)
    assert step.is_error
    for text in says:
        assert text in step.output
    assert [event.TYPE for event in step.events] == ["tool_call", "tool_result"]
    _valid(step)


def test_a_valid_wait_pauses_with_its_call_event_and_no_result(tmp_path: Path) -> None:
    numbering = _numbering()
    step = _tools(tmp_path).call("c7", "wait", {"for": "15m"}, numbering)
    assert isinstance(step, PauseStep)
    assert step.pause == p.PauseCall(call_id="c7", tool="wait", input={"for": "15m"})
    assert [event.TYPE for event in step.events] == ["tool_call"]
    assert step.call.call_id == "c7"
    assert step.call.seq == 1
    assert numbering.take() == 2  # the pause numbered one event, its call
    _valid(step)


def test_a_valid_wait_until_given_as_json_text_pauses_with_its_input_as_written(
    tmp_path: Path,
) -> None:
    step = _tools(tmp_path).call(
        "c8", "wait-until", '{"until": "2026-12-08T09:00:00+11:00"}', _numbering()
    )
    assert isinstance(step, PauseStep)
    assert step.pause.input == {"until": "2026-12-08T09:00:00+11:00"}
    result = p.ResultEvent(
        run_id=RUN, seq=2, status="paused", message="paused on wait-until", pause=step.pause
    )
    validate(result.to_data(), "run-event.schema.json#/$defs/result")


def test_run_refuses_a_pausing_tools_call_as_the_runners_mistake(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=r"wait is a pausing tool: run its call with Tools\.call"):
        _tools(tmp_path).run("c1", "wait", {"for": "15m"}, _numbering())


def test_a_pausing_tool_not_offered_is_unknown(tmp_path: Path) -> None:
    step = _tools(tmp_path, pausing=None).call("c1", "wait", {"for": "15m"}, _numbering())
    assert isinstance(step, ToolStep)
    assert step.is_error
    assert "There's no tool named 'wait'" in step.output


def test_the_tools_for_a_run_start_offer_its_pausing_tools(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    params = p.RunStartParams(
        run_id=RUN,
        direction="test it",
        workspace=str(root),
        options={},
        limits=p.StartLimits(event_max_bytes=65536),
        effects=p.READ_ONLY_DECLARATION,
        scratch=str(scratch),
        on_context_full="fail",
        pausing=PAUSING,
    )
    tools = Tools.for_run_start(params, clock=lambda: NOW)
    assert tools.names() == [*FILE_TOOLS, "wait", "wait-until"]
    assert tools.scratch == scratch
    translated = tools.translate(Declaration.from_run_start(params))
    assert translated.names() == tools.names()
    without = p.RunStartParams.from_data(
        {key: value for key, value in params.to_data().items() if key != "pausing"}
    )
    assert Tools.for_run_start(without).names() == list(FILE_TOOLS)


# Requirement: A pausing call pauses after the rest of its turn


def test_a_read_beside_a_wait_is_carried_out_and_the_wait_is_held(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    numbering = _numbering()
    pending = PendingPause(tools)
    wait = pending.call("c1", "wait", {"for": "15m"}, numbering)
    read = pending.call("c2", "Read", {"file_path": "README.md"}, numbering)
    assert isinstance(wait, PauseStep)
    assert isinstance(read, ToolStep)
    assert not read.is_error
    assert "hello" in read.output
    assert pending.pause is wait
    assert [event.seq for event in (*wait.events, *read.events)] == [1, 2, 3]


def test_a_second_pausing_call_in_one_answer_is_an_error_and_the_first_is_kept(
    tmp_path: Path,
) -> None:
    pending = PendingPause(_tools(tmp_path))
    numbering = _numbering()
    first = pending.call("c1", "wait", {"for": "15m"}, numbering)
    second = pending.call("c2", "wait", {"for": "1h"}, numbering)
    assert isinstance(second, ToolStep)
    assert second.is_error
    assert second.output == ONE_PAUSE_PER_TURN
    assert "Only one pausing call is taken per turn" in second.output
    assert pending.pause is first
    _valid(second)


def test_a_malformed_pausing_call_leaves_no_pause_held(tmp_path: Path) -> None:
    pending = PendingPause(_tools(tmp_path))
    numbering = _numbering()
    pending.call("c1", "wait", {"for": "soon"}, numbering)
    assert pending.pause is None
    assert isinstance(pending.call("c2", "wait", {"for": "1m"}, numbering), PauseStep)


# The input schema made from declared types


def test_a_number_is_offered_as_a_number_and_a_mix_as_either() -> None:
    assert given_schema((Number(),), "How many.")["type"] == "number"
    assert given_schema((Number(), Duration()), "x")["type"] == ["number", "string"]
    assert given_schema((Time(), DateTime()), "x")["type"] == "string"


def test_a_choice_of_one_option_offers_its_labels() -> None:
    choice = Choice(options=(Option("ship"), Option("hold")))
    assert given_schema((choice,), "What to do.")["enum"] == ["ship", "hold"]
    several = Choice(options=(Option("ship"), Option("hold")), several=True)
    assert "enum" not in given_schema((several,), "x")
