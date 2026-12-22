"""The run host and a step's exits, driving the scripted runner (spec: step-tools, "Finish chooses
the step's exit"; runner-protocol delta; step-exits design D3): run/start carries the exits when
the runner takes the step tools, the result carries the exit Finish chose, an exit run/start didn't
offer breaks the protocol, and only a succeeded run keeps its choice."""

import sys
from pathlib import Path
from typing import Any

from run_host_shared import _code, _run
from troupe.core.runners.outcome import Outcome

TESTS_ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "tests")
FAKE = TESTS_ROOT / "fake_runner.py"
INIT = {"type": "init", "runner": {"name": "scripted", "version": "0.0.1"}, "tools": []}
OK = {"type": "result", "status": "ok", "message": "done"}
FAILED = {"type": "result", "status": "error", "reason": "other", "message": "no"}
EXITS = ("done", "reject")


def _finish(exit_: str, reason: str = "it breaks main") -> dict[str, Any]:
    return {"tool": {"name": "Finish", "input": {"exit": exit_, "reason": reason}}}


def _start(ran_sent: list[dict[str, Any]]) -> dict[str, Any]:
    [start] = [m for m in ran_sent if m.get("method") == "run/start"]
    params: dict[str, Any] = start["params"]
    return params


def test_a_step_of_several_exits_sends_them_and_its_result_carries_the_choice(
    tmp_path: Path,
) -> None:
    ran = _run(
        tmp_path, {"steps": [{"event": INIT}, _finish("reject"), {"event": OK}]}, exits=EXITS
    )
    assert "step-tools" in ran.sent[0]["params"]["capabilities"]
    assert _start(ran.sent)["exits"] == list(EXITS)
    assert (ran.outcome.outcome, ran.outcome.error) == (Outcome.SUCCEEDED, None)
    assert ran.outcome.result is not None
    assert ran.outcome.result.exit is not None
    assert (ran.outcome.result.exit.exit, ran.outcome.result.exit.reason) == (
        "reject",
        "it breaks main",
    )


def test_a_step_of_one_exit_sends_none(tmp_path: Path) -> None:
    ran = _run(tmp_path, {"steps": [{"event": INIT}, {"event": OK}]})
    assert "exits" not in _start(ran.sent)
    assert ran.outcome.result is not None
    assert ran.outcome.result.exit is None


def test_a_runner_that_doesnt_take_step_tools_could_not_start_naming_the_exits(
    tmp_path: Path,
) -> None:
    ran = _run(tmp_path, argv=[sys.executable, str(FAKE), "plain"], exits=EXITS)
    assert (ran.outcome.outcome, _code(ran)) == (
        Outcome.COULD_NOT_START,
        "run.step-tools-unsupported",
    )
    assert ran.outcome.error is not None
    assert ran.outcome.error.details == {
        "actor": "tester",
        "runner": "fake",
        "exits": ["done", "reject"],
    }
    assert "run/start" not in [m.get("method") for m in ran.sent]


def test_an_exit_run_start_didnt_offer_is_a_violation(tmp_path: Path) -> None:
    chose = {**OK, "exit": {"exit": "publish", "reason": "made up"}}
    ran = _run(tmp_path, {"steps": [{"event": INIT}, {"event": chose}]}, exits=EXITS)
    assert ran.outcome.outcome is Outcome.CRASHED
    assert ran.outcome.error is not None
    assert (
        "exit 'publish', which run/start didn't offer (done, reject)" in ran.outcome.error.problem
    )


def test_an_exit_when_run_start_offered_none_is_a_violation(tmp_path: Path) -> None:
    chose = {**OK, "exit": {"exit": "done", "reason": "made up"}}
    ran = _run(tmp_path, {"steps": [{"event": INIT}, {"event": chose}]})
    assert ran.outcome.outcome is Outcome.CRASHED
    assert ran.outcome.error is not None
    assert "but run/start offered no exits" in ran.outcome.error.problem


def test_a_run_that_fails_keeps_no_exit(tmp_path: Path) -> None:
    ran = _run(
        tmp_path, {"steps": [{"event": INIT}, _finish("done"), {"event": FAILED}]}, exits=EXITS
    )
    assert ran.outcome.outcome is Outcome.FAILED
    assert ran.outcome.result is not None
    assert ran.outcome.result.exit is None
