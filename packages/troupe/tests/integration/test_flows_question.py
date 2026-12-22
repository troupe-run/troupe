"""Reading a flow's open question back through the client protocol, in process against a real git
theatre: the question query's whole question, and status's list of open questions, newest first,
only in the performance's home (spec: client-protocol, "Question and answer are protocol calls",
"Status and perform's updates carry an open question"; questions, "Troupe question shows the whole
brief", "Status lists open questions first"; questions design D13)."""

import shutil
from pathlib import Path
from typing import Any

import pytest

from client_schemas import check
from flowtesting import actor, flow, run_flow, runs_of, settle
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.runs.answer import answer
from troupe.core.runs.backends import lease_dir
from troupe.core.runs.queries import status
from troupe.core.runs.questions import question

ASK: dict[str, Any] = {
    "tool": "ask",
    "with": {
        "headline": "Ship the writer's change to reviewers?",
        "synopsis": "writer changed the CLI's flags; see the diff.",
        "answer": {"type": "yes-no"},
    },
}


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _review(repo: Repo, steps: list[dict[str, Any]], name: str = "review") -> Harness:
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK)
    flow(made, name, steps)
    return made


def _question(made: Harness, ref: str) -> m.QuestionResult:
    data = {"run": ref}
    check(data, "question-request.schema.json")
    result: m.QuestionResult = settle(made, question, m.QuestionRequest.from_data(data))
    check(result.to_data(), "question-result.schema.json")
    return result


def _status(made: Harness) -> m.StatusResult:
    result: m.StatusResult = settle(made, status, m.StatusRequest())
    check(result.to_data(), "status-result.schema.json")
    return result


# Requirement: Question and answer are protocol calls


def test_the_question_query_gives_the_recorded_question_and_where_it_was_asked(
    repo: Repo,
) -> None:
    made = _review(repo, [ASK, {"actor": "reviewer"}])
    asked = run_flow(made, "review")
    result = _question(made, asked.performance_id)
    assert result.question["headline"] == "Ship the writer's change to reviewers?"
    assert result.question["to"] == "director"
    assert result.question["toSource"] == "default"
    assert (result.performance, result.run) == (asked.performance_id, asked.run_id)
    assert result.performed == m.Performed(kind="flow", name="review")
    assert (result.step, result.seq, result.steps) == ("ask", 1, 2)
    assert asked.pause is not None
    assert result.asked_at == asked.pause.paused_at


def test_the_question_query_takes_the_ask_runs_id_too(repo: Repo) -> None:
    made = _review(repo, [ASK, {"actor": "reviewer"}])
    asked = run_flow(made, "review")
    assert _question(made, asked.run_id[:8]).run == asked.run_id


def test_a_performance_paused_on_a_wait_has_no_question_and_the_fix_resumes_it(
    repo: Repo,
) -> None:
    made = _review(repo, [{"tool": "wait", "with": {"for": "10m"}}, {"actor": "reviewer"}])
    waiting = run_flow(made, "review")
    with pytest.raises(TroupeError) as refused:
        _question(made, waiting.performance_id)
    assert refused.value.code == "performance.not-asking"
    assert f"troupe resume {waiting.performance_id[:8]}" in refused.value.fix


def test_an_answered_question_is_no_longer_open(repo: Repo) -> None:
    made = _review(repo, [{"actor": "writer"}, ASK])
    asked = run_flow(made, "review")
    request = m.AnswerRequest.from_data(
        {"run": asked.performance_id, "value": "yes", "reason": "looks fine"}
    )
    settle(made, answer, request)
    with pytest.raises(TroupeError) as refused:
        _question(made, asked.performance_id)
    assert refused.value.code == "performance.not-asking"
    assert _status(made).questions == []


# Requirement: Status and perform's updates carry an open question


def test_status_lists_the_open_question_with_its_step_role_and_headline(repo: Repo) -> None:
    made = _review(repo, [ASK, {"actor": "reviewer"}])
    asked = run_flow(made, "review")
    [listed] = _status(made).questions
    assert listed.performance == asked.performance_id
    assert listed.run == asked.run_id
    assert listed.performed == m.Performed(kind="flow", name="review")
    assert (listed.step, listed.seq, listed.steps) == ("ask", 1, 2)
    assert (listed.to, listed.headline) == ("director", "Ship the writer's change to reviewers?")
    assert asked.pause is not None
    assert listed.asked_at == asked.pause.paused_at


def test_status_lists_every_open_question_newest_first_whatever_the_limit(repo: Repo) -> None:
    made = _review(repo, [ASK, {"actor": "reviewer"}])
    flow(made, "release", [{"actor": "writer"}, ASK])
    first = run_flow(made, "review")
    second = run_flow(made, "release")
    listed = settle(made, status, m.StatusRequest(limit=1)).questions
    assert [q.performance for q in listed] == [second.performance_id, first.performance_id]


def test_status_lists_no_questions_when_nothing_is_asked(repo: Repo) -> None:
    made = _review(repo, [{"tool": "wait", "with": {"for": "10m"}}, {"actor": "reviewer"}])
    run_flow(made, "review")
    assert _status(made).questions == []


def test_a_question_whose_home_is_elsewhere_isnt_listed(repo: Repo) -> None:
    made = _review(repo, [ASK, {"actor": "reviewer"}])
    asked = run_flow(made, "review")
    [ask] = runs_of(made, asked.performance_id)
    shutil.rmtree(lease_dir(repo.path, ask))  # step 1 ran in another clone
    assert _status(made).questions == []


def test_a_performance_waiting_on_a_question_carries_an_answer_cue(repo: Repo) -> None:
    made = _review(repo, [ASK, {"actor": "reviewer"}])
    asked = run_flow(made, "review")
    [performance] = _status(made).performances
    assert performance.performance_id == asked.performance_id
    assert performance.state == "waiting"
    assert performance.cue is not None
    cue = performance.cue.to_data()
    assert cue == {
        "step": "ask",
        "seq": 1,
        "tool": "ask",
        "kind": "answer",
        "to": "director",
        "headline": "Ship the writer's change to reviewers?",
    }


def test_perform_pausing_on_a_question_sends_a_paused_update_with_its_answer_cue(
    repo: Repo,
) -> None:
    made = _review(repo, [ASK, {"actor": "reviewer"}])
    run_flow(made, "review")
    [paused] = [u for u in made.updates if u.get("kind") == "paused"]
    check(paused, "perform-update.schema.json")
    assert paused["cue"]["kind"] == "answer"
    assert paused["cue"]["question"]["to"] == "director"
    assert paused["cue"]["question"]["headline"] == "Ship the writer's change to reviewers?"
