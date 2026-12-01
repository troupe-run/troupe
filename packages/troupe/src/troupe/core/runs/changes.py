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
import base64
import contextlib
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from troupe.core import gates
from troupe.core.client import messages as m
from troupe.core.client.dispatch import Send
from troupe.core.client.session import Session
from troupe.core.errors import TroupeError
from troupe.core.events import Approval, Command, EventStore
from troupe.core.events.lineage import timestamp
from troupe.core.files import directory_lock
from troupe.core.notices import Notice
from troupe.core.runs.aggregate import Run
from troupe.core.runs.backends import Backends, lease_dir
from troupe.core.runs.performance import Outcome, Performance
from troupe.core.runs.projections import RunView
from troupe.core.runs.queries import (
    claim_performance,
    going_on_elsewhere,
    performance_driven,
    performance_running,
    performance_running_elsewhere,
    performance_runs,
    read_performances,
    read_runs,
    resolve_ref,
    run_state,
)
from troupe.core.workspaces import remove_worktree, worktree_path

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


@dataclass(frozen=True)
class SettleTarget:
    """The run whose changes accept or discard settles, and how. ``stranded``: a flow's step
    whose work was let go on to a step that never took it on, so its approval isn't final.
    ``later``: the runs after it that never started, which hold nothing and are discarded with
    it (actor-sequences design D8)."""

    view: RunView
    stranded: bool = False
    later: tuple[str, ...] = ()


def _never_ran(view: RunView) -> bool:
    return ((view.ended or {}).get("outcome") or {}).get("outcome") == "could-not-start"


def _walked_past(view: RunView, theatre: Path) -> bool:
    """Whether a run, after a step that let its work go on, never took on or changed that work:
    it couldn't start, its perform stopped with no end, or it succeeded with no diff of its own
    and holding no work so far. A step that undid the work so far has a diff of its own, and a
    flow's last step that changed nothing itself still holds the work so far (its ``sofar``), so
    neither is ever walked past (#553 deep review pass 2 P2-1, pass 3 P3-1)."""
    if _never_ran(view):
        return True
    if view.ended is None:
        return run_state(view, theatre) == "interrupted"
    outcome = ((view.ended or {}).get("outcome") or {}).get("outcome")
    captured = view.captured or {}
    return outcome == "succeeded" and not ({"diff", "sofar", "error"} & captured.keys())


def _holding(views: list[RunView], theatre: Path) -> SettleTarget:
    """A performance's run that holds its work so far. From its latest run, walk back past every
    run that never took the work on or changed nothing (``_walked_past``) to the step that let
    its work go on: that step holds it, its approval not final, and the runs walked past are
    discarded with it. If the walk ends anywhere else, that run is settled with them, which for
    accept means nothing to keep. The work is in the artifact store, so a worktree already
    removed doesn't matter. Refused with run.not-ended while the latest run is still going
    (#553 deep review F4, F5, pass 2 P2-1)."""
    last = views[-1]
    state = run_state(last, theatre)
    if state in ("running", "unfinished-elsewhere"):
        raise _not_ended(last, state)
    index = len(views) - 1
    while index > 0 and _walked_past(views[index], theatre):
        index -= 1
    holder = views[index]
    later = tuple(view.run_id for view in views[index + 1 :])
    stranded = (holder.changes() or {}).get("state") == "approved"
    return SettleTarget(holder, stranded=stranded, later=later)


def performance_target(
    store: EventStore, theatre: Path, performance: str, *, held: bool = False
) -> SettleTarget:
    """The run that holds ``performance``'s work so far, refused while it's being driven, unless
    the caller holds the performance itself (``held``)."""
    if not held and performance_driven(theatre, performance):
        raise performance_running(performance)
    runs = read_runs(store)
    return _holding([runs[run_id] for run_id in performance_runs(performance, runs)], theatre)


def settle_target(store: EventStore, theatre: Path, ref: str, command: str) -> SettleTarget:
    """What ``command`` (accept or discard) settles. A performance of more than one step is
    settled whole, through the run that holds its work so far: naming it does that, and naming
    one of its runs is refused with performance.settled-whole (actor-sequences design D8)."""
    runs = read_runs(store)
    kind, named = resolve_ref(ref, runs)
    if kind == "performance":
        return performance_target(store, theatre, named, held=True)
    view = runs[named]
    performance = performance_of(view)
    loaded = store.load(UUID(performance))
    if not isinstance(loaded, Performance):
        raise TypeError(f"performance {performance}'s stream doesn't hold a performance")
    if len(loaded.steps) > 1:
        mine = performance_runs(performance, runs)
        step = int((view.started or {}).get("step", 1))
        raise TroupeError(
            "performance.settled-whole",
            problem=f"Run {view.run_id} is step {step} of performance {performance}, a flow of "
            f"{len(loaded.steps)} steps: a flow's work is settled whole, through its performance.",
            fix=f"Name the performance instead: troupe {command} {performance[:8]}.",
            details={"performance": performance, "run": view.run_id, "runs": mine},
        )
    return SettleTarget(view)


def _stranded_changes(view: RunView) -> dict[str, Any]:
    """A stranded step's changes as accept and discard settle them: its work so far, in its
    worktree, as though pending. Refused as settled if anything settled them meanwhile."""
    changes = _worktree_changes(view)
    if changes["state"] != "approved":
        raise settled_error(view, changes)
    kept = {k: v for k, v in changes.items() if k not in ("state", "settledAt")}
    return {**kept, "state": "pending", "worktree": view.workspace["path"]}


def _later_discards(
    store: EventStore, theatre: Path, later: tuple[str, ...]
) -> list[tuple[str, Callable[[Run], None]]]:
    """The runs after a stranded step that never took its work on, each discarded in the batch
    that settles the flow, as they hold nothing. Each is checked here, before anything is applied
    or removed: one already settled, or waiting at its gate, means the walk to the holder was
    wrong, so the settle is refused, changing nothing (#553 deep review pass 3, P3-1)."""
    for run_id in later:
        view = view_of(store, run_id)
        changes = view.changes() or {}
        if changes.get("state") in SETTLED:
            raise settled_error(view, changes)
        if changes.get("state") == "waiting":
            raise gates.waiting_at_gate(run_id, changes["cue"]["role"], discarding=True)
        run = store.load(UUID(run_id))
        if not isinstance(run, Run):
            raise TypeError(f"run {run_id}'s stream doesn't hold a run")
        run.discard_changes()  # refused here, not after the files changed
    return [(run_id, lambda run: run.discard_changes()) for run_id in later]


def _remove_later(
    store: EventStore, theatre: Path, later: tuple[str, ...], announce: Callable[[Notice], None]
) -> None:
    for run_id in later:
        remove_worktree(store.vcs, theatre, run_id, announce)


def _worktree_changes(view: RunView) -> dict[str, Any]:
    changes = view.changes()
    if changes is None:
        raise TroupeError(
            "run.not-a-worktree",
            problem=f"Run {view.run_id} worked in the theatre, so its changes are already among "
            "your files: there is nothing to show, accept or discard.",
            fix="Use git to see what it changed: git status, git diff.",
            details={"run": view.run_id},
        )
    return changes


def _not_ended(view: RunView, state: m.State) -> TroupeError:
    return TroupeError(
        "run.not-ended",
        problem=f"Run {view.run_id} is {state}: it has no recorded end, so its changes aren't "
        "captured.",
        fix=f"Wait for it to end (troupe logs {view.run_id[:8]} --follow), or discard it if it was "
        "interrupted.",
        details={"run": view.run_id, "state": state},
    )


def settled_error(view: RunView, changes: dict[str, Any]) -> TroupeError:
    return TroupeError(
        "run.changes-settled",
        problem=f"Run {view.run_id}'s changes were already {changes['state']}, at "
        f"{changes['settledAt']}.",
        fix="Nothing more can be done with them: settling a run's changes is final.",
        details={"run": view.run_id, "settled": changes["state"], "at": changes["settledAt"]},
    )


def let_go_on_error(
    store: EventStore,
    theatre: Path,
    view: RunView,
    changes: dict[str, Any],
    *,
    held: bool = False,
) -> TroupeError:
    """The refusal for answering a flow's step whose work was let go on. It isn't final while
    it still holds its flow's work: that's settled with the flow's, through the performance,
    once the flow has stopped, or followed while it carries on (#553 deep review pass 9 N9-1,
    pass 10 P10-2). A step the flow went further past is settled for good. A caller holding the
    performance (``held``) knows nothing else drives it (pass 10, P10-3)."""
    performance = performance_of(view)
    runs = read_runs(store)
    views = [runs[run_id] for run_id in performance_runs(performance, runs)]
    short = performance[:8]
    if not held and performance_driven(theatre, performance):
        if views[-1].run_id != view.run_id:
            return settled_error(view, changes)
        fix = f"Its flow is carrying it on now: follow it with troupe logs {short} --follow."
    elif holding_run(views, theatre) != view.run_id:
        return settled_error(view, changes)
    else:
        fix = (
            f"Its flow stopped after it, so it's settled with the flow's work: troupe accept "
            f"{short} keeps the work so far, and troupe discard {short} removes it."
        )
    return TroupeError(
        "run.changes-settled",
        problem=f"Run {view.run_id}'s work was let go on to its flow's next step, at "
        f"{changes['settledAt']}.",
        fix=fix,
        details={"run": view.run_id, "settled": changes["state"], "at": changes["settledAt"]},
    )


def holding_run(views: list[RunView], theatre: Path) -> str | None:
    """The run that holds a performance's work so far (``_holding``), or None while its latest
    run is still going."""
    try:
        return _holding(views, theatre).view.run_id
    except TroupeError:
        return None


def stopped_holder(
    store: EventStore, theatre: Path, view: RunView, *, held: bool = False
) -> TroupeError | None:
    """For a run a flow's settle walks past (one that couldn't start, say), the refusal its
    holder gives when that holder's work was let go on: approve or reject point to accept or
    discard, as for the holder itself (#553 deep review pass 10, P10-2). None otherwise."""
    performance = view.performance
    if performance is None or (not held and performance_driven(theatre, performance)):
        return None
    runs = read_runs(store)
    views = [runs[run_id] for run_id in performance_runs(performance, runs)]
    holder = holding_run(views, theatre)
    if holder is None or holder == view.run_id:
        return None
    changes = runs[holder].changes()
    if changes is None or changes["state"] != "approved":
        return None
    return let_go_on_error(store, theatre, runs[holder], changes, held=True)


def _no_changes(view: RunView, changes: dict[str, Any]) -> TroupeError:
    return TroupeError(
        "run.no-changes",
        problem=f"Run {view.run_id} changed nothing in its worktree, so there is nothing to "
        "accept.",
        fix=f"Discard it to remove its worktree: troupe discard {view.run_id[:8]}",
        details={"run": view.run_id, "worktree": changes["worktree"]},
    )


@contextlib.contextmanager
def _settling(store: EventStore, theatre: Path, ref: str) -> Iterator[None]:
    """Hold a named performance for the whole settle, so nothing drives it meanwhile: refused
    with performance.running while something does (#553 deep review pass 2, P2-3)."""
    runs = read_runs(store)
    kind, named = resolve_ref(ref, runs)
    if kind != "performance":
        yield
        return
    _refuse_if_elsewhere(store, theatre, named)
    with claim_performance(theatre, named):
        # Again, holding it: an approval pulled while the claim waited counts (#553 deep review
        # pass 6, P6-2).
        _refuse_if_elsewhere(store, theatre, named)
        yield


def _refuse_if_elsewhere(store: EventStore, theatre: Path, performance: str) -> None:
    """Refuse a performance another clone is carrying on, read from the store as it is now."""
    runs = read_runs(store)
    recorded = read_performances(store)
    latest = runs[performance_runs(performance, runs)[-1]]
    if performance in recorded and going_on_elsewhere(recorded[performance], latest, theatre):
        raise performance_running_elsewhere(performance)


def _acceptable(view: RunView, theatre: Path) -> dict[str, Any]:
    """The run's pending changes, or the refusal that says why they can't be accepted."""
    changes = _worktree_changes(view)
    state = run_state(view, theatre)
    if state != "ended":
        raise _not_ended(view, state)
    if changes["state"] in SETTLED:
        raise settled_error(view, changes)
    if changes["state"] == "waiting":
        raise gates.waiting_at_gate(view.run_id, changes["cue"]["role"], discarding=False)
    if changes["state"] == "none":
        raise _no_changes(view, changes)
    if changes["state"] == "uncaptured":
        details: dict[str, Any] = {"run": view.run_id, "worktree": changes["worktree"]}
        if "error" in changes:
            details["error"] = changes["error"]
        raise TroupeError(
            "run.changes-uncaptured",
            problem=f"Run {view.run_id}'s changes weren't captured, so they can't be accepted.",
            fix=f"Look at what it wrote in {changes['worktree']}, then discard it: troupe discard "
            f"{view.run_id[:8]}",
            path=changes["worktree"],
            details=details,
        )
    return changes


async def diff(
    request: m.DiffRequest, session: Session, send: Send, *, backends: Backends | None = None
) -> m.DiffResult:
    """The diff a worktree run's end references, verified against its reference. Given a
    performance, its work so far, from the run that holds it, as accept would keep it
    (actor-sequences design D9; #553 deep review F3)."""
    backends = backends or Backends()
    store = await asyncio.to_thread(backends.event_store, session)
    runs = await asyncio.to_thread(read_runs, store)
    kind, named = resolve_ref(request.run, runs)
    whole = kind == "performance"
    target = (
        await asyncio.to_thread(performance_target, store, session.theatre, named)
        if whole
        else SettleTarget(runs[named])
    )
    view = target.view
    recorded = _worktree_changes(view)
    changes = _stranded_changes(view) if target.stranded else recorded
    state = run_state(view, session.theatre)
    if state != "ended" and changes["state"] != "discarded":
        raise _not_ended(view, state)
    if changes["state"] == "uncaptured":
        _acceptable(view, session.theatre)  # raises run.changes-uncaptured, naming the worktree
    base = view.workspace["base"]
    shown = landing(changes, built=built_on_earlier(view)) if whole else changes.get("diff")
    if shown is None:
        return m.DiffResult(run=view.run_id, base=base, changes=m.ChangesData.from_data(recorded))
    data = await asyncio.to_thread(backends.artifact_store(session).read, shown)
    try:
        patch, encoding = data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        patch, encoding = base64.b64encode(data).decode("ascii"), "base64"
    return m.DiffResult(
        run=view.run_id,
        base=base,
        changes=m.ChangesData.from_data(recorded),
        patch=patch,
        encoding=encoding,  # type: ignore[arg-type]
    )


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


def keep(
    store: EventStore,
    theatre: Path,
    view: RunView,
    changes: dict[str, Any],
    data: bytes,
    *,
    rehearse: bool,
    reason: str | None,
    announce: Callable[[Notice], None],
    command: Command | None = None,
    approved_as: str | None = None,
    ends: Outcome | None = None,
    ends_if_open: Outcome | None = None,
    whole: bool = False,
    also: Sequence[tuple[str, Callable[[Run], None]]] = (),
) -> m.AcceptResult:
    """Apply the run's diff (``data``) to the working tree, all or nothing, record it, then
    remove the worktree. Refused with run.changes-conflict, changing nothing, when it doesn't
    apply. The caller holds the run's settle lock. accept, approve and troupe's own step at a
    gate keep a run's work this one way (manual-gates design D3)."""
    vcs = store.vcs
    patch = worktree_path(theatre, view.run_id).with_name(f"{view.run_id}.accept.diff")
    patch.write_bytes(data)
    try:
        applicability = vcs.check_apply(patch)
        if not applicability.applies:
            raise conflict(view, changes, list(applicability.failing))
        if rehearse:
            return m.AcceptResult(
                run=view.run_id, files=list(applicability.files), rehearsed=True, notices=[]
            )
        files = vcs.apply(patch)
    finally:
        with contextlib.suppress(FileNotFoundError):
            patch.unlink()
    record_settling(
        store,
        view.run_id,
        reason,
        lambda run: run.accept_changes(
            landing_of(view, changes), list(files), approved_as=approved_as, whole=whole
        ),
        performance=performance_of(view),
        command=command,
        approved_as=approved_as,
        ends=ends,
        ends_if_open=ends_if_open,
        also=also,
    )
    notices: list[m.NoticeData] = []
    try:
        remove_worktree(vcs, theatre, view.run_id, announce)
    except TroupeError:
        notice = not_removed(theatre, view.run_id, changes["worktree"])
        announce(notice)
        notices.append(m.NoticeData.of(notice))
    if ends is not None or ends_if_open is not None:
        # The settle that ends a flow: every worktree it made goes (#553 deep review pass 9).
        skip = {view.run_id, *(run_id for run_id, _ in also)}
        sweep_worktrees(store, theatre, performance_of(view), announce, skip=skip)
    return m.AcceptResult(run=view.run_id, files=list(files), rehearsed=False, notices=notices)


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
    theatre = session.theatre
    store = backends.event_store(session)
    store.identify()  # who is accepting: refused before anything changes when no one answers
    with _settling(store, theatre, request.run):
        return _accept_held(request, session, store, backends, announce)


def _accept_held(
    request: m.AcceptRequest,
    session: Session,
    store: EventStore,
    backends: Backends,
    announce: Callable[[Notice], None],
) -> m.AcceptResult:
    theatre = session.theatre
    target = settle_target(store, theatre, request.run, "accept")
    view = target.view

    def check(view: RunView) -> dict[str, Any]:
        if not target.stranded:
            return _acceptable(view, theatre)
        stranded = _stranded_changes(view)
        if landing(stranded, built=built_on_earlier(view)) is None:
            raise _no_changes(view, stranded)  # it undid the work so far: nothing to keep
        return stranded

    changes = check(view)
    data = backends.artifact_store(session).read(landing_of(view, changes))
    with directory_lock(settle_lock(theatre, view.run_id)):
        view = view_of(store, view.run_id)  # again, inside the lock: another accept may have won
        changes = check(view)
        _refuse_if_elsewhere(store, theatre, performance_of(view))  # the last read before it
        later = _later_discards(store, theatre, target.later)  # before any file changes
        kept = keep(
            store,
            theatre,
            view,
            changes,
            data,
            rehearse=bool(request.rehearse),
            reason=request.reason,
            announce=announce,
            ends_if_open="completed",
            whole=target.stranded,
            also=later,
        )
        if not request.rehearse:
            # After the record: a later worktree that can't be removed is a notice, as the
            # holder's own is in keep (#553 deep review pass 4, P4-2).
            for run_id in target.later:
                try:
                    remove_worktree(store.vcs, theatre, run_id, announce)
                except TroupeError:
                    where = worktree_path(theatre, run_id).relative_to(theatre).as_posix()
                    announce(not_removed(theatre, run_id, where))
        return kept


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
    theatre = session.theatre
    store = backends.event_store(session)
    store.identify()
    with _settling(store, theatre, request.run):
        return _discard_held(request, session, store, announce)


def _discard_held(
    request: m.DiscardRequest,
    session: Session,
    store: EventStore,
    announce: Callable[[Notice], None],
) -> m.DiscardResult:
    theatre = session.theatre
    target = settle_target(store, theatre, request.run, "discard")
    view = target.view

    def check(view: RunView) -> dict[str, Any]:
        if target.stranded:
            return _stranded_changes(view)
        changes = _worktree_changes(view)
        state = run_state(view, theatre)
        if state in ("running", "unfinished-elsewhere"):
            raise _not_ended(view, state)
        if changes["state"] in SETTLED:
            raise settled_error(view, changes)
        if changes["state"] == "waiting":
            raise gates.waiting_at_gate(view.run_id, changes["cue"]["role"], discarding=True)
        return changes

    changes = check(view)
    with directory_lock(settle_lock(theatre, view.run_id)):
        view = view_of(store, view.run_id)
        changes = check(view)
        _refuse_if_elsewhere(store, theatre, performance_of(view))  # the last read before it
        later = _later_discards(store, theatre, target.later)  # before any worktree goes
        if not request.rehearse:
            # Every worktree before the record, the later runs' first: a removal that fails then
            # records nothing, and a retry finds what's left (#553 deep review pass 4, P4-2).
            _remove_later(store, theatre, target.later, announce)
            remove_worktree(store.vcs, theatre, view.run_id, announce)
            record_settling(
                store,
                view.run_id,
                request.reason,
                lambda run: run.discard_changes(whole=target.stranded),
                performance=performance_of(view),
                ends_if_open="rejected",
                also=later,
            )
            sweep_worktrees(
                store,
                theatre,
                performance_of(view),
                announce,
                skip={view.run_id, *target.later},
            )
    return m.DiscardResult(
        run=view.run_id, worktree=changes["worktree"], rehearsed=bool(request.rehearse), notices=[]
    )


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
