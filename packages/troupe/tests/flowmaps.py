"""A flow's steps as a map, from the steps in the order they run (flow-steps-map design D1).

Most tests care about the order a flow's steps run in, not their ids: ``as_map`` takes the steps in
that order, each an actor's step (``actor``, or ``performer``) or a tool's, and builds the map form
config holds: each step by its id (its ``id``, or else its actor's or tool's name, with ``-2``,
``-3`` after a name already taken), its ``next`` the step after it, and ``start`` the first.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any


def ids_of(steps: Sequence[Mapping[str, Any]]) -> list[str]:
    """Each step's id, in order, as ``as_map`` names them."""
    ids: list[str] = []
    for step in steps:
        base = str(step.get("id") or step.get("actor") or step.get("performer") or step["tool"])
        name, count = base, 1
        while name in ids:
            count += 1
            name = f"{base}-{count}"
        ids.append(name)
    return ids


def as_map(steps: Sequence[Mapping[str, Any]], **flow: Any) -> dict[str, Any]:  # noqa: ANN401
    """The flow with ``steps`` run in this order, and the rest of ``flow`` (its inputs) as given."""
    ids = ids_of(steps)
    mapped: dict[str, Any] = {}
    for at, (sid, step) in enumerate(zip(ids, steps, strict=True)):
        shaped = {key: value for key, value in step.items() if key not in ("id", "actor")}
        if "actor" in step:
            shaped = {"performer": step["actor"], **shaped}
        if at + 1 < len(ids):
            shaped["next"] = ids[at + 1]
        mapped[sid] = shaped
    return {**flow, "start": ids[0], "steps": mapped} if ids else {**flow, "steps": mapped}


def recorded(steps: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """``start`` and ``steps`` as ``Performance.Started`` records them for ``steps`` run in this
    order, each ``{actor | performer: name}`` or ``{tool: name}`` with anything else it records
    (its approvers): by id, each with its ``next`` and where its exits go (flow-steps-map D5)."""
    ids = ids_of(steps)
    mapped: dict[str, Any] = {}
    for at, (sid, step) in enumerate(zip(ids, steps, strict=True)):
        shaped = {key: value for key, value in step.items() if key not in ("id", "actor")}
        if "actor" in step:
            shaped = {"performer": step["actor"], **shaped}
        following = ids[at + 1] if at + 1 < len(ids) else None
        if following is not None:
            shaped["next"] = following
        ends = {"ends": "failed"}
        done = {"step": following} if following is not None else {"lands": True}
        shaped["exits"] = {"done": done, "failed": ends, "timeout": ends}
        mapped[sid] = shaped
    return {"start": ids[0], "steps": mapped}
