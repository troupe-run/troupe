"""The run host: runs an actor through an out-of-process runner (spec: actor-runners; design D7).

``run_actor`` starts the runner under the runner environment policy, performs the handshake, starts
the run, and supervises it: every message is checked against the contract (design D1a), events go
to the caller in order as they arrive, the transcript and standard error are streamed into the
artifact store, silences and retries are announced as notices, and every limit is enforced. It
always returns one RunOutcome, derived by troupe.core.runners.outcome; a failed run is not raised.

A run offered pausing tools gets a state directory beside its scratch directory, where its runner
writes its conversation when it pauses; the host stores it, masked, and a run carried on gets it
back there (runner-resume design D4, D7).
"""

import asyncio
import base64
import binascii
import contextlib
import json
import os
import shutil
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from importlib.metadata import version
from pathlib import Path
from typing import Any

from troupe.core import defaults
from troupe.core.artifacts import ArtifactStore, ArtifactWriter
from troupe.core.errors import TroupeError
from troupe.core.masking import Masker
from troupe.core.notices import Notice
from troupe.core.runners.effects import Audit, AuditFindings, EffectCheck, EffectVerdict, combined
from troupe.core.runners.limits import RunLimits
from troupe.core.runners.outcome import (
    Ending,
    Outcome,
    RunFacts,
    RunOutcome,
    StopReason,
    TranscriptFormat,
    derive_outcome,
)
from troupe.core.runners.outputs import output_error
from troupe.core.runners.pausing import (
    CONVERSATION_FILE,
    RESUMED_FILE,
    Resumption,
    make_state,
    offers_ask,
    pause_problem,
    start_fields,
)
from troupe.platform import processes
from troupe.platform.errors import CommandNotFoundError, LineTooLongError
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.outputs import read_outputs

EventCallback = Callable[[p.RunEvent], Awaitable[None]]
"""Receives each run event (or the oversized event standing in for one), in seq order."""

AnnounceCallback = Callable[[Notice], None]
"""Receives each notice: a long silence, a retry."""

MessageCallback = Callable[[str, Mapping[str, Any]], None]
"""Receives ("sent" or "received", message) for every protocol message, for tracing and tests."""

OFFERED_CAPABILITIES: tuple[p.Capability, ...] = p.CAPABILITIES
"""The capabilities this troupe offers runners: every one the contract defines."""

_POLL_SECONDS = 0.05
_FIX_RUNNER_BUG = (
    "This is a fault in the runner. Report it to the runner's author, with the run's transcript "
    "and standard error."
)


@dataclass(frozen=True)
class RunnerCommand:
    """How to start a runner: its command line, and the variables it is given explicitly."""

    argv: Sequence[str]
    cwd: Path
    env: Mapping[str, str] = field(default_factory=dict)
    search_path: str | None = None


@dataclass(frozen=True)
class RunRequest:
    run_id: str
    direction: str
    workspace: Path
    options: Mapping[str, object] = field(default_factory=dict)
    character: str | None = None
    """Who the actor is, sent apart from the direction; None when it has no character."""
    effects: p.EffectsDeclaration = p.READ_ONLY_DECLARATION
    """The actor's declared effects, sent with all three lists; read-only when it declares none."""
    scratch: Path | None = None
    """The run's scratch directory. None: run_actor makes one, and removes it when the run ends
    (spec: effects, "Every run gets scratch space outside its declaration")."""
    runtime: p.RunStartRuntime | None = None
    """The run's runtime as troupe resolved it, for run/start; None when the actor names none."""
    on_context_full: p.OnContextFull = "fail"
    """What the run does when its engine's context fills, as perform resolved it from the actor and
    policy (compaction-opt-in design D2, D3). fail, the safe value, when nothing resolved it."""
    credential: str | None = field(default=None, repr=False)
    """The runtime's credential, which the runner's environment holds: never sent in run/start,
    and masked in everything kept from the run (runtimes design D6)."""
    outputs: Mapping[str, Mapping[str, object]] | None = None
    """The actor's declared outputs, in their JSON form, sent in run/start when the runner takes
    the step-tools capability; None when it declares none (agent-step-tools design D2)."""
    zone: str | None = None
    """The recording machine's zone, which outputs and ask read values in."""
    actor: str | None = None
    """The actor's name, for a refusal that names it."""
    pausing: tuple[p.PausingTool, ...] = ()
    """The pausing tools the actor is offered mid-step, in their mid-step form. Empty: none. Only
    a runner that accepts resume is started with any (runner-resume design D4)."""
    resume: Resumption | None = None
    """Present when the run is carried on after a pause; only a runner that accepts resume is
    started with one. None: the run starts from its direction."""

    def __post_init__(self) -> None:
        if (self.zone is None) == (self.outputs is not None or offers_ask(self.pausing)):
            raise ValueError("a zone comes with outputs or ask, and only then")


class _Violation(Exception):  # noqa: N818 - it carries the protocol error, not a Python failure
    def __init__(self, error: TroupeError) -> None:
        super().__init__(error.problem)
        self.error = error


def _violation(problem: str, line: int | None = None, **details: object) -> _Violation:
    where = f" (line {line} of its output)" if line is not None else ""
    return _Violation(
        TroupeError(
            "runner.protocol",
            problem=f"The runner broke the runner contract{where}: {problem}",
            fix=_FIX_RUNNER_BUG,
            details={"line": line, **details} if line is not None else dict(details),
        )
    )


def parse_runner_line(mask: Masker, line: bytes, number: int) -> tuple[object, bytes]:
    """Line ``number`` of a runner's output as its message with every string masked, and the line
    to keep for it: the line as sent when masking changed nothing, else the masked message written
    out. The line is parsed before it's masked, so masking can't make a valid line invalid
    (host-robustness design D1, #330). A string that isn't Unicode text is a violation (#311), and
    so is a message troupe can't read or mask without losing part of it: one nested past Python's
    recursion limit, or two keys of an object that masking would make the same."""
    try:
        data = p.loads_strict(line)
        found = p.lone_surrogate(data)
        message = None if found is not None else _masked_message(mask, data)
        merged = None if message is None else _merged_keys(data, message)
    except p.ProtocolError as error:
        raise _violation(mask.text(str(error)), number) from error
    except RecursionError:
        raise _violation(
            f"a message nested deeper than troupe reads (Python's limit of "
            f"{sys.getrecursionlimit()} levels)",
            number,
        ) from None
    if found is not None:
        where, char = found
        raise _violation(
            mask.text(
                f"a string at {where} holds a lone surrogate (U+{ord(char):04X}), which isn't "
                "text; bytes that aren't text go in a base64 transcript record"
            ),
            number,
        )
    if merged is not None:
        raise _violation(
            mask.text(
                f"two keys of the object at {merged} are the same once the run's credential is "
                "masked in them, so troupe can't keep the message without losing one; a runner "
                "never sends the credential back"
            ),
            number,
        )
    if message == data and mask.bytes(line) == line:
        return message, line
    return message, json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode()


def _masked_message(mask: Masker, data: object) -> object:
    """``data`` with every string masked, and a ``run/transcript`` message's text record masked as
    a record, once, so a record that is JSON stays valid JSON (transcript-masking design D4,
    #438). The rest of the message is masked with the record left empty, so the record isn't
    masked twice: masking it again as a string could mask inside its own ``[credential]``."""
    if not (isinstance(data, dict) and data.get("method") == "run/transcript"):
        return mask.data(data)
    params = data.get("params")
    if not isinstance(params, dict) or params.get("encoding") == "base64":
        return mask.data(data)
    record = params.get("record")
    if not isinstance(record, str):
        return mask.data(data)
    message = mask.data({**data, "params": {**params, "record": ""}})
    if not isinstance(message, dict) or len(message) < len(data):
        return message  # two keys masked into one: _merged_keys makes it a violation
    # Masking keeps each object's keys in order, so a key's masked form is at its own place.
    masked_params = list(message.values())[list(data).index("params")]
    if not isinstance(masked_params, dict) or len(masked_params) < len(params):
        return message  # the same, in params (review of #439)
    key = list(masked_params)[list(params).index("record")]
    masked_params[key] = mask.record(record)
    return message


def _merged_keys(data: object, masked: object) -> str | None:
    """Where masking ``data`` into ``masked`` made two of an object's keys one, as a path ("the
    message", or ``params.x``); None when it made none. ``masked`` is ``data`` with each string
    masked, so the two have the same shape, item for item. Walked without recursion."""
    waiting: list[tuple[object, object, str]] = [(data, masked, "")]
    while waiting:
        original, now, path = waiting.pop()
        if isinstance(original, dict) and isinstance(now, dict):
            if len(now) < len(original):
                return path or "the message"
            for (key, item), masked_item in zip(original.items(), now.values(), strict=True):
                waiting.append((item, masked_item, f"{path}.{key}" if path else str(key)))
        elif isinstance(original, list) and isinstance(now, list):
            for index, (item, masked_item) in enumerate(zip(original, now, strict=True)):
                waiting.append((item, masked_item, f"{path}[{index}]"))
    return None


class _StderrSink:
    """Keeps a runner's standard error within its limit: the first half as it comes, the last half
    in a rolling buffer, and a marker saying how much was left out between them."""

    def __init__(self, writer: ArtifactWriter, limit: int) -> None:
        self._writer = writer
        self._head_limit = limit // 2
        self._tail_limit = limit - self._head_limit
        self._head_written = 0
        self._tail = bytearray()
        self.total = 0

    def add(self, data: bytes) -> None:
        self.total += len(data)
        take = min(len(data), self._head_limit - self._head_written)
        if take:
            self._writer.write(data[:take])
            self._head_written += take
        self._tail.extend(data[take:])
        del self._tail[: max(0, len(self._tail) - self._tail_limit)]

    def finish(self) -> str:
        left_out = self.total - self._head_written - len(self._tail)
        if left_out:
            self._writer.write(
                f"\n[troupe: {left_out} bytes of standard error left out]\n".encode()
            )
        self._writer.write(bytes(self._tail))
        return self._writer.finish()


class _Run:
    """The state of one run while it is supervised."""

    def __init__(
        self,
        command: RunnerCommand,
        request: RunRequest,
        store: ArtifactStore,
        effect: EffectCheck,
        limits: RunLimits,
        on_event: EventCallback | None,
        on_announce: AnnounceCallback | None,
        on_message: MessageCallback | None,
        cancel: asyncio.Event | None,
    ) -> None:
        self.command = command
        self.request = request
        self.store = store
        self.effect = effect
        self.limits = limits
        self.on_event = on_event
        self.on_announce = on_announce
        self.on_message = on_message
        self.cancel = cancel or asyncio.Event()
        self.child: processes.ChildProcess | None = None
        self.transcript: ArtifactWriter | None = None
        self.transcript_bytes = 0
        self.transcript_format = TranscriptFormat.NATIVE
        """KINDS once the runner accepted transcript-kinds at the handshake."""
        self.stderr: _StderrSink | None = None
        self.line_number = 0
        self.next_id = 1
        self.pending: dict[int, str] = {}
        self.responses: dict[int, asyncio.Future[p.Incoming]] = {}
        self.first_seq = 0 if request.resume is None else request.resume.seq
        """The seq of the run's init: 0, or for a run carried on, the one resume names."""
        self.next_seq = self.first_seq
        self.calls: dict[str, str] = {}
        """Each tool_call's id in this process, and the tool it named."""
        self.resumed_call = None if request.resume is None else request.resume.call.call_id
        """The call a carried-on run paused on: its tool_result is the run's, with no tool_call in
        this process."""
        self.resumes = False
        """Whether the runner accepted resume at the handshake."""
        self.state: Path | None = None
        """The directory its conversation is written to, when the run offers pausing tools."""
        self.asked_model: str | None = None
        self.served_models: set[str] = set()
        self.result: p.ResultEvent | None = None
        self.outputs_sent = False
        """Whether run/start carried outputs: a result may carry outputs only then."""
        self.runner_name: str | None = None
        """The runner's name, from its init event, for notices about it."""
        self.violation: TroupeError | None = None
        self.stop: StopReason | None = None
        self.stopping = False
        self.last_event = time.monotonic()
        self.silence_announced = False
        self.mask = Masker(request.credential)
        """Masks the run's credential in every message, record and byte of standard error the
        runner sends, before anything is stored or passed on (runtimes design D6). A message is
        masked once it's parsed (host-robustness design D1), a transcript record by its shape
        (transcript-masking design D4)."""

    # Writing to the runner

    async def send(self, method: str, params: p.Message) -> int:
        id_ = self.next_id
        self.next_id += 1
        message = p.request(id_, method, params)
        self.pending[id_] = method
        self.responses[id_] = asyncio.get_running_loop().create_future()
        if self.on_message is not None:
            self.on_message("sent", message)
        child = self._child()
        with contextlib.suppress(ConnectionError, RuntimeError, OSError):
            child.stdin.write(json.dumps(message, separators=(",", ":")).encode() + b"\n")
            await child.stdin.drain()
        return id_

    def _child(self) -> processes.ChildProcess:
        if self.child is None:
            raise RuntimeError("the runner hasn't started")
        return self.child

    # Reading from the runner

    async def read(self) -> p.Incoming | None:
        """The next message from the runner, or None at end of output."""
        try:
            line = await processes.read_line(self._child().stdout, self.limits.max_message_bytes)
        except LineTooLongError as error:
            raise _violation(
                f"a message was longer than the limit of {error.limit} bytes",
                self.line_number + 1,
                limitBytes=error.limit,
            ) from error
        if not line:
            return None
        self.line_number += 1
        message, line = parse_runner_line(self.mask, line, self.line_number)
        try:
            incoming = p.parse_message(message)
        except p.ProtocolError as error:
            raise _violation(str(error), self.line_number) from error
        if self.on_message is not None and isinstance(message, dict):  # parse_message saw one
            self.on_message("received", message)
        if incoming.method is not None:
            await self.notification(incoming, line)
        else:
            self.response(incoming)
        return incoming

    def response(self, incoming: p.Incoming) -> None:
        if not isinstance(incoming.id, int) or incoming.id not in self.pending:
            raise _violation(
                f"it answered a request troupe never sent (id {incoming.id!r})", self.line_number
            )
        del self.pending[incoming.id]
        self.responses[incoming.id].set_result(incoming)

    async def notification(self, incoming: p.Incoming, line: bytes) -> None:
        if incoming.method == "run/event":
            await self.event(incoming.params, line)
        elif incoming.method == "run/transcript":
            self.transcript_record(incoming.params)
        else:
            raise _violation(
                f"it sent a notification the contract doesn't define ({incoming.method!r})",
                self.line_number,
            )

    def _served(self, model: str) -> None:
        """A served_model names neither init's model nor one already reported (spec:
        actor-runners, "Protocol violations end the run"; served-model design D2)."""
        if model == self.asked_model:
            raise _violation(
                f"a served_model named {model!r}, the model its init named", self.line_number
            )
        if model in self.served_models:
            raise _violation(
                f"a served_model named {model!r}, which an earlier served_model did",
                self.line_number,
            )
        self.served_models.add(model)

    def _check_outputs(self, event: p.RunEvent) -> None:
        """A result may carry outputs only when run/start carried them (design D8)."""
        if isinstance(event, p.ResultEvent) and event.outputs is not None and not self.outputs_sent:
            raise _violation(
                "its result carried outputs, but run/start carried none", self.line_number
            )

    def check_calls(self, event: p.RunEvent) -> None:
        """Track this process's tool calls: a tool_result names a call a tool_call made, or the
        call a resumed run carries on from, and a paused result names one it may pause on
        (runner-resume design D4)."""
        if isinstance(event, p.ToolCallEvent):
            self.calls[event.call_id] = event.tool
        if (
            isinstance(event, p.ToolResultEvent)
            and event.call_id not in self.calls
            and event.call_id != self.resumed_call
        ):
            raise _violation(
                f"a tool_result named call {event.call_id!r}, which no earlier tool_call did",
                self.line_number,
            )
        if isinstance(event, p.ResultEvent) and event.pause is not None:
            self.check_pause(event.pause)

    async def event(self, params: object, line: bytes) -> None:
        try:
            event = p.parse_event(params)
        except p.ProtocolError as error:
            raise _violation(str(error), self.line_number) from error
        if event.run_id != self.request.run_id:
            raise _violation(
                f"it sent an event for run {event.run_id}, not this run", self.line_number
            )
        if self.result is not None:
            raise _violation("it sent an event after its result event", self.line_number)
        if event.seq != self.next_seq:
            raise _violation(
                f"event seq {event.seq} should have been {self.next_seq}", self.line_number
            )
        if self.next_seq == self.first_seq and not isinstance(event, p.InitEvent):
            raise _violation(f"its first event was {event.TYPE!r}, not 'init'", self.line_number)
        if self.next_seq != self.first_seq and isinstance(event, p.InitEvent):
            raise _violation(
                f"it sent an init at seq {event.seq}: a run's init comes once, first, at seq "
                f"{self.first_seq}",
                self.line_number,
            )
        if isinstance(event, p.InitEvent) and event.engine is not None:
            self.asked_model = event.engine.model
        if isinstance(event, p.ServedModelEvent):
            self._served(event.model)
        self.check_calls(event)
        self._check_outputs(event)
        self.next_seq += 1
        self.last_event = time.monotonic()
        self.silence_announced = False
        if isinstance(event, p.InitEvent):
            self.runner_name = event.runner.name
        if isinstance(event, p.ResultEvent):
            if event.estimated_cost_usd is not None and (
                self.request.runtime is None or self.request.runtime.price is None
            ):
                event, params, line = self.drop_estimate(event)
            self.result = event
        passed_on: p.RunEvent = event
        size = len(json.dumps(params, ensure_ascii=False, separators=(",", ":")).encode())
        if size > self.limits.event_max_bytes:
            ref = self.store.put(line.rstrip(b"\r\n"))
            passed_on = p.OversizedEvent(event.run_id, event.seq, event.TYPE, size, ref)  # type: ignore[arg-type]
        if self.on_event is not None:
            await self.on_event(passed_on)
        if isinstance(event, p.RetryEvent):
            self.announce_retry(event)
            if event.reason == "authentication" and self.limits.fail_fast_on_auth_retry:
                await self.request_stop(StopReason.AUTHENTICATION)

    def check_pause(self, pause: p.PauseCall) -> None:
        """A paused result names a call to a pausing tool run/start offered, made in this process
        (runner-resume design D4)."""
        problem = pause_problem(pause, self.request.pausing, self.calls)
        if problem is not None:
            raise _violation(problem, self.line_number)

    def drop_estimate(self, event: p.ResultEvent) -> tuple[p.ResultEvent, object, bytes]:
        """``event`` without its estimate, which troupe gave no price for, as an event, its JSON
        and its line; and a notice that says so. The run keeps its outcome: a bad estimate is a
        runner's bug, not a reason to doubt the rest of the run (estimated-cost design D9)."""
        runner = self.runner_name or "the runner"
        self.notice(
            Notice(
                "run.estimate-dropped",
                problem=f"The runner {runner!r} sent an estimated cost, but troupe gave it no "
                "price in run/start, so troupe left the estimate out of what it records.",
                fix="Report it to the runner's maintainers: a runner estimates a cost only from "
                "the price troupe gives it. To get an estimate, price the run's model in "
                "runtimes.<name>.prices.",
                details={"runner": runner},
            )
        )
        dropped = replace(event, estimated_cost_usd=None)
        message = p.notification("run/event", dropped)
        return dropped, message["params"], json.dumps(message, separators=(",", ":")).encode()

    def transcript_record(self, params: object) -> None:
        try:
            record = p.TranscriptRecord.from_data(params)
        except p.ProtocolError as error:
            raise _violation(str(error), self.line_number) from error
        if record.run_id != self.request.run_id:
            raise _violation(
                f"it sent a transcript record for run {record.run_id}, not this run",
                self.line_number,
            )
        kinds = self.transcript_format is TranscriptFormat.KINDS
        if kinds and record.kind is None:
            raise _violation(
                "it sent a transcript record without a kind, after accepting transcript-kinds",
                self.line_number,
            )
        if not kinds and record.kind is not None:
            raise _violation(
                f"it sent a transcript record of kind {record.kind!r} without accepting "
                "transcript-kinds",
                self.line_number,
            )
        if record.encoding == "base64":
            try:
                data = base64.b64decode(record.record, validate=True)
            except (binascii.Error, ValueError) as error:
                raise _violation(
                    "a base64 transcript record isn't valid base64", self.line_number
                ) from error
            data = self.mask.record_bytes(data)
        else:
            data = record.record.encode()  # masked as a record when its line was read
        if record.kind is not None:
            framed = framed_record(record.kind, data, base64_=record.encoding == "base64")
            if self.mask.bytes(framed) != framed:
                # The framed line still holds a form of the credential. Masking each string
                # (design D2) leaves none in the record's own writing, so only a credential made
                # of JSON's syntax across kind and record gets here: store the bytes as base64.
                framed = framed_record(record.kind, data, base64_=True)
            data = framed
        if self.transcript is None:
            raise RuntimeError("the transcript writer isn't open")
        self.transcript.write(data + b"\n")
        self.transcript_bytes += len(data) + 1
        if self.transcript_bytes > self.limits.transcript_max_bytes and not self.stopping:
            asyncio.get_running_loop().create_task(self.request_stop(StopReason.TRANSCRIPT_LIMIT))

    # Notices

    def notice(self, notice: Notice) -> None:
        if self.on_announce is not None:
            self.on_announce(notice)

    def announce_retry(self, event: p.RetryEvent) -> None:
        of = f" of {event.max_attempts}" if event.max_attempts is not None else ""
        details: dict[str, object] = {
            "attempt": event.attempt,
            "delayMs": event.delay_ms,
            "reason": event.reason,
        }
        if event.max_attempts is not None:
            details["maxAttempts"] = event.max_attempts
        self.notice(
            Notice(
                "run.retrying",
                problem=f"The runner's engine is retrying (attempt {event.attempt}{of}, reason: "
                f"{event.reason}), next in {event.delay_ms / 1000:g}s.",
                fix="Wait; troupe stops the run at its limits. Check the credential if the reason "
                "is authentication.",
                details=details,
            )
        )

    # Stopping

    async def request_stop(self, reason: StopReason) -> None:
        """Ask the runner to stop: run/cancel, then a kill after the grace period."""
        if self.stopping:
            return
        self.stopping = True
        self.stop = reason
        await self.send("run/cancel", p.RunCancelParams(self.request.run_id))
        asyncio.get_running_loop().create_task(self.kill_after_grace())

    async def kill_after_grace(self) -> None:
        child = self._child()
        try:
            await asyncio.wait_for(child.wait(), self.limits.cancel_grace)
        except TimeoutError:
            self.kill()

    def kill(self) -> None:
        child = self._child()
        # Only for pid reuse: once asyncio has reaped the runner, its process group id may belong to
        # another group. Whether the run ends killed is decided from the exit status, not from here.
        if child.returncode is None:
            child.kill_tree()

    async def watchdog(self, started: float) -> None:
        while True:
            await asyncio.sleep(_POLL_SECONDS)
            now = time.monotonic()
            if self.result is not None:
                return
            if self.cancel.is_set():
                await self.request_stop(StopReason.CALLER)
            if now - started >= self.limits.run_timeout:
                await self.request_stop(StopReason.RUN_TIMEOUT)
            silent = now - self.last_event
            if not self.silence_announced and silent >= self.limits.silence_announce:
                self.silence_announced = True
                self.notice(
                    Notice(
                        "run.silent",
                        problem=f"The run has sent no event for {silent:.0f}s.",
                        fix="Wait, or cancel the run if it seems stuck. troupe stops it at its "
                        "time limit.",
                        details={"seconds": round(silent, 1)},
                    )
                )

    async def drain_stderr(self) -> None:
        stream = self._child().stderr
        masked = self.mask.stream()
        while chunk := await stream.read(64 * 1024):
            if self.stderr is not None:
                self.stderr.add(masked.feed(chunk))
        if self.stderr is not None:
            self.stderr.add(masked.finish())


def _start_error(code: str, problem: str, fix: str, **details: object) -> TroupeError:
    return TroupeError(code, problem=problem, fix=fix, details=dict(details))


async def run_actor(
    command: RunnerCommand,
    request: RunRequest,
    *,
    store: ArtifactStore,
    effect: EffectCheck,
    audit: Audit,
    limits: RunLimits | None = None,
    on_event: EventCallback | None = None,
    on_announce: AnnounceCallback | None = None,
    on_message: MessageCallback | None = None,
    cancel: asyncio.Event | None = None,
    scratch_root: Path | None = None,
) -> RunOutcome:
    """Run one actor through a runner and return the run's one outcome.

    Unless the request names one, the run gets a scratch directory, made under ``scratch_root``
    (default: the platform's temporary directory) and removed when the run ends, or kept, and
    named in the outcome, when it pauses (runner-resume design D7). A run offered pausing tools
    also gets a state directory there for its conversation, always removed.

    Set ``cancel`` to cancel the run. The effect check and the audit have no default: a run with
    nothing to check passes NoEffectExpected, and one with no workspace to audit NoAudit.
    """
    if not p.RUN_ID_PATTERN.match(request.run_id):
        raise ValueError(f"run id {request.run_id!r} isn't a canonical lowercase UUID")
    if request.scratch is not None:
        return await _run_actor(
            command,
            request,
            store,
            effect,
            audit,
            limits,
            on_event,
            on_announce,
            on_message,
            cancel,
            scratch_root,
        )
    scratch = await asyncio.to_thread(make_scratch, scratch_root)
    outcome: RunOutcome | None = None
    try:
        outcome = await _run_actor(
            command,
            replace(request, scratch=scratch),
            store,
            effect,
            audit,
            limits,
            on_event,
            on_announce,
            on_message,
            cancel,
            scratch_root,
        )
        return outcome
    finally:
        if outcome is None or outcome.outcome is not Outcome.PAUSED:
            notice = await asyncio.to_thread(remove_scratch, scratch)
            if notice is not None and on_announce is not None:
                on_announce(notice)


def make_scratch(root: Path | None = None) -> Path:
    """A new, empty scratch directory for one run, under ``root`` or the platform's temporary
    directory (spec: effects; declared-effects design D6). 0700 on POSIX."""
    base = root if root is not None else defaults.run_scratch_root()
    return Path(tempfile.mkdtemp(prefix=defaults.RUN_SCRATCH_PREFIX, dir=base))


def remove_scratch(scratch: Path) -> Notice | None:
    """Remove a run's scratch directory and all it holds. A failure is a notice naming it, never a
    failed run: nothing in it was ever the theatre's."""
    try:
        shutil.rmtree(scratch)
    except FileNotFoundError:
        return None
    except OSError as error:
        return Notice(
            "run.scratch-not-removed",
            problem=f"The run's scratch directory {scratch} couldn't be removed: "
            f"{error.strerror or type(error).__name__}.",
            fix=f"Remove {scratch} yourself once nothing is using it; nothing in it is needed.",
            path=str(scratch),
            details={"scratch": str(scratch)},
        )
    return None


def is_scratch(recorded: str) -> bool:
    """Whether ``recorded``, a scratch directory's path as an event holds it, names one troupe
    makes: absolute, with no ``..``, directly in the scratch root (both resolved, so a root
    through a symlink matches), its name starting with the scratch prefix. Anything else isn't
    troupe's to remove or to run an agent in (runner-resume D10, D12; review of 4d7cbb0d)."""
    path = Path(recorded)
    if not path.is_absolute() or ".." in path.parts:
        return False
    root = os.path.normcase(defaults.run_scratch_root().resolve())
    return os.path.normcase(path.parent.resolve()) == root and path.name.startswith(
        defaults.RUN_SCRATCH_PREFIX
    )


def remove_recorded_scratch(recorded: str) -> Notice | None:
    """Remove the scratch directory an event recorded, as ``remove_scratch`` does, only when it
    names one troupe makes; else leave it, with a notice naming it."""
    if not is_scratch(recorded):
        return Notice(
            "run.scratch-not-removed",
            problem=f"The run's recorded scratch directory {recorded} isn't one troupe makes (in "
            f"{defaults.run_scratch_root()}, named {defaults.RUN_SCRATCH_PREFIX}...), so it "
            "was left as it is.",
            fix=f"Look at {recorded} and remove it yourself only if it holds nothing you need.",
            path=recorded,
            details={"scratch": recorded},
        )
    return remove_scratch(Path(recorded))


async def _run_actor(
    command: RunnerCommand,
    request: RunRequest,
    store: ArtifactStore,
    effect: EffectCheck,
    audit: Audit,
    limits: RunLimits | None,
    on_event: EventCallback | None,
    on_announce: AnnounceCallback | None,
    on_message: MessageCallback | None,
    cancel: asyncio.Event | None,
    scratch_root: Path | None = None,
) -> RunOutcome:
    limits = limits or RunLimits()
    run = _Run(command, request, store, effect, limits, on_event, on_announce, on_message, cancel)
    if request.pausing or request.resume is not None:
        run.state = await asyncio.to_thread(make_state, scratch_root)
    try:
        return await _supervised(run, request, store, effect, audit, limits)
    finally:
        if run.state is not None:
            await asyncio.to_thread(shutil.rmtree, run.state, True)


async def _supervised(
    run: _Run,
    request: RunRequest,
    store: ArtifactStore,
    effect: EffectCheck,
    audit: Audit,
    limits: RunLimits,
) -> RunOutcome:
    command = run.command
    if run.state is not None and request.resume is not None:
        await asyncio.to_thread((run.state / RESUMED_FILE).write_bytes, request.resume.conversation)
    effect.before()
    audit.before()
    started = time.monotonic()
    try:
        run.child = await processes.start(
            command.argv,
            cwd=command.cwd,
            env=processes.build_environment(defaults.RUNNER_ENVIRONMENT, explicit=command.env),
            line_limit=limits.max_message_bytes,
            search_path=command.search_path,
        )
    except (CommandNotFoundError, OSError) as error:
        name = command.argv[0] if command.argv else ""
        reason = "it wasn't found" if isinstance(error, CommandNotFoundError) else str(error)
        return not_started(
            request.run_id,
            limits,
            _start_error(
                "runner.start-failed",
                f"Couldn't start the runner {name!r}: {reason}.",
                "Check that the runner is installed and that its command is right.",
                command=name,
            ),
        )
    run.transcript = store.open_writer()
    run.stderr = _StderrSink(store.open_writer(), limits.stderr_max_bytes)
    stderr_task = asyncio.get_running_loop().create_task(run.drain_stderr())
    start_error: TroupeError | None = None
    try:
        start_error = await asyncio.wait_for(_start(run), limits.start_timeout)
        if start_error is None:
            await _supervise(run)
    except TimeoutError:
        start_error = _start_error(
            "runner.start-timeout",
            f"The runner didn't answer the handshake within {limits.start_timeout:g}s.",
            "Check the runner starts and reads its standard input; raise "
            "RUNNER_START_TIMEOUT_SECONDS if it is just slow to start.",
            limitSeconds=limits.start_timeout,
        )
    except _Violation as violation:
        run.violation = violation.error
    finally:
        exit_code = await _finish_process(
            run, stop_now=start_error is not None or run.violation is not None
        )
        with contextlib.suppress(Exception):
            await asyncio.wait_for(stderr_task, limits.cancel_grace)
        stderr_task.cancel()
        transcript_ref = run.transcript.finish()
        stderr_ref = run.stderr.finish()
        run._child().release()
    active_ms = round((time.monotonic() - started) * 1000)
    ending = Ending.KILLED if run._child().ended_by_kill(exit_code) else Ending.EXITED
    conversation_ref = _stored_conversation(run, store, start_error)
    # The runner started, so whatever the outcome, the audit says what it changed (spec: effects,
    # "Every run's changes are audited against its declaration"; failed-run-audit design D1).
    findings: AuditFindings | None = audit.after()
    verdict: EffectVerdict | None = None
    outputs_error: TroupeError | None = None
    if run.result is not None and run.result.status == "ok" and start_error is None:
        verdict = combined(
            effect.after(),
            findings.verdict if findings is not None else EffectVerdict(passed=True),
        )
        if request.outputs:
            outputs_error = output_error(
                request.actor or "the actor",
                read_outputs(request.outputs, field="outputs"),
                run.result.outputs,
                request.zone,
            )
    outcome, outcome_error = derive_outcome(
        RunFacts(
            limits=limits,
            ending=ending,
            exit_code=exit_code,
            start_error=start_error,
            violation=run.violation,
            stop=run.stop,
            result=run.result if start_error is None else None,
            effect=verdict,
            outputs=outputs_error,
        )
    )
    result = run.result
    if result is not None and result.outputs is not None and outcome is not Outcome.SUCCEEDED:
        # Only a succeeded run records its outputs (spec: step-tools; design D8).
        result = replace(result, outputs=None)
    paused = outcome is Outcome.PAUSED
    return RunOutcome(
        request.run_id,
        outcome,
        outcome_error,
        result,
        exit_code,
        ending,
        transcript_ref,
        run.transcript_format,
        stderr_ref,
        limits,
        findings,
        conversation=conversation_ref if paused else None,
        scratch=str(request.scratch) if paused and request.scratch is not None else None,
        active_ms=active_ms,
    )


def _stored_conversation(
    run: _Run, store: ArtifactStore, start_error: TroupeError | None
) -> str | None:
    """A paused run's conversation, masked as a transcript record is and put in the store, or
    None for a run that didn't pause. A runner that paused without writing it, or wrote it
    empty, broke the contract (runner-resume design D4)."""
    if run.result is None or run.result.status != "paused":
        return None
    if start_error is not None or run.violation is not None or run.state is None:
        return None
    path = run.state / CONVERSATION_FILE
    try:
        data = path.read_bytes()
    except OSError:
        data = b""
    if not data:
        run.violation = _violation(
            f"it sent a paused result without writing its conversation to {path}"
        ).error
        return None
    return store.put(run.mask.record_bytes(data))


def not_started(run_id: str, limits: RunLimits | None, error: TroupeError) -> RunOutcome:
    """The outcome of a run whose runner never started because of ``error``: could-not-start.
    perform uses it, too, for a run that failed before its runner was started."""
    limits = limits or RunLimits()
    outcome, error_out = derive_outcome(
        RunFacts(limits=limits, ending=Ending.NEVER_STARTED, start_error=error)
    )
    return RunOutcome(
        run_id, outcome, error_out, None, None, Ending.NEVER_STARTED, None, None, None, limits
    )


def framed_record(kind: p.TranscriptKind, data: bytes, *, base64_: bool) -> bytes:
    """One stored line of a transcript whose run used kinds, without its line feed
    (protocol/schemas/transcript-record.schema.json; transcript-record-kinds design D3). ``data``
    is the record's bytes after masking. A record the runner sent as text stays text: masking
    replaces text with text, so the bytes still decode. One sent as base64 is
    base64 of the masked bytes."""
    line: dict[str, str] = {"kind": kind}
    if base64_:
        line["record"] = base64.b64encode(data).decode("ascii")
        line["encoding"] = "base64"
    else:
        line["record"] = data.decode("utf-8")
    return json.dumps(line, ensure_ascii=False, separators=(",", ":")).encode()


async def _await_response(run: _Run, id_: int) -> p.Incoming | None:
    """Read until the response to ``id_`` arrives; None if the runner ended its output first."""
    future = run.responses[id_]
    while not future.done():
        if await run.read() is None:
            return None
    return future.result()


async def _start(run: _Run) -> TroupeError | None:
    """The handshake and run/start. Returns the error that kept the run from starting, if any."""
    host = p.Named("troupe", version("troupe"))
    id_ = await run.send(
        "initialize", p.InitializeParams([p.PROTOCOL_VERSION], host, list(OFFERED_CAPABILITIES))
    )
    answer = await _await_response(run, id_)
    if answer is None:
        return _start_error(
            "runner.start-failed",
            "The runner ended before answering the handshake.",
            "Check the runner's standard error for why it stopped.",
        )
    if answer.error is not None:
        data = answer.error.data
        code = (
            "runner.incompatible"
            if data.code == "runner.unsupported-version"
            else ("runner.start-failed")
        )
        return _start_error(
            code,
            f"The runner refused the handshake: {data.problem}",
            data.fix,
            runnerError=data.to_data(),
        )
    try:
        result = p.InitializeResult.from_data(answer.result)
    except p.ProtocolError as error:
        raise _violation(str(error), run.line_number) from error
    if result.protocol_version != p.PROTOCOL_VERSION:
        raise _violation(
            f"it chose protocol version {result.protocol_version}, which troupe didn't offer",
            run.line_number,
        )
    unoffered = sorted(set(result.capabilities) - set(OFFERED_CAPABILITIES))
    if unoffered:
        raise _violation(
            f"it named capabilities troupe didn't offer ({', '.join(unoffered)})", run.line_number
        )
    if p.TRANSCRIPT_KINDS_CAPABILITY in result.capabilities:
        run.transcript_format = TranscriptFormat.KINDS
    refused = _capabilities_refusal(run, result)
    if refused is not None:
        return refused
    id_ = await run.send("run/start", _run_start_params(run))
    answer = await _await_response(run, id_)
    if answer is None:
        return _start_error(
            "runner.start-failed",
            "The runner ended before answering run/start.",
            "Check the runner's standard error for why it stopped.",
        )
    if answer.error is not None:
        data = answer.error.data
        return _start_error(
            "runner.start-failed",
            f"The runner refused the run: {data.problem}",
            data.fix,
            runnerError=data.to_data(),
        )
    try:
        started = p.RunStartResult.from_data(answer.result)
    except p.ProtocolError as error:
        raise _violation(str(error), run.line_number) from error
    if started.run_id != run.request.run_id:
        raise _violation(
            f"it answered run/start for run {started.run_id}, not this run", run.line_number
        )
    return None


def _capabilities_refusal(run: _Run, result: p.InitializeResult) -> TroupeError | None:
    """The error that keeps a run from starting when its runner didn't take a capability the run
    needs: the step tools for outputs, resume for pausing tools or a carried-on run. Records what
    it took."""
    request = run.request
    if request.outputs and p.STEP_TOOLS_CAPABILITY not in result.capabilities:
        actor = request.actor or "the actor"
        return _start_error(
            "run.step-tools-unsupported",
            f"{actor} declares outputs, but its runner, {result.runner.name}, doesn't offer the "
            "step tools, so nothing could set them.",
            f"Run {actor} on a runner that takes the step-tools capability (troupe's own runners "
            "all do), or remove its outputs.",
            actor=actor,
            runner=result.runner.name,
        )
    run.outputs_sent = bool(request.outputs)
    run.resumes = p.RESUME_CAPABILITY in result.capabilities
    if (request.pausing or request.resume is not None) and not run.resumes:
        offered = ", ".join(tool.name for tool in request.pausing)
        return _start_error(
            "runner.cannot-resume",
            f"The runner {result.runner.name!r} doesn't accept resume, so it can't be offered "
            f"pausing tools ({offered or 'none'}) or carry a paused run on.",
            "Give the actor a runner that accepts resume, such as troupe's ollama, openai, "
            "anthropic, mistralrs or scripted runner, or take the pausing tools off its tools.",
            runner=result.runner.name,
        )
    return None


def _run_start_params(run: _Run) -> p.RunStartParams:
    """run/start's params for the run's request, once the handshake has decided what it carries."""
    request = run.request
    outputs = request.outputs
    pausing, resume = start_fields(run.state, request.pausing, request.resume)
    return p.RunStartParams(
        run_id=request.run_id,
        direction=request.direction,
        workspace=str(request.workspace),
        options=dict(request.options),
        limits=p.StartLimits(run.limits.event_max_bytes),
        effects=request.effects,
        scratch=str(request.scratch),
        on_context_full=request.on_context_full,
        character=request.character,
        runtime=request.runtime,
        outputs={name: dict(output) for name, output in outputs.items()} if outputs else None,
        zone=request.zone if outputs or offers_ask(pausing.tools if pausing else ()) else None,
        pausing=pausing,
        resume=resume,
    )


async def _supervise(run: _Run) -> None:
    """Read the run until the runner ends its output, sending shutdown after the result."""
    watchdog = asyncio.get_running_loop().create_task(run.watchdog(time.monotonic()))
    shutdown_sent = False
    try:
        while True:
            if run.result is not None and not shutdown_sent and not run.stopping:
                shutdown_sent = True
                run.stopping = True
                await run.send("shutdown", p.Empty())
                asyncio.get_running_loop().create_task(run.kill_after_grace())
            if await run.read() is None:
                return
    finally:
        watchdog.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await watchdog


async def _finish_process(run: _Run, *, stop_now: bool) -> int:
    """Make sure the runner has ended, at once after a violation or a failed start, otherwise
    within the grace period of its output ending, and return its exit code. A runner that started
    always has one: this only returns once the process has been waited for."""
    child = run._child()
    if stop_now:
        run.kill()
    child.close_stdin()
    try:
        return await asyncio.wait_for(child.wait(), run.limits.cancel_grace)
    except TimeoutError:
        run.kill()
        return await child.wait()
