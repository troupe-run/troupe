"""The Claude Code runner's process: the runner contract over standard input and output (design
D2, D7).

Threads turn troupe's lines and Claude Code's lines into items on one queue (each end of input is
an item too). The main thread is the only one that writes to standard output, so every state
change happens between two lines, never inside one. Before run/start is answered, everything that
can be refused is checked: the options, finding claude, and the private directory. After it,
Claude Code starts and every line it writes goes through the mapper.

The runner never exits while Claude Code is running, and it never invents a result.
"""

import contextlib
import json
import os
import queue
import shutil
import sys
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, NoReturn

from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.declaration import Declaration
from troupe_plugin_sdk.events import EventNumbering, ResumedNumbering
from troupe_plugin_sdk.process import exit_now
from troupe_runner_claude_code import NAME, __version__
from troupe_runner_claude_code.command import (
    ENGINE_ENVIRONMENT,
    PAUSE_FILE,
    Launch,
    Pausable,
    PrivateDirectoryError,
    build,
    make_private_directory,
    parse_version,
)
from troupe_runner_claude_code.defaults import (
    CLAUDE_EXIT_WAIT_SECONDS,
    CLAUDE_STOP_GRACE_SECONDS,
    CLAUDE_VERSION_TIMEOUT_SECONDS,
    MIN_PAUSING_VERSION,
)
from troupe_runner_claude_code.effects_server import (
    Resumed,
    read_notes,
    read_written_exit,
    read_written_outputs,
    write_config,
)
from troupe_runner_claude_code.mapping import (
    Event,
    Mapper,
    NotJsonError,
    Out,
    ResumedResult,
    Transcript,
    loads_strict,
)
from troupe_runner_claude_code.mapping import Pausing as MapPausing
from troupe_runner_claude_code.options import Options, OptionsError, parse_options
from troupe_runner_claude_code.pause_hook import HookError, PauseRecord, read_pause
from troupe_runner_claude_code.permissions import (
    ClaudeCodePermissions,
    EffectsRefusedError,
    Rules,
)
from troupe_runner_claude_code.processes import (
    Claude,
    claude_version,
    exit_code,
    find_claude,
    start,
)
from troupe_runner_claude_code.session import (
    Carried,
    ConversationError,
    read_carried,
    remove_session,
    restore,
    session_lines,
    write_carried,
)

PROTOCOL_VERSIONS = p.PROTOCOL_VERSIONS
INVALID_REQUEST = p.JSONRPC_INVALID_REQUEST
METHOD_NOT_FOUND = p.JSONRPC_METHOD_NOT_FOUND
INVALID_PARAMS = p.JSONRPC_INVALID_PARAMS
PARSE_ERROR = p.JSONRPC_PARSE_ERROR
REFUSED = p.JSONRPC_REFUSED
"""The contract's protocol versions and JSON-RPC error codes are the plugin SDK's (spec:
plugin-sdk; runner-sdk design D4). The event mapping still builds dicts; moving it onto the SDK's
types is a later change."""

NOTES_FILE = "notes.jsonl"
"""Where the MCP server notes a pausing call that reached it, in the private directory."""
EXIT_FILE = "exit.json"
"""Where the MCP server writes Finish's last choice, in the run's private directory."""

_TROUPE = "troupe"
_TROUPE_EOF = "troupe-eof"
_ENGINE = "engine"
_ENGINE_EOF = "engine-eof"


class _Exit(Exception):  # noqa: N818 - control flow, not an error
    def __init__(self, code: int) -> None:
        super().__init__(code)
        self.code = code


def _strip_line_ending(line: bytes) -> bytes:
    if line.endswith(b"\n"):
        line = line[:-1]
        if line.endswith(b"\r"):
            line = line[:-1]
    return line


def _outputs_reader(
    declaration: Declaration, path: Path
) -> Callable[[], dict[str, object] | None] | None:
    """Reads the outputs the MCP server wrote to ``path``, for an actor that declares outputs;
    None for one that declares none."""
    if not declaration.outputs:
        return None
    return lambda: read_written_outputs(path)


def _exit_reader(
    declaration: Declaration, path: Path
) -> Callable[[], dict[str, str] | None] | None:
    """Reads the exit the MCP server's Finish wrote to ``path``, for a step with exits; None for
    one with none (step-exits design D3)."""
    if not declaration.exits:
        return None
    return lambda: read_written_exit(path)


@dataclass(frozen=True)
class _StartRequest:
    """run/start's params, checked and translated before anything is started."""

    run_id: str
    direction: str
    workspace_text: str
    character: str | None
    limit: int
    options: Options
    asked: p.RunStartParams
    declaration: Declaration
    rules: Rules
    carried: Carried | None


def _translate_start(
    params: dict[str, Any],
    run_id: str,
    direction: str,
    workspace_text: str,
    character: str | None,
    limit: int,
    step_tools: bool,
) -> _StartRequest:
    """Translate run/start's options, declaration and conversation. Raises the errors the
    runner refuses the start with."""
    options = parse_options(params.get("options", {}))
    asked = p.RunStartParams.from_data(params)
    declaration = Declaration.from_run_start(asked)
    rules = ClaudeCodePermissions(options).translate(
        declaration, step_tools=step_tools, pausing=asked.pausing is not None
    )
    if asked.resume is not None and asked.pausing is None:
        raise p.ProtocolError(
            "run/start carries resume without pausing: a Claude Code run is carried on "
            "with the pausing tools it paused with."
        )
    carried = None if asked.resume is None else read_carried(asked.resume.conversation)
    return _StartRequest(
        run_id,
        direction,
        workspace_text,
        character,
        limit,
        options,
        asked,
        declaration,
        rules,
        carried,
    )


def _effects_server(request: _StartRequest, private: Path, outputs_file: Path) -> list[str] | None:
    """The troupe MCP server's command, when the run has effect tools or pausing tools; its
    config goes in the run's private directory."""
    pausing, resume, carried = request.asked.pausing, request.asked.resume, request.carried
    if not request.rules.mcp_tools and pausing is None:
        return None
    config = private / "effects.json"
    write_config(
        config,
        run_id=request.run_id,
        declaration=request.declaration,
        tools=request.rules.mcp_tools,
        event_max_bytes=request.limit,
        outputs_file=outputs_file,
        exit_file=private / EXIT_FILE,
        pausing=pausing,
        resumed=None
        if resume is None or carried is None
        else Resumed(resume.call.tool, carried.paused_input, resume.result),
        notes_file=private / NOTES_FILE,
    )
    return [sys.executable, "-m", "troupe_runner_claude_code.effects_server", str(config)]


class Runner:
    def __init__(self, stdin: BinaryIO, stdout: BinaryIO, stderr: BinaryIO) -> None:
        self._stdin = stdin
        self._stdout = stdout
        self._stderr = stderr
        self._inbox: queue.Queue[tuple[str, bytes]] = queue.Queue()
        self._stderr_lock = threading.Lock()
        self._initialized = False
        self._run_id: str | None = None
        self._numbering: EventNumbering | None = None
        """Numbers the run's events from run/start on (host-robustness design D3b)."""
        self._mapper: Mapper | None = None
        self._claude: Claude | None = None
        self._claude_status: int | None = None
        self._engine_done = False
        self._private: Path | None = None
        self._cancelled = False
        self._step_tools = False
        """Whether troupe offered step-tools, which this runner then accepts: its MCP server
        offers Steps, and Output when the actor declares outputs."""
        self._pausing: p.Pausing | None = None
        """run/start's pausing: the run keeps Claude Code's session (claude-code-resume D5)."""
        self._session_id: str | None = None
        self._held_pause: dict[str, Any] | None = None
        """A paused result, sent once Claude Code has ended and its session is kept."""

    # Output

    def _send(self, message: dict[str, Any]) -> None:
        line, replaced = p.encode_line(message)  # lone surrogates as U+FFFD (design D3b)
        if replaced:  # an event's were recorded when it was numbered; say so for the rest
            self._stderr.write(p.replaced_note("Claude Code", message, replaced))
            self._stderr.flush()
        self._stdout.write(line)
        self._stdout.flush()

    def _diagnose(self, text: str) -> None:
        with self._stderr_lock:
            self._stderr.write(f"claude-code runner: {text}\n".encode("utf-8", "backslashreplace"))
            self._stderr.flush()

    def _result(self, id_: object, result: dict[str, Any]) -> None:
        self._send({"jsonrpc": "2.0", "id": id_, "result": result})

    def _error(
        self,
        id_: object,
        rpc_code: int,
        code: str,
        problem: str,
        fix: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        data: dict[str, Any] = {"code": code, "problem": problem, "fix": fix}
        if details is not None:
            data["details"] = details
        self._send(
            {
                "jsonrpc": "2.0",
                "id": id_,
                "error": {"code": rpc_code, "message": problem, "data": data},
            }
        )

    def _send_context(self, event: p.ContextEvent) -> None:
        """A context event recording text Claude Code sent that wasn't Unicode (design D3b)."""
        self._send({"jsonrpc": "2.0", "method": "run/event", "params": event.to_data()})

    def _emit(self, outs: list[Out]) -> None:
        for out in outs:
            if isinstance(out, Transcript):
                params: dict[str, Any] = {"runId": self._run_id, "record": out.record}
                if out.encoding is not None:
                    params["encoding"] = out.encoding
                self._send({"jsonrpc": "2.0", "method": "run/transcript", "params": params})
            elif isinstance(out, ResumedResult):
                # The paused call's result, as troupe gave it, right after init (design D6).
                if not isinstance(self._numbering, ResumedNumbering):
                    raise RuntimeError("a resumed result in a run that wasn't resumed")
                resumed = self._numbering.tool_result().to_data()
                self._send({"jsonrpc": "2.0", "method": "run/event", "params": resumed})
            elif isinstance(out, Event):
                if self._numbering is None:
                    raise RuntimeError("an event before run/start")
                if out.event["type"] == "result" and self._pausing is not None:
                    self._send_notes()
                    if out.event["status"] == "paused":
                        # Sent once Claude Code has ended and the session is kept (design D5).
                        self._held_pause = out.event
                        continue
                event = self._numbering.numbered(out.event)
                self._send({"jsonrpc": "2.0", "method": "run/event", "params": event})

    def _send_event(self, event: dict[str, Any]) -> None:
        if self._numbering is None:
            raise RuntimeError("an event before run/start")
        numbered = self._numbering.numbered(event)
        self._send({"jsonrpc": "2.0", "method": "run/event", "params": numbered})

    # Pausing (claude-code-resume design D3 to D5)

    def _read_pause(self) -> PauseRecord | None:
        """The call the hook deferred in this part, if any. A pause record the runner can't read
        is none: the mapper then reports a deferred result as an error, never a pause."""
        if self._private is None:
            return None
        try:
            return read_pause(self._private / PAUSE_FILE)
        except HookError as error:
            self._diagnose(f"the pause record can't be read: {error}")
            return None

    def _send_notes(self) -> None:
        """A warning for each pausing call the MCP server answered as unable to pause."""
        if self._private is None:
            return
        for note in read_notes(self._private / NOTES_FILE):
            if note.get("kind") != "couldnt-pause":
                continue
            given = note.get("input")
            self._send_event(
                {
                    "type": "log",
                    "level": "warning",
                    "message": f"The agent's {note.get('tool')!s} call "
                    f"({json.dumps(given, ensure_ascii=False)}) reached troupe's MCP server "
                    "instead of pausing the run, so it was answered as not carried out: Claude "
                    "Code ran it rather than deferring it.",
                }
            )

    def _release_pause(self) -> None:
        """Keep the session in the conversation file, then send the held paused result. If the
        session can't be kept, the result is an error saying so: a pause troupe can't carry on
        isn't a pause."""
        event, self._held_pause = self._held_pause, None
        if event is None:
            return
        problem = self._keep_session()
        if problem is not None:
            event = {key: value for key, value in event.items() if key not in ("pause", "status")}
            event.update(
                {
                    "status": "error",
                    "reason": "other",
                    "message": "The run paused, but Claude Code's session couldn't be kept: "
                    + problem,
                }
            )
        self._send_event(event)

    def _keep_session(self) -> str | None:
        """Write the session the hook's record names to run/start's conversation file. Returns
        what went wrong, or None."""
        pausing, mapper = self._pausing, self._mapper
        record = self._read_pause()
        if pausing is None or mapper is None or record is None or self._session_id is None:
            return "the runner has no record of the paused call."
        path = Path(record.transcript_path)
        if path.name != f"{self._session_id}.jsonl" or not path.is_absolute():
            return (
                f"Claude Code named the session file {record.transcript_path!r}, which isn't "
                f"this run's session {self._session_id}."
            )
        try:
            lines = session_lines(path)
            write_carried(
                pausing.conversation,
                Carried(
                    self._session_id,
                    mapper.engine_version,
                    mapper.total_cost_usd or 0.0,
                    {"callId": record.call_id, "tool": record.tool, "input": dict(record.input)},
                    lines,
                ),
            )
        except (OSError, UnicodeDecodeError, ValueError, TypeError) as error:
            return f"{type(error).__name__}: {error}"
        return None

    # Input

    def _read_troupe(self) -> None:
        for line in iter(self._stdin.readline, b""):
            self._inbox.put((_TROUPE, line))
        self._inbox.put((_TROUPE_EOF, b""))

    def _read_engine(self, stream: BinaryIO) -> None:
        for line in iter(stream.readline, b""):
            self._inbox.put((_ENGINE, _strip_line_ending(line)))
        self._inbox.put((_ENGINE_EOF, b""))

    def _forward_stderr(self, stream: BinaryIO) -> None:
        while chunk := stream.read1(65536):  # type: ignore[attr-defined]
            with self._stderr_lock:
                self._stderr.write(chunk)
                self._stderr.flush()

    def _feed_stdin(self, stream: BinaryIO, data: bytes) -> None:
        with contextlib.suppress(OSError):  # Claude Code may exit without reading it all
            stream.write(data)
        with contextlib.suppress(OSError):
            stream.close()

    def _next(self, timeout: float | None = None) -> tuple[str, bytes] | None:
        try:
            return self._inbox.get(timeout=timeout)
        except queue.Empty:
            return None

    # troupe's messages

    def _handle(self, line: bytes) -> None:
        try:
            message = loads_strict(line.decode("utf-8"))
        except (UnicodeDecodeError, NotJsonError) as error:
            self._error(
                None,
                PARSE_ERROR,
                "runner.parse-error",
                f"The message isn't JSON: {error}",
                "Send JSON.",
            )
            return
        if (
            not isinstance(message, dict)
            or message.get("jsonrpc") != "2.0"
            or not isinstance(message.get("method"), str)
        ):
            self._error(
                None,
                INVALID_REQUEST,
                "runner.invalid-request",
                "Not a JSON-RPC 2.0 request.",
                "Send a JSON-RPC 2.0 request.",
            )
            return
        id_ = message.get("id")
        method = message["method"]
        params = message.get("params", {})
        if method == "initialize" and self._initialized:
            # The first handshake stands (spec: runner-protocol, "A second initialize is refused").
            problem, fix = p.already_initialized("Claude Code")
            self._error(id_, p.JSONRPC_REFUSED, p.ALREADY_INITIALIZED, problem, fix)
        elif method == "initialize":
            self._initialize(id_, params)
        elif not self._initialized:
            self._error(
                id_,
                INVALID_REQUEST,
                "runner.not-initialized",
                f"{method!r} came before initialize.",
                "Send initialize first.",
            )
        elif method == "run/start":
            self._start(id_, params)
        elif method == "run/cancel":
            self._result(id_, {})
            self._cancel()
        elif method == "shutdown":
            self._shutdown(id_)
        else:
            self._error(
                id_,
                METHOD_NOT_FOUND,
                "runner.unknown-method",
                f"The Claude Code runner doesn't know the method {method!r}.",
                "Use a method of the runner contract.",
            )

    def _initialize(self, id_: object, params: object) -> None:
        offered = params.get("protocolVersions") if isinstance(params, dict) else None
        if not isinstance(offered, list) or not any(v in PROTOCOL_VERSIONS for v in offered):
            self._error(
                id_,
                REFUSED,
                "runner.unsupported-version",
                f"The Claude Code runner supports protocol version(s) {list(PROTOCOL_VERSIONS)}, "
                f"none of which was offered ({offered!r}).",
                "Offer a protocol version this runner supports.",
                {"supportedVersions": list(PROTOCOL_VERSIONS)},
            )
            return
        self._initialized = True
        chosen = max(v for v in offered if v in PROTOCOL_VERSIONS)
        capabilities = params.get("capabilities") if isinstance(params, dict) else None
        # Steps and Output through its MCP server; and it pauses on a pausing call and carries
        # the run on from Claude Code's kept session (claude-code-resume design D9).
        accepted = [
            capability
            for capability in (p.STEP_TOOLS_CAPABILITY, p.RESUME_CAPABILITY)
            if isinstance(capabilities, list) and capability in capabilities
        ]
        self._step_tools = p.STEP_TOOLS_CAPABILITY in accepted
        self._result(
            id_,
            {
                "protocolVersion": chosen,
                "runner": {"name": NAME, "version": __version__},
                "capabilities": accepted,
            },
        )

    def _invalid_params(self, id_: object, problem: str) -> None:
        self._error(
            id_,
            INVALID_PARAMS,
            "runner.invalid-params",
            problem,
            "Send the run/start params the contract defines.",
        )

    def _can_pause(self, id_: object, claude: Path, workspace: Path) -> bool:
        """Whether ``claude`` is new enough to pause and carry a run on; if not, refuse run/start
        with ``claude-code.cannot-pause`` (claude-code-resume design D8)."""
        found = claude_version(
            claude,
            workspace,
            {**os.environ, **ENGINE_ENVIRONMENT},
            CLAUDE_VERSION_TIMEOUT_SECONDS,
            CLAUDE_STOP_GRACE_SECONDS,
        )
        version = parse_version(found)
        if version is not None and version >= MIN_PAUSING_VERSION:
            return True
        minimum = ".".join(str(part) for part in MIN_PAUSING_VERSION)
        if found is None:
            problem = (
                f"{claude} --version didn't answer (it failed, or took longer than "
                f"{CLAUDE_VERSION_TIMEOUT_SECONDS:g}s), so the runner can't tell whether this "
                "Claude Code can pause a run."
            )
        elif version is None:
            problem = (
                f"{claude} --version answered {found!r}, which isn't a version the runner can "
                "read, so it can't tell whether this Claude Code can pause a run."
            )
        else:
            problem = (
                f"This run can pause, and Claude Code {found} is older than {minimum}, the oldest "
                "version the runner pauses with."
            )
        self._error(
            id_,
            REFUSED,
            "claude-code.cannot-pause",
            problem,
            f"Update Claude Code to {minimum} or later (claude update), or perform the actor "
            "without pausing tools.",
            {"minimum": minimum} | ({} if found is None else {"found": found}),
        )
        return False

    def _start(self, id_: object, params: object) -> None:
        request = self._read_start(id_, params)
        if request is None:
            return
        found = self._find_claude(id_, request)
        if found is None:
            return
        claude, workspace, private = found
        self._private = private
        self._run_id = request.run_id
        pausing, resume, carried = request.asked.pausing, request.asked.resume, request.carried
        self._pausing = pausing
        self._numbering = (
            EventNumbering(request.run_id, request.limit, send_context=self._send_context)
            if resume is None
            else ResumedNumbering(
                request.run_id, request.limit, resume, send_context=self._send_context
            )
        )
        outputs_file = private / "outputs.json"
        pausable = self._pausable(request, private)
        self._mapper = Mapper(
            __version__,
            request.limit,
            outputs=_outputs_reader(request.declaration, outputs_file),
            exit_=_exit_reader(request.declaration, private / EXIT_FILE),
            pausing=None
            if pausing is None
            else MapPausing(
                frozenset(tool.name for tool in pausing.tools),
                self._read_pause,
                0.0 if carried is None else carried.cost_usd,
                None if resume is None else resume.call.call_id,
            ),
        )
        self._mapper.hold_warnings(request.rules.warnings)
        self._result(id_, {"runId": request.run_id})
        launch = build(
            claude,
            request.options,
            request.direction,
            request.character,
            private,
            dict(os.environ),
            request.rules,
            _effects_server(request, private, outputs_file),
            compact=request.asked.on_context_full == "compact",
            pausable=pausable,
        )
        self._mapper.hold_warnings(
            f"{name} was set in the runner's environment, and would have turned Claude Code's "
            "compaction off. The run's onContextFull is compact (from the actor or the compaction "
            f"policy), which this run follows, so Claude Code doesn't get {name}."
            for name in launch.overridden
        )
        self._launch(claude, workspace, launch, self._mapper)

    def _read_start(self, id_: object, params: object) -> _StartRequest | None:
        """run/start's params, or None once they've been refused."""
        if self._run_id is not None:
            self._error(
                id_,
                REFUSED,
                "runner.already-started",
                f"This runner process is already serving run {self._run_id}.",
                "Start a new runner process for each run.",
            )
            return None
        if not isinstance(params, dict):
            self._invalid_params(id_, "run/start's params aren't an object.")
            return None
        run_id, direction = params.get("runId"), params.get("direction")
        workspace_text, limits = params.get("workspace"), params.get("limits")
        character = params.get("character")
        limit = limits.get("eventMaxBytes") if isinstance(limits, dict) else None
        if not (
            isinstance(run_id, str)
            and isinstance(direction, str)
            and isinstance(workspace_text, str)
            and isinstance(limit, int)
            and not isinstance(limit, bool)
            and limit > 0
            and (character is None or isinstance(character, str))
        ):
            self._invalid_params(
                id_,
                "run/start needs a runId, a direction, a workspace and limits.eventMaxBytes, and a "
                "character only as a string.",
            )
            return None
        try:
            return _translate_start(
                params, run_id, direction, workspace_text, character, limit, self._step_tools
            )
        except ConversationError as error:
            self._error(id_, INVALID_PARAMS, "runner.invalid-params", error.problem, error.fix)
        except (OptionsError, EffectsRefusedError) as error:
            self._error(
                id_,
                INVALID_PARAMS,
                error.code,
                f"{error.where}: {error.problem}",
                error.fix,
                {"where": error.where},
            )
        except p.ProtocolError as error:
            self._invalid_params(id_, str(error))
        return None

    def _find_claude(self, id_: object, request: _StartRequest) -> tuple[Path, Path, Path] | None:
        """Claude Code, the workspace and the run's private directory, or None once the run has
        been refused for one of them, or for a Claude Code too old to pause."""
        path = os.environ.get("PATH")
        claude = find_claude(path)
        if claude is None:
            self._error(
                id_,
                REFUSED,
                "claude-code.not-found",
                "There's no claude program on the PATH the runner was given"
                + (f" ({path})." if path else " (it was given no PATH)."),
                "Install Claude Code (https://code.claude.com), and make sure troupe passes the "
                "PATH it's on to the runner.",
                {"path": path} if path else {},
            )
            return None
        workspace = Path(request.workspace_text)
        if not workspace.is_dir():
            self._error(
                id_,
                REFUSED,
                "claude-code.start-failed",
                f"The workspace {request.workspace_text!r} isn't a directory.",
                "Start the run in a workspace that exists.",
                {"where": request.workspace_text},
            )
            return None
        asked = request.asked
        if (asked.pausing is not None or asked.resume is not None) and not self._can_pause(
            id_, claude, workspace
        ):
            return None
        try:
            private = make_private_directory(workspace)
        except PrivateDirectoryError as error:
            self._error(
                id_,
                REFUSED,
                "claude-code.start-failed",
                error.problem,
                "Point TMPDIR (TEMP on Windows) at a writable directory outside the workspace.",
                {"where": error.where},
            )
            return None
        return claude, workspace, private

    def _pausable(self, request: _StartRequest, private: Path) -> Pausable | None:
        """What the command needs to let this run pause, when it's offered the pausing tools:
        its session id, kept across parts, and the session it restores on resume."""
        pausing, resume, carried = request.asked.pausing, request.asked.resume, request.carried
        if pausing is None:
            return None
        self._session_id = str(uuid.uuid4()) if carried is None else carried.session_id
        return Pausable(
            pausing,
            self._session_id,
            sys.executable,
            None if carried is None else restore(private / "session", carried),
            None if resume is None else resume.call.call_id,
        )

    def _launch(self, claude: Path, workspace: Path, launch: Launch, mapper: Mapper) -> None:
        """Start Claude Code, and the threads that feed it and read what it writes."""
        self._diagnose(f"running {claude}")
        try:
            self._claude = start(launch.argv, workspace, launch.env)
        except OSError as error:
            self._emit(mapper.cannot_start(f"Claude Code couldn't be started ({claude}): {error}"))
            raise _Exit(1) from error
        process = self._claude.process
        if process.stdin is None or process.stdout is None or process.stderr is None:
            raise RuntimeError("Claude Code was started without its pipes")
        threading.Thread(
            target=self._feed_stdin, args=(process.stdin, launch.stdin), daemon=True
        ).start()
        threading.Thread(target=self._read_engine, args=(process.stdout,), daemon=True).start()
        threading.Thread(target=self._forward_stderr, args=(process.stderr,), daemon=True).start()

    # Ending

    def _stop_claude(self) -> None:
        """Stop Claude Code if it's still running, and wait until it has ended."""
        if self._claude is None or self._claude_status is not None:
            return
        self._claude_status = self._claude.stop(CLAUDE_STOP_GRACE_SECONDS)
        self._claude.release()

    def _wait_claude(self) -> None:
        """Wait for Claude Code to exit on its own, then stop it if it hasn't."""
        if self._claude is None or self._claude_status is not None:
            return
        status = self._claude.wait(CLAUDE_EXIT_WAIT_SECONDS)
        if status is None:
            self._diagnose(
                f"Claude Code was still running {CLAUDE_EXIT_WAIT_SECONDS:g}s after its output "
                "ended; stopping it"
            )
            self._stop_claude()
        else:
            self._claude_status = status
            self._claude.release()

    def _drain(self, timeout: float) -> None:
        """Pass on what Claude Code still writes until its output ends, or ``timeout`` passes."""
        while not self._engine_done:
            item = self._next(timeout)
            if item is None:
                return
            kind, data = item
            if kind == _ENGINE:
                self._on_engine_line(data)
            elif kind == _ENGINE_EOF:
                self._engine_done = True

    def _cancel(self) -> NoReturn:
        """Stop Claude Code and exit, sending no more events: the run was cancelled, or troupe went
        away. Exiting 0 is safe: a run with no result can't succeed."""
        self._cancelled = True
        if self._mapper is not None:
            self._mapper.silence()
        self._stop_claude()
        self._drain(CLAUDE_STOP_GRACE_SECONDS)
        self._report_exit()
        raise _Exit(0)

    def _shutdown(self, id_: object) -> NoReturn:
        """Answer shutdown once Claude Code has exited, then exit with its code."""
        reported = self._engine_done
        self._wait_claude()
        self._drain(CLAUDE_STOP_GRACE_SECONDS)
        if not reported:
            self._report_exit()
        self._release_pause()
        self._result(id_, {})
        raise _Exit(self._exit_code())

    def _exit_code(self) -> int:
        if self._claude is None:
            return 0
        return exit_code(self._claude_status if self._claude_status is not None else 1)

    def _report_exit(self) -> None:
        if self._claude is None or self._claude_status is None:
            return
        sent = self._mapper is not None and self._mapper.result_sent
        self._diagnose(
            f"Claude Code exited with code {self._claude_status}"
            + ("" if sent or self._cancelled else " and sent no result")
        )

    # Claude Code's output

    def _started_mapper(self) -> Mapper:
        if self._mapper is None:
            raise RuntimeError("Claude Code's output arrived before run/start")
        return self._mapper

    def _on_engine_line(self, line: bytes) -> None:
        mapper = self._started_mapper()
        outs = mapper.feed(line)
        if self._numbering is not None:
            self._numbering.lost("Claude Code's output", mapper.take_replaced())
        self._emit(outs)

    def _on_engine_eof(self) -> None:
        mapper = self._started_mapper()
        self._engine_done = True
        self._wait_claude()
        self._report_exit()
        self._release_pause()
        if not mapper.result_sent:
            self._emit(mapper.finish(self._claude_status))
            raise _Exit(self._exit_code() or 1)

    def serve(self) -> int:
        threading.Thread(target=self._read_troupe, daemon=True).start()
        try:
            while True:
                kind, data = self._inbox.get()
                if kind == _TROUPE:
                    self._handle(data)
                elif kind == _TROUPE_EOF:
                    self._cancel()
                elif kind == _ENGINE:
                    self._on_engine_line(data)
                elif kind == _ENGINE_EOF:
                    self._on_engine_eof()
        except _Exit as done:
            return done.code
        finally:
            self._stop_claude()
            if self._session_id is not None:
                # Kept in the conversation if the part paused; never left in the person's config
                # directory, however the part ended (design D5).
                remove_session(os.environ, self._session_id)
            if self._private is not None:
                shutil.rmtree(self._private, ignore_errors=True)


def main() -> NoReturn:
    code = Runner(sys.stdin.buffer, sys.stdout.buffer, sys.stderr.buffer).serve()
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(OSError):
            stream.flush()
    exit_now(code)  # the reader threads may still be blocked on their pipes


__all__ = ["Runner", "main"]
