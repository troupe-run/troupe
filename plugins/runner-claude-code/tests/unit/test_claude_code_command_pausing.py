"""The command line, settings and hook config of a part that can pause (spec: claude-code-pausing,
"A pausing call is deferred by the runner's own hook"; claude-code-resume design D1, D5)."""

import json
import re
import sys
from pathlib import Path, PurePosixPath

import pytest

from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.declaration import Declaration
from troupe_plugin_sdk.effects import Effects
from troupe_runner_claude_code.command import (
    HOOK_CONFIG,
    PAUSE_FILE,
    Launch,
    Pausable,
    build,
    pause_matcher,
)
from troupe_runner_claude_code.options import parse_options
from troupe_runner_claude_code.pause_hook import PauseConfig, read_config
from troupe_runner_claude_code.permissions import ClaudeCodePermissions

CLAUDE = Path("/opt/claude/bin/claude")
SESSION = "5b0c6f1e-2f4a-4c1d-9a3e-7d6b8e9f0a12"


def _tool(name: str, value: dict[str, object]) -> p.PausingTool:
    return p.PausingTool.from_data(
        {
            "name": name,
            "description": f"The {name} tool.",
            "inputs": {"x": {"description": "x", "required": True, "value": value}},
        }
    )


WAIT = _tool("wait", {"type": "duration"})
WAIT_UNTIL = _tool("wait-until", {"type": "datetime", "offset": "required"})


def _pausing(tmp_path: Path, *tools: p.PausingTool) -> p.Pausing:
    return p.Pausing(tools=list(tools or (WAIT, WAIT_UNTIL)), conversation=str(tmp_path / "c"))


def _build(private: Path, pausable: Pausable | None, direction: str = "say hi") -> Launch:
    options = parse_options({})
    declaration = Declaration(Effects(), PurePosixPath("/w/t"), PurePosixPath("/s/run"))
    rules = ClaudeCodePermissions(options).translate(declaration, step_tools=True)
    server = [sys.executable, "-m", "troupe_runner_claude_code.effects_server", "c.json"]
    return build(CLAUDE, options, direction, None, private, {}, rules, server, pausable=pausable)


def _settings(launch: Launch) -> dict[str, object]:
    path = launch.argv[launch.argv.index("--settings") + 1]
    settings: dict[str, object] = json.loads(Path(path).read_text(encoding="utf-8"))
    return settings


def _first(tmp_path: Path, private: Path | None = None) -> tuple[Launch, Pausable]:
    pausable = Pausable(_pausing(tmp_path), SESSION, sys.executable)
    return _build(private or tmp_path, pausable), pausable


def test_without_pausing_no_session_is_kept_and_no_hook_is_set(tmp_path: Path) -> None:
    launch = _build(tmp_path, None)
    assert "--no-session-persistence" in launch.argv
    assert "--session-id" not in launch.argv
    assert "--resume" not in launch.argv
    settings = _settings(launch)
    assert "hooks" not in settings
    assert "disableAllHooks" not in settings
    assert not (tmp_path / HOOK_CONFIG).exists()


def test_the_first_part_keeps_its_session_under_the_chosen_id(tmp_path: Path) -> None:
    launch, _ = _first(tmp_path)
    assert "--no-session-persistence" not in launch.argv
    at = launch.argv.index("--session-id")
    assert launch.argv[at + 1] == SESSION
    # In the place --no-session-persistence had, so every other flag keeps its order.
    assert at == 5
    assert "--resume" not in launch.argv
    assert launch.stdin == b"say hi"


def test_the_hook_runs_in_exec_form_for_exactly_the_pausing_tools(tmp_path: Path) -> None:
    launch, _ = _first(tmp_path)
    settings = _settings(launch)
    assert settings["disableAllHooks"] is False
    assert settings["hooks"] == {
        "PreToolUse": [
            {
                "matcher": "^mcp__troupe__(wait|wait-until)$",
                "hooks": [
                    {
                        "type": "command",
                        "command": sys.executable,
                        "args": [
                            "-m",
                            "troupe_runner_claude_code.pause_hook",
                            str(tmp_path / HOOK_CONFIG),
                        ],
                    }
                ],
            }
        ]
    }


def test_each_pausing_tool_gets_an_allow_rule_and_nothing_else_changes(tmp_path: Path) -> None:
    launch, _ = _first(tmp_path)
    (tmp_path / "plain").mkdir()
    permissions = _settings(launch)["permissions"]
    assert isinstance(permissions, dict)
    without = _settings(_build(tmp_path / "plain", None))["permissions"]
    assert isinstance(without, dict)
    assert permissions["allow"] == [
        *without["allow"],
        "mcp__troupe__wait",
        "mcp__troupe__wait-until",
    ]
    assert permissions["deny"] == without["deny"]


def test_the_hook_config_names_the_pausing_tools_and_the_pause_file(tmp_path: Path) -> None:
    _, pausable = _first(tmp_path)
    assert read_config(tmp_path / HOOK_CONFIG) == PauseConfig(
        pausable.pausing, tmp_path / PAUSE_FILE, None
    )


def test_a_private_directory_with_a_space_reaches_the_hook_as_one_argument(tmp_path: Path) -> None:
    private = tmp_path / "a b"
    private.mkdir()
    launch, _ = _first(tmp_path, private)
    hooks = _settings(launch)["hooks"]
    assert isinstance(hooks, dict)
    args = hooks["PreToolUse"][0]["hooks"][0]["args"]
    assert args[-1] == str(private / HOOK_CONFIG)
    assert read_config(Path(args[-1])).pause_file == private / PAUSE_FILE


def test_a_resumed_part_resumes_its_session_file_with_nothing_on_stdin(tmp_path: Path) -> None:
    session = tmp_path / "session" / f"{SESSION}.jsonl"
    pausable = Pausable(_pausing(tmp_path), SESSION, sys.executable, session, "toolu_wait")
    launch = _build(tmp_path, pausable)
    at = launch.argv.index("--resume")
    assert (at, launch.argv[at + 1]) == (5, str(session))
    assert "--session-id" not in launch.argv
    assert "--no-session-persistence" not in launch.argv
    assert launch.stdin == b""
    assert read_config(tmp_path / HOOK_CONFIG).resumed_call_id == "toolu_wait"


def test_a_resumed_part_keeps_every_other_flag_of_the_first(tmp_path: Path) -> None:
    (tmp_path / "1").mkdir()
    (tmp_path / "2").mkdir()
    first, _ = _first(tmp_path, tmp_path / "1")
    session = tmp_path / "s.jsonl"
    resumed = _build(
        tmp_path / "2", Pausable(_pausing(tmp_path), SESSION, sys.executable, session, "toolu_w")
    )

    def rest(argv: list[str], flag: str) -> list[str]:
        at = argv.index(flag)
        kept = argv[:at] + argv[at + 2 :]
        return [
            a.replace(str(tmp_path / "1"), "<p>").replace(str(tmp_path / "2"), "<p>") for a in kept
        ]

    assert rest(resumed.argv, "--resume") == rest(first.argv, "--session-id")


@pytest.mark.parametrize(
    ("names", "matches", "misses"),
    [
        (
            ["wait"],
            ["mcp__troupe__wait"],
            ["mcp__troupe__wait-until", "mcp__troupe__waits", "wait"],
        ),
        (
            ["wait", "wait-until"],
            ["mcp__troupe__wait", "mcp__troupe__wait-until"],
            ["mcp__troupe__Delete", "mcp__other__wait", "xmcp__troupe__wait"],
        ),
    ],
)
def test_the_matcher_matches_exactly_the_offered_tools(
    tmp_path: Path, names: list[str], matches: list[str], misses: list[str]
) -> None:
    tools = [_tool(name, {"type": "duration"}) for name in names]
    pattern = re.compile(pause_matcher(_pausing(tmp_path, *tools)))
    assert all(pattern.search(name) for name in matches)
    assert not any(pattern.search(name) for name in misses)
