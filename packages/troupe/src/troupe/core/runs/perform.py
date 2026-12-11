"""perform: perform an actor or a flow, each step a recorded run (spec: runs, stages, policy,
run-workspaces, flows; perform-status-logs design D4, D5, D8, D9, D11; worktree-stage design D8;
account-for-every-worktree design D1, D2, D5; run-notices-in-history design D2 to D7;
actor-sequences design D2 to D6).

What a performance runs, its steps, is planned in ``troupe.core.runs.plan``; ``_drive`` runs them
in order, each built on the one before, holding the performance's lease throughout, and returns the
last run with its performance's summary. Each step's run goes as below, with its recording in
``troupe.core.runs.recording``.

Everything that can refuse runs first, before a runner starts or anything is written: who is
acting, the policy, the stage's admission, the runner's name, and, for a worktree run, whether the
theatre can have one. Then perform mints the run id, takes the run's lease, stores the direction
as an artifact, plans the run's worktree, and records the run's start, so from here on an event
names the run, and its worktree, before any part of the worktree exists: however perform stops,
status shows the run and discard can clear it. Then it makes the worktree and records that, and
runs the host in the workspace. A failure between the start and the runner ends the run
could-not-start, then fails perform with that error. When the host returns, a worktree run's
changes are captured into the artifact store, with what changed in the repository's shared state,
and recorded in the run's end. Each run event is recorded as it arrives, and each notice raised for
the run from when its id is minted, in the order they arrive, through a worker thread so the event
store's fsyncs and git calls stay off the event loop, and the run's end is recorded once the host
returns and everything before it is. Notices are still sent live as they're raised.

A recording failure never raises into the run host: it cancels the run, no later event or notice is
recorded (a gap would break the seq rule), the end is still attempted with what failed, and then
perform fails with run.recording-failed.
"""

import asyncio
import contextlib
import functools
import shutil
from collections.abc import Awaitable, Callable, Iterator, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from troupe.core import defaults, gates, runtimes, tools
from troupe.core.artifacts import ArtifactStore
from troupe.core.client import messages as m
from troupe.core.client.dispatch import Send
from troupe.core.client.session import Session
from troupe.core.config.kinds import check_actor
from troupe.core.config.merge import Merged
from troupe.core.config_paths import shown
from troupe.core.errors import TroupeError
from troupe.core.events import Command, EventStore
from troupe.core.events.lineage import Actor
from troupe.core.files import directory_lock, replace_file
from troupe.core.identity import Identity
from troupe.core.interim import installed_runner, runner_command, runner_environment
from troupe.core.notices import Notice
from troupe.core.policy import read_policy
from troupe.core.questions.record import Asker
from troupe.core.runners.host import RunnerCommand, RunRequest, not_started, run_actor
from troupe.core.runners.limits import RunLimits
from troupe.core.runners.outcome import Outcome, RunOutcome
from troupe.core.runners.pausing import Resumption
from troupe.core.runs import flow, flow_turns, gate, parts
from troupe.core.runs.backends import PERFORM_PID_FILE, performance_lease_dir, pid_file
from troupe.core.runs.backends import Backends as Backends
from troupe.core.runs.backends import lease_dir as lease_dir
from troupe.core.runs.briefs import (
    Earlier,
    ToolBrief,
    changed_files,
    direction_for,
    final_message,
    history_files,
)
from troupe.core.runs.changes import landing, not_removed, performance_of
from troupe.core.runs.checks import audit_for, declared_effects, expected_data, expected_files_for
from troupe.core.runs.handling import record
from troupe.core.runs.inputs import data as inputs_data
from troupe.core.runs.inputs import machine_recording
from troupe.core.runs.passthrough import NONE, Passthrough, for_carried, for_step
from troupe.core.runs.performance import Performance
from troupe.core.runs.plan import ContextFull as ContextFull
from troupe.core.runs.plan import (
    PerformanceStart,
    performance_inputs,
    plan_steps,
    refuse_inputs_out_of_bounds,
)
from troupe.core.runs.plan import _from_config as _from_config
from troupe.core.runs.plan import _rehearsed_approvers as _rehearsed_approvers
from troupe.core.runs.plan import _StepPlan as _StepPlan
from troupe.core.runs.plan import _ToolStepPlan as _ToolStepPlan
from troupe.core.runs.plan import _What as _What
from troupe.core.runs.plan import resolve_context_full as resolve_context_full
from troupe.core.runs.projections import RunView, fold_runs
from troupe.core.runs.queries import (
    landing_summary,
    leased_pid,
    summarise_performance,
)
from troupe.core.runs.recording import _as_troupe_error as _as_troupe_error
from troupe.core.runs.recording import _Failure
from troupe.core.runs.recording import _Recorder as _Recorder
from troupe.core.runs.rehearsals import rehearsed
from troupe.core.runs.tool_runs import pending_landing, run_tool_step
from troupe.core.runtimes import RunRuntime
from troupe.core.sources.observe import Checked
from troupe.core.stages import load_stage
from troupe.core.tools import Recorded, running
from troupe.core.vcs import SharedState
from troupe.core.workspaces import (
    Planned,
    Worktree,
    build_on,
    make_worktree,
    plan_worktree,
    remove_worktree,
    snapshot,
    worktree_base,
    worktree_path,
)
from troupe.core.workspaces import run_changes as _changes
from troupe.core.zones import machine_zone, zone_of
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk import values
from troupe_plugin_sdk.credential import CREDENTIAL_VARIABLE
from troupe_plugin_sdk.outputs import outputs_data
from troupe_plugin_sdk.runner import ASK


def refuse_scratch_in_theatre(root: Path, theatre: Path) -> Path:
    """``root``, where runs' scratch directories are made, unless it's inside the theatre, which
    is refused before anything is recorded (spec: effects, "Every run gets scratch space outside
    its declaration")."""
    resolved, inside = root.resolve(), theatre.resolve()
    # A theatre inside the root is fine: each run's directory is a new one made in the root.
    if resolved.is_relative_to(inside):
        raise TroupeError(
            "run.scratch-in-theatre",
            problem=f"Runs' scratch directories would be made in {root}, which is inside the "
            f"theatre {theatre}, so what a run writes there would be among your files.",
            fix="Set RUN_SCRATCH_ROOT to a directory outside the theatre, or leave it unset to "
            "use the platform's temporary directory.",
            details={"scratchRoot": str(root)},
        )
    return resolved


def _pid_file() -> bytes:
    return pid_file()


@contextlib.contextmanager
def performance_lease(theatre: Path, performance_id: str) -> Iterator[None]:
    """Hold the performance for as long as the block drives it, with this process's id in the
    lease, so between two steps nothing reads it as interrupted or settles it (#553 deep review
    F2). Taken before the first step's start is recorded, released after the last step's gate."""
    lease = performance_lease_dir(theatre, performance_id)
    lease.mkdir(parents=True, exist_ok=True)
    with directory_lock(lease), leased_pid(lease):
        yield


def _ignore(_: object) -> None:
    """Drops an update: the rehearsed sync before the real one reports nothing."""


@dataclass(frozen=True)
class _Prepared:
    """What every step of one perform shares: who is acting, the stage and what admitted it, the
    store, and where runs' scratch directories go."""

    session: Session
    send: Send
    backends: Backends
    store: EventStore
    person: Actor
    stage: Any
    admission: Any
    policy: Any
    scratch_root: Path


@dataclass(frozen=True)
class _Ready:
    """A step resolved for running: its plan, the runner's command, its context policy and its
    runtime as they resolved (everything that can refuse it has passed)."""

    step: _StepPlan
    argv: list[str]
    context_full: ContextFull
    runtime: RunRuntime | None
    zone: str | None = None
    """The machine's zone, for an actor that declares outputs: run/start sends it, and Output
    reads a value in it (agent-step-tools design D4). None when the actor declares none."""
    passthrough: Passthrough = NONE
    """The variables its run passes through, by name and with their values (env-passthrough)."""


Ready = _Ready | _ToolStepPlan
"""A step ready to run: an actor's, with every check made, or a tool's."""


def _readied(
    prepared: _Prepared,
    step: _StepPlan | _ToolStepPlan,
    merged: Merged,
    started: Mapping[str, Any] | None = None,
) -> Ready:
    if isinstance(step, _ToolStepPlan):
        return step
    return _ready(prepared, step, merged, started)


def _actors(steps: list[Ready]) -> list[_Ready]:
    return [ready for ready in steps if isinstance(ready, _Ready)]


async def _base(prepared: _Prepared, steps: list[Ready]) -> tuple[str, str] | None:
    """The commit and prefix the performance's worktrees are made at, when any step has one."""
    actors = _actors(steps)
    if not any(ready.step.what.workspace == "worktree" for ready in actors):
        return None
    return await asyncio.to_thread(worktree_base, prepared.store.vcs, actors[0].step.what.actor)


async def perform(
    request: m.PerformRequest, session: Session, send: Send, *, backends: Backends | None = None
) -> m.PerformResult:
    """Perform the actor or flow ``request`` names, each step a recorded run; the result is the
    last run, with its performance's summary."""
    prepared = await prepare(session, send, backends or Backends())
    store = prepared.store
    # Imported here, so the queries and changes that share this module don't load config's
    # handlers (cli-starts-fast design D5). The sync sweeps hand edits into config first, and makes
    # the files what config says: a rehearsal does every check and records and writes nothing
    # (spec: config-hand-edits, "Every command that uses config sweeps first").
    from troupe.core.config.commands import sync_files

    # First as a rehearsal: every check the sync makes, and the config it would leave, so a
    # perform refused below records and writes nothing. A rehearsed perform shows what it found.
    quiet: Send = send if request.rehearse else _ignore
    synced = await asyncio.to_thread(
        functools.partial(sync_files, session, store, quiet, rehearse=True)
    )
    performing, planned = plan_steps(
        synced.merged, request.actor, session.clock(), zone_of(session)
    )

    def recording() -> values.Recording:
        return machine_recording(session)

    given = performance_inputs(synced.merged, request.actor, request.inputs, recording)
    refuse_inputs_out_of_bounds(request.actor, planned, given, recording)
    steps = [_readied(prepared, step, synced.merged) for step in planned]
    direction = request.direction or ""
    base = await _base(prepared, steps)
    if request.rehearse:
        return m.PerformResult(
            rehearsal=rehearsed(prepared, performing, steps, direction, base, given)
        )
    # Now for real, just before the run: hand edits recorded, files written. The run uses the
    # config this leaves, and records its version.
    synced = await asyncio.to_thread(functools.partial(sync_files, session, store, send))
    performed, planned = plan_steps(synced.merged, request.actor, session.clock(), zone_of(session))
    given = performance_inputs(synced.merged, request.actor, request.inputs, recording)
    refuse_inputs_out_of_bounds(request.actor, planned, given, recording)
    steps = [_readied(prepared, step, synced.merged) for step in planned]
    performance_id = str(uuid4())
    start = PerformanceStart(
        performance_id, performed, [step.recorded() for step in planned], direction, inputs=given
    )
    with stopped_says(prepared, performance_id), performance_lease(session.theatre, performance_id):
        summary = await _drive(
            prepared, steps, performance_id, direction, base, start=start, inputs=given
        )
    performance = await asyncio.to_thread(
        summarise_performance, store, performance_id, session.theatre
    )
    landed = await asyncio.to_thread(
        landing_summary, store, performance_id, session.theatre, summary
    )
    return m.PerformResult(run=summary, performance=performance, landing=landed)


@contextlib.contextmanager
def stopped_says(prepared: _Prepared, performance_id: str) -> Iterator[None]:
    """A flow that perform, or approve carrying it on, leaves with an error, part-way: the error's
    fix also says what settles the work so far, read from the flow decider once the drive has let
    go of the flow, so it names only a command that state allows (#553 decider, R5 [32])."""
    try:
        yield
    except TroupeError as error:
        hint = _settle_hint_after(prepared, performance_id)
        if hint is None:
            raise
        raise TroupeError(
            error.code,
            problem=error.problem,
            fix=f"{error.fix} {hint}",
            path=error.path,
            details=dict(error.details),
        ) from error


def _settle_hint_after(prepared: _Prepared, performance_id: str) -> str | None:
    """What settles a flow stopped part-way, or None for one step, or a flow not stopped."""
    from troupe.core.runs.handling import read_state

    try:
        state, _ = read_state(prepared.store, prepared.session.theatre, performance_id)
    except TroupeError, ValueError, TypeError:
        return None
    if not state.multi or state.holder is None or state.local.driven:
        # Still driven (a refused claim while another carry-on runs): nothing to settle yet
        # (#553 review r1, R1-11).
        return None
    if state.phase not in ("in-step", "gone-on", "pending-last", "ended-unsettled"):
        return None
    return f"Performance {state.short} stopped: {flow.holder_fix(state)}"


async def prepare(session: Session, send: Send, backends: Backends) -> _Prepared:
    """What every perform, and approve carrying a flow on, runs its steps with: the store, who
    is performing, the stage's admission under policy, and the scratch root."""
    store = await asyncio.to_thread(backends.event_store, session)
    person_identity = await asyncio.to_thread(store.identify)
    stage = load_stage(defaults.STAGE)
    policy = read_policy(session.env)
    admission = stage.admit(policy)
    scratch_root = refuse_scratch_in_theatre(defaults.run_scratch_root(), session.theatre)
    return _Prepared(
        session, send, backends, store, person_identity, stage, admission, policy, scratch_root
    )


@dataclass(frozen=True)
class _BuiltOn:
    """What a flow's later step is built on: the run of the step before, and the performance's
    diff so far, None when nothing has changed yet (actor-sequences design D3)."""

    run_id: str
    patch: str | None


async def _drive(
    prepared: _Prepared,
    steps: list[Ready],
    performance_id: str,
    direction: str,
    base: tuple[str, str] | None,
    *,
    start: PerformanceStart | None = None,
    earlier: list[Earlier] | None = None,
    built_on: _BuiltOn | None = None,
    before: m.RunSummary | None = None,
    inputs: Mapping[str, values.Value] | None = None,
    reenter: Callable[[_Ready, str], Awaitable[RunView]] | None = None,
) -> m.RunSummary:
    """Run ``steps`` in order, each built on the one before, until the last step's gate, a gate
    that waits, or a step that doesn't succeed; the last run's summary. ``earlier`` are the steps
    that ran before ``steps[0]``, and ``before`` the last of them, when approve carries a waiting
    flow on: a cancel before the next step starts returns it (actor-sequences design D2, D7).
    ``reenter`` carries ``steps[0]``'s paused run on, rather than starting it (D10)."""
    store, artifacts = prepared.store, prepared.backends.artifact_store(prepared.session)
    done: list[Earlier] = list(earlier or [])
    summary: m.RunSummary | None = before
    for ready in steps:
        if summary is not None and prepared.session.cancel.requested:
            # Cancelled between two steps: the engine ends the performance cancelled, and the next
            # step doesn't start. The work so far waits, to be settled whole through the
            # performance (#553 deep review, Ctrl-C between steps).
            await asyncio.to_thread(_cancel_between_steps, prepared, performance_id)
            return summary
        if isinstance(ready, _ToolStepPlan):
            first = ready.position.first
            view = await run_tool_step(
                prepared,
                ready,
                performance_id,
                start=start if first else None,
                given=inputs or {},
                earlier=done,
            )
            if view.paused:
                # Paused on its cue: perform stops here, and resume carries it on (D7).
                return view.summary("waiting")
            summary = view.summary("ended")
            if ready.position.last and summary.outcome == "succeeded":
                # A tool's step that didn't succeed failed the performance: nothing lands (D5).
                await asyncio.to_thread(land_at_end, prepared, performance_id)
            move = flow_turns.decide_advance(
                flow_turns.Advance(
                    performance=performance_id,
                    outcome=summary.outcome,
                    state=None,
                    last=ready.position.last,
                    cancelled=False,
                    ended=False,
                    tool=True,
                )
            )
            if (move.result or {}).get("move") != "start":
                return summary
            done.append(
                await asyncio.to_thread(
                    _earlier, store, artifacts, ready.position.index, ready.tool, view
                )
            )
            continue  # the work so far, and what it's built on, pass through unchanged (D5)
        told = direction_for(direction, ready.step.own_direction, done, inputs_data(inputs or {}))
        try:
            view = await (
                reenter(ready, told)
                if reenter is not None and ready is steps[0]
                else _run_step(
                    prepared,
                    ready,
                    performance_id,
                    told,
                    base,
                    start=start if ready.step.position.first else None,
                    built_on=built_on,
                    history=history_files(done, inputs_data(inputs or {})),
                )
            )
        except _NotStarted as stopped:
            shutil.rmtree(stopped.lease, ignore_errors=True)
            await asyncio.to_thread(_cancel_between_steps, prepared, performance_id)
            if summary is None:
                raise RuntimeError("only a later step is cancelled before it starts") from None
            return summary
        if view.paused:
            # Its agent's call paused it mid-step: perform stops here, at no gate (D8).
            return view.summary("waiting")
        summary = view.summary("ended")
        changes = summary.changes.to_data() if summary.changes is not None else {}
        move = flow_turns.decide_advance(
            flow_turns.Advance(
                performance=performance_id,
                outcome=summary.outcome,
                state=changes.get("state"),
                last=ready.step.position.last,
                cancelled=False,
                ended=False,
            )
        )
        if (move.result or {}).get("move") != "start":
            return summary
        position = ready.step.position
        done.append(
            await asyncio.to_thread(
                _earlier,
                store,
                artifacts,
                position.index,
                ready.step.what.actor,
                view,
                declares_outputs=bool(ready.step.what.outputs),
            )
        )
        built_on = _BuiltOn(view.run_id, _so_far(changes, built_on))
    if summary is None:
        raise RuntimeError("a performance has at least one step")
    return summary


class _NotStarted(Exception):  # noqa: N818 - control flow, never shown
    """A later step cancelled before its start was recorded: ``lease`` is its unused lease."""

    def __init__(self, lease: Path) -> None:
        super().__init__(str(lease))
        self.lease = lease


def _cancel_between_steps(prepared: _Prepared, performance_id: str) -> None:
    """Ctrl-C between two steps, as the engine decides it (``flow_turns.decide_advance``): the
    performance ends cancelled, unless it has ended already."""
    store = prepared.store
    loaded = store.load(UUID(performance_id))
    if not isinstance(loaded, Performance):
        return
    move = flow_turns.decide_advance(
        flow_turns.Advance(
            performance=performance_id,
            outcome="succeeded",
            state="approved",
            last=False,
            cancelled=True,
            ended=loaded.outcome is not None,
        )
    )
    command = store.command(via="cli", actor=prepared.person).in_performance(performance_id)
    record(store, move.emits, {}, command)


def _so_far(changes: dict[str, Any], built_on: _BuiltOn | None) -> str | None:
    """The performance's diff so far after a step whose changes are ``changes``, built on
    ``built_on`` (None for the first step): unchanged when the step changed nothing itself, else
    its work so far, None when that left nothing, as when it undid the steps before it."""
    if "diff" not in changes:
        return built_on.patch if built_on is not None else None
    return landing(changes, built=built_on is not None)


def _earlier(
    store: EventStore,
    artifacts: ArtifactStore,
    index: int,
    actor: str,
    view: RunView,
    *,
    declares_outputs: bool = False,
) -> Earlier:
    """The step that just ran, as later steps are told about it and read its history. An actor
    that ``declares_outputs`` has the outputs its run's end recorded (agent-step-tools D10)."""
    [logged] = fold_runs(store.history(UUID(view.run_id)), keep_log=True).values()
    step_id = _step_id(store, view, index)
    if view.tool is not None:
        return Earlier(
            index,
            actor,
            str(((view.ended or {}).get("outcome") or {}).get("outcome", "ended")),
            (),
            None,
            None,
            tuple(logged.log),
            tool=ToolBrief(
                inputs=dict(view.tool.get("inputs") or {}),
                output=dict((view.ended or {}).get("output") or {}),
                pause=dict(view.pause) if view.pause is not None else None,
            ),
            step_id=step_id,
        )
    changes = view.changes() or {}
    diff = artifacts.read(changes["diff"]) if "diff" in changes else None
    outcome = ((view.ended or {}).get("outcome") or {}).get("outcome", "ended")
    return Earlier(
        index,
        actor,
        str(outcome),
        changed_files(diff),
        final_message(view.ended),
        diff,
        tuple(logged.log),
        step_id=step_id,
        changes=str(changes["state"]) if "state" in changes else None,
        outputs=_recorded_outputs(view) if declares_outputs else None,
    )


def _recorded_outputs(view: RunView) -> dict[str, Any]:
    """The outputs an actor's run's end recorded in its result, by name; empty when it set none
    (only a succeeded run records them: agent-step-tools D8)."""
    result = ((view.ended or {}).get("outcome") or {}).get("result") or {}
    outputs = result.get("outputs") if isinstance(result, dict) else None
    return dict(outputs) if isinstance(outputs, dict) else {}


def _step_id(store: EventStore, view: RunView, index: int) -> str | None:
    """Step ``index``'s id, as its performance's start recorded it (spec: step-references)."""
    performance = store.load(UUID(performance_of(view)))
    if not isinstance(performance, Performance):
        raise TypeError(f"run {view.run_id}'s performance stream doesn't hold a performance")
    recorded = performance.steps[index - 1].get("id")
    return str(recorded) if recorded is not None else None


def _ready(
    prepared: _Prepared, step: _StepPlan, merged: Merged, started: Mapping[str, Any] | None = None
) -> _Ready:
    """``step`` with every check that can refuse it made: its actor's config, its runner, its
    context policy, its runtime and its pass-through list: resolved, or, for a run carried on
    mid-step, the one its start (``started``) recorded (env-passthrough design D4)."""
    what = step.what
    argv = runner_command(what.runner)
    check_actor(what.actor, merged.config)
    context_full = resolve_context_full(
        what.actor, what.on_context_full, prepared.policy.compaction
    )
    runtime = (
        runtimes.for_run(
            what.runtime,
            what.actor,
            what.model,
            merged.config,
            prepared.session.env,
            runner=what.runner,
        )
        if what.runtime is not None
        else None
    )
    zone = _outputs_zone(prepared.session, what) if what.outputs else None
    if zone is None and ASK in what.tools:
        # An ask's recommendation is read in it (mid-step-ask design D4).
        zone = str(machine_zone(prepared.session).key)
    env = prepared.session.env
    if started is None:
        passing = for_step(what, runtime, env)
    else:
        passing = for_carried(started, what, runtime, env)
    return _Ready(step, list(argv), context_full, runtime, zone, passing)


def _outputs_zone(session: Session, what: _What) -> str:
    """For an actor that declares outputs: refused unless its runner offers the step tools, and
    the machine's zone, which run/start sends (agent-step-tools design D4, D9)."""
    if not installed_runner(what.runner).step_tools:
        raise TroupeError(
            "performance.runner-lacks-step-tools",
            problem=f"The actor {what.actor} declares outputs, which its agent sets with the "
            f"Output tool, but its runner, {what.runner}, doesn't offer the step tools.",
            fix=f"Run {what.actor} on a runner that offers them (troupe config set "
            f"{shown(('actors', what.actor, 'runner'))}=<runner>), or remove its outputs.",
            details={"actor": what.actor, "runner": what.runner},
        )
    return str(machine_zone(session).key)


def _declared_outputs(what: _What) -> dict[str, dict[str, object]] | None:
    """The actor's declared outputs as run/start sends them; None when it declares none."""
    return outputs_data(what.outputs) if what.outputs else None


def _run_request(run_id: str, direction: str, workspace: Path, ready: _Ready) -> RunRequest:
    """The run/start request for a step's run: its first part, before any resume (D10)."""
    what, runtime = ready.step.what, ready.runtime
    return RunRequest(
        run_id,
        direction,
        workspace,
        what.options,
        character=what.character,
        effects=what.effects,
        runtime=(p.RunStartRuntime.from_data(runtime.run_start()) if runtime is not None else None),
        credential=runtime.value if runtime is not None else None,
        passed=ready.passthrough.masked(),
        on_context_full=ready.context_full.value,
        outputs=_declared_outputs(what),
        zone=ready.zone,
        actor=what.actor,
        pausing=tuple(tools.pausing_tool(name) for name in what.tools),
    )


async def _run_step(
    prepared: _Prepared,
    ready: _Ready,
    performance_id: str,
    direction: str,
    base: tuple[str, str] | None,
    *,
    start: PerformanceStart | None = None,
    built_on: _BuiltOn | None = None,
    history: dict[str, bytes] | None = None,
) -> RunView:
    """Run one step of a performance as a run, from its lease to its gate, and return the run as
    recorded. The first step's start records the performance's (``start``)."""
    session, store, backends, send = (
        prepared.session,
        prepared.store,
        prepared.backends,
        prepared.send,
    )
    theatre, vcs = session.theatre, store.vcs
    step, what, runtime, context_full = (
        ready.step,
        ready.step.what,
        ready.runtime,
        ready.context_full,
    )
    run_id = str(uuid4())
    lease = lease_dir(theatre, run_id)
    lease.mkdir(parents=True)
    with directory_lock(lease):
        # Before the start is recorded, so any run that can be seen has it (run-test-timing D4, D5).
        await asyncio.to_thread(replace_file, lease / PERFORM_PID_FILE, _pid_file())
        artifacts = backends.artifact_store(session)
        direction_ref = await asyncio.to_thread(artifacts.put, direction.encode("utf-8"))
        if start is not None:
            # The performance records its own direction, not its first step's (which may add the
            # step's own), so carrying a flow on tells later steps what it was given.
            start.direction_ref = await asyncio.to_thread(
                artifacts.put, start.direction.encode("utf-8")
            )
        person = store.command(
            via="cli", actor=prepared.person, stage=prepared.admission, performance=performance_id
        )
        agent = person.acting_as(
            Identity(kind="agent", id=what.actor, source="troupe"), via="runner"
        )
        cancel = session.cancel.bind()
        # From here every notice is the run's: sent live, and recorded in its history
        # (run-notices-in-history design D2).
        recorder = _Recorder(
            performance_id,
            run_id,
            what,
            store,
            person,
            agent,
            prepared.admission.to_data(),
            direction_ref,
            send,
            cancel,
            context_full,
            runtime,
            passthrough=ready.passthrough,
            step=step,
            start=start,
            read=artifacts.read,
        )
        try:
            announce = recorder.notice
            planned: Planned | None = None
            if base is not None and what.workspace == "worktree":
                planned = await asyncio.to_thread(
                    plan_worktree, vcs, theatre, run_id, base[0], base[1], announce
                )
            recorded_workspace = (
                planned.record(theatre, built_on=built_on.run_id if built_on else None)
                if planned is not None
                else {"kind": "theatre"}
            )
            if built_on is not None and session.cancel.requested:
                # Cancelled while this later step was being planned: it doesn't start, and
                # nothing of it is recorded (#553 deep review, Ctrl-C between steps).
                raise _NotStarted(lease)
            await recorder.start(recorded_workspace)
            if start is not None:
                send(
                    m.PerformanceStarted(
                        performance_id=performance_id,
                        performed=m.Performed(kind=start.performed.kind, name=start.performed.name),
                        steps=step.position.total,
                    )
                )
            send(
                m.Started(
                    run_id=run_id,
                    performance_id=performance_id,
                    step=step.position.index,
                    steps=step.position.total,
                    actor=what.actor,
                    worktree=recorded_workspace["path"] if planned is not None else None,
                )
            )
            worktree: Worktree | None = None
            shared_before: SharedState | None = None
            try:
                if planned is not None:
                    worktree = await asyncio.to_thread(make_worktree, vcs, planned, announce)
                    worktree = await asyncio.to_thread(
                        _build, prepared, worktree, built_on, history or {}, announce
                    )
                    await recorder.made(worktree)
                    shared_before = await asyncio.to_thread(snapshot, vcs, announce)
            except Exception as error:
                await _could_not_start(recorder, run_id, error, backends.limits)
                raise
            return await _carry_out(
                prepared,
                ready,
                recorder,
                direction,
                (worktree, shared_before),
                built=built_on is not None,
            )
        finally:
            recorder.stop()


async def _carry_out(
    prepared: _Prepared,
    ready: _Ready,
    recorder: _Recorder,
    direction: str,
    made: tuple[Worktree | None, SharedState | None],
    *,
    built: bool,
    carried: parts.Carried | None = None,
) -> RunView:
    """A step's run from its runner's start to its gate, in parts: its first, or, carried on by
    resume, the next (D10). ``made``: its worktree and the shared state before it. The run as
    recorded: waiting, when a part paused on a cue that isn't due."""
    session, store, backends = prepared.session, prepared.store, prepared.backends
    theatre, vcs, what, run_id = session.theatre, store.vcs, ready.step.what, recorder.run_id
    worktree, shared_before = made
    artifacts, announce = backends.artifact_store(session), recorder.notice
    workspace = worktree.cwd if worktree is not None else prepared.stage.workspace(theatre)
    environment = runner_environment(what.runner, session.env) | dict(ready.passthrough.passed)
    if ready.runtime is not None and ready.runtime.value is not None:
        # After the table's variables, so one already in perform's environment never passes.
        environment[CREDENTIAL_VARIABLE] = ready.runtime.value
    command = RunnerCommand(list(ready.argv), cwd=workspace, env=environment)
    request = _run_request(run_id, direction, workspace, ready)
    # One effect check for the whole run, its state before taken at the first part (D10).
    effect = expected_files_for(what, workspace, carried.expected if carried else None)

    def part(
        resume: Resumption | None = None, scratch: Path | None = None, active_ms: int = 0
    ) -> Awaitable[RunOutcome]:
        """One runner process of the run: the first, or one carrying it on (D10)."""
        baseline = (worktree.own_baseline or worktree.baseline) if worktree else None
        return run_actor(
            command,
            replace(request, resume=resume, scratch=scratch),
            store=artifacts,
            effect=effect,
            audit=audit_for(what, workspace, vcs, baseline),
            limits=parts.remaining(backends.limits, active_ms),
            on_event=recorder.on_event,
            on_announce=announce,
            cancel=recorder.cancel,
            scratch_root=prepared.scratch_root,
        )

    ran = await _run_parts(
        prepared,
        recorder,
        part,
        made,
        artifacts,
        carried,
        lambda: expected_data(effect, what, workspace),
    )
    if not ran.waits:
        outcome = parts.judged(
            ran.outcome,
            ran.audits,
            what.actor,
            declared_effects(what),
            in_theatre=worktree is None,
        )
        data = outcome.to_data()
        del data["runId"]
        if ran.audits and "audit" in data:
            data["audit"] = parts.merged_audit(ran.audits, data["audit"])
        changes = None
        if worktree is not None and shared_before is not None:
            # Since the last part's start, or its pause, composed with the earlier parts' (D10).
            since = ran.shared_before or shared_before
            changes = await asyncio.to_thread(
                _changes, vcs, worktree, artifacts, since, ran.shared, announce
            )
        try:
            await recorder.end(data, changes)
        except Exception as error:
            raise _recording_failed(
                run_id, recorder.failure, outcome, ended=_as_troupe_error(error)
            ) from error
        if recorder.failure is not None:
            raise _recording_failed(run_id, recorder.failure, outcome, ended=None)
        await _troupes_turn(
            ready.step,
            str(data.get("outcome")),
            changes,
            artifacts,
            store,
            theatre,
            run_id,
            recorder.person,
            announce,
            built=built,
        )
    recorded = await asyncio.to_thread(store.history, UUID(run_id))
    return fold_runs(recorded)[run_id]


async def _run_parts(
    prepared: _Prepared,
    recorder: _Recorder,
    part: parts.Part,
    made: tuple[Worktree | None, SharedState | None],
    artifacts: ArtifactStore,
    carried: parts.Carried | None,
    expected: Callable[[], dict[str, str] | None],
) -> parts.Parts:
    """Run the step's run in parts, telling the client of a pause it waits on (D8, D10).
    ``expected``: the expected files' state at the run's start, which each pause records."""
    session, performance_id, step = prepared.session, recorder.performance_id, recorder.step

    def context() -> running.ToolContext:
        # An ask mid-step reads the actor's and the theatre's settings (mid-step-ask design D6),
        # and a wait-for their waitFor ones (wait-for design D9).
        asking = recorder.what.asking
        return running.ToolContext(
            session.clock(),
            zone_of(session),
            asking.theatre_to,
            performance_id,
            asking.limits,
            Asker(recorder.what.actor, asking.to),
            waiting=asking.waiting,
        )

    def waiting(paused: parts.MidStepPause) -> None:
        prepared.send(
            m.Paused(
                run_id=recorder.run_id,
                performance_id=performance_id,
                step=step.position.index,
                steps=step.position.total,
                tool=paused.call.tool,
                cue=m.pause_cue(paused.cue),
                actor=recorder.what.actor,
                last=m.LastCheckData.of(paused.observed) if paused.observed else None,
            )
        )

    async def observe(inputs: Mapping[str, Recorded]) -> Checked:
        # A wait-for the agent called asks its source as at the performance's start (wait-for
        # design D2, D3).
        sources = recorder.what.sources
        checker = session.sources(sources, session.env, prepared.store.vcs.remote_url)
        return await running.observe(inputs, checker)

    worktree, shared_before = made
    before = (prepared.store.vcs, shared_before) if shared_before is not None else None
    ran = await parts.run_parts(
        part,
        recorder,
        context,
        artifacts.read,
        worktree,
        before,
        recorder.notice,
        waiting,
        carried,
        expected=expected,
        observe=observe,
    )
    if ran.outcome.outcome is Outcome.PAUSED and not ran.waits:
        # Its events failed to record, so its pause isn't recorded either, and it has no end:
        # Run.Ended can't hold a paused outcome (review of 4d7cbb0d).
        raise _recording_failed(
            recorder.run_id,
            recorder.failure,
            ran.outcome,
            ended=None,
            paused=recorder.performance_id,
        )
    return ran


def land_at_end(prepared: _Prepared, performance_id: str) -> None:
    """The flow's last step, a tool's, has ended: land the work approved to be kept at the end,
    as troupe's turn at the landing step's gate, checking again that it applies; a conflict
    passes to director with a cue on that run (pause-and-resume D13)."""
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


def _write_history(worktree: Worktree, history: dict[str, bytes]) -> None:
    """The history files written where the step reads them: under ``.troupe/``, so never in its
    diff."""
    for path, data in history.items():
        target = worktree.cwd.joinpath(*path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def _build(
    prepared: _Prepared,
    worktree: Worktree,
    built_on: _BuiltOn | None,
    history: dict[str, bytes],
    announce: Callable[[Notice], None],
) -> Worktree:
    """A flow's later step's worktree: the performance's diff so far applied inside it, the step
    before's worktree removed (its work lives on here), and the earlier steps' history written
    where the step can read it (actor-sequences design D3, D5, D6). With nothing to build on, as
    after a leading tool step, it still holds the history (questions D12)."""
    if built_on is None:
        # Nothing to build on: a first step, or one after leading tool steps, whose history
        # holds the performance's inputs and those steps (questions D12).
        _write_history(worktree, history)
        return worktree
    vcs = prepared.store.vcs
    if built_on.patch is not None:
        patch = worktree.path.parent / f"{worktree.path.name}.sofar.diff"
        artifacts = prepared.backends.artifact_store(prepared.session)
        patch.write_bytes(artifacts.read(built_on.patch))
        try:
            worktree = build_on(vcs, worktree, patch, announce)
        finally:
            with contextlib.suppress(FileNotFoundError):
                patch.unlink()
    else:
        # Nothing so far to build on, as when a step undid the ones before it: the step's own
        # diff is still taken from its starting tree, and its end records the work so far beside
        # it, as every later step's does (actor-sequences design D4).
        worktree = replace(worktree, own_baseline=worktree.baseline)
    _write_history(worktree, history)
    theatre = prepared.session.theatre
    try:
        remove_worktree(vcs, theatre, built_on.run_id, announce)
    except TroupeError:
        # Its work lives on here and in the artifact store, so the flow goes on; the settle
        # that ends the flow tries again (#553 deep review pass 9, N9-2). Shown, not recorded,
        # as every workspace.not-removed is.
        where = worktree_path(theatre, built_on.run_id).relative_to(theatre).as_posix()
        notice = not_removed(
            theatre,
            built_on.run_id,
            where,
            f"Run {built_on.run_id}'s work went on to its flow's next step, and its worktree "
            f"at {where} couldn't be removed.",
        )
        prepared.send(m.NoticeUpdate(notice=m.NoticeData.of(notice)))
    return worktree


async def _troupes_turn(
    step: _StepPlan,
    outcome: str,
    changes: dict[str, Any] | None,
    artifacts: ArtifactStore,
    store: EventStore,
    theatre: Path,
    run_id: str,
    person: Command,
    announce: Callable[[Notice], None],
    *,
    built: bool,
) -> None:
    """troupe's turn at a run's gate, when its list starts with troupe: keep the changes, or pass
    and raise a cue (spec: gates; manual-gates design D3). A list that starts with a person had
    its cue recorded with the end. ``built``: its worktree was built on earlier steps' work, which
    a flow's first actor step's isn't, even after a tool step (D5)."""
    approvers = step.approvers
    if (
        approvers is None
        or changes is None
        # Before a flow's landing step, the gate was settled with the step's end, or not reached.
        or not step.position.lands
        or not gate.reaches_gate(outcome, changes, built=built)
        or gate.first_is_a_person(approvers.value)
    ):
        return
    work = landing(changes, built=built)
    if work is None:
        return
    patch = await asyncio.to_thread(artifacts.read, work)
    await asyncio.to_thread(
        functools.partial(
            gate.troupes_step,
            store,
            theatre,
            patch,
            run_id,
            approvers.value,
            person,
            announce,
            # Tool steps follow: kept when the flow ends, checked now (D13).
            **({"keep_at_end": True} if not step.position.last else {}),
        )
    )


async def _could_not_start(
    recorder: _Recorder, run_id: str, error: Exception, limits: RunLimits | None
) -> None:
    """End a run that failed after its start and before its runner started: could-not-start,
    with ``error``, and no changes, since the runner never ran (account-for-every-worktree design
    D5). The caller raises ``error`` afterwards. When the end can't be recorded either, raises
    run.recording-failed naming both, and the run shows as interrupted."""
    stopped = _as_troupe_error(error)
    data = not_started(run_id, limits, stopped).to_data()
    del data["runId"]
    try:
        await recorder.end(data, None)
    except Exception as ended:
        failed = _as_troupe_error(ended)
        # A flow is settled whole, through its performance (#553 review r1, R1-9).
        position = recorder.step.position
        flowing = not (position.first and position.last)
        target = recorder.performance_id[:8] if flowing else run_id[:8]
        what = "the flow" if flowing else "the run"
        raise TroupeError(
            "run.recording-failed",
            problem=f"Run {run_id} couldn't start: {stopped.problem} Its end couldn't be recorded "
            f"either ({failed.problem}), so status shows it as interrupted.",
            fix=f"{stopped.fix} Then discard {what} to remove anything it left: troupe discard "
            f"{target}",
            details={"run": run_id, "error": stopped.to_data(), "endError": failed.to_data()},
        ) from ended


def _recording_failed(
    run_id: str,
    failure: _Failure | None,
    outcome: RunOutcome,
    *,
    ended: TroupeError | None,
    paused: str | None = None,
) -> TroupeError:
    """run.recording-failed. ``paused``: the performance of a run whose part paused after its
    recording failed, so neither its pause nor an end was recorded."""
    transcript = outcome.transcript
    first = failure.error if failure is not None else ended
    if first is None:
        raise ValueError("a recording failure needs something that failed")
    if failure is None:
        where = "for the run's end"
    elif failure.seq is not None:
        where = f"from run event {failure.seq} on"
    else:
        where = f"from the notice {failure.notice} on"
    if paused is not None:
        end = "Its agent paused it, but neither the pause nor an end was recorded, so status "
        end += "shows it as interrupted."
    elif ended is not None:
        end = "Its end couldn't be recorded either, so status shows it as interrupted."
    else:
        end = "Its end was recorded, saying where recording stopped."
    settle = f" Then troupe discard {paused[:8]} removes what it left." if paused else ""
    return TroupeError(
        "run.recording-failed",
        problem=f"Run {run_id} couldn't be recorded {where}: {first.problem} The run was "
        f"stopped. {end}",
        fix=f"{first.fix}{settle} The run's transcript is kept as {transcript or 'nothing'}.",
        details=_recording_details(run_id, failure, first, outcome, ended=ended),
    )


def _recording_details(
    run_id: str,
    failure: _Failure | None,
    first: TroupeError,
    outcome: RunOutcome,
    *,
    ended: TroupeError | None,
) -> dict[str, object]:
    """run.recording-failed's details, leaving out what it can't name: no seq when no run event
    failed, no notice when no notice failed, no end error when the end was recorded, no transcript
    or its format when the runner never started."""
    details: dict[str, object] = {"run": run_id, "error": first.to_data()}
    if failure is not None and failure.seq is not None:
        details["failedAt"] = failure.seq
    if failure is not None and failure.notice is not None:
        details["notice"] = failure.notice
    if ended is not None:
        details["endError"] = ended.to_data()
    if outcome.transcript is not None and outcome.transcript_format is not None:
        details["transcript"] = outcome.transcript
        details["transcriptFormat"] = str(outcome.transcript_format)
    return details
