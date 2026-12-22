"""An ask step's answer as its exit, in process against a real git theatre: a choice or a yes-no
routed to land, discard or a step, and a plain next that exits done whatever the answer (spec:
questions, "Answering carries the performance on", "An ask step's choices are its exits";
step-exits design D5, D7)."""

from pathlib import Path
from typing import Any

import pytest

from flowtesting import actor, events, flow, run_flow, runs_of, settle
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from troupe.core.client import messages as m
from troupe.core.runs.answer import answer

HEADLINE = "Ship the writer's change?"


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _ask(answer_type: dict[str, Any], next_: object, sid: str = "confirm") -> dict[str, Any]:
    return {
        "id": sid,
        "tool": "ask",
        "with": {"headline": HEADLINE, "synopsis": "See the diff.", "answer": answer_type},
        "next": next_,
    }


KEEP_OR_THROW = {"type": "choice", "options": [{"label": "keep"}, {"label": "throw-away"}]}


def _asked(repo: Repo, *steps: dict[str, Any]) -> tuple[Harness, str]:
    """writer, who changes src/a.txt, then ``steps``: performed, waiting on the question."""
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, OK)
    flow(made, "post", [{"actor": "writer"}, *steps])
    last = run_flow(made, "post")
    assert last.state == "waiting"
    return made, last.performance_id


def _answer(made: Harness, performance: str, value: str, reason: str) -> m.AnswerResult:
    request = m.AnswerRequest.from_data({"run": performance, "value": value, "reason": reason})
    result: m.AnswerResult = settle(made, answer, request)
    return result


def _exited(made: Harness, run: str) -> dict[str, Any]:
    """The run's Run.Exited, whose lineage names the person who answered: who chose the exit
    (step-exits design D4)."""
    [found] = [data for topic, data in events(made, run) if topic == "Run.Exited"]
    assert found["_lineage"]["actor"]["kind"] == "human"
    return found


def _ended(made: Harness, performance: str) -> str:
    [found] = [data for topic, data in events(made, performance) if topic == "Performance.Ended"]
    return str(found["outcome"])


def _landed(repo: Repo) -> bool:
    landed = repo.path / "src" / "a.txt"
    return landed.exists() and landed.read_text(encoding="utf-8") == "written\n"


def test_an_answer_that_discards_records_its_exit_and_ends_rejected(repo: Repo) -> None:
    # spec: questions, "An answer that discards".
    from troupe.core.workspaces import worktree_path

    made, performance = _asked(repo, _ask(KEEP_OR_THROW, {"keep": "land", "throw-away": "discard"}))
    _answer(made, performance, "throw-away", "not this one")
    writer, confirm = runs_of(made, performance)
    exited = _exited(made, confirm)
    assert (exited["exit"], exited["reason"]) == ("throw-away", "not this one")
    assert _ended(made, performance) == "rejected"
    assert not _landed(repo)
    assert not worktree_path(repo.path, writer).exists()


def test_an_answer_that_lands_lands_the_work_kept_for_the_end(repo: Repo) -> None:
    made, performance = _asked(repo, _ask(KEEP_OR_THROW, {"keep": "land", "throw-away": "discard"}))
    _answer(made, performance, "keep", "ship it")
    _, confirm = runs_of(made, performance)
    assert _exited(made, confirm)["exit"] == "keep"
    assert _ended(made, performance) == "completed"
    assert _landed(repo)


def test_a_yes_no_answer_exits_by_its_value(repo: Repo) -> None:
    # spec: questions, "Yes or no".
    made, performance = _asked(repo, _ask({"type": "yes-no"}, {"yes": "land", "no": "discard"}))
    _answer(made, performance, "no", "not yet")
    _, ship = runs_of(made, performance)
    assert _exited(made, ship)["exit"] == "no"
    assert _ended(made, performance) == "rejected"
    assert not _landed(repo)


def test_an_answer_at_a_plain_next_exits_done_and_the_next_step_starts(repo: Repo) -> None:
    # spec: questions, "A plain next".
    made, performance = _asked(
        repo, _ask({"type": "text"}, "review", sid="notes"), {"id": "review", "actor": "reviewer"}
    )
    result = _answer(made, performance, "looks fine", "read it")
    _, notes, review = runs_of(made, performance)
    assert _exited(made, notes)["exit"] == "done"
    [started] = [data for topic, data in events(made, review) if topic == "Run.Started"]
    assert started["came_from"] == {"run": notes, "exit": "done"}
    assert result.carried_on.run is not None
    assert result.carried_on.run.run_id == review


def test_a_rehearsal_shows_an_asks_choices_as_its_exits(repo: Repo) -> None:
    # spec: questions, "Choices as exits": the rehearsal shows keep → land and throw-away →
    # discard, beside troupe's failed and timeout.
    import asyncio

    from troupe.cli.commands import _exits_said
    from troupe.core.runs.perform import perform

    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    flow(
        made,
        "post",
        [{"actor": "writer"}, _ask(KEEP_OR_THROW, {"keep": "land", "throw-away": "discard"})],
    )
    parsed = m.PerformRequest.from_data({"actor": "post", "rehearse": True})
    result = asyncio.run(perform(parsed, made.session(), made.send, backends=made.backends()))
    assert result.rehearsal is not None
    [confirm] = [step for step in result.rehearsal.steps or [] if step.step_id == "confirm"]
    exits = confirm.to_data()["exits"]
    assert _exits_said(exits) == (
        "keep → land, throw-away → discard, failed → ends failed, timeout → ends timed-out"
    )
    assert result.run is None
