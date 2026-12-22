"""The question query's messages, and status's open question: the schema and the message agree on
each, and a result whose question isn't a recorded question is refused (spec: client-protocol,
"Question and answer are protocol calls", "Status and perform's updates carry an open question",
"Status's open question carries its limit"; questions design D13; question-timeouts design D9)."""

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
    "step": "confirm",
    "seq": 1,
    "steps": 2,
    "holders": [],
    "yours": True,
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
        "step": "confirm",
        "seq": 1,
        "steps": 2,
        "to": "director",
        "holders": [],
        "yours": True,
        "headline": QUESTION["headline"],
        "askedAt": "2026-12-11T09:00:00.000Z",
    }
    data = {"runs": [], "questions": [listed], "cues": [], "notices": [], "performances": []}
    check(data, "status-result.schema.json")
    assert m.StatusResult.from_data(data).to_data() == data


LISTED: dict[str, Any] = {
    "performance": PERFORMANCE,
    "run": RUN,
    "performed": {"kind": "flow", "name": "review"},
    "step": "confirm",
    "seq": 1,
    "steps": 2,
    "to": "director",
    "holders": [],
    "yours": True,
    "headline": QUESTION["headline"],
    "askedAt": "2026-12-11T09:00:00.000Z",
}
LIMIT = {"until": "2026-12-11T21:00:00+11:00", "onTimeout": "fail", "overdue": False}


def _status(*questions: dict[str, Any]) -> dict[str, Any]:
    return {"runs": [], "questions": list(questions), "cues": [], "notices": [], "performances": []}


def test_an_open_question_with_a_limit_carries_its_deadline_action_and_overdue() -> None:
    data = _status({**LISTED, **LIMIT})
    check(data, "status-result.schema.json")
    [question] = m.StatusResult.from_data(data).questions
    assert (question.until, question.on_timeout, question.overdue) == (
        "2026-12-11T21:00:00+11:00",
        "fail",
        False,
    )
    assert m.StatusResult.from_data(data).to_data() == data


def test_an_open_question_with_no_limit_carries_none_of_them() -> None:
    [question] = m.StatusResult.from_data(_status(LISTED)).questions
    assert (question.until, question.on_timeout, question.overdue) == (None, None, None)
    assert not {"until", "onTimeout", "overdue"} & set(question.to_data())


@pytest.mark.parametrize("dropped", ["until", "onTimeout", "overdue"])
def test_a_limit_missing_one_of_its_three_is_refused_by_both(dropped: str) -> None:
    # With no timeoutRoute: an agent's question, whose limit says what resume does.
    partial = {**LISTED, **{k: v for k, v in LIMIT.items() if k != dropped}}
    assert not is_valid(_status(partial), "status-result.schema.json")
    with pytest.raises(ProtocolError):
        m.StatusResult.from_data(_status(partial))


def test_an_ask_steps_limit_has_its_timeout_route_instead_of_on_timeout() -> None:
    # step-exits design D9: an ask step's deadline takes its timeout exit, routed or not.
    limit = {k: v for k, v in LIMIT.items() if k != "onTimeout"}
    for route in ({"end": "discard"}, {"ends": "timed-out"}, {"step": "chase"}):
        asked = _status({**LISTED, **limit, "timeoutRoute": route})
        assert is_valid(asked, "status-result.schema.json")
        assert m.StatusResult.from_data(asked).to_data() == asked


def test_a_limit_with_both_on_timeout_and_a_timeout_route_is_refused_by_both() -> None:
    both = _status({**LISTED, **LIMIT, "timeoutRoute": {"end": "discard"}})
    assert not is_valid(both, "status-result.schema.json")
    with pytest.raises(ProtocolError):
        m.StatusResult.from_data(both)


def test_an_unknown_on_timeout_is_refused_by_both() -> None:
    wrong = _status({**LISTED, **LIMIT, "onTimeout": "skip"})
    assert not is_valid(wrong, "status-result.schema.json")
    with pytest.raises(ProtocolError):
        m.StatusResult.from_data(wrong)


def test_a_status_result_without_questions_is_refused_by_both() -> None:
    data: dict[str, Any] = {"runs": [], "cues": [], "notices": [], "performances": []}
    assert not is_valid(data, "status-result.schema.json")
    with pytest.raises(ProtocolError):
        m.StatusResult.from_data(data)
