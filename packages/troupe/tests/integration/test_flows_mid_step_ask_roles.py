"""An agent asking any declared role mid-step, in process against a real git theatre, with the
scripted runner: a call to a declared role pauses on a cue for it, a call to one that isn't
declared is an error result naming the declared roles, and the roles offered are config's as at the
performance's start (spec: agent-questions, "An agent's question can be for any declared role",
"The ask tool tells the agent what each role is for", "An agent's question goes to a role through
the call and config's layers"; runner-protocol, "Run start's ask carries the declared roles";
questions-to-roles design D3, D4)."""

import json
from pathlib import Path
from typing import Any

import pytest

from configrecording import record_change
from flowtesting import actor, events, flow, run_flow, settle
from gitrepo import Repo
from runtesting import INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.client import messages as m
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.runs.answer import answer

QUESTION: dict[str, Any] = {
    "headline": "Keep the v1 flag or drop it?",
    "synopsis": "Nothing in the theatre reads --v1 any more.",
    "answer": {"type": "choice", "options": [{"label": "keep"}, {"label": "drop"}]},
    "recommendation": {"answer": "drop", "rationale": "nobody passes it"},
}
ADA = "human:ada@example.com"
QA = "Checks behaviour before release"


def _asks(to: str | None = None, call: str = "q1", **step: Any) -> dict[str, Any]:  # noqa: ANN401
    """A script's tool step calling ask with the question, to ``to`` when given."""
    question = {**QUESTION, **({"to": to} if to is not None else {})}
    return {"tool": {"name": "ask", "input": json.dumps(question), "callId": call, **step}}


def _set(made: Harness, *operations: tuple[list[str], object]) -> None:
    store = git_service(made.repo, env={"TROUPE_ACTOR": ADA, **made.env})
    record_change(store, list(operations))
    flush(made.repo.path, read_config(store).config, {})


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _writer(repo: Repo, *steps: dict[str, Any], declare: bool = True, **fields: Any) -> Harness:  # noqa: ANN401
    """writer, offered ask, playing ``steps``, in the flow release; config declares qa unless
    ``declare`` is false."""
    made = Harness(repo)
    if declare:
        _set(made, (["roles", "qa", "description"], QA))
    actor(made, "writer", INIT, *steps, tools=["ask"], **fields)
    flow(made, "release", [{"actor": "writer"}])
    return made


def _asked(made: Harness, run: str) -> dict[str, Any]:
    pauses = [state for name, state in events(made, run) if name == "Run.Paused"]
    question: dict[str, Any] = pauses[-1]["cue"]["question"]
    return question


def _errors(made: Harness, run: str) -> list[str]:
    return [
        state["event"]["outputSummary"]
        for name, state in events(made, run)
        if name == "Run.Reported"
        and state["event"]["type"] == "tool_result"
        and state["event"]["isError"]
    ]


# Requirement: An agent's question can be for any declared role


def test_an_agents_question_to_a_declared_role_pauses_on_a_cue_for_it(repo: Repo) -> None:
    made = _writer(repo, _asks("qa"), OK)
    paused = run_flow(made, "release")
    assert paused.state == "waiting"
    asked = _asked(made, paused.run_id)
    assert (asked["to"], asked["toSource"]) == ("qa", "call")


def test_a_call_to_a_role_that_isnt_declared_is_an_error_and_asking_qa_pauses(
    repo: Repo,
) -> None:
    made = _writer(repo, _asks("reviewer", isError=True), _asks("qa", "q2"), OK)
    paused = run_flow(made, "release")
    [said] = _errors(made, paused.run_id)
    assert "to isn't a declared role; valid: one of the declared roles: director, qa" in said
    assert _asked(made, paused.run_id)["to"] == "qa"


def test_the_actors_declared_role_is_the_agents_when_its_call_names_none(repo: Repo) -> None:
    made = _writer(repo, _asks(), OK, questions={"to": "qa"})
    paused = run_flow(made, "release")
    asked = _asked(made, paused.run_id)
    assert (asked["to"], asked["toSource"]) == ("qa", "actor")


# Requirement: The ask tool tells the agent what each role is for


def test_a_role_declared_after_the_performance_started_isnt_offered_when_it_carries_on(
    repo: Repo,
) -> None:
    # Started with director alone: after the answer, the carried-on run still offers director
    # alone, as config was at the performance's start, so its call to qa is an error.
    made = _writer(
        repo,
        _asks(resumed={"answer": ["drop"]}),
        _asks("qa", "q2", isError=True),
        OK,
        declare=False,
    )
    paused = run_flow(made, "release")
    _set(made, (["roles", "qa", "description"], QA))
    made.repo.commit_all("qa")
    request = m.AnswerRequest.from_data(
        {"run": paused.performance_id, "value": "drop", "reason": "nobody uses it"}
    )
    settle(made, answer, request)
    [said] = _errors(made, paused.run_id)
    assert "valid: one of the declared roles: director" in said
    assert "director, qa" not in said


# Requirement: A question goes to a role through config's layers (questions: a flow's ask step)


def test_a_flows_ask_step_to_a_declared_role_records_its_question_for_it(repo: Repo) -> None:
    made = Harness(repo)
    _set(made, (["roles", "qa", "description"], QA))
    ask = {key: value for key, value in QUESTION.items() if key != "recommendation"}
    flow(made, "release", [{"tool": "ask", "with": {**ask, "to": "qa"}}])
    paused = run_flow(made, "release")
    asked = _asked(made, paused.run_id)
    assert (asked["to"], asked["toSource"]) == ("qa", "step")
