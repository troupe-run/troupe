"""How a performance ends at a flow's end: troupe lands the work kept for the end when its last
step, a tool's, ends, or discards it at an exit routed to ``discard`` (pause-and-resume D13;
step-exits design D7, D8)."""

from typing import TYPE_CHECKING
from uuid import UUID

from troupe.core import gates
from troupe.core.client import messages as m
from troupe.core.config.names import DISCARD, LAND
from troupe.core.notices import Notice
from troupe.core.runs import flow, gate
from troupe.core.runs.changes import landing
from troupe.core.runs.tool_runs import pending_landing

if TYPE_CHECKING:
    from troupe.core.runs.perform import _Prepared


def land_at_end(prepared: _Prepared, performance_id: str) -> None:
    """The flow's last step, a tool's, has ended: land the work approved to be kept at the end,
    as troupe's turn at the landing step's gate, checking again that it applies; a conflict
    passes to the next approver with a cue on that run (pause-and-resume D13)."""
    store, session = prepared.store, prepared.session
    holder = pending_landing(store, performance_id)
    if holder is None:
        return
    changes = holder.changes() or {}
    work = landing(changes, built=flow.built_on_earlier(holder))
    if work is None:
        return
    patch = prepared.backends.artifact_store(session).read(work)
    approvers = tuple(((holder.started or {}).get("approvers") or {}).get("value") or ())
    person = store.command(via="cli", actor=prepared.person, performance=performance_id)

    def announce(notice: Notice) -> None:
        prepared.send(m.NoticeUpdate(notice=m.NoticeData.of(notice)))

    gate.troupes_step(
        store,
        session.theatre,
        patch,
        holder.run_id,
        approvers or gates.DEFAULT_APPROVERS,
        person,
        announce,
    )


def at_end(prepared: _Prepared, performance_id: str, to: str | None) -> None:
    """A tool step's exit has ended the performance at ``to``: ``land`` lands the work kept at the
    end, ``discard`` discards it, and any other end lands nothing (D5; step-exits D7, D8)."""
    if to == LAND:
        land_at_end(prepared, performance_id)
    elif to == DISCARD:
        discard_at_end(prepared, performance_id)


def discard_at_end(prepared: _Prepared, performance_id: str) -> None:
    """A step's exit routed to ``discard`` (step-exits design D7): troupe discards the performance's
    work as ``troupe discard <performance>`` does, through the same decider row, removing its
    worktrees, and ends it rejected. Its run's end, just recorded, left the performance open for
    this. With no work held, as when no step before it changed files, there's nothing to
    discard, and it only ends the performance rejected. Refused rows (a run going elsewhere) are
    left for the person to settle."""
    from troupe.core.events.decider import Allowed, Emit, Refusal, run_effects
    from troupe.core.runs.handling import Effects, checked_record, read_state
    from troupe.core.runs.routes import DISCARDED

    store, session = prepared.store, prepared.session
    state, _ = read_state(store, session.theatre, performance_id)
    if state.outcome is not None:
        return
    decided: Allowed | Refusal
    if state.holder is None:
        ended = Emit(UUID(performance_id), "end", {"outcome": DISCARDED})
        decided = Allowed(emits=(ended,))
    else:
        decided = flow.decide(state, flow.Discard(flow.Ref("performance", performance_id, None)))
    if isinstance(decided, Refusal):
        return
    person = store.command(via="cli", actor=prepared.person, performance=performance_id)
    command = gate.troupe_command(store, person).in_performance(performance_id)

    def announce(notice: Notice) -> None:
        prepared.send(m.NoticeUpdate(notice=m.NoticeData.of(notice)))

    effects = Effects(store, session.theatre, session, prepared.backends, state, announce, command)
    ready, write = checked_record(store, decided.emits, command)
    run_effects(decided, effects.do, write, effects.notice, ready=ready)
