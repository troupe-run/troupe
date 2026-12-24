"""The flow decider for a paused performance (spec: pauses; pause-and-resume design D8): what
resume, discard, diff and accept may do while a tool step waits on its cue, and
resume's refusal when nothing is paused. ``flow.decide`` hands a paused performance here; it's a
module of its own only to keep ``flow`` small enough to review in one read."""

import dataclasses
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from troupe.core.events.decider import Allowed, Continue, Effect, Emit, Refusal
from troupe.core.notices import WAIT_FOR_TIMED_OUT, Notice
from troupe.core.runs.exits import DONE, FAILED, TIMEOUT
from troupe.core.runs.flow import (
    FINAL,
    Accept,
    Command,
    Diff,
    Discard,
    FlowState,
    Ref,
    Resume,
    _diff,
    _discard,
    _named,
    built_on_earlier,
    conflict_fix,
    conflict_said,
    holder_before,
    landing,
    settled_whole_refusal,
    split_refusal,
    step_name,
    step_of,
)
from troupe.core.runs.flow_stopped import stopped_fix
from troupe.core.runs.projections import RunView
from troupe.core.sources.observe import CheckFailed, Observation
from troupe.core.tools import read_inputs, running, wait_for
from troupe.core.tools.cues import EventCue, Output, TimeCue, read_cue
from troupe_plugin_sdk import values

# A paused performance (pause-and-resume D8)


def paused_fix(state: FlowState) -> str:
    """What a paused performance allows: resume it, when due or cut short, or discard it; for a
    wait-for, resume checks it again (wait-for design D8); at a person's step, done, and resume
    only past its deadline (person-steps D4)."""
    short = state.short
    if state.latest.person is not None:
        from troupe.core.runs import flow_person  # builds on this module (person-steps D4)

        return flow_person.waiting_fix(state, state.latest)
    if _event(state.latest) is not None:
        return (
            f"troupe resume {short} checks it again and carries it on once it has happened; "
            f"troupe discard {short} ends it and removes its work."
        )
    return (
        f"troupe resume {short} carries it on once it's due (troupe resume {short} --now "
        f"--reason TEXT before then); troupe discard {short} ends it and removes its work."
    )


def _until(view: RunView) -> str:
    return str(((view.pause or {}).get("cue") or {}).get("until", "its cue"))


def _event(view: RunView) -> EventCue | None:
    cue = ((view.pause or {}).get("cue")) or {}
    if cue.get("kind") != "event":
        return None
    found = read_cue(cue)
    return found if isinstance(found, EventCue) else None


def _waits(view: RunView) -> str:
    """What ``view``'s pause waits for, as a refusal says it."""
    event = _event(view)
    if event is None:
        return f"until {_until(view)}"
    repo = event.repo
    return (
        f"waiting for {wait_for.subject_text(event.number, repo)} "
        f"{wait_for.PHRASES[event.transition]}"
    )


def _utc(instant: str) -> str:
    """When a source saw it, as resume's refusal says it: ``10:42 UTC`` (wait-for design D8).
    The decider reads no zone, so it says UTC, as the brief does."""
    at = datetime.fromisoformat(instant).astimezone(UTC)
    return f"{at:%H:%M} UTC"


def _until_details(view: RunView) -> dict[str, str]:
    if view.person is not None:
        # A person's step's deadline, when it has one (person-steps D4).
        until = ((view.pause or {}).get("cue") or {}).get("until")
        return {"until": str(until)} if until is not None else {}
    return {} if _event(view) is not None else {"until": _until(view)}


def _paused_said(state: FlowState) -> str:
    paused = state.latest
    if paused.person is not None:
        from troupe.core.runs import flow_person  # builds on this module (person-steps D4)

        return flow_person.waiting_said(state, paused)
    return (
        f"Performance {state.performance} is paused at step {step_name(paused)}, "
        f"{paused.name}, {_waits(paused)}"
    )


def paused(state: FlowState, command: Command) -> Allowed | Refusal:
    """A paused performance: resume carries it on, discard ends it, diff shows its work so far;
    accept is refused, naming resume and discard (D8)."""
    paused = state.latest
    match command:
        case Resume() as resume:
            if paused.person is not None:
                from troupe.core.runs import flow_person  # builds on this module (person-steps D4)

                return flow_person.resume(state, paused, resume)
            if _event(paused) is not None:
                return _resume_event(state, paused, resume)
            return _resume(state, paused, resume.at, now=resume.now)
        case Accept(ref) if ref.kind == "run" and state.multi:
            return settled_whole_refusal(state, _named(state, ref), "accept")
        case Discard(ref) if ref.kind == "run" and state.multi:
            return settled_whole_refusal(state, _named(state, ref), "discard")
        case Accept(_):
            return Refusal(
                "performance.waiting",
                f"{_paused_said(state)}: its work is kept when the flow ends, not before.",
                paused_fix(state),
                {"performance": state.performance, "run": paused.run_id, **_until_details(paused)},
            )
        case Discard(_):
            # The performance, or the run of a one-step flow of a tool, whose run is the
            # performance's.
            return discard_paused(state, paused)
        case Diff(ref):
            return diff_while_waiting(state, ref, _paused_said(state), paused_fix(state))
    raise TypeError(f"no such command: {command!r}")


def diff_while_waiting(state: FlowState, ref: Ref, said: str, fix: str) -> Allowed | Refusal:
    """Diff while a tool step waits, on a time or an answer: a run's, or the work so far (D8;
    questions D9). ``said``: what the performance is waiting at; ``fix``: what it allows. An
    actor's run paused mid-step has no end, so it has no changes to show yet (runner-resume
    D10; review of 4d7cbb0d)."""
    before = _before_person(state, ref)
    if before is not None:
        return before
    shown = state.run(ref.run) if ref.kind == "run" and ref.run is not None else state.holder
    if shown is not None and shown.tool is None and shown.paused and shown.ended is None:
        how = (
            "is the person's step, and its changes are captured only when troupe done ends it"
            if shown.person is not None
            else "paused mid-step, and its changes are captured only when it ends"
        )
        return Refusal(
            "run.not-ended",
            f"{said}: run {shown.run_id} {how}.",
            fix,
            {"run": shown.run_id, "state": "paused"},
        )
    if ref.kind == "run" or state.holder is not None:
        return _diff(state, ref)
    # Waiting before any step changed files: a tool's run has no base or changes to show (#676
    # review).
    return Refusal(
        "run.not-a-worktree",
        f"{said}, before any step changed files: there's no work so far to show.",
        fix,
        {"run": state.latest.run_id},
    )


def _before_person(state: FlowState, ref: Ref) -> Allowed | None:
    """The work so far at a person's step that waits: the work before it, which it was, or will
    be, built on. Its own work is captured only once it's done (person-steps design D16). None for
    any other wait, or when nothing before it holds work."""
    latest = state.latest
    if ref.kind == "run" or latest.person is None or latest.ended is not None:
        return None
    before = holder_before(state, latest.run_id)
    changes = before.changes() if before is not None else None
    if before is None or changes is None or before.ended is None:
        return None
    if changes["state"] in ("uncaptured", "discarded"):
        return None
    return Allowed(
        result={"run": before.run_id, "diff": landing(changes, built=built_on_earlier(before))}
    )


def ends_with(state: FlowState, paused: RunView, exit_: str = "done") -> list[Emit]:
    """The performance's end, when the tool step waiting, carried on, leaves by an ``exit_`` that
    ends it (D8; questions D6; step-exits design D7): ``land`` ends it completed unless work waits
    for the landing check, which ends it then (remove-gates design D2); any other end, with the
    outcome it routes to."""
    from troupe.core.config.names import LAND
    from troupe.core.runs.flow_turns import landing_holder  # builds on flow, as this module does
    from troupe.core.runs.routes import DISCARDED, ending

    if state.routes is not None:
        step = step_name(paused)
        if state.routes.goes_on(step, exit_) is not None:
            return []
        to = state.routes.route(step, exit_)
    else:  # an older troupe's record: its last step lands
        to = LAND if step_of(paused) >= state.steps else None
        if to is None:
            return []
    if to == LAND and landing_holder(state, paused.run_id) is not None:
        return []
    said = ending(exit_, to)
    if said == DISCARDED:  # troupe's discard, once this is recorded (step-exits D7)
        return []
    return [Emit(UUID(state.performance), "end", {"outcome": said})]


def exit_taken(state: FlowState, paused: RunView, exit_: str) -> tuple[str, dict[str, Any] | None]:
    """The exit ``paused``'s step takes, having chosen ``exit_``, and the visit limit its route
    met: ``failed`` and the stop when that's a step that has had its limit's visits (step-loops
    design D2), else ``exit_`` and None."""
    if state.routes is None:
        return exit_, None
    stop = state.routes.stop(step_name(paused), exit_)
    return (FAILED, stop.to_data()) if stop is not None else (exit_, None)


def stopped(ending: dict[str, Any], stop: dict[str, Any] | None) -> dict[str, Any]:
    """A run's end's arguments, with the visit limit its exit met, if any (step-loops D2)."""
    return ending if stop is None else {**ending, "stop": stop}


@dataclass(frozen=True)
class DeadlineRoute:
    """What a step's deadline does, by its ``timeout`` exit (step-exits design D9): what its
    notice says of it after the deadline, the notice's fix, the performance's end when the exit
    ends it, and the step it goes on to, if any."""

    said: str
    fix: str
    ends: list[Emit]
    goes_on: str | None
    stop: dict[str, Any] | None = None
    """The visit limit its ``timeout`` exit's route met: the run exits ``failed`` then, and this
    says where that goes (step-loops design D2)."""


def role_of(state: FlowState, view: RunView) -> dict[str, str]:
    """The ``role`` an end at ``view``'s step passes when its performer names a role, so the exit
    records it with ``holder: true`` (agent-roles design D8); empty for an actor's step."""
    role = state.routes.role(step_name(view)) if state.routes is not None else None
    return {"role": role} if role is not None else {}


def deadline_route(state: FlowState, paused: RunView) -> DeadlineRoute:
    """The route the ``timeout`` exit of ``paused``'s step takes: on to a step, discard, stop,
    or, unrouted, the performance's end ``timed-out``. An older troupe's record, which has no
    routes, fails the step and the performance with it, as it did (question-timeouts D6). At a
    visit limit, its ``failed`` route instead (step-loops design D2)."""
    short = state.short
    held = (
        f"Keep the work so far with troupe accept {short}, or throw it away with troupe "
        f"discard {short}."
    )
    if state.routes is None:
        ended = [Emit(UUID(state.performance), "end", {"outcome": "failed"})]
        said = "its time limit fails the step, and the performance with it"
        return DeadlineRoute(said, held, ended, None)
    exit_, stop = exit_taken(state, paused, TIMEOUT)
    route = _deadline_route(state, paused, exit_, held)
    return dataclasses.replace(route, stop=stop)


def _deadline_route(state: FlowState, paused: RunView, exit_: str, held: str) -> DeadlineRoute:
    """Where the step's ``exit_``, its ``timeout`` or, at a visit limit, ``failed``, goes."""
    from troupe.core.config.names import DISCARD, STOP

    if state.routes is None:
        raise TypeError("only a performance with recorded routes routes a deadline")
    short = state.short
    step = step_name(paused)
    ends = ends_with(state, paused, exit_)
    said_exit = (
        "the step exits timeout"
        if exit_ == TIMEOUT
        else f"the step's timeout exit goes to {_limit_said(state, paused)}, so it exits failed "
        "instead"
    )
    goes = state.routes.goes_on(step, exit_)
    if goes is not None:
        return DeadlineRoute(
            f"{said_exit}, which goes on to step {goes}",
            f"troupe status {short} shows how step {goes} goes.",
            ends,
            goes,
        )
    to = state.routes.route(step, exit_)
    if to == DISCARD:
        return DeadlineRoute(
            f"{said_exit}, which discards the performance's work",
            f"troupe logs {short} shows what the performance did.",
            ends,
            None,
        )
    if to == STOP:
        return DeadlineRoute(
            f"{said_exit}, which stops the performance with its work held",
            held,
            ends,
            None,
        )
    ended = "timed-out" if exit_ == TIMEOUT else "failed"
    return DeadlineRoute(f"{said_exit}, and the performance ends {ended}", held, ends, None)


def _limit_said(state: FlowState, paused: RunView) -> str:
    """The visit limit a step's ``timeout`` route met, as a deadline's notice says it."""

    routes = state.routes
    stop = routes.stop(step_name(paused), TIMEOUT) if routes is not None else None
    if stop is None:
        raise TypeError("only a route that met a visit limit says one")
    times = "time" if stop.limit.limit == 1 else "times"
    return (
        f"step {stop.step}, which has already run {stop.limit.limit} {times} in this "
        "performance, its visit limit"
    )


def _resume(state: FlowState, paused: RunView, at: datetime, *, now: bool) -> Allowed | Refusal:
    pause = paused.pause or {}
    cue = read_cue(pause.get("cue") or {})
    if not isinstance(cue, TimeCue):  # fold puts a run waiting for an answer in asking
        raise TypeError(f"run {paused.run_id} waits for an answer, not a time")
    due = cue.due(at)
    if not due and not now:
        short = state.short
        return Refusal(
            "performance.not-due",
            f"{_paused_said(state)}, which hasn't come yet.",
            f"Wait until then, or cut it short: troupe resume {short} --now --reason TEXT.",
            {"performance": state.performance, "run": paused.run_id, "until": _until(paused)},
        )
    run = UUID(paused.run_id)
    if paused.tool is None:
        # An agent's call mid-step: only the resume is recorded here; the run's next part, given
        # the tool's output, is run by re-entering its step (runner-resume design D10).
        call = (paused.mid_step or {})["call"]
        output = running.resume(
            str(call["tool"]), read_inputs(call.get("input") or {}), cue, at, early=not due
        )
        return Allowed(
            emits=(Emit(run, "resume", {"early": not due}),),
            then=Continue(
                "re-enter", {"run": paused.run_id, "output": running.output_data(output)}
            ),
            result={"run": paused.run_id, "early": not due},
        )
    tool = paused.tool
    output = running.resume(
        str(tool["name"]), read_inputs(tool.get("inputs") or {}), cue, at, early=not due
    )
    exit_, stop = exit_taken(state, paused, DONE)
    emits = [
        Emit(run, "resume", {"early": not due}),
        Emit(
            run,
            "end_tool",
            stopped(
                {"outcome": {"outcome": "succeeded"}, "output": running.output_data(output)}, stop
            ),
            exited_as="troupe" if stop else None,
        ),
    ]
    emits += ends_with(state, paused, exit_)
    return Allowed(
        emits=tuple(emits),
        then=Continue("carry-on", {"run": paused.run_id}),
        result={"run": paused.run_id, "early": not due},
    )


def _resume_event(state: FlowState, paused: RunView, resume: Resume) -> Allowed | Refusal:
    """Resume on a wait-for (spec: wait-for, "Resume checks it once, and is refused while it's
    still waiting"; wait-for design D8, D9): ``--now`` is refused, since only troupe seeing the
    transition ends it; a check that failed refuses with its error; a transition seen carries it
    on, even past its deadline; one not seen fails the step past its deadline, and is otherwise
    refused, the check already recorded."""
    event = _event(paused)
    if event is None:  # paused() checked it
        raise TypeError(f"run {paused.run_id} doesn't wait for an event")
    short = state.short
    run = {"performance": state.performance, "run": paused.run_id}
    if resume.now:
        return Refusal(
            "performance.cannot-cut-short",
            f"{_paused_said(state)}: only troupe seeing it happen carries it on, so --now can't "
            "cut it short.",
            f"Run troupe resume {short} without --now: it checks again. troupe discard {short} "
            "ends it.",
            run,
        )
    observed = resume.observed
    if isinstance(observed, CheckFailed):
        error = observed.error
        return Refusal(
            error.code,
            f"{_paused_said(state)}, and troupe couldn't check it: {error.problem}",
            f"{error.fix} Then troupe resume {short} checks it again.",
            dict(error.details or {}),
        )
    if not isinstance(observed, Observation):
        raise TypeError("resume decides a wait-for once its source has been asked")
    if observed.reached:
        return _carried_on(state, paused, wait_for.output(observed))
    limit = event.limit
    if limit is not None and limit.overdue(resume.at):
        return _timed_out(state, paused, event, observed, resume)
    seen = observed.state
    return Refusal(
        "performance.still-waiting",
        f"Performance {state.performance} is paused at step {step_name(paused)}, {paused.name}: "
        f"still waiting for {wait_for.subject_text(event.number, None)} "
        f"{wait_for.PHRASES[event.transition]} ({seen['status']}, checked "
        f"{_utc(str(seen['observedAt']))}).",
        f"troupe status shows the last check; troupe resume {short} checks it again later; "
        f"troupe discard {short} ends it.",
        run
        | {
            "source": observed.source,
            "pr": event.number,
            "repo": observed.repo,
            "transition": event.transition,
            "status": seen["status"],
            "observedAt": seen["observedAt"],
        },
    )


def _carried_on(state: FlowState, paused: RunView, output: Output) -> Allowed:
    """A wait-for whose transition troupe saw: resumed, never early; a flow's step ends with the
    output and the flow carries on, and an agent's run is re-entered with it as the call's
    result (wait-for design D8)."""
    run = UUID(paused.run_id)
    data = running.output_data(output)
    resumed = Emit(run, "resume", {"early": False})
    if paused.tool is None:
        return Allowed(
            emits=(resumed,),
            then=Continue("re-enter", {"run": paused.run_id, "output": data}),
            result={"run": paused.run_id, "early": False},
        )
    exit_, stop = exit_taken(state, paused, DONE)
    emits = [
        resumed,
        Emit(
            run,
            "end_tool",
            stopped({"outcome": {"outcome": "succeeded"}, "output": data}, stop),
            exited_as="troupe" if stop else None,
        ),
        *ends_with(state, paused, exit_),
    ]
    return Allowed(
        emits=tuple(emits),
        then=Continue("carry-on", {"run": paused.run_id}),
        result={"run": paused.run_id, "early": False},
    )


def _timed_out(
    state: FlowState, paused: RunView, event: EventCue, observed: Observation, resume: Resume
) -> Allowed:
    """Past its deadline and not seen: troupe's ``wait-for.timed-out`` notice, the run's failed
    end (an agent's with its worktree's changes as resume captured them) and the performance's
    (wait-for design D9; as a question's limit fails its step, question-timeouts D6)."""
    limit = event.limit
    if limit is None:
        raise TypeError("only a wait-for with a limit times out")
    until = values.DateTimeValue(limit.until).to_data()["value"]
    subject = wait_for.subject_text(event.number, observed.repo)
    route = deadline_route(state, paused)
    notice = Notice(
        WAIT_FOR_TIMED_OUT,
        problem=f"{subject} didn't {_verb(event.transition)} by {until}, the deadline of step "
        f"{step_name(paused)}'s wait-for ({observed.source} saw it {observed.state['status']}): "
        f"{route.said}.",
        fix=route.fix,
        details={"until": until},
    )
    run = UUID(paused.run_id)
    # The deadline's timeout exit is troupe's, whoever carried the performance on (D4).
    ended = (
        Emit(
            run,
            "end_tool",
            stopped({"outcome": {"outcome": "failed"}, "output": None}, route.stop),
            exited_as="troupe",
        )
        if paused.tool is not None
        else Emit(
            run,
            "end",
            stopped(
                {
                    "outcome": {"outcome": "failed"},
                    "recording": None,
                    "changes": dict(resume.changes) if resume.changes is not None else None,
                    **role_of(state, paused),
                },
                route.stop,
            ),
            exited_as="troupe",
        )
    )
    return Allowed(
        emits=(
            Emit(run, "notice", {"notice": notice.to_data()}, lineage="troupe"),
            ended,
            *route.ends,
        ),
        effects=scratch_removed(paused),
        result={
            "run": paused.run_id,
            "failed": True,
            "exit": "timeout",
            "troupeReason": f"{subject} not seen by {until}; the step exited timeout",
            "notice": notice.to_data(),
        },
    )


_VERBS = {
    "opened": "open",
    "ready": "become ready for review",
    "blocked": "become blocked",
    "merged": "merge",
    "closed": "close",
}


def _verb(transition: str) -> str:
    return _VERBS[transition]


def discard_paused(state: FlowState, paused: RunView) -> Allowed:
    """Discard while paused (owner, 2026-12-05): the work so far, discarded as ``_discard``
    discards it, the paused run ended cancelled with no resume, the performance rejected. An
    actor's run waiting mid-step ends with the runner end ``cancelled`` (runner-resume D12)."""
    cancel = (
        Emit(UUID(paused.run_id), "end_person", {"outcome": {"outcome": "cancelled"}})
        if paused.person is not None
        else Emit(
            UUID(paused.run_id), "end", {"outcome": {"outcome": "cancelled"}, "recording": None}
        )
        if paused.tool is None
        else Emit(
            UUID(paused.run_id), "end_tool", {"outcome": {"outcome": "cancelled"}, "output": None}
        )
    )
    ended = Emit(UUID(state.performance), "end", {"outcome": "rejected"})
    holder = state.holder
    changes = holder.changes() if holder is not None else None
    if holder is None or changes is None or changes.get("state") in FINAL:
        return Allowed(
            emits=(cancel, ended),
            effects=(Effect("sweep", {"skip": ()}, "after"), *scratch_removed(paused)),
            result={"run": paused.run_id, "runs": (paused.run_id,)},
        )
    work = _discard(state, holder, changes, ends=None)
    if holder.run_id == paused.run_id:
        # An actor's run waiting mid-step holds its own work: it ends, then its work is
        # discarded with its worktree and the scratch directory it kept (runner-resume D12).
        return Allowed(
            emits=(cancel, *work.emits, ended),
            effects=(*work.effects, *scratch_removed(paused)),
            result={"run": holder.run_id, "runs": (holder.run_id, *state.later)},
        )
    return Allowed(
        emits=(*work.emits, cancel, ended),
        effects=work.effects,
        result={"run": holder.run_id, "runs": (holder.run_id, *state.later, paused.run_id)},
    )


def scratch_removed(paused: RunView) -> tuple[Effect, ...]:
    """Removing the scratch directory an actor's run kept while it waited mid-step (D12)."""
    scratch = (paused.mid_step or {}).get("scratch")
    return (Effect("remove-scratch", {"scratch": scratch}, "after"),) if scratch else ()


def not_paused_refusal(state: FlowState) -> Refusal:
    """resume naming a performance that isn't paused, with a fix for the state it's in."""
    said, fix = state_said(state)
    return Refusal(
        "performance.not-paused",
        f"Performance {state.performance} isn't paused: {said}.",
        fix,
        {"performance": state.performance},
    )


def state_said(state: FlowState) -> tuple[str, str]:
    """What a performance no tool step holds is doing, and a fix naming only what its state
    allows: resume's refusal, and answer's (questions D9), say it."""
    short = state.short
    if state.phase == "split":
        fix = split_refusal(state).fix
        said = "it's split across branches"
    elif state.phase == "waiting":
        fix = f"Its landing conflicts: {conflict_fix(state)}"
        said = conflict_said(state)
    elif state.phase == "settled":
        fix = "Nothing more can be done with it: its work was settled."
        said = "it has ended"
    elif state.phase == "in-step" and state.holder is None:
        fix = f"Its step is still going: follow it with troupe logs {short} --follow."
        said = "its step is still going"
    else:
        fix = stopped_fix(state)
        said = "it stopped"
    return said, fix
