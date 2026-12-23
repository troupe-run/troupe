"""Records an older troupe wrote, which this one reads only as history (flow-steps-map design D8,
the 0.8.0 rule).

A performance is old when one of its runs' ``Run.Started`` names its step by number, with no
``seq`` (before flow-steps-map), or records approvers, or the run holds a gate's event (before
remove-gates). An ended one reads as history: status and logs show it, marked as recorded by an
older troupe, with nothing to do. While one is open, every command that would carry it on or
settle it is refused, but ``troupe discard``, which needs only its runs and worktrees. Nothing new
is written in the old shape. This module stays until 1.0; a later 0.8.0 slice that changes what's
recorded adds its own test for "old" here: step-loops', a start that records a step with no visit
limit (design D9).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from troupe.core.events import EventStore
from troupe.core.events.decider import Refusal
from troupe.core.notices import Notice
from troupe.core.runs import visits
from troupe.core.runs.projections import RunView
from troupe.core.runs.routes import Routes

RECORDED_BEFORE = "performance.recorded-before"
OLDER_RECORD = "performance.older-record"
MARK = "recorded by an older troupe"
"""How status and logs mark an old performance."""


def is_old(runs: Iterable[RunView], routes: Routes | None = None) -> bool:
    """Whether an older troupe recorded any of a performance's runs: its start names its step by
    number (before flow-steps-map), or records approvers, or it holds a gate's event (before
    remove-gates, design D10); or its start, whose ``routes``, as recorded, give a step no visit
    limit (before step-loops, design D9)."""
    if routes is not None and set(routes.exits) - set(routes.limits):
        return True
    return any(_older(view) for view in runs)


def _older(view: RunView) -> bool:
    if view.gated_before:
        return True
    started = view.started
    return started is not None and (visits.recorded_by_older(started) or "approvers" in started)


def fix(performance: str) -> str:
    """The one command that settles an open old performance."""
    return f"troupe discard {performance[:8]}"


def refusal(performance: str) -> Refusal:
    """``performance.recorded-before``: an open performance an older troupe recorded can't be
    carried on or settled, only discarded."""
    return Refusal(
        RECORDED_BEFORE,
        f"Performance {performance} was recorded by troupe before 0.8.0, which this troupe can't "
        "carry on.",
        f"{fix(performance)} ends it, throwing its work away.",
        {"performance": performance},
    )


def marked(summary: dict[str, Any], *, open_: bool) -> dict[str, Any]:
    """A performance summary's data, marked as history an older troupe recorded: shown as it is,
    and only discard settles it while it's open (flow-steps-map design D8)."""
    return {**summary, "recordedBefore": True, **({"settle": ["discard"]} if open_ else {})}


def logs_notices(store: EventStore, runs: Iterable[RunView]) -> list[Notice]:
    """What logs says of a performance an older troupe recorded: its logs are shown as recorded,
    and, while it's open, discard is the one command that ends it. Empty for a current one."""
    views = list(runs)
    performance = views[0].performance if views else None
    if performance is None:
        return []
    from troupe.core.runs.queries import read_performance

    # Read as status reads it, so a performance whose stream forked has its start too (#572).
    read = read_performance(store, performance)
    if not is_old(views, read.routes if read is not None else None):
        return []
    ended = read is not None and read.outcome is not None
    return [
        Notice(
            OLDER_RECORD,
            problem=f"Performance {performance} was {MARK}: its logs are shown as recorded.",
            fix="Nothing to do: it has ended."
            if ended
            else f"{fix(performance)} ends it, throwing its work away.",
            details={"performance": performance},
        )
    ]
