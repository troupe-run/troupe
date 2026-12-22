"""Tool steps in a flow, in process against a real git theatre: a wait that pauses stops perform,
one due at once lets the flow go on, the work passes through it to the next step, and the last
actor step's work lands at the flow's end (spec: tools, pauses, flows; pause-and-resume design
D5, D7, D12, D13)."""

import asyncio
import dataclasses
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from flowtesting import actor, direction_of, events, flow, run_flow, runs_of
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.runs.perform import perform

NOW = datetime(2026, 12, 5, 3, 22, tzinfo=UTC)


class _Clocked(Harness):
    """A harness whose sessions read a fixed clock."""

    def session(self) -> Session:
        return dataclasses.replace(super().session(), clock=lambda: NOW)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _writer_and_reviewer(made: Harness) -> None:
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK)


def _topics(made: Harness, stream: str) -> list[str]:
    return [topic for topic, _ in events(made, stream)]


# Requirement: Perform exits 4 at a pause; A pause is recorded with its cue


def test_a_flow_that_pauses_stops_at_the_wait_with_its_cue(repo: Repo) -> None:
    made = _Clocked(repo)
    _writer_and_reviewer(made)
    flow(
        made,
        "review",
        [{"actor": "writer"}, {"tool": "wait", "with": {"for": "10m"}}, {"actor": "reviewer"}],
    )
    last = run_flow(made, "review")
    assert last.state == "waiting"
    assert (last.step, last.seq) == ("wait", 2)
    assert last.tool is not None
    assert last.tool.name == "wait"
    writer, wait = runs_of(made, last.performance_id)
    assert wait == last.run_id
    # writer's work went on; reviewer never started; the performance has no end.
    assert "Run.ChangesApproved" in _topics(made, writer)
    assert _topics(made, wait) == ["Run.Started", "Run.Paused"]
    [_, (_, paused)] = events(made, wait)
    due = datetime.fromisoformat(paused["cue"]["until"])
    assert due == NOW.replace(minute=32)
    assert "Performance.Ended" not in _topics(made, last.performance_id)
    sent = [u for u in made.updates if u.get("kind") == "paused"]
    assert [(u["step"], u["seq"], u["steps"], u["tool"]) for u in sent] == [("wait", 2, 3, "wait")]
    started = [u for u in made.updates if u.get("kind") == "started"]
    assert [u.get("actor") or u.get("tool") for u in started] == ["writer", "wait"]
    # The person's files are unchanged while it waits.
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") != "reviewed\n"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") != "written\n"


# Requirement: A tool step passes the work before it on; A tool step's output is its brief


def test_a_wait_due_at_once_passes_the_work_on_and_the_flow_lands(repo: Repo) -> None:
    made = _Clocked(repo)
    _writer_and_reviewer(made)
    flow(
        made,
        "review",
        [{"actor": "writer"}, {"tool": "wait", "with": {"for": "0s"}}, {"actor": "reviewer"}],
    )
    last = run_flow(made, "review")
    writer, wait, reviewer = runs_of(made, last.performance_id)
    assert last.run_id == reviewer
    assert _topics(made, wait) == ["Run.Started", "Run.Ended", "Run.Exited"]
    # reviewer's worktree was built on writer's work: the wait held none.
    [(_, started), *_] = events(made, reviewer)
    assert started["workspace"]["builtOn"] == writer
    told = direction_of(made, reviewer)
    assert "Step wait for 0s: succeeded." in told
    assert "wait, succeeded: .troupe/performance/2-wait/" in told
    # Both actors' work landed at reviewer's gate.
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "reviewed\n"
    *_, (ended, end) = events(made, last.performance_id)
    assert (ended, end["outcome"]) == ("Performance.Ended", "completed")


def test_a_flow_of_a_wait_alone_completes_with_nothing_to_keep(repo: Repo) -> None:
    made = _Clocked(repo)
    flow(made, "pause", [{"tool": "wait", "with": {"for": "0s"}}])
    last = run_flow(made, "pause")
    assert last.state == "ended"
    assert last.output is not None
    assert last.output["early"] == {"type": "yes-no", "value": "no"}
    *_, (ended, end) = events(made, last.performance_id)
    assert (ended, end["outcome"]) == ("Performance.Ended", "completed")
    [(_, wait_end)] = [e for e in events(made, last.run_id) if e[0] == "Run.Ended"]
    # The performance's end is in the same batch as the wait's.
    store_lineages = {
        e["_lineage"]["change"] for t, e in events(made, last.performance_id) if t.endswith("Ended")
    }
    assert wait_end["_lineage"]["change"] in store_lineages


# Requirement: Approving the last actor step before tool steps keeps its work at the end


def test_troupe_approves_the_last_actor_step_to_keep_at_the_end_and_it_lands(repo: Repo) -> None:
    made = _Clocked(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    flow(made, "draft", [{"actor": "writer"}, {"tool": "wait", "with": {"for": "0s"}}])
    last = run_flow(made, "draft")
    writer, wait = runs_of(made, last.performance_id)
    assert last.run_id == wait
    writer_events = events(made, writer)
    approved = dict(writer_events)["Run.ChangesApproved"]
    assert approved["atEnd"] is True
    assert approved["role"] == "troupe"
    # Landed on writer's run when the flow ended.
    assert [t for t, _ in writer_events][-1] == "Run.ChangesAccepted"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"
    *_, (ended, end) = events(made, last.performance_id)
    assert (ended, end["outcome"]) == ("Performance.Ended", "completed")


def test_a_kept_at_the_end_step_leaves_the_files_unchanged_while_it_waits(repo: Repo) -> None:
    made = _Clocked(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    flow(made, "draft", [{"actor": "writer"}, {"tool": "wait", "with": {"for": "1h"}}])
    last = run_flow(made, "draft")
    writer, _ = runs_of(made, last.performance_id)
    assert dict(events(made, writer))["Run.ChangesApproved"]["atEnd"] is True
    assert "Run.ChangesAccepted" not in _topics(made, writer)
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") != "written\n"


# Requirement: A step's gate is part of the step


def test_a_role_first_before_a_wait_is_cued_at_writers_end(repo: Repo) -> None:
    made = _Clocked(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK, approvers=["director"])
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK)
    flow(
        made,
        "review",
        [
            {"actor": "writer"},
            {"tool": "wait", "with": {"for": "10m"}},
            {"actor": "reviewer"},
        ],
    )
    last = run_flow(made, "review")
    assert (last.step, last.seq) == ("writer", 1)
    assert last.changes is not None
    assert last.changes.state == "waiting"
    assert len(runs_of(made, last.performance_id)) == 1


# Requirement: Rehearsing a flow shows its tool steps


def test_rehearsing_a_flow_shows_its_tool_step_and_records_nothing(repo: Repo) -> None:
    made = _Clocked(repo)
    _writer_and_reviewer(made)
    flow(
        made,
        "review",
        [{"actor": "writer"}, {"tool": "wait", "with": {"for": "10m"}}, {"actor": "reviewer"}],
    )
    parsed = m.PerformRequest.from_data({"actor": "review", "rehearse": True})
    result = asyncio.run(perform(parsed, made.session(), made.send, backends=made.backends()))
    assert result.rehearsal is not None
    steps = result.rehearsal.steps or []
    data: list[dict[str, Any]] = [step.to_data() for step in steps]
    assert data[1] == {
        "step": "wait",
        "tool": {"name": "wait", "inputs": {"for": {"type": "duration", "value": 600}}},
        "next": "reviewer",
        "exits": {
            "done": {"step": "reviewer"},
            "failed": {"ends": "failed"},
            "timeout": {"ends": "timed-out"},
        },
    }
    assert data[0]["actor"] == "writer"
    assert not [u for u in made.updates if u.get("kind") in ("performance-started", "started")]


def test_a_flow_starting_with_a_wait_lands_its_first_actors_work(repo: Repo) -> None:
    # The actor after a leading tool step is built on nothing: its own diff is the work so far,
    # and its gate lands it (flows, "The last step's gate lands the whole flow"; D5; #676 review).
    made = _Clocked(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    flow(made, "later", [{"tool": "wait", "with": {"for": "0s"}}, {"actor": "writer"}])
    last = run_flow(made, "later")
    _, writer = runs_of(made, last.performance_id)
    assert _topics(made, writer)[-1] == "Run.ChangesAccepted"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"
    *_, (ended, end) = events(made, last.performance_id)
    assert (ended, end["outcome"]) == ("Performance.Ended", "completed")


def test_a_flow_with_waits_around_its_actor_lands_it_at_the_end(repo: Repo) -> None:
    made = _Clocked(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    flow(
        made,
        "around",
        [
            {"tool": "wait", "with": {"for": "0s"}},
            {"actor": "writer"},
            {"tool": "wait", "with": {"for": "0s"}},
        ],
    )
    asked = m.PerformRequest.from_data({"actor": "around"})
    result = asyncio.run(perform(asked, made.session(), made.send, backends=made.backends()))
    assert result.run is not None
    last = result.run
    _, writer, wait = runs_of(made, last.performance_id)
    assert dict(events(made, writer))["Run.ChangesApproved"]["atEnd"] is True
    assert _topics(made, writer)[-1] == "Run.ChangesAccepted"
    # The result names the last run and, beside it, the work that landed (client-protocol,
    # "Perform's result names the work that landed after a tool step").
    assert last.run_id == wait
    assert result.landing is not None
    assert result.landing.run_id == writer
    assert (result.landing.to_data().get("changes") or {}).get("state") == "accepted"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"
