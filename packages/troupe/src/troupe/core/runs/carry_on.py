"""Carrying a stopped flow on: what resume runs after the step it carries on (spec: flows;
actor-sequences design D7; pause-and-resume D9). The flow's remaining steps, each readied with
config as at the performance's start, and the steps so far, as the steps after them are told
about them. Approving a waiting flow no longer carries it on: no step waits between steps
(remove-gates design D7).
"""

import asyncio
import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from troupe.core.config.stream import config_at
from troupe.core.events import EventStore
from troupe.core.runners.limit_layers import Flag
from troupe.core.runs import inputs, visits
from troupe.core.runs.briefs import Earlier
from troupe.core.runs.changes import performance_of
from troupe.core.runs.perform import (
    Ready,
    _earlier,
    _Prepared,
    _readied,
)
from troupe.core.runs.performance import Performance
from troupe.core.runs.plan import plan_steps
from troupe.core.runs.projections import RunView
from troupe.core.runs.queries import (
    read_runs,
)
from troupe.core.runs.routes import Routes
from troupe.core.zones import zone_of
from troupe_plugin_sdk import values


def _mapping(steps: object) -> Mapping[str, Mapping[str, Any]]:
    """A performance's recorded steps by id: an older troupe's list, refused before it's carried
    on, has none."""
    return steps if isinstance(steps, Mapping) else {}


def _performance(store: EventStore, performance_id: str) -> Performance:
    loaded = store.load(UUID(performance_id))
    if not isinstance(loaded, Performance):
        raise TypeError(f"performance {performance_id}'s stream doesn't hold a performance")
    return loaded


@dataclass(frozen=True)
class Remaining:
    """What carrying a flow on runs: the flow's name, the step it carries on at and every step that
    one reaches, by id, where each exit goes, the performance's direction, and the inputs its
    start recorded (step-references D5; step-exits design D2)."""

    name: str
    steps: dict[str, Ready]
    at: str
    routes: Routes
    direction: str
    inputs: dict[str, values.Value]

    def after(self, view: RunView) -> tuple[str | None, str]:
        """The step ``view``'s run's exit goes on to, None when it ends the performance, and the
        exit."""
        exited = view.exited or {}
        exit_ = str(exited.get("exit") or "")
        return self.routes.goes_on(self.at, exit_), exit_

    def from_(self, step: str | None) -> list[Ready]:
        """``step`` and every step it reaches, in the order they can run; none for None."""
        if step is None:
            return []
        reached = self.routes.reached_from(step)
        return [ready for sid, ready in self.steps.items() if sid in reached]


async def remaining(
    prepared: _Prepared,
    performance_id: str,
    view: RunView,
    started: Mapping[str, Any] | None = None,
) -> Remaining:
    """What carrying a flow on at ``view``'s run runs (pause-and-resume D9): the flow's name, its
    run's step and every step that reaches, each readied with config as at the performance's
    start, so an edit made while the flow waited doesn't change what it runs, and perform's
    --timeout when it had one, and the performance's direction. ``started`` is the start of the
    run its step carries on mid-step, whose recorded pass-through list that step passes
    (env-passthrough design D4)."""
    store = prepared.store
    performance = _performance(store, performance_id)
    merged = await asyncio.to_thread(config_at, store, performance.config)
    name = str(performance.performed["name"])
    session = prepared.session
    at = visits.step_id_of(view.started)
    if at is None:  # an older troupe's open performance is refused before it's carried on
        raise TypeError(f"run {view.run_id}'s start names no step id")
    # The visit limits its start recorded, which it keeps (step-loops design D7).
    kept = Routes.of_recorded(performance.start or at, _mapping(performance.steps)).limits
    _, planned = plan_steps(merged, name, session.clock(), zone_of(session), visits=kept, at=at)
    if performance.timeout is not None:
        # perform's --timeout holds for every step it carries on (run-limits design D4).
        prepared = dataclasses.replace(prepared, flag=Flag(performance.timeout))
    rest = {
        sid: _readied(prepared, planned_step, merged, started if sid == at else None)
        for sid, planned_step in planned.steps.items()
    }
    artifacts = prepared.backends.artifact_store(prepared.session)
    direction = (await asyncio.to_thread(artifacts.read, performance.direction)).decode("utf-8")
    # Each step's runs so far, so a route to a step at its visit limit reads as unrouted (D3).
    had = visits.visits_had(
        other.started for other in read_runs(store).values() if other.performance == performance_id
    )
    routes = planned.routes.having(had)
    return Remaining(name, rest, at, routes, direction, inputs.read(performance.inputs))


def _steps_so_far(prepared: _Prepared, view: RunView, through: int) -> list[Earlier]:
    """The performance's steps up to ``through``, as the steps after them are told about them:
    an actor that declares outputs, in config as at the performance's start, with the outputs its
    run recorded (agent-step-tools design D10, D11)."""
    store = prepared.store
    artifacts = prepared.backends.artifact_store(prepared.session)
    mine = performance_of(view)
    actors = config_at(store, _performance(store, mine).config).config.get("actors", {})
    runs = sorted(
        (
            other
            for other in read_runs(store).values()
            if other.performance == mine and visits.seq_of(other.started) <= through
        ),
        key=lambda other: visits.seq_of(other.started),
    )
    return [
        _earlier(
            store,
            artifacts,
            visits.seq_of(other.started),
            other.name,
            other,
            declares_outputs=other.tool is None and _declares_outputs(actors, other.name),
        )
        for other in runs
    ]


def _declares_outputs(actors: Mapping[str, Any], name: str) -> bool:
    actor = actors.get(name)
    return isinstance(actor, Mapping) and bool(actor.get("outputs"))
