"""An actor's run in parts: what a mid-step pause records, and what the next part starts from
(spec: pauses, "An agent's pausing call pauses its own run"; runner-resume design D8, D9, D10).

A runner process that ends with a ``paused`` result is one part of its run. troupe works out the
pausing call's cue as a tool step's start does (``running.start`` on the call's mid-step inputs),
records the pause with what the part used, and either stops (the performance waits) or, when the
cue is already due, carries the run on at once with the tool's output as the call's result.
"""

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from troupe.core import tools
from troupe.core.errors import TroupeError
from troupe.core.notices import Notice
from troupe.core.runners.host import remove_scratch
from troupe.core.runners.limits import RunLimits
from troupe.core.runners.outcome import Outcome, RunOutcome
from troupe.core.runners.pausing import Resumption
from troupe.core.runs.recording import _Recorder
from troupe.core.tools import running
from troupe.core.tools.cues import TimeCue
from troupe.core.vcs import SharedState, Vcs
from troupe.core.workspaces import Worktree, shared_data, snapshot
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk import values

_LEAST_SECONDS = 0.001
"""The run timeout a part gets when its earlier parts used all of it: it times out at once."""


@dataclass(frozen=True)
class MidStepPause:
    """A part's pause on a pausing tool's call: its cue, Run.Paused's actor form (``mid_step``),
    and, when the cue is already due, the tool's output, which the next part starts from."""

    call: p.PauseCall
    cue: dict[str, Any]
    mid_step: dict[str, Any]
    output: running.Output | None
    """The tool's output when it's due at once; None when the run waits."""

    @property
    def due(self) -> bool:
        return self.output is not None


async def record_pause(
    recorder: _Recorder,
    outcome: RunOutcome,
    context: running.ToolContext,
    worktree: Worktree | None,
    shared_before: tuple[Vcs, SharedState] | None,
    announce: Callable[[Notice], None],
) -> MidStepPause:
    """Record a paused part's pause, with the shared-state changes it made when it's a worktree
    run's (``shared_before``: the VCS and its snapshot before the run), and troupe's resume when
    it's due at once."""
    shared = None
    if shared_before is not None:
        shared = await asyncio.to_thread(_shared_now, *shared_before, announce)
    paused = mid_step_pause(outcome, context, worktree=worktree, shared=shared)
    await recorder.pause(paused.cue, paused.mid_step, due=paused.due)
    return paused


def _shared_now(
    vcs: Vcs, before: SharedState, announce: Callable[[Notice], None]
) -> dict[str, Any] | None:
    """What changed in the shared state since ``before``; None when nothing did, or it can't be
    read (the run's end records that)."""
    try:
        changes = before.compare(snapshot(vcs, announce))
    except TroupeError:
        return None
    return None if changes.empty else shared_data(changes)


def mid_step_pause(
    outcome: RunOutcome,
    context: running.ToolContext,
    *,
    worktree: Worktree | None,
    shared: dict[str, Any] | None,
) -> MidStepPause:
    """The pause a paused part records. Its cue is the tool's, at ``context.now``, the instant
    troupe received the paused result (design D8). The host has checked the call's input
    parses, so a refusal here is a fault."""
    result = outcome.result
    if result is None or result.pause is None or None in (outcome.conversation, outcome.scratch):
        raise ValueError("a paused part has a paused result, its conversation and its scratch")
    call = result.pause
    inputs = tools.mid_step_inputs(call.tool, call.input)
    started = running.start(call.tool, inputs, context)
    if isinstance(started, running.Failed):
        raise TypeError(f"{call.tool} can't fail as it starts mid-step")
    output = started.output if isinstance(started, running.Done) else None
    cue = started.cue if isinstance(started, running.Pause) else _due_at(started.output)
    mid_step: dict[str, Any] = {
        "call": {"callId": call.call_id, "tool": call.tool, "input": tools.inputs_data(inputs)},
        "conversation": outcome.conversation,
        "part": part_data(outcome, shared),
        "scratch": outcome.scratch,
    }
    if worktree is not None:
        trees = {"baseline": worktree.baseline}
        if worktree.own_baseline is not None:
            trees["ownBaseline"] = worktree.own_baseline
        mid_step["workspace"] = trees
    return MidStepPause(call, cue.to_data(), mid_step, output)


def _due_at(output: running.Output) -> TimeCue:
    """The cue a tool due at once was due at: its output's ``due``."""
    due = output["due"]
    if not isinstance(due, values.DateTimeValue):
        raise TypeError("a time tool's output names when it was due")
    return TimeCue(due.value)


def part_data(outcome: RunOutcome, shared: dict[str, Any] | None) -> dict[str, Any]:
    """What a paused part used, as Run.Paused's ``part`` records it: Run.Ended's runner fields,
    its active time, and the shared-state changes it made (design D8)."""
    data = outcome.to_data()
    for key in ("runId", "outcome", "error"):
        data.pop(key, None)
    data["activeMs"] = outcome.active_ms or 0
    if shared:
        data["shared"] = shared
    return data


def resumption(paused: MidStepPause, outcome: RunOutcome, conversation: bytes) -> Resumption:
    """What the next part starts from: the conversation, the call, the tool's output as the
    call's result (compact JSON, design D4), and the seq after the paused result."""
    if paused.output is None or outcome.result is None:
        raise ValueError("only a pause already due is carried on at once")
    content = json.dumps(running.output_data(paused.output), separators=(",", ":"))
    return Resumption(
        conversation,
        p.ResumedCall(call_id=paused.call.call_id, tool=paused.call.tool),
        p.CallResult(content=content, is_error=False),
        outcome.result.seq + 1,
    )


def remaining(limits: RunLimits | None, active_ms: int) -> RunLimits | None:
    """``limits`` for a part after parts that ran ``active_ms`` between them: the run's timeout
    less that, and a part with nothing left times out at once (design D9). The first part's are
    ``limits`` as given (None: the defaults)."""
    if active_ms == 0:
        return limits
    limits = limits or RunLimits()
    left = limits.run_timeout - active_ms / 1000
    return replace(limits, run_timeout=max(left, _LEAST_SECONDS))


def merged_audit(earlier: list[dict[str, Any]], last: dict[str, Any] | None) -> dict[str, Any]:
    """The run's audit: each part's findings merged, so the end's covers the whole run (design
    D10). An error in any part stands, since the run's audit is then incomplete."""
    found = [*earlier, *([last] if last is not None else [])]
    for audit in found:
        if "error" in audit:
            return audit
    changes = {
        json.dumps(change, sort_keys=True): change
        for audit in found
        for change in audit.get("outside", [])
    }
    return {"outside": sorted(changes.values(), key=lambda change: str(change["path"]))}


type Part = Callable[[Resumption | None, Path | None, int], Awaitable[RunOutcome]]
"""Runs one runner process of the run: the first with no resumption, or one carrying it on, in
the kept scratch directory, after earlier parts that ran for the given milliseconds."""


@dataclass(frozen=True)
class Parts:
    """How a run's parts ran: the last part's outcome, whether the run now waits on a pause, and
    each earlier part's audit, which the end merges into its own."""

    outcome: RunOutcome
    waits: bool
    audits: list[dict[str, Any]]


async def run_parts(
    part: Part,
    recorder: _Recorder,
    context: Callable[[], running.ToolContext],
    read: Callable[[str], bytes],
    worktree: Worktree | None,
    shared_before: tuple[Vcs, SharedState] | None,
    announce: Callable[[Notice], None],
    waiting: Callable[[MidStepPause], None],
) -> Parts:
    """Run the run's parts until one ends it or pauses on a cue that isn't due: each pause is
    recorded, and one due at once is carried on in a next part straight away (design D8, D10).
    ``waiting`` is told of the pause the run then waits on. The scratch directory kept across
    parts is removed once the run ends. A part whose events failed to record isn't paused: its
    outcome comes back as it is, for perform to say so."""
    outcome = await part(None, None, 0)
    audits: list[dict[str, Any]] = []
    active_ms = 0
    scratch: Path | None = None
    while outcome.outcome is Outcome.PAUSED and recorder.failure is None:
        paused = await record_pause(recorder, outcome, context(), worktree, shared_before, announce)
        if not paused.due:
            waiting(paused)
            return Parts(outcome, True, audits)
        if outcome.audit is not None:
            audits.append(outcome.audit.to_data())
        active_ms += outcome.active_ms or 0
        scratch = Path(outcome.scratch) if outcome.scratch is not None else None
        conversation = await asyncio.to_thread(read, str(outcome.conversation))
        outcome = await part(resumption(paused, outcome, conversation), scratch, active_ms)
    if scratch is not None and outcome.outcome is not Outcome.PAUSED:
        notice = await asyncio.to_thread(remove_scratch, scratch)
        if notice is not None:
            announce(notice)
    return Parts(outcome, False, audits)
