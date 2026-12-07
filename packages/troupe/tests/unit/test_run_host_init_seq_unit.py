"""Where a run's init may come (spec: runner-protocol; runner-resume design D4): first, at seq 0,
or for a run carried on, at the seq resume names, and only once. The host checks it, since a
runner's init isn't always at 0 (review of 0f59566d)."""

import asyncio
import json
import uuid
from pathlib import Path

import pytest

from troupe.core.artifacts import MemoryArtifactStore
from troupe.core.runners import host as host_module
from troupe.core.runners.effects import NoEffectExpected
from troupe.core.runners.host import RunnerCommand, RunRequest
from troupe.core.runners.limits import RunLimits
from troupe.core.runners.pausing import Resumption
from troupe_plugin_sdk import runner as p

RUN = str(uuid.uuid4())
RESUMED_AT = 5


def _init(seq: int) -> dict[str, object]:
    return {
        "runId": RUN,
        "seq": seq,
        "type": "init",
        "runner": {"name": "scripted", "version": "0.0.1"},
        "tools": [],
        "effects": "checked",
    }


def _run(tmp_path: Path, *, resumed: bool) -> host_module._Run:
    resume = (
        Resumption(
            conversation=b"{}",
            call=p.ResumedCall(call_id="c7", tool="wait"),
            result=p.CallResult(content="{}", is_error=False),
            seq=RESUMED_AT,
        )
        if resumed
        else None
    )
    request = RunRequest(run_id=RUN, direction="d", workspace=tmp_path, resume=resume)
    return host_module._Run(
        RunnerCommand(["runner"], cwd=tmp_path),
        request,
        MemoryArtifactStore(),
        NoEffectExpected(),
        RunLimits(),
        None,
        None,
        None,
        None,
    )


def _send(run: host_module._Run, params: dict[str, object]) -> None:
    run.line_number += 1  # as the host's reader counts each line before it's handled
    asyncio.run(run.event(params, json.dumps(params).encode()))


@pytest.mark.parametrize(
    ("resumed", "seq", "expected"),
    [
        (False, 3, "event seq 3 should have been 0"),
        (True, 0, f"event seq 0 should have been {RESUMED_AT}"),
        (True, RESUMED_AT + 1, f"event seq {RESUMED_AT + 1} should have been {RESUMED_AT}"),
    ],
    ids=["fresh-not-at-0", "resumed-at-0", "resumed-after-its-seq"],
)
def test_an_init_anywhere_but_the_run_s_first_seq_is_a_violation(
    tmp_path: Path, resumed: bool, seq: int, expected: str
) -> None:
    with pytest.raises(host_module._Violation) as raised:
        _send(_run(tmp_path, resumed=resumed), _init(seq))
    assert raised.value.error.code == "runner.protocol"
    assert expected in raised.value.error.problem


@pytest.mark.parametrize("resumed", [False, True], ids=["fresh", "resumed"])
def test_an_init_at_the_run_s_first_seq_is_accepted_and_a_second_is_a_violation(
    tmp_path: Path, resumed: bool
) -> None:
    first = RESUMED_AT if resumed else 0
    run = _run(tmp_path, resumed=resumed)
    _send(run, _init(first))
    assert run.next_seq == first + 1
    with pytest.raises(host_module._Violation) as raised:
        _send(run, _init(first + 1))
    assert f"a run's init comes once, first, at seq {first}" in raised.value.error.problem
