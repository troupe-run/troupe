"""Each step's visit limit, and the stop it makes (spec: step-visits, "Every step has a visit
limit", "The visit past the limit doesn't run"; step-loops design D1 to D3).

A step's limit is the lower of the setting ``step_visits`` and the step's own ``visits``, with the
source that gave it: ``step``, ``env`` or ``default``. ``Performance.Started`` records each, and a
performance keeps them. When a run's exit routes to a step that has had its limit's visits,
``limited`` gives the exit recorded instead: ``failed``, chosen by troupe, reason ``visit-limit``,
naming the step past its limit. The one place that's decided, so what's recorded and what the
drive takes can't differ.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from troupe.core import defaults
from troupe.core.notices import PERFORMANCE_VISIT_LIMIT, Notice
from troupe.core.settings import SettingCount

FAILED = "failed"
VISIT_LIMIT = "visit-limit"
"""The reason a run exits ``failed`` when its exit routes to a step past its limit (D2)."""

Source = Literal["step", "env", "default"]


@dataclass(frozen=True)
class VisitLimit:
    """How many visits a step may have, and what set it."""

    limit: int
    source: Source

    def to_data(self) -> dict[str, Any]:
        return {"limit": self.limit, "source": self.source}

    @staticmethod
    def of_data(data: Mapping[str, Any]) -> VisitLimit:
        source = data["source"]
        if source not in ("step", "env", "default"):
            raise ValueError(f"a visit limit's source is step, env or default, not {source!r}")
        return VisitLimit(int(data["limit"]), source)


def visit_limit(step: Mapping[str, Any], setting: SettingCount) -> VisitLimit:
    """A step's limit: the lower of its ``visits`` and the setting, the step's on a tie, as it's
    the one written nearest the step (D1)."""
    own = step.get("visits")
    if isinstance(own, int) and not isinstance(own, bool) and own <= setting.value:
        return VisitLimit(own, "step")
    return VisitLimit(setting.value, setting.source)


@dataclass(frozen=True)
class VisitStop:
    """Why a run's exit didn't go where it routed: ``step`` had had ``limit`` visits, so its
    ``visit``th didn't run; ``chose`` is the exit the run took before it."""

    step: str
    visit: int
    limit: VisitLimit
    chose: str

    def to_data(self) -> dict[str, Any]:
        return {
            "step": self.step,
            "visit": self.visit,
            "limit": self.limit.limit,
            "chose": self.chose,
        }

    def said(self, routing: str, flow: str) -> str:
        """What happened, for someone who knows none of the design: ``routing``'s run, in the flow
        ``flow``, chose an exit back to a step that has run its limit's times (D2)."""
        times = "time" if self.limit.limit == 1 else "times"
        return (
            f"step {routing} chose its exit {self.chose}, which goes to step {self.step}, but "
            f"{self.step} has already run {self.limit.limit} {times} in this performance, its "
            f"visit limit ({_set_by(self.limit.source, self.step, flow)}). So {self.step} doesn't "
            f"run again, and {routing} takes its {FAILED} exit instead (reason {VISIT_LIMIT})"
        )

    @staticmethod
    def of_exited(
        exited: Mapping[str, Any] | None, limits: Mapping[str, VisitLimit]
    ) -> VisitStop | None:
        """The stop a run's ``Run.Exited`` recorded, with what set its limit from ``limits``; None
        when it met none."""
        data = (exited or {}).get("visitLimit")
        if not isinstance(data, Mapping):
            return None
        step = str(data["step"])
        limit = limits.get(step, VisitLimit(int(data["limit"]), "default"))
        return VisitStop(step, int(data["visit"]), limit, str(data["chose"]))

    def notice(self, routing: str, flow: str, performance: str) -> Notice:
        """perform's notice of it, ``routing`` the step whose run chose the exit, in the flow
        ``flow`` and the performance ``performance`` (D2): what happened, and each command that
        changes it next time."""
        step = f"flows.{flow}.steps"
        if self.limit.source == "step":
            more = (
                f"To let {self.step} run more times, raise its limit: troupe config set "
                f"{step}.{self.step}.visits <n> (TROUPE_SETTING_STEP_VISITS, "
                f"{defaults.STEP_VISITS} unless you set it, still caps it)."
            )
        else:
            more = (
                f"To let {self.step} run more times, raise TROUPE_SETTING_STEP_VISITS, the most "
                "times any step may run in one performance, where you run troupe perform: for "
                f"example, export TROUPE_SETTING_STEP_VISITS={self.limit.limit * 2}."
            )
        return Notice(
            PERFORMANCE_VISIT_LIMIT,
            problem=f"{self.said(routing, flow)[:1].upper()}{self.said(routing, flow)[1:]}.",
            fix=f"{more} To send the work somewhere else when the limit stops the loop, route "
            f"{routing}'s {FAILED} exit: troupe config set {step}.{routing}.next.{FAILED} "
            f"<step, discard or stop>. troupe status {performance[:8]} shows where the "
            "performance is now.",
            details={
                "routing": routing,
                "visitLimit": self.to_data(),
                "source": self.limit.source,
            },
        )


def _set_by(source: Source, step: str, flow: str) -> str:
    """What set a step's limit, said plainly."""
    if source == "step":
        return f"set by {step}'s visits in the flow {flow}"
    if source == "env":
        return "set by TROUPE_SETTING_STEP_VISITS"
    return f"troupe's default, {defaults.STEP_VISITS}"


type RouteOf = Callable[[str], str | None]
"""Where the routing step's exit of that name goes: a step's id, an end, or None."""


def past(to: str | None, had: Mapping[str, int], limits: Mapping[str, VisitLimit]) -> bool:
    """Whether ``to`` is a step that has had its limit's visits, so it can't run again."""
    return to is not None and to in limits and had.get(to, 0) >= limits[to].limit


def stop_of(
    chose: str, route: RouteOf, had: Mapping[str, int], limits: Mapping[str, VisitLimit]
) -> VisitStop | None:
    """The stop a run's exit ``chose`` meets: None when it routes to an end, or to a step with a
    visit to spare (D2)."""
    to = route(chose)
    if to is None or not past(to, had, limits):
        return None
    return VisitStop(to, had.get(to, 0) + 1, limits[to], chose)
