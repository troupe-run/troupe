"""Doing a person's step carries the performance on (spec: person-steps, "troupe done finishes a
person step", "The first holder's done does the step", "troupe done can be rehearsed";
person-steps design D1 to D3, D6, D10).

``troupe done`` names a performance waiting at a person's step, with the commit holding the
step's work (or none, when it changed nothing), the exit it takes and the person's message. What
the step's branch and worktree hold is read once, before deciding: the commit named, whether it
builds on the commit the branch started at, the branch's tip, the worktree's uncommitted files,
and the step's changes, captured into the artifact store as any run's are. The flow decider
then checks who runs it, as it checks who answers, and the rest is resume's order
(``resume.carry_on_paused``): decided again holding the performance's claim, with the branch's
tip read again, one batch recorded as the person, then the remaining steps driven with config as
it was at the performance's start.
"""

import asyncio
import contextlib
import dataclasses
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from troupe.core import people
from troupe.core.artifacts import ArtifactStore
from troupe.core.client import messages as m
from troupe.core.client.dispatch import Send
from troupe.core.client.session import Session
from troupe.core.events.service import EventStore
from troupe.core.runs import flow
from troupe.core.runs.backends import Backends
from troupe.core.runs.flow import FlowState, Ref, Work, step_name
from troupe.core.runs.flow_person import branch_of, waits_for_person
from troupe.core.runs.projections import RunView
from troupe.core.runs.resume import Answerer, Paused, carry_on_paused
from troupe.core.vcs import Applicability, Vcs
from troupe.core.workspaces import _counts, _store

__all__ = ["done", "read_work", "step_changes"]


async def done(
    request: m.DoneRequest, session: Session, send: Send, *, backends: Backends | None = None
) -> m.DoneResult:
    """Do the person's step the performance ``request.run`` names waits at, and carry it on."""
    backends = backends or Backends()
    rehearse = bool(request.rehearse)
    read: list[tuple[Vcs, RunView, Work]] = []
    states: list[FlowState] = []
    found: list[Answerer] = []

    async def observe(state: FlowState, store: EventStore) -> None:
        # Read once, after the home checks and before the first decision; nothing to read when
        # the performance doesn't wait at a person's step, which the decider refuses (D10).
        view = state.latest
        if not waits_for_person(view):
            return
        artifacts = backends.artifact_store(session)
        work = await asyncio.to_thread(
            read_work, store.vcs, session.theatre, artifacts, view, request.commit, rehearse
        )
        read.append((store.vcs, view, work))
        states.append(state)

    def command(ref: Ref, who: Answerer | None) -> flow.Command:
        if who is None:
            raise TypeError("troupe done is decided knowing who runs it")
        found.append(who)
        work = read[0][2] if read else None
        if work is not None and ref.kind == "run":
            # Decided again for the run, holding the claim: the branch's tip is read again, so a
            # commit made since the first read is seen (D10).
            vcs, view, _ = read[0]
            work = _tip_again(vcs, view, work)
        return flow.Done(
            ref,
            who.identity,
            who.config,
            request.exit,
            request.message,
            bool(request.override),
            work,
        )

    carried = await carry_on_paused(
        Paused(request.run, "done", command, None, rehearse, True, observe=observe),
        session,
        send,
        backends,
    )
    doing = None
    if carried.rehearsed and carried.decided is not None and read and states and found:
        vcs, view, work = read[0]
        doing = await asyncio.to_thread(
            _doing, vcs, states[0], view, work, found[0], carried.decided
        )
    return m.DoneResult(
        run=carried.run, rehearsed=carried.rehearsed, carried_on=carried.carried_on, doing=doing
    )


def _doing(
    vcs: Vcs,
    state: FlowState,
    view: RunView,
    work: Work,
    who: Answerer,
    decided: Mapping[str, Any],
) -> m.DoneRehearsal:
    """What a rehearsed ``done`` would record (D6), from its unrecorded decision: who, as which
    role, the step's changes, and where its exit goes; for ``land``, whether the flow's work would
    apply cleanly to the theatre's files, checked as the landing checks it, changing nothing; with
    ``--override`` of a visit limit, the limit, its exit ``failed`` (D19)."""
    from troupe.core.config.names import LAND
    from troupe.core.runs.routes import ending

    step, exit_ = step_name(view), str(decided["exit"])
    goes = state.routes.route(step, exit_) if state.routes is not None else None
    stop = decided.get("visitLimit")
    if stop is not None and goes is None:
        goes = ending(exit_, None)  # an unrouted failed exit fails the performance (D19)
    handle = people.person_for(who.config, who.identity.id) if people.declared(who.config) else None
    counts = work.changes or {}
    lands: bool | None = None
    conflicts: list[str] | None = None
    if goes == LAND:
        taken = work.commit if work.named is not None else view.branch_base
        applies = _applies(vcs, view, str(taken))
        lands, conflicts = applies.applies, list(applies.failing) or None
    return m.DoneRehearsal(
        step=step,
        role=str(decided["role"]),
        by=handle or who.identity.id,
        holder=bool(decided["holder"]),
        exit=exit_,
        goes=str(goes or "stop"),
        branch=branch_of(view),
        added=int(counts.get("added", 0)),
        modified=int(counts.get("modified", 0)),
        deleted=int(counts.get("deleted", 0)),
        commit=str(decided["commit"]) if decided.get("commit") else None,
        lands=lands,
        conflicts=conflicts,
        visit_limit=m.VisitStopData.from_data(stop) if stop is not None else None,
    )


def _applies(vcs: Vcs, view: RunView, commit: str) -> Applicability:
    """Whether the flow's work, from the commit the step's start recorded to ``commit``, applies
    cleanly to the theatre's working tree (``.troupe/`` left out, as for any run)."""
    workspace = view.workspace
    leave_out = (f"{workspace.get('prefix', '')}.troupe",)
    with tempfile.TemporaryDirectory(prefix="troupe-done-") as scratch:
        out = Path(scratch) / "work.diff"
        vcs.capture_commits(str(workspace["base"]), commit, leave_out, out)
        return vcs.check_apply(out)


def _tip_again(vcs: Vcs, view: RunView, work: Work) -> Work:
    tip = vcs.branch_tip(branch_of(view))
    base = str(view.branch_base)
    ahead = vcs.commits_since(base, tip) if tip is not None and tip != base else 0
    return dataclasses.replace(work, tip=tip, ahead=ahead)


def read_work(
    vcs: Vcs,
    theatre: Path,
    artifacts: ArtifactStore,
    view: RunView,
    named: str | None,
    rehearse: bool,
) -> Work:
    """What ``done`` reads of the step's branch and worktree (D3): the commit ``named`` names,
    whether it descends from the branch's first commit, the branch's tip and how far past its
    first commit it is, the worktree's uncommitted files (troupe's own ``.troupe/`` left out), and,
    when those allow it, the step's changes. A rehearsal stores no diff."""
    base = str(view.branch_base)
    workspace = view.workspace
    prefix = str(workspace.get("prefix", ""))
    path = theatre.joinpath(*str(workspace["path"]).split("/"))
    tip = vcs.branch_tip(branch_of(view))
    ahead = vcs.commits_since(base, tip) if tip is not None and tip != base else 0
    uncommitted = (
        tuple(p for p in vcs.uncommitted_in(path) if not p.startswith(f"{prefix}.troupe/"))
        if path.is_dir()
        else None
    )
    commit = vcs.resolve_commit(named) if named is not None else None
    descends = commit is not None and vcs.descends(commit, base)
    work = Work(named, commit, descends, tip, ahead, uncommitted)
    if named is not None:
        taken = commit if descends else None
    else:
        taken = base if ahead == 0 and not uncommitted else None
    if taken is None:
        return work
    changes = step_changes(vcs, artifacts, view, taken, store=not rehearse)
    return dataclasses.replace(work, changes=changes)


def step_changes(
    vcs: Vcs, artifacts: ArtifactStore, view: RunView, commit: str, *, store: bool = True
) -> dict[str, Any]:
    """A person's step's changes as its end records them: its own, from its branch's first
    commit to ``commit``, and, when it was built on the work before it, the performance's so far,
    from the commit its start recorded (actor-sequences design D4), each stored as an artifact
    unless ``store`` is false. ``.troupe/`` is left out, as for any run."""
    workspace = view.workspace
    prefix = str(workspace.get("prefix", ""))
    leave_out = (f"{prefix}.troupe",)
    with tempfile.TemporaryDirectory(prefix="troupe-done-") as scratch:
        out = Path(scratch) / "step.diff"
        captured = vcs.capture_commits(str(view.branch_base), commit, leave_out, out)
        data: dict[str, Any] = _counts(captured, prefix)
        if not captured.empty and store:
            data["diff"] = _store(out, artifacts)
        if flow.built_on_earlier(view):
            with contextlib.suppress(FileNotFoundError):
                out.unlink()
            sofar = vcs.capture_commits(str(workspace["base"]), commit, leave_out, out)
            if not sofar.empty and store:
                data["sofar"] = _store(out, artifacts)
    return data
