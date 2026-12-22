"""What a stopped flow says of how it stopped and what settles it (#591; flow-steps-map design
D12): the cause, the holder's fix, and one actor's run's hint. A module of its own only to keep
``flow`` small enough to review in one read; it builds on ``flow``, which imports it where it's
used."""

from pathlib import Path

from troupe.core.errors import TroupeError
from troupe.core.events import EventStore
from troupe.core.events.decider import Allowed
from troupe.core.runs.flow import Discard, FlowState, Ref, decide, outcome_of_run, step_name


def cause(state: FlowState) -> str:
    """How a stopped flow stopped, from its latest run."""
    latest = state.latest
    step = step_name(latest)
    if state.phase == "nothing-kept":
        return "Its flow ended completed with nothing to keep"
    if state.phase == "pending-last":
        holder = state.holder
        if holder is not None and holder.at_end:
            return (
                f"Run {holder.run_id[:8]}'s work was approved to be kept at the flow's end, which "
                "it reached, but troupe never landed it (its perform stopped)"
            )
        return (
            f"Run {latest.run_id[:8]}'s changes are pending: troupe never got to keep them "
            "(its perform stopped)"
        )
    if latest.ended is None:
        return f"The flow stopped at step {step} (its perform stopped in it)"
    outcome = outcome_of_run(latest)
    if state.phase == "gone-on":
        return f"The flow stopped after step {step} (its perform stopped between steps)"
    why = {
        "could-not-start": "it couldn't start",
        "cancelled": "it was cancelled",
        "failed": "it failed",
    }.get(outcome or "", "it ended")
    return f"The flow stopped at step {step} ({why})"


def holder_fix(state: FlowState) -> str:
    """What settles a stopped flow, naming only the commands its holder's kind allows."""
    short = state.short
    holder = state.holder
    step = step_name(holder) if holder is not None else step_name(state.runs[0])
    discard = f"troupe discard {short} removes its worktrees."
    match state.kind:
        case "work":
            if state.phase == "pending-last":
                return (
                    f"troupe accept {short} keeps the flow's work, troupe discard {short} "
                    "removes it."
                )
            return (
                f"Its work so far waits: troupe accept {short} keeps it, troupe discard {short} "
                "removes it."
            )
        case "nothing-undid":
            return f"Step {step} undid the work before it, so there's nothing to keep: {discard}"
        case "uncaptured":
            return (
                f"Step {step}'s changes couldn't be captured, so there's nothing to keep: {discard}"
            )
        case "no-end":
            return f"Step {step}'s perform stopped in it, so nothing was captured: {discard}"
        case "no-worktree":
            return "It worked in the theatre, so there's nothing to keep or discard."
        case _:
            return f"Nothing was changed, so there's nothing to keep: {discard}"


def run_stopped_hint(state: FlowState) -> str | None:
    """What settles one actor's performance whose run stopped with no end recorded, as discard
    decides it: named only when discard would go through (#591; flow-steps-map design D12)."""
    view = state.latest
    if state.multi or view.ended is not None:
        return None
    discard = decide(state, Discard(Ref("run", state.performance, view.run_id)))
    if not isinstance(discard, Allowed):
        return None
    short = view.run_id[:8]
    return f"Run {short} stopped: troupe discard {short} removes anything it left."


def stopped_fix(state: FlowState) -> str:
    return f"{cause(state)}. {holder_fix(state)}"


def hint_after(store: EventStore, theatre: Path, performance_id: str) -> str | None:
    """What settles a flow stopped part-way, or one actor's run stopped with no end, as the
    decider gives it once perform has let go of it; None when nothing is left to settle."""
    from troupe.core.runs.handling import read_state

    try:
        state, _ = read_state(store, theatre, performance_id)
    except TroupeError, ValueError, TypeError:
        return None
    if state.local.driven:
        # Still driven (a refused claim while another carry-on runs): nothing to settle yet
        # (#553 review r1, R1-11).
        return None
    if not state.multi:
        return run_stopped_hint(state)
    if state.holder is None:
        return None
    if state.phase not in ("in-step", "gone-on", "pending-last", "ended-unsettled"):
        return None
    return f"Performance {state.short} stopped: {holder_fix(state)}"
