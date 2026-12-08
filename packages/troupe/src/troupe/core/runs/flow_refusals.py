"""The flow decider's refusals that need only a run and its changes, not the flow's state: a
run's changes already settled or let go on, no open cue, no recorded end, nothing changed, or
changes not captured (spec: flows, commands). Split from ``flow`` to keep each module small."""

from collections.abc import Mapping
from typing import Any

from troupe.core import gates
from troupe.core.events.decider import Refusal
from troupe.core.runs.projections import RunView


def settled_refusal(view: RunView, changes: Mapping[str, Any], fix: str | None = None) -> Refusal:
    details: dict[str, Any] = {"run": view.run_id, "settled": changes["state"]}
    if "settledAt" in changes:
        details["at"] = changes["settledAt"]
    return Refusal(
        "run.changes-settled",
        f"Run {view.run_id}'s changes were already {changes['state']}, at "
        f"{changes.get('settledAt', 'an earlier time')}.",
        fix or "Nothing more can be done with them: settling a run's changes is final.",
        details,
    )


def let_go_on_refusal(view: RunView, changes: Mapping[str, Any], fix: str) -> Refusal:
    went = (
        "was approved to be kept at the flow's end"
        if changes.get("atEnd") is True
        else "was let go on to its flow's next step"
    )
    return Refusal(
        "run.changes-settled",
        f"Run {view.run_id}'s work {went}, at {changes['settledAt']}.",
        fix,
        {"run": view.run_id, "settled": changes["state"], "at": changes["settledAt"]},
    )


def no_cue_refusal(run_id: str, state: str, fix: str | None = None) -> Refusal:
    return (
        Refusal.of(gates.no_cue(run_id, state))
        if fix is None
        else Refusal(
            "gate.no-cue",
            f"Run {run_id} has no open cue to answer: its changes are {state}.",
            fix,
            {"run": run_id, "state": state},
        )
    )


def not_ended_refusal(view: RunView, run_state: str, fix: str | None = None) -> Refusal:
    return Refusal(
        "run.not-ended",
        f"Run {view.run_id} is {run_state}: it has no recorded end, so its changes aren't "
        "captured.",
        fix
        or f"Wait for it to end (troupe logs {view.run_id[:8]} --follow), or discard it if it was "
        "interrupted.",
        {"run": view.run_id, "state": run_state},
    )


def no_changes_refusal(
    view: RunView, changes: Mapping[str, Any], fix: str | None = None
) -> Refusal:
    details: dict[str, Any] = {"run": view.run_id}
    if "worktree" in changes:
        details["worktree"] = changes["worktree"]
    return Refusal(
        "run.no-changes",
        f"Run {view.run_id} changed nothing in its worktree, so there is nothing to accept.",
        fix or f"Discard it to remove its worktree: troupe discard {view.run_id[:8]}",
        details,
    )


def uncaptured_refusal(
    view: RunView, changes: Mapping[str, Any], fix: str | None = None
) -> Refusal:
    details: dict[str, Any] = {"run": view.run_id, "worktree": changes["worktree"]}
    if "error" in changes:
        details["error"] = changes["error"]
    return Refusal(
        "run.changes-uncaptured",
        f"Run {view.run_id}'s changes weren't captured, so they can't be accepted.",
        fix
        or f"Look at what it wrote in {changes['worktree']}, then discard it: troupe discard "
        f"{view.run_id[:8]}",
        details,
        path=str(changes["worktree"]),
    )
