"""Where the next step of a performance stands: its run's place and visit, the run and exit it came
from, and what perform's client is told when a run's exit met a visit limit (step-loops design D2,
D6; flow-steps-map design D5)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING, cast

from troupe.core.client import messages as m
from troupe.core.client.dispatch import Send
from troupe.core.events import EventStore
from troupe.core.runs import plan
from troupe.core.runs.briefs import Earlier
from troupe.core.runs.plan import _PersonStepPlan, _StepPlan, _ToolStepPlan
from troupe.core.runs.projections import RunView
from troupe.core.runs.routes import Routes
from troupe.core.runs.visit_limits import VisitStop

if TYPE_CHECKING:
    from troupe.core.runs.perform import Ready


def came_from(before: m.RunSummary | None, exit_: str | None) -> dict[str, str] | None:
    """The run before the next step and the exit that routed here (flow-steps-map design D5;
    step-exits design D2)."""
    if before is None or exit_ is None:
        return None
    return {"run": before.run_id, "exit": exit_}


def say_stop(store: EventStore, send: Send, routes: Routes, routing: str, view: RunView) -> None:
    """Tell perform's client, through ``send``, when the run of the step ``routing`` met a visit
    limit: the step its exit routed to didn't run, and the run exited failed (step-loops design
    D2). The notice names the flow, as its start in ``store`` recorded it, in its commands."""
    stop = VisitStop.of_exited(view.exited, routes.limits)
    if stop is None or view.performance is None:
        return
    from troupe.core.runs.queries import read_performance  # queries builds on perform's modules

    performance = read_performance(store, view.performance)
    flow = str(performance.performed.get("name")) if performance is not None else "<flow>"
    send(m.NoticeUpdate(notice=m.NoticeData.of(stop.notice(routing, flow, view.performance))))


def exit_taken(view: RunView) -> str:
    """The exit a run's end recorded; ``""`` for a run that took none (a cancelled one)."""
    exited = view.exited or {}
    return str(exited.get("exit") or "")


def visiting(ready: Ready, step_id: str, seq: int, done: Sequence[Earlier]) -> Ready:
    """``ready``, the step ``step_id``, placed as the performance's ``seq``th run: its visit is one
    more than the runs of its step in ``done`` (step-loops design D6)."""
    had = Counter(step.step_id for step in done if step.step_id is not None)
    had[step_id] += 1
    return placed(ready, seq, had[step_id], had)


def placed(ready: Ready, seq: int, visit: int = 1, had: Mapping[str, int] | None = None) -> Ready:
    """``ready`` reached as the performance's ``seq``th run, and its step's ``visit``th, with the
    runs each step ``had``, this one included."""
    if isinstance(ready, _ToolStepPlan):
        return cast("_ToolStepPlan", plan.placed(ready, seq, visit, had))
    if isinstance(ready, _PersonStepPlan):
        return cast("_PersonStepPlan", plan.placed(ready, seq, visit, had))
    return replace(ready, step=cast("_StepPlan", plan.placed(ready.step, seq, visit, had)))
