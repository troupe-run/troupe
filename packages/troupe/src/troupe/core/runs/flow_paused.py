"""The flow decider for a paused performance (spec: pauses; pause-and-resume design D8): what
resume, discard, diff, approve, reject and accept may do while a tool step waits on its cue, and
resume's refusal when nothing is paused. ``flow.decide`` hands a paused performance here; it's a
module of its own only to keep ``flow`` small enough to review in one read."""

from datetime import datetime
from uuid import UUID

from troupe.core.events.decider import Allowed, Continue, Effect, Emit, Refusal
from troupe.core.runs.flow import (
    FINAL,
    Accept,
    Approve,
    Command,
    Diff,
    Discard,
    FlowState,
    Ref,
    Reject,
    Resume,
    _diff,
    _discard,
    _named,
    _state_of,
    settled_whole_refusal,
    split_refusal,
    step_of,
    stopped_fix,
)
from troupe.core.runs.projections import RunView
from troupe.core.tools import read_inputs, running
from troupe.core.tools.cues import TimeCue, read_cue

# A paused performance (pause-and-resume D8)


def paused_fix(state: FlowState) -> str:
    """What a paused performance allows: resume it, when due or cut short, or discard it."""
    short = state.short
    return (
        f"troupe resume {short} carries it on once it's due (troupe resume {short} --now "
        f"--reason TEXT before then); troupe discard {short} ends it and removes its work."
    )


def _until(view: RunView) -> str:
    return str(((view.pause or {}).get("cue") or {}).get("until", "its cue"))


def _paused_said(state: FlowState) -> str:
    paused = state.latest
    return (
        f"Performance {state.performance} is paused at step {step_of(paused)}, "
        f"{paused.name}, until {_until(paused)}"
    )


def paused(state: FlowState, command: Command) -> Allowed | Refusal:
    """A paused performance: resume carries it on, discard ends it, diff shows its work so far;
    approve, reject and accept are refused, naming resume and discard (D8)."""
    paused = state.latest
    match command:
        case Resume(_, at, now, _):
            return _resume(state, paused, at, now=now)
        case Approve(ref) | Reject(ref):
            view = _named(state, ref)
            return Refusal(
                "gate.no-cue",
                f"{_paused_said(state)}: there's no gate to answer.",
                paused_fix(state),
                {"run": view.run_id, "state": _state_of(view) or "waiting"},
            )
        case Accept(ref) if ref.kind == "run" and state.multi:
            return settled_whole_refusal(state, _named(state, ref), "accept")
        case Discard(ref) if ref.kind == "run" and state.multi:
            return settled_whole_refusal(state, _named(state, ref), "discard")
        case Accept(_):
            return Refusal(
                "performance.waiting",
                f"{_paused_said(state)}: its work is kept when the flow ends, not before.",
                paused_fix(state),
                {"performance": state.performance, "run": paused.run_id, "until": _until(paused)},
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
    shown = state.run(ref.run) if ref.kind == "run" and ref.run is not None else state.holder
    if shown is not None and shown.tool is None and shown.paused and shown.ended is None:
        return Refusal(
            "run.not-ended",
            f"{said}: run {shown.run_id} paused mid-step, and its changes are captured only when "
            "it ends.",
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


def ends_with(state: FlowState, paused: RunView) -> list[Emit]:
    """The performance's end, when the tool step waiting was its last and nothing waits to land
    (D8; questions D6): carried on, it ends completed."""
    last = step_of(paused) >= state.steps
    holder = state.holder
    lands = holder is not None and holder.at_end and _state_of(holder) == "approved"
    if last and not lands:
        return [Emit(UUID(state.performance), "end", {"outcome": "completed"})]
    return []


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
    emits = [
        Emit(run, "resume", {"early": not due}),
        Emit(
            run,
            "end_tool",
            {"outcome": {"outcome": "succeeded"}, "output": running.output_data(output)},
        ),
    ]
    emits += ends_with(state, paused)
    return Allowed(
        emits=tuple(emits),
        then=Continue("carry-on", {"run": paused.run_id}),
        result={"run": paused.run_id, "early": not due},
    )


def discard_paused(state: FlowState, paused: RunView) -> Allowed:
    """Discard while paused (owner, 2026-12-05): the work so far, discarded as ``_discard``
    discards it, the paused run ended cancelled with no resume, the performance rejected. An
    actor's run waiting mid-step ends with the runner end ``cancelled`` (runner-resume D12)."""
    cancel = (
        Emit(UUID(paused.run_id), "end", {"outcome": {"outcome": "cancelled"}, "recording": None})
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
            effects=(Effect("sweep", {"skip": ()}, "after"), *_scratch_removed(paused)),
            result={"run": paused.run_id, "runs": (paused.run_id,)},
        )
    work = _discard(state, holder, changes, ends=None)
    if holder.run_id == paused.run_id:
        # An actor's run waiting mid-step holds its own work: it ends, then its work is
        # discarded with its worktree and the scratch directory it kept (runner-resume D12).
        return Allowed(
            emits=(cancel, *work.emits, ended),
            effects=(*work.effects, *_scratch_removed(paused)),
            result={"run": holder.run_id, "runs": (holder.run_id, *state.later)},
        )
    return Allowed(
        emits=(*work.emits, cancel, ended),
        effects=work.effects,
        result={"run": holder.run_id, "runs": (holder.run_id, *state.later, paused.run_id)},
    )


def _scratch_removed(paused: RunView) -> tuple[Effect, ...]:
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
    elif state.phase in ("waiting", "landing"):
        fix = f"Answer its gate: troupe approve {short} or troupe reject {short}."
        said = "it waits at a gate"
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
