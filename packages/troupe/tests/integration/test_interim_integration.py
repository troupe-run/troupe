"""The interim runner table (perform-status-logs design D4): a name is the only way to a runner.

Its tests that stay in their own process are in unit/test_interim.py."""

import asyncio
from pathlib import Path

from core_allowance import WITHIN
from troupe.core.interim import runner_command
from troupe.core.runners.conformance import check_runner
from troupe.core.runners.host import RunnerCommand
from troupe.core.runners.limits import RunLimits

INIT = {"type": "init", "runner": {"name": "scripted", "version": "0.0.1"}, "tools": []}
OK = {"type": "result", "status": "ok", "message": "done"}
WAIT = {"tool": {"name": "wait", "input": {"for": "1s"}, "callId": "c1"}}


def test_scripted_resolves_to_a_runner_that_passes_every_conformance_check(tmp_path: Path) -> None:
    argv = list(runner_command("scripted"))
    options = {"script": {"steps": [{"event": INIT}, {"wait": {"ms": 200}}, {"event": OK}]}}
    results = asyncio.run(
        check_runner(
            RunnerCommand(argv, cwd=tmp_path),
            options,
            workspace=tmp_path,
            limits=RunLimits(start_timeout=WITHIN, cancel_grace=WITHIN, run_timeout=2 * WITHIN),
            resume_options={
                "script": {"steps": [{"event": {**INIT, "tools": ["wait"]}}, WAIT, {"event": OK}]}
            },
        )
    )
    assert {r.name: r.problem for r in results if not r.passed} == {}
