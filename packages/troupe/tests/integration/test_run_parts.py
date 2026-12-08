"""An actor's run in parts: its view while it waits mid-step and once carried on, and its usage
and cost summed across its parts (spec: pauses, "A paused run records its pause and its resume";
runner-resume design D8, D9)."""

from pathlib import Path
from typing import Any

from run_queries_shared import started
from runtesting import INIT, PERFORMANCE, Harness, mid_step, theatre
from storetesting import git_service
from troupe.core.runs.aggregate import Run
from troupe.core.runs.projections import RunView, fold_runs
from troupe.core.runs.queries import _recordings

CUE = {"kind": "time", "until": "2026-12-07T14:47:00+11:00"}


def _result(run: Run, seq: int, status: str, **fields: Any) -> dict[str, Any]:  # noqa: ANN401
    result = {"runId": run.run_id, "seq": seq, "type": "result", "status": status, "message": "m"}
    if status == "paused":
        result["pause"] = {"callId": f"c{seq}", "tool": "wait", "input": {"for": "15m"}}
    return {**result, **fields}


def _paused_once(harness: Harness, *, resumed: bool, **fields: Any) -> Run:  # noqa: ANN401
    """tester's run, recorded as perform records it: init, a paused result with ``fields``, its
    pause, and with ``resumed`` its resume."""
    store = git_service(harness.repo)
    run = started(store, {"kind": "theatre"})
    run.report(0, {**INIT["event"], "effects": "checked", "runId": run.run_id, "seq": 0})
    run.report(1, _result(run, 1, "paused", **fields))
    run.pause(CUE, mid_step("c1", seq=1, run_id=run.run_id))
    if resumed:
        run.resume(early=False)
    store.command(via="runner", performance=PERFORMANCE).record(run.collect_events())
    return run


def _summary(harness: Harness, run: Run) -> dict[str, Any]:
    [summary] = harness.status(run=run.run_id).runs
    return summary.to_data()


def _view(harness: Harness, run: Run) -> RunView:
    return fold_runs(_recordings(git_service(harness.repo)))[run.run_id]


def test_an_actor_run_waiting_mid_step_is_paused_with_its_call(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path))
    run = _paused_once(harness, resumed=False)
    view = _view(harness, run)
    assert view.paused
    assert [pause["call"]["callId"] for pause in view.pauses] == ["c1"]
    [summary] = harness.status(run=run.run_id).runs
    data = summary.to_data()
    assert data["state"] == "waiting"
    assert data["pause"]["call"] == {"callId": "c1", "tool": "wait"}


def test_an_actor_run_carried_on_is_no_longer_paused(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path))
    view = _view(harness, _paused_once(harness, resumed=True))
    assert not view.paused
    assert view.pause is not None
    assert view.pause["resumed"]["early"] is False


def test_an_actor_run_paused_twice_keeps_both_pauses(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path))
    run = _paused_once(harness, resumed=True)
    run.report(2, _result(run, 2, "paused"))
    run.pause(CUE, mid_step("c2", seq=2, run_id=run.run_id))
    git_service(harness.repo).command(via="runner", performance=PERFORMANCE).record(
        run.collect_events()
    )
    view = _view(harness, run)
    assert view.paused
    assert [pause["call"]["callId"] for pause in view.pauses] == ["c1", "c2"]
    assert view.paused_active_ms == 2 * mid_step()["part"]["activeMs"]


def test_a_runs_usage_cost_and_turns_are_its_parts_summed(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path))
    first = {"usage": {"inputTokens": 100, "outputTokens": 20}, "costUsd": 0.25, "turns": 3}
    run = _paused_once(harness, resumed=True, **first)
    last = {"usage": {"inputTokens": 50, "cacheReadTokens": 7}, "costUsd": 0.5, "turns": 2}
    run.report(2, _result(run, 2, "ok", **last))
    git_service(harness.repo).command(via="runner", performance=PERFORMANCE).record(
        run.collect_events()
    )
    data = _summary(harness, run)
    assert data["usage"] == {"inputTokens": 150, "outputTokens": 20, "cacheReadTokens": 7}
    assert data["cost"] == {"usd": 0.75, "kind": "reported"}
    assert _view(harness, run).turns == 5


def test_a_runs_cost_is_estimated_when_any_part_is(tmp_path: Path) -> None:
    harness = Harness(theatre(tmp_path))
    run = _paused_once(harness, resumed=True, costUsd=0.25)
    run.report(2, _result(run, 2, "ok", estimatedCostUsd=0.5))
    git_service(harness.repo).command(via="runner", performance=PERFORMANCE).record(
        run.collect_events()
    )
    assert _summary(harness, run)["cost"] == {"usd": 0.75, "kind": "estimated"}
