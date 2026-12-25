"""A flow with an input and references, end to end through troupe's own command line, as
build-a-flow's example writes it: a wait whose ``for`` is the flow's input, a wait whose ``for`` is
the first's output, then a scripted actor that reads both steps' ``step.json`` and the
performance's ``inputs.json`` with its file tools (step-references tasks 5.2)."""

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from cli_runs_shared import TROUPE
from configrecording import record_change
from core_allowance import WITHIN
from flowtesting import actor, events
from gitrepo import Repo
from runtesting import ADA, ALLOW, INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.runs.queries import performance_runs, read_runs

PAUSE_TWICE = {
    "inputs": {"delay": {"type": "duration"}},
    "start": "first",
    "steps": {
        "first": {"tool": "wait", "with": {"for": {"input": "delay"}}, "next": "second"},
        "second": {
            "tool": "wait",
            "with": {"for": {"step": "first", "output": "for"}},
            "next": "reader",
        },
        "reader": {"performer": "reader"},
    },
}
READ = (
    ".troupe/performance/inputs.json",
    ".troupe/performance/1-first/step.json",
    ".troupe/performance/2-second/step.json",
)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _read(path: str) -> dict[str, Any]:
    """A scripted Read of ``path`` that must succeed: a missing file ends the run failed."""
    return {"tool": {"name": "Read", "input": {"file_path": path}, "isError": False}}


def test_a_flow_performed_with_its_input_resolves_references_and_reads_back(repo: Repo) -> None:
    made = Harness(repo)
    made.env = {**made.env, "TZ": "Australia/Sydney"}
    actor(made, "reader", INIT, *(_read(path) for path in READ), OK)
    store = git_service(made.repo, env={**ADA, **made.env})
    record_change(store, [(["flows", "pause-twice"], PAUSE_TWICE)])
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("config")

    performed = subprocess.run(
        [*TROUPE, "perform", "pause-twice", "--input", "delay=0s"],
        cwd=repo.path,
        env={**os.environ, **ADA, **ALLOW, "TZ": "Australia/Sydney"},
        capture_output=True,
        text=True,
        timeout=6 * WITHIN,
        check=False,
    )
    assert performed.returncode == 0, performed.stderr

    store = made.backends().event_store(made.session())
    runs = read_runs(store)
    [performance] = {str(view.performance) for view in runs.values()}
    [(topic, started), *_] = events(made, performance)
    assert topic == "Performance.Started"
    assert started["inputs"] == {"delay": {"type": "duration", "value": 0}}
    first, second, reader = performance_runs(performance, runs)
    first_ended = dict(events(made, first))["Run.Ended"]
    [(_, second_started), *_] = events(made, second)
    assert second_started["tool"]["inputs"]["for"] == first_ended["output"]["for"]
    reader_events = events(made, reader)
    assert dict(reader_events)["Run.Ended"]["outcome"]["outcome"] == "succeeded"
    results = [
        state["event"]
        for topic, state in reader_events
        if topic == "Run.Reported" and state["event"]["type"] == "tool_result"
    ]
    assert [result["isError"] for result in results] == [False, False, False]
    assert not (repo.path / ".troupe" / "performance").exists()
