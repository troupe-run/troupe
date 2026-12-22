"""A flow's steps by id in what a performance records, in process against a real git theatre: each
step's exit, what the performance's start records of its path, and where a later run came from
(spec: flows, "Every step's run records the exit it took"; performances, "A performance's start is
recorded with its first run's start", "A run's start names its step"; flow-steps-map design D3 to
D5)."""

import json
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from flowtesting import FAIL, actor, events, flow, run_flow, runs_of
from gitrepo import Repo
from protocol_schemas import PROTOCOL_BASE, SCRIPTED, validator_for
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from troupe.core.runners.limits import RunLimits

SHORT = RunLimits(start_timeout=10.0, cancel_grace=2.0, run_timeout=20.0)
EXITED = validator_for(PROTOCOL_BASE + "events/run-exited.schema.json", SCRIPTED)
FAILS = {"ends": "failed"}
TIMES_OUT = {"ends": "timed-out"}
"""An unrouted failed ends the performance failed, and an unrouted timeout timed-out (step-exits
design D7)."""


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _event(made: Harness, stream: str, topic: str) -> dict[str, Any]:
    [found] = [data for name, data in events(made, stream) if name == topic]
    return found


def _exit(made: Harness, run: str) -> dict[str, Any]:
    """The run's Run.Exited as recorded: its exit and reason. Its lineage names who chose it: the
    agent, as its end's does, for an exit its run took by succeeding, and troupe for failed and
    timeout (step-exits design D4)."""
    found = _event(made, run, "Run.Exited")
    chooser = found["_lineage"]["actor"]
    if found["exit"] in ("failed", "timeout"):
        assert chooser["kind"] == "system"
    else:
        assert chooser == _event(made, run, "Run.Ended")["_lineage"]["actor"]
        assert chooser["kind"] == "agent"
    return {key: found[key] for key in ("exit", "reason") if key in found}


def _two_steps(made: Harness, first: dict[str, Any] | None = None) -> None:
    """The flow ``review``: ``write`` by writer (with ``first``), then ``review`` by reviewer."""
    flow(
        made,
        "review",
        [
            {"id": "write", "actor": "writer", **(first or {})},
            {"id": "review", "actor": "reviewer"},
        ],
    )


# Requirement: Every step's run records the exit it took


def test_a_step_that_times_out_exits_timeout_and_the_next_step_doesnt_start(repo: Repo) -> None:
    # spec: flows, "A step that times out"
    made = Harness(repo, limits=SHORT)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), {"hang": True})
    actor(made, "reviewer", INIT, OK)
    _two_steps(made, {"timeout": "1s"})
    last = run_flow(made, "review")
    [writer] = runs_of(made, last.performance_id)
    assert (last.step, last.seq, last.outcome) == ("write", 1, "timed-out")
    topics = [topic for topic, _ in events(made, writer)]
    assert topics[-2:] == ["Run.Ended", "Run.Exited"]
    assert _event(made, writer, "Run.Ended")["outcome"]["outcome"] == "timed-out"
    assert _exit(made, writer) == {"exit": "timeout"}
    assert "Run.ChangesAccepted" not in topics
    assert "Run.ChangesDiscarded" not in topics
    assert _event(made, last.performance_id, "Performance.Ended")["outcome"] == "timed-out"
    # write's work is held, not landed: the person's files are as they were.
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") != "written\n"


def test_a_step_that_fails_exits_failed_with_its_reason(repo: Repo) -> None:
    # spec: flows, "A step that fails"
    made = Harness(repo)
    actor(made, "writer", INIT, FAIL)
    actor(made, "reviewer", INIT, OK)
    _two_steps(made)
    last = run_flow(made, "review")
    [writer] = runs_of(made, last.performance_id)
    ended = _event(made, writer, "Run.Ended")["outcome"]
    assert ended["outcome"] == "failed"
    exited = _exit(made, writer)
    assert exited == {"exit": "failed", "reason": ended["error"]["code"]}
    assert _event(made, last.performance_id, "Performance.Ended")["outcome"] == "failed"


def test_each_exit_recorded_is_valid_against_its_schema(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, FAIL)
    _two_steps(made)
    last = run_flow(made, "review")
    writer, reviewer = runs_of(made, last.performance_id)
    store = made.backends().event_store(made.session())
    for run, exit_ in ((writer, "done"), (reviewer, "failed")):
        [record] = [r for r in store.history(UUID(run)) if r.topic.endswith(":Run.Exited")]
        data = {**json.loads(record.state), "lineage": record.lineage}
        assert list(EXITED.iter_errors(data)) == []
        assert data["exit"] == exit_


# Requirement: A performance's start is recorded with its first run's start


def test_the_start_of_a_flows_performance(repo: Repo) -> None:
    # spec: performances, "The start of a flow's performance"
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, OK, approvers=["director"])
    _two_steps(made)
    last = run_flow(made, "review")
    start = _event(made, last.performance_id, "Performance.Started")
    assert start["performed"] == {"kind": "flow", "name": "review"}
    assert start["start"] == "write"
    assert start["steps"] == {
        "write": {
            "performer": "writer",
            "exits": {"done": {"step": "review"}, "failed": FAILS, "timeout": TIMES_OUT},
            "approvers": {"value": ["troupe", "director"], "source": "default"},
        },
        "review": {
            "performer": "reviewer",
            "exits": {"done": {"lands": True}, "failed": FAILS, "timeout": TIMES_OUT},
            "approvers": {"value": ["director"], "source": "actor"},
        },
    }


# Requirement: A run's start names its step


def test_a_flows_second_run_names_its_step_seq_and_where_it_came_from(repo: Repo) -> None:
    # spec: performances, "A flow's second run"
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, OK)
    _two_steps(made)
    last = run_flow(made, "review")
    writer, reviewer = runs_of(made, last.performance_id)
    first = _event(made, writer, "Run.Started")
    assert (first["step"], first["seq"]) == ("write", 1)
    assert "came_from" not in first
    second = _event(made, reviewer, "Run.Started")
    assert (second["step"], second["seq"]) == ("review", 2)
    assert second["came_from"] == {"run": writer, "exit": "done"}
    assert second["_lineage"]["performance"] == first["_lineage"]["performance"]
    assert second["_lineage"]["performance"] == last.performance_id
