"""A flow's person step, run as a run with no runner or stage (person-steps design D9): its start
recorded, then its branch and worktree made, the work so far committed on the branch as the
person running troupe would commit it (D12), the earlier steps' history written beside it, and a
pause on its step cue until a person who holds its role runs ``troupe done`` (D10). A failure
before the pause ends the run could-not-start: one while the branch and worktree are made, or the
work committed, removes whatever part of them was made; one writing the history beside them
leaves them for troupe discard, as an actor's run that couldn't start leaves its worktree. Split
from perform, which drives every step."""

import asyncio
import contextlib
from collections.abc import Callable, Mapping, Sequence
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.events import Command, EventStore
from troupe.core.files import directory_lock, replace_file
from troupe.core.notices import Notice
from troupe.core.questions import limits
from troupe.core.runs import acting
from troupe.core.runs.aggregate import Run
from troupe.core.runs.backends import PERFORM_PID_FILE, lease_dir, pid_file
from troupe.core.runs.plan import PerformanceStart, StepPosition, _PersonStepPlan
from troupe.core.runs.projections import RunView, fold_runs
from troupe.core.runs.recording import _as_troupe_error, performance_began
from troupe.core.runs.starting import Start, record_start
from troupe.core.vcs import Vcs
from troupe.core.workspaces import (
    Planned,
    Worktree,
    make_branch_worktree,
    plan_worktree,
    relative,
)
from troupe_plugin_sdk import values

if TYPE_CHECKING:
    from troupe.core.runs.perform import _BuiltOn, _Prepared

__all__ = [
    "branch_base",
    "branch_name",
    "check_branches",
    "person_waits",
    "rehearsed_start",
    "run_person_step",
    "visit_of",
    "work_so_far_message",
]


def visit_of(position: StepPosition) -> int:
    """Which visit to its step a run is, counting from 1, as the drive placed it round a loop
    (step-loops design D6); this is the one place a person's step reads it."""
    return position.visit


def branch_name(performance: str, step: str, visit: int) -> str:
    """A person's step's branch: ``troupe/<performance>/<step>-<visit>``, with the performance's
    full id (design D14). The one place the form is spelled, so #933's wording pass can change
    it here."""
    return f"troupe/{performance}/{step}-{visit}"


def work_so_far_message(performance: str, step: str, visit: int) -> str:
    """troupe's commit of the work so far's message: it says it's troupe's (design D12)."""
    return (
        f"troupe: the work so far of performance {performance}, before step {step} (visit {visit})"
    )


async def run_person_step(
    prepared: _Prepared,
    step: _PersonStepPlan,
    performance_id: str,
    told: str,
    *,
    start: PerformanceStart | None = None,
    built_on: _BuiltOn | None = None,
    history: dict[str, bytes],
    came_from: dict[str, str] | None = None,
) -> RunView:
    """Run a person's step up to its pause: its start (with the performance's, at step 1), its
    branch and worktree on the work so far, and its pause on its step cue, after which perform
    stops and the person does the step. Its lease is held while this runs and let go when it
    returns, as a tool step's is; its pid file stays, so the home knows the step ran here."""
    from troupe.core.runs.perform import _build, _write_history

    session, store, send = prepared.session, prepared.store, prepared.send
    vcs = store.vcs
    theatre = session.theatre
    run_id = str(uuid4())
    visit = visit_of(step.position)
    branch = branch_name(performance_id, step.step_id, visit)
    lease = lease_dir(theatre, run_id)
    lease.mkdir(parents=True)

    def announce(notice: Notice) -> None:
        send(m.NoticeUpdate(notice=m.NoticeData.of(notice)))

    with directory_lock(lease):
        await asyncio.to_thread(replace_file, lease / PERFORM_PID_FILE, pid_file())
        artifacts = prepared.backends.artifact_store(session)
        if start is not None:
            start.direction_ref = await asyncio.to_thread(
                artifacts.put, start.direction.encode("utf-8")
            )
        direction = await asyncio.to_thread(artifacts.put, told.encode("utf-8"))
        base, prefix = await asyncio.to_thread(branch_base, vcs, step)
        planned = await asyncio.to_thread(
            plan_worktree, vcs, theatre, run_id, base, prefix, announce
        )
        workspace = {
            **planned.record(theatre, built_on.run_id if built_on is not None else None),
            "branch": branch,
        }
        person = store.command(via="cli", actor=prepared.person, performance=performance_id)
        await asyncio.to_thread(
            record_start,
            store,
            person,
            person_starting(step, run_id, start, came_from, direction, workspace),
        )
        if start is not None:
            send(
                m.PerformanceStarted(
                    performance_id=performance_id,
                    performed=m.Performed(kind=start.performed.kind, name=start.performed.name),
                    steps=step.position.total,
                )
            )
        shown = relative(theatre, planned.path)
        send(
            m.Started(
                run_id=run_id,
                performance_id=performance_id,
                step=step.step_id,
                seq=step.position.index,
                steps=step.position.total,
                visit=visit_of(step.position),
                role=step.role,
                worktree=shown,
                branch=branch,
            )
        )
        try:
            worktree = await asyncio.to_thread(
                _prepare,
                vcs,
                planned,
                branch,
                work_so_far_message(performance_id, step.step_id, visit),
                lambda made: _build(prepared, made, built_on, {}, announce),
                announce,
            )
            await asyncio.to_thread(_write_history, worktree.worktree, history)
        except Exception as error:
            await asyncio.to_thread(_could_not_start, store, person, run_id, performance_id, error)
            raise
        cue = _cue(step, session.clock())
        await asyncio.to_thread(
            _wait, store, person, run_id, performance_id, worktree.worktree, worktree.tip, cue
        )
        send(
            m.Paused(
                run_id=run_id,
                performance_id=performance_id,
                step=step.step_id,
                seq=step.position.index,
                steps=step.position.total,
                cue=m.pause_cue(cue),
                role=step.role,
                branch=branch,
                worktree=shown,
            )
        )
        recorded = await asyncio.to_thread(store.history, UUID(run_id))
    [view] = fold_runs(recorded).values()
    return view


def check_branches(vcs: Vcs, steps: Sequence[object]) -> None:
    """Refuse, before any step runs or in a rehearsal, a performance with a person's step whose
    branch and worktree can't be made: an adapter that can't make worktrees, or a theatre with
    no commit yet (design D9)."""
    person = next((step for step in steps if isinstance(step, _PersonStepPlan)), None)
    if person is not None:
        branch_base(vcs, person)


def branch_base(vcs: Vcs, step: _PersonStepPlan) -> tuple[str, str]:
    """The commit a person's step's branch starts from, HEAD, and the theatre's prefix in its
    repository; refused before the first commit, or by an adapter that can't make worktrees."""
    prefix = vcs.theatre_prefix()  # refused here by an adapter that can't make worktrees
    base = vcs.head()
    if base is None:
        raise TroupeError(
            "workspace.no-head",
            problem=f"Step {step.step_id} is done by a person who holds {step.role}, on a branch "
            "troupe makes at HEAD, and this theatre has no commit yet.",
            fix="Commit your files first (git add -A, then git commit), then perform the flow "
            "again.",
            details={"step": step.step_id},
        )
    return base, prefix


async def person_waits(
    prepared: _Prepared,
    ready: _PersonStepPlan,
    performance_id: str,
    direction: str,
    done: list[Any],  # briefs.Earlier, the steps that ran before it
    given: Mapping[str, Any],  # the performance's inputs, as values
    *,
    start: PerformanceStart | None,
    built_on: _BuiltOn | None,
    came_from: dict[str, str] | None,
) -> m.RunSummary:
    """Start a person's step and stop at it: its run waits for troupe done (person-steps D7)."""
    from troupe.core.runs.briefs import direction_for, history_files
    from troupe.core.runs.inputs import data as inputs_data

    # Told as an agent's step is, but for the Finish tool: a person picks the exit with troupe
    # done, which status names with the exits (person-steps design D7).
    told = direction_for(direction, ready.own_direction, done, inputs_data(given))
    view = await run_person_step(
        prepared,
        ready,
        performance_id,
        told,
        start=start if ready.position.first else None,
        built_on=built_on,
        history=history_files(done, inputs_data(given)),
        came_from=came_from,
    )
    return view.summary("waiting")


def rehearsed_start(
    store: EventStore,
    first: _PersonStepPlan,
    run_id: str,
    begun: PerformanceStart,
    direction_ref: str,
) -> Start:
    """A first person's step's start as perform would record it, for a rehearsal to check: the
    branch and worktree as the start would name them, though a rehearsal makes neither."""
    branch = branch_name(begun.performance_id, first.step_id, visit_of(first.position))
    workspace = {
        "kind": "worktree",
        "path": f".troupe/local/worktrees/{run_id}",
        "base": branch_base(store.vcs, first)[0],
        "dirty": False,
        "branch": branch,
    }
    return person_starting(first, run_id, begun, None, direction_ref, workspace)


def person_starting(
    step: _PersonStepPlan,
    run_id: str,
    start: PerformanceStart | None,
    came_from: dict[str, str] | None,
    direction: str,
    workspace: dict[str, Any],
) -> Start:
    """A person's step's run's start as the decider takes it, with its performance's when it's
    the first step (design D9)."""
    config = list(step.config)
    began = None
    if start is not None:
        if start.direction_ref is None:
            raise RuntimeError("a performance's direction is stored before its start")
        began = performance_began(start, config, start.direction_ref)
    run = {
        "run_id": run_id,
        "config": config,
        "step": step.step_id,
        "seq": step.position.index,
        "came_from": came_from,
        "person": {"role": step.role},
        "direction": direction,
        "workspace": workspace,
    }
    return Start(run, tuple(config), began)


class _Made:
    """A person's step's worktree, made and built on, and its branch's first commit."""

    def __init__(self, worktree: Worktree, tip: str) -> None:
        self.worktree = worktree
        self.tip = tip


def _prepare(
    vcs: Vcs,
    planned: Planned,
    branch: str,
    message: str,
    build: Callable[[Worktree], Worktree],
    announce: Callable[[Notice], None],
) -> _Made:
    """Make the step's branch and worktree, build them on the work so far, and commit it on the
    branch as the person would (design D12): with no work so far, the branch stays at HEAD. A
    branch of that name already there is refused, and nothing is made (design D14). On any
    failure after the branch is made, the worktree and branch are removed again."""
    if vcs.branch_tip(branch) is not None:
        raise TroupeError(
            "step.branch-exists",
            problem=f"troupe makes the branch {branch} for this step, and a branch of that name "
            "already exists, so troupe made nothing.",
            fix=f"Look at what's on it (git log {branch}), delete it if you don't need it "
            f"(git branch -D {branch}), then perform the flow again.",
            details={"branch": branch},
        )
    worktree = make_branch_worktree(vcs, planned, branch, announce)
    try:
        worktree = build(worktree)
        commit = _commit(vcs, worktree.path, branch, message)
    except BaseException:
        with contextlib.suppress(Exception):
            vcs.remove_worktree(worktree.path)
        with contextlib.suppress(Exception):
            tip = vcs.branch_tip(branch)
            if tip is not None:
                vcs.delete_branch(branch, tip)
        raise
    return _Made(worktree, commit if commit is not None else planned.base)


def _commit(vcs: Vcs, path: Path, branch: str, message: str) -> str | None:
    """Commit the work so far on the step's branch as the person would (design D12), saying, when
    git refuses it, the two reasons a person's own commit can fail here: a hook, or signing that
    needs a passphrase troupe has no terminal to ask for."""
    try:
        return vcs.commit_worktree(path, message)
    except TroupeError as error:
        if error.code != "vcs.failed":
            raise
        raise TroupeError(
            "vcs.failed",
            problem=f"troupe couldn't commit the work so far on {branch}, as you would commit it: "
            f"{error.problem}",
            fix="If a hook refused it, git's output above says why: fix what it found, then "
            "perform the flow again. If signing didn't finish, troupe's git runs without a "
            "terminal, so it can't ask for a passphrase: let your signing agent (gpg-agent or "
            "ssh-agent) hold the key, then perform the flow again.",
            details=error.details,
        ) from error


def _cue(step: _PersonStepPlan, now: Any) -> dict[str, Any]:  # noqa: ANN401 - an aware datetime
    """The step's cue: its role, and its deadline when its ``timeout`` sets one (design D4)."""
    cue: dict[str, Any] = {
        "kind": "step",
        "role": step.role,
        "exits": step.position.all_routes().choosable(step.step_id) or ["done"],
    }
    seconds = limits.seconds(step.timeout, never=True) if step.timeout is not None else None
    if seconds is not None:
        until = now + timedelta(seconds=seconds)
        cue["until"] = values.DateTimeValue(until).to_data()["value"]
    return cue


def _load(store: EventStore, run_id: str) -> Run:
    loaded = store.load(UUID(run_id))
    if not isinstance(loaded, Run):
        raise TypeError(f"run {run_id}'s stream doesn't hold a run")
    return loaded


def _wait(
    store: EventStore,
    person: Command,
    run_id: str,
    performance_id: str,
    worktree: Worktree,
    tip: str,
    cue: dict[str, Any],
) -> None:
    """Record the worktree made, with its branch's first commit, and the pause on the step's cue,
    troupe's, in one batch."""
    loaded = _load(store, run_id)
    loaded.made_worktree(list(worktree.clones), base=tip)
    loaded.pause(cue)
    troupe = acting.troupe_command(store, person).in_performance(performance_id)
    troupe.record(loaded.collect_events())


def _could_not_start(
    store: EventStore, person: Command, run_id: str, performance_id: str, error: Exception
) -> None:
    """End a person's step that failed before it waited: could-not-start, with the error, and its
    failed exit, troupe's, as its role's holder. perform then fails with the error."""
    stopped = _as_troupe_error(error)
    loaded = _load(store, run_id)
    loaded.end_person({"outcome": "could-not-start", "error": stopped.to_data()})
    troupe = acting.troupe_command(store, person).in_performance(performance_id)
    troupe.record(loaded.collect_events())
