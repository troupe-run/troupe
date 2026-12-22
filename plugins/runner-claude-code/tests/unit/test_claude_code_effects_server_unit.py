"""Declaring a delete effect builds Claude Code's command line with an MCP config naming troupe's
effects server, passed with --strict-mcp-config, and allows its Delete tool in the settings
(spec: claude-code-effects, "Delete and move effects are troupe's own tools"; declared-effects
design D8).

Its tests that start a process, open a socket or use a git theatre are in
integration/test_claude_code_effects_server.py."""

import io
import json
import sys
from pathlib import Path, PurePosixPath
from typing import Any

from troupe_plugin_sdk import values
from troupe_plugin_sdk.declaration import Declaration
from troupe_plugin_sdk.effects import Effects
from troupe_plugin_sdk.outputs import Output
from troupe_runner_claude_code.command import build
from troupe_runner_claude_code.effects_server import (
    Server,
    read_written_exit,
    read_written_outputs,
    write_config,
)
from troupe_runner_claude_code.options import parse_options
from troupe_runner_claude_code.permissions import ClaudeCodePermissions


def test_declaring_delete_gives_claude_an_mcp_config_naming_the_server(tmp_path: Path) -> None:
    options = parse_options({})
    declaration = Declaration(
        Effects(delete=("drafts/**",)), PurePosixPath("/w/t"), PurePosixPath("/s")
    )
    rules = ClaudeCodePermissions(options).translate(declaration)
    server = [sys.executable, "-m", "troupe_runner_claude_code.effects_server", "/p/effects.json"]
    argv = build(Path("/c/claude"), options, "d", None, tmp_path, {}, rules, server).argv
    config = json.loads((tmp_path / "mcp.json").read_text(encoding="utf-8"))
    assert argv[argv.index("--mcp-config") + 1] == str(tmp_path / "mcp.json")
    assert "--strict-mcp-config" in argv
    assert config == {
        "mcpServers": {"troupe": {"type": "stdio", "command": server[0], "args": server[1:]}}
    }
    settings = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert "mcp__troupe__Delete" in settings["permissions"]["allow"]


# The step tools (spec: step-tools; agent-step-tools design D6)


def _server(tmp_path: Path, tools: tuple[str, ...], outputs: bool = True) -> Server:
    workspace = tmp_path / "w"
    workspace.mkdir()
    declaration = Declaration(
        Effects(),
        workspace,
        None,
        {"pr": Output(values.Number())} if outputs else {},
        "Australia/Sydney" if outputs else None,
    )
    config = tmp_path / "effects.json"
    write_config(
        config,
        run_id="0f8fad5b-d9cb-469f-a165-70867728950e",
        declaration=declaration,
        tools=tools,
        event_max_bytes=65536,
        outputs_file=tmp_path / "outputs.json",
    )
    return Server(json.loads(config.read_bytes()), stderr=io.BytesIO())


def _call(server: Server, name: str, arguments: dict[str, object]) -> dict[str, Any]:
    answer = server.answer(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }
    )
    assert answer is not None
    result: dict[str, Any] = answer["result"]
    return result


def test_the_server_lists_steps_and_output_with_the_sdks_definitions(tmp_path: Path) -> None:
    server = _server(tmp_path, ("Steps", "Output"))
    answer = server.answer({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert answer is not None
    listed = answer["result"]["tools"]
    assert [tool["name"] for tool in listed] == ["Steps", "Output"]
    assert "pr (number, required)" in listed[1]["description"]


def test_an_output_set_is_written_to_the_outputs_file_and_the_last_value_wins(
    tmp_path: Path,
) -> None:
    server = _server(tmp_path, ("Steps", "Output"))
    assert _call(server, "Output", {"name": "pr", "value": 12})["isError"] is False
    assert read_written_outputs(tmp_path / "outputs.json") == {
        "pr": {"type": "number", "value": 12}
    }
    assert _call(server, "Output", {"name": "pr", "value": 13})["isError"] is False
    assert _call(server, "Output", {"name": "pr", "value": "x"})["isError"] is True
    assert read_written_outputs(tmp_path / "outputs.json") == {
        "pr": {"type": "number", "value": 13}
    }


def test_a_refused_output_writes_no_file(tmp_path: Path) -> None:
    server = _server(tmp_path, ("Steps", "Output"))
    result = _call(server, "Output", {"name": "pr", "value": "twelve"})
    assert result["isError"] is True
    assert "pr wasn't set" in result["content"][0]["text"]
    assert read_written_outputs(tmp_path / "outputs.json") is None


def test_steps_in_a_first_step_says_there_are_none(tmp_path: Path) -> None:
    server = _server(tmp_path, ("Steps",), outputs=False)
    result = _call(server, "Steps", {})
    assert result == {
        "content": [
            {"type": "text", "text": "There are no earlier steps: this is the performance's first."}
        ],
        "isError": False,
    }


# Finish (step-exits design D3)

EXITS = ("done", "reject")


def _finish_config(tmp_path: Path, exits: tuple[str, ...] = EXITS) -> dict[str, Any]:
    workspace = tmp_path / "w"
    workspace.mkdir(parents=True)
    declaration = Declaration(Effects(), workspace, None, exits=exits)
    config = tmp_path / "effects.json"
    write_config(
        config,
        run_id="0f8fad5b-d9cb-469f-a165-70867728950e",
        declaration=declaration,
        tools=("Steps", "Finish") if exits else ("Steps",),
        event_max_bytes=65536,
        outputs_file=tmp_path / "outputs.json",
        exit_file=tmp_path / "exit.json",
    )
    data: dict[str, Any] = json.loads(config.read_bytes())
    return data


def test_write_config_names_the_exits_and_the_exit_file_only_for_a_step_with_exits(
    tmp_path: Path,
) -> None:
    # step-exits design D3: the server learns the step's exits, and where Finish's choice goes.
    config = _finish_config(tmp_path / "some")
    assert config["exits"] == ["done", "reject"]
    assert config["exitFile"] == str(tmp_path / "some" / "exit.json")
    config = _finish_config(tmp_path / "none", exits=())
    assert "exits" not in config
    assert "exitFile" not in config


def test_the_server_lists_finish_with_the_steps_exits(tmp_path: Path) -> None:
    # step-exits design D3: Finish's exit is one of the step's exits.
    server = Server(_finish_config(tmp_path), stderr=io.BytesIO())
    answer = server.answer({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert answer is not None
    listed = answer["result"]["tools"]
    assert [tool["name"] for tool in listed] == ["Steps", "Finish"]
    assert listed[1]["inputSchema"]["properties"]["exit"]["enum"] == ["done", "reject"]


def test_a_finish_chosen_is_written_to_the_exit_file_and_the_last_valid_one_wins(
    tmp_path: Path,
) -> None:
    # step-exits design D3: each valid Finish writes exit.json; an invalid one leaves the last.
    server = Server(_finish_config(tmp_path), stderr=io.BytesIO())
    exit_file = tmp_path / "exit.json"
    first: dict[str, object] = {"exit": "reject", "reason": "The tests fail."}
    assert _call(server, "Finish", first)["isError"] is False
    assert read_written_exit(exit_file) == first
    second: dict[str, object] = {"exit": "done", "reason": "Fixed."}
    assert _call(server, "Finish", second)["isError"] is False
    assert _call(server, "Finish", {"exit": "merge", "reason": "No."})["isError"] is True
    assert _call(server, "Finish", {"exit": "reject", "reason": " "})["isError"] is True
    assert read_written_exit(exit_file) == second


def test_a_refused_finish_writes_no_exit_file(tmp_path: Path) -> None:
    # step-exits design D3: an exit the step lacks chooses nothing, so nothing is written.
    server = Server(_finish_config(tmp_path), stderr=io.BytesIO())
    result = _call(server, "Finish", {"exit": "merge", "reason": "Looks good."})
    assert result["isError"] is True
    assert "no exit 'merge'" in result["content"][0]["text"]
    assert not (tmp_path / "exit.json").exists()
    assert read_written_exit(tmp_path / "exit.json") is None
