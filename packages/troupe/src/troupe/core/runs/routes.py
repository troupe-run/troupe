"""Where each exit of a performance's steps goes, and where it takes the work (step-exits design
D2, D8, D11; remove-gates design D2).

One reading for both sides: the plan builds ``Routes`` from the flow in config, and the flow
decider from the steps ``Performance.Started`` recorded, so a step's end and a later resume or
answer judge where its work goes the same way.

A route is where an exit goes: a step's id, one of the built-in ends ``land``, ``discard`` and
``stop``, or None for an unrouted ``failed`` or ``timeout``, which ends the performance ``failed``
or ``timed-out``.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from troupe.core.config.names import DISCARD, LAND, STOP
from troupe.core.runs import exits
from troupe.core.runs.exits import Exited
from troupe.core.runs.visit_limits import VisitLimit, VisitStop, past, stop_of, visit_limit
from troupe.core.settings import SettingCount

DONE, FAILED, TIMEOUT = "done", "failed", "timeout"
TROUPES = (FAILED, TIMEOUT)
"""The exits troupe takes for a run, which no agent or person chooses."""
ENDS = (LAND, DISCARD, STOP)

Route = str | None
Reach = Literal["none", "lands", "keeps", "goes-on"]
"""Where a step's exit takes its work (D8; remove-gates design D2): ``none``, nowhere it lands
(``discard``, ``stop``, ``failed`` and ``timeout``, routed or not); ``lands``, troupe's landing
check lands it at once (``land``); ``keeps``, it's the flow's work, landed when a later tool
step's exit goes to ``land`` with no actor step between; ``goes-on``, an actor step builds on it
on every route on to ``land``."""

_ENDED = {FAILED: "failed", TIMEOUT: "timed-out"}
"""The outcome an unrouted troupe's exit ends the performance with."""
DISCARDED = "rejected"
"""The outcome ``discard`` ends a performance with, as ``troupe discard`` does."""


@dataclass(frozen=True)
class Routes:
    """A performance's steps by id: which run an actor, and where each exit goes."""

    start: str
    exits: Mapping[str, Mapping[str, Route]]
    """Each step's exits in the order written, each with its route."""
    actors: frozenset[str]
    """The steps that run an actor."""
    roles: Mapping[str, str] = field(default_factory=dict)
    """The role each step whose performer is a role names, by step id (agent-roles design D8):
    its exits record it."""
    limits: Mapping[str, VisitLimit] = field(default_factory=dict)
    """Each step's visit limit, and what set it (step-loops design D1)."""
    had: Mapping[str, int] = field(default_factory=dict)
    """The runs each step has had in the performance so far: a route to a step that has had its
    limit's visits reads as unrouted (step-loops design D2, D3). Empty before any has run."""

    def having(self, had: Mapping[str, int]) -> Routes:
        """The same routes, once each step has had ``had`` runs."""
        return dataclasses.replace(self, had=dict(had))

    @staticmethod
    def of_flow(
        flow: Mapping[str, Any],
        start: str,
        visits: SettingCount | Mapping[str, VisitLimit],
        roles: Mapping[str, str] | None = None,
    ) -> Routes:
        """The routes of a flow as config holds it (``flow_graph.exits_of``): each step's visit
        limit resolved from the setting ``visits``, or taken from limits a performance's start
        recorded, which it keeps (step-loops design D1, D7), and ``roles``, the role of each step
        whose performer is one, as the plan resolved them."""
        from troupe.core.config.flow_graph import exits_of

        steps: Mapping[str, Mapping[str, Any]] = flow.get("steps") or {}
        return Routes(
            start,
            {sid: exits_of(step) for sid, step in steps.items()},
            frozenset(sid for sid, step in steps.items() if "performer" in step),
            roles=dict(roles or {}),
            limits={
                sid: visit_limit(step, visits) if isinstance(visits, SettingCount) else visits[sid]
                for sid, step in steps.items()
                if isinstance(visits, SettingCount) or sid in visits
            },
        )

    @staticmethod
    def of_recorded(start: str, steps: Mapping[str, Mapping[str, Any]]) -> Routes:
        """The routes ``Performance.Started`` recorded. A troupe before named exits recorded
        ``next`` beside them, which says the same as ``exits.done`` (D11)."""
        exits: dict[str, dict[str, Route]] = {}
        for sid, step in steps.items():
            recorded = step.get("exits")
            if isinstance(recorded, Mapping):
                exits[sid] = {name: read_route(route) for name, route in recorded.items()}
            else:  # before exits were recorded: done goes to next, or lands
                following = step.get("next")
                exits[sid] = {DONE: following if isinstance(following, str) else LAND}
                exits[sid].update(dict.fromkeys(TROUPES))
        actors = frozenset(
            sid for sid, step in steps.items() if "performer" in step or "actor" in step
        )
        roles = {sid: str(step["role"]) for sid, step in steps.items() if "role" in step}
        limits = {
            sid: VisitLimit.of_data(step["visits"])
            for sid, step in steps.items()
            if isinstance(step.get("visits"), Mapping)
        }
        return Routes(start, exits, actors, roles=roles, limits=limits)

    def role(self, step: str) -> str | None:
        """The role ``step``'s performer names; None when it's an actor or a tool."""
        return self.roles.get(step)

    def planned(self, step: str, exit_: str) -> Route:
        """Where ``step``'s ``exit_`` goes, as the flow routes it, whatever the visits had."""
        return self.exits.get(step, {}).get(exit_)

    def route(self, step: str, exit_: str) -> Route:
        """Where ``step``'s ``exit_`` goes: None, as unrouted, when the flow routes it to a step
        that has had its limit's visits (step-loops design D3)."""
        to = self.planned(step, exit_)
        return None if past(to, self.had, self.limits) else to

    def stop(self, step: str, exit_: str) -> VisitStop | None:
        """The stop ``step``'s exit ``exit_`` meets: the flow routes it to a step that has had
        its limit's visits (step-loops design D2); None when that has a visit to spare, or it
        routes to an end."""
        return stop_of(exit_, lambda chose: self.planned(step, chose), self.had, self.limits)

    def limited(self, step: str, exited: Exited) -> Exited:
        """The exit ``step``'s run records, having taken ``exited``: ``failed``, reason
        ``visit-limit``, when its route met a visit limit (D2), else ``exited`` unchanged."""
        return exits.limited(exited, self.stop(step, exited.exit))

    def taken(self, step: str, exit_: str) -> str:
        """The exit ``step``'s run takes, having chosen ``exit_``: ``failed`` when its route met
        a visit limit (D2), else ``exit_``."""
        return FAILED if exit_ and self.stop(step, exit_) is not None else exit_

    def goes_on(self, step: str, exit_: str) -> str | None:
        """The step ``exit_`` goes on to; None when it ends the performance."""
        to = self.route(step, exit_)
        return to if to is not None and to in self.exits else None

    def choosable(self, step: str) -> list[str]:
        """The exits ``step``'s run can choose: every one but ``failed`` and ``timeout``."""
        return [name for name in self.exits.get(step, {}) if name not in TROUPES]

    def reached_from(self, step: str) -> set[str]:
        """``step`` and every step its exits reach."""
        seen: set[str] = set()
        pending = [step]
        while pending:
            at = pending.pop()
            if at in seen or at not in self.exits:
                continue
            seen.add(at)
            pending += [to for to in self.exits[at].values() if to is not None]
        return seen

    def reaches_actor(self, step: str) -> bool:
        """Whether an actor step is reached from ``step``, itself included, by any exit."""
        return bool(self.reached_from(step) & self.actors)

    def lands_past_tools(self, step: str) -> bool:
        """Whether some route from ``step`` reaches ``land`` through tool steps alone, ``step``
        included: no actor step on it builds on the work before it."""
        seen: set[str] = set()
        pending = [step]
        while pending:
            at = pending.pop()
            if at in seen or at not in self.exits or at in self.actors:
                continue
            seen.add(at)
            for to in self.exits[at].values():
                if to == LAND:
                    return True
                if to is not None:
                    pending.append(to)
        return False

    def reach(self, step: str, exit_: str) -> Reach:
        """Where ``step``'s run takes its work leaving by ``exit_`` (D8): ``goes-on`` only when
        every route on to ``land`` passes an actor step, which builds on it; when one lands
        through tool steps alone, it keeps the work for that landing (#899's report)."""
        if exit_ in TROUPES:
            return "none"
        to = self.route(step, exit_)
        if to == LAND:
            return "lands"
        if to is None or to in (DISCARD, STOP) or to not in self.exits:
            return "none"
        if self.reaches_actor(to) and not self.lands_past_tools(to):
            return "goes-on"
        return "keeps"

    def recorded(self, step: str) -> dict[str, Any]:
        """``step``'s exits as ``Performance.Started`` records them (D11)."""
        return {name: route_data(name, to) for name, to in self.exits[step].items()}


def recorded_routes(start: object, steps: object) -> Routes | None:
    """The routes a ``Performance.Started`` recorded; None for one an older troupe recorded as a
    list, or with no start, which read only as history (flow-steps-map design D8)."""
    if not isinstance(start, str) or not isinstance(steps, Mapping):
        return None
    return Routes.of_recorded(start, steps)


def route_data(exit_: str, to: Route) -> dict[str, Any]:
    """A route as it's recorded: ``{step}``, ``{lands: true}``, ``{end: discard|stop}``, or
    ``{ends: failed|timed-out}`` for an unrouted troupe's exit."""
    if to is None:
        return {"ends": _ENDED.get(exit_, "failed")}
    if to == LAND:
        return {"lands": True}
    if to in (DISCARD, STOP):
        return {"end": to}
    return {"step": to}


def read_route(data: object) -> Route:
    """A recorded route: a step's id, an end's name, or None for ``{ends: ...}``."""
    if not isinstance(data, Mapping):
        return None
    if isinstance(data.get("step"), str):
        return str(data["step"])
    if data.get("lands") is True:
        return LAND
    end = data.get("end")
    return str(end) if end in (DISCARD, STOP) else None


def ending(exit_: str, to: Route) -> str:
    """The performance's outcome when ``exit_`` routed to ``to`` ends it: ``completed`` for
    ``land``, ``rejected`` for ``discard``, ``stopped`` for ``stop``, else ``failed`` or
    ``timed-out`` (D7, D10)."""
    if to == LAND:
        return "completed"
    if to == DISCARD:
        return DISCARDED
    if to == STOP:
        return "stopped"
    return _ENDED.get(exit_, "failed")
