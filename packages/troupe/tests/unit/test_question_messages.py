"""The question query's messages, and status's open question: the schema and the message agree on
each, and a result whose question isn't a recorded question is refused (spec: client-protocol,
"Question and answer are protocol calls", "Status and perform's updates carry an open question";
questions design D13)."""

from typing import Any

import pytest

from client_schemas import check, is_valid
from troupe.core.client import messages as m
from troupe_plugin_sdk.messages import ProtocolError

PERFORMANCE = "0193b0a2-7c3e-7b1a-9d2f-3a4b5c6d7e8f"
RUN = "0193b0a2-7c3e-7b1a-9d2f-3a4b5c6d7e90"
QUESTION: dict[str, Any] = {
    "headline": "Ship the writer's change to reviewers?",
    "synopsis": "writer changed the CLI's flags; see the diff.",
    "answer": {"type": "yes-no"},
    "to": "director",
    "toSource": "default",
}
RESULT: dict[str, Any] = {
    "question": QUESTION,
    "performance": PERFORMANCE,
    "run": RUN,
    "performed": {"kind": "flow", "name": "review"},
    "step": 1,
    "steps": 2,
    "askedAt": "2026-12-11T09:00:00.000Z",
}


def test_a_question_request_names_a_performance_or_run_by_prefix() -> None:
    data = {"run": PERFORMANCE[:8]}
    check(data, "question-request.schema.json")
    assert m.QuestionRequest.from_data(data).to_data() == data


def test_a_question_request_naming_nothing_is_refused_by_both() -> None:
    assert not is_valid({}, "question-request.schema.json")
    with pytest.raises(ProtocolError):
        m.QuestionRequest.from_data({})


def test_a_question_result_validates_and_round_trips() -> None:
    check(RESULT, "question-result.schema.json")
    assert m.QuestionResult.from_data(RESULT).to_data() == RESULT


def test_a_result_whose_question_isnt_recorded_is_refused_by_both() -> None:
    unrecorded = {**RESULT, "question": {k: v for k, v in QUESTION.items() if k != "toSource"}}
    assert not is_valid(unrecorded, "question-result.schema.json")
    with pytest.raises(ProtocolError):
        m.QuestionResult.from_data(unrecorded)


def test_statuss_open_question_validates_and_round_trips() -> None:
    listed = {
        "performance": PERFORMANCE,
        "run": RUN,
        "performed": {"kind": "flow", "name": "review"},
        "step": 1,
        "steps": 2,
        "to": "director",
        "headline": QUESTION["headline"],
        "askedAt": "2026-12-11T09:00:00.000Z",
    }
    data = {"runs": [], "questions": [listed], "cues": [], "notices": [], "performances": []}
    check(data, "status-result.schema.json")
    assert m.StatusResult.from_data(data).to_data() == data


def test_a_status_result_without_questions_is_refused_by_both() -> None:
    data: dict[str, Any] = {"runs": [], "cues": [], "notices": [], "performances": []}
    assert not is_valid(data, "status-result.schema.json")
    with pytest.raises(ProtocolError):
        m.StatusResult.from_data(data)
