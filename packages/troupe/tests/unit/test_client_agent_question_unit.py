"""An agent's question in what a client reads: the logs' `run-paused` entry showing the question
and the `run-answered` entry after it, the open question, question result and waiting cue naming
the actor, and the CLI's lines for each (mid-step-ask design D10; spec: client-protocol, "The logs
result holds the answer to an agent's question", "An agent's open question names its actor")."""

from typing import Any

import pytest

from client_schemas import check, is_valid
from troupe.cli.questions import question_lines
from troupe.cli.render import render_log_entry
from troupe.core.client import messages as m
from troupe_plugin_sdk.messages import ProtocolError

RUN = "0f8fad5b-d9cb-469f-a165-70867728950e"
PERFORMANCE = "7a1c0d2e-0000-4000-8000-00000000000a"
AT = "2026-12-08T10:00:00.000Z"
HEADLINE = "Keep b.txt, or drop it?"
QUESTION = {
    "headline": HEADLINE,
    "synopsis": "b.txt is the old format's reader.",
    "answer": {"type": "choice", "options": [{"label": "keep"}, {"label": "drop"}]},
    "recommendation": {
        "answer": {"type": "choice", "value": ["drop"]},
        "rationale": "nobody passes it",
    },
    "to": "director",
    "toSource": "default",
}
ADA = {"kind": "human", "id": "ada@example.com", "source": "env"}
TROUPE = {"kind": "system", "id": "core@build-01"}
PAUSED = {
    "kind": "run-paused",
    "runId": RUN,
    "at": AT,
    "cue": {"kind": "answer", "question": QUESTION},
    "call": {"callId": "c3", "tool": "ask"},
}
ANSWERED = {
    "kind": "run-answered",
    "runId": RUN,
    "by": ADA,
    "at": "2026-12-10T09:00:00.000Z",
    "role": "director",
    "answer": {"type": "choice", "value": ["drop"]},
    "reason": "nobody uses it",
    "holder": True,
    "recommended": False,
}


@pytest.mark.parametrize("data", [PAUSED, ANSWERED], ids=["the question", "its answer"])
def test_an_agents_question_and_answer_read_back_as_the_logs_schemas_shape_them(
    data: dict[str, Any],
) -> None:
    check(data, "logs-update.schema.json")
    check(data, "logs-result.schema.json#/properties/log/items")
    update = m.parse_update(m.LogsUpdate, data)
    assert isinstance(update, m.LoggedPause | m.LoggedAnswer)
    assert update.to_data() == data


@pytest.mark.parametrize(
    "given",
    [
        {**ANSWERED, "seq": 4},
        {**ANSWERED, "early": False},
        {key: value for key, value in ANSWERED.items() if key != "reason"},
        {**ANSWERED, "role": "Writer"},
        {**ANSWERED, "answer": {"type": "choice"}},
        {key: value for key, value in ANSWERED.items() if key != "holder"},
        {**ANSWERED, "holder": "no"},
        {**ANSWERED, "by": TROUPE},
    ],
    ids=[
        "a seq",
        "a resume's field",
        "no reason",
        "a role that isn't a name",
        "an untyped answer",
        "no holder",
        "a holder that isn't true or false",
        "troupe's own answer saying a holder",
    ],
)
def test_a_logged_answer_that_isnt_as_written_is_refused_by_both(given: dict[str, Any]) -> None:
    assert not is_valid(given, "logs-update.schema.json")
    with pytest.raises(ProtocolError):
        m.parse_update(m.LogsUpdate, given)


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        ({"type": "choice"}, "must have exactly one of value and other"),
        ({"type": "nope", "value": 1}, "isn't a type"),
    ],
)
def test_a_logged_answers_refused_value_is_said_at_the_entrys_answer(
    answer: dict[str, Any], problem: str
) -> None:
    with pytest.raises(ProtocolError) as refused:
        m.parse_update(m.LogsUpdate, {**ANSWERED, "answer": answer})
    assert str(refused.value) == f"update.answer: {problem}"


def test_the_logs_show_who_was_asked_what_then_who_answered_what_and_why() -> None:
    asked, answered = render_log_entry(PAUSED), render_log_entry(ANSWERED)
    assert asked.endswith(f'paused on ask c3: asked director: "{HEADLINE}"')
    assert answered.endswith(
        "answered drop by ada@example.com, as director, at 2026-12-10T09:00:00.000Z: nobody uses it"
    )


def test_an_override_is_said_in_the_answers_line() -> None:
    line = render_log_entry({**ANSWERED, "role": "qa", "holder": False})
    assert line.endswith(
        "answered drop by ada@example.com, for qa, as an override, at 2026-12-10T09:00:00.000Z: "
        "nobody uses it"
    )


def test_taking_the_recommendation_is_said_in_the_answers_line() -> None:
    line = render_log_entry({**ANSWERED, "recommended": True})
    assert "answered drop (the recommendation) by ada@example.com" in line


def _result(**extra: Any) -> dict[str, Any]:  # noqa: ANN401
    return {
        "question": QUESTION,
        "performance": PERFORMANCE,
        "run": RUN,
        "performed": {"kind": "flow", "name": "release"},
        "step": "write",
        "seq": 1,
        "steps": 2,
        "holders": [],
        "yours": True,
        "askedAt": AT,
        **extra,
    }


def test_an_agents_question_result_names_its_actor_and_says_it_asked() -> None:
    data = _result(actor="writer")
    check(data, "question-result.schema.json")
    assert m.QuestionResult.from_data(data).to_data() == data
    lines = question_lines(data)
    assert any(
        line.startswith("Asked by: writer, at step write of flow release, ") for line in lines
    )


def test_a_flow_ask_steps_question_result_has_no_actor_and_reads_as_before() -> None:
    data = _result()
    check(data, "question-result.schema.json")
    assert m.QuestionResult.from_data(data).actor is None
    lines = question_lines(data)
    assert any(line.startswith("Asked by: flow release, step write, at ") for line in lines)


@pytest.mark.parametrize(
    ("source", "said"),
    [("call", "the call's to"), ("actor", "the actor's questions.to")],
)
def test_the_role_from_the_call_or_the_actor_is_said_where_it_came_from(
    source: str, said: str
) -> None:
    data = _result(actor="writer", question={**QUESTION, "toSource": source})
    assert f"For: director ({said})" in question_lines(data)


def test_an_open_question_and_a_waiting_cue_name_the_actor() -> None:
    open_question = {
        "performance": PERFORMANCE,
        "run": RUN,
        "performed": {"kind": "flow", "name": "release"},
        "step": "write",
        "seq": 1,
        "steps": 2,
        "to": "director",
        "holders": [],
        "yours": True,
        "headline": HEADLINE,
        "askedAt": AT,
        "actor": "writer",
    }
    check(open_question, "status-result.schema.json#/$defs/question")
    assert m.OpenQuestion.from_data(open_question).to_data() == open_question
    cue = {
        "step": "write",
        "seq": 1,
        "actor": "writer",
        "tool": "ask",
        "kind": "answer",
        "to": "director",
    }
    cue["headline"] = HEADLINE
    check(cue, "status-result.schema.json#/$defs/performance/properties/cue")
    assert m.PerformanceQuestion.from_data(cue).to_data() == cue


def test_troupes_own_answer_after_the_deadline_says_no_holder_and_reads_back() -> None:
    # role-holders design D5: troupe's answer says nothing about holding the role.
    # A question for qa, not director, so the role said is the question's own.
    data = {key: value for key, value in ANSWERED.items() if key != "holder"}
    data |= {"by": TROUPE, "role": "qa"}
    check(data, "logs-update.schema.json")
    update = m.parse_update(m.LogsUpdate, data)
    assert update.to_data() == data
    assert render_log_entry(data).endswith(
        "answered drop by core@build-01, for qa, at 2026-12-10T09:00:00.000Z: nobody uses it"
    )


def test_an_answer_that_says_no_holder_is_refused_naming_where_and_why() -> None:
    # role-holders design D5: the refusal names the field, in the message that held it.
    without = {key: value for key, value in ANSWERED.items() if key != "holder"}
    said = "holder: is required on an answer, and absent on troupe's own"
    with pytest.raises(ProtocolError) as logged:
        m.LoggedAnswer.from_data(without)
    assert str(logged.value) == f"LoggedAnswer.{said}"
    answered = {key: value for key, value in without.items() if key not in ("kind", "runId")}
    with pytest.raises(ProtocolError) as paused:
        m.AnsweredData.from_data(answered)
    assert str(paused.value) == f"AnsweredData.{said}"
