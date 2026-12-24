"""A step whose performer is a role runs the agent that holds it, in process against a real git
theatre through the scripted runner: the start records the role and its agent, the run is the
agent's, offered Finish with the step's exits, its exit records the role with holder: true whoever
took it, and the landing's approvals carry them (spec: flows, "A role's step runs the agent that
holds it", "A role's step records the role on its exit", "Perform names each step as it starts";
performances, "A performance's start records a role's step's agent"; lineage, "A role's step's
exit approval is in the role, by its holder"; agent-roles design D1, D2, D7, D8)."""

import dataclasses
import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from configrecording import record_change
from flowtesting import ADA, FAIL, actor, direction_of, events, run_flow, runs_of, settle
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from sourcetesting import FakeSource
from storetesting import git_service
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.runs.answer import answer
from troupe.core.runs.resume import resume

EDITOR = {"editor": {"description": "Edits drafts"}}


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _finish(exit_: str, reason: str = "reads well") -> dict[str, Any]:
    return {"tool": {"name": "Finish", "input": {"exit": exit_, "reason": reason}}}


def _publish(made: Harness) -> None:
    """``write`` by ``writer`` goes on to ``review``, performed by the role ``editor``, which lands
    on ``approve`` and discards on ``reject``."""
    store = git_service(made.repo, env={**ADA, **made.env})
    flow = {
        "start": "write",
        "steps": {
            "write": {"performer": "writer", "next": "review"},
            "review": {"performer": "editor", "next": {"approve": "land", "reject": "discard"}},
        },
    }
    record_change(store, [(["flows", "publish"], flow)])
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("config")


def _cast(made: Harness, *editor_steps: dict[str, Any]) -> None:
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "claude-editor", INIT, *editor_steps, roles=EDITOR, holds=["editor"])
    _publish(made)


def _found(made: Harness, stream: str, topic: str) -> dict[str, Any]:
    [found] = [data for name, data in events(made, stream) if name == topic]
    return found


def test_a_roles_step_runs_its_agent_offered_finish_with_the_steps_exits(repo: Repo) -> None:
    made = Harness(repo)
    _cast(made, _finish("approve"), OK)
    last = run_flow(made, "publish")
    _, review = runs_of(made, last.performance_id)
    assert _found(made, review, "Run.Started")["actor"] == "claude-editor"
    told = direction_of(made, review)
    assert "by its exits: approve or reject" in told
    started = [u for u in made.updates if u.get("kind") == "started" and u["runId"] == review]
    assert started[0]["actor"] == "claude-editor"
    assert started[0]["role"] == "editor"


def test_the_start_records_the_role_and_the_agent_that_held_it(repo: Repo) -> None:
    made = Harness(repo)
    _cast(made, _finish("approve"), OK)
    last = run_flow(made, "publish")
    steps = _found(made, last.performance_id, "Performance.Started")["steps"]
    assert steps["review"]["performer"] == "editor"
    assert steps["review"]["role"] == "editor"
    assert steps["review"]["actor"] == "claude-editor"
    assert "role" not in steps["write"]
    assert "actor" not in steps["write"]


def test_the_agents_exit_records_the_role_with_holder_true(repo: Repo) -> None:
    made = Harness(repo)
    _cast(made, _finish("approve"), OK)
    last = run_flow(made, "publish")
    write_run, review = runs_of(made, last.performance_id)
    exited = _found(made, review, "Run.Exited")
    assert (exited["exit"], exited["role"], exited["holder"]) == ("approve", "editor", True)
    assert exited["_lineage"]["actor"] == {
        "kind": "agent",
        "id": "claude-editor",
        "source": "troupe",
    }
    assert "role" not in _found(made, write_run, "Run.Exited")


def test_troupes_failed_at_a_roles_step_records_the_role_with_holder_true(repo: Repo) -> None:
    made = Harness(repo)
    _cast(made, FAIL)
    last = run_flow(made, "publish")
    _, review = runs_of(made, last.performance_id)
    exited = _found(made, review, "Run.Exited")
    assert (exited["exit"], exited["role"], exited["holder"]) == ("failed", "editor", True)
    assert exited["_lineage"]["actor"]["kind"] == "system"


def test_the_landings_approvals_carry_the_role_steps_role_and_holder(repo: Repo) -> None:
    made = Harness(repo)
    _cast(made, _finish("approve"), OK)
    last = run_flow(made, "publish")
    approvals = [
        approval
        for stream in (last.performance_id, *runs_of(made, last.performance_id))
        for _, data in events(made, stream)
        for approval in data["_lineage"].get("approvals") or []
        if "step" in approval
    ]
    by_step = {approval["step"]: approval for approval in approvals}
    assert by_step["review"]["role"] == "editor"
    assert by_step["review"]["holder"] is True
    assert by_step["review"]["actor"]["id"] == "claude-editor"
    assert "role" not in by_step["write"]


def test_a_performance_carried_on_runs_the_agent_that_held_the_role_at_its_start(
    repo: Repo,
) -> None:
    made = _Clocked(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "claude-editor", INIT, _finish("approve"), OK, roles=EDITOR, holds=["editor"])
    actor(made, "gpt-editor", INIT, _finish("approve"), OK)
    store = git_service(made.repo, env={**ADA, **made.env})
    asked = {
        **QUESTION,
        "answer": {"type": "yes-no"},
        "recommendation": {"answer": "yes", "rationale": "it reads well"},
    }
    ask = {"tool": "ask", "with": asked, "next": "review"}
    flow = {
        "start": "write",
        "steps": {
            "write": {"performer": "writer", "next": "check"},
            "check": ask,
            "review": {"performer": "editor", "next": {"approve": "land", "reject": "discard"}},
        },
    }
    record_change(store, [(["flows", "publish"], flow)])
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("config")
    waiting = run_flow(made, "publish")
    # The role moves to gpt-editor in one change while the performance waits at check's question.
    record_change(
        store,
        [
            (["actors", "claude-editor", "roles"], []),
            (["actors", "gpt-editor", "roles"], ["editor"]),
        ],
    )
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("move editor")
    request = {"run": waiting.performance_id, "value": "yes", "reason": "go on"}
    settle(made, answer, m.AnswerRequest.from_data(request))
    review = runs_of(made, waiting.performance_id)[-1]
    assert _found(made, review, "Run.Started")["actor"] == "claude-editor"


NOW = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
QUESTION: dict[str, Any] = {
    "headline": "Keep the v1 flag or drop it?",
    "synopsis": "Nothing in the theatre reads --v1 any more.",
    "answer": {"type": "choice", "options": [{"label": "keep"}, {"label": "drop"}]},
    "recommendation": {"answer": "drop", "rationale": "nobody passes it"},
}


class _Clocked(Harness):
    """A harness whose sessions read ``now``, on a machine in Sydney."""

    now: datetime = NOW

    def session(self) -> Session:
        return dataclasses.replace(super().session(), clock=lambda: self.now, zone=self._zone)

    def _zone(self, env: Mapping[str, str]) -> ZoneInfo:
        return ZoneInfo("Australia/Sydney")


def test_a_question_deadline_at_a_roles_step_records_the_role_with_holder_true(
    repo: Repo,
) -> None:
    # The agent asks mid-step, and the hour runs out: troupe takes timeout, in the role (#910
    # review; agent-roles design D8).
    made = _Clocked(repo)
    asks = {"tool": {"name": "ask", "input": json.dumps(QUESTION), "callId": "q1"}}
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(
        made,
        "claude-editor",
        INIT,
        asks,
        OK,
        roles=EDITOR,
        holds=["editor"],
        tools=["ask"],
        questions={"timeout": "1h"},
    )
    _publish(made)
    paused = run_flow(made, "publish")
    made.now = NOW + timedelta(hours=1)
    settle(made, resume, m.ResumeRequest.from_data({"run": paused.performance_id}))
    _, review = runs_of(made, paused.performance_id)
    exited = _found(made, review, "Run.Exited")
    assert (exited["exit"], exited["role"], exited["holder"]) == ("timeout", "editor", True)
    assert exited["_lineage"]["actor"]["kind"] == "system"


class _Sourced(_Clocked):
    """A clocked harness whose sessions ask ``github``."""

    github: FakeSource

    def session(self) -> Session:
        return dataclasses.replace(super().session(), sources=self.github.checkers)


def test_a_wait_for_deadline_at_a_roles_step_records_the_role_with_holder_true(
    repo: Repo,
) -> None:
    made = _Sourced(repo)
    made.github = FakeSource(lambda: made.now)
    made.github.open(12)
    call = {"source": "github", "pr": 12, "transition": "merged"}
    waits = {"tool": {"name": "wait-for", "input": call, "callId": "w1"}}
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(
        made,
        "claude-editor",
        INIT,
        waits,
        OK,
        roles=EDITOR,
        holds=["editor"],
        tools=["wait-for"],
        waitFor={"timeout": "2h"},
    )
    _publish(made)
    paused = run_flow(made, "publish")
    made.now = NOW + timedelta(hours=2)
    settle(made, resume, m.ResumeRequest.from_data({"run": paused.performance_id}))
    _, review = runs_of(made, paused.performance_id)
    exited = _found(made, review, "Run.Exited")
    assert (exited["exit"], exited["role"], exited["holder"]) == ("timeout", "editor", True)
    assert exited["_lineage"]["actor"]["kind"] == "system"
