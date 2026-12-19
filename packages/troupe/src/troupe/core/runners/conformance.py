"""Conformance checks any runner can be run against (spec: actor-runners; design D13).

Each check starts the runner afresh. ``options`` are the runner's own run/start options for a short
run that succeeds, so the checks work for runners whose behaviour can't be scripted (Claude Code is
given a cheap prompt). A runner that requires a runtime is given one, ``runtime``, in every
run/start; when it has a credential, the command's environment holds it as
TROUPE_RUNTIME_CREDENTIAL, as perform's does, and ``credential`` is that value, masked in the whole
run as perform masks it, and in every check's problem (conformance-runtime design D4). A check
passes or fails with a problem naming what the runner did.

A runner that accepts ``resume`` is also checked pausing and carrying on (runner-resume design D13):
a run offered ``wait``, with ``resume_options`` (its options unless given), must pause on a call to
it and write its conversation; carried on from that conversation, it must start with ``init`` at
``resume.seq`` and then the call's ``tool_result``; and it must refuse a conversation another runner
wrote. A runner whose engine follows a direction is told to call ``wait``; a scripted runner's
``resume_options`` call it.
"""

import asyncio
import contextlib
import json
import uuid
import zoneinfo
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

from troupe.core import defaults, tools
from troupe.core.artifacts import MemoryArtifactStore
from troupe.core.masking import Masker
from troupe.core.runners.effects import NoAudit, NoEffectExpected
from troupe.core.runners.host import (
    OFFERED_CAPABILITIES,
    EventCallback,
    RunnerCommand,
    RunRequest,
    run_actor,
)
from troupe.core.runners.limits import RunLimits
from troupe.core.runners.outcome import Outcome, RunOutcome
from troupe.core.runners.pausing import Resumption
from troupe.core.runners.scratch import make_scratch, remove_scratch
from troupe.core.tools import running
from troupe.core.tools.cues import TimeCue
from troupe.platform import processes
from troupe_plugin_sdk import runner as p

UNKNOWN_OPTION = "troupeConformanceUnknownOption"
"""An option key no runner defines: a runner refuses a key outside its options schema, never
ignoring it (spec: runner-protocol; strict-schemas design D3)."""

RESUME_DIRECTION = "Call the wait tool with for set to 1s. Once it has returned, say done."
"""The direction of the resume checks' run, for a runner whose engine follows one."""

PAUSED_CHECK = "a pause on wait: a paused result, its conversation written"
CARRIED_ON_CHECK = "carried on: init at resume.seq, then the call's tool_result"
FOREIGN_CHECK = "a conversation another runner wrote refused"
RESUME_CHECKS = (PAUSED_CHECK, CARRIED_ON_CHECK, FOREIGN_CHECK)
"""The checks a runner that accepts resume is given, in order."""

FOREIGN_CONVERSATION = json.dumps(
    {"runner": "troupe-conformance-other", "format": 1, "data": {}}
).encode()
"""A conversation file in the SDK's envelope, written by a runner that isn't the one checked."""


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    problem: str | None = None


class _Failed(Exception):  # noqa: N818 - a check's verdict, not a Python failure
    pass


class _Driver:
    """Talks to a runner directly, for checks the run host would never let happen."""

    def __init__(
        self,
        child: processes.ChildProcess,
        limits: RunLimits,
        runtime: p.RunStartRuntime | None = None,
    ) -> None:
        self.child = child
        self.limits = limits
        self.runtime = runtime
        self.next_id = 1
        self.scratches: list[Path] = []

    async def send(self, method: str, params: p.Message) -> int:
        id_ = self.next_id
        self.next_id += 1
        line = json.dumps(p.request(id_, method, params)).encode() + b"\n"
        self.child.stdin.write(line)
        await self.child.stdin.drain()
        return id_

    async def answer(self, id_: int) -> p.Incoming:
        """The response to ``id_``, skipping notifications; fails on anything malformed."""
        while True:
            line = await asyncio.wait_for(
                processes.read_line(self.child.stdout, self.limits.max_message_bytes),
                self.limits.start_timeout,
            )
            if not line:
                raise _Failed(f"the runner ended its output before answering request {id_}")
            try:
                incoming = p.parse_line(line)
            except p.ProtocolError as error:
                raise _Failed(f"it wrote a line that breaks the contract: {error}") from error
            if incoming.method is None:
                if incoming.id != id_:
                    raise _Failed(f"it answered id {incoming.id!r} while troupe waited for {id_}")
                return incoming

    async def exits(self) -> bool:
        try:
            await asyncio.wait_for(self.child.wait(), self.limits.cancel_grace)
        except TimeoutError:
            return False
        return True

    async def initialize(
        self, versions: list[int], capabilities: list[p.Capability] | None = None
    ) -> p.Incoming:
        """The runner's answer to initialize, offering ``capabilities`` (none unless given)."""
        host = p.Named("troupe-conformance", version("troupe"))
        return await self.answer(
            await self.send("initialize", p.InitializeParams(versions, host, capabilities or []))
        )

    async def start(
        self, options: Mapping[str, object], workspace: Path, character: str | None = None
    ) -> p.Incoming:
        scratch = make_scratch()
        self.scratches.append(scratch)
        params = p.RunStartParams(
            run_id=str(uuid.uuid4()),
            direction="conformance check",
            workspace=str(workspace),
            options=dict(options),
            limits=p.StartLimits(self.limits.event_max_bytes),
            effects=p.READ_ONLY_DECLARATION,
            scratch=str(scratch),
            on_context_full="fail",
            character=character,
            runtime=self.runtime,
        )
        return await self.answer(await self.send("run/start", params))


async def _with_runner(
    command: RunnerCommand,
    limits: RunLimits,
    body: Callable[[_Driver], Awaitable[None]],
    runtime: p.RunStartRuntime | None = None,
) -> None:
    child = await processes.start(
        command.argv,
        cwd=command.cwd,
        env=processes.build_environment(defaults.RUNNER_ENVIRONMENT, explicit=command.env),
        line_limit=limits.max_message_bytes,
        search_path=command.search_path,
    )
    driver = _Driver(child, limits, runtime)
    try:
        await body(driver)
    finally:
        child.kill_tree()
        with contextlib.suppress(Exception):
            await asyncio.wait_for(child.wait(), limits.cancel_grace)
        child.release()
        for scratch in driver.scratches:
            remove_scratch(scratch)


def _started(answer: p.Incoming, step: str) -> None:
    if answer.error is not None:
        raise _Failed(f"it refused {step}: {answer.error.data.problem}")


async def check_runner(
    command: RunnerCommand,
    options: Mapping[str, object],
    *,
    workspace: Path,
    limits: RunLimits | None = None,
    runtime: p.RunStartRuntime | None = None,
    credential: str | None = None,
    resume_options: Mapping[str, object] | None = None,
) -> list[CheckResult]:
    """Run every conformance check against the runner ``command``. ``resume_options`` are the
    options of the resume checks' run, for a runner that accepts resume; ``options`` when not
    given."""
    limits = limits or RunLimits(run_timeout=120.0)
    masker = Masker(credential)

    async def handshake(driver: _Driver) -> None:
        answer = await driver.initialize([p.PROTOCOL_VERSION])
        _started(answer, "initialize")
        try:
            result = p.InitializeResult.from_data(answer.result)
        except p.ProtocolError as error:
            raise _Failed(f"its initialize answer breaks the contract: {error}") from error
        if result.protocol_version != p.PROTOCOL_VERSION:
            raise _Failed(f"it chose version {result.protocol_version}, which wasn't offered")
        if result.capabilities:
            raise _Failed(f"it named capabilities that weren't offered: {result.capabilities}")

    async def version_refusal(driver: _Driver) -> None:
        answer = await driver.initialize([9999])
        if answer.error is None:
            raise _Failed("it accepted protocol version 9999, which no runner supports")
        # A refused initialize isn't a handshake, so one offering a version it speaks is answered
        # (spec: runner-protocol, "A second initialize is refused").
        again = await driver.initialize([p.PROTOCOL_VERSION])
        if again.error is not None:
            raise _Failed(
                f"it refused initialize offering version {p.PROTOCOL_VERSION} after one it refused "
                f"for its versions ({again.error.data.code}): a refused initialize isn't a "
                "handshake"
            )

    async def second_initialize(driver: _Driver) -> None:
        # The first handshake stands (spec: runner-protocol, "A second initialize is refused";
        # host-robustness design D4): offered troupe's capabilities, then none.
        first = await driver.initialize([p.PROTOCOL_VERSION], list(OFFERED_CAPABILITIES))
        _started(first, "initialize")
        answer = await driver.initialize([p.PROTOCOL_VERSION])
        if answer.error is None:
            raise _Failed(
                f"it answered a second initialize, which it refuses with {p.ALREADY_INITIALIZED}"
            )
        if answer.error.data.code != p.ALREADY_INITIALIZED:
            raise _Failed(
                f"it refused a second initialize with {answer.error.data.code}, not "
                f"{p.ALREADY_INITIALIZED}"
            )
        _started(await driver.start(options, workspace), "run/start after a second initialize")

    async def second_start(driver: _Driver) -> None:
        _started(await driver.initialize([p.PROTOCOL_VERSION]), "initialize")
        _started(await driver.start(options, workspace), "run/start")
        if (await driver.start(options, workspace)).error is None:
            raise _Failed("it accepted a second run/start in the same process")

    async def unknown_option(driver: _Driver) -> None:
        _started(await driver.initialize([p.PROTOCOL_VERSION]), "initialize")
        answer = await driver.start({**options, UNKNOWN_OPTION: True}, workspace)
        if answer.error is None:
            raise _Failed(
                f"it accepted the option {UNKNOWN_OPTION!r}, which no runner defines, instead of "
                "refusing it"
            )

    async def character(driver: _Driver) -> None:
        # A run/start's character is the contract's own field: no runner may refuse it as unknown.
        _started(await driver.initialize([p.PROTOCOL_VERSION]), "initialize")
        _started(
            await driver.start(options, workspace, "You are a conformance check."), "run/start"
        )

    async def cancel(driver: _Driver) -> None:
        _started(await driver.initialize([p.PROTOCOL_VERSION]), "initialize")
        start = await driver.start(options, workspace)
        _started(start, "run/start")
        run_id = p.RunStartResult.from_data(start.result).run_id
        answer = await driver.answer(await driver.send("run/cancel", p.RunCancelParams(run_id)))
        if answer.error is not None:
            raise _Failed(f"it refused run/cancel: {answer.error.data.problem}")
        if not await driver.exits():
            raise _Failed(f"it didn't exit within {limits.cancel_grace:g}s of run/cancel")

    async def end_of_input(driver: _Driver) -> None:
        _started(await driver.initialize([p.PROTOCOL_VERSION]), "initialize")
        _started(await driver.start(options, workspace), "run/start")
        driver.child.close_stdin()

        async def drain_then_exit() -> None:
            while await processes.read_line(driver.child.stdout, limits.max_message_bytes):
                pass
            await driver.child.wait()

        try:
            await asyncio.wait_for(drain_then_exit(), limits.cancel_grace)
        except TimeoutError:
            raise _Failed(
                f"it didn't exit within {limits.cancel_grace:g}s of its input closing"
            ) from None

    results: list[CheckResult] = []
    checks: list[tuple[str, Callable[[_Driver], Awaitable[None]]]] = [
        ("handshake", handshake),
        ("version refusal", version_refusal),
        ("second initialize refused", second_initialize),
        ("second run/start refused", second_start),
        ("unknown option refused", unknown_option),
        ("run/start with a character accepted", character),
        ("cancel acknowledged, then exit", cancel),
        ("exit on end of input", end_of_input),
    ]
    for name, body in checks:
        try:
            await _with_runner(command, limits, body, runtime)
        except (_Failed, TimeoutError, OSError) as failure:
            problem = str(failure) or f"it didn't answer within {limits.start_timeout:g}s"
            results.append(CheckResult(name, False, masker.text(problem)))
        else:
            results.append(CheckResult(name, True))

    outcome = await run_actor(
        command,
        RunRequest(
            str(uuid.uuid4()),
            "conformance check",
            workspace,
            options,
            runtime=runtime,
            credential=credential,
        ),
        store=MemoryArtifactStore(),
        effect=NoEffectExpected(),
        audit=NoAudit(),
        limits=limits,
    )
    whole_run: str | None = None
    if outcome.outcome is not Outcome.SUCCEEDED:
        whole_run = f"the run ended {outcome.outcome}"
        if outcome.error is not None:
            whole_run += f": {outcome.error.problem}"
    results.append(
        CheckResult(
            "a whole run: init first, seq, result, shutdown",
            whole_run is None,
            masker.text(whole_run) if whole_run is not None else None,
        )
    )
    if await _accepts_resume(command, limits, runtime):
        checked = await _resume_checks(
            command,
            resume_options if resume_options is not None else options,
            workspace=workspace,
            limits=limits,
            runtime=runtime,
            credential=credential,
        )
        results.extend(
            CheckResult(name, problem is None, None if problem is None else masker.text(problem))
            for name, problem in zip(RESUME_CHECKS, checked, strict=True)
        )
    return results


async def _accepts_resume(
    command: RunnerCommand, limits: RunLimits, runtime: p.RunStartRuntime | None
) -> bool:
    """Whether the runner names ``resume`` when offered troupe's capabilities. A runner whose
    handshake breaks doesn't: the handshake check already says why."""
    accepted: list[p.Capability] = []

    async def body(driver: _Driver) -> None:
        answer = await driver.initialize([p.PROTOCOL_VERSION], list(OFFERED_CAPABILITIES))
        if answer.error is None:
            accepted.extend(p.InitializeResult.from_data(answer.result).capabilities)

    try:
        await _with_runner(command, limits, body, runtime)
    except _Failed, TimeoutError, OSError, p.ProtocolError:
        return False
    return p.RESUME_CAPABILITY in accepted


def _ended(outcome: RunOutcome) -> str:
    said = f"ended {outcome.outcome}"
    return said if outcome.error is None else f"{said}: {outcome.error.problem}"


def _waited(pause: p.PauseCall) -> str:
    """A result for the wait the run paused on, as troupe gives it when carrying the run on once
    it's due: the tool's output, from the call's inputs as troupe reads them (runner-resume D4,
    D10). The machine's zone is never asked: nothing mid-step reads it (D2)."""
    inputs = tools.mid_step_inputs(pause.tool, pause.input, roles=None)
    now = datetime.now(UTC)
    context = running.ToolContext(now, lambda: zoneinfo.ZoneInfo("UTC"), None, str(uuid.uuid4()))
    started = running.start(pause.tool, inputs, context)
    if isinstance(started, running.Done):
        output = started.output
    elif isinstance(started, running.Pause) and isinstance(started.cue, TimeCue):
        output = running.resume(pause.tool, inputs, started.cue, started.cue.until, early=False)
    else:
        raise TypeError(f"{pause.tool} pauses on a time mid-step")
    return json.dumps(running.output_data(output), separators=(",", ":"))


async def _resume_checks(
    command: RunnerCommand,
    options: Mapping[str, object],
    *,
    workspace: Path,
    limits: RunLimits,
    runtime: p.RunStartRuntime | None,
    credential: str | None,
) -> tuple[str | None, str | None, str | None]:
    """Each resume check's problem, in RESUME_CHECKS' order, or None for one that passed."""
    store = MemoryArtifactStore()
    run_id = str(uuid.uuid4())
    pausing = (tools.pausing_tool("wait"),)

    async def run(
        resume: Resumption | None, scratch: Path | None, on_event: EventCallback | None = None
    ) -> RunOutcome:
        request = RunRequest(
            run_id,
            RESUME_DIRECTION,
            workspace,
            options,
            scratch=scratch,
            runtime=runtime,
            credential=credential,
            pausing=pausing,
            resume=resume,
        )
        return await run_actor(
            command,
            request,
            store=store,
            effect=NoEffectExpected(),
            audit=NoAudit(),
            limits=limits,
            on_event=on_event,
        )

    paused = await run(None, None)
    scratch = None if paused.scratch is None else Path(paused.scratch)
    try:
        ended_on = paused.result
        pause = None if ended_on is None else ended_on.pause
        if (
            paused.outcome is not Outcome.PAUSED
            or paused.conversation is None
            or ended_on is None
            or pause is None
        ):
            problem = f"the run offered wait {_ended(paused)}, not paused on a call to wait"
            unpaused = "it didn't pause, so there was nothing to carry on"
            return problem, unpaused, unpaused
        seq = ended_on.seq + 1
        call = p.ResumedCall(call_id=pause.call_id, tool=pause.tool)
        result = p.CallResult(content=_waited(pause), is_error=False)
        events: list[p.RunEvent] = []

        async def collect(event: p.RunEvent) -> None:
            events.append(event)

        conversation = store.read(paused.conversation)
        carried = await run(Resumption(conversation, call, result, seq), scratch, collect)
        carried_on: str | None = None
        if carried.outcome not in {Outcome.SUCCEEDED, Outcome.PAUSED}:
            carried_on = f"the run carried on {_ended(carried)}"
        elif len(events) < 2 or not (
            isinstance(events[1], p.ToolResultEvent) and events[1].call_id == pause.call_id
        ):
            sent = ", ".join(str(event.TYPE) for event in events[:2]) or "nothing"
            carried_on = (
                f"carried on, it sent {sent}, not init then the tool_result for call "
                f"{pause.call_id!r}"
            )
        foreign = await run(Resumption(FOREIGN_CONVERSATION, call, result, seq), scratch)
        refused: str | None = None
        if foreign.outcome is not Outcome.COULD_NOT_START:
            refused = (
                f"given a conversation another runner wrote, the run {_ended(foreign)}, not "
                "refused at run/start"
            )
        return None, carried_on, refused
    finally:
        if scratch is not None:
            remove_scratch(scratch)
