"""A flow's tool step, run as a run with no runner, stage or worktree (pause-and-resume D7): its
references resolved when it starts (step-references design D6), its start recorded, then the
tool's end, its pause or its failure (questions design D5), or an end saying it couldn't start.
Split from perform, which drives every step."""

import asyncio
import dataclasses
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from uuid import UUID, uuid4

from troupe.core import tools
from troupe.core.client import messages as m
from troupe.core.config import references
from troupe.core.config.tool_steps import step_label
from troupe.core.errors import TroupeError
from troupe.core.events import Command, EventStore
from troupe.core.files import directory_lock, replace_file
from troupe.core.runs import acting, routes, tool_failed
from troupe.core.runs.aggregate import Run
from troupe.core.runs.backends import PERFORM_PID_FILE, lease_dir, pid_file
from troupe.core.runs.briefs import Earlier
from troupe.core.runs.inputs import machine_recording
from troupe.core.runs.performance import Outcome, Performance, outcome_of
from troupe.core.runs.plan import PerformanceStart, StepPosition, _ToolStepPlan
from troupe.core.runs.projections import RunView, fold_runs
from troupe.core.runs.recording import performance_began
from troupe.core.runs.starting import Start, record_start
from troupe.core.sources.observe import Checked, Observation
from troupe.core.tools import running
from troupe.core.zones import zone_of
from troupe_plugin_sdk import values

if TYPE_CHECKING:
    from troupe.core.runs.perform import _Prepared


async def run_tool_step(
    prepared: _Prepared,
    step: _ToolStepPlan,
    performance_id: str,
    *,
    start: PerformanceStart | None = None,
    given: Mapping[str, values.Value],
    earlier: Sequence[Earlier],
    came_from: dict[str, str] | None = None,
) -> RunView:
    """Run a tool step as a run with no runner, stage or worktree (pause-and-resume D7): its
    start (with the performance's, at step 1), then the tool: an end with its output, or a pause
    on its cue, after which perform stops. Its lease is held while it runs and let go when it
    returns, so a paused run's state comes from its pause; its pid file stays, as an actor's
    run's does, so the home knows the step ran here."""
    session, store, send = prepared.session, prepared.store, prepared.send
    resolved, refusal = references.resolve(
        step.tool,
        step.references,
        given,
        _recorded_outputs(earlier),
        lambda: machine_recording(session),
        {e.step_id: e.actor for e in earlier if e.step_id is not None and e.tool is None},
    )
    step = dataclasses.replace(step, inputs={**step.inputs, **resolved})
    run_id = str(uuid4())
    lease = lease_dir(session.theatre, run_id)
    lease.mkdir(parents=True)
    with directory_lock(lease):
        await asyncio.to_thread(replace_file, lease / PERFORM_PID_FILE, pid_file())
        if start is not None:
            artifacts = prepared.backends.artifact_store(session)
            start.direction_ref = await asyncio.to_thread(
                artifacts.put, start.direction.encode("utf-8")
            )
        person = store.command(via="cli", actor=prepared.person, performance=performance_id)
        await asyncio.to_thread(_start_tool_run, store, person, step, run_id, start, came_from)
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
                step=step.step_id,
                seq=step.position.index,
                visit=step.position.visit,
                steps=step.position.total,
                tool=step.tool,
            )
        )
        if refusal is not None:
            await asyncio.to_thread(
                _tool_not_started, store, person, run_id, performance_id, step, refusal
            )
            recorded = await asyncio.to_thread(store.history, UUID(run_id))
            [refused] = fold_runs(recorded).values()
            return refused
        observed = None
        if running.observes(step.tool):
            checker = session.sources(step.sources, session.env, store.vcs.remote_url)
            observed = await running.observe(step.inputs, checker)
        context = running.ToolContext(
            session.clock(),
            zone_of(session),
            step.theatre_to,
            performance_id,
            step.limits,
            observed=observed,
        )
        done = running.start(step.tool, step.inputs, context)
        await asyncio.to_thread(
            _tool_outcome,
            store,
            session.theatre,
            person,
            run_id,
            performance_id,
            done,
            step.position,
            observed,
        )
        if isinstance(done, running.Failed):
            send(m.NoticeUpdate(notice=m.NoticeData.of(done.notice)))
        if isinstance(done, running.Pause) and done.notice is not None:
            send(m.NoticeUpdate(notice=m.NoticeData.of(done.notice)))
        if isinstance(done, running.Pause):
            seen = observed if isinstance(observed, Observation) else None
            send(
                m.Paused(
                    run_id=run_id,
                    performance_id=performance_id,
                    step=step.step_id,
                    seq=step.position.index,
                    steps=step.position.total,
                    tool=step.tool,
                    cue=m.pause_cue(done.cue.to_data()),
                    last=m.LastCheckData.of(seen) if seen is not None else None,
                )
            )
        recorded = await asyncio.to_thread(store.history, UUID(run_id))
    [view] = fold_runs(recorded).values()
    return view


def _start_tool_run(
    store: EventStore,
    person: Command,
    step: _ToolStepPlan,
    run_id: str,
    start: PerformanceStart | None,
    came_from: dict[str, str] | None = None,
) -> None:
    """Record a tool's run's start, with the performance's when it's the first step, in one
    batch, as the decider gives it (performances design D2; #591)."""
    record_start(store, person, tool_starting(step, run_id, start, came_from))


def tool_starting(
    step: _ToolStepPlan,
    run_id: str,
    start: PerformanceStart | None,
    came_from: dict[str, str] | None = None,
) -> Start:
    """A tool step's run's start as the decider takes it, with its performance's when it's the
    first step."""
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
        "tool": {"name": step.tool, "inputs": tools.inputs_data(step.inputs)},
    }
    return Start(run, tuple(config), began)


def _tool_outcome(
    store: EventStore,
    theatre: Path,
    person: Command,
    run_id: str,
    performance_id: str,
    done: running.Done | running.Pause | running.Failed,
    position: StepPosition,
    observed: Checked | None = None,
) -> None:
    """Record what the tool did: its pause, its failure (questions D5), or its end, as the flow
    decides it (D5, D6). What a wait-for's source answered comes first, by the source's actor
    (wait-for design D5), then a notice its pause carries."""
    loaded = store.load(UUID(run_id))
    if not isinstance(loaded, Run):
        raise TypeError(f"run {run_id}'s stream doesn't hold a run")
    troupe = acting.troupe_command(store, person)
    if isinstance(observed, Observation):
        loaded.observe(observed.to_data())
        seen = acting.source_command(store, person, observed.source)
        seen.in_performance(performance_id).record(loaded.collect_events())
    if isinstance(done, running.Pause):
        if done.notice is not None:
            loaded.notice(done.notice.to_data())
        loaded.pause(done.cue.to_data())
        troupe.in_performance(performance_id).record(loaded.collect_events())
        return
    if isinstance(done, running.Failed):
        tool_failed.record_failed(store, troupe, loaded, performance_id, done.notice)
        return
    # Its done exit's route may meet a visit limit: it takes failed then (step-loops design D2).
    stop = position.stop(routes.DONE)
    exit_ = position.taken(routes.DONE)
    loaded.end_tool(
        {"outcome": "succeeded"},
        running.output_data(done.output),
        stop=stop.to_data() if stop is not None else None,
    )
    events = list(loaded.collect_events())
    command = troupe.in_performance(performance_id)
    # Its exit ends the performance at an end, or goes on to the step it routes to (D2).
    ending = routes.ending(exit_, position.route(exit_))
    # discard's end is troupe's discard once this end is recorded (step-exits D7).
    over = (
        flow_over(store, theatre, performance_id, run_id, ending)
        if position.ends(exit_) and ending != routes.DISCARDED
        else None
    )
    command.record([*events, *(over or [])])


def _recorded_outputs(earlier: Sequence[Earlier]) -> dict[str, Mapping[str, Any]]:
    """Each earlier step's outputs as its run's end recorded them, by the step's id: a tool's, or
    an actor's that declares outputs (agent-step-tools design D11). ``earlier`` is in the order the
    runs ran, so a step visited more than once gives its latest visit's (step-loops design D5)."""
    found: dict[str, Mapping[str, Any]] = {}
    for step in earlier:
        outputs = step.tool.output if step.tool is not None else step.outputs
        if step.step_id is not None and outputs is not None:
            found[step.step_id] = outputs
    return found


def _tool_not_started(
    store: EventStore,
    person: Command,
    run_id: str,
    performance_id: str,
    step: _ToolStepPlan,
    refusal: references.Refusal,
) -> None:
    """End a tool's run that can't start: a reference resolved to a value its tool input refuses
    (spec: step-references, "A resolved value is checked against the input it fills"). The run's
    end is could-not-start, with run.reference-refused, and the flow stops as for any step that
    doesn't succeed; its performance ends failed with it."""
    loaded = store.load(UUID(run_id))
    if not isinstance(loaded, Run):
        raise TypeError(f"run {run_id}'s stream doesn't hold a run")
    label = step_label(step.step_id, step.tool)
    where = f"{label[:1].upper()}{label[1:]}'s with.{refusal.input}"
    if refusal.unset:
        problem = (
            f"{where} is {_shown_reference(refusal)}, which {refusal.problem}, so the step "
            "couldn't start."
        )
        fix = (
            "Have that step's actor set the output with the Output tool, make it required, or "
            "write the value in place."
        )
    else:
        problem = (
            f"{where} is {_shown_reference(refusal)}, which resolved to a value that "
            f"{refusal.problem}: it takes {refusal.valid}."
        )
        fix = "Change the step the reference names so its output fits, or the flow's reference."
    error = TroupeError(
        "run.reference-refused",
        problem=problem,
        fix=fix,
        details={
            "step": step.step_id,
            "input": refusal.input,
            "reference": refusal.reference_data(),
            "problem": refusal.problem,
            "valid": refusal.valid,
        },
    )
    loaded.end_tool({"outcome": "could-not-start", "error": error.to_data()}, None)
    troupe = acting.troupe_command(store, person).in_performance(performance_id)
    performance = store.load(UUID(performance_id))
    if not isinstance(performance, Performance):
        raise TypeError(f"performance {performance_id}'s stream doesn't hold a performance")
    performance.end(outcome_of("could-not-start"))
    troupe.record([*loaded.collect_events(), *performance.collect_events()])


def _shown_reference(refusal: references.Refusal) -> str:
    return refusal.reference.shown()


def flow_over(
    store: EventStore, theatre: Path, performance_id: str, at: str, outcome: str = "completed"
) -> list[Any] | None:
    """The performance's end, recorded with its last step's end. ``outcome``: the end its exit
    routes to (step-exits design D7), ``completed`` for ``land``, which waits instead when the
    path's latest actor step's work so far hasn't landed: the landing check ends it then
    (remove-gates design D2). Any other end is recorded even then, as resume's ``ends_with``
    does: ``stop`` holds that work."""
    if outcome == "completed" and pending_landing(store, theatre, performance_id, at) is not None:
        return None
    loaded = store.load(UUID(performance_id))
    if not isinstance(loaded, Performance) or loaded.outcome is not None:
        return None
    loaded.end(cast("Outcome", outcome))
    return list(loaded.collect_events())


def pending_landing(
    store: EventStore, theatre: Path, performance_id: str, at: str
) -> RunView | None:
    """The run whose work waits for the landing check when ``at``, a tool step's run, ends the
    flow by ``land``: ``flow_turns.landing_holder``, the one reader of it (remove-gates design
    D2)."""
    from troupe.core.runs.flow_turns import landing_holder
    from troupe.core.runs.handling import read_state

    state, _ = read_state(store, theatre, performance_id)
    return landing_holder(state, at)
