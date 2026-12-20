"""troupe's own turns in a flow: the engine's moves at a step's end, at troupe's turn at a gate,
and between steps, decided like any command (spec: flows; actor-sequences design D12;
pause-and-resume D5, D13). Split from ``flow``, whose state and helpers it uses, to keep each
small enough to review in one read."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from troupe.core import gates
from troupe.core.events.decider import Allowed, Effect, EffectResult, Emit
from troupe.core.runs.flow import (
    WENT_ON,
    built_on_earlier,
    landing,
    outcome_of_run,
)
from troupe.core.runs.projections import RunView

# troupe's own turns: the flow engine's moves, decided like any command


@dataclass(frozen=True)
class StepEnded:
    """A step's run ended: what perform's recorder asks the engine to record with its end.
    ``changes`` is the end's own changes as recorded (a middle step's work so far trimmed);
    ``cue_patch`` is the work so far at a last step whose first approver is cued, a role other
    than troupe, read for the brief's counts."""

    performance: str
    run: str
    actor: str
    outcome: Mapping[str, Any]
    recording: Mapping[str, Any] | None
    changes: Mapping[str, Any] | None
    first: bool
    last: bool
    """The landing step: its gate lands the flow's work (pause-and-resume D13)."""
    approvers: tuple[str, ...] | None
    cue_patch: bytes | None = None
    built: bool | None = None
    """Its worktree was built on earlier steps' work; None means the same as not ``first``. A
    flow's first actor step isn't, even after a tool step (pause-and-resume D5)."""
    ends_flow: bool | None = None
    """The performance's last step; None means the same as ``last``. A landing step with tool
    steps after it is ``last`` but doesn't end the flow (pause-and-resume D13)."""


def decide_step_end(step: StepEnded) -> Allowed:
    """What a step's end records, in one batch, as the engine decides it (spec: gates, flows):

    - no gate reached: the end alone, and the performance's end when nothing more will happen
      in it (the last step, or a step that didn't succeed, or succeeded uncaptured);
    - troupe first before the last step: troupe lets the work go on in the end's batch;
    - troupe first at the last step: the end alone, then troupe's turn (``decide_troupes_turn``);
    - another role first: its cue, with the end.
    """
    from troupe.core.runs import gate
    from troupe.core.runs.performance import outcome_of

    run, perf = UUID(step.run), UUID(step.performance)
    changes = dict(step.changes) if step.changes is not None else None
    result = step.outcome.get("outcome")
    built = not step.first if step.built is None else step.built
    ended = Emit(
        run,
        "end",
        {
            "outcome": dict(step.outcome),
            "recording": dict(step.recording) if step.recording is not None else None,
            "changes": changes,
        },
        lineage="agent",
    )
    gated = (
        step.approvers is not None
        and changes is not None
        and gate.reaches_gate(result, changes, last=step.last, built=built)
    )
    ends_flow = step.last if step.ends_flow is None else step.ends_flow
    if not gated:
        goes_on = result == "succeeded" and (changes is None or "error" not in changes)
        if ends_flow or not goes_on:
            over = Emit(perf, "end", {"outcome": outcome_of(result, changes)}, lineage="command")
            return Allowed(emits=(ended, over))
        return Allowed(emits=(ended,))
    approvers = step.approvers or ()
    if changes is None or not gate.first_is_cued(approvers):
        if step.last:
            return Allowed(emits=(ended,))
        approve = Emit(
            run,
            "approve_changes",
            {"role": gates.TROUPE},
            lineage="troupe",
            approved_as=gates.TROUPE,
            approval_holder=True,
        )
        return Allowed(emits=(ended, approve))
    work = landing(changes, built=built) if step.last else None
    shown = gate.cue_changes(changes, work, step.cue_patch)
    cue = Emit(
        run,
        "raise_cue",
        {"role": approvers[0], "brief": gate.brief(step.actor, "succeeded", shown)},
        lineage="troupe",
    )
    return Allowed(emits=(ended, cue))


def decide_troupes_turn(
    view: RunView, *, performance_ended: bool, split: bool = False, keep_at_end: bool = False
) -> Allowed | None:
    """troupe's turn at a last step's gate, after its end: keep the work, applying it, ending
    the performance completed; nothing when the work was settled meanwhile, the performance
    ended (#553 deep review F2), or it reads split, as when a merge lands while it's performed:
    keeping this line's work would pick a winner (#553 review r5). A conflict passes the gate
    (``decide_troupes_pass``).

    ``keep_at_end``: the landing step has tool steps after it, so troupe checks the work applies
    and approves it to be kept at the end, changing no file. A run approved so is landed the same
    way once the flow's last step ends (pause-and-resume D13)."""
    changes = view.changes() or {}
    state = changes.get("state")
    landing_now = state == "approved" and changes.get("atEnd") is True
    if not (state == "pending" or landing_now) or performance_ended or split:
        return None
    if keep_at_end and landing_now:
        return None  # approved to be kept at the end already: it lands when the flow ends
    if view.performance is None:
        return None
    work = landing(changes, built=built_on_earlier(view))
    if keep_at_end and state == "pending":
        return Allowed(
            emits=(
                Emit(
                    UUID(view.run_id),
                    "approve_changes",
                    {"role": gates.TROUPE, "at_end": True},
                    lineage="troupe",
                    approved_as=gates.TROUPE,
                    approval_holder=True,
                ),
            ),
            effects=(Effect("check", {"run": view.run_id, "diff": work}, "before", name="check"),),
            result={"run": view.run_id},
        )
    return Allowed(
        emits=(
            Emit(
                UUID(view.run_id),
                "accept_changes",
                {
                    "diff": work,
                    "files": EffectResult("apply"),
                    "approved_as": gates.TROUPE,
                    "whole": False,
                },
                lineage="troupe",
                approved_as=gates.TROUPE,
                approval_holder=True,
            ),
            Emit(UUID(view.performance), "end", {"outcome": "completed"}, lineage="troupe"),
        ),
        effects=(
            Effect("apply", {"run": view.run_id, "diff": work}, "before", name="apply"),
            Effect("remove", {"run": view.run_id}, "after"),
            Effect("sweep", {"skip": (view.run_id,)}, "after"),
        ),
        result={"run": view.run_id},
    )


def decide_troupes_pass(view: RunView, files: list[str], to: str, patch: bytes | None) -> Allowed:
    """troupe couldn't keep the work (``files`` conflict with the person's): the gate passes to
    ``to``, whose cue's brief names the work keeping it lands (#553 deep review F1)."""
    from troupe.core.runs import gate

    changes = view.changes() or {}
    started = view.started or {}
    outcome = outcome_of_run(view) or "succeeded"
    after = {"approver": gates.TROUPE, "reason": "conflict", "files": files}
    shown = gate.cue_changes(changes, landing(changes, built=built_on_earlier(view)), patch)
    run = UUID(view.run_id)
    return Allowed(
        emits=(
            Emit(
                run,
                "pass_gate",
                {"approver": gates.TROUPE, "to": to, "files": files},
                lineage="troupe",
            ),
            Emit(
                run,
                "raise_cue",
                {"role": to, "brief": gate.brief(started["actor"], outcome, shown, after)},
                lineage="troupe",
            ),
        )
    )


@dataclass(frozen=True)
class Advance:
    """perform, or approve carrying a flow on, asking for the flow's next move after a step:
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


def decide_advance(move: Advance) -> Allowed:
    """The flow's next move (``result["move"]``): ``start`` the next step on the work so far;
    ``stop`` at a gate that waits, an end, or a step that didn't go on; or, on Ctrl-C between two
    steps, ``stop`` having ended the performance ``cancelled``: the next step never starts, and
    the work so far waits to be settled whole (#553 deep review, Ctrl-C between steps)."""
    goes_on = move.outcome == "succeeded" and (move.state in WENT_ON or move.tool)
    if move.last or not goes_on:
        return Allowed(result={"move": "stop"})
    if move.cancelled:
        end = Emit(UUID(move.performance), "end", {"outcome": "cancelled"})
        return Allowed(emits=() if move.ended else (end,), result={"move": "stop"})
    return Allowed(result={"move": "start"})
