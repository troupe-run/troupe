"""A flow that follows the exit each run took, in process against a real git theatre: a failed exit
routed on to a step, and to a built-in end (spec: flows, "Performing a flow runs its steps in
order", "A flow ends at one of three built-in ends"; performances, "A failed, timed-out or stopped
performance holds its work"; step-exits design D2, D7, D10)."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from configrecording import record_change
from flowtesting import ADA, FAIL, actor, events, run_flow, runs_of
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from storetesting import git_service, snapshot
from troupe.core.client import messages as m
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.runs.perform import perform


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _flow(made: Harness, name: str, flow: dict[str, Any]) -> None:
    """Define the flow ``name`` as written, its steps' ``next`` included, and commit config."""
    store = git_service(made.repo, env={**ADA, **made.env})
    record_change(store, [(["flows", name], flow)])
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("config")


def _started(made: Harness, run: str) -> dict[str, Any]:
    [found] = [data for topic, data in events(made, run) if topic == "Run.Started"]
    return found


def _ended(made: Harness, performance: str) -> str:
    [found] = [data for topic, data in events(made, performance) if topic == "Performance.Ended"]
    return str(found["outcome"])


def test_a_failed_exit_routed_on_runs_the_step_it_names(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, FAIL)
    actor(made, "fixer", INIT, write("src/a.txt", "fixed\n"), OK)
    actor(made, "reviewer", INIT, OK)
    _flow(
        made,
        "post",
        {
            "start": "write",
            "steps": {
                "write": {"performer": "writer", "next": {"done": "review", "failed": "fix"}},
                "fix": {"performer": "fixer", "next": "review"},
                "review": {"performer": "reviewer"},
            },
        },
    )
    last = run_flow(made, "post")
    writer, fixer, reviewer = runs_of(made, last.performance_id)
    assert [_started(made, run)["step"] for run in (writer, fixer, reviewer)] == [
        "write",
        "fix",
        "review",
    ]
    assert [_started(made, run)["seq"] for run in (writer, fixer, reviewer)] == [1, 2, 3]
    assert _started(made, fixer)["came_from"] == {"run": writer, "exit": "failed"}
    assert _started(made, reviewer)["came_from"] == {"run": fixer, "exit": "done"}
    assert _ended(made, last.performance_id) == "completed"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "fixed\n"


def test_a_failed_exit_routed_to_stop_ends_the_performance_stopped_holding_its_work(
    repo: Repo,
) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, FAIL)
    _flow(
        made,
        "post",
        {
            "start": "write",
            "steps": {
                "write": {"performer": "writer", "next": "review"},
                "review": {"performer": "reviewer", "next": {"failed": "stop"}},
            },
        },
    )
    last = run_flow(made, "post")
    assert len(runs_of(made, last.performance_id)) == 2
    assert (last.step, last.outcome) == ("review", "failed")
    assert _ended(made, last.performance_id) == "stopped"
    # writer's work went on to review and is held, not landed.
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") != "written\n"


def test_a_tool_steps_done_exit_routed_to_stop_ends_the_performance_with_kept_work_held(
    repo: Repo,
) -> None:
    """writer's work goes on to the tool step, as no actor step follows it; the tool
    step's done exit goes to stop, which still ends the performance, holding that work (#909
    review)."""
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    _flow(
        made,
        "post",
        {
            "start": "write",
            "steps": {
                "write": {"performer": "writer", "next": "settle"},
                "settle": {
                    "tool": "wait-until",
                    "with": {"until": "2020-01-01T09:00Z"},
                    "next": "stop",
                },
            },
        },
    )
    last = run_flow(made, "post")
    assert len(runs_of(made, last.performance_id)) == 2
    assert (last.step, last.outcome) == ("settle", "succeeded")
    assert _ended(made, last.performance_id) == "stopped"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") != "written\n"


def test_a_tool_steps_exit_routed_to_land_lands_the_work_through_the_landing_check(
    repo: Repo,
) -> None:
    # spec: flows, "A step's work goes on by its exit"; lineage, "The landing lists every exit on
    # its path": the tool step's done exit lands writer's work, with no step after it to run.
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "fixer", INIT, OK)
    _flow(
        made,
        "post",
        {
            "start": "write",
            "steps": {
                "write": {"performer": "writer", "next": "settle"},
                "settle": {
                    "tool": "wait-until",
                    "with": {"until": "2020-01-01T09:00Z"},
                    "next": {"done": "land", "failed": "fix"},
                },
                "fix": {"performer": "fixer"},
            },
        },
    )
    last = run_flow(made, "post")
    writer, _ = runs_of(made, last.performance_id)
    assert _ended(made, last.performance_id) == "completed"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"
    [accepted] = [data for topic, data in events(made, writer) if topic == "Run.ChangesAccepted"]
    *path, landed = accepted["_lineage"]["approvals"]
    assert [(entry["step"], entry["exit"]) for entry in path] == [
        ("write", "done"),
        ("settle", "done"),
    ]
    assert path[1]["actor"]["kind"] == "system"
    assert (landed["role"], landed["landing"]) == ("troupe", {"outcome": "clean"})


def test_a_failed_exit_routed_to_discard_discards_the_work_and_ends_rejected(repo: Repo) -> None:
    from troupe.core.workspaces import worktree_path

    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, FAIL)
    _flow(
        made,
        "post",
        {
            "start": "write",
            "steps": {
                "write": {"performer": "writer", "next": "review"},
                "review": {"performer": "reviewer", "next": {"failed": "discard"}},
            },
        },
    )
    last = run_flow(made, "post")
    writer, reviewer = runs_of(made, last.performance_id)
    assert _ended(made, last.performance_id) == "rejected"
    # As troupe discard does: the run holding the work so far is discarded, and no worktree is
    # left.
    assert "Run.ChangesDiscarded" in [topic for topic, _ in events(made, reviewer)]
    for run in (writer, reviewer):
        assert not worktree_path(repo.path, run).exists()
    assert not (repo.path / "src" / "a.txt").exists() or (
        (repo.path / "src" / "a.txt").read_text(encoding="utf-8") != "written\n"
    )


POST: dict[str, Any] = {
    "start": "write",
    "steps": {
        "write": {"performer": "writer", "next": "review"},
        "review": {
            "performer": "editor",
            "next": {"approve": "land", "amend": "rewrite", "reject": "discard", "failed": "fix"},
        },
        "rewrite": {"performer": "writer"},
        "fix": {"performer": "fixer"},
    },
}
FAILS = {"ends": "failed"}
TIMES_OUT = {"ends": "timed-out"}


def test_the_start_of_a_flow_with_named_exits_records_every_route(repo: Repo) -> None:
    # spec: performances, "The start of a flow with named exits"
    made = Harness(repo)
    actor(made, "writer", INIT, OK)
    actor(
        made,
        "editor",
        INIT,
        {"tool": {"name": "Finish", "input": {"exit": "approve", "reason": "ok"}}},
        OK,
    )
    actor(made, "fixer", INIT, OK)
    _flow(made, "post", POST)
    last = run_flow(made, "post")
    [start] = [
        data for topic, data in events(made, last.performance_id) if topic == "Performance.Started"
    ]
    assert start["start"] == "write"
    assert start["steps"]["review"]["exits"] == {
        "approve": {"lands": True},
        "amend": {"step": "rewrite"},
        "reject": {"end": "discard"},
        "failed": {"step": "fix"},
        "timeout": TIMES_OUT,
    }
    assert start["steps"]["write"]["exits"] == {
        "done": {"step": "review"},
        "failed": FAILS,
        "timeout": TIMES_OUT,
    }
    assert "next" not in start["steps"]["review"]
    assert _ended(made, last.performance_id) == "completed"


def test_a_rehearsal_shows_every_exit_and_records_nothing(repo: Repo) -> None:
    # spec: flows, "A rehearsal shows every exit"
    made = Harness(repo)
    actor(made, "writer", INIT, OK)
    actor(made, "editor", INIT, OK)
    steps: dict[str, Any] = {**POST["steps"]}
    flow = {"start": "write", "steps": steps}
    steps["review"] = {
        "performer": "editor",
        "next": {"approve": "land", "amend": "rewrite", "reject": "discard"},
    }
    del steps["fix"]
    _flow(made, "post", flow)
    before = snapshot(made.repo.path / ".troupe")
    parsed = m.PerformRequest.from_data({"actor": "post", "rehearse": True})
    result = asyncio.run(perform(parsed, made.session(), made.send, backends=made.backends()))
    assert result.rehearsal is not None
    assert result.rehearsal.start == "write"
    shown = {step.step_id: step.to_data()["exits"] for step in result.rehearsal.steps or []}
    assert shown == {
        "write": {"done": {"step": "review"}, "failed": FAILS, "timeout": TIMES_OUT},
        "review": {
            "approve": {"lands": True},
            "amend": {"step": "rewrite"},
            "reject": {"end": "discard"},
            "failed": FAILS,
            "timeout": TIMES_OUT,
        },
        "rewrite": {"done": {"lands": True}, "failed": FAILS, "timeout": TIMES_OUT},
    }
    assert result.run is None
    assert snapshot(made.repo.path / ".troupe") == before


def _finish(exit_: str, reason: str) -> dict[str, Any]:
    return {"tool": {"name": "Finish", "input": {"exit": exit_, "reason": reason}}}


def test_an_exit_chosen_starts_the_step_it_routes_to_naming_where_it_came_from(
    repo: Repo,
) -> None:
    # spec: flows, "An exit chosen"; performances, "A run after a named exit"
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "editor", INIT, _finish("amend", "the intro repeats itself"), OK)
    actor(made, "fixer", INIT, OK)
    _flow(made, "post", POST)
    last = run_flow(made, "post")
    writer, editor, rewriter = runs_of(made, last.performance_id)
    [exited] = [data for topic, data in events(made, editor) if topic == "Run.Exited"]
    assert (exited["exit"], exited["reason"]) == ("amend", "the intro repeats itself")
    started = _started(made, rewriter)
    assert (started["step"], started["seq"]) == ("rewrite", 3)
    assert started["came_from"] == {"run": editor, "exit": "amend"}
    assert _started(made, editor)["came_from"] == {"run": writer, "exit": "done"}
    assert _ended(made, last.performance_id) == "completed"


def test_a_branch_not_taken_doesnt_run_and_the_exit_lands_the_work(repo: Repo) -> None:
    # spec: flows, "A branch not taken"
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "editor", INIT, _finish("approve", "it reads well"), OK)
    actor(made, "fixer", INIT, OK)
    _flow(made, "post", POST)
    last = run_flow(made, "post")
    runs = runs_of(made, last.performance_id)
    assert [_started(made, run)["step"] for run in runs] == ["write", "review"]
    assert _ended(made, last.performance_id) == "completed"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"


def test_the_landing_lists_every_exit_on_its_path_before_troupe_s_approval(repo: Repo) -> None:
    # spec: lineage, "The landing of a flow with named exits"
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "editor", INIT, _finish("approve", "it reads well"), OK)
    actor(made, "fixer", INIT, OK)
    _flow(made, "post", POST)
    last = run_flow(made, "post")
    writer, editor = runs_of(made, last.performance_id)
    [accepted] = [data for topic, data in events(made, editor) if topic == "Run.ChangesAccepted"]
    approvals = accepted["_lineage"]["approvals"]
    path = [(entry["step"], entry["visit"], entry["exit"]) for entry in approvals[:-1]]
    assert path == [("write", 1, "done"), ("review", 1, "approve")]
    assert [entry["actor"]["id"] for entry in approvals[:-1]] == ["writer", "editor"]
    assert all(entry["actor"]["kind"] == "agent" for entry in approvals[:-1])
    assert approvals[-1]["role"] == "troupe"
    assert (approvals[-1]["landing"], "exit" in approvals[-1]) == ({"outcome": "clean"}, False)
    # The acceptance is the only event with approvals (spec: lineage, "Between steps").
    with_approvals = [
        topic
        for run in (writer, editor, last.performance_id)
        for topic, data in events(made, run)
        if data.get("_lineage", {}).get("approvals")
    ]
    assert with_approvals == ["Run.ChangesAccepted"]
