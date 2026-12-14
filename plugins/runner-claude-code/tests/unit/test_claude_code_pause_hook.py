"""The runner's PreToolUse hook: what it decides for each pausing call (spec: claude-code-pausing,
"A pausing call is deferred by the runner's own hook"; claude-code-resume design D2).

Each input is the shape real Claude Code 2.1.336 sent the hook in the #655 spike, with its paths
replaced."""

import io
import json
from pathlib import Path
from typing import Any

import pytest

from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.tools import ONE_PAUSE_PER_TURN
from troupe_runner_claude_code.pause_hook import (
    HookError,
    PauseConfig,
    PauseRecord,
    decide,
    read_config,
    read_pause,
    run,
    write_config,
)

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
WAIT_UNTIL = p.PausingTool.from_data(
    {
        "name": "wait-until",
        "description": "Wait until a time, then carry on.",
        "inputs": {
            "until": {
                "description": "When to carry on, with an offset.",
                "required": True,
                "value": {"type": "datetime", "offset": "required"},
            }
        },
    }
)
SESSION = "dddddddd-dddd-4ddd-8ddd-000000000001"
TRANSCRIPT = f"/home/p/.claude/projects/-w-t/{SESSION}.jsonl"


def _input(
    tool: str = "mcp__troupe__wait", given: object = None, call: str = "toolu_wait"
) -> dict[str, Any]:
    """A PreToolUse input as Claude Code 2.1.336 sends it."""
    return {
        "session_id": SESSION,
        "transcript_path": TRANSCRIPT,
        "cwd": "/w/t",
        "prompt_id": "eddee0d6-2f0b-4619-a7ab-2a332bd23d3b",
        "permission_mode": "dontAsk",
        "effort": {"level": "medium"},
        "hook_event_name": "PreToolUse",
        "tool_name": tool,
        "tool_input": {"for": "1m"} if given is None else given,
        "tool_use_id": call,
        "mcp_server": {"name": "troupe", "source": "dynamic"},
    }


def _config(tmp_path: Path, resumed: str | None = None) -> PauseConfig:
    pausing = p.Pausing(tools=[WAIT, WAIT_UNTIL], conversation=str(tmp_path / "conversation.json"))
    return PauseConfig(pausing, tmp_path / "pause.json", resumed)


DEFER = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "defer"}}


def test_a_valid_wait_is_deferred_and_recorded_with_its_input_as_written(tmp_path: Path) -> None:
    config = _config(tmp_path)
    assert decide(config, _input()) == DEFER
    assert read_pause(config.pause_file) == PauseRecord(
        call_id="toolu_wait",
        tool="wait",
        input={"for": "1m"},
        transcript_path=TRANSCRIPT,
        session_id=SESSION,
    )


def test_a_valid_wait_until_with_an_offset_is_deferred(tmp_path: Path) -> None:
    config = _config(tmp_path)
    given = {"until": "2026-12-12T09:00+11:00"}
    assert decide(config, _input("mcp__troupe__wait-until", given)) == DEFER
    record = read_pause(config.pause_file)
    assert record is not None
    assert (record.tool, record.input) == ("wait-until", given)


@pytest.mark.parametrize(
    ("tool", "given"),
    [
        ("mcp__troupe__wait", {"for": "soon"}),
        ("mcp__troupe__wait", {}),
        ("mcp__troupe__wait", {"for": "1m", "extra": 1}),
        ("mcp__troupe__wait", {"for": True}),
        ("mcp__troupe__wait-until", {"until": "2026-12-12T09:00"}),
    ],
)
def test_a_malformed_call_gets_no_decision_and_records_no_pause(
    tmp_path: Path, tool: str, given: dict[str, object]
) -> None:
    # No decision: the call reaches the MCP server, which answers with the SDK's error result.
    config = _config(tmp_path)
    assert decide(config, _input(tool, given)) is None
    assert read_pause(config.pause_file) is None


def test_the_call_being_carried_on_gets_no_decision(tmp_path: Path) -> None:
    config = _config(tmp_path, resumed="toolu_wait")
    assert decide(config, _input()) is None
    assert read_pause(config.pause_file) is None


def test_a_new_pausing_call_after_a_resume_is_deferred(tmp_path: Path) -> None:
    config = _config(tmp_path, resumed="toolu_wait")
    assert decide(config, _input(call="toolu_wait2")) == DEFER


def test_a_second_pausing_call_in_the_part_is_denied_saying_one_per_turn(tmp_path: Path) -> None:
    config = _config(tmp_path)
    assert decide(config, _input(call="toolu_1")) == DEFER
    assert decide(config, _input(call="toolu_2")) == {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": ONE_PAUSE_PER_TURN,
        }
    }
    record = read_pause(config.pause_file)
    assert record is not None
    assert record.call_id == "toolu_1"


def test_the_deferred_call_asked_about_again_is_deferred_again(tmp_path: Path) -> None:
    config = _config(tmp_path)
    assert decide(config, _input()) == DEFER
    assert decide(config, _input()) == DEFER


@pytest.mark.parametrize("tool", ["Read", "mcp__troupe__Delete", "mcp__other__wait", "wait"])
def test_a_tool_that_isnt_an_offered_pausing_tool_gets_no_decision(
    tmp_path: Path, tool: str
) -> None:
    config = _config(tmp_path)
    assert decide(config, _input(tool)) is None
    assert read_pause(config.pause_file) is None


@pytest.mark.parametrize("missing", ["tool_name", "tool_use_id"])
def test_an_input_without_the_call_is_an_error(tmp_path: Path, missing: str) -> None:
    hook_input = _input()
    del hook_input[missing]
    with pytest.raises(HookError, match=missing):
        decide(_config(tmp_path), hook_input)


def test_the_config_round_trips_through_its_file(tmp_path: Path) -> None:
    config = _config(tmp_path, resumed="toolu_wait")
    write_config(tmp_path / "hook.json", config)
    assert read_config(tmp_path / "hook.json") == config


@pytest.mark.parametrize(
    "text",
    ["", "[]", '{"pausing": {}}', '{"pausing": {}, "pauseFile": "", "resumedCallId": null}'],
)
def test_a_malformed_config_is_an_error(tmp_path: Path, text: str) -> None:
    path = tmp_path / "hook.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(HookError):
        read_config(path)


def _process(
    tmp_path: Path, stdin: bytes, argv: list[str] | None = None
) -> tuple[int, bytes, bytes]:
    config = _config(tmp_path)
    write_config(tmp_path / "hook.json", config)
    stdout, stderr = io.BytesIO(), io.BytesIO()
    code = run(
        [str(tmp_path / "hook.json")] if argv is None else argv, io.BytesIO(stdin), stdout, stderr
    )
    return code, stdout.getvalue(), stderr.getvalue()


def test_the_process_prints_the_defer_and_exits_0(tmp_path: Path) -> None:
    code, out, err = _process(tmp_path, json.dumps(_input()).encode())
    assert (code, json.loads(out), err) == (0, DEFER, b"")


def test_the_process_prints_nothing_for_no_decision(tmp_path: Path) -> None:
    code, out, _ = _process(tmp_path, json.dumps(_input(given={"for": "soon"})).encode())
    assert (code, out) == (0, b"")


@pytest.mark.parametrize("stdin", [b"not json", b"[1]", b'{"tool_name": "mcp__troupe__wait"}'])
def test_the_process_exits_1_with_the_reason_when_it_cant_decide(
    tmp_path: Path, stdin: bytes
) -> None:
    code, out, err = _process(tmp_path, stdin)
    assert (code, out) == (1, b"")
    assert err.startswith(b"troupe pause hook: ")


def test_the_process_without_its_config_argument_exits_1(tmp_path: Path) -> None:
    code, _, err = _process(tmp_path, b"{}", argv=[])
    assert code == 1
    assert b"usage" in err
