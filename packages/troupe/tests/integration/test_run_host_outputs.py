"""The run host and an actor's declared outputs, driving the scripted runner (spec: step-tools,
"Outputs travel in the result and are checked at the run's end"; runner-protocol delta;
agent-step-tools design D8, D9): run/start carries them with a zone when the runner takes the
step tools, the result's outputs are checked as ``expect`` is, and only a succeeded run keeps
them."""

import sys
from pathlib import Path
from typing import Any

from run_host_shared import _code, _run
from troupe.core.runners.outcome import Outcome
from troupe.core.tools import pausing_tool

TESTS_ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "tests")
FAKE = TESTS_ROOT / "fake_runner.py"
INIT = {"type": "init", "runner": {"name": "scripted", "version": "0.0.1"}, "tools": []}
OK = {"type": "result", "status": "ok", "message": "done"}
PR = {"pr": {"type": "number"}}
OPTIONAL_SUMMARY = {"summary": {"type": "text", "required": False}}
TWELVE = {"type": "number", "value": 12}


def _output(name: str, value: object) -> dict[str, Any]:
    return {"tool": {"name": "Output", "input": {"name": name, "value": value}}}


def _ok(**more: Any) -> dict[str, Any]:  # noqa: ANN401 - result fields as written
    return {"event": {**OK, **more}}


def _start(ran_sent: list[dict[str, Any]]) -> dict[str, Any]:
    [start] = [m for m in ran_sent if m.get("method") == "run/start"]
    params: dict[str, Any] = start["params"]
    return params


# Requirement: run/start carries the outputs and the zone together


def test_an_actor_with_outputs_offers_step_tools_and_sends_outputs_and_zone(
    tmp_path: Path,
) -> None:
    ran = _run(tmp_path, {"steps": [{"event": INIT}, _output("pr", 12), _ok()]}, outputs=PR)
    assert "step-tools" in ran.sent[0]["params"]["capabilities"]
    assert "step-tools" in ran.received[0]["result"]["capabilities"]
    start = _start(ran.sent)
    assert (start["outputs"], start["zone"]) == (PR, "Australia/Sydney")
    assert (ran.outcome.outcome, ran.outcome.error) == (Outcome.SUCCEEDED, None)
    assert ran.outcome.result is not None
    assert ran.outcome.result.outputs == {"pr": TWELVE}


def test_an_actor_without_outputs_sends_neither(tmp_path: Path) -> None:
    ran = _run(tmp_path, {"steps": [{"event": INIT}, _ok()]})
    start = _start(ran.sent)
    assert "outputs" not in start
    assert "zone" not in start
    assert ran.outcome.outcome is Outcome.SUCCEEDED


def test_an_actor_offered_wait_without_outputs_sends_no_zone(tmp_path: Path) -> None:
    """mid-step-ask design, "What must stay the same", item 5: only ask adds a zone."""
    ran = _run(tmp_path, {"steps": [{"event": INIT}, _ok()]}, pausing=(pausing_tool("wait"),))
    start = _start(ran.sent)
    assert "pausing" in start
    assert "zone" not in start


def test_a_runner_that_doesnt_take_step_tools_could_not_start_naming_it(tmp_path: Path) -> None:
    ran = _run(tmp_path, argv=[sys.executable, str(FAKE), "plain"], outputs=PR)
    assert (ran.outcome.outcome, _code(ran)) == (
        Outcome.COULD_NOT_START,
        "run.step-tools-unsupported",
    )
    assert ran.outcome.error is not None
    assert ran.outcome.error.details == {"actor": "tester", "runner": "fake"}
    assert "run/start" not in [m.get("method") for m in ran.sent]


def test_a_result_with_outputs_when_run_start_sent_none_is_a_violation(tmp_path: Path) -> None:
    ran = _run(tmp_path, {"steps": [{"event": INIT}, _ok(outputs={"pr": TWELVE})]})
    assert (ran.outcome.outcome, _code(ran)) == (Outcome.CRASHED, "runner.protocol")
    assert ran.outcome.error is not None
    assert "run/start carried none" in ran.outcome.error.problem


# Requirement: the result's outputs are checked at the run's end


def test_a_required_output_not_set_fails_the_run_naming_it(tmp_path: Path) -> None:
    ran = _run(tmp_path, {"steps": [{"event": INIT}, _ok()]}, outputs=PR)
    assert (ran.outcome.outcome, _code(ran)) == (Outcome.FAILED, "run.output-missing")
    assert ran.outcome.error is not None
    assert ran.outcome.error.details == {"actor": "tester", "output": "pr", "type": "number"}
    assert ran.outcome.error.problem == (
        "tester didn't set output pr, a required number, so the run failed."
    )
    assert ran.outcome.result is not None
    assert ran.outcome.result.outputs is None


def test_an_optional_output_not_set_still_succeeds_with_no_outputs(tmp_path: Path) -> None:
    ran = _run(tmp_path, {"steps": [{"event": INIT}, _ok()]}, outputs=OPTIONAL_SUMMARY)
    assert (ran.outcome.outcome, ran.outcome.error) == (Outcome.SUCCEEDED, None)
    assert ran.outcome.result is not None
    assert ran.outcome.result.outputs is None


def test_a_value_its_declaration_refuses_fails_the_run_naming_the_output(tmp_path: Path) -> None:
    sent = {"pr": {"type": "number", "value": 12.5}}
    declared = {"pr": {"type": "number", "precision": 0}}
    ran = _run(tmp_path, {"steps": [{"event": INIT}, _ok(outputs=sent)]}, outputs=declared)
    assert (ran.outcome.outcome, _code(ran)) == (Outcome.FAILED, "run.output-refused")
    assert ran.outcome.error is not None
    assert ran.outcome.error.details["output"] == "pr"
    assert ran.outcome.result is not None
    assert ran.outcome.result.outputs is None


def test_an_output_the_actor_doesnt_declare_fails_the_run_naming_its_outputs(
    tmp_path: Path,
) -> None:
    sent = {"pr": TWELVE, "url": {"type": "text", "value": "https://x"}}
    ran = _run(tmp_path, {"steps": [{"event": INIT}, _ok(outputs=sent)]}, outputs=PR)
    assert (ran.outcome.outcome, _code(ran)) == (Outcome.FAILED, "run.output-refused")
    assert ran.outcome.error is not None
    assert ran.outcome.error.details == {
        "actor": "tester",
        "output": "url",
        "problem": "isn't an output the actor declares",
        "valid": "the outputs: pr",
    }


def test_a_run_that_fails_for_another_reason_keeps_no_outputs(tmp_path: Path) -> None:
    error = {"type": "result", "status": "error", "reason": "other", "message": "no"}
    steps = [{"event": INIT}, _output("pr", 12), {"event": error}]
    ran = _run(tmp_path, {"steps": steps}, outputs=PR)
    assert ran.outcome.outcome is Outcome.FAILED
    assert _code(ran) == "run.error-result"
    assert ran.outcome.result is not None
    assert ran.outcome.result.outputs is None
