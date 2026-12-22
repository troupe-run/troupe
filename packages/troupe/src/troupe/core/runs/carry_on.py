"""Approving a waiting flow carries it on (spec: flows, "Approving a waiting flow carries it on";
actor-sequences design D7).

At a flow's step before its last, approve lets the step's work go on, recording
Run.ChangesApproved with the person's approval, then runs the flow's remaining steps with perform's
driver: in the foreground, sending perform's updates, with config as it was when the performance
started. At the last step, or for a single run, approve keeps the work as it always has.
"""

import asyncio
import dataclasses
import functools
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from troupe.core.client import messages as m
from troupe.core.client.dispatch import Send
from troupe.core.client.session import Session
from troupe.core.config.stream import config_at
from troupe.core.events import Command, EventStore
from troupe.core.events.decider import (
    HOLDER,
    Allowed,
    refuse_unless_allowed,
    run_checks,
    run_effects,
)
from troupe.core.files import directory_lock
from troupe.core.runners.limit_layers import Flag
from troupe.core.runs import flow, gate, inputs, visits
from troupe.core.runs.backends import Backends
from troupe.core.runs.briefs import Earlier, changed_files
from troupe.core.runs.changes import landing, performance_of, settle_lock, view_of
from troupe.core.runs.flow import FlowState, Ref
from troupe.core.runs.handling import (
    Effects,
    checked_record,
    checks_for,
    pinned_ref,
    read_state,
    recordable,
    resolve_command,
)
from troupe.core.runs.perform import (
    Ready,
    _BuiltOn,
    _drive,
    _earlier,
    _Prepared,
    _readied,
    prepare,
    stopped_says,
)
from troupe.core.runs.performance import Performance
from troupe.core.runs.plan import Performed, plan_steps
from troupe.core.runs.projections import RunView
from troupe.core.runs.queries import (
    claim_performance,
    landing_summary,
    read_runs,
    summarise_performance,
)
from troupe.core.runs.rehearsals import rehearsed
from troupe.core.runs.routes import Routes
from troupe.core.zones import zone_of
from troupe_plugin_sdk import values


async def approve(
    request: m.ApproveRequest, session: Session, send: Send, *, backends: Backends | None = None
) -> m.ApproveResult:
    """Answer a run's open cue: keep its work, or, at a flow's step before its last, let it go on
    and carry the flow on. Decided by the flow decider first, so a step that can't be answered is
    refused before anything is prepared (#553 decider, R5 [31])."""
    backends = backends or Backends()
    store = await asyncio.to_thread(backends.event_store, session)
    resolved = await asyncio.to_thread(resolve_command, store, request.run)
    ref = resolved.ref
    state, local = await asyncio.to_thread(
        functools.partial(read_state, store, session.theatre, ref.performance, runs=resolved.runs)
    )
    run_checks(checks_for(ref, "approve"), state, local, held=False)
    decided = refuse_unless_allowed(flow.decide(state, flow.Approve(ref)))
    if decided.then is None:
        # The answer reads again inside its locks; outside them, it uses this read (design D2).
        kept = await gate.approve(
            request, session, send, backends=backends, read=(resolved, (state, local))
        )
        return m.ApproveResult.from_data(kept.to_data())
    return await _carry_on(request, session, send, backends, ref, state, decided)


async def _cancelled_before_approving(
    store: EventStore, session: Session, view: RunView, files: list[str]
) -> m.ApproveResult:
    """approve's result when Ctrl-C came before its approval was recorded: the step, still
    waiting, as the rest of the flow so far."""
    performance = await asyncio.to_thread(
        summarise_performance, store, performance_of(view), session.theatre
    )
    return m.ApproveResult(
        run=view.run_id,
        files=files,
        rehearsed=False,
        notices=[],
        carried_on=m.PerformResult(run=view.summary("ended"), performance=performance),
    )


def _performance(store: EventStore, performance_id: str) -> Performance:
    loaded = store.load(UUID(performance_id))
    if not isinstance(loaded, Performance):
        raise TypeError(f"performance {performance_id}'s stream doesn't hold a performance")
    return loaded


@dataclass(frozen=True)
class Remaining:
    """What carrying a flow on runs: the flow's name, the step it carries on at and every step that
    one reaches, by id, where each exit goes, the performance's direction, and the inputs its
    start recorded (step-references D5; step-exits design D2)."""

    name: str
    steps: dict[str, Ready]
    at: str
    routes: Routes
    direction: str
    inputs: dict[str, values.Value]

    def after(self, view: RunView) -> tuple[str | None, str]:
        """The step ``view``'s run's exit goes on to, None when it ends the performance, and the
        exit."""
        exited = view.exited or {}
        exit_ = str(exited.get("exit") or "")
        return self.routes.goes_on(self.at, exit_), exit_

    def from_(self, step: str | None) -> list[Ready]:
        """``step`` and every step it reaches, in the order they can run; none for None."""
        if step is None:
            return []
        reached = self.routes.reached_from(step)
        return [ready for sid, ready in self.steps.items() if sid in reached]


async def remaining(
    prepared: _Prepared,
    performance_id: str,
    view: RunView,
    started: Mapping[str, Any] | None = None,
) -> Remaining:
    """What carrying a flow on at ``view``'s run runs, shared by approve and resume
    (pause-and-resume D9): the flow's name, its run's step and every step that reaches, each
    readied with config as at the performance's start, so an edit made while the flow waited
    doesn't change what it runs, and perform's --timeout when it had one, and the performance's
    direction. ``started`` is the start of the run its step carries on mid-step, whose recorded
    pass-through list that step passes (env-passthrough design D4)."""
    store = prepared.store
    performance = _performance(store, performance_id)
    merged = await asyncio.to_thread(config_at, store, performance.config)
    name = str(performance.performed["name"])
    session = prepared.session
    at = visits.step_id_of(view.started)
    if at is None:  # an older troupe's open performance is refused before it's carried on
        raise TypeError(f"run {view.run_id}'s start names no step id")
    _, planned = plan_steps(merged, name, session.clock(), zone_of(session), at=at)
    if performance.timeout is not None:
        # perform's --timeout holds for every step it carries on (run-limits design D4).
        prepared = dataclasses.replace(prepared, flag=Flag(performance.timeout))
    rest = {
        sid: _readied(prepared, planned_step, merged, started if sid == at else None)
        for sid, planned_step in planned.steps.items()
    }
    artifacts = prepared.backends.artifact_store(prepared.session)
    direction = (await asyncio.to_thread(artifacts.read, performance.direction)).decode("utf-8")
    return Remaining(name, rest, at, planned.routes, direction, inputs.read(performance.inputs))


async def _carry_on(
    request: m.ApproveRequest,
    session: Session,
    send: Send,
    backends: Backends,
    ref: Ref,
    state: FlowState,
    decided: Allowed,
) -> m.ApproveResult:
    theatre = session.theatre
    view = state.run(str(decided.result["run"]))
    role = str(decided.result["role"])
    step = flow.step_of(view)
    store = await asyncio.to_thread(backends.event_store, session)
    identity, held = gate.answerer(
        store, view.run_id, role, override=bool(request.override), command="approve"
    )
    prepared = await prepare(session, send, backends)
    store = prepared.store
    artifacts = backends.artifact_store(session)
    left = await remaining(prepared, state.performance, view)
    following, exit_ = left.after(view)
    if following is None:  # approve carries on only an exit that goes on (step-exits D8)
        raise TypeError(f"run {view.run_id}'s exit {exit_} goes on to no step")
    name, rest, direction = left.name, left.from_(following), left.direction
    workspace = view.workspace
    base = (str(workspace["base"]), str(workspace.get("prefix", "")))
    changes = view.changes() or {}
    own = await asyncio.to_thread(artifacts.read, changes["diff"])
    files = list(changed_files(own))
    if request.rehearse:
        # The record's own check, as the approval would run it (#553 review r13, R13-1).
        rehearsing = store.command(via="cli", actor=identity, reason=request.reason)
        recordable(store, decided.emits, rehearsing.in_performance(state.performance))
        rehearsal = rehearsed(prepared, Performed("flow", name), rest, direction, base, left.inputs)
        return m.ApproveResult(
            run=view.run_id,
            files=files,
            rehearsed=True,
            notices=[],
            carried_on=m.PerformResult(rehearsal=rehearsal),
        )
    # Held, at once or not at all, from before the approval until the flow stops again, so
    # nothing settles it, or approves it twice, between the approval and the next step's start
    # (#553 deep review F2; pass 2 P2-3, P2-4).
    with stopped_says(prepared, state.performance), claim_performance(theatre, state.performance):
        # Decided again, holding the claim: a step settled while the claim waited (a reject takes
        # only the settle lock) is refused from the same table, as without a Ctrl-C (#553 deep
        # review pass 8, N8-2).
        # The same run as the first decision: another approve may have carried the flow on to a
        # later step while this one waited for the claim (#553 review r1, R1-1).
        pinned = pinned_ref(state, decided)
        fresh, local = await asyncio.to_thread(read_state, store, theatre, state.performance)
        run_checks(checks_for(pinned, "approve"), fresh, local, held=True)
        refuse_unless_allowed(flow.decide(fresh, flow.Approve(pinned)))
        if session.cancel.requested:
            # Ctrl-C before the approval is recorded: nothing is, and the step still waits
            # (#553 deep review pass 2, P2-2).
            return await _cancelled_before_approving(store, session, fresh.run(view.run_id), files)
        # The approval's command first, so its change is known: went-on names it before it's
        # recorded, and only that record matches it (#553 deep review pass 6, P6-1).
        command = store.command(via="cli", actor=identity, reason=request.reason)
        await asyncio.to_thread(_let_go_on, prepared, pinned, command, held)
        approved = await asyncio.to_thread(view_of, store, view.run_id)
        done = await asyncio.to_thread(_steps_so_far, prepared, view, step)
        work = landing(changes, built=flow.built_on_earlier(view))
        summary = await _drive(
            prepared,
            left.steps,
            following,
            step + 1,
            state.performance,
            direction,
            base,
            earlier=done,
            built_on=_BuiltOn(view.run_id, work),
            before=approved.summary("ended"),
            inputs=left.inputs,
            came_by=exit_,
        )
    performance_summary = await asyncio.to_thread(
        summarise_performance, store, state.performance, theatre
    )
    landed = await asyncio.to_thread(landing_summary, store, state.performance, theatre, summary)
    return m.ApproveResult(
        run=view.run_id,
        files=files,
        rehearsed=False,
        notices=[],
        carried_on=m.PerformResult(run=summary, performance=performance_summary, landing=landed),
    )


def _let_go_on(prepared: _Prepared, ref: Ref, command: Command, held: bool) -> None:
    """Record the step's Run.ChangesApproved as ``command``, under its settle lock, so a second
    answer can't race it: decided again inside the lock, and went-on, an at-record effect, written
    just before the record, so an approve that was beaten, by another approve or a reject, never
    writes it (#553 deep review pass 7, P7-1). The lock is let go before the flow carries on.
    ``held``: whether the person approving holds the cue's role, for the approval (D5)."""
    store, theatre, session = prepared.store, prepared.session.theatre, prepared.session
    run_id = str(ref.run)  # the pinned run: its lock, and the decision, are for it
    with directory_lock(settle_lock(theatre, run_id)):
        again, local = read_state(store, theatre, ref.performance)
        run_checks(checks_for(ref, "approve"), again, local, held=True)
        decided = refuse_unless_allowed(flow.decide(again, flow.Approve(ref)))
        command = command.in_performance(again.performance)
        effects = Effects(
            store, theatre, session, prepared.backends, again, lambda _: None, command
        )
        ready, write = checked_record(store, decided.emits, command, {HOLDER.name: held})
        run_effects(decided, effects.do, write, effects.notice, ready=ready)


def _steps_so_far(prepared: _Prepared, view: RunView, through: int) -> list[Earlier]:
    """The performance's steps up to ``through``, as the steps after them are told about them:
    an actor that declares outputs, in config as at the performance's start, with the outputs its
    run recorded (agent-step-tools design D10, D11)."""
    store = prepared.store
    artifacts = prepared.backends.artifact_store(prepared.session)
    mine = performance_of(view)
    actors = config_at(store, _performance(store, mine).config).config.get("actors", {})
    runs = sorted(
        (
            other
            for other in read_runs(store).values()
            if other.performance == mine and visits.seq_of(other.started) <= through
        ),
        key=lambda other: visits.seq_of(other.started),
    )
    return [
        _earlier(
            store,
            artifacts,
            visits.seq_of(other.started),
            other.name,
            other,
            declares_outputs=other.tool is None and _declares_outputs(actors, other.name),
        )
        for other in runs
    ]


def _declares_outputs(actors: Mapping[str, Any], name: str) -> bool:
    actor = actors.get(name)
    return isinstance(actor, Mapping) and bool(actor.get("outputs"))
