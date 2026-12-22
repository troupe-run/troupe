"""troupe's Delete and Move, and the step tools Steps, Output and Finish, as an MCP server Claude
Code can call (spec: claude-code-effects, "Delete and move effects are troupe's own tools";
declared-effects design D8; spec: step-tools, agent-step-tools design D6; step-exits design D3).

Claude Code has no tool for deleting or moving a file, only its shell, and a shell rule matches a
command's text, not the paths it touches. So when an actor declares delete or move, the runner
offers troupe's own tools through this server, and each call is carried out by the plugin SDK's
tools, checked against the declaration exactly as in troupe's own runners.

Usage: ``python -m troupe_runner_claude_code.effects_server <config.json>``, as Claude Code starts
it from the MCP config the runner writes. The config, in the runner's private directory, holds the
run id, the workspace, the scratch directory, the effects, the tools to offer and the event limit,
so nothing from config is on a command line. With the step tools it also holds the actor's
outputs, run start's zone and the outputs file: after each Output call that sets a value, the
server rewrites that file, atomically, with every output set, and the runner reads it into its
result. The server speaks MCP's stdio transport: one JSON-RPC 2.0 message per line. Standard
library only.

When run start offered pausing tools (claude-code-resume design D3), the server lists them too.
Claude Code reaches the server with a pausing call only when the runner's hook didn't defer it:
the call troupe is carrying on, which gets the paused call's result, once; a malformed call, which
gets the SDK's error result; or a valid call the hook couldn't defer, which gets an error saying
the run couldn't pause, at once, never a wait. That last is noted in the notes file, which the
runner reports as a warning.
"""

import json
import os
import sys
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.declaration import Declaration
from troupe_plugin_sdk.effects import Effects
from troupe_plugin_sdk.events import EventNumbering
from troupe_plugin_sdk.outputs import outputs_data, read_outputs
from troupe_plugin_sdk.tools import PauseStep, Tools
from troupe_runner_claude_code import __version__
from troupe_runner_claude_code.options import MCP_SERVER

PROTOCOL_VERSION = "2025-06-18"
"""The MCP version the server answers with when the client names none."""

METHOD_NOT_FOUND = p.JSONRPC_METHOD_NOT_FOUND
INVALID_PARAMS = p.JSONRPC_INVALID_PARAMS
PARSE_ERROR = p.JSONRPC_PARSE_ERROR

COULDNT_PAUSE = (
    "This call couldn't pause the run: Claude Code ran it instead of handing it to troupe, so "
    "troupe can't wait for it. It wasn't carried out. Carry on without it, or call it again on "
    "its own, as the only call of your answer."
)
"""The result of a valid pausing call that reached the server live (design D3)."""


@dataclass(frozen=True)
class Resumed:
    """The paused call a resumed run carries on, and the result troupe gave it."""

    tool: str
    input: Mapping[str, object]
    """Its inputs as written, as the hook recorded them."""
    result: p.CallResult

    def to_data(self) -> dict[str, object]:
        return {"tool": self.tool, "input": dict(self.input), "result": self.result.to_data()}


def write_config(
    path: Path,
    *,
    run_id: str,
    declaration: Declaration,
    tools: tuple[str, ...],
    event_max_bytes: int,
    outputs_file: Path | None = None,
    pausing: p.Pausing | None = None,
    resumed: Resumed | None = None,
    notes_file: Path | None = None,
    exit_file: Path | None = None,
) -> None:
    """Write the server's config for one run to ``path``. ``outputs_file``: where Output's values
    go, when the server offers it; ``exit_file``: where Finish's choice goes, when the step has
    exits (step-exits design D3). ``pausing``: run start's, whose tools the server lists too;
    ``resumed``: the call a resumed run carries on; ``notes_file``: where the server notes a
    pausing call that reached it (design D3). A run without pausing gets the config it had."""
    effects = declaration.effects
    data: dict[str, object] = {
        "runId": run_id,
        "workspace": str(declaration.workspace),
        "scratch": None if declaration.scratch is None else str(declaration.scratch),
        "effects": {
            "write": list(effects.write),
            "delete": list(effects.delete),
            "move": list(effects.move),
        },
        "tools": list(tools),
        "eventMaxBytes": event_max_bytes,
    }
    if declaration.outputs:
        data["outputs"] = outputs_data(declaration.outputs)
        data["zone"] = declaration.zone
        data["outputsFile"] = None if outputs_file is None else str(outputs_file)
    if declaration.exits:
        data["exits"] = list(declaration.exits)
        data["exitFile"] = None if exit_file is None else str(exit_file)
    if pausing is not None:
        data["pausing"] = pausing.to_data()
        data["resumed"] = None if resumed is None else resumed.to_data()
        data["notesFile"] = None if notes_file is None else str(notes_file)
    path.write_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8"))


class Server:
    """One run's server: the SDK's tools for its declaration, offering only ``tools``."""

    def __init__(self, config: Mapping[str, Any], stderr: BinaryIO | None = None) -> None:
        declared = config["effects"]
        scratch = config.get("scratch")
        self.tools = Tools(
            Path(config["workspace"]),
            Effects(
                write=tuple(declared["write"]),
                delete=tuple(declared["delete"]),
                move=tuple(declared["move"]),
            ),
            scratch=None if scratch is None else Path(scratch),
            outputs=read_outputs(config.get("outputs") or {}, field="outputs"),
            zone=config.get("zone"),
            step_tools="Steps" in config["tools"],
            exits=tuple(config.get("exits") or ()),
            pausing=None
            if config.get("pausing") is None
            else p.Pausing.from_data(config["pausing"]),
        )
        pausing = self.tools.pausing
        self.offered = tuple(config["tools"]) + (
            () if pausing is None else tuple(tool.name for tool in pausing.tools)
        )
        resumed = config.get("resumed")
        self.resumed: dict[str, Any] | None = resumed
        """The call being carried on, until it's answered: then None."""
        notes = config.get("notesFile")
        self.notes_file = None if notes is None else Path(notes)
        outputs_file = config.get("outputsFile")
        self.outputs_file = None if outputs_file is None else Path(outputs_file)
        exit_file = config.get("exitFile")
        self.exit_file = None if exit_file is None else Path(exit_file)
        self.stderr = stderr if stderr is not None else sys.stderr.buffer
        # The server's events go nowhere: Claude Code gets only each call's result. A lone
        # surrogate replaced in a call's input is noted on standard error; the run records it from
        # Claude Code's own output, which carries the same input (host-robustness design D3b).
        self.numbering = EventNumbering(
            config["runId"], int(config["eventMaxBytes"]), send_context=self._note
        )
        self.calls = 0

    def _note(self, event: p.ContextEvent) -> None:
        self.stderr.write(f"troupe effects server: {event.message}\n".encode())
        self.stderr.flush()

    def answer(self, message: Mapping[str, Any]) -> dict[str, Any] | None:
        """The response to ``message``, or None for a notification."""
        method, id_ = message.get("method"), message.get("id")
        if "id" not in message:
            return None  # notifications/initialized and the like: nothing to answer
        params = message.get("params") or {}
        if method == "initialize":
            requested = params.get("protocolVersion") if isinstance(params, dict) else None
            return _ok(
                id_,
                {
                    "protocolVersion": requested
                    if isinstance(requested, str)
                    else PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": MCP_SERVER, "version": __version__},
                },
            )
        if method == "ping":
            return _ok(id_, {})
        if method == "tools/list":
            listed = [
                {"name": d.name, "description": d.description, "inputSchema": d.input_schema}
                for d in self.tools.offered()
                if d.name in self.offered
            ]
            return _ok(id_, {"tools": listed})
        if method == "tools/call":
            return self._call(id_, params)
        return _error(id_, METHOD_NOT_FOUND, f"There's no method {method!r}.")

    def _call(self, id_: object, params: object) -> dict[str, Any]:
        if not isinstance(params, dict) or not isinstance(params.get("name"), str):
            return _error(id_, INVALID_PARAMS, "tools/call needs a tool's name.")
        name = params["name"]
        if name not in self.offered:
            text = f"There's no tool named {name!r} here. The tools are {', '.join(self.offered)}."
            return _ok(id_, {"content": [{"type": "text", "text": text}], "isError": True})
        self.calls += 1
        arguments = params.get("arguments", {})
        if self.tools.pauses(name):
            return self._pausing_call(id_, name, arguments)
        step = self.tools.run(f"mcp-{self.calls}", name, arguments, self.numbering)
        if name == "Output" and not step.is_error and self.outputs_file is not None:
            write_outputs(self.outputs_file, self.tools.outputs_data() or {})
        if name == "Finish" and not step.is_error and self.exit_file is not None:
            write_outputs(self.exit_file, self.tools.exit_data() or {})
        return _ok(
            id_, {"content": [{"type": "text", "text": step.output}], "isError": step.is_error}
        )

    def _pausing_call(self, id_: object, name: str, arguments: object) -> dict[str, Any]:
        """A pausing tool's call, which the hook didn't defer (design D3)."""
        given: Mapping[str, object] | str = arguments if isinstance(arguments, dict | str) else {}
        step = self.tools.call(f"mcp-{self.calls}", name, given, self.numbering)
        if not isinstance(step, PauseStep):  # malformed: the SDK's error, as any runner gives
            return _ok(
                id_, {"content": [{"type": "text", "text": step.output}], "isError": step.is_error}
            )
        resumed = self.resumed
        if resumed is not None and resumed["tool"] == name and resumed["input"] == step.pause.input:
            self.resumed = None  # answered once: a second such call is a new one
            result = resumed["result"]
            return _ok(
                id_,
                {
                    "content": [{"type": "text", "text": result["content"]}],
                    "isError": result["isError"],
                },
            )
        self._note_call("couldnt-pause", name, step.pause.input)
        return _ok(id_, {"content": [{"type": "text", "text": COULDNT_PAUSE}], "isError": True})

    def _note_call(self, kind: str, name: str, given: object) -> None:
        """Note a pausing call that reached the server, for the runner's warning."""
        if self.notes_file is None:
            return
        line = json.dumps({"kind": kind, "tool": name, "input": given}, ensure_ascii=False)
        with self.notes_file.open("ab") as notes:
            notes.write(line.encode("utf-8", "replace") + b"\n")


def read_notes(path: Path) -> list[dict[str, Any]]:
    """The pausing calls the server noted in ``path``: none when it noted none. A line that
    isn't an object (a write cut short) is skipped."""
    try:
        text = path.read_bytes().decode("utf-8", "replace")
    except OSError:
        return []
    found = []
    for line in text.splitlines():
        try:
            note = json.loads(line)
        except ValueError:
            continue
        if isinstance(note, dict):
            found.append(note)
    return found


def write_outputs(path: Path, outputs: Mapping[str, object]) -> None:
    """Replace ``path`` with ``outputs`` as JSON, never leaving it half written."""
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".outputs-")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(json.dumps(outputs, ensure_ascii=False).encode("utf-8"))
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def read_written_exit(path: Path) -> dict[str, str] | None:
    """The exit Finish last chose, as the server wrote it to ``path``: ``{exit, reason}``, or None
    when it chose none, or the file isn't one (troupe then reads the run as choosing none)."""
    try:
        data = json.loads(path.read_bytes())
    except OSError, ValueError:
        return None
    if not isinstance(data, dict) or set(data) != {"exit", "reason"}:
        return None
    if not all(isinstance(value, str) for value in data.values()):
        return None
    return {"exit": data["exit"], "reason": data["reason"]}


def read_written_outputs(path: Path) -> dict[str, object] | None:
    """The outputs the server wrote to ``path``: None when it wrote none, or the file isn't an
    object (troupe's end-of-run check then reports a required output as missing)."""
    try:
        data = json.loads(path.read_bytes())
    except OSError, ValueError:
        return None
    return data if isinstance(data, dict) and data else None


def _ok(id_: object, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": id_, "result": result}


def _error(id_: object, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


def serve(config: Mapping[str, Any], stdin: BinaryIO, stdout: BinaryIO) -> None:
    """Answer each message on ``stdin`` until it closes."""
    server = Server(config)
    for line in stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except ValueError:
            reply: dict[str, Any] | None = _error(None, PARSE_ERROR, "That line isn't JSON.")
        else:
            reply = server.answer(message) if isinstance(message, dict) else None
        if reply is not None:
            line, _ = p.encode_line(reply)  # a lone surrogate as U+FFFD, never a failed write
            stdout.write(line)
            stdout.flush()


def main() -> None:
    if len(sys.argv) != 2:
        sys.stderr.write("usage: python -m troupe_runner_claude_code.effects_server <config>\n")
        raise SystemExit(2)
    config = json.loads(Path(sys.argv[1]).read_bytes())
    serve(config, sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    main()
