"""The performance aggregate (spec: performances; performances design D1 to D3).

A performance is one run of your process: every ``troupe perform`` records one, and each of its
steps is a run (troupe.core.runs.aggregate). It is its own stream, keyed by a UUID perform mints
beside the run id. Its events:

- ``Performance.Started``: recorded in the same batch as its first run's start, so neither is
  ever recorded without the other. It holds what was performed (``{kind: actor, name}``; flows add
  their own kind), its first step (``start``) and its steps by id (each step's performer or tool,
  its ``next``, where each of its exits goes, and its approvers with where they came from when the
  performer works in a worktree; flow-steps-map design D5), the direction's artifact reference,
  the config version, and its inputs as typed values (empty when it has none; step-references
  D5). One an older troupe recorded has a list of steps in order and no ``start`` (design D8).
- ``Performance.Ended``: once nothing more will happen in it, with its outcome: ``completed``,
  ``failed``, ``timed-out``, ``stopped`` (both from a step's exit, holding its work; step-exits
  design D7), ``rejected`` or ``cancelled``. It is recorded in the same batch as the event that
  settles the performance: the run's end, troupe's acceptance, a person's answer at the gate, or a
  person's accept or discard of a run whose perform stopped before the performance ended. A
  performance whose work waits at a gate, or whose perform stopped without an end, has none until
  then.

Every event of a performance, and of its runs, names it in its lineage (spec: lineage). A second
end is a fault (a bug or a replay), never retried. The topics are these classes' import paths, so
this module isn't moved without registering the old topics with the library.
"""

from collections.abc import Mapping, Sequence
from typing import Any, Literal
from uuid import UUID

from eventsourcing.domain import Aggregate, event

from troupe.core.errors import TroupeError

Outcome = Literal["completed", "failed", "timed-out", "stopped", "rejected", "cancelled"]
OUTCOMES: tuple[Outcome, ...] = (
    "completed",
    "failed",
    "timed-out",
    "stopped",
    "rejected",
    "cancelled",
)


def outcome_of(run_outcome: str | None, changes: dict[str, Any] | None = None) -> Outcome:
    """A performance's outcome from its run's, for a run that ended with no gate to follow:
    ``succeeded`` is ``completed``, ``cancelled`` is ``cancelled``, and every other is ``failed``
    (performances design D3). A run that succeeded but whose changes couldn't be captured is
    ``failed`` too: its work can never reach its gate, and only a discard settles it (owner,
    2026-11-28, troupe#545)."""
    if run_outcome == "succeeded":
        uncaptured = changes is not None and "error" in changes
        return "failed" if uncaptured else "completed"
    if run_outcome == "cancelled":
        return "cancelled"
    return "failed"


def path_of(
    start: str | None, steps: Mapping[str, Any] | Sequence[Any]
) -> list[tuple[str, Mapping[str, Any]]]:
    """A performance's recorded steps in the order they can run, each with its id: from
    ``start``, each step and then the steps its exits go on to, its ``done`` exit's first
    (flow-steps-map design D5; step-exits design D11, whose start records each step's exits and no
    ``next``). A step runs at most once, so this is every step reached from ``start``. A start of
    flow-steps-map's records ``next`` too, which it follows; a list an older troupe recorded is
    already in order, its steps named by their id or actor (design D8)."""
    if not isinstance(steps, Mapping):
        return [
            (str(step.get("id") or step.get("actor") or at), step)
            for at, step in enumerate(steps, start=1)
        ]
    ordered: list[tuple[str, Mapping[str, Any]]] = []
    seen: set[str] = set()
    pending = [start if start is not None else next(iter(steps), None)]
    while pending:
        at = pending.pop()
        if at is None or at not in steps or at in seen:
            continue
        seen.add(at)
        step = steps[at]
        ordered.append((at, step))
        pending.extend(reversed(_goes_on_to(step)))
    return ordered


def _goes_on_to(step: Mapping[str, Any]) -> list[str]:
    """The steps a recorded step's exits go on to, its ``done`` exit's first."""
    following = step.get("next")
    if isinstance(following, str):
        return [following]
    exits = step.get("exits")
    if not isinstance(exits, Mapping):
        return []
    named = sorted(exits, key=lambda name: name != "done")
    routes = [exits[name] for name in named]
    return [
        str(route["step"])
        for route in routes
        if isinstance(route, Mapping) and isinstance(route.get("step"), str)
    ]


def landing_of(start: str | None, steps: Mapping[str, Any] | Sequence[Any]) -> int | None:
    """A performance's landing step's place on its path: its last performer's step, whose gate
    lands the work; None when it has none (pause-and-resume D13)."""
    places = [
        at
        for at, (_, step) in enumerate(path_of(start, steps), start=1)
        if "performer" in step or "actor" in step
    ]
    return places[-1] if places else None


def _out_of_sequence(performance_id: str, problem: str) -> TroupeError:
    return TroupeError(
        "performance.out-of-sequence",
        problem=f"Performance {performance_id}: {problem}",
        fix="This is a fault in troupe, or a replay of events already recorded: nothing was "
        "written for it. Report it, with the performance id, at "
        "https://github.com/troupe-run/troupe/issues",
        details={"performance": performance_id},
    )


class Performance(Aggregate):
    """One performance, from its start to its end."""

    @staticmethod
    def create_id(performance_id: str) -> UUID:
        return UUID(performance_id)

    @event("Started")
    def __init__(
        self,
        performance_id: str,
        performed: dict[str, Any],
        steps: dict[str, Any] | list[dict[str, Any]],
        direction: str,
        config: list[str],
        inputs: dict[str, Any],
        timeout: float | None = None,
        start: str | None = None,
    ) -> None:
        self.performance_id = performance_id
        self.start = start
        """Its first step's id; None for one an older troupe recorded (flow-steps-map D8)."""
        self.timeout = timeout
        """perform's ``--timeout``, in seconds, which every actor step takes, including the steps
        approve or resume carries on (run-limits design D4); None when it wasn't given."""
        self.performed = performed
        self.steps = steps
        self.path = path_of(start, steps)
        """Its steps in the order they run, each with its id."""
        self.direction = direction
        self.config = config
        self.inputs = inputs
        self.outcome: Outcome | None = None

    def end(self, outcome: Outcome) -> None:
        """Record the performance's end with ``outcome``. Refused if it has ended already."""
        if self.outcome is not None:
            raise _out_of_sequence(
                self.performance_id, f"its end is already recorded ({self.outcome})."
            )
        self._ended(outcome=outcome)

    @event("Ended")
    def _ended(self, outcome: Outcome) -> None:
        self.outcome = outcome


STARTED = "troupe.core.runs.performance:Performance.Started"
ENDED = "troupe.core.runs.performance:Performance.Ended"
TOPICS = (STARTED, ENDED)
"""Every topic a performance records."""
