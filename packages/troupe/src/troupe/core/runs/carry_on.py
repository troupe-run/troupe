"""Approving a waiting flow carries it on (spec: flows, "Approving a waiting flow carries it on";
actor-sequences design D7).

At a flow's step before its last, approve lets the step's work go on, recording
Run.ChangesApproved with the person's approval, then runs the flow's remaining steps with perform's
driver: in the foreground, sending perform's updates, with config as it was when the performance
started. At the last step, or for a single run, approve keeps the work as it always has.
"""

import asyncio
from uuid import UUID

from troupe.core.client import messages as m
from troupe.core.client.dispatch import Send
from troupe.core.client.session import Session
from troupe.core.config.stream import config_at
from troupe.core.events import Command, EventStore
from troupe.core.files import directory_lock
from troupe.core.runs import gate
from troupe.core.runs.backends import Backends
from troupe.core.runs.briefs import Earlier, changed_files
from troupe.core.runs.changes import (
    landing,
    performance_of,
    record_settling,
    settle_lock,
    view_of,
)
from troupe.core.runs.perform import (
    _BuiltOn,
    _drive,
    _earlier,
    _Prepared,
    _ready,
    _rehearsed,
    prepare,
)
from troupe.core.runs.performance import Performance
from troupe.core.runs.plan import Performed, plan_steps
from troupe.core.runs.projections import RunView
from troupe.core.runs.queries import (
    claim_performance,
    read_runs,
    record_went_on,
    summarise_performance,
)


async def approve(
    request: m.ApproveRequest, session: Session, send: Send, *, backends: Backends | None = None
) -> m.ApproveResult:
    """Answer a run's open cue: keep its work, or, at a flow's step before its last, let it go on
    and carry the flow on."""
    backends = backends or Backends()
    store = await asyncio.to_thread(backends.event_store, session)
    view = await asyncio.to_thread(view_of, store, request.run)
    performance = await asyncio.to_thread(_performance, store, view)
    step = int((view.started or {}).get("step", 1))
    if step >= len(performance.steps):
        kept = await gate.approve(request, session, send, backends=backends)
        return m.ApproveResult.from_data(kept.to_data())
    return await _carry_on(request, session, send, backends, view, performance, step)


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


def _performance(store: EventStore, view: RunView) -> Performance:
    loaded = store.load(UUID(performance_of(view)))
    if not isinstance(loaded, Performance):
        raise TypeError(f"performance {view.performance}'s stream doesn't hold a performance")
    return loaded


async def _carry_on(
    request: m.ApproveRequest,
    session: Session,
    send: Send,
    backends: Backends,
    view: RunView,
    performance: Performance,
    step: int,
) -> m.ApproveResult:
    prepared = await prepare(session, send, backends)
    store = prepared.store
    changes, role = gate._answerable(view, view.run_id, store=store, theatre=session.theatre)
    identity = gate._holder(store, role)
    artifacts = backends.artifact_store(session)
    # Config as at the performance's start: every check over the remaining steps uses it, so an
    # edit made while the flow waited doesn't change what it runs.
    merged = await asyncio.to_thread(config_at, store, performance.config)
    name = str(performance.performed["name"])
    _, planned = plan_steps(merged, name)
    rest = [_ready(prepared, planned_step, merged) for planned_step in planned[step:]]
    workspace = view.workspace
    base = (str(workspace["base"]), str(workspace.get("prefix", "")))
    direction = (await asyncio.to_thread(artifacts.read, performance.direction)).decode("utf-8")
    own = await asyncio.to_thread(artifacts.read, changes["diff"])
    files = list(changed_files(own))
    if request.rehearse:
        rehearsal = _rehearsed(prepared, Performed("flow", name), rest, direction, base)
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
    with claim_performance(session.theatre, performance_of(view)):
        # The step as it is now, holding the claim: one settled while the claim waited (a reject
        # takes only the settle lock) is refused here, as without a Ctrl-C (#553 deep review
        # pass 8, N8-2).
        fresh = await asyncio.to_thread(view_of, store, view.run_id)
        gate._answerable(fresh, fresh.run_id, store=store, theatre=session.theatre, held=True)
        if session.cancel.requested:
            # Ctrl-C before the approval is recorded: nothing is, and the step still waits
            # (#553 deep review pass 2, P2-2).
            return await _cancelled_before_approving(store, session, fresh, files)
        # The approval's command first, so its change is known: went-on names it before it's
        # recorded, and only that record matches it (#553 deep review pass 6, P6-1).
        command = store.command(via="cli", actor=identity, reason=request.reason)
        await asyncio.to_thread(_let_go_on, prepared, view, command)
        approved = await asyncio.to_thread(view_of, store, view.run_id)
        done = await asyncio.to_thread(_steps_so_far, prepared, view, step)
        work = landing(changes, built=step > 1)
        summary = await _drive(
            prepared,
            rest,
            performance_of(view),
            direction,
            base,
            earlier=done,
            built_on=_BuiltOn(view.run_id, work),
            before=approved.summary("ended"),
        )
    performance_summary = await asyncio.to_thread(
        summarise_performance, store, performance_of(view), session.theatre
    )
    return m.ApproveResult(
        run=view.run_id,
        files=files,
        rehearsed=False,
        notices=[],
        carried_on=m.PerformResult(run=summary, performance=performance_summary),
    )


def _let_go_on(prepared: _Prepared, view: RunView, command: Command) -> None:
    """Record the step's Run.ChangesApproved as ``command``, under its settle lock, so a second
    answer can't race it. went-on names it there, once the step is known to still wait and just
    before the record, so an approve that was beaten, by another approve or a reject, never
    writes it (#553 deep review pass 7, P7-1)."""
    store, theatre = prepared.store, prepared.session.theatre
    with directory_lock(settle_lock(theatre, view.run_id)):
        again = view_of(store, view.run_id)  # inside the lock: another answer may have won
        _, role = gate._answerable(again, again.run_id, store=store, theatre=theatre, held=True)
        record_went_on(theatre, performance_of(again), again.run_id, command.change)
        record_settling(
            store,
            again.run_id,
            command.reason,
            lambda run: run.approve_changes(role),
            performance=performance_of(again),
            command=command,
            approved_as=role,
        )


def _steps_so_far(prepared: _Prepared, view: RunView, through: int) -> list[Earlier]:
    """The performance's steps up to ``through``, as the steps after them are told about them."""
    store = prepared.store
    artifacts = prepared.backends.artifact_store(prepared.session)
    mine = performance_of(view)
    runs = sorted(
        (
            other
            for other in read_runs(store).values()
            if other.performance == mine and int((other.started or {}).get("step", 1)) <= through
        ),
        key=lambda other: int((other.started or {}).get("step", 1)),
    )
    return [
        _earlier(
            store,
            artifacts,
            int((other.started or {})["step"]),
            str((other.started or {})["actor"]),
            other,
        )
        for other in runs
    ]
