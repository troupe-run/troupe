"""Reading a flow back: status lists its performance with its progress and runs, logs gives every
step's log and follows from step to step, diff shows its work so far, and a performance id stands
for its waiting step or its whole work (spec: performances, "A run is listed and summarised with
its performance", "A performance id is taken wherever a run id is"; actor-sequences design D9,
D10)."""

import asyncio
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from cli_runs_shared import TROUPE, Process
from flowtesting import FAIL, actor, flow, run_flow, runs_of, three_steps
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import ADA, ALLOW, INIT, OK, Harness, committed
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.runs import carry_on, changes, queries


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def call(made: Harness, handler: Any, request: Any) -> Any:  # noqa: ANN401
    return asyncio.run(handler(request, made.session(), made.send, backends=made.backends()))


def status(made: Harness, **fields: Any) -> m.StatusResult:  # noqa: ANN401
    result = call(made, queries.status, m.StatusRequest.from_data(fields))
    assert isinstance(result, m.StatusResult)
    return result


def _waiting(made: Harness) -> m.RunSummary:
    three_steps(made)
    flow(
        made,
        "review",
        [
            {"actor": "writer", "approvers": ["director"]},
            {"actor": "reviewer"},
            {"actor": "tester"},
        ],
    )
    return run_flow(made, "review")


def _failed(made: Harness) -> m.RunSummary:
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "breaker", INIT, write("src/b.txt", "half done\n"), FAIL)
    actor(made, "tester", INIT, OK)
    flow(made, "broken", [{"actor": "writer"}, {"actor": "breaker"}, {"actor": "tester"}])
    return run_flow(made, "broken")


# Requirement: A run is listed and summarised with its performance


def test_status_lists_a_waiting_flow_with_its_step_and_runs(repo: Repo) -> None:
    made = Harness(repo)
    waiting = _waiting(made)
    [performance] = status(made).performances
    assert performance.performance_id == waiting.performance_id
    assert performance.performed.to_data() == {"kind": "flow", "name": "review"}
    assert (performance.state, performance.step, performance.steps) == ("waiting", 1, 3)
    assert performance.outcome is None
    assert performance.runs == [waiting.run_id]


def test_status_lists_a_failed_flow_ended_failed_at_its_step(repo: Repo) -> None:
    made = Harness(repo)
    stopped = _failed(made)
    [performance] = status(made).performances
    assert (performance.state, performance.outcome, performance.step) == ("ended", "failed", 2)
    assert performance.runs == runs_of(made, stopped.performance_id)


def test_status_lists_a_completed_flow_with_every_run(repo: Repo) -> None:
    made = Harness(repo)
    three_steps(made)
    last = run_flow(made, "review")
    result = status(made)
    [performance] = result.performances
    assert (performance.state, performance.outcome, performance.step) == ("ended", "completed", 3)
    assert performance.runs == runs_of(made, last.performance_id)
    assert {run.run_id for run in result.runs} == set(performance.runs)


def test_status_of_a_performance_shows_every_step(repo: Repo) -> None:
    made = Harness(repo)
    stopped = _failed(made)
    result = status(made, run=stopped.performance_id[:8])
    assert sorted(run.step for run in result.runs) == [1, 2]
    [performance] = result.performances
    assert performance.performance_id == stopped.performance_id


def test_status_of_one_step_of_a_flow_shows_that_run_and_its_performance(repo: Repo) -> None:
    made = Harness(repo)
    stopped = _failed(made)
    first, _ = runs_of(made, stopped.performance_id)
    result = status(made, run=first[:8])
    assert [run.run_id for run in result.runs] == [first]
    [performance] = result.performances
    assert performance.steps == 3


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


def test_approving_a_performance_with_nothing_waiting_is_refused_as_no_cue(repo: Repo) -> None:
    made = Harness(repo)
    stopped = _failed(made)
    request = m.ApproveRequest.from_data({"run": stopped.performance_id})
    with pytest.raises(TroupeError) as refused:
        call(made, carry_on.approve, request)
    assert refused.value.code == "gate.no-cue"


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
    troupe.wait_for("troupe: step 1/2 writer: run ")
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
    assert [line.split(":")[0] for line in starts] == ["step 1 writer", "step 2 tester"]
    endings = [line for line in lines if line.startswith("run ") and line.endswith(": succeeded")]
    assert len(endings) == 2


def test_diffing_a_stranded_flow_shows_the_work_accept_would_keep(repo: Repo) -> None:
    # The tester's worktree can't be built on the writer's work, so it never ran: accept would
    # keep the writer's work, and diff shows that (#553 deep review F3).
    def wrap(store: Any) -> Any:  # noqa: ANN401
        inner = store.vcs

        def failing(*args: Any) -> Any:  # noqa: ANN401
            raise TroupeError(
                "vcs.failed",
                problem="git apply failed",
                fix="f",
                details={"command": "git apply", "exitStatus": 1},
            )

        class _Vcs:
            def __getattr__(self, name: str) -> Any:  # noqa: ANN401
                return failing if name == "apply_in_worktree" else getattr(inner, name)

        store.vcs = _Vcs()
        return store

    made = Harness(repo, store_wrapper=wrap)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "tester", INIT, OK)
    flow(made, "stuck", [{"actor": "writer"}, {"actor": "tester"}])
    with pytest.raises(TroupeError):
        run_flow(made, "stuck")
    performance = next(
        u["performanceId"] for u in made.updates if u.get("kind") == "performance-started"
    )
    first, _ = runs_of(made, performance)
    good = Harness(repo)
    shown = call(good, changes.diff, m.DiffRequest.from_data({"run": performance}))
    assert shown.run == first
    assert shown.patch is not None
    assert "+written" in shown.patch
    assert shown.changes.state == "approved"


@pytest.mark.parametrize("limit", [1, 2])
def test_status_limit_counts_performances_listing_every_run_of_each(repo: Repo, limit: int) -> None:
    # A flow is one performance, never cut part-way (#553, GitHub's review of 5f0472dc).
    made = Harness(repo)
    three_steps(made)
    actor(made, "solo", INIT, write("src/solo.txt", "solo\n"), OK)
    flow(made, "f", [{"actor": "writer"}, {"actor": "reviewer"}, {"actor": "tester"}])
    single = run_flow(made, "solo").performance_id
    flowed = run_flow(made, "f").performance_id
    listed = status(made, limit=limit)
    expected = [flowed] if limit == 1 else [flowed, single]
    assert [p.performance_id for p in listed.performances] == expected
    assert len([r for r in listed.runs if r.performance_id == flowed]) == 3
