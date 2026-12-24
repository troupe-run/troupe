"""Tool steps in a loop, in process against a real git theatre through the scripted runner: a
reference reads the latest visit of the step it names, performed and resumed, and a tool step that
ends in the drive routes back past a step's limit as an actor step does (spec: step-references,
"Published after two drafts"; step-visits, "The visit past the limit doesn't run"; step-loops
design D2, D3, D5).

No tool this troupe has takes a text, so the reference tests add ``publish``, a test-only tool that
takes a text and is done at once, through the tools registry's own reader."""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from flowtesting import EVERYWHERE, actor, events, flow, run_flow, runs_of, settle
from gitrepo import Repo
from runtesting import INIT, OK, Harness, committed
from runtesting import script as scripted
from troupe.core import tools
from troupe.core.client import messages as m
from troupe.core.runs.answer import answer
from troupe.core.runs.resume import resume
from troupe.core.tools import running

SUMMARY = {"summary": {"type": "text"}}
WRITER = {
    "actor": "writer",
    "runner": "scripted",
    "effectCheck": {"kind": "none"},
    "effects": EVERYWHERE,
    "workspace": "worktree",
    "outputs": SUMMARY,
}
PUBLISH = {
    "name": "publish",
    "description": "Publish a text.",
    "pauses": False,
    "inputs": {"text": {"description": "The text.", "required": True, "value": {"type": "text"}}},
    "outputs": {},
}


# write's way out of its loop with tick, which it never takes.
WAY_OUT = {"approve": "land", "done": "tick"}


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


@pytest.fixture
def publish(monkeypatch: pytest.MonkeyPatch) -> None:
    """``publish`` available: it takes a text and is done at once."""
    declared = tools.read_declaration(PUBLISH, where="test")
    real_problem, real_declaration, real_start = tools.problem, tools.declaration, running.start

    def problem(name: str) -> str | None:
        return None if name == "publish" else real_problem(name)

    def declaration(name: str) -> tools.Declaration:
        return declared if name == "publish" else real_declaration(name)

    def start(name: str, inputs: Mapping[str, Any], context: Any) -> Any:  # noqa: ANN401
        return running.Done({}) if name == "publish" else real_start(name, inputs, context)

    monkeypatch.setattr(tools, "problem", problem)
    monkeypatch.setattr(tools, "declaration", declaration)
    monkeypatch.setattr(running, "start", start)


def _draft(script: Path, draft: str) -> None:
    """The script ``writer`` reads at its run's start: it sets ``summary`` to ``draft``."""
    output = {"tool": {"name": "Output", "input": {"name": "summary", "value": draft}}}
    script.write_text(json.dumps(scripted(INIT, output, OK)["script"]), encoding="utf-8")


def _drafts(made: Harness, script: Path, after_yes: dict[str, Any]) -> str:
    """``write``, then an ask whose ``no`` goes back to it and whose ``yes`` goes to
    ``after_yes``: performed, and answered ``no`` once, so ``write`` runs twice, its second run
    setting ``summary`` to "second draft". The performance's id."""
    _draft(script, "first draft")
    made.configure({**WRITER, "options": {"scriptPath": str(script)}})
    ask: dict[str, Any] = {
        "id": "confirm",
        "tool": "ask",
        "with": {"headline": "Publish it?", "synopsis": "See it.", "answer": {"type": "yes-no"}},
        "next": {"yes": after_yes["id"], "no": "write"},
    }
    publish: dict[str, Any] = {
        "id": "publish",
        "tool": "publish",
        "with": {"text": {"step": "write", "output": "summary"}},
    }
    steps: list[dict[str, Any]] = [{"id": "write", "actor": "writer"}, ask]
    steps += [after_yes, publish] if after_yes["id"] != "publish" else [publish]
    flow(made, "post", steps)
    performance = run_flow(made, "post").performance_id
    _draft(script, "second draft")
    settle(
        made,
        answer,
        m.AnswerRequest.from_data({"run": performance, "value": "no", "reason": "again"}),
    )
    settle(
        made,
        answer,
        m.AnswerRequest.from_data({"run": performance, "value": "yes", "reason": "ok"}),
    )
    return performance


def _published(made: Harness, performance: str) -> dict[str, Any]:
    [(topic, started), *_] = events(made, runs_of(made, performance)[-1])
    assert topic == "Run.Started"
    assert started["step"] == "publish"
    inputs: dict[str, Any] = started["tool"]["inputs"]
    return inputs


def _ended(made: Harness, performance: str) -> str:
    return str(dict(events(made, performance))["Performance.Ended"]["outcome"])


@pytest.mark.usefixtures("publish")
def test_a_reference_reads_the_latest_visit_of_the_step_it_names(
    repo: Repo, tmp_path: Path
) -> None:
    # spec: step-references, "Published after two drafts", performed
    made = Harness(repo)
    performance = _drafts(made, tmp_path / "writer.json", {"id": "publish"})
    assert _published(made, performance)["text"] == {"type": "text", "value": "second draft"}
    assert _ended(made, performance) == "completed"


@pytest.mark.usefixtures("publish")
def test_a_resumed_reference_reads_the_latest_visit_of_the_step_it_names(
    repo: Repo, tmp_path: Path
) -> None:
    # spec: step-references, "Published after two drafts", resumed: it waits before publishing
    made = Harness(repo)
    hold = {"id": "hold", "tool": "wait", "with": {"for": "1h"}, "next": "publish"}
    performance = _drafts(made, tmp_path / "writer.json", hold)
    request = m.ResumeRequest.from_data({"run": performance, "now": True, "reason": "go on"})
    settle(made, resume, request)
    assert _published(made, performance)["text"] == {"type": "text", "value": "second draft"}
    assert _ended(made, performance) == "completed"


def test_a_tool_step_routed_back_past_the_limit_ends_the_flow_failed(repo: Repo) -> None:
    # spec: step-visits, "The visit past the limit doesn't run", from a tool step done in the drive
    # (#931 review): write finishes done, on to tick, which is done at once, back to write.
    made = Harness(repo)
    done = {"tool": {"name": "Finish", "input": {"exit": "done", "reason": "written"}}}
    actor(made, "writer", INIT, done, OK)
    tick = {"id": "tick", "tool": "wait", "with": {"for": "0s"}, "next": "write"}
    flow(made, "post", [{"id": "write", "actor": "writer", "visits": 1, "next": WAY_OUT}, tick])
    performance = run_flow(made, "post").performance_id
    started = [
        (u["step"], u["visit"])
        for u in made.updates
        if u.get("kind") == "started" and u["performanceId"] == performance
    ]
    assert started == [("write", 1), ("tick", 1)]
    [exited] = [
        data
        for topic, data in events(made, runs_of(made, performance)[-1])
        if topic == "Run.Exited"
    ]
    assert (exited["exit"], exited["reason"]) == ("failed", "visit-limit")
    assert exited["visitLimit"] == {"step": "write", "visit": 2, "limit": 1, "chose": "done"}
    assert _ended(made, performance) == "failed"
