"""A step of several exits, whose agent chooses one with Finish, in process against a real git
theatre through the scripted runner: the exit chosen routes the performance, its reason is recorded,
a run that chooses none fails, and a result that names an exit run/start didn't offer breaks the
protocol (spec: step-tools, "Finish chooses the step's exit"; flows, "A step's exits are named";
step-exits design D3, D4)."""

import asyncio
import dataclasses
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from configrecording import record_change
from flowtesting import ADA, actor, direction_of, events, run_flow, runs_of, settle
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core import interim
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.errors import TroupeError
from troupe.core.runs.perform import perform
from troupe.core.runs.resume import resume


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _finish(exit_: str, reason: str = "the tests pass") -> dict[str, Any]:
    return {"tool": {"name": "Finish", "input": {"exit": exit_, "reason": reason}}}


def _review_flow(made: Harness) -> None:
    """``write`` goes on to ``review``, whose agent chooses ``done`` (land) or ``reject``
    (discard)."""
    store = git_service(made.repo, env={**ADA, **made.env})
    flow = {
        "start": "write",
        "steps": {
            "write": {"performer": "writer", "next": "review"},
            "review": {"performer": "reviewer", "next": {"done": "land", "reject": "discard"}},
        },
    }
    record_change(store, [(["flows", "post"], flow)])
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("config")


def _found(made: Harness, stream: str, topic: str) -> dict[str, Any]:
    [found] = [data for name, data in events(made, stream) if name == topic]
    return found


def _exited(made: Harness, run: str) -> dict[str, Any]:
    """The run's Run.Exited: the agent's, when it chose the exit, and troupe's for failed
    (step-exits design D4)."""
    found = _found(made, run, "Run.Exited")
    kind = "system" if found["exit"] in ("failed", "timeout") else "agent"
    assert found["_lineage"]["actor"]["kind"] == kind
    return {key: found[key] for key in ("exit", "reason") if key in found}


def test_the_exit_finish_chose_routes_the_performance_with_its_reason(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, _finish("done", "fine"), _finish("reject", "it breaks main"), OK)
    _review_flow(made)
    last = run_flow(made, "post")
    _, reviewer = runs_of(made, last.performance_id)
    # The later call replaced the earlier: the last choice is the one taken.
    assert _exited(made, reviewer) == {"exit": "reject", "reason": "it breaks main"}
    assert _found(made, last.performance_id, "Performance.Ended")["outcome"] == "rejected"
    # Its work is discarded, not landed: the person's files are as they were.
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") != "written\n"


def test_a_step_of_several_exits_is_told_them_and_to_call_finish(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, OK)
    actor(made, "reviewer", INIT, _finish("done"), OK)
    _review_flow(made)
    last = run_flow(made, "post")
    writer, reviewer = runs_of(made, last.performance_id)
    told = direction_of(made, reviewer)
    assert "by its exits: done or reject" in told
    assert "call the Finish tool" in told
    # A step of one exit isn't told of any.
    assert "Finish" not in direction_of(made, writer)
    assert _exited(made, reviewer) == {"exit": "done", "reason": "the tests pass"}
    assert _found(made, last.performance_id, "Performance.Ended")["outcome"] == "completed"


def test_a_run_of_several_exits_that_chooses_none_exits_failed(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, OK)
    _review_flow(made)
    last = run_flow(made, "post")
    _, reviewer = runs_of(made, last.performance_id)
    assert _found(made, reviewer, "Run.Ended")["outcome"]["outcome"] == "succeeded"
    assert _exited(made, reviewer) == {"exit": "failed", "reason": "exit-not-chosen"}
    assert _found(made, last.performance_id, "Performance.Ended")["outcome"] == "failed"


def test_a_result_choosing_an_exit_run_start_didnt_offer_breaks_the_protocol(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, OK)
    chose = {"event": {**OK["event"], "exit": {"exit": "publish", "reason": "made up"}}}
    actor(made, "reviewer", INIT, chose)
    _review_flow(made)
    last = run_flow(made, "post")
    _, reviewer = runs_of(made, last.performance_id)
    ended = _found(made, reviewer, "Run.Ended")["outcome"]
    assert ended["outcome"] == "crashed"
    assert (
        "exit 'publish', which run/start didn't offer (done, reject)" in ended["error"]["problem"]
    )
    assert _exited(made, reviewer)["exit"] == "failed"


def test_a_result_choosing_an_exit_when_none_were_offered_breaks_the_protocol(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, {"event": {**OK["event"], "exit": {"exit": "done", "reason": "x"}}})
    actor(made, "reviewer", INIT, OK)
    _review_flow(made)
    last = run_flow(made, "post")
    [writer] = runs_of(made, last.performance_id)
    ended = _found(made, writer, "Run.Ended")["outcome"]
    assert ended["outcome"] == "crashed"
    assert "but run/start offered no exits" in ended["error"]["problem"]


@pytest.mark.parametrize("rehearse", [False, True])
def test_a_step_of_several_exits_on_a_runner_without_step_tools_is_refused_before_it_starts(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, rehearse: bool
) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, OK)
    actor(made, "reviewer", INIT, OK)
    _review_flow(made)
    scripted = interim.RUNNERS["scripted"]
    monkeypatch.setitem(interim.RUNNERS, "scripted", replace(scripted, step_tools=False))
    parsed = m.PerformRequest.from_data({"actor": "post", "rehearse": rehearse})
    with pytest.raises(TroupeError) as caught:
        asyncio.run(perform(parsed, made.session(), made.send, backends=made.backends()))
    assert caught.value.code == "performance.runner-lacks-step-tools"
    assert caught.value.details == {"actor": "reviewer", "runner": "scripted", "step": "review"}
    assert "Step review can exit several ways (done, reject)" in caught.value.problem


NOW = datetime(2026, 12, 5, 3, 22, tzinfo=UTC)
WAIT = {"tool": {"name": "wait", "input": {"for": "10m"}, "callId": "c7"}}


class _Clocked(Harness):
    """A harness whose sessions read ``now``, which a test moves on."""

    now: datetime = NOW

    def session(self) -> Session:
        return dataclasses.replace(super().session(), clock=lambda: self.now)


@pytest.mark.parametrize(
    ("after", "exited", "outcome"),
    [
        ([], {"exit": "failed", "reason": "exit-not-chosen"}, "failed"),
        (
            [_finish("reject", "on reflection")],
            {"exit": "reject", "reason": "on reflection"},
            "rejected",
        ),
    ],
    ids=["none-after", "chosen-after"],
)
def test_a_choice_made_before_a_pause_doesnt_carry_over_to_the_part_after_it(
    repo: Repo, after: list[dict[str, Any]], exited: dict[str, str], outcome: str
) -> None:
    # spec: step-tools, "Chosen before a pause"
    made = _Clocked(repo)
    actor(made, "writer", INIT, OK)
    actor(made, "reviewer", INIT, _finish("done"), WAIT, *after, OK, tools=["wait"])
    _review_flow(made)
    paused = run_flow(made, "post")
    assert paused.state == "waiting"
    made.now = NOW + timedelta(minutes=10)
    settle(made, resume, m.ResumeRequest.from_data({"run": paused.performance_id}))
    _, reviewer = runs_of(made, paused.performance_id)
    assert _exited(made, reviewer) == exited
    assert _found(made, paused.performance_id, "Performance.Ended")["outcome"] == outcome
