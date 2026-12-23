"""A flow's steps as a graph: its ``start``, and each step's exits, each routed by ``next`` to a
step or a built-in end (spec: flows, "A flow of several steps names its first with start", "A
step's next names the step its done exit goes on to", "Every step is reached from start, and every
loop has a way out"; flow-steps-map design D1, D11; step-exits design D1; step-loops design D4).

``exits_of`` is the one reader of a step's ``next``: config's checks, references and the plan read
a step's exits and their routes from it. ``order`` lists the steps reached from ``start``, each
after the steps that route to it but for an exit that loops back; ``dominates`` and ``reaches_by``
answer what a reference needs to know of the paths between two steps. ``graph_problems`` names
what breaks the graph, each problem at the path it's about, with every path that could mend it in
``related``, so a merge that breaks it from either side is a conflict.
"""

import json
from collections.abc import Mapping, Sequence
from typing import Any

from troupe.core.config.kinds import Problem
from troupe.core.config.names import DISCARD, LAND, STOP
from troupe.core.config_paths import shown

START = "start"
STEPS = "steps"
NEXT = "next"

DONE = "done"
FAILED = "failed"
TIMEOUT = "timeout"
TROUPES = (FAILED, TIMEOUT)
"""The exits every step has, which troupe takes for it: unrouted, they end the performance."""
ENDS = (LAND, DISCARD, STOP)
"""The built-in ends an exit can route to (spec: flows, "A flow ends at one of three built-in
ends")."""

type Route = str | None
"""Where an exit goes: a step's id, a built-in end (``land``, ``discard`` or ``stop``), or None for
``failed`` or ``timeout`` with nothing routed, which ends the performance ``failed`` or
``timed-out``."""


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


def written(step: Mapping[str, Any]) -> dict[str, str]:
    """A step's exits as its ``next`` writes them, each to its route: ``next: review`` is
    ``{done: review}``; a map is taken as written, leaving out any route that isn't a string."""
    found = step.get(NEXT)
    if isinstance(found, str):
        return {DONE: found}
    if isinstance(found, Mapping):
        return {str(k): v for k, v in found.items() if isinstance(v, str)}
    return {}


def exits_of(step: Mapping[str, Any]) -> dict[str, Route]:
    """Every exit a step can take, in the order it's written, each with its route: the exits its
    ``next`` names; ``done``, which lands, when it names none but ``failed`` and ``timeout``; then
    ``failed`` and ``timeout``, None when nothing routes them."""
    named = written(step)
    exits: dict[str, Route] = {k: v for k, v in named.items() if k not in TROUPES}
    if not exits:
        exits[DONE] = LAND
    for troupes in TROUPES:
        exits[troupes] = named.get(troupes)
    return exits


def choosable(step: Mapping[str, Any]) -> list[str]:
    """The exits a step's run can choose, in the order written: every exit but ``failed`` and
    ``timeout``. More than one, and its agent chooses with Finish (step-exits design D3)."""
    return [exit_ for exit_ in exits_of(step) if exit_ not in TROUPES]


def edges(
    step: Mapping[str, Any], steps: Mapping[str, Any], *, chosen: bool = False
) -> list[tuple[str, str]]:
    """Each exit of a step that goes on to one of ``steps``, with the step it goes to; with
    ``chosen``, only the exits its run can choose, not ``failed`` and ``timeout``."""
    return [
        (exit_, to)
        for exit_, to in exits_of(step).items()
        if to is not None and to in steps and not (chosen and exit_ in TROUPES)
    ]


def edge_name(sid: str, exit_: str, to: str) -> str:
    """An edge as a problem names it: ``write → review``, or ``review → (amend) write`` for an exit
    other than ``done``."""
    return f"{sid} → {to}" if exit_ == DONE else f"{sid} → ({exit_}) {to}"


def _next_path(
    base: tuple[str, ...], sid: str, step: Mapping[str, Any], exit_: str
) -> tuple[str, ...]:
    """Where an exit is set: the step's ``next`` for a single step id, else its key in the map."""
    at = (*base, STEPS, sid, NEXT)
    return at if isinstance(step.get(NEXT), str) else (*at, exit_)


def reached(flow: Mapping[str, Any]) -> set[str]:
    """Every step reached from ``start`` by following exits."""
    steps = _steps(flow)
    begin = start_of(flow)
    if begin is None or begin not in steps:
        return set()
    seen = {begin}
    todo = [begin]
    while todo:
        for _, to in edges(steps[todo.pop()], steps):
            if to not in seen:
                seen.add(to)
                todo.append(to)
    return seen


def order(flow: Mapping[str, Any]) -> list[str]:
    """The steps reached from ``start``, each after every step that routes to it, ties in the
    order exits are written, an exit that loops back to a step already met left out: the order a
    rehearsal shows them in (step-loops design D4)."""
    steps = _steps(flow)
    begin = start_of(flow)
    if begin is None or begin not in steps:
        return []
    done: list[str] = []
    marks: dict[str, bool] = {}

    def visit(sid: str) -> None:
        if sid in marks:
            return
        marks[sid] = False
        for _, to in edges(steps[sid], steps):
            visit(to)
        marks[sid] = True
        done.append(sid)

    visit(begin)
    return list(reversed(done))


def dominates(flow: Mapping[str, Any], earlier: str, later: str) -> bool:
    """Whether every path from ``start`` to ``later`` passes ``earlier`` first, ``earlier`` not
    being ``later``: what a step reference needs (step-exits design D6)."""
    steps = _steps(flow)
    begin = start_of(flow)
    if earlier == later or begin is None or begin == later or later not in reached(flow):
        return False
    if begin == earlier:
        return True
    seen = {begin}
    todo = [begin]
    while todo:
        for _, to in edges(steps[todo.pop()], steps):
            if to == later:
                return False
            if to != earlier and to not in seen:
                seen.add(to)
                todo.append(to)
    return True


def reaches_by(flow: Mapping[str, Any], earlier: str, later: str, exits: Sequence[str]) -> bool:
    """Whether ``earlier`` reaches ``later`` leaving by one of ``exits``."""
    steps = _steps(flow)
    if earlier not in steps:
        return False
    for exit_, to in edges(steps[earlier], steps):
        if exit_ not in exits:
            continue
        if to == later:
            return True
        seen = {to}
        todo = [to]
        while todo:
            for _, onward in edges(steps[todo.pop()], steps):
                if onward == later:
                    return True
                if onward not in seen:
                    seen.add(onward)
                    todo.append(onward)
    return False


def graph_problems(base: tuple[str, ...], flow: Mapping[str, Any]) -> list[Problem]:
    """Every way the flow at ``base`` breaks its graph: a missing ``start`` in a flow of several
    steps, a ``start`` or an exit naming no step or end, a step nothing reaches from ``start``, and
    a loop with no way out (step-loops design D4). The flow has passed its schema and its shape
    rules."""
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
        step = steps[sid]
        for exit_, to in written(step).items():
            if to in steps or to in ENDS:
                continue
            at = _next_path(base, sid, step, exit_)
            found.append(
                Problem(
                    at,
                    f"step {sid}'s {_exit_said(step, exit_)} names {to}, which isn't one of the "
                    f"flow's steps or a built-in end: the edge {edge_name(sid, exit_, to)} goes "
                    f"nowhere (its steps: {listed}; the ends: {', '.join(ENDS)})",
                    f"Set {shown(at)} to one of its steps or ends, or unset it to land the work "
                    "after it."
                    if exit_ == DONE
                    else f"Set {shown(at)} to one of its steps or ends.",
                )
            )
    found.extend(_trapped_problems(base, flow, steps))
    begin = start_of(flow)
    if begin is None or begin not in steps:
        return found
    seen = reached(flow)
    for sid in sorted(steps):
        if sid in seen:
            continue
        found.append(
            Problem(
                (*base, STEPS, sid),
                f"nothing reaches step {sid} from start: {begin} (the steps it reaches: "
                f"{', '.join(order(flow))})",
                f"Route a step's exit to {sid}, or unset {shown((*base, STEPS, sid))}.",
                related=((*base, START), *nexts),
            )
        )
    return found


def _trapped_problems(
    base: tuple[str, ...], flow: Mapping[str, Any], steps: Mapping[str, Mapping[str, Any]]
) -> list[Problem]:
    """A problem for each loop in the flow at ``base`` with no way out (step-loops design D4)."""
    found: list[Problem] = []
    cycles = _cycles(steps, start_of(flow), chosen=True)
    for loop in trapped(flow):
        cycle = next(c for c in cycles if {sid for sid, _ in c} <= loop)
        last, exit_ = cycle[-1]
        closing = _next_path(base, last, steps[last], exit_)
        shown_cycle = cycle[0][0] + "".join(
            f" → ({e}) {to}" if e != DONE else f" → {to}"
            for (_, e), to in zip(cycle, [*(sid for sid, _ in cycle[1:]), cycle[0][0]], strict=True)
        )
        named = [sid for sid in _walk(steps, start_of(flow)) if sid in loop] + sorted(
            loop - set(_walk(steps, start_of(flow)))
        )
        which = f"step {named[0]} loops" if len(named) == 1 else f"steps {_and(named)} loop"
        they = "it" if len(named) == 1 else "they"
        found.append(
            Problem(
                closing,
                f"{which} with no way out, {shown_cycle}: every exit {they} can choose leads "
                "back into the loop, so the performance would never end. A loop needs an exit, "
                f"other than {FAILED} and {TIMEOUT}, that leads out of it, to another step or to "
                "an end such as land",
                _way_out_fix(base, last, steps[last]),
                related=tuple(
                    _next_path(base, sid, steps[sid], e)
                    for sid in sorted(loop)
                    for e, to in edges(steps[sid], steps, chosen=True)
                    if to in loop
                ),
            )
        )
    return found


def trapped(flow: Mapping[str, Any]) -> list[frozenset[str]]:
    """Each loop no chosen exit leaves (spec: flows, "Every step is reached from start, and every
    loop has a way out"; step-loops design D4): a set of steps that all reach each other by the
    exits their runs choose, two or more or one routing to itself, none of whose chosen exits leads
    to a step outside it or to an end. A flow has none exactly when every step can reach an end by
    chosen exits alone. In the order a walk from ``start`` meets them."""
    steps = _steps(flow)
    found: list[frozenset[str]] = []
    for part in _strongly_connected(steps, start_of(flow)):
        if len(part) == 1:
            [only] = part
            if only not in {to for _, to in edges(steps[only], steps, chosen=True)}:
                continue
        leaves = any(
            to is not None and to not in part
            for sid in part
            for exit_, to in exits_of(steps[sid]).items()
            if exit_ not in TROUPES
        )
        if not leaves:
            found.append(frozenset(part))
    return found


def _strongly_connected(
    steps: Mapping[str, Mapping[str, Any]], start: str | None
) -> list[set[str]]:
    """The flow's steps in sets that all reach each other (Tarjan's), each set once, ordered by
    where a walk from ``start`` first meets it, then the steps it doesn't meet by id. Only the exits
    a run chooses join them: ``failed`` and ``timeout`` are no way round a loop."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on: set[str] = set()
    parts: list[set[str]] = []

    def visit(sid: str) -> None:
        index[sid] = low[sid] = len(index)
        stack.append(sid)
        on.add(sid)
        for _, to in edges(steps[sid], steps, chosen=True):
            if to not in index:
                visit(to)
                low[sid] = min(low[sid], low[to])
            elif to in on:
                low[sid] = min(low[sid], index[to])
        if low[sid] == index[sid]:
            part: set[str] = set()
            while True:
                top = stack.pop()
                on.discard(top)
                part.add(top)
                if top == sid:
                    break
            parts.append(part)

    walk = _walk(steps, start)
    for sid in [*walk, *sorted(set(steps) - set(walk))]:
        if sid not in index:
            visit(sid)
    rank = {sid: at for at, sid in enumerate([*walk, *sorted(set(steps) - set(walk))])}
    return sorted(parts, key=lambda part: min(rank[sid] for sid in part))


def _way_out_fix(base: tuple[str, ...], sid: str, step: Mapping[str, Any]) -> str:
    """The fix for a loop with no way out, as the full command that gives ``sid`` one: its ``next``
    with an exit that lands added, ``{"approve": "land", "amend": "write"}`` for ``next: write``,
    its ``done`` named as a choice beside the way out."""
    named = written(step)
    if isinstance(step.get(NEXT), str):
        named = {"amend": named[DONE]}
    way = "approve" if "approve" not in named else "leave"
    value = json.dumps({way: LAND, **named})
    return (
        f"Give one of the loop's steps an exit that leaves it. For example, let {sid} choose "
        f"{way} to land the work: troupe config set '{shown((*base, STEPS, sid, NEXT))}={value}'"
    )


def _and(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _exit_said(step: Mapping[str, Any], exit_: str) -> str:
    return "next" if isinstance(step.get(NEXT), str) else f"exit {exit_}"


def _cycles(
    steps: Mapping[str, Mapping[str, Any]], start: str | None, *, chosen: bool = False
) -> list[list[tuple[str, str]]]:
    """Each cycle of exits among ``steps``, once, as its steps each with the exit that leaves it
    for the next: from the step a walk from ``start`` enters it at, as a person reads the flow
    (spec: flows, "A cycle"), else from its smallest id. Two cycles through the same steps are
    one."""
    rank: dict[str, int] = {}
    for sid in _walk(steps, start):
        rank.setdefault(sid, len(rank))
    found: list[list[tuple[str, str]]] = []
    seen_sets: set[frozenset[str]] = set()
    done: set[str] = set()

    def visit(sid: str, trail: list[tuple[str, str]], on: dict[str, int]) -> None:
        on[sid] = len(trail)
        for exit_, to in edges(steps[sid], steps, chosen=chosen):
            trail.append((sid, exit_))
            if to in on:
                cycle = trail[on[to] :]
                key = frozenset(s for s, _ in cycle)
                if key not in seen_sets:
                    seen_sets.add(key)
                    found.append(_rotated(cycle, rank))
            elif to not in done:
                visit(to, trail, on)
            trail.pop()
        del on[sid]
        done.add(sid)

    for begin in [*(s for s in rank), *sorted(set(steps) - set(rank))]:
        if begin not in done:
            visit(begin, [], {})
    return found


def _walk(steps: Mapping[str, Mapping[str, Any]], start: str | None) -> list[str]:
    """The steps a walk from ``start`` meets, depth first, in the order exits are written."""
    if start is None or start not in steps:
        return []
    met: list[str] = []
    todo = [start]
    while todo:
        sid = todo.pop()
        if sid in met:
            continue
        met.append(sid)
        todo.extend(reversed([to for _, to in edges(steps[sid], steps)]))
    return met


def _rotated(cycle: list[tuple[str, str]], rank: Mapping[str, int]) -> list[tuple[str, str]]:
    on_walk = [i for i, (sid, _) in enumerate(cycle) if sid in rank]
    if on_walk:
        first = min(on_walk, key=lambda i: rank[cycle[i][0]])
    else:
        first = min(range(len(cycle)), key=lambda i: cycle[i][0])
    return cycle[first:] + cycle[:first]
