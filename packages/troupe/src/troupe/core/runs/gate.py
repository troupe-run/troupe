"""A worktree run's gate, and the answers to its cue (spec: gates; manual-gates design D1 to D8).

When a worktree run ends ``succeeded`` with a captured diff, its approvers are tried in order:

- ``troupe`` keeps the changes when they apply cleanly to the working tree, as accept does, with
  troupe's own approval in the acceptance's lineage. When they don't, it passes the gate to the
  next approver, and the pass is recorded with the files that conflict.
- Reaching any other role, such as ``director`` or a role the theatre declares, raises a cue for it
  with a brief. When that role is first in the list, the cue is recorded in the same batch as the
  run's end, so no perform that stops after the end leaves the run unasked (design D3).

troupe's steps are recorded as troupe itself (a system actor), through cli, as part of the perform
command: they share its change id, and its command is their cause. ``approve`` and ``reject`` are a
person's own commands: a person answers for a role they hold, or, with ``--override``, for one they
don't, recorded as ``holder: false`` (role-holders design D3, D5). An agent identity is refused.
"""

import asyncio
import functools
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID

from troupe.core import gates, people
from troupe.core.client import messages as m
from troupe.core.client.dispatch import Send
from troupe.core.client.session import Session
from troupe.core.errors import TroupeError
from troupe.core.events import Command, EventStore
from troupe.core.files import directory_lock
from troupe.core.identity import Identity
from troupe.core.notices import Notice
from troupe.core.runs import flow_turns
from troupe.core.runs.backends import Backends
from troupe.core.runs.briefs import diff_counts
from troupe.core.runs.changes import (
    landing,
    performance_of,
    settle_lock,
)
from troupe.core.runs.projections import fold_runs

if TYPE_CHECKING:
    from troupe.core.runs.flow import FlowState, Local
    from troupe.core.runs.handling import Resolved

    type Read = tuple[Resolved, tuple[FlowState, Local]]
    """A reference and the state already read for it, outside any lock."""


def reaches_gate(
    outcome: str | None,
    changes: dict[str, Any] | None,
    *,
    last: bool = True,
    built: bool = False,
) -> bool:
    """Whether a run's end takes it through a gate: it succeeded and its changes were captured,
    and it has work to let through. A flow's step before the last passes one when it changed
    anything itself; its last step, or a single run, when there's work so far to keep (spec:
    flows, "The last step's gate lands the whole flow"). ``built``: the run is a flow's step built
    on the steps before it."""
    if outcome != "succeeded" or changes is None or "error" in changes:
        return False
    if not last:
        return "diff" in changes
    return landing(changes, built=built) is not None


def cue_changes(changes: dict[str, Any], work: str | None, patch: bytes | None) -> dict[str, Any]:
    """A run's changes as its cue's brief shows them: the work approving keeps (a flow's last
    step's diff so far), with that diff's counts, not the step's own (#553 deep review F1)."""
    if work is None or patch is None or work == changes.get("diff"):
        return changes
    added, modified, deleted = diff_counts(patch)
    return {**changes, "diff": work, "added": added, "modified": modified, "deleted": deleted}


def brief(
    actor: str, outcome: str, changes: dict[str, Any], after: dict[str, Any] | None = None
) -> dict[str, Any]:
    """A cue's brief: whose run, how it ended, what it changed, and the pass that led here."""
    data: dict[str, Any] = {
        "actor": actor,
        "outcome": outcome,
        "diff": changes["diff"],
        "added": changes["added"],
        "modified": changes["modified"],
        "deleted": changes["deleted"],
    }
    if after is not None:
        data["after"] = after
    return data


def troupe_command(store: EventStore, person: Command, reason: str | None = None) -> Command:
    """troupe acting by itself within ``person``'s command: the same change id and performance,
    no stage, and ``reason`` when troupe gives one (a question's recommendation taken after its
    deadline, question-timeouts design D7)."""
    return Command(
        store,
        actor=gates.troupe_actor(),
        via="cli",
        reason=reason,
        change=person.change,
        performance=person.performance,
    )


def source_command(store: EventStore, person: Command, source: str) -> Command:
    """The source ``source`` reporting what it saw within ``person``'s command: the same change
    id and performance, as troupe's own (wait-for design D5)."""
    return Command(
        store,
        actor=gates.source_actor(source),
        via="cli",
        reason=None,
        change=person.change,
        performance=person.performance,
    )


def first_is_cued(approvers: Sequence[str]) -> bool:
    """Whether the gate's first approver gets a cue, rather than troupe trying the diff: it's a
    role other than ``troupe`` (gates-to-roles design D4)."""
    return bool(approvers) and approvers[0] != gates.TROUPE


def troupes_step(
    store: EventStore,
    theatre: Path,
    data: bytes,
    run_id: str,
    approvers: Sequence[str],
    person: Command,
    announce: Callable[[Notice], None],
    *,
    keep_at_end: bool = False,
) -> None:
    """troupe's turn at a run's gate, after its end, as the flow engine decides it: keep the
    changes (``flow_turns.decide_troupes_turn``), or, when they conflict with the person's files,
    pass to the next approver and raise its cue (``flow_turns.decide_troupes_pass``). Under the
    run's settle lock, so a person's accept can't race it. ``keep_at_end``: approve them to be
    kept when the flow ends instead (pause-and-resume D13); a run so approved is landed by this
    same turn once the flow's last step ends, and a conflict then passes to the next approver."""
    from troupe.core.events.decider import run_effects
    from troupe.core.runs.handling import Effects, checked_record, read_state, record
    from troupe.core.runs.path_approvals import landing_approvals

    command = troupe_command(store, person)
    with directory_lock(settle_lock(theatre, run_id)):
        # This run's own events: troupe's turn doesn't depend on any other run in the store.
        [view] = fold_runs(store.history(UUID(run_id))).values()
        state, _ = read_state(store, theatre, performance_of(view))
        decided = flow_turns.decide_troupes_turn(
            view,
            performance_ended=state.outcome is not None,
            split=state.phase == "split",
            keep_at_end=keep_at_end,
            exits=landing_approvals(state.runs),
        )
        if decided is None:
            return  # settled meanwhile, settled whole by someone else, or split: nothing to do
        work = str(decided.effects[0].arguments["diff"])
        effects = Effects(store, theatre, None, None, state, announce, command, work={work: data})
        try:
            ready, write = checked_record(store, decided.emits, {"troupe": command})
            run_effects(decided, effects.do, write, effects.notice, ready=ready)
        except TroupeError as error:
            if error.code != "run.changes-conflict":
                raise
            files = [str(f) for f in error.details["files"]]
            after = list(approvers).index(gates.TROUPE) + 1 if gates.TROUPE in approvers else 0
            to = approvers[after] if after < len(approvers) else gates.DIRECTOR
            passed = flow_turns.decide_troupes_pass(view, files, to, data)
            # No checked plan, on purpose: this record has no effect before it (the apply that
            # conflicted changed no file), so there's nothing for a check to guard (review r13).
            record(store, passed.emits, {}, {"troupe": command})


# Answering a cue


def answerer(
    store: EventStore, run: str, role: str, *, override: bool, command: str
) -> tuple[Identity, bool]:
    """Who is answering ``run``'s cue for ``role``, and whether they hold it, by config as it
    stands now: an agent is refused whatever it gives, and someone who doesn't hold the role
    unless they give ``--override`` (spec: gates, "An agent can't answer a cue", "Answering a cue
    for a role you don't hold needs --override"; role-holders design D2, D3). ``command``:
    approve or reject, as the refusal's fix names it."""
    from troupe.core.config.stream import read  # config reads its stream through the store

    identity = store.identify()
    if not isinstance(identity, Identity) or identity.kind != "human":
        raise gates.not_a_holder(role, getattr(identity, "kind", "unknown"))
    config = read(store).config
    held = people.holds(config, identity.id, role)
    if not held and not override:
        raise gates.not_held(run, role, people.holders(config, role), command)
    return identity, held


def _approve(
    request: m.ApproveRequest,
    session: Session,
    backends: Backends,
    announce: Callable[[Notice], None],
    read: Read | None = None,
) -> m.AcceptResult:
    from troupe.core.runs.handling import answer

    who = functools.partial(answerer, override=bool(request.override), command="approve")
    result = answer(request, session, backends, announce, approve=True, holder=who, read=read)
    if not isinstance(result, m.AcceptResult):
        raise TypeError("approve answered with a reject's result")
    return result


def _reject(
    request: m.RejectRequest,
    session: Session,
    backends: Backends,
    announce: Callable[[Notice], None],
) -> m.DiscardResult:
    from troupe.core.runs.handling import answer

    who = functools.partial(answerer, override=bool(request.override), command="reject")
    result = answer(request, session, backends, announce, approve=False, holder=who)
    if not isinstance(result, m.DiscardResult):
        raise TypeError("reject answered with an approve's result")
    return result


async def approve(
    request: m.ApproveRequest,
    session: Session,
    send: Send,
    *,
    backends: Backends | None = None,
    read: Read | None = None,
) -> m.AcceptResult:
    """Answer a run's open cue by keeping its changes, with the person's approval. ``read``: the
    reference and state the caller already read, outside any lock (git-once-per-command D2)."""
    return await asyncio.to_thread(
        _approve, request, session, backends or Backends(), _sender(send), read
    )


async def reject(
    request: m.RejectRequest, session: Session, send: Send, *, backends: Backends | None = None
) -> m.DiscardResult:
    """Answer a run's open cue by removing its worktree, recording the rejection."""
    return await asyncio.to_thread(_reject, request, session, backends or Backends(), _sender(send))


def _sender(send: Send) -> Callable[[Notice], None]:
    return lambda notice: send(m.NoticeUpdate(notice=m.NoticeData.of(notice)))
