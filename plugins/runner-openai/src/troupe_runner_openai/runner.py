"""The OpenAI runner's process: the runner contract over standard input and output
(openai-style-runner design D5).

The main thread reads troupe's messages and answers them. Before it answers run/start, it checks
everything that can be refused: the params, the options, the runtime and its credential, and the
workspace. After it answers, a worker thread sends init and runs the tool loop to its result.

Both threads write to standard output, one whole line at a time under one lock, and every line goes
through the run's Mask first, so nothing the runner sends can hold the credential. Stopping (on
run/cancel, end of input or shutdown) sets a flag under that same lock before the answer is
written, so nothing the worker sends can follow it. A request in flight then is abandoned by ending
the process, which closes its connection: closing the library's stream from another thread doesn't
wake a blocked read (openai-library design D8). Between requests, the worker finishes on its own.

The openai package is imported in the worker, after run/start is answered, and warmed by a
background import at start, so the handshake isn't kept waiting for it. Every OPENAI_* variable is
removed from the process's environment first, since the library reads OPENAI_LOG as it's imported
(design D2, D9).
"""

import base64
import contextlib
import json
import os
import queue
import sys
import threading
import traceback
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, NoReturn

from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.conversation import ConversationError
from troupe_plugin_sdk.events import EventNumbering, ResumedNumbering
from troupe_plugin_sdk.process import exit_now
from troupe_plugin_sdk.tools import Tools
from troupe_runner_openai import NAME, __version__
from troupe_runner_openai.defaults import STOP_GRACE_SECONDS, SUMMARY_MAX_BYTES
from troupe_runner_openai.failures import Opened
from troupe_runner_openai.library import clear_library_environment, quiet_library_logging
from troupe_runner_openai.loop import Loop
from troupe_runner_openai.masking import Mask
from troupe_runner_openai.options import OptionsError, parse_options
from troupe_runner_openai.resumes import Carried
from troupe_runner_openai.runtime import Runtime, RuntimeRefusedError, from_run_start

if TYPE_CHECKING:
    from troupe_runner_openai.service import Service

ENGINE = "responses"
"""The engine the init event names: the API the runner speaks, whichever service serves it."""

ABANDONING_IN_FLIGHT = "ending the process to abandon the request in flight"
"""What the runner writes to standard error when a stop finds a request in flight: the process
ends, which closes the request's connection (design D8). Tests read it from here."""
NOT_STOPPED = "the run didn't stop within"
"""What the runner writes to standard error, followed by its stop grace in seconds, when its
worker hasn't ended within that grace. Tests read it from here."""

_TROUPE = "troupe"
_TROUPE_EOF = "troupe-eof"
_WORKER_DONE = "worker-done"


class _Exit(Exception):  # noqa: N818 - control flow, not an error
    def __init__(self, code: int) -> None:
        super().__init__(code)
        self.code = code


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    duplicated = sorted({key for key in keys if keys.count(key) > 1})
    if duplicated:
        raise ValueError(f"duplicate key {duplicated[0]!r}")
    return dict(pairs)


def _no_constant(constant: str) -> Any:  # noqa: ANN401 - json's parse_constant hook
    raise ValueError(f"{constant} isn't JSON")


def loads_strict(text: str) -> Any:  # noqa: ANN401 - JSON
    """JSON as the contract reads it: no duplicate keys, no NaN or Infinity."""
    return json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_no_constant)


class Runner:
    def __init__(
        self,
        stdin: BinaryIO,
        stdout: BinaryIO,
        stderr: BinaryIO,
        environ: dict[str, str] | None = None,
    ) -> None:
        self._stdin = stdin
        self._stdout = stdout
        self._stderr = stderr
        self._environ = dict(os.environ) if environ is None else environ
        self._inbox: queue.Queue[tuple[str, bytes]] = queue.Queue()
        self._out = threading.Lock()
        self._stop = threading.Event()
        self._mask = Mask(None)
        self._kinds = False
        """Whether troupe offered transcript-kinds, which this runner then accepts."""
        self._step_tools = False
        """Whether troupe offered step-tools, which this runner then accepts: its tools offer
        Steps and Output."""
        self._initialized = False
        self._run_id: str | None = None
        self._worker: threading.Thread | None = None
        self._in_flight = False
        """Whether a request is in flight, set under the output lock."""
        self._service: Service | None = None
        self._runtime: Runtime | None = None
        self._failed = False

    # Output

    def _write(self, message: dict[str, Any], *, from_worker: bool = False) -> bool:
        """Write one message as one line, masked. A message from the worker is dropped once the
        run is stopping; False when it was."""
        masked = self._mask.json(message)
        # A lone surrogate is written as U+FFFD: no write fails after an event's seq was taken,
        # and no line holds one (host-robustness design D3).
        line, replaced = p.encode_line(masked)  # lone surrogates as U+FFFD (design D3b)
        if replaced:  # an event's were recorded when it was numbered; say so for the rest
            self._stderr.write(p.replaced_note("OpenAI", masked, replaced))
            self._stderr.flush()
        with self._out:
            if from_worker and self._stop.is_set():
                return False
            self._stdout.write(line)
            self._stdout.flush()
            return True

    def _diagnose(self, text: str) -> None:
        line = self._mask(f"openai runner: {text}\n")
        self._stderr.write(line.encode("utf-8", "backslashreplace"))
        self._stderr.flush()

    def _result(self, id_: object, result: dict[str, Any]) -> None:
        self._write({"jsonrpc": "2.0", "id": id_, "result": result})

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
        self._write(
            {
                "jsonrpc": "2.0",
                "id": id_,
                "error": {"code": rpc_code, "message": problem, "data": data},
            }
        )

    # What the loop reports through

    def event(self, event: p.RunEvent) -> None:
        self._write(
            {"jsonrpc": "2.0", "method": "run/event", "params": event.to_data()}, from_worker=True
        )

    def transcript(self, kind: p.TranscriptKind, data: bytes) -> None:
        """Send one transcript record: its kind only when troupe offered transcript-kinds, and
        its bytes as text, or as base64 when they aren't UTF-8. Base64 hides the credential from
        the masking every message gets, so those bytes are masked first."""
        params: dict[str, Any] = {"runId": self._run_id}
        try:
            params["record"] = data.decode("utf-8")
        except UnicodeDecodeError:
            masked = self._mask(data.decode("utf-8", "surrogateescape"))
            params["record"] = base64.b64encode(masked.encode("utf-8", "surrogateescape")).decode()
            params["encoding"] = "base64"
        if self._kinds:
            params["kind"] = kind
        self._write(
            {"jsonrpc": "2.0", "method": "run/transcript", "params": params}, from_worker=True
        )

    def _begin(self) -> bool:
        """A request is about to go out: False, sending nothing, when the run is stopping."""
        with self._out:
            if self._stop.is_set():
                return False
            self._in_flight = True
            return True

    def _end_request(self) -> None:
        with self._out:
            self._in_flight = False

    # Input

    def _read_troupe(self) -> None:
        for line in iter(self._stdin.readline, b""):
            self._inbox.put((_TROUPE, line))
        self._inbox.put((_TROUPE_EOF, b""))

    def run(self) -> int:
        """Serve troupe until the run ends; the exit code."""
        threading.Thread(target=self._read_troupe, daemon=True).start()
        # The library reads OPENAI_LOG as it's imported, and the rest as it builds its client:
        # none of them may reach it (design D2, D9). The run's credential was read from the copy.
        clear_library_environment()
        # Import the openai package in the background, so the handshake isn't kept waiting for it
        # and the first request mostly isn't either.
        threading.Thread(target=_warm, daemon=True).start()
        try:
            while True:
                kind, data = self._inbox.get()
                if kind == _TROUPE:
                    self._handle(data)
                elif kind == _TROUPE_EOF:
                    self._diagnose("troupe closed standard input; stopping")
                    self._halt()
                    raise _Exit(1 if self._failed else 0)
                # _WORKER_DONE: the result is out (or the run failed); wait for shutdown.
        except _Exit as done:
            return done.code
        except Exception:
            self._diagnose("the runner failed:\n" + traceback.format_exc())
            self._halt()
            return 1

    def _handle(self, line: bytes) -> None:
        try:
            message = loads_strict(line.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as error:
            self._error(
                None,
                p.JSONRPC_PARSE_ERROR,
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
                p.JSONRPC_INVALID_REQUEST,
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
            problem, fix = p.already_initialized("OpenAI")
            self._error(id_, p.JSONRPC_REFUSED, p.ALREADY_INITIALIZED, problem, fix)
        elif method == "initialize":
            self._initialize(id_, params)
        elif not self._initialized:
            self._error(
                id_,
                p.JSONRPC_INVALID_REQUEST,
                "runner.not-initialized",
                f"{method!r} came before initialize.",
                "Send initialize first.",
            )
        elif method == "run/start":
            self._start(id_, params)
        elif method == "run/cancel":
            self._end(id_, "troupe cancelled the run")
        elif method == "shutdown":
            self._end(id_, None)
        else:
            self._error(
                id_,
                p.JSONRPC_METHOD_NOT_FOUND,
                "runner.unknown-method",
                f"The OpenAI runner doesn't know the method {method!r}.",
                "Use a method of the runner contract.",
            )

    def _initialize(self, id_: object, params: object) -> None:
        offered = params.get("protocolVersions") if isinstance(params, dict) else None
        versions = (
            [v for v in offered if isinstance(v, int) and not isinstance(v, bool)]
            if isinstance(offered, list)
            else []
        )
        if not any(v in p.PROTOCOL_VERSIONS for v in versions):
            self._error(
                id_,
                p.JSONRPC_REFUSED,
                "runner.unsupported-version",
                f"The OpenAI runner supports protocol version(s) "
                f"{list(p.PROTOCOL_VERSIONS)}, none of which was offered ({offered!r}).",
                "Offer a protocol version this runner supports.",
                {"supportedVersions": list(p.PROTOCOL_VERSIONS)},
            )
            return
        self._initialized = True
        chosen = max(v for v in versions if v in p.PROTOCOL_VERSIONS)
        offered_capabilities = params.get("capabilities") if isinstance(params, dict) else None
        self._kinds = isinstance(offered_capabilities, list) and (
            p.TRANSCRIPT_KINDS_CAPABILITY in offered_capabilities
        )
        # Steps and Output are the SDK's tools, so this runner offers them whenever troupe does.
        accepted = [
            capability
            for capability in (
                p.TRANSCRIPT_KINDS_CAPABILITY,
                p.STEP_TOOLS_CAPABILITY,
                p.RESUME_CAPABILITY,
            )
            if isinstance(offered_capabilities, list) and capability in offered_capabilities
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

    # run/start

    def _start(self, id_: object, params: object) -> None:
        if self._run_id is not None:
            self._error(
                id_,
                p.JSONRPC_REFUSED,
                "runner.already-started",
                f"This runner process is already serving run {self._run_id}.",
                "Start a new runner process for each run.",
            )
            return
        try:
            start = p.RunStartParams.from_data(params)
        except p.ProtocolError as error:
            self._error(
                id_,
                p.JSONRPC_INVALID_PARAMS,
                "runner.invalid-params",
                str(error),
                "Send the run/start params the contract defines.",
            )
            return
        try:
            options = parse_options(start.options)
        except OptionsError as error:
            self._error(
                id_,
                p.JSONRPC_INVALID_PARAMS,
                error.code,
                f"{error.where}: {error.problem}",
                error.fix,
                {"where": error.where},
            )
            return
        try:
            runtime = from_run_start(start, self._environ)
        except RuntimeRefusedError as error:
            self._error(
                id_, p.JSONRPC_INVALID_PARAMS, error.code, error.problem, error.fix, error.details
            )
            return
        # From here on, everything the runner sends is masked for this run's credential.
        self._mask = Mask(runtime.credential)
        quiet_library_logging(self._mask, _TextOut(self._stderr))
        try:
            # Made before run/start is answered: it checks the workspace and scratch directory, so
            # a run it can't make is refused, never acknowledged and then dropped.
            tools = Tools.for_run_start(start, step_tools=self._step_tools)
            # A resumed run carries on from what it wrote at its pause; one it can't read is
            # refused here, before anything is sent (runner-resume design D6).
            carried = None if start.resume is None else Carried.read(start.resume.conversation)
        except ConversationError as error:
            self._error(
                id_, p.JSONRPC_INVALID_PARAMS, "runner.invalid-params", error.problem, error.fix
            )
            return
        except (OSError, ValueError) as error:
            self._error(
                id_,
                p.JSONRPC_INVALID_PARAMS,
                "runner.invalid-params",
                f"The run's workspace, scratch directory or effects can't be used: {error}",
                "Send a workspace that exists, a scratch directory that exists outside it, and "
                "effects the contract's patterns accept.",
            )
            return
        numbering = (
            EventNumbering(
                start.run_id,
                start.limits.event_max_bytes,
                summary_max_bytes=SUMMARY_MAX_BYTES,
                send_context=self.event,
            )
            if start.resume is None
            else ResumedNumbering(
                start.run_id,
                start.limits.event_max_bytes,
                start.resume,
                SUMMARY_MAX_BYTES,
                send_context=self.event,
            )
        )
        loop = Loop(
            runtime=runtime,
            options=options,
            tools=tools,
            numbering=numbering,
            send=self.event,
            record=self.transcript,
            wait=self._stop.wait,
            open_=self._open,
            begin=self._begin,
            end=self._end_request,
            stopping=self._stop.is_set,
            compact=start.on_context_full == "compact",
            pause_to=None if start.pausing is None else start.pausing.conversation,
            carried=carried,
        )
        self._run_id = start.run_id
        self._runtime = runtime
        self._result(id_, {"runId": start.run_id})
        self._worker = threading.Thread(
            target=self._perform, args=(loop, start, runtime, numbering), daemon=True
        )
        self._worker.start()

    # The run

    def _init(self, runtime: Runtime, tools: Tools, numbering: EventNumbering) -> p.InitEvent:
        """The init event: seq 0, or a resumed run's ``resume.seq``."""
        body = {
            "type": "init",
            "runner": {"name": NAME, "version": __version__},
            "tools": tools.names(),
            "engine": {"name": ENGINE, "model": runtime.model},
            "effects": "checked",
        }
        return p.InitEvent.from_data(numbering.numbered(body))

    def _perform(
        self, loop: Loop, start: p.RunStartParams, runtime: Runtime, numbering: EventNumbering
    ) -> None:
        try:
            self.event(self._init(runtime, loop.tools, numbering))
            result = loop.run(start.direction, start.character)
            if result is not None:
                self.event(result)
        except Exception as error:  # the runner's own failure: reported, then exit 1
            self._failed = True
            self._diagnose("the run failed:\n" + traceback.format_exc())
            with contextlib.suppress(Exception):
                self.event(
                    loop.failure(f"The OpenAI runner failed: {type(error).__name__}: {error}")
                )
        finally:
            self._inbox.put((_WORKER_DONE, b""))

    # Ending

    def _halt(self) -> None:
        """Stop the run: nothing more from the worker, and the worker given a moment to finish
        between requests. With a request in flight, the process ends instead (main's os._exit),
        which closes its connection (design D8)."""
        with self._out:
            self._stop.set()
            in_flight = self._in_flight
        if in_flight:
            self._diagnose(ABANDONING_IN_FLIGHT)
            return
        if self._worker is not None:
            self._worker.join(STOP_GRACE_SECONDS)
            if self._worker.is_alive():
                self._diagnose(f"{NOT_STOPPED} {STOP_GRACE_SECONDS:g}s")

    def _end(self, id_: object, why: str | None) -> NoReturn:
        """Answer run/cancel or shutdown, stop, and exit."""
        with self._out:
            self._stop.set()
        if why is not None:
            self._diagnose(why)
        self._result(id_, {})
        self._halt()
        raise _Exit(1 if self._failed else 0)

    def _open(self, params: Mapping[str, Any]) -> Opened:
        """Send one request, making the service on the first: in the worker, after run/start is
        answered, since importing the openai package takes a while."""
        if self._service is None:
            assert self._runtime is not None  # noqa: S101 - set before the worker starts
            self._service = self._make_service(self._runtime)
        return self._service.stream(params)

    @staticmethod
    def _make_service(runtime: Runtime) -> Service:
        from troupe_runner_openai.service import Service  # slow: see _open

        return Service(runtime.endpoint, runtime.credential)


def _warm() -> None:
    with contextlib.suppress(Exception):
        import troupe_runner_openai.service  # noqa: F401 - see Runner.run


class _TextOut:
    """A text stream over a binary one, for the library's warnings on standard error."""

    def __init__(self, stream: BinaryIO) -> None:
        self._stream = stream

    def write(self, text: str) -> int:
        self._stream.write(text.encode("utf-8", "backslashreplace"))
        return len(text)

    def flush(self) -> None:
        self._stream.flush()


def main() -> NoReturn:
    code = Runner(sys.stdin.buffer, sys.stdout.buffer, sys.stderr.buffer).run()
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(OSError):
            stream.flush()
    # The reader thread may still be blocked on standard input, which would abort a normal exit
    # at interpreter shutdown; the other runners exit the same way.
    exit_now(code)
