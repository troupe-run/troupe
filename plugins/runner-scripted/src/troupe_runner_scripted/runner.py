"""The scripted runner's process: the runner contract over standard input and output (design D12).

A reader thread turns each line of standard input into a message on a queue (end of input is a
message too), so a wait or a hang wakes at once on run/cancel, shutdown or end of input. The main
thread answers the handshake, plays the script and writes every message as one line.
"""

import contextlib
import hashlib
import json
import os
import queue
import sys
import threading
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any, BinaryIO, Literal, NoReturn

from troupe_plugin_sdk import conversation
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.credential import CredentialError, runtime_credential
from troupe_plugin_sdk.events import EventNumbering, ResumedNumbering
from troupe_plugin_sdk.process import exit_now
from troupe_plugin_sdk.tools import PauseStep, Tools
from troupe_runner_scripted import NAME, __version__
from troupe_runner_scripted.script import (
    Options,
    ScriptError,
    Step,
    loads_strict,
    parse_options,
    read_recording,
    workspace_relative,
)

PROTOCOL_VERSIONS = p.PROTOCOL_VERSIONS
WAIT_FOR_FILE_LOOK_SECONDS = 0.05
"""How often a ``waitForFile`` step looks for its file. A test's own step, so not a setting."""
INVALID_REQUEST = p.JSONRPC_INVALID_REQUEST
METHOD_NOT_FOUND = p.JSONRPC_METHOD_NOT_FOUND
INVALID_PARAMS = p.JSONRPC_INVALID_PARAMS
PARSE_ERROR = p.JSONRPC_PARSE_ERROR
REFUSED = p.JSONRPC_REFUSED
"""The contract's protocol versions and JSON-RPC error codes are the plugin SDK's (spec:
plugin-sdk; runner-sdk design D4)."""

EOF = object()
"""Put on the queue when standard input reaches end of file."""


class _Exit(Exception):  # noqa: N818 - control flow, not an error
    def __init__(self, code: int) -> None:
        super().__init__(code)
        self.code = code


class Runner:
    def __init__(
        self, stdin: BinaryIO, stdout: BinaryIO, stderr: BinaryIO, *, transcript_kinds: bool = False
    ) -> None:
        self._transcript_kinds = transcript_kinds
        """Accept transcript-kinds when troupe offers it (--transcript-kinds; design D7)."""
        self._step_tools = False
        """Whether troupe offered step-tools, which this runner always accepts: a tool step can
        call Steps, and Output when run/start carries outputs (agent-step-tools design D7)."""
        self._stdin = stdin
        self._stdout = stdout
        self._stderr = stderr
        self._inbox: queue.Queue[object] = queue.Queue()
        self._write_lock = threading.Lock()
        self._initialized = False
        self._run_id: str | None = None
        self._options: Options | None = None
        self._character: str | None = None
        self._workspace: Path | None = None
        self._params: dict[str, Any] = {}
        self._tools: Tools | None = None
        self._tool_steps = 0
        self._next_seq = 0
        self._numbered: EventNumbering | None = None
        self._cancel_ignored = False
        self._step_index = 0
        """The index of the step playing, which a pause writes as its place in the script."""
        self._resume: p.Resume | None = None
        self._start_at = 0
        """The step a resumed run plays from: the one after the tool step it paused on."""

    # Output

    def _send(self, message: dict[str, Any]) -> None:
        line, replaced = p.encode_line(message)  # lone surrogates as U+FFFD (design D3b)
        if replaced:  # an event's were recorded when it was numbered; say so for the rest
            self._stderr.write(p.replaced_note("scripted", message, replaced))
            self._stderr.flush()
        self._raw(line)

    def _raw(self, data: bytes) -> None:
        with self._write_lock:
            self._stdout.write(data)
            self._stdout.flush()

    def _result(self, id_: object, result: p.Message) -> None:
        self._send({"jsonrpc": "2.0", "id": id_, "result": result.to_data()})

    def _error(
        self,
        id_: object,
        rpc_code: int,
        code: str,
        problem: str,
        fix: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        data = p.ErrorData(code=code, problem=problem, fix=fix, details=details or None)
        error = p.RpcError(code=rpc_code, message=problem, data=data)
        self._send({"jsonrpc": "2.0", "id": id_, "error": error.to_data()})

    # Input

    def _read(self) -> None:
        for line in iter(self._stdin.readline, b""):
            self._inbox.put(line)
        self._inbox.put(EOF)

    def _next(self, timeout: float | None) -> object:
        """The next message, or None if ``timeout`` passed first. Ends the process at EOF."""
        try:
            item = self._inbox.get(timeout=timeout)
        except queue.Empty:
            return None
        if item is EOF:
            raise _Exit(0)
        return item

    def _handle(self, line: object) -> None:
        """Answer one message from troupe."""
        if not isinstance(line, bytes):
            return
        try:
            message = loads_strict(line, "message")
        except ScriptError as error:
            self._error(None, PARSE_ERROR, "runner.parse-error", error.problem, "Send JSON.")
            return
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            self._error(
                None,
                INVALID_REQUEST,
                "runner.invalid-request",
                "Not a JSON-RPC 2.0 request.",
                "Send a JSON-RPC 2.0 request.",
            )
            return
        id_ = message.get("id")
        method = message.get("method")
        params = message.get("params", {})
        if method == "initialize" and self._initialized:
            # The first handshake stands (spec: runner-protocol, "A second initialize is refused").
            problem, fix = p.already_initialized("scripted")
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
            self._cancel(id_)
        elif method == "shutdown":
            self._result(id_, p.Empty())
            raise _Exit(0)
        else:
            self._error(
                id_,
                METHOD_NOT_FOUND,
                "runner.unknown-method",
                f"The scripted runner doesn't know the method {method!r}.",
                "Use a method of the runner contract.",
            )

    def _initialize(self, id_: object, params: Any) -> None:  # noqa: ANN401
        offered = params.get("protocolVersions") if isinstance(params, dict) else None
        if not isinstance(offered, list) or not any(v in PROTOCOL_VERSIONS for v in offered):
            self._error(
                id_,
                REFUSED,
                "runner.unsupported-version",
                f"The scripted runner supports protocol version(s) {list(PROTOCOL_VERSIONS)}, "
                f"none of which was offered ({offered!r}).",
                "Offer a protocol version this runner supports.",
                {"supportedVersions": list(PROTOCOL_VERSIONS)},
            )
            return
        self._initialized = True
        chosen = max(v for v in offered if v in PROTOCOL_VERSIONS)
        capabilities = params.get("capabilities")
        offered_capabilities = capabilities if isinstance(capabilities, list) else []
        accepted: list[p.Capability] = []
        if self._transcript_kinds and p.TRANSCRIPT_KINDS_CAPABILITY in offered_capabilities:
            accepted.append(p.TRANSCRIPT_KINDS_CAPABILITY)
        # A tool step runs through the SDK's tools, which offer Steps and Output (design D7).
        self._step_tools = p.STEP_TOOLS_CAPABILITY in offered_capabilities
        if self._step_tools:
            accepted.append(p.STEP_TOOLS_CAPABILITY)
        if p.RESUME_CAPABILITY in offered_capabilities:
            accepted.append(p.RESUME_CAPABILITY)
        self._result(
            id_,
            p.InitializeResult(
                protocol_version=chosen,
                runner=p.Named(name=NAME, version=__version__),
                capabilities=accepted,
            ),
        )

    def _start(self, id_: object, params: Any) -> None:  # noqa: ANN401
        if self._run_id is not None:
            self._error(
                id_,
                REFUSED,
                "runner.already-started",
                f"This runner process is already serving run {self._run_id}.",
                "Start a new runner process for each run.",
            )
            return
        if not isinstance(params, dict) or not isinstance(params.get("runId"), str):
            self._error(
                id_,
                INVALID_PARAMS,
                "runner.invalid-params",
                "run/start needs a runId.",
                "Send the run/start params the contract defines.",
            )
            return
        workspace = Path(str(params.get("workspace", "")))
        try:
            # Kept local until run/start is accepted: serve() waits for run/start while
            # _options is None, so a refused one must leave it unset.
            options = parse_options(params.get("options"), workspace)
        except ScriptError as error:
            self._error(
                id_,
                INVALID_PARAMS,
                error.code,
                f"{error.where}: {error.problem}",
                "Fix the script or options as named, then start the run again.",
                {"where": error.where},
            )
            return
        resume = None
        start_at = 0
        if params.get("resume") is not None:
            try:
                resume = p.Resume.from_data(params["resume"])
                start_at = self._place(
                    conversation.read(resume.conversation, NAME), options.script.steps
                )
            except (p.ProtocolError, conversation.ConversationError) as error:
                problem = (
                    error.problem
                    if isinstance(error, conversation.ConversationError)
                    else str(error)
                )
                self._error(
                    id_,
                    INVALID_PARAMS,
                    "runner.invalid-params",
                    problem,
                    "Send the conversation this runner wrote when the run paused.",
                )
                return
        self._options, self._resume, self._start_at = options, resume, start_at
        self._run_id = params["runId"]
        self._workspace = workspace
        character = params.get("character")
        self._character = character if isinstance(character, str) else None
        self._params = params
        self._result(id_, p.RunStartResult(run_id=self._run_id))

    def _place(self, data: object, steps: Sequence[object]) -> int:
        """The step a conversation says to play from, checked against the script's ``steps``."""
        place = data.get("next") if isinstance(data, dict) else None
        if (
            not isinstance(data, dict)
            or set(data) != {"next"}
            or not isinstance(place, int)
            or isinstance(place, bool)
            or not 0 < place <= len(steps)
        ):
            raise conversation.ConversationError(
                f"The scripted runner's conversation is {data!r}; it holds only next, the index "
                f"of a step of this script after its first (1 to {len(steps)})."
            )
        return place

    def _cancel(self, id_: object) -> None:
        self._result(id_, p.Empty())
        if self._options is None:
            raise _Exit(0)
        mode = self._options.script.on_cancel
        if mode == "honour":
            raise _Exit(0)
        if mode == "honour-with-result":
            self._result_event("cancelled", reason="cancelled")
            raise _Exit(0)
        self._cancel_ignored = True

    # Playing

    def _event(self, event: dict[str, Any]) -> None:
        if "seq" in event:  # a script's own seq, as written (it may be testing a wrong one)
            sent = {"runId": self._run_id, **event}
            if isinstance(sent["seq"], int):
                self._next_seq = sent["seq"] + 1
        else:
            body = {key: value for key, value in event.items() if key != "runId"}
            numbering = self._numbering(self._next_seq)
            sent = numbering.numbered(body)
            if "runId" in event:
                sent["runId"] = event["runId"]
            self._next_seq = numbering.next_seq
        self._send({"jsonrpc": "2.0", "method": "run/event", "params": sent})

    def _numbering(self, next_seq: int) -> EventNumbering:
        """The run's numbering from ``next_seq``: a step that replaced a lone surrogate is
        recorded in a context event before it (host-robustness design D3b)."""
        if self._numbered is None:
            limits = self._params.get("limits", {})
            self._numbered = EventNumbering(
                self._started_run(),
                int(limits.get("eventMaxBytes", 65536)),
                send_context=lambda event: self._send(p.notification("run/event", event)),
            )
        self._numbered.next_seq = next_seq
        return self._numbered

    def _transcript(
        self,
        record: str,
        encoding: Literal["utf-8", "base64"] | None = None,
        kind: p.TranscriptKind | None = None,
    ) -> None:
        params = p.TranscriptRecord(
            run_id=self._started_run(), record=record, encoding=encoding, kind=kind
        )
        self._send(p.notification("run/transcript", params))

    def _started_run(self) -> str:
        if self._run_id is None:
            raise RuntimeError("a step played before run/start")
        return self._run_id

    def _result_event(self, message: str, reason: p.FailureReason = "other") -> None:
        """End the run with an error result, built with the SDK's type. A check a step makes that
        fails is ``other``: the list has no entry for a script's own expectations."""
        seq, self._next_seq = self._next_seq, self._next_seq + 1
        event = p.ResultEvent(
            run_id=self._started_run(), seq=seq, status="error", message=message, reason=reason
        )
        self._send(p.notification("run/event", event))

    def _pause(self, seconds: float) -> None:
        """Wait ``seconds``, still answering troupe: cancel, shutdown or EOF can end it early."""
        deadline = time.monotonic() + seconds
        while (left := deadline - time.monotonic()) > 0:
            message = self._next(left)
            if message is not None:
                self._handle(message)

    def _wait_for_file(self, path: Path) -> None:
        """Wait until ``path`` exists, still answering troupe: a step for tests, which make the
        file when the run may go on (load-bound-flakes-sweep design D6). Looks again every
        ``WAIT_FOR_FILE_LOOK_SECONDS``, or at once when a message comes."""
        while not path.exists():
            message = self._next(WAIT_FOR_FILE_LOOK_SECONDS)
            if message is not None:
                self._handle(message)

    def _write(self, path: str, kind: str, data: bytes) -> None:
        """Write ``data`` raw to ``path`` under the workspace, refusing one that escapes it."""
        workspace = self._started()[1]
        target = workspace.joinpath(*workspace_relative(path, kind).parts)
        if not target.resolve().is_relative_to(workspace.resolve()):
            raise _Exit(self._refuse_escape(path))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def _play(self, step: Step) -> None:
        kind, value = step.kind, step.value
        if kind == "event":
            event = dict(value)
            if event.get("type") == "init":
                # It checks every tool step's call with the SDK's tools (declared-effects D9).
                event.setdefault("effects", "checked")
            if event.get("type") == "result":
                self._with_step_tools(event)
            self._event(event)
        elif kind == "transcript":
            if isinstance(value, dict):
                self._transcript(value["record"], value.get("encoding"), value.get("kind"))
            else:
                self._transcript(value)
        elif kind == "stderr":
            self._stderr.write(value.encode())
            self._stderr.flush()
        elif kind == "rawStdout":
            self._raw(value.encode() + b"\n")
        elif kind == "wait":
            self._pause(value["ms"] / 1000)
        elif kind == "waitForFile":
            self._wait_for_file(Path(value))
        elif kind == "writeTime":
            self._write(value, "writeTime", str(time.time_ns()).encode())
        elif kind == "writeFile":
            self._write(value["path"], "writeFile", value["content"].encode())
        elif kind == "hang":
            while True:
                self._handle(self._next(None))
        elif kind == "exit":
            raise _Exit(value)
        elif kind == "replay":
            self._replay(value)
        elif kind == "checkCharacter":
            self._check_character(value)
        elif kind == "checkRuntime":
            self._check_runtime(value)
        elif kind == "echoCredential":
            self._echo_credential()
        elif kind == "tool":
            self._tool(value)

    def _with_step_tools(self, result: dict[str, Any]) -> None:
        """Add to a scripted result what the tool steps set, unless the script gives it itself:
        the outputs set with Output, as a runner sends them (design D7), and the exit chosen with
        Finish (step-exits design D3)."""
        if self._tools is None:
            return
        if "outputs" not in result:
            outputs = self._tools.outputs_data()
            if outputs is not None:
                result["outputs"] = outputs
        if "exit" not in result:
            chosen = self._tools.exit_data()
            if chosen is not None:
                result["exit"] = chosen

    def _tool(self, value: dict[str, Any]) -> None:
        """Carry out one call with the SDK's tools for run/start's declaration, send its two
        events, and end the run with an error result when it was to be (or not be) an error
        (declared-effects design D9). A valid call to a pausing tool pauses the run instead
        (runner-resume design D6)."""
        self._tool_steps += 1
        tools = self._tools_for_run()
        numbering = self._numbering(self._next_seq)
        call_id = value.get("callId", f"tool-{self._tool_steps}")
        step = tools.call(call_id, value["name"], value["input"], numbering)
        if isinstance(step, PauseStep):
            self._paused(step, value.get("isError") is True)
        for event in step.events:
            self._event(event.to_data())
        wanted = value.get("isError")
        if wanted is not None and wanted != step.is_error:
            said = "an error" if step.is_error else "not an error"
            self._result_event(
                f"tool step {self._tool_steps} ({value['name']}, call {call_id}): its result was "
                f"{said}, which the script didn't expect: {step.output}"
            )
            raise _Exit(0)

    def _paused(self, step: PauseStep, error_wanted: bool) -> NoReturn:
        """Pause on ``step``: send its tool_call, write the place after this step as the
        conversation, send the paused result, and wait for troupe to shut the runner down."""
        if error_wanted:
            self._result_event(
                f"tool step {self._tool_steps} ({step.pause.tool}, call {step.pause.call_id}): it "
                "paused the run, and the script expected an error result"
            )
            raise _Exit(0)
        self._event(step.call.to_data())
        pausing = p.RunStartParams.from_data(self._params).pausing
        if pausing is None:  # Tools.call pauses only on a tool pausing offers
            raise RuntimeError("a pause with no pausing in run/start")
        conversation.write(pausing.conversation, NAME, {"next": self._step_index + 1})
        seq, self._next_seq = self._next_seq, self._next_seq + 1
        event = p.ResultEvent(
            run_id=self._started_run(),
            seq=seq,
            status="paused",
            message=f"paused on {step.pause.tool}",
            pause=step.pause,
        )
        self._send(p.notification("run/event", event))
        while True:
            self._handle(self._next(None))

    def _carry_on(self, resume: p.Resume) -> None:
        """A resumed run's first events: init, as the script's first init step, or one naming the
        offered tools, then the paused call's tool_result; and the paused step's ``resumed``
        check."""
        limits = self._params.get("limits", {})
        self._numbered = ResumedNumbering(
            self._started_run(),
            int(limits.get("eventMaxBytes", 65536)),
            resume,
            send_context=lambda event: self._send(p.notification("run/event", event)),
        )
        self._next_seq = resume.seq
        steps = self._started()[0].script.steps
        init = next(
            (
                dict(step.value)
                for step in steps
                if step.kind == "event" and step.value.get("type") == "init"
            ),
            {
                "type": "init",
                "runner": {"name": NAME, "version": __version__},
                "tools": self._tools_for_run().names(),
            },
        )
        init.setdefault("effects", "checked")
        init.pop("seq", None)
        self._event(init)
        result = self._numbered.tool_result()
        self._next_seq = self._numbered.next_seq
        self._send(p.notification("run/event", result))
        paused = steps[self._start_at - 1]
        # The tool steps played before the pause, so the next is numbered (and its default call
        # id given) as in a run that never paused.
        self._tool_steps = sum(1 for step in steps[: self._start_at] if step.kind == "tool")
        step = paused.value if paused.kind == "tool" else {}
        if "resumedError" in step:
            self._check_resumed_error(self._tool_steps, str(step["resumedError"]), resume.result)
        elif step.get("resumed"):
            if resume.result.is_error:
                self._result_event(
                    f"tool step {self._tool_steps}: it was carried on with an error, "
                    f"{resume.result.content!r}; the script expected outputs"
                )
                raise _Exit(0)
            self._check_resumed(self._tool_steps, step["resumed"], resume.result.content)

    def _check_resumed_error(self, number: int, wanted: str, result: p.CallResult) -> None:
        """End the run with an error result unless the call was carried on with an error whose
        text holds ``wanted`` (wait-for design D11)."""
        if result.is_error and wanted in result.content:
            return
        got = "an error" if result.is_error else "a result"
        self._result_event(
            f"tool step {number}: it was carried on with {got}, {result.content!r}; the script "
            f"expected an error holding {wanted!r}"
        )
        raise _Exit(0)

    def _check_resumed(self, number: int, wanted: dict[str, Any], content: str) -> None:
        """End the run with an error result unless the call's result holds each output wanted:
        a recorded value's ``value`` (a shaped one's data's), or the output itself when it has
        none. ``number`` counts tool steps, as the runner's other messages do."""
        try:
            outputs = json.loads(content)
        except json.JSONDecodeError:
            outputs = None
        for field, value in wanted.items():
            got = outputs.get(field) if isinstance(outputs, dict) else None
            if isinstance(got, dict) and "shape" in got and "data" in got:
                got = got["data"]  # a shaped output, such as ask's answer: its typed value
            if isinstance(got, dict) and "value" in got:
                got = got["value"]
            if got != value:
                self._result_event(
                    f"tool step {number}: the result it was carried on with holds {field} "
                    f"{got!r}; the script expected {value!r}"
                )
                raise _Exit(0)

    def _tools_for_run(self) -> Tools:
        if self._tools is None:
            self._tools = Tools.for_run_start(
                p.RunStartParams.from_data(self._params), step_tools=self._step_tools
            )
        return self._tools

    def _check_character(self, value: dict[str, Any]) -> None:
        """End the run with an error result unless run/start's character is the one expected."""
        got = (
            "none"
            if self._character is None
            else "sha256:" + hashlib.sha256(self._character.encode("utf-8")).hexdigest()
        )
        wanted = value.get("hash", "none")
        if got != wanted:
            self._result_event(
                f"the character run/start carried is {got}; the script expected {wanted}"
            )
            raise _Exit(0)

    def _credential(self) -> str | None:
        """The run's credential, as the SDK reads it; a disagreement ends the run."""
        try:
            return runtime_credential(p.RunStartParams.from_data(self._params), os.environ)
        except CredentialError as error:
            self._result_event(f"the run's credential: {error}")
            raise _Exit(0) from error

    def _check_runtime(self, value: dict[str, Any]) -> None:
        """End the run with an error result unless run/start's runtime, and the credential in the
        environment, are the ones expected. A credential is only ever named by its hash."""
        runtime = self._params.get("runtime")
        if value.get("absent") is True:
            if runtime is not None:
                self._result_event(
                    f"run/start carried the runtime {runtime.get('name')!r}; "
                    "the script expected none"
                )
                raise _Exit(0)
            return
        if not isinstance(runtime, dict):
            self._result_event("run/start carried no runtime; the script expected one")
            raise _Exit(0)
        differs = [
            f"{field}: run/start carried {runtime.get(field)!r}, the script expected "
            f"{value[field]!r}"
            for field in ("name", "endpoint", "model")
            if field in value and runtime.get(field) != value[field]
        ]
        if ("price" in value or "noPrice" in value) and runtime.get("price") != value.get("price"):
            differs.append(
                f"price: run/start carried {runtime.get('price') or 'none'}, the script expected "
                f"{value.get('price') or 'none'}"
            )
        if "credentialHash" in value or "noCredential" in value:
            wanted = value.get("credentialHash")
            credential = self._credential()
            got = (
                None
                if credential is None
                else "sha256:" + hashlib.sha256(credential.encode("utf-8")).hexdigest()
            )
            if got != wanted:
                differs.append(
                    f"credential: the environment held {got or 'none'}, the script expected "
                    f"{wanted or 'none'}"
                )
        if differs:
            self._result_event("the runtime differs: " + "; ".join(differs))
            raise _Exit(0)

    def _echo_credential(self) -> None:
        """Send the run's credential back in a log event, a transcript record and standard error,
        as a runner that leaks it would, so a test can show what troupe keeps. Only for tests."""
        credential = self._credential()
        if credential is None:
            self._result_event("an echoCredential step needs a credential, and the run has none")
            raise _Exit(0)
        self._event({"type": "log", "level": "info", "message": f"the key is {credential}"})
        self._transcript(json.dumps({"key": credential}))
        self._stderr.write(f"the key is {credential}\n".encode())
        self._stderr.flush()

    def _started(self) -> tuple[Options, Path]:
        if self._options is None or self._workspace is None:
            raise RuntimeError("a step played before run/start")
        return self._options, self._workspace

    def _refuse_escape(self, path: str) -> int:
        self._stderr.write(f"scripted runner: {path!r} resolves outside the workspace\n".encode())
        self._stderr.flush()
        return 2

    def _replay(self, path_text: str) -> None:
        options = self._started()[0]
        path = Path(path_text)
        if not path.is_absolute():
            path = options.base / path
        try:
            records = read_recording(path)
        except ScriptError as error:
            self._stderr.write(f"scripted runner: {error}\n".encode())
            self._stderr.flush()
            raise _Exit(2) from error
        started = time.monotonic()
        for record in records:
            if options.replay_delays and record.at_ms is not None:
                self._pause(max(0.0, started + record.at_ms / 1000 - time.monotonic()))
            if record.event is not None:
                self._event({**record.event, "runId": self._run_id})
            elif record.transcript is not None:
                self._transcript(record.transcript)

    def serve(self) -> int:
        threading.Thread(target=self._read, daemon=True).start()
        try:
            while self._options is None:
                self._handle(self._next(None))
            # Steps that don't wait play back to back. Troupe's messages are answered where a step
            # waits (a wait, a replay's delays, a hang) and after the last step, so a script plays
            # the same way whenever they arrive (spec: scripted-runner).
            if self._resume is not None:
                self._carry_on(self._resume)
            steps = self._options.script.steps
            for index in range(self._start_at, len(steps)):
                self._step_index = index
                self._play(steps[index])
            while True:
                self._handle(self._next(None))
        except _Exit as done:
            return done.code


def main() -> NoReturn:
    """Serve one run. ``--transcript-kinds`` makes the runner accept that capability when troupe
    offers it; capabilities are chosen at the handshake, before a script's options arrive."""
    arguments = sys.argv[1:]
    if arguments not in ([], ["--transcript-kinds"]):
        sys.stderr.write(
            f"usage: troupe-runner-scripted [--transcript-kinds] (got {arguments!r})\n"
        )
        sys.stderr.flush()
        exit_now(2)
    code = Runner(
        sys.stdin.buffer,
        sys.stdout.buffer,
        sys.stderr.buffer,
        transcript_kinds=arguments == ["--transcript-kinds"],
    ).serve()
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(OSError):
            stream.flush()
    exit_now(code)  # the reader thread may still be blocked on standard input


__all__ = ["Runner", "main"]
