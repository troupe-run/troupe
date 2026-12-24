"""Drive the scripted runner over pipes, as troupe would, and check every message against the
schemas.

Self-contained: no troupe imports. The contract's schemas are read from protocol/ at the repository
root, and the runner's own from its package's schemas/ directory. Messages are validated with the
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
from functools import cache
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import jsonschema
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

SCHEMAS = Path(__file__).resolve().parents[3] / "protocol" / "schemas"
RUNNER_SCHEMAS = Path(__file__).resolve().parents[1] / "src" / "troupe_runner_scripted" / "schemas"
BASE = "https://troupe.run/protocol/runner/"
OWN = "https://troupe.run/plugins/runner-scripted/"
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


def validate(instance: object, ref: str) -> None:
    validator(ref).validate(instance)


def new_run_id() -> str:
    return str(uuid.uuid4())


class Session:
    """One scripted runner process. Every message either side sends is kept for validation."""

    def __init__(
        self, workspace: Path, env: dict[str, str] | None = None, args: list[str] | None = None
    ) -> None:
        """``env``: variables added to the runner's environment, such as a run's credential.
        ``args``: the runner's command-line arguments, such as ``--transcript-kinds``."""
        self.workspace = workspace
        environment = {
            k: v for k, v in os.environ.items() if k.upper() != "TROUPE_RUNTIME_CREDENTIAL"
        }
        self.process = subprocess.Popen(
            [sys.executable, "-m", "troupe_runner_scripted", *(args or [])],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=workspace,
            env={**environment, **(env or {})},
        )
        self.sent: list[dict[str, Any]] = []
        self.refused: set[int] = set()
        """Ids of requests the test sent invalid on purpose: the schema must refuse them too."""
        self.received: list[dict[str, Any]] = []
        self.raw_lines: list[bytes] = []
        """Every line the runner wrote, as it wrote it, whether or not a test has read it yet."""
        self._lines: queue.Queue[bytes] = queue.Queue()
        self._last_at = time.monotonic()
        """When the runner started, then when it last wrote a line."""
        self._passed: list[dict[str, Any]] = []
        """Messages request() read past while waiting for its answer, which until_result() takes
        first (request-keeps-notifications design D1)."""
        self._next_id = 1
        self.run_id = new_run_id()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        assert self.process.stdout is not None
        for line in iter(self.process.stdout.readline, b""):
            self.raw_lines.append(line)
            self._last_at = time.monotonic()
            self._lines.put(line)
        self._lines.put(b"")

    def line(self, timeout: float = TIMEOUT) -> bytes:
        """The next raw line from the runner, or b"" at end of output. A wait that runs out fails
        as NoLineError, naming what it was waiting for (load-bound-flakes-sweep design D11)."""
        try:
            return self._lines.get(timeout=timeout)
        except queue.Empty:
            last = self.raw_lines[-1] if self.raw_lines else None
            since = time.monotonic() - self._last_at
            raise no_line(timeout, last, since, self.process.poll(), None) from None

    def message(self, timeout: float = TIMEOUT) -> dict[str, Any]:
        line = self.line(timeout)
        assert line, "the runner ended its output"
        data: dict[str, Any] = json.loads(line)
        self.received.append(data)
        return data

    def send(self, method: str, params: dict[str, Any]) -> int:
        id_ = self._next_id
        self._next_id += 1
        message = {"jsonrpc": "2.0", "id": id_, "method": method, "params": params}
        self.sent.append(message)
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps(message).encode() + b"\n")
        self.process.stdin.flush()
        return id_

    def send_raw(self, data: bytes) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write(data)
        self.process.stdin.flush()

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        """Send a request and return its response. Messages that arrive first are kept in
        ``received``, and set aside for until_result(); message() and notifications() read only
        what follows the response."""
        id_ = self.send(method, params)
        while True:
            message = self.message()
            if message.get("id") == id_:
                return message
            self._passed.append(message)

    def scratch(self) -> Path:
        """The run's scratch directory: beside the workspace, made when first asked for."""
        scratch = self.workspace.parent / f"{self.workspace.name}-scratch"
        scratch.mkdir(exist_ok=True)
        return scratch

    def initialize(self, capabilities: list[str] | None = None) -> dict[str, Any]:
        """The handshake, offering ``capabilities`` (none unless given)."""
        offer = {"name": "test", "version": "1"}
        return self.request(
            "initialize",
            {"protocolVersions": [0], "host": offer, "capabilities": capabilities or []},
        )

    def start(
        self,
        options: dict[str, Any],
        *,
        valid: bool = True,
        character: str | None = None,
        effects: dict[str, list[str]] | None = None,
        runtime: dict[str, Any] | None = None,
        on_context_full: str = "fail",
        capabilities: list[str] | None = None,
        outputs: dict[str, Any] | None = None,
        pausing: dict[str, Any] | None = None,
        resume: dict[str, Any] | None = None,
        exits: list[str] | None = None,
    ) -> dict[str, Any]:
        """Initialize offering ``capabilities``, then send run/start with ``options`` (and
        ``character``, ``outputs`` with a zone, ``pausing`` (with a zone when it offers ask),
        ``resume`` and ``exits``, when given).
        ``valid=False`` marks options the runner must refuse, which the runner's options schema
        must refuse as well."""
        self.initialize(capabilities)
        if not valid:
            self.refused.add(self._next_id)
        params: dict[str, Any] = {
            "runId": self.run_id,
            "direction": "test",
            "workspace": str(self.workspace),
            "options": options,
            "limits": {"eventMaxBytes": 65536},
            "effects": {"write": [], "delete": [], "move": [], **(effects or {})},
            "scratch": str(self.scratch()),
            "onContextFull": on_context_full,
        }
        if character is not None:
            params["character"] = character
        if runtime is not None:
            params["runtime"] = runtime
        if outputs is not None:
            params["outputs"] = outputs
            params["zone"] = "Australia/Sydney"
        if pausing is not None:
            params["pausing"] = pausing
            if any(tool["name"] == "ask" for tool in pausing["tools"]):
                params["zone"] = "Australia/Sydney"  # ask reads a date in it
        if resume is not None:
            params["resume"] = resume
        if exits is not None:
            params["exits"] = exits
        return self.request("run/start", params)

    def play(
        self,
        script: dict[str, Any],
        *,
        valid: bool = True,
        character: str | None = None,
        effects: dict[str, list[str]] | None = None,
        runtime: dict[str, Any] | None = None,
        on_context_full: str = "fail",
        capabilities: list[str] | None = None,
        outputs: dict[str, Any] | None = None,
        pausing: dict[str, Any] | None = None,
        resume: dict[str, Any] | None = None,
        exits: list[str] | None = None,
    ) -> dict[str, Any]:
        return self.start(
            {"script": script},
            valid=valid,
            character=character,
            effects=effects,
            runtime=runtime,
            on_context_full=on_context_full,
            capabilities=capabilities,
            outputs=outputs,
            pausing=pausing,
            resume=resume,
            exits=exits,
        )

    def notifications(self, count: int) -> list[dict[str, Any]]:
        return [self.message() for _ in range(count)]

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

    def close_stdin(self) -> None:
        assert self.process.stdin is not None
        self.process.stdin.close()

    def wait(self, timeout: float = TIMEOUT) -> int:
        return self.process.wait(timeout=timeout)

    def stderr(self) -> bytes:
        assert self.process.stderr is not None
        return self.process.stderr.read()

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
