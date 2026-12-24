"""The Ollama runner's process: the runner contract over standard input and output
(local-model-runner design D3, D4).

The main thread reads troupe's messages and answers them. Before it answers run/start, it checks
everything that can be refused: the params, the options, the run's runtime (the service, which
troupe resolves: ollama-uses-runtime design D2), and the preflight (Ollama answers, its
version meets the runner's published requirements, the model is there and can call tools, and the
context window fits it). After it answers, a worker thread runs the conversation.

Both threads write to standard output, one whole line at a time under one lock. Stopping (on
run/cancel, end of input or shutdown) sets a flag under that same lock before the answer is
written, so nothing the worker sends can follow it. Then the request in flight is closed, which
wakes the worker wherever it waits.
"""

import base64
import contextlib
import json
import queue
import sys
import threading
import time
import traceback
from typing import Any, BinaryIO, NoReturn

from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.conversation import ConversationError
from troupe_plugin_sdk.process import exit_now
from troupe_runner_ollama import NAME, __version__
from troupe_runner_ollama.client import Client, StoppedError, UnreachableError
from troupe_runner_ollama.conversation import Conversation
from troupe_runner_ollama.defaults import (
    DEFAULT_CONTEXT_LENGTH,
    PREFLIGHT_TIMEOUT_SECONDS,
    STOP_GRACE_SECONDS,
)
from troupe_runner_ollama.options import Options, OptionsError, parse_options
from troupe_runner_ollama.requirements import check, load
from troupe_runner_ollama.runtime import Runtime, RuntimeRefusedError, from_run_start

NOT_STOPPED = "the conversation didn't stop within"
"""What the runner writes to standard error, followed by its stop grace in seconds, when its
worker hasn't ended within that grace. Tests read it from here."""

_TROUPE = "troupe"
_TROUPE_EOF = "troupe-eof"
_WORKER_DONE = "worker-done"


class _Exit(Exception):  # noqa: N818 - control flow, not an error
    def __init__(self, code: int) -> None:
        super().__init__(code)
        self.code = code


class _Refused(Exception):  # noqa: N818 - a refusal to answer with, not the runner's error
    """run/start is refused with this error."""

    def __init__(
        self, rpc_code: int, code: str, problem: str, fix: str, details: dict[str, Any]
    ) -> None:
        super().__init__(problem)
        self.rpc_code = rpc_code
        self.code = code
        self.problem = problem
        self.fix = fix
        self.details = details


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


def _left(deadline: float) -> float:
    """What's left of the preflight's deadline, as a socket timeout: never zero, which would make
    the socket non-blocking."""
    return max(0.05, deadline - time.monotonic())


def model_maximum(shown: dict[str, Any]) -> int | None:
    """The model's own maximum context, from /api/show's ``model_info``, or None when Ollama
    doesn't say (design D4)."""
    info = shown.get("model_info")
    if not isinstance(info, dict):
        return None
    architecture = info.get("general.architecture")
    if not isinstance(architecture, str):
        return None
    value = info.get(f"{architecture}.context_length")
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def default_window(maximum: int | None) -> int:
    """The context window when the options set none: the runner's default, lowered to the model's
    own maximum (design D15)."""
    return DEFAULT_CONTEXT_LENGTH if maximum is None else min(DEFAULT_CONTEXT_LENGTH, maximum)


class Runner:
    def __init__(self, stdin: BinaryIO, stdout: BinaryIO, stderr: BinaryIO) -> None:
        self._stdin = stdin
        self._stdout = stdout
        self._stderr = stderr
        self._inbox: queue.Queue[tuple[str, bytes]] = queue.Queue()
        self._out = threading.Lock()
        self._stop = threading.Event()
        self._kinds = False
        """Whether troupe offered transcript-kinds, which this runner then accepts."""
        self._step_tools = False
        """Whether troupe offered step-tools, which this runner then accepts: its tools offer
        Steps and Output."""
        self._initialized = False
        self._run_id: str | None = None
        self._client: Client | None = None
        self._worker: threading.Thread | None = None
        self._failed = False

    # Output

    def _write(self, message: dict[str, Any], *, from_worker: bool = False) -> bool:
        """Write one message as one line. A message from the worker is dropped once the run is
        stopping; False when it was."""
        # A lone surrogate is written as U+FFFD: no write fails after an event's seq was taken,
        # and no line holds one (host-robustness design D3).
        line, replaced = p.encode_line(message)  # lone surrogates as U+FFFD (design D3b)
        if replaced:  # an event's were recorded when it was numbered; say so for the rest
            self._stderr.write(p.replaced_note("Ollama", message, replaced))
            self._stderr.flush()
        with self._out:
            if from_worker and self._stop.is_set():
                return False
            self._stdout.write(line)
            self._stdout.flush()
            return True

    def _diagnose(self, text: str) -> None:
        self._stderr.write(f"ollama runner: {text}\n".encode("utf-8", "backslashreplace"))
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

    # The sink the conversation reports through

    def event(self, event: p.RunEvent) -> None:
        self._write(
            {"jsonrpc": "2.0", "method": "run/event", "params": event.to_data()}, from_worker=True
        )

    def transcript(self, kind: p.TranscriptKind, record: bytes) -> None:
        params: dict[str, Any] = {"runId": self._run_id}
        if self._kinds:
            params["kind"] = kind
        try:
            params["record"] = record.decode("utf-8")
        except UnicodeDecodeError:
            params["record"] = base64.b64encode(record).decode("ascii")
            params["encoding"] = "base64"
        self._write(
            {"jsonrpc": "2.0", "method": "run/transcript", "params": params}, from_worker=True
        )

    def stopping(self) -> bool:
        return self._stop.is_set()

    def wait(self, seconds: float) -> bool:
        return self._stop.wait(seconds)

    # Input

    def _read_troupe(self) -> None:
        for line in iter(self._stdin.readline, b""):
            self._inbox.put((_TROUPE, line))
        self._inbox.put((_TROUPE_EOF, b""))

    def run(self) -> int:
        """Serve troupe until the run ends; the exit code."""
        threading.Thread(target=self._read_troupe, daemon=True).start()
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
            # The runner's own bug on the main thread: say so, stop the worker, and exit 1
            # through main's exit_now (os._exit), never through an interpreter abort (design D3).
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
            problem, fix = p.already_initialized("Ollama")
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
                f"The Ollama runner doesn't know the method {method!r}.",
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
                f"The Ollama runner supports protocol version(s) {list(p.PROTOCOL_VERSIONS)}, "
                f"none of which was offered ({offered!r}).",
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
        # Steps and Output are the SDK's tools, so this runner offers them whenever troupe does;
        # it pauses on a pausing tool's call and carries a run on when troupe offers resume
        # (runner-resume design D6).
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
            # Options before the runtime, so a run/start that still holds options.model is told
            # that, not only that it has no runtime (design D2).
            options = parse_options(start.options)
            runtime = from_run_start(start)
            client, engine_version, window = self._preflight(options, runtime)
        except (OptionsError, RuntimeRefusedError) as error:
            self._error(
                id_,
                p.JSONRPC_INVALID_PARAMS,
                error.code,
                f"{error.where}: {error.problem}",
                error.fix,
                {"where": error.where},
            )
            return
        except _Refused as refused:
            self._error(
                id_, refused.rpc_code, refused.code, refused.problem, refused.fix, refused.details
            )
            return
        try:
            # Made before run/start is answered: it checks the workspace and scratch directory, and
            # a run it can't make is refused, never acknowledged and then dropped.
            conversation = Conversation(
                start=start,
                options=options,
                model=runtime.model,
                window=window,
                engine_version=engine_version,
                client=client,
                sink=self,
                step_tools=self._step_tools,
            )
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
                f"The run's workspace or scratch directory can't be used: {error}",
                "Send a workspace that exists, and a scratch directory that exists outside it.",
            )
            return
        self._run_id = start.run_id
        self._client = client
        self._result(id_, {"runId": start.run_id})
        self._worker = threading.Thread(target=self._converse, args=(conversation,), daemon=True)
        self._worker.start()

    def _preflight(self, options: Options, runtime: Runtime) -> tuple[Client, str, int]:
        """The client, Ollama's version and the run's window, once Ollama, its version and the
        model pass (design D4, D15, D16). Both requests share one deadline,
        PREFLIGHT_TIMEOUT_SECONDS, so the preflight fits inside troupe's start limit. Raises
        _Refused or OptionsError."""
        endpoint = runtime.endpoint
        model = runtime.model
        deadline = time.monotonic() + PREFLIGHT_TIMEOUT_SECONDS
        unreachable_fix = (
            f"Start Ollama (ollama serve) so it listens at {endpoint}, or point the runtime "
            f"{runtime.name!r} at where it listens: {runtime.endpoint_fix()}."
        )
        try:
            client = Client(endpoint)
            version = client.version(_left(deadline))
        except (UnreachableError, StoppedError) as error:
            raise _Refused(
                p.JSONRPC_REFUSED,
                "ollama.unreachable",
                f"Ollama didn't answer at {endpoint} within {PREFLIGHT_TIMEOUT_SECONDS:g}s: "
                f"{error}.",
                unreachable_fix,
                {"endpoint": endpoint},
            ) from error
        for requirement in load():
            unmet = check(requirement, version)
            if unmet is not None:
                unmet_details = {"requirement": requirement.name, "wanted": requirement.wanted}
                if unmet.found is not None:
                    unmet_details["found"] = unmet.found
                raise _Refused(
                    p.JSONRPC_REFUSED,
                    "runner.requirement-unmet",
                    f"{unmet.problem}: the Ollama runner needs {requirement.name} "
                    f"{requirement.wanted}. {requirement.why}",
                    f"Upgrade Ollama to {requirement.minimum} or later (https://ollama.com/download).",
                    unmet_details,
                )
        try:
            shown = client.show(model, _left(deadline))
        except (UnreachableError, StoppedError) as error:
            raise _Refused(
                p.JSONRPC_REFUSED,
                "ollama.unreachable",
                f"Ollama at {endpoint} didn't describe the model {model!r}: {error}.",
                unreachable_fix,
                {"endpoint": endpoint},
            ) from error
        if shown is None:
            raise _Refused(
                p.JSONRPC_REFUSED,
                "ollama.model-not-found",
                f"Ollama at {endpoint} has no model {model!r}.",
                f"Pull it with: ollama pull {model}",
                {"endpoint": endpoint, "model": model},
            )
        capabilities = shown.get("capabilities")
        if not isinstance(capabilities, list) or "tools" not in capabilities:
            details: dict[str, Any] = {"model": model}
            if isinstance(capabilities, list) and all(isinstance(c, str) for c in capabilities):
                details["capabilities"] = capabilities
                problem = (
                    f"Ollama says the model {model!r} can't call tools (it can: "
                    f"{', '.join(capabilities) or 'nothing listed'})."
                )
                fix = "Use a model that can call tools, such as qwen3.5:4b."
            else:
                problem = f"Ollama didn't say whether the model {model!r} can call tools."
                fix = "Upgrade Ollama, so it says what each model can do."
            raise _Refused(p.JSONRPC_REFUSED, "ollama.model-without-tools", problem, fix, details)
        maximum = model_maximum(shown)
        if options.context_length is not None:
            if maximum is not None and options.context_length > maximum:
                raise OptionsError(
                    "ollama.invalid-options",
                    "options.contextLength",
                    f"{options.context_length} is above the model's maximum context of {maximum} "
                    "tokens.",
                    f"Give contextLength {maximum} or less.",
                )
            return client, version, options.context_length
        return client, version, default_window(maximum)

    # The run

    def _converse(self, conversation: Conversation) -> None:
        try:
            conversation.run()
        except Exception as error:  # the runner's own failure: reported, then exit 1
            self._failed = True
            self._diagnose("the conversation failed:\n" + traceback.format_exc())
            conversation.fail(f"The Ollama runner failed: {type(error).__name__}: {error}")
        finally:
            self._inbox.put((_WORKER_DONE, b""))

    # Ending

    def _halt(self) -> None:
        """Stop the run: nothing more from the worker, the request in flight closed, and the worker
        given a moment to finish."""
        with self._out:
            self._stop.set()
        if self._client is not None:
            self._client.close()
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


def main() -> NoReturn:
    code = Runner(sys.stdin.buffer, sys.stdout.buffer, sys.stderr.buffer).run()
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(OSError):
            stream.flush()
    # The reader thread may still be blocked on standard input, which would abort a normal exit
    # at interpreter shutdown; the scripted and Claude Code runners exit the same way.
    exit_now(code)
