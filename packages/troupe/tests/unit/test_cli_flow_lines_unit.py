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
        "run": {"runId": RUN, "performanceId": PERF, "outcome": "succeeded", "step": 1},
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
