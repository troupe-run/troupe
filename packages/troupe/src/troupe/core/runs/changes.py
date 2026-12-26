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

from troupe.core.client import messages as m
from troupe.core.client.dispatch import Send
from troupe.core.client.session import Session
from troupe.core.errors import TroupeError
from troupe.core.events import EventStore
from troupe.core.events.decider import Effect
from troupe.core.notices import Notice
from troupe.core.runs.backends import Backends
from troupe.core.runs.flow import FINAL, WENT_ON
from troupe.core.runs.flow import built_on_earlier as built_on_earlier
from troupe.core.runs.flow import landing as landing
from troupe.core.runs.projections import RunView
from troupe.core.runs.queries import (
    performance_runs,
    read_runs,
    resolve_ref,
)
from troupe.core.runs.step_branches import StepBranch, delete_step_branch, predict_step_branch
from troupe.core.stores import local_dir
from troupe.core.workspaces import remove_worktree, worktree_path

if TYPE_CHECKING:
    from troupe.core.runs.flow import FlowState


def landing_of(view: RunView, changes: dict[str, Any]) -> str:
    """The diff keeping ``view``'s run applies, which its state says there is."""
    found = landing(changes, built=built_on_earlier(view))
    if found is None:
        raise TypeError(f"run {view.run_id}'s changes have nothing to keep")
    return found


def performance_of(view: RunView) -> str:
    """The performance ``view``'s run is a step of. The store refuses recording a run event
    without one, and refuses format 1 records, so a view without one is a bug: an invariant
    check."""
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
    """The lock a run is settled under. Outside its lease directory, whose presence alone says a
    perform held the run here: taking the lock never changes how the run reads (#553 review r5,
    R5-2)."""
    path = local_dir(theatre) / "settle" / run_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def conflict(view: RunView, changes: dict[str, Any], failing: list[str]) -> TroupeError:
    worktree = _worktree_of(view, changes)
    return TroupeError(
        "run.changes-conflict",
        problem=f"Run {view.run_id}'s diff doesn't apply cleanly to your working "
        f"tree: {', '.join(failing)} changed since the run started. Nothing was changed.",
        fix=f"See the diff with troupe diff {view.run_id[:8]}, and the run's files in "
        f"{worktree}. To merge by hand: troupe diff {view.run_id[:8]} | "
        "git apply --3way",
        path=worktree,
        details={
            "run": view.run_id,
            "diff": landing_of(view, changes),
            "files": list(failing),
            "worktree": worktree,
        },
    )


def _worktree_of(view: RunView, changes: dict[str, Any]) -> str:
    """The run's worktree: its changes name it while they're open; else the one its start
    recorded."""
    return str(changes.get("worktree") or view.workspace["path"])


def conflict_error(
    view: RunView, changes: dict[str, Any], failing: list[str], state: FlowState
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
        f"{_worktree_of(view, changes)}. To merge by hand: troupe diff {short} | git apply --3way",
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
) -> list[StepBranch]:
    """Remove every worktree ``performance`` made that's still there, but those in ``skip``,
    each failure a workspace.not-removed notice: a flow that ends leaves none behind, though a
    removal failed when the next step was built on one, or perform stopped right after (flows
    spec, "A stopped flow stops whole"; #553 deep review pass 9, N9-2). It runs after the
    command's record, so a run whose changes aren't settled by then, by this command or before,
    keeps its worktree: never removed with no event saying so, unless a later step took its
    work on (#553 reviews r4, r15; owner, 2026-11-30). It says what became of each person's
    step's branch it reached: deleted, or kept (person-steps design D5)."""
    runs = read_runs(store)
    branches: list[StepBranch] = []
    for run_id in swept(runs, theatre, performance, skip=skip):
        view = runs[run_id]
        if worktree_path(theatre, run_id).exists():
            try:
                remove_worktree(store.vcs, theatre, run_id, announce)
            except TroupeError:
                where = worktree_path(theatre, run_id).relative_to(theatre).as_posix()
                announce(not_removed(theatre, run_id, where))
                continue
        # A person's step's branch goes with its worktree (person-steps design D5).
        if (branch := delete_step_branch(store.vcs, view, announce)) is not None:
            branches.append(branch)
    return branches


def swept(
    runs: dict[str, RunView],
    theatre: Path,
    performance: str,
    *,
    skip: Collection[str] = (),
    settled: Collection[str] = (),
) -> list[str]:
    """The runs of ``performance`` a sweep reaches, in step order: each with a worktree still
    there, or a person's step, whose changes are settled, but those in ``skip``. ``settled``: runs
    the command settles, read as settled before it records that, so a rehearsal reaches what its
    sweep would (person-steps design D5)."""
    mine = performance_runs(performance, runs)
    # A run whose work went on (a later step started on it, or it changed nothing) is done with
    # only once a later step took it on: one whose work never landed (its branch stopped there)
    # is work left (#553 reviews r8, R8-1; r15, S1). No line's held run is reached: every sweep
    # skips its command's own settle set, and a split discard's is every line's left.
    taken_on = {
        str((runs[run_id].started or {}).get("workspace", {}).get("builtOn")) for run_id in mine
    }
    reached: list[str] = []
    for run_id in mine:
        view = runs[run_id]
        there = worktree_path(theatre, run_id).exists()
        if run_id in skip or not (there or view.person is not None):
            continue
        state = "discarded" if run_id in settled else (view.changes() or {}).get("state")
        if state in FINAL or (state in WENT_ON and run_id in taken_on):
            reached.append(run_id)
    return reached


def rehearsed_branches(
    store: EventStore,
    theatre: Path,
    performance: str,
    effects: Sequence[Effect],
    settled: Collection[str],
) -> list[StepBranch]:
    """What a discard's ``effects`` would do with each person's step's branch they reach, in the
    order they'd reach it, deleting nothing: each run a ``remove`` names, then each a ``sweep``
    would reach, ``settled`` being the runs the discard settles (person-steps design D5). Only the
    record changes what a sweep reaches, and only for the runs it settles."""
    runs = read_runs(store)
    branches: list[StepBranch] = []
    seen: set[str] = set()
    ordered = sorted(effects, key=lambda effect: effect.phase == "after")
    for effect in ordered:
        if effect.kind == "remove":
            reached = [str(effect.arguments["run"])]
        elif effect.kind == "sweep":
            skip = effect.arguments.get("skip", ())
            reached = swept(runs, theatre, performance, skip=skip, settled=settled)
        else:
            continue
        for run_id in (run_id for run_id in reached if run_id in runs and run_id not in seen):
            seen.add(run_id)
            worktree = worktree_path(theatre, run_id)
            branch = predict_step_branch(store.vcs, runs[run_id], worktree)
            if branch is not None:
                branches.append(branch)
    return branches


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
