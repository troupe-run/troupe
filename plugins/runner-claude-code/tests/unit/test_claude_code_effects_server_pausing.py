"""The MCP server's pausing tools (spec: claude-code-pausing, "Pausing tools are offered through
troupe's MCP server" and "A pausing call that reaches the server doesn't hang"; claude-code-resume
design D3)."""

import io
import json
from pathlib import Path
from typing import Any

import pytest

from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.declaration import Declaration
from troupe_plugin_sdk.effects import Effects
from troupe_plugin_sdk.tools import Tools
from troupe_runner_claude_code.effects_server import (
    COULDNT_PAUSE,
    Resumed,
    Server,
    read_notes,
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
RESULT = p.CallResult(content='{"waited":"1m"}', is_error=False)


def _server(
    tmp_path: Path,
    tools: tuple[str, ...] = (),
    resumed: Resumed | None = None,
    pausing: bool = True,
) -> Server:
    workspace = tmp_path / "w"
    workspace.mkdir(exist_ok=True)
    config = tmp_path / "effects.json"
    write_config(
        config,
        run_id="0f8fad5b-d9cb-469f-a165-70867728950e",
        declaration=Declaration(Effects(delete=("d/**",)), workspace, None),
        tools=tools,
        event_max_bytes=65536,
        pausing=p.Pausing(tools=[WAIT, WAIT_UNTIL], conversation=str(tmp_path / "c.json"))
        if pausing
        else None,
        resumed=resumed,
        notes_file=tmp_path / "notes.jsonl",
    )
    return Server(json.loads(config.read_bytes()), stderr=io.BytesIO())


def _call(server: Server, name: str, arguments: dict[str, object]) -> dict[str, Any]:
    answer = server.answer(
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }
    )
    assert answer is not None
    result: dict[str, Any] = answer["result"]
    return result


def _listed(server: Server) -> list[dict[str, Any]]:
    answer = server.answer({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert answer is not None
    tools: list[dict[str, Any]] = answer["result"]["tools"]
    return tools


def test_the_pausing_tools_are_listed_with_the_sdks_definitions_after_the_others(
    tmp_path: Path,
) -> None:
    listed = _listed(_server(tmp_path, ("Delete",)))
    assert [tool["name"] for tool in listed] == ["Delete", "wait", "wait-until"]
    pausing = Tools(tmp_path, pausing=p.Pausing(tools=[WAIT, WAIT_UNTIL], conversation="c"))
    expected = {d.name: d for d in pausing.offered()}
    for tool in listed[1:]:
        definition = expected[tool["name"]]
        assert tool == {
            "name": definition.name,
            "description": definition.description,
            "inputSchema": definition.input_schema,
        }


def test_without_pausing_the_config_has_no_pausing_keys(tmp_path: Path) -> None:
    _server(tmp_path, ("Delete",), pausing=False)
    config = json.loads((tmp_path / "effects.json").read_bytes())
    assert not {"pausing", "resumed", "notesFile"} & set(config)
    assert [tool["name"] for tool in _listed(_server(tmp_path, ("Delete",), pausing=False))] == [
        "Delete"
    ]


def test_the_resumed_call_gets_troupes_result_exactly_once(tmp_path: Path) -> None:
    server = _server(tmp_path, resumed=Resumed("wait", {"for": "1m"}, RESULT))
    assert _call(server, "wait", {"for": "1m"}) == {
        "content": [{"type": "text", "text": '{"waited":"1m"}'}],
        "isError": False,
    }
    again = _call(server, "wait", {"for": "1m"})
    assert again == {"content": [{"type": "text", "text": COULDNT_PAUSE}], "isError": True}


def test_an_error_result_is_given_as_an_error(tmp_path: Path) -> None:
    failed = p.CallResult(content="The wait was cancelled.", is_error=True)
    server = _server(tmp_path, resumed=Resumed("wait", {"for": "1m"}, failed))
    assert _call(server, "wait", {"for": "1m"})["isError"] is True


@pytest.mark.parametrize(
    ("name", "arguments"), [("wait", {"for": "2m"}), ("wait-until", {"until": "2026-12-12T09:00Z"})]
)
def test_a_call_that_isnt_the_resumed_one_couldnt_pause(
    tmp_path: Path, name: str, arguments: dict[str, object]
) -> None:
    server = _server(tmp_path, resumed=Resumed("wait", {"for": "1m"}, RESULT))
    assert _call(server, name, arguments) == {
        "content": [{"type": "text", "text": COULDNT_PAUSE}],
        "isError": True,
    }
    assert read_notes(tmp_path / "notes.jsonl") == [
        {"kind": "couldnt-pause", "tool": name, "input": arguments}
    ]


def test_a_live_valid_call_is_answered_at_once_and_noted(tmp_path: Path) -> None:
    server = _server(tmp_path)
    assert _call(server, "wait", {"for": "5m"})["content"][0]["text"] == COULDNT_PAUSE
    assert read_notes(tmp_path / "notes.jsonl") == [
        {"kind": "couldnt-pause", "tool": "wait", "input": {"for": "5m"}}
    ]


@pytest.mark.parametrize(
    ("name", "arguments", "says"),
    [
        ("wait", {"for": "soon"}, "for"),
        ("wait", {}, "for"),
        ("wait-until", {"until": "2026-12-12T09:00"}, "until"),
    ],
)
def test_a_malformed_call_gets_the_sdks_error_and_isnt_noted(
    tmp_path: Path, name: str, arguments: dict[str, object], says: str
) -> None:
    server = _server(tmp_path, resumed=Resumed("wait", {"for": "1m"}, RESULT))
    answer = _call(server, name, arguments)
    assert answer["isError"] is True
    assert says in answer["content"][0]["text"]
    assert answer["content"][0]["text"] != COULDNT_PAUSE
    assert read_notes(tmp_path / "notes.jsonl") == []
    # The resumed call is still waiting for its answer.
    assert _call(server, "wait", {"for": "1m"})["isError"] is False


def test_notes_skip_a_line_cut_short(tmp_path: Path) -> None:
    path = tmp_path / "notes.jsonl"
    path.write_bytes(b'{"kind": "couldnt-pause", "tool": "wait", "input": {}}\n{"kind": "cou')
    assert read_notes(path) == [{"kind": "couldnt-pause", "tool": "wait", "input": {}}]
    assert read_notes(tmp_path / "missing") == []
