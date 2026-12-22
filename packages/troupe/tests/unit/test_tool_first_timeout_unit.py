"""perform's ``--timeout`` when a flow's first step is a tool: the tool's run records the
performance's start, with the timeout, so the actor steps carried on after its pause run under it
(spec: run-limits, "Perform's timeout is a parameter of the command", "A flow whose first step is a
tool"; #761). An actor's step runs its runner in a process of its own, so resume's driver is
replaced by one that keeps the steps it's handed; running them for real is in
integration/test_perform_run_limits.py."""

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from resumetesting import Theatre, files_theatre, wait
from troupe.core.client import messages as m
from troupe.core.runs import resume as resuming
from troupe.core.runs.perform import _Ready, perform


class _StoppedError(Exception):
    """Raised by the replaced driver, so resume goes no further than handing it its steps."""


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    made = files_theatre(tmp_path, monkeypatch)
    made.writer()
    made.flow("release", [wait(5), {"actor": "writer"}])
    return made


def _performed(theatre: Theatre) -> str:
    asked = m.PerformRequest.from_data({"actor": "release", "timeout": "3h"})
    result = theatre.call(perform, asked)
    assert isinstance(result, m.PerformResult)
    assert result.run is not None
    return result.run.performance_id


def test_a_flow_whose_first_step_is_a_tool_records_perform_s_timeout(theatre: Theatre) -> None:
    performance = _performed(theatre)
    assert theatre.event(performance, "Performance.Started")["timeout"] == 10800


def test_the_actor_step_carried_on_after_a_first_tool_step_runs_under_perform_s_timeout(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    performance = _performed(theatre)
    theatre.now += timedelta(minutes=5)
    handed: list[_Ready] = []

    async def drive(prepared: Any, steps: dict[str, Any], *_: Any, **__: Any) -> None:  # noqa: ANN401
        handed.extend(step for step in steps.values() if isinstance(step, _Ready))
        raise _StoppedError

    monkeypatch.setattr(resuming, "_drive", drive)
    with pytest.raises(_StoppedError):
        theatre.resume(performance)
    [ready] = handed
    limit = ready.limits["run_timeout"]
    assert (limit.value, limit.source, limit.set_by) == (10800.0, "flag", "--timeout")
