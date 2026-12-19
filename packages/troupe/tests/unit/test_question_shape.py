"""Checking, recording and reading a question (spec: questions, "An ask step is checked when the
flow is set or swept", "Asking pauses the performance on its question", "A question goes to a role
through config's layers"; questions design D3, D5, D7)."""

import json
import zoneinfo
from datetime import UTC, datetime
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from protocol_schemas import ROOT, validator_for
from troupe.core.questions import ASKED, RECORDED, record, shape
from troupe_plugin_sdk import questions as sdk_questions
from troupe_plugin_sdk import values

SYDNEY = zoneinfo.ZoneInfo("Australia/Sydney")
NOW = values.Recording(datetime(2026, 12, 11, 9, 0, tzinfo=UTC), SYDNEY)
PERFORMANCE = "0193b0a2-7c3e-7b1a-9d2f-3a4b5c6d7e8f"
ROLES = ("director", "qa")
"""The roles of a theatre declaring qa beside director."""

SHIP: dict[str, Any] = {
    "headline": "Ship the writer's change to reviewers?",
    "synopsis": "writer changed the CLI's flags; see the diff.",
    "answer": {"type": "yes-no"},
}
KEEP = {
    "type": "choice",
    "options": [
        {"label": "Keep", "consequence": "applied to your working tree"},
        {"label": "Discard", "consequence": "worktree removed"},
    ],
}


def _fields(question: dict[str, Any]) -> list[tuple[str, str]]:
    return [(p.field, p.valid) for p in shape.problems(question, recording=NOW, roles=ROLES)]


def test_a_valid_question_has_no_problems() -> None:
    assert shape.problems(SHIP, recording=NOW, roles=ROLES) == []


def test_a_headline_alone_is_refused_saying_it_needs_a_synopsis_or_detail() -> None:
    [problem] = shape.problems(
        {"headline": "Ship?", "answer": {"type": "yes-no"}}, recording=NOW, roles=ROLES
    )
    assert problem.field == "with.synopsis"
    assert "needs a synopsis or detail" in problem.problem


def test_a_missing_headline_and_answer_are_each_required() -> None:
    found = shape.problems({"synopsis": "why"}, recording=NOW, roles=ROLES)
    assert [(p.field, p.problem) for p in found] == [
        ("with.headline", "is required"),
        ("with.answer", "is required"),
    ]


def test_a_recommendation_that_isnt_an_option_names_the_options_without_the_value() -> None:
    question = {**SHIP, "answer": KEEP, "recommendation": {"answer": "Maybe", "rationale": "x"}}
    [problem] = shape.problems(question, recording=NOW, roles=ROLES)
    assert problem.field == "with.recommendation.answer"
    assert "Keep" in problem.valid
    assert "Discard" in problem.valid
    assert "Maybe" not in f"{problem.problem} {problem.valid}"


def test_a_recommendation_outside_a_numbers_bounds_names_the_range_without_the_value() -> None:
    question = {
        **SHIP,
        "answer": {"type": "number", "max": 10},
        "recommendation": {"answer": 12, "rationale": "x"},
    }
    [problem] = shape.problems(question, recording=NOW, roles=ROLES)
    assert problem.field == "with.recommendation.answer"
    assert "10" in problem.valid
    assert "12" not in f"{problem.problem} {problem.valid}"


def test_a_role_that_isnt_declared_names_every_declared_role_without_the_value() -> None:
    [problem] = shape.problems({**SHIP, "to": "reviewer"}, recording=NOW, roles=ROLES)
    assert problem.field == "with.to"
    assert problem.problem == "isn't a declared role"
    assert problem.valid == "one of the declared roles: director, qa"
    assert "reviewer" not in f"{problem.problem} {problem.valid}"


@pytest.mark.parametrize("role", ["director", "qa"])
def test_any_declared_role_can_be_asked(role: str) -> None:
    assert shape.problems({**SHIP, "to": role}, recording=NOW, roles=ROLES) == []


def test_a_role_is_checked_against_the_roles_given_not_a_fixed_list() -> None:
    assert shape.problems({**SHIP, "to": "qa"}, recording=NOW, roles=("director",)) != []
    assert shape.problems({**SHIP, "to": "ops"}, recording=NOW, roles=("ops",)) == []


def test_a_malformed_answer_type_is_named_by_its_field() -> None:
    [problem] = shape.problems({**SHIP, "answer": {"type": "boolean"}}, recording=NOW, roles=ROLES)
    assert problem.field == "with.answer.type"
    assert "boolean" not in f"{problem.problem} {problem.valid}"


def test_a_bad_detail_item_is_named_by_its_place() -> None:
    question = {**SHIP, "detail": [{"text": "ok"}, {"path": "../secret"}]}
    [problem] = shape.problems(question, recording=NOW, roles=ROLES)
    assert problem.field == "with.detail[2]"
    assert "secret" not in f"{problem.problem} {problem.valid}"


def test_a_field_a_question_doesnt_have_is_named_only_when_shaped_like_a_name() -> None:
    assert _fields({**SHIP, "deadline": "2d"})[0][0] == "with.deadline"
    assert _fields({**SHIP, "Not A Name!": 1})[0][0] == "with.(a field)"


MARKER = "marker-value-zz"


@pytest.mark.parametrize(
    "question",
    [
        {**SHIP, "headline": MARKER + "\n"},
        {**SHIP, "synopsis": [MARKER]},
        {**SHIP, "detail": [{"url": MARKER}]},
        {**SHIP, "to": MARKER},
        {**SHIP, "answer": {"type": MARKER}},
        {**SHIP, "answer": KEEP, "recommendation": {"answer": MARKER, "rationale": "x"}},
        {**SHIP, "recommendation": {"answer": MARKER, "rationale": "x"}},
        {**SHIP, "recommendation": {"answer": "yes", "rationale": "x", "extra": MARKER}},
    ],
)
def test_no_refusal_repeats_the_value_it_refuses(question: dict[str, Any]) -> None:
    found = shape.problems(question, recording=NOW, roles=ROLES)
    assert found
    assert all(MARKER not in f"{p.field} {p.problem} {p.valid}" for p in found)


def test_the_sdks_constants_and_patterns_are_the_question_schemas() -> None:
    """The checker is the SDK's, in the standard library (mid-step-ask design D2): each rule it
    holds is the schema's own, word for word."""
    defs = json.loads((ROOT / "protocol/schemas/question.schema.json").read_text())["$defs"]
    assert defs["headline"]["maxLength"] == sdk_questions.HEADLINE_MAX
    assert defs["headline"]["minLength"] == 1
    assert defs["headline"]["pattern"] == sdk_questions.HEADLINE_PATTERN
    for name in ("synopsis", "rationale"):
        assert defs[name]["pattern"] == sdk_questions.NOT_BLANK_PATTERN
    assert defs["textItem"]["properties"]["text"]["pattern"] == sdk_questions.NOT_BLANK_PATTERN
    assert defs["urlItem"]["properties"]["url"]["pattern"] == sdk_questions.URL_PATTERN
    assert defs["pathItem"]["properties"]["path"]["pattern"] == sdk_questions.PATH_PATTERN
    assert tuple(defs["refKind"]["enum"]) == sdk_questions.REF_KINDS
    assert tuple(defs["asked"]["properties"]) == sdk_questions.FIELDS
    kinds = [item["$ref"].rsplit("/", 1)[1] for item in defs["askedItem"]["oneOf"]]
    assert [next(iter(defs[kind]["required"])) for kind in kinds] == list(sdk_questions.ITEM_KINDS)


# The schema and the checker agree on everything the schema can say.

_TEXT = st.one_of(st.text(max_size=8), st.just("   "), st.just("a\nb"), st.integers())
_ITEM = st.one_of(
    st.fixed_dictionaries({"text": _TEXT}),
    st.fixed_dictionaries({"url": st.sampled_from(["https://e.com/x", "ftp://e.com", "e"])}),
    st.fixed_dictionaries({"path": st.sampled_from(["src/a.py", "../x", "/abs", "a//b"])}),
    st.fixed_dictionaries({"ref": st.sampled_from(["diff", "performance", "run"])}),
    st.fixed_dictionaries({"text": st.just("t"), "url": st.just("https://e.com")}),
)
_ANSWERS = st.sampled_from(
    [{"type": "yes-no"}, {"type": "text"}, {"type": "number", "max": 10}, KEEP, {"type": "bool"}]
)
_QUESTIONS = st.fixed_dictionaries(
    {},
    optional={
        "headline": st.one_of(_TEXT, st.just("x" * 121), st.just("Ship?")),
        "synopsis": _TEXT,
        "detail": st.one_of(st.lists(_ITEM, max_size=3), st.just("notes")),
        "answer": _ANSWERS,
        "to": st.sampled_from(["director", "qa", "troupe", "Reviewer"]),
        "extra": st.just(1),
    },
)


@settings(max_examples=300, deadline=None)
@given(_QUESTIONS)
def test_the_checker_finds_no_problem_exactly_when_the_schema_accepts(
    question: dict[str, Any],
) -> None:
    accepted = validator_for(ASKED).is_valid(question)
    assert accepted == (shape.problems(question, recording=NOW, roles=ROLES) == [])


# Recording a question as asked (design D5, D7)


def test_a_question_with_no_role_anywhere_is_recorded_for_director_from_the_default() -> None:
    asked = record.asked(SHIP, theatre_to=None, performance=PERFORMANCE, recording=NOW)
    assert (asked.to, asked.to_source) == ("director", "default")


def test_the_theatres_role_is_recorded_with_source_theatre() -> None:
    asked = record.asked(SHIP, theatre_to="director", performance=PERFORMANCE, recording=NOW)
    assert (asked.to, asked.to_source) == ("director", "theatre")


def test_the_steps_role_wins_over_the_theatres() -> None:
    question = {**SHIP, "to": "director"}
    asked = record.asked(question, theatre_to="director", performance=PERFORMANCE, recording=NOW)
    assert (asked.to, asked.to_source) == ("director", "step")


def test_a_reference_is_recorded_naming_the_asking_performance() -> None:
    question = {**SHIP, "detail": [{"ref": "diff"}, {"text": "why"}]}
    asked = record.asked(question, theatre_to=None, performance=PERFORMANCE, recording=NOW)
    assert asked.to_data()["detail"] == [
        {"ref": "diff", "performance": PERFORMANCE},
        {"text": "why"},
    ]


def test_a_recommendation_that_no_longer_fits_when_asked_names_the_field_and_bounds() -> None:
    question = {
        **SHIP,
        "answer": {"type": "date", "min": "today"},
        "recommendation": {"answer": "2026-12-10", "rationale": "before the freeze"},
    }
    with pytest.raises(record.NoLongerFits) as raised:
        record.asked(question, theatre_to=None, performance=PERFORMANCE, recording=NOW)
    assert raised.value.problem.field == "recommendation.answer"
    assert "2026-12-11" in raised.value.problem.valid


def test_a_recorded_question_validates_and_reads_back_as_it_was() -> None:
    question = {
        **SHIP,
        "answer": KEEP,
        "detail": [{"ref": "diff"}, {"url": "https://example.com/pr/1"}],
        "recommendation": {"answer": "Keep", "rationale": "the tests pass"},
    }
    asked = record.asked(question, theatre_to=None, performance=PERFORMANCE, recording=NOW)
    data = asked.to_data()
    assert validator_for(RECORDED).is_valid(data)
    assert record.read(data) == asked
    assert data["recommendation"]["answer"] == {"type": "choice", "value": ["Keep"]}


def test_a_recorded_question_that_isnt_valid_isnt_read() -> None:
    data = record.asked(SHIP, theatre_to=None, performance=PERFORMANCE, recording=NOW).to_data()
    with pytest.raises(ValueError, match="toSource"):
        record.read({k: v for k, v in data.items() if k != "toSource"})
