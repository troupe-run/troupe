"""Drive the Ollama runner over pipes, as troupe would, and check every message against the schemas.

Self-contained apart from the plugin SDK's runner types (for the Recorder sink): no import of
troupe itself. The contract's schemas are read from protocol/ at the repository root, and the
runner's own from its package's schemas/ directory. Messages are validated with the
runner's schemas filling the contract's extension points, as troupe would see them.
"""

import json
import os
import queue
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any, BinaryIO
from urllib.parse import urljoin

import jsonschema
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from troupe_plugin_sdk import runner as p

SCHEMAS = Path(__file__).resolve().parents[3] / "protocol" / "schemas"
RUNNER_SCHEMAS = Path(__file__).resolve().parents[1] / "src" / "troupe_runner_ollama" / "schemas"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "ollama"
BASE = "https://troupe.run/protocol/runner/"
OWN = "https://troupe.run/plugins/runner-ollama/"
RESULTS = {
    "initialize": "initialize.schema.json#/$defs/result",
    "run/start": "run-start.schema.json#/$defs/result",
    "run/cancel": "run-cancel.schema.json#/$defs/result",
    "shutdown": "shutdown.schema.json#/$defs/result",
}


def read_allowance() -> float:
    """Seconds a test allows a step it doesn't control (a process starting, a thread being
    scheduled, a fake answering), and waits for an event before failing: TROUPE_TEST_ALLOWANCE, a
    positive, finite number, or 30 when it's unset. Any other value fails here, so at collection
    (load-bound-flakes-sweep design D1). Every copy of this function is the same, which
    scripts/tests/workspace/unit/test_test_allowance.py checks."""
    import math
    import os

    raw = os.environ.get("TROUPE_TEST_ALLOWANCE")
    if raw is None:
        return 30.0
    try:
        value = float(raw)
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value <= 0:
        raise ValueError(
            f"TROUPE_TEST_ALLOWANCE is {raw!r}, but it must be a positive, finite number of "
            "seconds: how long a test allows a step it doesn't control (30 when it's unset)."
        )
    return value


TIMEOUT = read_allowance()
"""Seconds a test waits for the runner's next line, or any other step it doesn't control, before
failing: the shared allowance (load-bound-flakes-sweep design D1)."""


class NoLineError(AssertionError, queue.Empty):
    """The runner wrote no line within the wait: an assertion naming what the wait was for, and
    still a queue.Empty to a test that catches one (load-bound-flakes-sweep design D11)."""


def no_line(
    timeout: float, last: bytes | None, since: float, exit_code: int | None, stderr: bytes | None
) -> NoLineError:
    """What a wait that ran out was waiting for: the runner's last line and how long ago it came,
    whether the runner is still running, and its standard error (None: not read while it runs)."""
    said = (
        f"its last line, {since:.1f}s ago, was {last[:500]!r}"
        if last is not None
        else f"it has written nothing in the {since:.1f}s since it started"
    )
    state = "it is still running" if exit_code is None else f"it exited with {exit_code}"
    err = (
        "its standard error is read once it exits"
        if stderr is None
        else f"its standard error: {stderr[-2000:].decode(errors='replace')!r}"
    )
    return NoLineError(f"the runner wrote no line within {timeout:g}s: {said}; {state}; {err}")


EVENT_MAX_BYTES = 65536


@cache
def _registry() -> Registry[Any]:
    paths = [
        SCHEMAS / "error.schema.json",
        *sorted((SCHEMAS / "error").glob("*.schema.json")),
        SCHEMAS / "effects.schema.json",
        SCHEMAS / "runtime.schema.json",
        SCHEMAS / "value.schema.json",
        *sorted((SCHEMAS / "runner").glob("*.schema.json")),
        *sorted((SCHEMAS / "tool").glob("*.schema.json")),
        *sorted(RUNNER_SCHEMAS.glob("*.schema.json")),
    ]
    schemas = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
    return Registry().with_resources(
        (s["$id"], Resource.from_contents(s, default_specification=DRAFT202012)) for s in schemas
    )


def bound(ref: str) -> dict[str, Any]:
    """The contract's schema at ``ref``, with this runner's schemas filling its extension points."""
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": urljoin(OWN, "bound.schema.json"),
        "$ref": urljoin(BASE, ref),
        "$defs": {
            "options": {
                "$dynamicAnchor": "runnerOptions",
                "$ref": urljoin(OWN, "options.schema.json"),
            },
            "errors": {
                "$dynamicAnchor": "runnerErrors",
                "$ref": urljoin(OWN, "errors.schema.json"),
            },
        },
    }


def validator(ref: str) -> jsonschema.Draft202012Validator:
    return jsonschema.Draft202012Validator(bound(ref), registry=_registry())


def own_validator(ref: str) -> jsonschema.Draft202012Validator:
    """A validator for this runner's own schema at ``ref``, such as options.schema.json."""
    return jsonschema.Draft202012Validator({"$ref": urljoin(OWN, ref)}, registry=_registry())


def validate(instance: object, ref: str) -> None:
    validator(ref).validate(instance)


def new_run_id() -> str:
    return str(uuid.uuid4())


class Session:
    """One Ollama runner process. Every message either side sends is kept for validation."""

    def __init__(
        self,
        workspace: Path,
        env: Mapping[str, str] | None = None,
        capabilities: list[str] | None = None,
    ) -> None:
        """``capabilities``: what the handshake offers; troupe's offer (transcript-kinds) unless
        given."""
        self.capabilities = ["transcript-kinds"] if capabilities is None else capabilities
        self.workspace = workspace
        environment = dict(env or {})
        if sys.platform == "win32" and "SYSTEMROOT" in os.environ:
            environment.setdefault("SYSTEMROOT", os.environ["SYSTEMROOT"])
        self.process = self._start(environment)
        self.sent: list[dict[str, Any]] = []
        self.refused: set[int] = set()
        """Ids of requests the test sent invalid on purpose: the schema must refuse them too."""
        self.received: list[dict[str, Any]] = []
        self.raw: list[bytes] = []
        """Every line the runner wrote, as it wrote it, whether or not a test has read it yet."""
        self._lines: queue.Queue[bytes] = queue.Queue()
        self._last_at = time.monotonic()
        """When the runner started, then when it last wrote a line."""
        self._passed: list[dict[str, Any]] = []
        """Messages request() read past while waiting for its answer, which until_result() takes
        first (request-keeps-notifications design D1)."""
        self._next_id = 1
        self.run_id = new_run_id()
        self._stderr = b""
        threading.Thread(target=self._read, daemon=True).start()
        self._stderr_reader = threading.Thread(target=self._read_stderr, daemon=True)
        self._stderr_reader.start()

    def _start(self, environment: dict[str, str]) -> subprocess.Popen[bytes] | _InProcess:
        """The runner, as a process of its own."""
        return subprocess.Popen(
            [sys.executable, "-m", "troupe_runner_ollama"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=self.workspace,
            env=environment,
        )

    def _read(self) -> None:
        assert self.process.stdout is not None
        for line in iter(self.process.stdout.readline, b""):
            self.raw.append(line)
            self._last_at = time.monotonic()
            self._lines.put(line)
        self._lines.put(b"")

    def _read_stderr(self) -> None:
        stream = self.process.stderr
        assert stream is not None
        while chunk := os.read(stream.fileno(), 65536):
            self._stderr += chunk

    def line(self, timeout: float = TIMEOUT) -> bytes:
        """The next raw line from the runner, or b"" at end of output. A wait that runs out fails
        as NoLineError, naming what it was waiting for (load-bound-flakes-sweep design D11)."""
        try:
            return self._lines.get(timeout=timeout)
        except queue.Empty:
            last = self.raw[-1] if self.raw else None
            since = time.monotonic() - self._last_at
            raise no_line(timeout, last, since, self.process.poll(), self._stderr) from None

    def message(self, timeout: float = TIMEOUT) -> dict[str, Any]:
        line = self.line(timeout)
        assert line, "the runner ended its output"
        data: dict[str, Any] = json.loads(line)
        self.received.append(data)
        return data

    def rest(self, timeout: float = TIMEOUT) -> list[dict[str, Any]]:
        """Every message until the runner ends its output."""
        messages = []
        while line := self.line(timeout):
            data: dict[str, Any] = json.loads(line)
            self.received.append(data)
            messages.append(data)
        return messages

    def until_result(self, timeout: float = TIMEOUT) -> list[dict[str, Any]]:
        """Every message up to and including the run's result event: first those a request()
        read past, then the stream. A result that came before a request's answer is found, not
        waited for (#392). Raises queue.Empty if no result comes within ``timeout``."""
        messages = []
        while True:
            message = self._passed.pop(0) if self._passed else self.message(timeout)
            messages.append(message)
            params = message.get("params", {})
            if message.get("method") == "run/event" and params.get("type") == "result":
                return messages

    def send(self, method: str, params: dict[str, Any]) -> int:
        id_ = self._next_id
        self._next_id += 1
        message = {"jsonrpc": "2.0", "id": id_, "method": method, "params": params}
        self.sent.append(message)
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps(message).encode() + b"\n")
        self.process.stdin.flush()
        return id_

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        """Send a request and return its response. Messages that arrive first are kept in
        ``received``, and set aside for until_result(); message() and rest() read only what
        follows the response."""
        id_ = self.send(method, params)
        while True:
            message = self.message()
            if message.get("id") == id_:
                return message
            self._passed.append(message)

    def initialize(self, versions: list[int] | None = None) -> dict[str, Any]:
        return self.request(
            "initialize",
            {
                "protocolVersions": [0] if versions is None else versions,
                "host": {"name": "test", "version": "1"},
                "capabilities": self.capabilities,
            },
        )

    def start(
        self,
        options: dict[str, Any] | None = None,
        *,
        valid: bool = True,
        direction: str = "say hi",
        character: str | None = None,
        event_max_bytes: int = EVENT_MAX_BYTES,
        effects: dict[str, list[str]] | None = None,
        runtime: dict[str, Any] | None = None,
        on_context_full: str = "fail",
        pausing: dict[str, Any] | None = None,
        resume: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Initialize, then send run/start, with ``runtime`` (see ``runtime``), ``pausing`` and
        ``resume`` when given.
        ``valid=False`` marks options the runner must refuse, which the runner's options schema
        must refuse as well."""
        self.initialize()
        if not valid:
            self.refused.add(self._next_id)
        params: dict[str, Any] = {
            "runId": self.run_id,
            "direction": direction,
            "workspace": str(self.workspace),
            "options": {} if options is None else options,
            "limits": {"eventMaxBytes": event_max_bytes},
            "effects": {"write": [], "delete": [], "move": [], **(effects or {})},
            "scratch": str(self.scratch()),
            "onContextFull": on_context_full,
        }
        if character is not None:
            params["character"] = character
        if runtime is not None:
            params["runtime"] = runtime
        if pausing is not None:
            params["pausing"] = pausing
        if resume is not None:
            params["resume"] = resume
        return self.request("run/start", params)

    def scratch(self) -> Path:
        """The run's scratch directory: beside the workspace, made when first asked for."""
        scratch = self.workspace.parent / f"{self.workspace.name}-scratch"
        scratch.mkdir(exist_ok=True)
        return scratch

    def close_stdin(self) -> None:
        assert self.process.stdin is not None
        self.process.stdin.close()

    def wait(self, timeout: float = TIMEOUT) -> int:
        return self.process.wait(timeout=timeout)

    def stderr(self) -> bytes:
        """What the runner wrote to standard error, once it has exited."""
        self.wait()
        self._stderr_reader.join(TIMEOUT)
        return self._stderr

    def validate_all(self) -> None:
        """Every message either side sent is valid, and each result matches its method."""
        methods: dict[object, str] = {}
        for message in self.sent:
            if message["id"] in self.refused:
                assert not validator("message.schema.json#/$defs/fromHost").is_valid(message)
            else:
                validate(message, "message.schema.json#/$defs/fromHost")
            methods[message["id"]] = message["method"]
        for message in self.received:
            validate(message, "message.schema.json#/$defs/fromRunner")
            if "result" in message:
                validate(message["result"], RESULTS[methods[message["id"]]])

    def kill(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait(timeout=TIMEOUT)


def runtime(
    endpoint: str, model: str = "fake", *, name: str = "test", credential: bool = False
) -> dict[str, Any]:
    """run/start's ``runtime``, as troupe sends it: the service a run talks to."""
    return {"name": name, "endpoint": endpoint, "model": model, "credential": credential}


@dataclass
class Recorder:
    """A sink that keeps what it's sent, in order."""

    sent: list[p.RunEvent | tuple[p.TranscriptKind, bytes]] = field(default_factory=list)
    """Each event, and each transcript record as its kind and bytes, in the order sent."""
    stop: threading.Event = field(default_factory=threading.Event)
    waits: list[float] = field(default_factory=list)

    def event(self, event: p.RunEvent) -> None:
        self.sent.append(event)

    def transcript(self, kind: p.TranscriptKind, record: bytes) -> None:
        self.sent.append((kind, record))

    def stopping(self) -> bool:
        return self.stop.is_set()

    def wait(self, seconds: float) -> bool:
        self.waits.append(seconds)
        return self.stop.is_set()

    @property
    def events(self) -> list[p.RunEvent]:
        return [item for item in self.sent if isinstance(item, p.RunEvent)]

    @property
    def records(self) -> list[bytes]:
        return [item[1] for item in self.sent if isinstance(item, tuple)]

    @property
    def kinds(self) -> list[p.TranscriptKind]:
        """Each transcript record's kind, in the order sent."""
        return [item[0] for item in self.sent if isinstance(item, tuple)]

    def of(self, kind: type[p.RunEvent]) -> list[Any]:
        return [event for event in self.events if isinstance(event, kind)]

    @property
    def result(self) -> p.ResultEvent:
        (result,) = self.of(p.ResultEvent)
        assert isinstance(result, p.ResultEvent)
        return result


class _InProcess:
    """A runner served on a thread of this process, over pipes, standing in for its process:
    what Session reads and writes (stdin, stdout, stderr) and how it waits (#587's test layers).
    ``serve`` runs the runner on the three streams and returns its exit code. It can't stand in
    for what only a process has: its exit (os._exit with a request in flight), the environment
    the library reads at import, or a fresh interpreter's modules. Every copy of this class is
    the same, which scripts/tests/workspace/unit/test_test_allowance.py checks."""

    def __init__(self, serve: Callable[[BinaryIO, BinaryIO, BinaryIO], int]) -> None:
        in_read, in_write = os.pipe()
        out_read, out_write = os.pipe()
        err_read, err_write = os.pipe()
        self.stdin = os.fdopen(in_write, "wb")
        self.stdout = os.fdopen(out_read, "rb")
        self.stderr = os.fdopen(err_read, "rb")
        streams = (os.fdopen(in_read, "rb"), os.fdopen(out_write, "wb"), os.fdopen(err_write, "wb"))
        self.returncode: int | None = None

        def run() -> None:
            runner_in, runner_out, runner_err = streams
            try:
                self.returncode = serve(runner_in, runner_out, runner_err)
            finally:
                # Its output ends with it, as a process's does: the readers see the end.
                runner_out.close()
                runner_err.close()

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()

    def poll(self) -> int | None:
        return None if self._thread.is_alive() else self.returncode

    def wait(self, timeout: float | None = None) -> int:
        self._thread.join(timeout)
        if self._thread.is_alive():
            raise subprocess.TimeoutExpired("in-process runner", timeout or 0)
        assert self.returncode is not None
        return self.returncode

    def kill(self) -> None:
        """Ends its input, as troupe closing standard input would: the runner stops."""
        if not self.stdin.closed:
            self.stdin.close()


class InProcessSession(Session):
    """A Session whose runner runs in this process (``_InProcess``), with the same messages, so a
    test can patch what the runner module reads, such as its stop grace
    (load-bound-flakes-sweep N8). The runner takes nothing from its environment (design D10)."""

    def _start(self, environment: dict[str, str]) -> subprocess.Popen[bytes] | _InProcess:
        from troupe_runner_ollama.runner import Runner

        return _InProcess(lambda i, o, e: Runner(i, o, e).run())
