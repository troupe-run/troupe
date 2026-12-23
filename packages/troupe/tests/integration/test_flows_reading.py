"""Reading a flow back: status lists its performance with its progress and runs, logs gives every
step's log and follows from step to step, diff shows its work so far, and a performance id stands
for its waiting step or its whole work (spec: performances, "A run is listed and summarised with
its performance", "A performance id is taken wherever a run id is"; actor-sequences design D9,
D10).

Here, what needs a real perform: the work-so-far diff's contents beside a step's own, logs of each
step, and following a flow from another process. Status of a flow, a performance id standing for
its steps, the status limit and the stranded flow's diff are in unit/test_flows_reading_unit.py at
the store layer (#587's test layers); approving a failed flow's performance with no cue is
test_flow_decider_unit.py's
test_answering_a_failed_step_holding_pending_work_names_the_performance_not_the_run."""

import asyncio
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from cli_runs_shared import TROUPE, Process
from flowtesting import FAIL, actor, flow, run_flow, runs_of
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import ADA, ALLOW, INIT, OK, Harness, committed
from troupe.core.client import messages as m
from troupe.core.runs import changes, queries


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def call(made: Harness, handler: Any, request: Any) -> Any:  # noqa: ANN401
    return asyncio.run(handler(request, made.session(), made.send, backends=made.backends()))


def _failed(made: Harness) -> m.RunSummary:
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "breaker", INIT, write("src/b.txt", "half done\n"), FAIL)
    actor(made, "tester", INIT, OK)
    flow(made, "broken", [{"actor": "writer"}, {"actor": "breaker"}, {"actor": "tester"}])
    return run_flow(made, "broken")


# Requirement: A performance id is taken wherever a run id is


def test_logs_of_a_flow_give_every_steps_log_in_step_order(repo: Repo) -> None:
    made = Harness(repo)
    stopped = _failed(made)
    first, second = runs_of(made, stopped.performance_id)
    result = call(made, queries.logs, m.LogsRequest.from_data({"run": stopped.performance_id}))
    assert result.steps is not None
    assert [step.run_id for step in result.steps] == [first, second]
    assert result.run.run_id == second
    owners = [entry.run_id for entry in result.log]
    assert owners == sorted(owners, key=[first, second].index)
    assert set(owners) == {first, second}


def test_logs_read_a_step_whose_work_went_on_as_status_does(repo: Repo) -> None:
    # The step's own stream can't say its work went on: the next step's start does, so logs
    # reads it from every run, as status does (spec: flows, remove-gates design D7).
    made = Harness(repo)
    stopped = _failed(made)
    first, _ = runs_of(made, stopped.performance_id)
    [listed] = call(made, queries.status, m.StatusRequest(run=first)).runs
    alone = call(made, queries.logs, m.LogsRequest.from_data({"run": first})).run
    whole = call(made, queries.logs, m.LogsRequest.from_data({"run": stopped.performance_id}))
    assert whole.steps is not None
    for read in (listed, alone, whole.steps[0]):
        assert read.changes is not None
        assert read.changes.state == "went-on"
    assert alone.changes == listed.changes == whole.steps[0].changes


def test_diffing_a_flow_failed_at_step_two_shows_its_work_so_far(repo: Repo) -> None:
    made = Harness(repo)
    stopped = _failed(made)
    whole = call(made, changes.diff, m.DiffRequest.from_data({"run": stopped.performance_id}))
    assert whole.patch is not None
    assert "src/a.txt" in whole.patch
    assert "src/b.txt" in whole.patch
    own = call(made, changes.diff, m.DiffRequest.from_data({"run": stopped.run_id}))
    assert own.patch is not None
    assert "src/a.txt" not in own.patch
    assert "src/b.txt" in own.patch


def test_logs_follow_a_flow_from_another_process_step_by_step_to_its_end(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in {**ADA, **ALLOW}.items():
        monkeypatch.setenv(name, value)
    made = Harness(repo)
    actor(made, "writer", INIT, {"wait": {"ms": 1500}}, write("src/a.txt", "written\n"), OK)
    actor(made, "tester", INIT, {"wait": {"ms": 1500}}, OK)
    flow(made, "slow", [{"actor": "writer"}, {"actor": "tester"}])
    troupe = Process(repo, "perform", "slow")
    performance = troupe.wait_for("troupe: performance ").split()[2]
    troupe.wait_for("troupe: step writer: run ")
    follow = subprocess.run(
        [*TROUPE, "logs", performance[:8], "--follow"],
        cwd=repo.path,
        env=dict(os.environ),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert troupe.finish()[0] == 0
    assert follow.returncode == 0, follow.stderr
    lines = follow.stdout.splitlines()
    starts = [line for line in lines if line.startswith("step ")]
    assert [line.split(":")[0] for line in starts] == ["step writer", "step tester"]
    endings = [line for line in lines if line.startswith("run ") and line.endswith(": succeeded")]
    assert len(endings) == 2


def test_logs_follow_a_flow_on_past_a_tool_step_to_its_end(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A tool step that succeeded passes the work on: following goes on to the step after it
    # (pause-and-resume D3; #676 review).
    for name, value in {**ADA, **ALLOW}.items():
        monkeypatch.setenv(name, value)
    made = Harness(repo)
    actor(made, "writer", INIT, {"wait": {"ms": 1500}}, write("src/a.txt", "written\n"), OK)
    actor(made, "tester", INIT, {"wait": {"ms": 1500}}, OK)
    flow(
        made,
        "slow",
        [{"actor": "writer"}, {"tool": "wait", "with": {"for": "0s"}}, {"actor": "tester"}],
    )
    troupe = Process(repo, "perform", "slow")
    performance = troupe.wait_for("troupe: performance ").split()[2]
    troupe.wait_for("troupe: step writer: run ")
    follow = subprocess.run(
        [*TROUPE, "logs", performance[:8], "--follow"],
        cwd=repo.path,
        env=dict(os.environ),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert troupe.finish()[0] == 0
    assert follow.returncode == 0, follow.stderr
    starts = [line for line in follow.stdout.splitlines() if line.startswith("step ")]
    assert [line.split(":")[0] for line in starts] == [
        "step writer",
        "step wait",
        "step tester",
    ]
