"""The exit a step's run took, from how it ended (flow-steps-map design D4).

Every run that ends on its own records ``Run.Exited`` in the same batch as its ``Run.Ended``: a run
that succeeded exits ``done``; one whose time ran out, or whose question's or wait-for's deadline
failed the step, exits ``timeout``; any other end exits ``failed``, with its error's code or its
outcome as the reason. A cancelled run took no exit, and records none.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

Exit = Literal["done", "failed", "timeout"]


@dataclass(frozen=True)
class Exited:
    """The exit a run took and, for ``failed``, why."""

    exit: Exit
    reason: str | None = None

    def to_data(self) -> dict[str, Any]:
        return {"exit": self.exit, **({"reason": self.reason} if self.reason else {})}


def exit_of(outcome: Mapping[str, Any], *, deadline_failed: bool = False) -> Exited | None:
    """The exit a run's end took: None for a cancelled run. ``deadline_failed``: its question's or
    wait-for's deadline passed and failed the step (question-timeouts design D8)."""
    kind = outcome.get("outcome")
    if kind == "cancelled":
        return None
    if kind == "succeeded":
        return Exited("done")
    if kind == "timed-out" or (deadline_failed and kind == "failed"):
        return Exited("timeout")
    error = outcome.get("error")
    code = error.get("code") if isinstance(error, Mapping) else None
    return Exited("failed", code if isinstance(code, str) and code else str(kind))
