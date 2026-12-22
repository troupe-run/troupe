"""The question schema (spec: questions, "A question's shape is a published schema", "The format
expresses keeping or discarding work as a plain choice"; questions design D1, D2)."""

from typing import Any

import pytest

from protocol_schemas import validator_for

ASKED = "https://troupe.run/protocol/question.schema.json#/$defs/asked"
RECORDED = "https://troupe.run/protocol/question.schema.json#/$defs/recorded"
PERFORMANCE = "0193b0a2-7c3e-7b1a-9d2f-3a4b5c6d7e8f"


def _valid(uri: str, data: Any) -> bool:  # noqa: ANN401 - any JSON
    return validator_for(uri).is_valid(data)


SHIP: dict[str, Any] = {
    "headline": "Ship the writer's change to reviewers?",
    "synopsis": "writer changed the CLI's flags; see the diff.",
    "answer": {"type": "yes-no"},
}


def test_a_question_with_a_headline_a_synopsis_and_a_yes_no_answer_validates() -> None:
    assert _valid(ASKED, SHIP)


def test_a_headline_and_an_answer_type_with_no_synopsis_or_detail_is_refused() -> None:
    assert not _valid(ASKED, {"headline": "Ship it?", "answer": {"type": "yes-no"}})


def test_detail_alone_stands_in_for_a_synopsis() -> None:
    question = {"headline": "Ship it?", "detail": [{"text": "why"}], "answer": {"type": "yes-no"}}
    assert _valid(ASKED, question)


def test_a_headline_of_120_characters_validates_and_one_of_121_is_refused() -> None:
    assert _valid(ASKED, {**SHIP, "headline": "x" * 120})
    assert not _valid(ASKED, {**SHIP, "headline": "x" * 121})


@pytest.mark.parametrize("headline", ["", " Ship?", "Ship?\nNow", "Ship\t?"])
def test_a_headline_that_isnt_one_clean_line_is_refused(headline: str) -> None:
    assert not _valid(ASKED, {**SHIP, "headline": headline})


def test_a_detail_item_that_is_both_text_and_a_url_is_refused() -> None:
    item = {"text": "the PR", "url": "https://example.com/pr/1"}
    assert not _valid(ASKED, {**SHIP, "detail": [item]})


@pytest.mark.parametrize(
    "item",
    [
        {"text": "a note"},
        {"url": "https://example.com/pr/1"},
        {"url": "http://example.com"},
        {"path": "src/app.py"},
        {"path": "docs/a b.md"},
        {"ref": "diff"},
        {"ref": "performance"},
    ],
)
def test_each_kind_of_detail_item_validates(item: dict[str, str]) -> None:
    assert _valid(ASKED, {**SHIP, "detail": [item]})


@pytest.mark.parametrize(
    "item",
    [
        {"text": "   "},
        {"url": "ftp://example.com/x"},
        {"url": "example.com"},
        {"path": "/etc/passwd"},
        {"path": "../outside"},
        {"path": "src/../../x"},
        {"path": "src//app.py"},
        {"path": "./src"},
        {"path": "src\\app.py"},
        {"ref": "run"},
        {"ref": "diff", "performance": PERFORMANCE},
    ],
)
def test_a_malformed_detail_item_is_refused(item: dict[str, str]) -> None:
    assert not _valid(ASKED, {**SHIP, "detail": [item]})


@pytest.mark.parametrize("role", ["director", "qa", "release-2"])
def test_a_question_can_be_for_any_role_named_by_the_name_rule(role: str) -> None:
    # Whether it's declared is config's check: the schema can't know the theatre's roles.
    assert _valid(ASKED, {**SHIP, "to": role})


@pytest.mark.parametrize("role", ["troupe", "Reviewer", "2nd", "", "a" * 65, "q_a"])
def test_a_question_is_never_for_troupe_or_a_role_that_isnt_named_by_the_rule(role: str) -> None:
    assert not _valid(ASKED, {**SHIP, "to": role})


@pytest.mark.parametrize("given", ["Keep", 12, ["Linux", "macOS"], {"other": "later"}])
def test_a_recommendation_takes_each_form_an_answer_is_given_in(given: Any) -> None:  # noqa: ANN401
    question = {**SHIP, "recommendation": {"answer": given, "rationale": "the tests pass"}}
    assert _valid(ASKED, question)


def test_a_recommendation_without_its_rationale_is_refused() -> None:
    assert not _valid(ASKED, {**SHIP, "recommendation": {"answer": "yes"}})


def test_a_field_the_question_doesnt_take_is_refused() -> None:
    assert not _valid(ASKED, {**SHIP, "deadline": "2d"})


def test_the_keep_or_discard_test_case_validates_as_a_plain_choice_of_exits() -> None:
    keep = {
        "headline": "Keep the flow's work?",
        "detail": [{"ref": "diff"}, {"path": "NOTES.md"}],
        "answer": {
            "type": "choice",
            "options": [
                {"label": "keep", "consequence": "applied to your files, unstaged"},
                {"label": "throw-away", "consequence": "worktrees removed, your files unchanged"},
            ],
        },
    }
    assert _valid(ASKED, keep)
    assert _keys(keep) <= {
        "headline",
        "detail",
        "ref",
        "path",
        "answer",
        "type",
        "options",
        "label",
        "consequence",
    }


def _keys(node: object) -> set[str]:
    if isinstance(node, dict):
        return set(node) | {key for value in node.values() for key in _keys(value)}
    if isinstance(node, list):
        return {key for item in node for key in _keys(item)}
    return set()


RECORDED_SHIP: dict[str, Any] = {
    **SHIP,
    "detail": [{"ref": "diff", "performance": PERFORMANCE}],
    "recommendation": {"answer": {"type": "yes-no", "value": "yes"}, "rationale": "fine"},
    "to": "director",
    "toSource": "default",
}


def test_a_recorded_question_validates_with_its_role_source_and_resolved_reference() -> None:
    assert _valid(RECORDED, RECORDED_SHIP)


@pytest.mark.parametrize("missing", ["to", "toSource"])
def test_a_recorded_question_needs_its_role_and_its_source(missing: str) -> None:
    assert not _valid(RECORDED, {k: v for k, v in RECORDED_SHIP.items() if k != missing})


def test_a_recorded_reference_names_its_performance() -> None:
    assert not _valid(RECORDED, {**RECORDED_SHIP, "detail": [{"ref": "diff"}]})


def test_a_recorded_recommendation_is_a_typed_value_not_as_given() -> None:
    given = {"answer": "yes", "rationale": "fine"}
    assert not _valid(RECORDED, {**RECORDED_SHIP, "recommendation": given})


RUN_ROLE = "https://troupe.run/protocol/client/run.schema.json#/$defs/role"


@pytest.mark.parametrize("role", ["troupe", "director", "qa", "release-2"])
def test_a_landing_role_is_troupe_or_any_role_named_by_the_name_rule(role: str) -> None:
    # The run schema's role, for a landing conflict's role and troupe's own landing entry: the same
    # name rule as a question's role, and troupe besides; whether it's declared is config's check.
    assert _valid(RUN_ROLE, role)


@pytest.mark.parametrize("role", ["Reviewer", "2nd", "", "a" * 65, "q_a"])
def test_a_landing_role_that_isnt_named_by_the_rule_is_refused(role: str) -> None:
    assert not _valid(RUN_ROLE, role)
