"""The approvals the event that lands a performance's work lists: every exit on its path, in the
order its runs ran, each numbered by its visit of its step, before troupe's landing entry (spec:
lineage, "The landing lists every exit on its path"; step-exits design D12; remove-gates design
D6; step-loops design D8).

Each exit is read from its run's ``Run.Exited``: the step, the exit, and who chose it and when, as
that event's lineage recorded them. A role's step's exit names its role, with holder: true; an ask
step's exit, chosen by a person's answer, names the role they answered as and whether they held it,
as the answer recorded them. troupe's landing
entry isn't here: the emit that lands the work adds it after these, as its ``approved_as``.
"""

from collections.abc import Iterable
from typing import Any

from troupe.core.events.lineage import ExitApproval
from troupe.core.runs import visits
from troupe.core.runs.projections import RunView


def _role(run: RunView) -> str | None:
    role = (run.exited or {}).get("role")
    return role if isinstance(role, str) else None


def landing_approvals(runs: Iterable[RunView]) -> tuple[ExitApproval, ...]:
    """The exits on the path of a performance's work, one for each of ``runs`` that took one, in
    the order they ran, each with its visit of its step, counted from ``runs`` (step-loops design
    D8); a run an older troupe recorded, with no ``Run.Exited``, names none."""
    every = list(runs)
    starts = [run.started for run in every]
    taken = [run for run in every if run.exited is not None and run.exited_by is not None]
    return tuple(
        ExitApproval(
            step=str((run.started or {}).get("step")),
            visit=visits.visit_of(run.started, starts),
            exit=str((run.exited or {})["exit"]),
            actor=dict(run.exited_by or {}),
            at=str(run.exited_at),
            **_held_as(run),
        )
        for run in sorted(taken, key=lambda run: int((run.started or {}).get("seq") or 0))
        if (run.started or {}).get("step")
    )


def _held_as(run: RunView) -> dict[str, Any]:
    """A role's step's exit is in its role, and whether whoever took it holds the role, as its
    ``Run.Exited`` recorded: its agent, or troupe, always does (agent-roles design D2); a person
    who did a person's step with --override doesn't (person-steps design D2, D15). Any other
    step's, the role its answer recorded, if any."""
    role = _role(run)
    if role is None:
        return _answered_as(run)
    return {"role": role, "holder": bool((run.exited or {}).get("holder", True))}


def _answered_as(run: RunView) -> dict[str, Any]:
    """The role a person answered ``run``'s question as, and whether they held it, when its exit
    is that answer's; nothing for any other exit, or troupe's own answer, which holds no role
    (role-holders design D5)."""
    answered = (run.pause or {}).get("answered") or {}
    if "holder" not in answered or run.exited_by != answered.get("by"):
        return {}
    return {"role": str(answered["role"]), "holder": bool(answered["holder"])}
