"""The exit a step's run took, from how it ended (flow-steps-map design D4; step-exits design D4).

Every run that ends on its own records ``Run.Exited`` in the same batch as its ``Run.Ended``: a run
that succeeded exits by its step's single exit, or by the one its agent chose with Finish or an
answer chose, ``failed`` when it chose none of several; one whose time ran out, or whose question's
or wait-for's deadline failed the step, exits ``timeout``; any other end exits ``failed``, with its
error's code or its outcome as the reason. A cancelled run took no exit, and records none.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from troupe.core.runs.visit_limits import VISIT_LIMIT, VisitStop

Exit = str
"""An exit's name: ``done``, ``failed``, ``timeout``, or one a step's ``next`` names."""

DONE, FAILED, TIMEOUT = "done", "failed", "timeout"
NOT_CHOSEN = "exit-not-chosen"
"""The reason a run of several exits that ended without choosing one exits ``failed`` (D4)."""


@dataclass(frozen=True)
class Exited:
    """The exit a run took and why: Finish's or an answer's reason for one chosen, the error's
    code or the outcome for ``failed``; ``stop`` when the step its exit routed to was past its
    visit limit, and it exits ``failed`` instead (step-loops design D2)."""

    exit: Exit
    reason: str | None = None
    stop: VisitStop | None = None

    def to_data(self) -> dict[str, Any]:
        return {
            "exit": self.exit,
            **({"reason": self.reason} if self.reason else {}),
            **({"visitLimit": self.stop.to_data()} if self.stop is not None else {}),
        }


def limited(exited: Exited, stop: VisitStop | None) -> Exited:
    """The exit recorded when ``exited``'s route met ``stop``: ``failed``, reason ``visit-limit``,
    naming it; else ``exited`` unchanged (step-loops design D2)."""
    if stop is None:
        return exited
    return Exited(FAILED, VISIT_LIMIT, stop)


def chosen_in(outcome: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The exit a run's end says its agent chose with Finish: ``result.exit``, as
    ``{exit, reason}``."""
    result = outcome.get("result")
    chosen = result.get("exit") if isinstance(result, Mapping) else None
    return chosen if isinstance(chosen, Mapping) and isinstance(chosen.get("exit"), str) else None


def exit_of(
    outcome: Mapping[str, Any],
    *,
    choosable: Sequence[str] = (DONE,),
    chosen: Mapping[str, Any] | None = None,
    deadline_failed: bool = False,
) -> Exited | None:
    """The exit a run's end took (step-exits design D4): None for a cancelled run. ``choosable``:
    the exits its step's run can choose, in order; ``chosen``: the one chosen, ``{exit, reason}``,
    by an answer, else by its agent's Finish in ``result.exit``. ``deadline_failed``: its
    question's or wait-for's deadline passed and failed the step (question-timeouts design D8).

    A success at a step of one choosable exit takes it; of several, the one chosen, or ``failed``
    with ``exit-not-chosen`` when none was."""
    kind = outcome.get("outcome")
    if kind == "cancelled":
        return None
    if kind == "succeeded":
        picked = chosen if chosen is not None else chosen_in(outcome)
        reason = picked.get("reason") if picked is not None else None
        said = reason if isinstance(reason, str) and reason else None
        if len(choosable) == 1:
            return Exited(choosable[0], said)
        if picked is not None and picked.get("exit") in choosable:
            return Exited(str(picked["exit"]), said)
        return Exited(FAILED, NOT_CHOSEN)
    if kind == "timed-out" or (deadline_failed and kind == "failed"):
        return Exited(TIMEOUT)
    error = outcome.get("error")
    code = error.get("code") if isinstance(error, Mapping) else None
    return Exited(FAILED, code if isinstance(code, str) and code else str(kind))
