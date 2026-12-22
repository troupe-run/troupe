"""Where a run's exit went, for status and logs: each summary's exit with its route, and a cue
with the step approving lets its work go on to (spec: status-and-logs, "Status and logs show each
step's exit and where it went"; flows, "A step's gate follows the exit it took")."""

import dataclasses
import functools
from collections.abc import Callable

from troupe.core.client import messages as m
from troupe.core.events import EventStore
from troupe.core.runs.projections import RunView
from troupe.core.runs.routes import Routes, route_data

RoutesOf = Callable[[str], Routes | None]
"""Where each step's exits go in a performance, by its id; None for one an older troupe recorded,
whose routes can't be read."""


def routes_of(store: EventStore) -> RoutesOf:
    """Where each step's exits go in a performance, by its id, as its start in ``store`` recorded
    them, each performance read once."""
    from troupe.core.runs.queries import read_performance  # queries imports this module

    @functools.cache
    def routes(performance_id: str) -> Routes | None:
        view = read_performance(store, performance_id)
        return view.routes if view is not None else None

    return routes


def routed(summaries: list[m.RunSummary], routes_of: RoutesOf) -> list[m.RunSummary]:
    """``summaries`` with where each exit went, as its performance's start recorded its step's
    routes. A performance an older troupe recorded leaves its exits as they are."""
    known: dict[str, Routes | None] = {}
    found = []
    for summary in summaries:
        exit_ = summary.exit
        if exit_ is None:
            found.append(summary)
            continue
        if summary.performance_id not in known:
            known[summary.performance_id] = routes_of(summary.performance_id)
        routes = known[summary.performance_id]
        if routes is None or summary.step not in routes.exits:
            found.append(summary)
            continue
        to = route_data(exit_.exit, routes.route(summary.step, exit_.exit))
        taken = dataclasses.replace(exit_, route=m.Route.from_data(to))
        found.append(dataclasses.replace(summary, exit=taken))
    return found


def going_on(cue: m.OpenCue, view: RunView, routes_of: RoutesOf) -> m.OpenCue:
    """``cue`` with the step approving lets its work go on to, when its run's exit goes on."""
    step = (view.started or {}).get("step")
    if view.exited is None or view.performance is None or not isinstance(step, str):
        return cue
    routes = routes_of(view.performance)
    taken = str(view.exited["exit"])
    if routes is None or routes.gate(step, taken) != "goes-on":
        return cue
    return dataclasses.replace(cue, goes_on=routes.goes_on(step, taken))
