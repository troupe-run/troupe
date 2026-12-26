"""What status and logs say of a person's step: the step it waits at, with what it's told, and
who a followed step's start names (person-steps design D7). Split from ``queries``, to keep it
small enough to review in one read."""

import dataclasses
from typing import Any

from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.events import EventStore
from troupe.core.runs.backends import Backends
from troupe.core.runs.projections import RunView

__all__ = ["started_as", "step_cue", "told_steps"]


def told_steps(
    store: EventStore,
    runs: dict[str, RunView],
    session: Session,
    backends: Backends,
    who: Any,  # noqa: ANN401 - holding.Reader, imported where it's used
    performance: str,
) -> list[m.OpenStep]:
    """The person's step ``performance`` waits at, if any, with what the step is told read back
    from the artifact its start stored (person-steps design D7)."""
    from troupe.core.runs.questions import open_steps

    found = [
        step
        for step in open_steps(store, runs, session.theatre, session.clock(), who)
        if step.performance == performance
    ]
    if not found:
        return []
    ref = (runs[found[0].run].started or {}).get("direction")
    if not ref:
        return found
    told = backends.artifact_store(session).read(str(ref)).decode("utf-8")
    return [dataclasses.replace(found[0], told=told or None)]


def started_as(view: RunView) -> dict[str, Any]:
    """Who a step's start names as logs follow it: a tool's step its tool, a person's step the
    role whose holders do it, with its worktree and branch (person-steps design D7), and an
    actor's its actor."""
    started = view.started or {}
    if view.tool is not None:
        return {"tool": view.name}
    person = view.person
    if person is not None:
        workspace = started.get("workspace") or {}
        return {
            "role": str(person["role"]),
            "worktree": str(workspace["path"]),
            "branch": str(workspace["branch"]),
        }
    return {"actor": str(started.get("actor"))}


def step_cue(at: dict[str, Any], recorded: dict[str, Any], latest: RunView) -> dict[str, Any]:
    """A person's step's open cue, as status lists it: its step, its role and deadline as its pause
    recorded them, and where the person works (person-steps design D7)."""
    workspace = (latest.started or {}).get("workspace") or {}
    return {**at, **recorded, "branch": workspace["branch"], "worktree": workspace["path"]}
