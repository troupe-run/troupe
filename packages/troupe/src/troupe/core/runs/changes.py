"""diff, accept and discard: what a person does with a worktree run's changes (spec:
run-workspaces; worktree-stage design D6, D7).

``diff`` reads the diff a run's end references from the artifact store, verified. ``accept``
applies it to the theatre's working tree, unstaged and all or nothing, records that, then removes
the run's worktree. ``discard`` removes the worktree, then records that. Each refuses, before it
changes anything, a run that isn't a worktree run, isn't in a state to settle, or was already
settled: settling is final. Both take the run's settle lock, ``.troupe/local/runs/<id>/settle``,
and read the run again inside it, so two at once can't both settle it.

Accepting records its event after the files are written. If recording fails, the files have
changed and nothing says so, and the error names the run: the other order would record a claim
that never came true. Either way nothing is lost: the diff stays in the artifact store.
"""

import asyncio
from collections.abc import Callable, Collection, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID

from troupe.core.client import messages as m
from troupe.core.client.dispatch import Send
from troupe.core.client.session import Session
from troupe.core.errors import TroupeError
from troupe.core.events import Approval, Command, EventStore
from troupe.core.events.lineage import timestamp
from troupe.core.notices import Notice
from troupe.core.runs.aggregate import Run
from troupe.core.runs.backends import Backends, lease_dir
from troupe.core.runs.performance import Outcome, Performance
from troupe.core.runs.projections import RunView
from troupe.core.runs.queries import (
    performance_runs,
    read_runs,
    resolve_ref,
)
from troupe.core.workspaces import remove_worktree, worktree_path

if TYPE_CHECKING:
    from troupe.core.runs.flow import FlowState

SETTLED = ("approved", "accepted", "discarded", "rejected")


def landing(changes: dict[str, Any], *, built: bool) -> str | None:
    """The diff a run's work so far is, which keeping it applies; None when it leaves nothing. A
    flow's step built on the steps before it has the performance's diff so far (``sofar``),
    absent when the steps so far changed nothing in all, as when one undid the others; any other
    run has its own diff (actor-sequences design D4, D5)."""
    found = changes.get("sofar") if built else changes.get("diff")
    return str(found) if found is not None else None


def built_on_earlier(view: RunView) -> bool:
    """Whether ``view``'s run is a flow's step built on the steps before it."""
    return bool(view.workspace.get("builtOn"))


def landing_of(view: RunView, changes: dict[str, Any]) -> str:
    """The diff keeping ``view``'s run applies, which its state says there is."""
    found = landing(changes, built=built_on_earlier(view))
    if found is None:
        raise TypeError(f"run {view.run_id}'s changes have nothing to keep")
    return found


def performance_of(view: RunView) -> str:
    """The performance ``view``'s run is a step of. Reading runs back refuses a run without one,
    so every view a command acts on has it (performances design D8)."""
    if view.performance is None:
        raise TypeError(f"run {view.run_id} names no performance")
    return view.performance


def view_of(store: EventStore, ref: str) -> RunView:
    """The run ``ref`` names: a run, or a performance's last run, where its work so far waits
    (actor-sequences design D9)."""
    runs = read_runs(store)
    kind, named = resolve_ref(ref, runs)
    if kind == "performance":
        return runs[performance_runs(named, runs)[-1]]
    return runs[named]


async def diff(
    request: m.DiffRequest, session: Session, send: Send, *, backends: Backends | None = None
) -> m.DiffResult:
    """The diff a worktree run's end references, verified against its reference. Given a
    performance, its work so far, from the run that holds it, as accept would keep it
    (actor-sequences design D9; #553 deep review F3)."""
    from troupe.core.runs.handling import diff as diff_of

    return await asyncio.to_thread(diff_of, request, session, backends or Backends())


def settle_lock(theatre: Path, run_id: str) -> Path:
    path = lease_dir(theatre, run_id) / "settle"
    path.mkdir(parents=True, exist_ok=True)
    return path


def record_settling(
    store: EventStore,
    run_id: str,
    reason: str | None,
    settle: Callable[[Run], None],
    *,
    performance: str,
    command: Command | None = None,
    approved_as: str | None = None,
    ends: Outcome | None = None,
    ends_if_open: Outcome | None = None,
    also: Sequence[tuple[str, Callable[[Run], None]]] = (),
) -> None:
    """Record what ``settle`` does to the run, as ``command`` (a person's command, through
    cli, by default), naming the run's ``performance`` in its lineage. With ``approved_as``, the
    run's events carry one approval in that role, by the command's own actor (spec: lineage,
    "Approvals come only from a gate"). With ``ends``, the performance's end, with that outcome, is
    recorded in the same batch, by the same command, with no approval (performances design D3).
    With ``ends_if_open``, the same, but only when the performance has no end yet: a person's
    accept or discard settles a run whose perform stopped before troupe's turn at its gate, and
    nothing more will happen in its performance (owner, 2026-11-28, on the review of #545).
    ``also``: other runs of the performance settled in the same batch, by the same command, with
    no approval."""
    run = store.load(UUID(run_id))
    if not isinstance(run, Run):
        raise TypeError(f"run {run_id}'s stream doesn't hold a run")
    settle(run)
    command = (
        command or store.command(via="cli", actor=store.identify(), reason=reason)
    ).in_performance(performance)
    approvals = (
        [Approval(actor=command.actor, role=approved_as, at=timestamp(store.clock()))]
        if approved_as is not None
        else []
    )
    settled = run.collect_events()
    others: list[Any] = []
    for other_id, other_settle in also:
        other = store.load(UUID(other_id))
        if not isinstance(other, Run):
            raise TypeError(f"run {other_id}'s stream doesn't hold a run")
        other_settle(other)
        others.extend(other.collect_events())
    over: list[Any] = []
    if ends is not None or ends_if_open is not None:
        loaded = store.load(UUID(performance))
        if not isinstance(loaded, Performance):
            raise TypeError(f"performance {performance}'s stream doesn't hold a performance")
        if ends is not None:
            loaded.end(ends)
        elif ends_if_open is not None and loaded.outcome is None:
            loaded.end(ends_if_open)
        over = list(loaded.collect_events())
    store.record_with_lineages(
        [*settled, *others, *over],
        [command.lineage(approvals=approvals)] * len(settled)
        + [command.lineage()] * (len(others) + len(over)),
    )


def conflict(view: RunView, changes: dict[str, Any], failing: list[str]) -> TroupeError:
    return TroupeError(
        "run.changes-conflict",
        problem=f"Run {view.run_id}'s diff doesn't apply cleanly to your working "
        f"tree: {', '.join(failing)} changed since the run started. Nothing was changed.",
        fix=f"See the diff with troupe diff {view.run_id[:8]}, and the run's files in "
        f"{changes['worktree']}. To merge by hand: troupe diff {view.run_id[:8]} | "
        "git apply --3way",
        path=changes["worktree"],
        details={
            "run": view.run_id,
            "diff": landing_of(view, changes),
            "files": list(failing),
            "worktree": changes["worktree"],
        },
    )


def conflict_error(
    view: RunView, changes: dict[str, Any], failing: list[str], state: "FlowState"
) -> TroupeError:
    """run.changes-conflict for keeping ``view``'s work; for a flow, its fix names the
    performance, whose diff is the work so far, not the step's own (#553 deep review, R5 [9])."""
    error = conflict(view, changes, failing)
    if not state.multi:
        return error
    short = state.short
    return TroupeError(
        error.code,
        problem=error.problem,
        fix=f"See the flow's work so far with troupe diff {short}, and the step's files in "
        f"{changes['worktree']}. To merge by hand: troupe diff {short} | git apply --3way",
        path=error.path,
        details=dict(error.details),
    )


def sweep_worktrees(
    store: EventStore,
    theatre: Path,
    performance: str,
    announce: Callable[[Notice], None],
    *,
    skip: Collection[str] = (),
) -> None:
    """Remove every worktree ``performance`` made that's still there, but those in ``skip``,
    each failure a workspace.not-removed notice: a flow that ends leaves none behind, though a
    removal failed when the next step was built on one, or perform stopped right after (flows
    spec, "A stopped flow stops whole"; #553 deep review pass 9, N9-2)."""
    for run_id in performance_runs(performance, read_runs(store)):
        if run_id in skip or not worktree_path(theatre, run_id).exists():
            continue
        try:
            remove_worktree(store.vcs, theatre, run_id, announce)
        except TroupeError:
            where = worktree_path(theatre, run_id).relative_to(theatre).as_posix()
            announce(not_removed(theatre, run_id, where))


def _accept(
    request: m.AcceptRequest,
    session: Session,
    backends: Backends,
    announce: Callable[[Notice], None],
) -> m.AcceptResult:
    from troupe.core.runs.handling import settle

    result = settle(request, session, backends, announce, accept=True)
    if not isinstance(result, m.AcceptResult):
        raise TypeError("accept answered with a discard's result")
    return result


def not_removed(theatre: Path, run_id: str, worktree: str, problem: str | None = None) -> Notice:
    """workspace.not-removed for ``run_id``'s worktree: by default, for a run whose changes are
    settled; ``problem`` says otherwise, as for a flow's step whose work went on."""
    return Notice(
        "workspace.not-removed",
        problem=problem
        or f"Run {run_id}'s changes are settled, and its worktree at {worktree} couldn't be "
        "removed.",
        # git has usually unregistered it already, so git worktree remove would fail
        # (#553 deep review pass 10, P10-4).
        fix=f"Close any program that has a file in it open, then delete the directory "
        f"{worktree} and run git worktree prune. Nothing in it is needed now.",
        path=str(theatre / worktree),
        details={"worktree": worktree},
    )


def _discard(
    request: m.DiscardRequest,
    session: Session,
    backends: Backends,
    announce: Callable[[Notice], None],
) -> m.DiscardResult:
    from troupe.core.runs.handling import settle

    result = settle(request, session, backends, announce, accept=False)
    if not isinstance(result, m.DiscardResult):
        raise TypeError("discard answered with an accept's result")
    return result


async def accept(
    request: m.AcceptRequest, session: Session, send: Send, *, backends: Backends | None = None
) -> m.AcceptResult:
    """Apply a worktree run's diff to the theatre's working tree, record it, and remove the
    run's worktree."""
    return await asyncio.to_thread(_accept, request, session, backends or Backends(), _sender(send))


async def discard(
    request: m.DiscardRequest, session: Session, send: Send, *, backends: Backends | None = None
) -> m.DiscardResult:
    """Remove a worktree run's worktree, and record that its changes were discarded."""
    return await asyncio.to_thread(
        _discard, request, session, backends or Backends(), _sender(send)
    )


def _sender(send: Send) -> Callable[[Notice], None]:
    return lambda notice: send(m.NoticeUpdate(notice=m.NoticeData.of(notice)))
