"""Carrying an actor's run on after a mid-step pause, as the same run (spec: pauses, "Resume
carries an agent's run on as the same run", "Resume refuses what it can't carry on"; runner-resume
design D10, D11).

``troupe resume`` decides to carry a paused actor's run on (``flow_paused``) and records its
``Run.Resumed``. This re-enters its step: the run's lease is taken again, its recorder carries on
recording on the run's stream, its worktree is rebuilt from the trees the pause recorded, and the
runner starts again from the conversation with the tool's output as the call's result. From there
the run goes on as any step's run does: it may pause again, or end and reach its gate.
``cannot_carry_on`` is what resume checks first, before it records anything.
"""

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from troupe.core.artifacts import ArtifactStore
from troupe.core.errors import TroupeError
from troupe.core.events import EventStore
from troupe.core.files import directory_lock, replace_file
from troupe.core.identity import Identity
from troupe.core.notices import Notice
from troupe.core.runners.pausing import Resumption
from troupe.core.runners.scratch import is_scratch, make_scratch
from troupe.core.runs import parts
from troupe.core.runs.backends import PERFORM_PID_FILE, lease_dir
from troupe.core.runs.perform import _carry_out, _pid_file, _Prepared, _Ready
from troupe.core.runs.projections import RunView
from troupe.core.runs.recording import _Recorder
from troupe.core.workspaces import Worktree, run_changes, snapshot
from troupe_plugin_sdk import runner as p


def cannot_carry_on(
    store: EventStore, theatre: Path, artifacts: ArtifactStore, view: RunView, performance: str
) -> TroupeError | None:
    """run.cannot-carry-on when what carrying ``view`` on needs is gone: its conversation, its
    worktree, or a tree its diff is taken from (D11). None when everything is there. A run that
    started before runs recorded their limits is refused too: its later parts would have no
    limits to run under (run-limits design D8)."""
    if "limits" not in (view.started or {}):
        return TroupeError(
            "run.cannot-carry-on",
            problem=f"Run {view.run_id} started before troupe recorded a run's limits, so it "
            "can't be carried on under the limits it started with.",
            fix=f"Discard the performance, then perform it again: troupe discard {performance[:8]}",
            details={"run": view.run_id, "missing": ["limits"]},
        )
    mid = view.mid_step or {}
    missing: list[str] = []
    said: list[str] = []
    if not artifacts.contains(str(mid.get("conversation"))):
        missing.append("conversation")
        said.append(f"its conversation ({mid.get('conversation')})")
    workspace = view.workspace
    if workspace.get("kind") == "worktree":
        path = str(workspace["path"])
        if not _worktree_path(theatre, path).is_dir():
            missing.append("worktree")
            said.append(f"its worktree ({path})")
        trees = mid.get("workspace") or {}
        for key in ("baseline", "ownBaseline"):
            if key in trees and not store.vcs.has_tree(str(trees[key])):
                missing.append(key)
                said.append(f"the tree its changes are taken from ({trees[key]})")
    if not missing:
        return None
    return TroupeError(
        "run.cannot-carry-on",
        problem=f"Run {view.run_id} can't be carried on: {', '.join(said)} is gone, and carrying "
        "it on without it would lose what it did or say it changed what it didn't.",
        fix=f"Discard the performance, then perform it again: troupe discard {performance[:8]}",
        details={"run": view.run_id, "missing": missing},
    )


def captured(
    store: EventStore,
    theatre: Path,
    artifacts: ArtifactStore,
    view: RunView,
    announce: Callable[[Notice], None],
) -> dict[str, Any] | None:
    """A paused actor's run's changes, captured as perform captures them at a run's end, for the
    failed end its question's limit gives it: its worktree's diff, and the shared changes its
    parts recorded (mid-step-ask design D9). Nothing runs after the pause, so none are new since.
    None in the theatre. A failure to read is recorded in them, never raised."""
    worktree = _worktree(theatre, view)
    if worktree is None:
        return None
    try:
        before = snapshot(store.vcs, announce)
    except TroupeError as error:
        return {"error": error.to_data()}
    return run_changes(store.vcs, worktree, artifacts, before, view.part_shared, announce)


def _worktree_path(theatre: Path, recorded: str) -> Path:
    return theatre.joinpath(*recorded.split("/"))


def _worktree(theatre: Path, view: RunView) -> Worktree | None:
    """The run's worktree as its start and its latest pause recorded it; None in the theatre."""
    workspace = view.workspace
    if workspace.get("kind") != "worktree":
        return None
    trees = (view.mid_step or {}).get("workspace") or {}
    return Worktree(
        path=_worktree_path(theatre, str(workspace["path"])),
        base=str(workspace["base"]),
        prefix=str(workspace.get("prefix", "")),
        clones=tuple(view.clones or ()),
        baseline=str(trees["baseline"]),
        own_baseline=str(trees["ownBaseline"]) if "ownBaseline" in trees else None,
    )


def _scratch(recorded: str, announce: Callable[[Notice], None]) -> Path:
    """The scratch directory the pause kept, made again, empty, when it's gone (D10). A recorded
    path that isn't one troupe makes is never run in: the run gets a new one, empty, as when it's
    gone (review of 4d7cbb0d)."""
    if not is_scratch(recorded):
        scratch = make_scratch()
        said = f"The run's recorded scratch directory, {recorded}, isn't one troupe makes, so it "
        said += f"was carried on in a new one, {scratch}, empty"
    else:
        scratch = Path(recorded)
        if scratch.is_dir():
            return scratch
        scratch.mkdir(mode=0o700, parents=True, exist_ok=True)
        said = f"The run's scratch directory, {scratch}, was gone when it was carried on, so it "
        said += "was made again, empty"
    announce(
        Notice(
            "run.scratch-lost",
            problem=f"{said}: what the agent kept there before its pause is lost.",
            fix="Nothing to do now. Keep a run's notes in its workspace if they must outlast "
            "a pause.",
            path=str(scratch),
            details={"scratch": str(scratch)},
        )
    )
    return scratch


def _resumption(view: RunView, output: dict[str, Any], conversation: bytes) -> Resumption:
    """What the run's next part starts from: the conversation, the call it paused on, the
    tool's output as that call's result (compact JSON, D4), and the seq after the paused
    result."""
    mid = view.mid_step or {}
    call = mid["call"]
    return Resumption(
        conversation,
        p.ResumedCall(call_id=str(call["callId"]), tool=str(call["tool"])),
        p.CallResult(content=json.dumps(output, separators=(",", ":")), is_error=False),
        int(mid["part"]["result"]["seq"]) + 1,
    )


async def reenter_step(
    prepared: _Prepared,
    ready: _Ready,
    view: RunView,
    output: dict[str, Any],
    direction: str,
) -> RunView:
    """Carry ``view``, an actor's run paused mid-step whose resume is recorded, on as the same
    run: its next part, given the tool's ``output``, then its end and gate as any step's (D10).
    The run as recorded: waiting again, when it paused on a cue that isn't due."""
    session, store, backends = prepared.session, prepared.store, prepared.backends
    theatre, what, run_id = session.theatre, ready.step.what, view.run_id
    performance = str(view.performance)
    # Readied by resume from the run's recorded list, checked before anything was recorded (D4).
    passing = ready.passthrough
    lease = lease_dir(theatre, run_id)
    lease.mkdir(parents=True, exist_ok=True)
    with directory_lock(lease):
        await asyncio.to_thread(replace_file, lease / PERFORM_PID_FILE, _pid_file())
        artifacts = backends.artifact_store(session)
        person = store.command(
            via="cli", actor=prepared.person, stage=prepared.admission, performance=performance
        )
        agent = person.acting_as(
            Identity(kind="agent", id=what.actor, source="troupe"), via="runner"
        )
        recorder = _Recorder(
            performance,
            run_id,
            what,
            store,
            person,
            agent,
            prepared.admission.to_data(),
            str((view.started or {}).get("direction")),
            prepared.send,
            session.cancel.bind(),
            ready.context_full,
            ready.runtime,
            passthrough=passing,
            limits=ready.limits,
            step=ready.step,
            read=artifacts.read,
        )
        await recorder.reopen()
        try:
            worktree = _worktree(theatre, view)
            shared = (
                await asyncio.to_thread(snapshot, store.vcs, recorder.notice)
                if worktree is not None
                else None
            )
            mid = view.mid_step or {}
            scratch = await asyncio.to_thread(_scratch, str(mid["scratch"]), recorder.notice)
            conversation = await asyncio.to_thread(artifacts.read, str(mid["conversation"]))
            carried = parts.Carried(
                _resumption(view, output, conversation),
                scratch,
                view.paused_active_ms,
                tuple(view.part_audits),
                mid.get("expected"),
                tuple(view.part_shared),
            )
            return await _carry_out(
                prepared,
                ready,
                recorder,
                direction,
                (worktree, shared),
                built="builtOn" in view.workspace,
                carried=carried,
            )
        finally:
            recorder.stop()
