"""An actor's run in parts: what a mid-step pause records, and what the next part starts from
(spec: pauses, "An agent's pausing call pauses its own run"; runner-resume design D8, D9, D10).

A runner process that ends with a ``paused`` result is one part of its run. troupe works out the
pausing call's cue as a tool step's start does (``running.start`` on the call's mid-step inputs),
records the pause with what the part used, and either stops (the performance waits) or, when the
cue is already due, carries the run on at once with the tool's output as the call's result.
"""

import asyncio
import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from troupe.core import tools
from troupe.core.errors import TroupeError
from troupe.core.notices import Notice
from troupe.core.runners.effects import Change, audit_failed, outside_declared
from troupe.core.runners.limit_layers import ResolvedLimits
from troupe.core.runners.outcome import Outcome, RunOutcome
from troupe.core.runners.pausing import Resumption
from troupe.core.runners.scratch import remove_scratch
from troupe.core.runs.recording import _Recorder
from troupe.core.sources.observe import Checked, Observation
from troupe.core.tools import Recorded, running, wait_for
from troupe.core.tools.cues import Cue, TimeCue
from troupe.core.vcs import SharedState, Vcs
from troupe.core.workspaces import Worktree, shared_data, snapshot
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk import values
from troupe_plugin_sdk.effects import Effects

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
    shared_now: SharedState | None = None
    """The shared state when the pause was recorded, which the next part's changes are read
    from; None when it isn't a worktree run's, or couldn't be read."""
    observed: Observation | None = None
    """What a wait-for's source answered as the agent called it (wait-for design D3)."""
    notice: Notice | None = None
    """A wait-for's notice: ``wait-for.not-checked`` when the run waits unchecked, or
    ``wait-for.no-such-pr`` when the call gets an error result (wait-for design D7)."""
    error: str | None = None
    """The error the call gets as its result, at once: a wait-for whose pull request isn't
    there; None otherwise (wait-for design D7)."""

    @property
    def due(self) -> bool:
        return self.output is not None or self.error is not None


type Observer = Callable[[Mapping[str, Recorded]], Awaitable[Checked]]
"""Asks a wait-for's source what its inputs ask, once (wait-for design D3)."""


def _never(_: Mapping[str, Recorded]) -> Awaitable[Checked]:
    raise ValueError("this run has no source to ask")


async def record_pause(
    recorder: _Recorder,
    outcome: RunOutcome,
    context: running.ToolContext,
    worktree: Worktree | None,
    shared_before: tuple[Vcs, SharedState] | None,
    announce: Callable[[Notice], None],
    expected: dict[str, str] | None = None,
    observe: Observer = _never,
) -> MidStepPause | running.Failed:
    """Record a paused part's pause, with the shared-state changes it made when it's a worktree
    run's (``shared_before``: the VCS and its snapshot when the part started), the expected files'
    state at the run's start (``expected``), and troupe's resume when it's due at once. A tool
    that fails as it starts records no pause: the run ends ``failed`` (mid-step-ask design D5).
    A wait-for asks its source first (``observe``), and what it saw is recorded with the pause
    (wait-for design D3, D5, D7)."""
    call = outcome.result.pause if outcome.result is not None else None
    if call is not None and running.observes(call.tool):
        inputs = tools.mid_step_inputs(call.tool, call.input, roles=None)
        # A question's limits don't limit a wait: the waitFor settings do (wait-for design D9).
        context = replace(context, observed=await observe(inputs), limits=context.waiting)
    now, shared = None, None
    if shared_before is not None:
        now, shared = await asyncio.to_thread(_shared_now, *shared_before, announce)
    paused = mid_step_pause(outcome, context, worktree=worktree, shared=shared, expected=expected)
    if isinstance(paused, running.Failed):
        return paused
    await recorder.pause(
        paused.cue,
        paused.mid_step,
        due=paused.due,
        observed=paused.observed,
        notice=paused.notice,
        failed=paused.error is not None,
    )
    return replace(paused, shared_now=now)


def _shared_now(
    vcs: Vcs, before: SharedState, announce: Callable[[Notice], None]
) -> tuple[SharedState | None, dict[str, Any] | None]:
    """The shared state now, and what changed in it since ``before``: None when nothing did; both
    None when it can't be read (the next part's changes are then read from ``before``)."""
    try:
        now = snapshot(vcs, announce)
    except TroupeError:
        return None, None
    changes = before.compare(now)
    return now, None if changes.empty else shared_data(changes)


def mid_step_pause(
    outcome: RunOutcome,
    context: running.ToolContext,
    *,
    worktree: Worktree | None,
    shared: dict[str, Any] | None,
    expected: dict[str, str] | None = None,
) -> MidStepPause | running.Failed:
    """The pause a paused part records. Its cue is the tool's, at ``context.now``, the instant
    troupe received the paused result (design D8). The host has checked the call's input
    parses, so a refusal here is a fault. An ask whose recommendation fitted at the runner's
    check and no longer fits at troupe's, a moment later across a day bound, gives ``Failed``
    (mid-step-ask design D5)."""
    result = outcome.result
    if result is None or result.pause is None or None in (outcome.conversation, outcome.scratch):
        raise ValueError("a paused part has a paused result, its conversation and its scratch")
    call = result.pause
    inputs = tools.mid_step_inputs(call.tool, call.input, roles=None)
    started = running.start(call.tool, inputs, context)
    observed = context.observed if isinstance(context.observed, Observation) else None
    error, notice = None, None
    if isinstance(started, running.Failed):
        if not running.observes(call.tool):
            return started
        # A pull request that isn't there: the agent's call gets the error (design D7).
        notice = started.notice
        error = f"{notice.problem} {notice.fix}"
    output = started.output if isinstance(started, running.Done) else None
    cue: Cue
    if isinstance(started, running.Pause):
        cue, notice = started.cue, started.notice
    elif isinstance(started, running.Done) and not running.observes(call.tool):
        cue = _due_at(started.output)
    else:
        # A wait-for seen at once, or whose pull request isn't there: its cue as resolved.
        cue = wait_for.cue_for(wait_for.asked(inputs), observed)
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
    if expected is not None:
        mid_step["expected"] = expected
    return MidStepPause(
        call, cue.to_data(), mid_step, output, observed=observed, notice=notice, error=error
    )


def failed_at_start(outcome: RunOutcome, failed: running.Failed) -> RunOutcome:
    """A paused part whose tool failed as it started: the run's end, ``failed`` with the notice
    as its error. Its paused result isn't kept, since a run's end never records one, and neither
    is its conversation (mid-step-ask design D5)."""
    notice = failed.notice
    error = TroupeError(notice.code, notice.problem, notice.fix, details=dict(notice.details))
    return replace(outcome, outcome=Outcome.FAILED, error=error, result=None, conversation=None)


def _due_at(output: running.Output) -> TimeCue:
    """The cue a tool due at once was due at: its output's ``due``."""
    due = output["due"]
    if not isinstance(due, values.DateTimeValue):
        raise TypeError("a time tool's output names when it was due")
    return TimeCue(due.value)


def part_data(outcome: RunOutcome, shared: dict[str, Any] | None) -> dict[str, Any]:
    """What a paused part used, as Run.Paused's ``part`` records it: Run.Ended's runner fields,
    its active time, and the shared-state changes it made (design D8). Outputs its result carries
    aren't kept, nor the exit it chose: an actor's outputs and exit come only from its run's end
    (D14; step-exits design D3)."""
    data = outcome.to_data()
    for key in ("runId", "outcome", "error"):
        data.pop(key, None)
    if isinstance(data.get("result"), dict):
        data["result"].pop("outputs", None)
        data["result"].pop("exit", None)
    data["activeMs"] = outcome.active_ms or 0
    if shared:
        data["shared"] = shared
    return data


def resumption(paused: MidStepPause, outcome: RunOutcome, conversation: bytes) -> Resumption:
    """What the next part starts from: the conversation, the call, the tool's output as the
    call's result (compact JSON, design D4), and the seq after the paused result."""
    if not paused.due or outcome.result is None:
        raise ValueError("only a pause already due is carried on at once")
    if paused.error is not None:
        result = p.CallResult(content=paused.error, is_error=True)
    else:
        content = json.dumps(running.output_data(paused.output or {}), separators=(",", ":"))
        result = p.CallResult(content=content, is_error=False)
    return Resumption(
        conversation,
        p.ResumedCall(call_id=paused.call.call_id, tool=paused.call.tool),
        result,
        outcome.result.seq + 1,
    )


def remaining(limits: ResolvedLimits, active_ms: int) -> ResolvedLimits:
    """``limits`` for a part after parts that ran ``active_ms`` between them: the run's timeout
    less that, its source kept, and a part with nothing left times out at once (design D9;
    run-limits design D8). The first part's are ``limits`` as given."""
    if active_ms == 0:
        return limits
    left = limits.limits.run_timeout - active_ms / 1000
    return limits.with_value("run_timeout", max(left, _LEAST_SECONDS))


def judged(
    outcome: RunOutcome,
    earlier: list[dict[str, Any]],
    actor: str,
    effects: Effects,
    *,
    in_theatre: bool,
) -> RunOutcome:
    """The last part's ``outcome``, judged against the whole run's audit: a run whose last part
    succeeded fails, as a run in one part would, when an earlier part changed a file outside its
    effects or couldn't be audited. A theatre run's later parts start their audit afresh, so
    only the merged audit sees an earlier part's changes (design D10; review of 4d7cbb0d)."""
    if outcome.outcome is not Outcome.SUCCEEDED or not earlier:
        return outcome
    last = outcome.audit.to_data() if outcome.audit is not None else None
    merged = merged_audit(earlier, last)
    if "error" in merged:
        found = merged["error"]
        error = TroupeError(
            str(found["code"]),
            str(found["problem"]),
            str(found["fix"]),
            path=str(found["path"]) if "path" in found else None,
            details=dict(found.get("details") or {}),
        )
        return replace(outcome, outcome=Outcome.FAILED, error=audit_failed(error))
    if not merged["outside"]:
        return outcome
    changes = [Change.from_data(change) for change in merged["outside"]]
    failure = outside_declared(actor, effects, changes, in_theatre=in_theatre)
    return replace(outcome, outcome=Outcome.FAILED, error=failure)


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
    each earlier part's audit and shared-state changes, which the end merges into its own."""

    outcome: RunOutcome
    waits: bool
    audits: list[dict[str, Any]]
    shared: list[dict[str, Any]] = field(default_factory=list)
    shared_before: SharedState | None = None
    """The shared state the last part's changes are read from: at its latest pause; None: at the
    run's start, or where it was carried on."""


@dataclass(frozen=True)
class Carried:
    """Where a run carried on after a pause starts: the resumption, the scratch directory it
    keeps, the active time its earlier parts ran, and their audits (design D10)."""

    resume: Resumption | None = None
    scratch: Path | None = None
    active_ms: int = 0
    audits: tuple[dict[str, Any], ...] = ()
    expected: dict[str, str] | None = None
    """The expected files' sha256 at the run's start, by configured path, leaving out those that
    didn't exist, as its pause recorded it; None: nothing is expected."""
    shared: tuple[dict[str, Any], ...] = ()
    """The shared-state changes its earlier parts recorded, in order (design D10)."""


async def run_parts(
    part: Part,
    recorder: _Recorder,
    context: Callable[[], running.ToolContext],
    read: Callable[[str], bytes],
    worktree: Worktree | None,
    shared_before: tuple[Vcs, SharedState] | None,
    announce: Callable[[Notice], None],
    waiting: Callable[[MidStepPause], None],
    carried: Carried | None = None,
    *,
    expected: Callable[[], dict[str, str] | None] = lambda: None,
    observe: Observer = _never,
) -> Parts:
    """Run the run's parts until one ends it or pauses on a cue that isn't due: each pause is
    recorded, and one due at once is carried on in a next part straight away (design D8, D10).
    ``carried``: where a run carried on by resume starts, after its earlier parts; None for a
    run's first part. ``waiting`` is told of the pause the run then waits on. The scratch
    directory kept across parts is removed once the run ends, or stops any other way. A part
    whose events failed to record isn't paused: its outcome comes back as it is, for perform to
    say so."""
    start = carried or Carried()
    audits, shared = list(start.audits), list(start.shared)
    active_ms = start.active_ms
    kept = start.scratch
    waits = False
    try:
        outcome = await part(start.resume, kept, active_ms)
        while outcome.outcome is Outcome.PAUSED and recorder.failure is None:
            kept = Path(outcome.scratch) if outcome.scratch is not None else kept
            paused = await record_pause(
                recorder,
                outcome,
                context(),
                worktree,
                shared_before,
                announce,
                expected(),
                observe,
            )
            if isinstance(paused, running.Failed):
                recorder.notice(paused.notice)
                last = shared_before[1] if shared_before is not None else None
                return Parts(failed_at_start(outcome, paused), False, audits, shared, last)
            if not paused.due:
                waits = True
                waiting(paused)
                return Parts(outcome, True, audits)
            if outcome.audit is not None:
                audits.append(outcome.audit.to_data())
            if "shared" in paused.mid_step["part"]:
                shared.append(paused.mid_step["part"]["shared"])
            if shared_before is not None and paused.shared_now is not None:
                # Each part's shared changes are its own, so the end composes them (D10).
                shared_before = (shared_before[0], paused.shared_now)
            active_ms += outcome.active_ms or 0
            conversation = await asyncio.to_thread(read, str(outcome.conversation))
            outcome = await part(resumption(paused, outcome, conversation), kept, active_ms)
        if outcome.outcome is Outcome.PAUSED and outcome.scratch is not None:
            # A paused part whose events failed to record: its pause isn't, so nothing would
            # carry the run on in the scratch directory it kept (review of 4d7cbb0d).
            kept = Path(outcome.scratch)
        last = shared_before[1] if shared_before is not None else None
        return Parts(outcome, False, audits, shared, last)
    finally:
        # Kept only while the run waits; removed once it ends, or stops any other way.
        if kept is not None and not waits:
            notice = await asyncio.to_thread(remove_scratch, kept)
            if notice is not None:
                announce(notice)
