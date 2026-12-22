"""The CLI's closing lines for a flow name only commands its state allows (#553 review r1, R1-4
and R1-7)."""

import io
from typing import Any

from troupe.cli import commands
from troupe.core.exit_codes import ExitCode

PERF = "9f3c2a1e-0000-4000-8000-000000000000"
RUN = "0000000a-1111-4111-8111-111111111111"


def _cancelled(settle: list[str]) -> dict[str, Any]:
    return {
        "run": {
            "runId": RUN,
            "performanceId": PERF,
            "outcome": "succeeded",
            "step": "write",
            "seq": 1,
        },
        "performance": {"outcome": "cancelled", "settle": settle},
    }


def test_a_flow_cancelled_between_steps_holding_nothing_names_only_discard() -> None:
    stderr = io.StringIO()
    code = commands._performed(_cancelled(["discard"]), io.StringIO(), stderr, flow=True)
    assert code == ExitCode.CANCELLED
    assert f"troupe discard {PERF[:8]}" in stderr.getvalue()
    assert "troupe accept" not in stderr.getvalue()


def test_a_flow_cancelled_between_steps_holding_work_names_accept_and_discard() -> None:
    stderr = io.StringIO()
    commands._performed(_cancelled(["accept", "discard"]), io.StringIO(), stderr, flow=True)
    assert f"troupe accept {PERF[:8]}" in stderr.getvalue()
    assert f"troupe discard {PERF[:8]}" in stderr.getvalue()


def test_a_performed_flow_that_reads_split_fails_naming_only_discard() -> None:
    # #553 review r6, R6-2: troupe kept nothing, so it isn't a success, and accept is refused.
    result: dict[str, Any] = {
        "run": {
            "runId": RUN,
            "performanceId": PERF,
            "outcome": "succeeded",
            "step": "write",
            "seq": 1,
        },
        "performance": {
            "performanceId": PERF,
            "state": "split",
            "open": [{"run": RUN, "step": "write", "seq": 1, "state": "pending"}],
            "settle": ["discard"],
        },
    }
    stderr = io.StringIO()
    code = commands._performed(result, io.StringIO(), stderr, flow=False)
    assert code == ExitCode.FAILURE
    assert f"troupe discard {PERF[:8]}" in stderr.getvalue()
    assert "troupe accept" not in stderr.getvalue()


def _split(run: dict[str, Any], *, open_state: str = "pending") -> dict[str, Any]:
    return {
        "run": {"runId": RUN, "performanceId": PERF, "step": "write", "seq": 1, **run},
        "performance": {
            "performanceId": PERF,
            "state": "split",
            "open": [{"run": RUN, "step": "write", "seq": 1, "state": open_state}],
            "settle": ["discard"],
        },
    }


def test_a_split_perform_whose_work_troupe_kept_doesnt_say_it_kept_nothing() -> None:
    # #553 review r7, R7-3: troupe's keep was applied and recorded before the merge showed.
    stderr = io.StringIO()
    result = _split({"outcome": "succeeded", "changes": {"state": "accepted"}})
    assert commands._performed(result, io.StringIO(), stderr) == ExitCode.FAILURE
    assert "kept nothing" not in stderr.getvalue()
    assert "is split across branches" in stderr.getvalue()


def test_a_split_perform_cancelled_with_ctrl_c_still_exits_130() -> None:
    stderr = io.StringIO()
    result = _split({"outcome": "cancelled"})
    assert commands._performed(result, io.StringIO(), stderr) == ExitCode.CANCELLED
    assert f"run {RUN} was cancelled" in stderr.getvalue()


def test_a_split_perform_whose_run_failed_shows_its_error() -> None:
    error = {
        "code": "runner.crashed",
        "problem": "The runner crashed.",
        "fix": "Run it again.",
        "details": {"ending": "exited", "exitCode": 1},
    }
    stderr = io.StringIO()
    result = _split({"outcome": "crashed", "error": error})
    assert commands._performed(result, io.StringIO(), stderr) == ExitCode.FAILURE
    assert "The runner crashed." in stderr.getvalue()


def test_a_split_perform_with_a_step_still_running_here_says_to_wait_first() -> None:
    stderr = io.StringIO()
    result = _split({"outcome": "succeeded"}, open_state="running")
    commands._performed(result, io.StringIO(), stderr)
    assert f"troupe logs {PERF[:8]} --follow" in stderr.getvalue()
    assert "once it stops" in stderr.getvalue()


def test_a_split_performance_with_a_step_running_here_says_follow_then_discard() -> None:
    # #553 review r15, N5: status's notice and the CLI's line share one fix; while a step runs
    # here discard is refused, so neither may say "nothing more can be done".
    from troupe.core.client import messages as m
    from troupe.core.runs.split_notices import split_notice

    summary = m.PerformanceSummary.from_data(
        {
            "performanceId": PERF,
            "performed": {"kind": "flow", "name": "review"},
            "steps": 2,
            "state": "split",
            "outcome": "rejected",
            "open": [{"run": RUN, "step": "reviewer", "seq": 2, "state": "running"}],
            "step": "reviewer",
            "seq": 2,
            "runs": [RUN],
            "settle": [],
        }
    )
    fix = split_notice(summary).fix
    assert f"troupe logs {PERF[:8]} --follow" in fix
    assert f"troupe discard {PERF[:8]}" in fix
    assert "Nothing more" not in fix
    line = commands._split_line(summary.to_data(), {"runId": RUN})
    assert f"`troupe logs {PERF[:8]} --follow`" in line
