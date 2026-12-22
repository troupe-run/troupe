"""Which step a run is, as its ``Run.Started`` records it (flow-steps-map design D5).

A run names its step by id (``step``) and its place in the order its performance's runs started
(``seq``, from 1). Positions in a performance are by ``seq``: with one ``next`` per step and no
cycles, a step runs at most once, so its ``seq`` is its place on the path from ``start``. A run an
older troupe recorded has an integer ``step`` and no ``seq``: its ``step`` is its place, and it
has no id (design D8).
"""

from __future__ import annotations

from collections.abc import Mapping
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
