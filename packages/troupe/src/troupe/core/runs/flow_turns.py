"""troupe's own turns in a flow: the engine's moves at a step's end, at the flow's landing, and
between steps, decided like any command (spec: flows, landing-check; actor-sequences design D12;
pause-and-resume D5; remove-gates design D2, D3). Split from ``flow``, whose state and helpers it
uses, to keep each small enough to review in one read."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from troupe.core.events.decider import Allowed, Effect, EffectResult, Emit
from troupe.core.events.lineage import ExitApproval
from troupe.core.roles import DIRECTOR, TROUPE
from troupe.core.runs.flow import (
    WENT_ON,
    FlowState,
    built_on_earlier,
    holder_before,
    holder_through,
    landing,
)
from troupe.core.runs.projections import RunView
from troupe.core.runs.routes import DISCARDED, TROUPES, Reach

# troupe's own turns: the flow engine's moves, decided like any command


@dataclass(frozen=True)
class StepEnded:
    """A step's run ended: what perform's recorder asks the engine to record with its end.
    ``changes`` is the end's own changes as recorded (a middle step's work so far trimmed)."""

    performance: str
    run: str
    actor: str
    outcome: Mapping[str, Any]
    recording: Mapping[str, Any] | None
    changes: Mapping[str, Any] | None
    first: bool
    last: bool
    """The landing step: the flow's last actor step, whose work the landing check lands."""
    built: bool | None = None
    """Its worktree was built on earlier steps' work; None means the same as not ``first``. A
    flow's first actor step isn't, even after a tool step (pause-and-resume D5)."""
    ends_flow: bool | None = None
    """Its exit ends the performance: nothing runs after it; None means the same as ``last``. A
    landing step with tool steps after it is ``last`` but doesn't end the flow (pause-and-resume
    D13)."""
    exit: str | None = None
    """The exit its run took (``exits.exit_of``), which its end's batch records (step-exits D4);
    None when its routes aren't known: a run that didn't succeed then goes on to no step."""
    choosable: tuple[str, ...] = ("done",)
    """The exits its step's run could choose, for the run's end to judge the exit by."""
    role: str | None = None
    """The role its step's performer names, which its exit records (agent-roles design D8); None
    for an actor's step."""
    reach: Reach | None = None
    """Where its exit takes its work (step-exits D8); None means ``lands`` when ``last``, else
    ``goes-on``, as a step without named exits."""
    ending: str | None = None
    """The performance's outcome when its exit ends it at an end (``routes.ending``); None for the
    outcome of how the run ended (``performance.outcome_of``)."""
    stop: Mapping[str, Any] | None = None
    """The visit limit its chosen exit's route met (``VisitStop.to_data``): its end records exit
    ``failed``, reason ``visit-limit``, and ``exit`` is ``failed`` (step-loops design D2)."""


def lands(outcome: str | None, changes: Mapping[str, Any] | None, *, built: bool) -> bool:
    """Whether a landing step's end leaves work for the landing check: it succeeded, its changes
    were captured, and there's work so far to land (remove-gates design D2)."""
    if outcome != "succeeded" or changes is None or "error" in changes:
        return False
    return landing(dict(changes), built=built) is not None


def decide_step_end(step: StepEnded) -> Allowed:
    """What a step's end records, in one batch, as the engine decides it (spec: flows,
    landing-check; remove-gates design D2, D7): the end, with its exit (the aggregate records it
    with the end), and the performance's end when nothing more will happen in it: an exit to an
    end with no work to land, or a step that didn't succeed, or succeeded uncaptured. An exit to
    ``land`` with work to land records the end alone: troupe's landing check follows
    (``decide_landing``). No step waits between steps: the next starts on the work so far."""

    changes = dict(step.changes) if step.changes is not None else None
    result = step.outcome.get("outcome")
    built = not step.first if step.built is None else step.built
    ended = _ended(step, changes)
    reached = step.reach if step.reach is not None else "lands" if step.last else "goes-on"
    if reached in ("lands", "keeps") and lands(result, changes, built=built):
        return Allowed(emits=(ended,))
    return _unlanded(step, ended, changes)


def _ended(step: StepEnded, changes: dict[str, Any] | None) -> Emit:
    """The step's run's end, recorded as its agent's: it chose its exit, or troupe gave failed or
    timeout (step-exits D4)."""
    return Emit(
        UUID(step.run),
        "end",
        {
            "outcome": dict(step.outcome),
            "recording": dict(step.recording) if step.recording is not None else None,
            "changes": changes,
            **({"choosable": list(step.choosable)} if step.choosable != ("done",) else {}),
            **({"role": step.role} if step.role is not None else {}),
            **({"stop": dict(step.stop)} if step.stop is not None else {}),
        },
        lineage="agent",
        exited_as="troupe" if step.exit in TROUPES else None,
    )


def _unlanded(step: StepEnded, ended: Emit, changes: dict[str, Any] | None) -> Allowed:
    """A step's end that leaves nothing to land: the end alone when the flow goes on, else with the
    performance's end, or, for an exit to discard, alone, the discard decider row ending it."""
    from troupe.core.runs.performance import outcome_of

    result = step.outcome.get("outcome")
    # With no exit given, its routes aren't known: a failed run goes nowhere, as before exits.
    routed = step.exit is not None
    # A failed or timeout exit routed on to a step goes on as a success does (step-exits D2).
    captured = changes is None or "error" not in changes
    goes_on = (routed and step.exit in TROUPES) or (result == "succeeded" and captured)
    ends_flow = step.last if step.ends_flow is None else step.ends_flow
    if not (ends_flow or not goes_on):
        return Allowed(emits=(ended,))
    said = step.ending if step.ending is not None and goes_on else outcome_of(result, changes)
    if said == DISCARDED:
        # Discarding removes worktrees, so it's the discard decider row's, run as troupe's once
        # this end is recorded; it ends the performance rejected (step-exits D7).
        return Allowed(emits=(ended,))
    over = Emit(UUID(step.performance), "end", {"outcome": said}, lineage="command")
    return Allowed(emits=(ended, over))


def landing_waits(view: RunView | None) -> bool:
    """Whether ``view`` holds work the landing check hasn't settled: its changes pending, or gone
    on to the steps after it, with work so far to land (remove-gates design D2)."""
    if view is None or view.ended is None:
        return False
    changes = view.changes() or {}
    if changes.get("state") not in ("pending", "went-on"):
        return False
    return landing(changes, built=built_on_earlier(view)) is not None


def landing_holder(state: FlowState, at: str) -> RunView | None:
    """The run whose work the landing check lands when ``at``, a tool step's run, ends the flow
    by an exit routed to ``land``: the run holding the work before it (``flow.holder_before``,
    walking back past every run that took on nothing), when that work waits to be settled; None
    when there's nothing to land (remove-gates design D2). The one reader, for the end as it's
    decided and for the landing that follows it, so the two can't pick different runs (#899's
    report against remove-gates)."""
    view = state.run(at)
    if view.person is not None and view.ended is not None:
        # A person's step, done: its run holds the work it was done with (person-steps D10).
        holder = holder_through(state, at)
    else:
        holder = holder_before(state, at)
    return holder if landing_waits(holder) else None


def decide_landing(
    view: RunView,
    *,
    performance_ended: bool,
    split: bool = False,
    exits: tuple[ExitApproval, ...] = (),
) -> Allowed | None:
    """troupe's landing check at the flow's end (spec: landing-check; remove-gates design D2):
    the work so far, held by ``view``, the path's latest worktree run, is applied whole, the
    apply being the effect before troupe's acceptance, with troupe's own ``clean`` entry in its
    approvals (D6), and the performance ends ``completed``. With no work to land, the performance
    ends ``completed`` with nothing settled. A conflict is found by the apply, which changes no
    file, and recorded by ``decide_conflict``.

    Nothing when the work was settled meanwhile (or already conflicts), the performance ended
    (#553 deep review F2), or it reads split, as when a merge lands while it's performed: landing
    this line's work would pick a winner (#553 review r5).

    ``exits``: the path's exits, which the landing lists before troupe's own entry
    (``path_approvals.landing_approvals``; step-exits design D12)."""
    if performance_ended or split or view.performance is None:
        return None
    changes = view.changes() or {}
    if changes.get("state") not in ("pending", "went-on", "none"):
        return None
    performance = UUID(view.performance)
    work = landing(changes, built=built_on_earlier(view))
    over = Emit(performance, "end", {"outcome": "completed"}, lineage="troupe")
    if work is None:
        return Allowed(emits=(over,), result={"run": view.run_id})
    return Allowed(
        emits=(
            Emit(
                UUID(view.run_id),
                "accept_changes",
                {"diff": work, "files": EffectResult("apply")},
                lineage="troupe",
                approved_as=TROUPE,
                exits=exits,
                approval_landing={"outcome": "clean"},
            ),
            over,
        ),
        effects=(
            Effect("apply", {"run": view.run_id, "diff": work}, "before", name="apply"),
            Effect("remove", {"run": view.run_id}, "after"),
            Effect("sweep", {"skip": (view.run_id,)}, "after"),
        ),
        result={"run": view.run_id},
    )


def decide_conflict(view: RunView, files: list[str]) -> Allowed:
    """The landing's apply conflicted in ``files``: troupe records the conflict, the open cue for
    director, and the performance waits; no file changed (remove-gates design D3)."""
    return Allowed(
        emits=(
            Emit(
                UUID(view.run_id),
                "conflict_landing",
                {"files": list(files), "role": DIRECTOR},
                lineage="troupe",
            ),
        ),
        result={"run": view.run_id},
    )


@dataclass(frozen=True)
class Advance:
    """perform, or resume carrying a flow on, asking for the flow's next move after a step:
    how that step ended, whether it was the last, whether Ctrl-C was pressed, and whether the
    performance has ended."""

    performance: str
    outcome: str | None
    state: str | None
    last: bool
    cancelled: bool
    ended: bool
    tool: bool = False
    """The step was a tool's, which changes nothing and passes the work on (D5)."""
    exit: str = "done"
    """The exit the step's run took: a ``failed`` or ``timeout`` routed on to a step goes on as a
    success does, its work going on (step-exits D8)."""


def decide_advance(move: Advance) -> Allowed:
    """The flow's next move (``result["move"]``): ``start`` the next step on the work so far;
    ``stop`` at an end, or a step that didn't go on; or, on Ctrl-C between two steps, ``stop``
    having ended the performance ``cancelled``: the next step never starts, and the work so far
    waits to be settled whole (#553 deep review, Ctrl-C between steps)."""
    goes_on = move.exit in TROUPES or (
        move.outcome == "succeeded" and (move.state in ("pending", *WENT_ON) or move.tool)
    )
    if move.last or not goes_on:
        return Allowed(result={"move": "stop"})
    if move.cancelled:
        end = Emit(UUID(move.performance), "end", {"outcome": "cancelled"})
        return Allowed(emits=() if move.ended else (end,), result={"move": "stop"})
    return Allowed(result={"move": "start"})
