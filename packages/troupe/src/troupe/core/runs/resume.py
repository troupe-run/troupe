"""Resuming a paused performance carries it on (spec: pauses, "troupe resume carries a paused
performance on"; pause-and-resume design D8, D9).

``troupe resume`` names a performance paused on a tool step's cue. The flow decider says whether
it may go on: its cue due, or ``--now`` with a reason, cutting it short. Holding the
performance's claim, the resume is decided again and recorded in one batch (the run's
``Run.Resumed``, its ``Run.Ended`` with the tool's output, and the performance's end when that
was its last step and nothing waits to land), and the flow's remaining steps run with perform's
driver: in the foreground, with config as it was when the
performance started. A Ctrl-C before the batch is recorded records nothing. ``carry_on_paused`` is
that order, shared with ``troupe answer`` (questions D11).

``troupe resume`` also names a performance waiting at a person's step whose deadline has passed:
the step takes troupe's ``timeout`` exit, as the role's holder, and the flow carries on by its
route, in the same order (person-steps D4).
"""

import asyncio
import contextlib
import dataclasses
import functools
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from troupe.core.client import messages as m
from troupe.core.client.dispatch import Send
from troupe.core.client.session import Session
from troupe.core.errors import TroupeError
from troupe.core.events.decider import (
    Allowed,
    Continue,
    Refusal,
    refuse_unless_allowed,
    run_checks,
    run_effects,
)
from troupe.core.events.service import Command, EventStore
from troupe.core.identity import Identity
from troupe.core.runs import acting, flow
from troupe.core.runs.backends import Backends
from troupe.core.runs.carry_on import _steps_so_far, remaining
from troupe.core.runs.changes import landing, view_of
from troupe.core.runs.flow import FlowState, Ref
from troupe.core.runs.flow_ends import at_end
from troupe.core.runs.handling import (
    Effects,
    checked_record,
    checks_for,
    read_state,
    recordable,
    resolve_command,
)
from troupe.core.runs.observing import observe_paused
from troupe.core.runs.perform import (
    Ready,
    _base,
    _BuiltOn,
    _drive,
    _Prepared,
    prepare,
    stopped_says,
)
from troupe.core.runs.placing import say_stop
from troupe.core.runs.plan import Performed
from troupe.core.runs.projections import RunView
from troupe.core.runs.queries import claim_performance, landing_summary, summarise_performance
from troupe.core.runs.reentry import cannot_carry_on, captured, reenter_step
from troupe.core.runs.rehearsals import rehearsed
from troupe.core.sources.observe import Checked
from troupe.core.tools.context import machine_recording


async def resume(
    request: m.ResumeRequest, session: Session, send: Send, *, backends: Backends | None = None
) -> m.ResumeResult:
    """Carry on the paused performance ``request.run`` names, once its cue is due, or now; a
    wait-for once its source says its transition has happened (wait-for design D8)."""
    seen: list[Checked] = []

    def command(ref: Ref, _: Answerer | None) -> flow.Command:
        return flow.Resume(
            ref,
            at=session.clock(),
            now=bool(request.now),
            recording=lambda: machine_recording(session),
            observed=seen[0] if seen else None,
        )

    async def observe(state: FlowState, store: EventStore) -> None:
        # Asked once, before deciding; --now never asks, since it's refused (D8).
        if request.now or state.phase != "paused":
            return
        found = await observe_paused(session, store, state, rehearse=bool(request.rehearse))
        if found is not None:
            seen.append(found)

    done = await carry_on_paused(
        Paused(
            request.run, "resume", command, request.reason, bool(request.rehearse), observe=observe
        ),
        session,
        send,
        backends or Backends(),
    )
    return m.ResumeResult(run=done.run, rehearsed=done.rehearsed, carried_on=done.carried_on)


@dataclass(frozen=True)
class Answerer:
    """Who gives a command decided knowing who gives it (an answer), and config as it stood when
    they were found, which says which roles they hold (role-holders design D2)."""

    identity: Identity
    config: Mapping[str, Any]


@dataclass(frozen=True)
class Paused:
    """A command that carries on a performance a tool step holds (resume, answer), or, for
    resume, a person's step past its deadline (person-steps D4): the performance or run named,
    the command's name for the home and driven checks, the flow command for a ref and the person
    giving it, and their reason (questions D11)."""

    run: str
    check: str
    command: Callable[[Ref, Answerer | None], flow.Command]
    reason: str | None
    rehearse: bool
    identify: bool = False
    """Whether the command needs who gives it before it's decided (an answer's holder): only
    then is the identity resolved before the first decision, so resume's refusals keep their
    order."""
    observe: Callable[[FlowState, EventStore], Awaitable[None]] | None = None
    """For resume: ask a paused wait-for's source once, after the checks and before the first
    decision, which reads what it saw (wait-for design D3)."""


@dataclass(frozen=True)
class CarriedOn:
    """The run the tool step paused, and the remaining steps' result or rehearsal."""

    run: str
    rehearsed: bool
    carried_on: m.PerformResult
    decided: Mapping[str, Any] | None = None
    """A rehearsal's decision, unrecorded: what the command would record (person-steps D6)."""


async def carry_on_paused(
    given: Paused, session: Session, send: Send, backends: Backends
) -> CarriedOn:
    """Decide ``given``'s command; then, holding the performance's claim, decide it again, record
    its batch as the person giving it, with their reason, and drive the remaining steps with
    perform's driver and config as it was at the performance's start (pause-and-resume D8, D9;
    questions D11). A rehearsal decides and returns the remaining steps' rehearsal; a Ctrl-C
    before the batch is recorded records nothing."""
    store = await asyncio.to_thread(backends.event_store, session)
    resolved = await asyncio.to_thread(resolve_command, store, given.run)
    ref = resolved.ref
    state, local = await asyncio.to_thread(
        functools.partial(read_state, store, session.theatre, ref.performance, runs=resolved.runs)
    )
    run_checks(checks_for(ref, given.check), state, local, held=False)
    who = await asyncio.to_thread(_answerer, store) if given.identify else None
    if given.observe is not None:
        await given.observe(state, store)
        if not given.rehearse:
            # What the source saw is recorded: decide on the record as it now is.
            state, local = await asyncio.to_thread(
                functools.partial(read_state, store, session.theatre, ref.performance)
            )
    decided = refuse_unless_allowed(flow.decide(state, given.command(ref, who)))
    prepared = await prepare(session, send, backends)
    paused = state.run(str(decided.result["run"]))
    step = flow.step_of(paused)
    # An actor's run paused mid-step is carried on as the same run: its step is planned again
    # and re-entered, once what that needs is checked, before anything is recorded (D10, D11).
    reentering = _reentering(decided)
    if reentering:
        artifacts = backends.artifact_store(session)
        refused = await asyncio.to_thread(
            cannot_carry_on, prepared.store, session.theatre, artifacts, paused, state.performance
        )
        if refused is not None:
            raise refused
    # A re-entered step passes the list its run's start recorded, checked again here, before
    # anything is recorded (env-passthrough design D4).
    recorded = (paused.started or {}) if reentering else None
    left = await remaining(prepared, state.performance, paused, recorded)
    name, direction = left.name, left.direction
    # The exit the decision takes, when it knows it before it's recorded (an answer's choice, a
    # wait's done), says which steps would run after it; the run's own exit routes them once
    # recorded (step-exits design D2).
    foreseen = left.routes.goes_on(left.at, str(decided.result.get("exit") or "done"))
    rest = left.from_(foreseen)
    base = await _base_of(prepared, state, left.from_(left.at))
    if given.rehearse:
        recordable(prepared.store, decided.emits, _commands(prepared, state, decided, given.reason))
        # A re-entered step runs again, so it's rehearsed first, with the steps after it (D10).
        runs = left.from_(left.at) if reentering else rest
        if "notice" in decided.result:
            # The question's limit fails the step: its notice says so, unrecorded, and the steps
            # its timeout exit goes on to are rehearsed (question-timeouts D7; step-exits D9). A
            # person's step done with uncommitted changes left out says so too (person-steps D3).
            _send_notice(prepared, decided.result["notice"])
        if not runs:
            carried = await _nothing_after(prepared, paused, state.performance)
        else:
            carried = m.PerformResult(
                rehearsal=rehearsed(
                    prepared, Performed("flow", name), runs, direction, base, left.inputs
                )
            )
        return CarriedOn(paused.run_id, True, carried, decided.result)
    theatre = session.theatre
    pinned = Ref("run", state.performance, paused.run_id)
    command = given.command(pinned, who)
    if decided.result.get("failed") and paused.tool is None and isinstance(command, flow.Resume):
        # Its limit fails an agent's step: its work is captured for its end, so it waits for
        # accept or discard, as a flow's ask's does (mid-step-ask design D9).
        artifacts = backends.artifact_store(session)
        changes = await asyncio.to_thread(
            captured,
            store,
            theatre,
            artifacts,
            paused,
            lambda notice: _send_notice(prepared, notice.to_data()),
        )
        command = dataclasses.replace(command, changes=changes)
    command = await _timed_out_person(backends, session, store, paused, decided, command)
    with stopped_says(prepared, state.performance), contextlib.ExitStack() as held:
        _claim(held, store, theatre, state.performance, lambda fresh: flow.decide(fresh, command))
        # Decided again, holding the claim: a discard, or another resume or answer, may have
        # come first.
        fresh, local = await asyncio.to_thread(read_state, store, theatre, state.performance)
        run_checks(checks_for(pinned, given.check), fresh, local, held=True)
        again = refuse_unless_allowed(flow.decide(fresh, command))
        if session.cancel.requested:
            # Ctrl-C before the batch is recorded: nothing is, and the performance still waits.
            return CarriedOn(
                paused.run_id, False, await _nothing_after(prepared, paused, state.performance)
            )
        await asyncio.to_thread(_record, prepared, fresh, again, given.reason)
        carried_on = await asyncio.to_thread(view_of, prepared.store, paused.run_id)
        if reentering:
            output = dict((again.then.arguments if again.then else {})["output"])
            came = (paused.started or {}).get("came_from") or {}
            summary = await _drive(
                prepared,
                left.steps,
                left.at,
                step,
                state.performance,
                direction,
                base,
                earlier=await asyncio.to_thread(_steps_so_far, prepared, carried_on, step - 1),
                built_on=_built_on_by(flow.holder_before(fresh, paused.run_id)),
                inputs=left.inputs,
                reenter=lambda ready, told: reenter_step(prepared, ready, carried_on, output, told),
                came_by=str(came["exit"]) if "exit" in came else None,
            )
        else:
            if "notice" in again.result:
                # Its limit failed the step: its notice says so, and its timeout exit routes on,
                # or ends the performance with the work so far waiting for accept or discard
                # (question-timeouts D7; step-exits D9); or a person's step's done left out
                # uncommitted changes (person-steps D3).
                _send_notice(prepared, again.result["notice"])
            say_stop(prepared.store, prepared.send, left.routes, left.at, carried_on)
            following, exit_ = left.after(carried_on)
            if following is None:
                # Its exit ends the performance: land what waits to be kept at the end (D13), or
                # discard it (step-exits D7).
                to = left.routes.route(left.at, exit_)
                await asyncio.to_thread(at_end, prepared, state.performance, carried_on.run_id, to)
                summary = (await _settled(prepared, paused, carried_on)).summary("ended")
            else:
                done = await asyncio.to_thread(_steps_so_far, prepared, carried_on, step)
                built_on = await _built_on_after(store, theatre, state.performance, fresh, paused)
                summary = await _drive(
                    prepared,
                    left.steps,
                    following,
                    step + 1,
                    state.performance,
                    direction,
                    base,
                    earlier=done,
                    built_on=built_on,
                    before=carried_on.summary("ended"),
                    inputs=left.inputs,
                    came_by=exit_,
                )
    performance = await asyncio.to_thread(
        summarise_performance, prepared.store, state.performance, theatre
    )
    landed = await asyncio.to_thread(
        landing_summary, prepared.store, state.performance, theatre, summary
    )
    return CarriedOn(
        paused.run_id,
        False,
        m.PerformResult(run=summary, performance=performance, landing=landed),
    )


async def _timed_out_person(
    backends: Backends,
    session: Session,
    store: EventStore,
    paused: RunView,
    decided: Allowed,
    command: flow.Command,
) -> flow.Command:
    """``command`` with the changes a person's step's deadline passes on: the work so far,
    unchanged, from its branch's first commit (person-steps design D4); else as it is."""
    if not decided.result.get("personTimeout") or not isinstance(command, flow.Resume):
        return command
    from troupe.core.runs.done import step_changes

    artifacts = backends.artifact_store(session)
    changes = await asyncio.to_thread(
        step_changes, store.vcs, artifacts, paused, str(paused.branch_base)
    )
    return dataclasses.replace(command, changes=changes)


async def _settled(prepared: _Prepared, paused: RunView, carried_on: RunView) -> RunView:
    """The run carried on, once its exit has ended the performance: a person's step's own work
    just landed or went, so it's read again, to say where the work is now (person-steps D5)."""
    if paused.person is None:
        return carried_on
    return await asyncio.to_thread(view_of, prepared.store, paused.run_id)


async def _built_on_after(
    store: EventStore, theatre: Path, performance: str, fresh: FlowState, paused: RunView
) -> _BuiltOn | None:
    """What the next step builds on. A person's step holds the work it was done with, or passes
    on the work before it when it changed nothing: read again now its end is recorded."""
    if paused.person is None:
        return _built_on(fresh)
    after, _ = await asyncio.to_thread(read_state, store, theatre, performance)
    return _built_on(after)


def _reentering(decided: Allowed) -> bool:
    """Whether the decision carries an actor's run on mid-step, re-entering its step (D10)."""
    return isinstance(decided.then, Continue) and decided.then.kind == "re-enter"


def _claim(
    held: contextlib.ExitStack,
    store: EventStore,
    theatre: Path,
    performance: str,
    decide: Callable[[FlowState], Allowed | Refusal],
) -> None:
    """Hold the performance's claim in ``held``. Refused performance.running when it can't be
    taken in time, unless what holds it has since recorded something the command is refused for:
    then that refusal, decided again from a fresh read, such as a second answer's
    performance.not-asking once the first is recorded (questions D11). A refusal records nothing,
    so it needs no claim."""
    try:
        held.enter_context(claim_performance(theatre, performance))
    except TroupeError as running:
        if running.code != "performance.running":
            raise
        fresh, _ = read_state(store, theatre, performance)
        refuse_unless_allowed(decide(fresh))
        raise


def _answerer(store: EventStore) -> Answerer:
    """Who answers, and config as it stands now, read once, beside the person their identity
    maps to (D2)."""
    from troupe.core.config.stream import read  # config reads its stream through the store

    return Answerer(_identity(store), read(store).config)


def _identity(store: EventStore) -> Identity:
    """Who gives the command, through the identity chain, which never answers with an unknown
    actor (spec: identity)."""
    actor = store.identify()
    if not isinstance(actor, Identity):
        raise TypeError(f"the identity chain answered with {actor!r}, not an identity")
    return actor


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
    return _built_on_by(state.holder)


def _built_on_by(holder: RunView | None) -> _BuiltOn | None:
    """The work so far that ``holder`` holds, for the step after it; None when no run holds
    any."""
    if holder is None:
        return None
    work = landing(holder.changes() or {}, built=flow.built_on_earlier(holder))
    return _BuiltOn(holder.run_id, work)


def _commands(
    prepared: _Prepared, state: FlowState, decided: Allowed, reason: str | None
) -> dict[str, Command]:
    """Who records the batch: the person carrying the performance on, with their reason, and
    troupe, with its own, for what it decided by itself (a question's limit taken after its
    deadline, question-timeouts D6, D7)."""
    person = prepared.store.command(via="cli", actor=prepared.person, reason=reason)
    person = person.in_performance(state.performance)
    troupes = decided.result.get("troupeReason")
    return {
        "command": person,
        "troupe": acting.troupe_command(
            prepared.store, person, str(troupes) if troupes is not None else None
        ),
    }


def _record(prepared: _Prepared, state: FlowState, decided: Allowed, reason: str | None) -> None:
    """Record the batch as the person carrying the performance on, with their reason, and what
    troupe decided by itself with troupe's lineage."""
    store, session = prepared.store, prepared.session
    commands = _commands(prepared, state, decided, reason)
    effects = Effects(store, session.theatre, session, prepared.backends, state, lambda _: None)
    ready, write = checked_record(store, decided.emits, commands)
    run_effects(decided, effects.do, write, effects.notice, ready=ready)


def _send_notice(prepared: _Prepared, notice: dict[str, Any]) -> None:
    """The notice a question's limit failing its step records, shown as it's decided."""
    prepared.send(m.NoticeUpdate(notice=m.NoticeData.from_data(notice)))


async def _nothing_after(
    prepared: _Prepared, paused: RunView, performance_id: str
) -> m.PerformResult:
    """The performance as it is, still paused: what a rehearsal of a last step, or a Ctrl-C
    before the batch was recorded, gives."""
    performance = await asyncio.to_thread(
        summarise_performance, prepared.store, performance_id, prepared.session.theatre
    )
    return m.PerformResult(run=paused.summary("waiting"), performance=performance)
