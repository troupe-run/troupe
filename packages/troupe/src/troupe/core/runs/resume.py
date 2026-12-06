"""Resuming a paused performance carries it on (spec: pauses, "troupe resume carries a paused
performance on"; pause-and-resume design D8, D9).

``troupe resume`` names a performance paused on a tool step's cue. The flow decider says whether
it may go on: its cue due, or ``--now`` with a reason, cutting it short. Holding the
performance's claim, the resume is decided again and recorded in one batch (the run's
``Run.Resumed``, its ``Run.Ended`` with the tool's output, and the performance's end when that
was its last step and nothing waits to land), and the flow's remaining steps run with perform's
driver, as approve carries a flow on: in the foreground, with config as it was when the
performance started. A Ctrl-C before the batch is recorded records nothing.
"""

import asyncio
import functools

from troupe.core.client import messages as m
from troupe.core.client.dispatch import Send
from troupe.core.client.session import Session
from troupe.core.events.decider import Allowed, refuse_unless_allowed, run_checks, run_effects
from troupe.core.runs import flow
from troupe.core.runs.backends import Backends
from troupe.core.runs.carry_on import _steps_so_far, remaining
from troupe.core.runs.changes import landing, view_of
from troupe.core.runs.flow import FlowState, Ref
from troupe.core.runs.handling import (
    Effects,
    checked_record,
    checks_for,
    read_state,
    recordable,
    resolve_command,
)
from troupe.core.runs.perform import (
    Ready,
    _base,
    _BuiltOn,
    _drive,
    _Prepared,
    land_at_end,
    prepare,
    stopped_says,
)
from troupe.core.runs.plan import Performed
from troupe.core.runs.projections import RunView
from troupe.core.runs.queries import claim_performance, landing_summary, summarise_performance
from troupe.core.runs.rehearsals import rehearsed


async def resume(
    request: m.ResumeRequest, session: Session, send: Send, *, backends: Backends | None = None
) -> m.ResumeResult:
    """Carry on the paused performance ``request.run`` names, once its cue is due, or now."""
    backends = backends or Backends()
    store = await asyncio.to_thread(backends.event_store, session)
    resolved = await asyncio.to_thread(resolve_command, store, request.run)
    ref = resolved.ref
    state, local = await asyncio.to_thread(
        functools.partial(read_state, store, session.theatre, ref.performance, runs=resolved.runs)
    )
    run_checks(checks_for(ref, "resume"), state, local, held=False)
    decided = refuse_unless_allowed(flow.decide(state, _command(ref, session, request)))
    prepared = await prepare(session, send, backends)
    paused = state.run(str(decided.result["run"]))
    step = flow.step_of(paused)
    left = await remaining(prepared, state.performance, step)
    name, rest, direction = left.name, left.steps, left.direction
    base = await _base_of(prepared, state, rest)
    if request.rehearse:
        command = prepared.store.command(via="cli", actor=prepared.person, reason=request.reason)
        recordable(prepared.store, decided.emits, command.in_performance(state.performance))
        if not rest:
            carried = await _nothing_after(prepared, paused, state.performance)
        else:
            carried = m.PerformResult(
                rehearsal=rehearsed(
                    prepared, Performed("flow", name), rest, direction, base, left.inputs
                )
            )
        return m.ResumeResult(run=paused.run_id, rehearsed=True, carried_on=carried)
    theatre = session.theatre
    with stopped_says(prepared, state.performance), claim_performance(theatre, state.performance):
        # Decided again, holding the claim: a discard, or another resume, may have come first.
        fresh, local = await asyncio.to_thread(read_state, store, theatre, state.performance)
        pinned = Ref("run", fresh.performance, paused.run_id)
        run_checks(checks_for(pinned, "resume"), fresh, local, held=True)
        again = refuse_unless_allowed(flow.decide(fresh, _command(pinned, session, request)))
        if session.cancel.requested:
            # Ctrl-C before the resume is recorded: nothing is, and the performance still waits.
            carried = await _nothing_after(prepared, paused, state.performance)
            return m.ResumeResult(run=paused.run_id, rehearsed=False, carried_on=carried)
        await asyncio.to_thread(_record, prepared, fresh, again, request.reason)
        resumed = await asyncio.to_thread(view_of, prepared.store, paused.run_id)
        if not rest:
            # Its last step: land what waits to be kept at the end (D13).
            await asyncio.to_thread(land_at_end, prepared, state.performance)
            summary = resumed.summary("ended")
        else:
            done = await asyncio.to_thread(_steps_so_far, prepared, resumed, step)
            summary = await _drive(
                prepared,
                rest,
                state.performance,
                direction,
                base,
                earlier=done,
                built_on=_built_on(fresh),
                before=resumed.summary("ended"),
                inputs=left.inputs,
            )
    performance = await asyncio.to_thread(
        summarise_performance, prepared.store, state.performance, theatre
    )
    landed = await asyncio.to_thread(
        landing_summary, prepared.store, state.performance, theatre, summary
    )
    return m.ResumeResult(
        run=paused.run_id,
        rehearsed=False,
        carried_on=m.PerformResult(run=summary, performance=performance, landing=landed),
    )


def _command(ref: Ref, session: Session, request: m.ResumeRequest) -> flow.Resume:
    return flow.Resume(ref, at=session.clock(), now=bool(request.now))


async def _base_of(
    prepared: _Prepared, state: FlowState, rest: list[Ready]
) -> tuple[str, str] | None:
    """The commit and prefix the remaining steps' worktrees are made at: the work's holder's, so
    a step built on it starts where it did; with no holder (only tool steps ran), the theatre's
    now, as a flow's first actor step's would be."""
    holder = state.holder
    workspace = holder.workspace if holder is not None else {}
    if "base" in workspace:
        return str(workspace["base"]), str(workspace.get("prefix", ""))
    return await _base(prepared, rest)


def _built_on(state: FlowState) -> _BuiltOn | None:
    """What the next actor step is built on: the work so far, held by the run before the pause
    (a tool step passes it on unchanged, D5)."""
    holder = state.holder
    if holder is None:
        return None
    work = landing(holder.changes() or {}, built=flow.built_on_earlier(holder))
    return _BuiltOn(holder.run_id, work)


def _record(prepared: _Prepared, state: FlowState, decided: Allowed, reason: str | None) -> None:
    """Record the resume's batch as the person resuming it, with their reason."""
    store, session = prepared.store, prepared.session
    command = store.command(via="cli", actor=prepared.person, reason=reason).in_performance(
        state.performance
    )
    effects = Effects(
        store, session.theatre, session, prepared.backends, state, lambda _: None, command
    )
    ready, write = checked_record(store, decided.emits, command)
    run_effects(decided, effects.do, write, effects.notice, ready=ready)


async def _nothing_after(
    prepared: _Prepared, paused: RunView, performance_id: str
) -> m.PerformResult:
    """The performance as it is, still paused: what a rehearsal of a last step, or a Ctrl-C
    before the resume was recorded, gives."""
    performance = await asyncio.to_thread(
        summarise_performance, prepared.store, performance_id, prepared.session.theatre
    )
    return m.PerformResult(run=paused.summary("waiting"), performance=performance)
