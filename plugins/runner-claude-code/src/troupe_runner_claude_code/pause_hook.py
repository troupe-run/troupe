"""The runner's PreToolUse hook, which defers a pausing tool's call so Claude Code ends the part
with the call pending (spec: claude-code-pausing, "A pausing call is deferred by the runner's own
hook"; claude-code-resume design D1, D2).

Claude Code runs it, for each call to an offered pausing tool, from the hook the runner puts in its
own settings file, in exec form: ``<python> -m troupe_runner_claude_code.pause_hook <pause.json>``,
so no shell parses anything on any platform. It reads the PreToolUse input on standard input and
decides:

1. the call troupe is carrying on (``resumedCallId``): no decision, so Claude Code's allow rule
   runs it and the MCP server answers it with the paused call's result;
2. a malformed call, which the plugin SDK refuses: no decision, so the call reaches the MCP server,
   which answers with the SDK's error result naming the input, and the run goes on;
3. another pausing call while this part already holds one: ``deny``, with the SDK's one-pause-per-
   turn text as the reason, which Claude Code gives the model as the call's error;
4. otherwise: it records the call to the pause file, created exclusively, and answers ``defer``.

It never waits and never starts anything. If it fails, it exits 1 with the reason on standard error;
Claude Code then runs the call, and the MCP server answers that the run couldn't pause.

Standard library and the plugin SDK only.
"""

import json
import os
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO

from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.events import EventNumbering
from troupe_plugin_sdk.tools import ONE_PAUSE_PER_TURN, PauseStep, Tools
from troupe_runner_claude_code.options import MCP_SERVER

PREFIX = f"mcp__{MCP_SERVER}__"
"""What Claude Code puts before the name of a tool of the runner's MCP server."""

_RUN_ID = "00000000-0000-4000-8000-000000000000"
"""The run id the hook's own numbering uses: its events go nowhere, so the id is never seen."""

_EVENT_MAX_BYTES = 1_048_576
"""The hook's numbering's event limit: its events go nowhere, so only the call's check matters."""


class HookError(Exception):
    """Something the hook can't decide from: its config or its input."""


@dataclass(frozen=True)
class PauseConfig:
    """What the runner tells its hook for one part of a run."""

    pausing: p.Pausing
    pause_file: Path
    resumed_call_id: str | None = None

    def to_data(self) -> dict[str, object]:
        return {
            "pausing": self.pausing.to_data(),
            "pauseFile": str(self.pause_file),
            "resumedCallId": self.resumed_call_id,
        }

    @classmethod
    def from_data(cls, data: object) -> PauseConfig:
        if not isinstance(data, dict) or set(data) != {"pausing", "pauseFile", "resumedCallId"}:
            raise HookError("the hook's config needs exactly pausing, pauseFile and resumedCallId")
        pause_file, resumed = data["pauseFile"], data["resumedCallId"]
        if not isinstance(pause_file, str) or not pause_file:
            raise HookError("the hook's config's pauseFile isn't a path")
        if resumed is not None and (not isinstance(resumed, str) or not resumed):
            raise HookError("the hook's config's resumedCallId isn't a call id")
        try:
            pausing = p.Pausing.from_data(data["pausing"])
        except p.ProtocolError as error:
            raise HookError(f"the hook's config's pausing: {error}") from error
        return cls(pausing, Path(pause_file), resumed)


def write_config(path: Path, config: PauseConfig) -> None:
    """Write the hook's config for one part to ``path``."""
    path.write_bytes(json.dumps(config.to_data(), ensure_ascii=False).encode("utf-8"))


def read_config(path: Path) -> PauseConfig:
    try:
        data = p.loads_strict(path.read_bytes())
    except OSError as error:
        raise HookError(f"the hook's config {path} can't be read: {error}") from error
    except p.ProtocolError as error:
        raise HookError(f"the hook's config {path} isn't JSON: {error}") from error
    return PauseConfig.from_data(data)


@dataclass(frozen=True)
class PauseRecord:
    """The call the hook deferred, as the runner reads it once Claude Code has ended."""

    call_id: str
    tool: str
    """The pausing tool's name, as troupe offered it: ``wait``, not ``mcp__troupe__wait``."""
    input: dict[str, object]
    """Each input as written, a string or a number, already checked: a ``PauseCall``'s input."""
    transcript_path: str
    """Where Claude Code keeps the part's session, as its hook input said."""
    session_id: str

    def to_data(self) -> dict[str, object]:
        return {
            "callId": self.call_id,
            "tool": self.tool,
            "input": self.input,
            "transcriptPath": self.transcript_path,
            "sessionId": self.session_id,
        }

    @classmethod
    def from_data(cls, data: object) -> PauseRecord:
        fields = {"callId", "tool", "input", "transcriptPath", "sessionId"}
        if not isinstance(data, dict) or set(data) != fields:
            raise HookError(f"a pause record needs exactly {', '.join(sorted(fields))}")
        call_id, tool, given = data["callId"], data["tool"], data["input"]
        transcript, session = data["transcriptPath"], data["sessionId"]
        if not all(isinstance(text, str) and text for text in (call_id, tool, transcript, session)):
            raise HookError("a pause record's callId, tool, transcriptPath and sessionId are text")
        if not isinstance(given, dict):
            raise HookError("a pause record's input is an object")
        return cls(call_id, tool, given, transcript, session)


def read_pause(path: Path) -> PauseRecord | None:
    """The call the hook deferred in this part, or None when it deferred none."""
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as error:
        raise HookError(f"the pause record {path} can't be read: {error}") from error
    try:
        return PauseRecord.from_data(p.loads_strict(raw))
    except p.ProtocolError as error:
        raise HookError(f"the pause record {path} isn't JSON: {error}") from error


def _record_exclusively(path: Path, record: PauseRecord) -> bool:
    """Create ``path`` holding ``record``, or return False when it already exists: two calls in one
    turn may be checked at once, and only the first to create it pauses."""
    data = json.dumps(record.to_data(), ensure_ascii=False).encode("utf-8")
    try:
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(handle, "wb") as file:
        file.write(data)
    return True


def _text(hook_input: Mapping[str, Any], key: str) -> str:
    value = hook_input.get(key)
    if not isinstance(value, str) or not value:
        raise HookError(f"the PreToolUse input has no {key}")
    return value


def _decision(kind: str, reason: str | None = None) -> dict[str, object]:
    output: dict[str, object] = {"hookEventName": "PreToolUse", "permissionDecision": kind}
    if reason is not None:
        output["permissionDecisionReason"] = reason
    return {"hookSpecificOutput": output}


def _utc_now() -> datetime:
    return datetime.now(UTC)


def decide(
    config: PauseConfig,
    hook_input: Mapping[str, Any],
    clock: Callable[[], datetime] = _utc_now,
) -> dict[str, object] | None:
    """What the hook answers for one PreToolUse input: a decision to print, or None for none."""
    name = _text(hook_input, "tool_name")
    call_id = _text(hook_input, "tool_use_id")
    tool = name.removeprefix(PREFIX)
    if not name.startswith(PREFIX) or tool not in {t.name for t in config.pausing.tools}:
        return None  # not a pausing tool the run offers: the hook's matcher shouldn't send it
    if call_id == config.resumed_call_id:
        return None
    arguments = hook_input.get("tool_input", {})
    if not isinstance(arguments, dict):
        return None  # malformed: the server answers it with the SDK's error result
    tools = Tools(Path.cwd(), pausing=config.pausing, clock=clock)
    numbering = EventNumbering(_RUN_ID, _EVENT_MAX_BYTES, send_context=lambda _: None)
    step = tools.call(call_id, tool, arguments, numbering)
    if not isinstance(step, PauseStep):
        return None
    record = PauseRecord(
        call_id=call_id,
        tool=tool,
        input=dict(step.pause.input),
        transcript_path=_text(hook_input, "transcript_path"),
        session_id=_text(hook_input, "session_id"),
    )
    if _record_exclusively(config.pause_file, record):
        return _decision("defer")
    held = _held_call(config.pause_file)
    if held == call_id:
        return _decision("defer")  # Claude Code asked again about the call it's deferring
    return _decision("deny", ONE_PAUSE_PER_TURN)


def _held_call(path: Path) -> str | None:
    try:
        held = read_pause(path)
    except HookError:
        return None  # being written by the other call's hook: it isn't this call
    return None if held is None else held.call_id


def run(argv: list[str], stdin: BinaryIO, stdout: BinaryIO, stderr: BinaryIO) -> int:
    """The hook's process: 0 with the decision (or nothing) on ``stdout``, 1 with the reason on
    ``stderr`` when it can't decide."""
    if len(argv) != 1:
        stderr.write(b"usage: python -m troupe_runner_claude_code.pause_hook <pause.json>\n")
        return 1
    try:
        config = read_config(Path(argv[0]))
        try:
            hook_input = p.loads_strict(stdin.read())
        except p.ProtocolError as error:
            raise HookError(f"the PreToolUse input isn't JSON: {error}") from error
        if not isinstance(hook_input, dict):
            raise HookError("the PreToolUse input isn't an object")
        decision = decide(config, hook_input)
    except (HookError, OSError) as error:
        stderr.write(f"troupe pause hook: {error}\n".encode("utf-8", "backslashreplace"))
        return 1
    if decision is not None:
        stdout.write(json.dumps(decision).encode("utf-8"))
    return 0


def main() -> None:
    sys.exit(run(sys.argv[1:], sys.stdin.buffer, sys.stdout.buffer, sys.stderr.buffer))


if __name__ == "__main__":
    main()


__all__ = [
    "PREFIX",
    "HookError",
    "PauseConfig",
    "PauseRecord",
    "decide",
    "read_config",
    "read_pause",
    "run",
    "write_config",
]
