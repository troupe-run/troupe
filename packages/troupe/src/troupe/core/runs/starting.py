"""A step's run starting, decided like any command (#591; flow-steps-map design D12): the
start's emits, the performance's start with its first run's, and the config version the batch
requires, from a pure decider; checked by the store before any effect (the worktree), and by a
rehearsal, which records nothing. The clone-local facts a start needs (the performance's lease,
its home) are held before it's decided, as for every other command."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from troupe.core.events import Command, EventStore
from troupe.core.events.decider import Allowed, Emit
from troupe.core.runs.aggregate import Run
from troupe.core.runs.performance import Performance


@dataclass(frozen=True)
class Start:
    """A run's start, ``run``'s ``Run.Started`` arguments, and its performance's
    (``Performance.Started``'s) when it's the performance's first run; ``config``, the config
    version both record."""

    run: Mapping[str, Any]
    config: tuple[str, ...]
    began: Mapping[str, Any] | None = None


def decide_start(start: Start) -> Allowed:
    """What a run's start records, in one batch: the performance's start first when this is its
    first run, then the run's; the batch requires the config version they name, so a person's
    drop of an abandoned edit since the sync refuses it (abandoned-edits design D4), and neither
    start is recorded without the other (performances design D2)."""
    emits: list[Emit] = []
    if start.began is not None:
        performance = UUID(start.began["performance_id"])
        emits.append(Emit(performance, "__init__", dict(start.began), new=Performance))
    emits.append(Emit(UUID(start.run["run_id"]), "__init__", dict(start.run), new=Run))
    return Allowed(emits=tuple(emits), requires=start.config)


def check_start(store: EventStore, command: Command, start: Start) -> None:
    """Refuse, recording nothing, what the store would refuse of ``start``'s batch: what a
    rehearsal checks (D12)."""
    from troupe.core.runs.handling import recordable

    decided = decide_start(start)
    recordable(store, decided.emits, command, decided.requires)


def record_start(store: EventStore, command: Command, start: Start) -> None:
    """Record ``start``, as decided, once the store's check of its batch passes."""
    from troupe.core.runs.handling import record, recordable

    decided = decide_start(start)
    checked = recordable(store, decided.emits, command, decided.requires)
    record(store, decided.emits, {}, command, checked=checked, requires=decided.requires)
