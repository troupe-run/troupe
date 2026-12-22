"""Helpers for the flow decider's unit tests: runs folded from views, and reading a decision.
decide is pure, so these need no theatre and no git."""

from datetime import UTC, datetime
from typing import Any

from troupe.core.events.decider import Allowed, Refusal
from troupe.core.runs import flow
from troupe.core.runs.flow import FlowState, Local, Ref
from troupe.core.runs.projections import RunView

PERF = "9f3c2a1e-0000-4000-8000-000000000000"
SHORT = PERF[:8]
AT = "2026-12-05T03:22:00.000Z"
DUE = datetime(2026, 12, 5, 3, 32, tzinfo=UTC)


def actor_run(
    step: int,
    *,
    settled: str | None = None,
    went_on: bool = False,
    conflict: bool = False,
    work: bool = True,
) -> RunView:
    """An actor step's run, ended succeeded with work. ``went_on``: a later step started on its
    work; ``conflict``: its landing conflicts in NOTES.md (remove-gates design D3, D7);
    ``work``: False when it changed nothing, so nothing waits to land."""
    run_id = f"{step:08x}-1111-4111-8111-111111111111"
    workspace: dict[str, Any] = {
        "kind": "worktree",
        "path": f".troupe/local/worktrees/{run_id}",
        "base": "b" * 40,
        **({"builtOn": "earlier"} if step > 1 else {}),
    }
    captured: dict[str, Any] = {"added": 1, "modified": 0, "deleted": 0}
    if work:
        captured["diff"] = f"sha256:{step:064x}"
    if step > 1 and work:
        captured["sofar"] = f"sha256:{step + 100:064x}"
    return RunView(
        run_id,
        started={
            "step": f"actor{step}",
            "seq": step,
            "actor": f"actor{step}",
            "workspace": workspace,
        },
        ended={"outcome": {"outcome": "succeeded"}, "changes": captured},
        settled=settled,
        settled_at=AT if settled else None,
        conflict={"files": ["NOTES.md"], "role": "director", "at": AT} if conflict else None,
        went_on_at=AT if went_on else None,
        performance=PERF,
    )


def state(
    runs: list[RunView], *, steps: int = 3, outcome: str | None = None, local: Local | None = None
) -> FlowState:
    return flow.fold(PERF, steps, outcome, runs, local or Local())


def perf() -> Ref:
    return Ref("performance", PERF)


def named(view: RunView) -> Ref:
    return Ref("run", PERF, view.run_id)


def refused(decision: Allowed | Refusal) -> Refusal:
    assert isinstance(decision, Refusal), decision
    return decision


def allowed(decision: Allowed | Refusal) -> Allowed:
    assert isinstance(decision, Allowed), decision
    return decision


def emitted(decision: Allowed) -> list[tuple[str, str, dict[str, Any]]]:
    return [(str(e.stream), e.method, dict(e.arguments)) for e in decision.emits]
