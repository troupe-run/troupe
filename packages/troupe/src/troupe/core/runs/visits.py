"""Which step a run is, as its ``Run.Started`` records it (flow-steps-map design D5).

A run names its step by id (``step``) and its place in the order its performance's runs started
(``seq``, from 1). A step may run more than once round a loop: each run is a visit of it, counted
from its runs' ``seq`` (step-loops design D6). A run an older troupe recorded has an integer
``step`` and no ``seq``: its ``step`` is its place, and it has no id (design D8).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any


def seq_of(started: Mapping[str, Any] | None) -> int:
    """The run's place in its performance's order of runs, from 1."""
    recorded = started or {}
    seq = recorded.get("seq")
    if isinstance(seq, int):
        return seq
    old = recorded.get("step")
    return old if isinstance(old, int) and not isinstance(old, bool) else 1


def step_id_of(started: Mapping[str, Any] | None) -> str | None:
    """The run's step id; None for a run an older troupe recorded, which named its step by its
    number."""
    step = (started or {}).get("step")
    return step if isinstance(step, str) else None


def step_name(started: Mapping[str, Any] | None) -> str:
    """The run's step id; for a run an older troupe recorded, which has none, its actor's or tool's
    name, which is a name as an id is (design D8)."""
    recorded = started or {}
    named = step_id_of(recorded)
    if named is not None:
        return named
    tool = recorded.get("tool")
    return str(tool.get("name") if isinstance(tool, Mapping) else recorded.get("actor"))


def step_at(started: Mapping[str, Any] | None) -> dict[str, Any]:
    """The run's step as messages name it: its id and its ``seq``."""
    return {"step": step_name(started), "seq": seq_of(started)}


def recorded_by_older(started: Mapping[str, Any] | None) -> bool:
    """The run's start was recorded by an older troupe: its ``step`` is a number (design D8)."""
    return "seq" not in (started or {})


def visit_of(started: Mapping[str, Any] | None, runs: Iterable[Mapping[str, Any] | None]) -> int:
    """The run's visit of its step, from 1: how many of its performance's runs, ``runs`` (their
    ``Run.Started``, its own among them), are of the same step with a ``seq`` no greater than its
    own (spec: step-visits, "Each run of a step is a visit, numbered from 1"; step-loops design D6).
    Counted, not recorded: it follows from ``step`` and ``seq``, which every run records."""
    step, seq = step_name(started), seq_of(started)
    return sum(1 for other in runs if step_name(other) == step and seq_of(other) <= seq) or 1


def visits_had(runs: Iterable[Mapping[str, Any] | None]) -> dict[str, int]:
    """How many runs each step has had, by step id, from its performance's runs' starts."""
    had: dict[str, int] = {}
    for started in runs:
        name = step_id_of(started)
        if name is not None:
            had[name] = had.get(name, 0) + 1
    return had


def named(step: str, visit: int) -> str:
    """A step as status, logs and perform's lines name it: ``write``, or ``write (visit 2)`` from
    its second visit (spec: flows, "Perform names each step as it starts")."""
    return step if visit <= 1 else f"{step} (visit {visit})"
