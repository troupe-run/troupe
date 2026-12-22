"""The approvals the event that lands a performance's work lists: every exit on its path, in the
order its runs ran, before the gate's approval (spec: lineage, "The landing lists every exit on its
path"; step-exits design D12).

Each exit is read from its run's ``Run.Exited``: the step, the exit, and who chose it and when, as
that event's lineage recorded them. The gate's own approval isn't here: the emit that lands the
work adds it after these, as its ``approved_as``.
"""

from collections.abc import Iterable

from troupe.core.events.lineage import ExitApproval
from troupe.core.runs.projections import RunView


def landing_approvals(runs: Iterable[RunView]) -> tuple[ExitApproval, ...]:
    """The exits on the path of a performance's work, one for each of ``runs`` that took one, in
    the order they ran. A step runs at most once in this slice, so each is its step's visit 1; a
    run an older troupe recorded, with no ``Run.Exited``, names none."""
    taken = [run for run in runs if run.exited is not None and run.exited_by is not None]
    return tuple(
        ExitApproval(
            step=str((run.started or {}).get("step")),
            visit=1,
            exit=str((run.exited or {})["exit"]),
            actor=dict(run.exited_by or {}),
            at=str(run.exited_at),
        )
        for run in sorted(taken, key=lambda run: int((run.started or {}).get("seq") or 0))
        if (run.started or {}).get("step")
    )
