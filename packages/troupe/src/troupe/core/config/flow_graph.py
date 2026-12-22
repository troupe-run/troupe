"""A flow's steps as a graph: its ``start``, each step's ``next``, and the path from one through
the other (spec: flows, "A flow of several steps names its first with start", "A step's next names
the step its done exit goes on to", "Every step is reached from start, and no step reaches itself";
flow-steps-map design D1, D11).

``path`` is the one walk of a flow's steps: config's checks, a reference's "earlier" and the plan
all read the order from it. ``graph_problems`` names what breaks the graph, each problem at the
path it's about, with every path that could mend it in ``related``, so a merge that breaks it from
either side is a conflict.
"""

from collections.abc import Mapping
from typing import Any

from troupe.core.config.kinds import Problem
from troupe.core.config_paths import shown

START = "start"
STEPS = "steps"
NEXT = "next"


def _steps(flow: Mapping[str, Any]) -> Mapping[str, Mapping[str, Any]]:
    steps = flow.get(STEPS)
    if not isinstance(steps, Mapping):
        return {}
    return {sid: step for sid, step in steps.items() if isinstance(step, Mapping)}


def start_of(flow: Mapping[str, Any]) -> str | None:
    """The step a flow starts at: its ``start``, or its only step's id; None when it has several
    and no ``start``, or a ``start`` that isn't a string."""
    start = flow.get(START)
    if isinstance(start, str):
        return start
    steps = _steps(flow)
    if START not in flow and len(steps) == 1:
        return next(iter(steps))
    return None


def next_of(step: Mapping[str, Any]) -> str | None:
    """The id a step's ``done`` exit goes on to; None when it lands."""
    found = step.get(NEXT)
    return found if isinstance(found, str) else None


def path(flow: Mapping[str, Any]) -> list[str]:
    """The flow's steps in the order they run: from its start, each the one its predecessor's
    ``next`` names, stopping at a step with none, at a ``next`` naming no step, or before a step met
    already. A flow config has accepted is every step, each once."""
    steps = _steps(flow)
    at = start_of(flow)
    walked: list[str] = []
    while at is not None and at in steps and at not in walked:
        walked.append(at)
        at = next_of(steps[at])
    return walked


def graph_problems(base: tuple[str, ...], flow: Mapping[str, Any]) -> list[Problem]:
    """Every way the flow at ``base`` breaks its graph: a missing ``start`` in a flow of several
    steps, a ``start`` or ``next`` naming no step, a step nothing reaches from ``start``, and a
    cycle. The flow has passed its schema and its shape rules."""
    steps = _steps(flow)
    if not steps:
        return []
    listed = ", ".join(sorted(steps))
    nexts = tuple((*base, STEPS, sid, NEXT) for sid in sorted(steps))
    found: list[Problem] = []
    start = flow.get(START)
    if start is None and len(steps) > 1:
        found.append(
            Problem(
                (*base, START),
                f"a flow of {len(steps)} steps says which starts it (its steps: {listed})",
                f"troupe config set {shown((*base, START))} <step>",
            )
        )
    elif isinstance(start, str) and start not in steps:
        found.append(
            Problem(
                (*base, START),
                f"start names {start}, which isn't one of the flow's steps (its steps: {listed})",
                f"Set {shown((*base, START))} to one of its steps.",
                related=tuple((*base, STEPS, sid) for sid in sorted(steps)),
            )
        )
    for sid in sorted(steps):
        to = next_of(steps[sid])
        if to is not None and to not in steps:
            found.append(
                Problem(
                    (*base, STEPS, sid, NEXT),
                    f"step {sid}'s next names {to}, which isn't one of the flow's steps: the edge "
                    f"{sid} → {to} goes nowhere (its steps: {listed})",
                    f"Set {shown((*base, STEPS, sid, NEXT))} to one of its steps, or unset it to "
                    "land the work after it.",
                )
            )
    in_cycles: set[str] = set()
    for cycle in _cycles(steps, start_of(flow)):
        in_cycles.update(cycle)
        edges = " → ".join([*cycle, cycle[0]])
        found.append(
            Problem(
                (*base, STEPS, cycle[-1], NEXT),
                f"the steps go round in a cycle, {edges}: a flow's steps can't route back yet",
                "Unset or change one of the cycle's next: "
                f"{shown((*base, STEPS, cycle[-1], NEXT))}",
                related=tuple((*base, STEPS, sid, NEXT) for sid in cycle),
            )
        )
    begin = start_of(flow)
    if begin is None or begin not in steps:
        return found
    reached = set(path(flow))
    for sid in sorted(steps):
        if sid in reached or sid in in_cycles:
            continue
        found.append(
            Problem(
                (*base, STEPS, sid),
                f"nothing reaches step {sid} from start: {begin} (the steps run "
                f"{' → '.join(path(flow))})",
                f"Route a step's next to {sid}, or unset {shown((*base, STEPS, sid))}.",
                related=((*base, START), *nexts),
            )
        )
    return found


def _cycles(steps: Mapping[str, Mapping[str, Any]], start: str | None) -> list[list[str]]:
    """Each cycle of ``next`` among ``steps``, once, in its order: from the step the walk from
    ``start`` enters it at, as a person reads the flow (spec: flows, "A cycle"), else from its
    smallest id."""
    walked: dict[str, int] = {}
    at = start
    while at is not None and at in steps and at not in walked:
        walked[at] = len(walked)
        at = next_of(steps[at])
    seen: set[str] = set()
    cycles: list[list[str]] = []
    for begin in sorted(steps):
        trail: list[str] = []
        at = begin
        while at is not None and at in steps and at not in seen and at not in trail:
            trail.append(at)
            at = next_of(steps[at])
        if at is not None and at in trail:
            cycle = trail[trail.index(at) :]
            on_walk = [sid for sid in cycle if sid in walked]
            entry = min(on_walk, key=walked.__getitem__) if on_walk else min(cycle)
            first = cycle.index(entry)
            cycles.append(cycle[first:] + cycle[:first])
        seen.update(trail)
    return cycles
