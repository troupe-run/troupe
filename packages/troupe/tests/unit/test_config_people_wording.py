"""What each person refusal says, word for word, and the reads that skip people config holds in
the wrong shape (spec: people). The other person tests check a refusal's rule and path; these pin
its fix too, so a changed message is a failing test, not a silent one."""

from typing import Any

import pytest

from troupe.core.config.changes import rename
from troupe.core.config.kinds import problems
from troupe.core.config.person_checks import people_problems, person_problems, unmatched_notices
from troupe.core.config.projection import render

DECLARED = ("director",)
EMAIL = "sam@example.com"


def _fixes(person: object, handle: str = "sam") -> list[str | None]:
    return [problem.fix for problem in person_problems(handle, person, DECLARED)]


def test_a_bad_handle_is_fixed_by_unsetting_it() -> None:
    assert _fixes({}, handle="Sam") == ["Unset people.Sam, and use a handle that fits."]


def test_a_person_that_is_a_value_is_fixed_by_unsetting_it() -> None:
    assert _fixes("a value") == ["Unset it."]


def test_a_field_troupe_writes_is_fixed_by_unsetting_it() -> None:
    [problem] = person_problems("sam", {"$schema": "../person.schema.json"}, DECLARED)
    assert problem.path == ("people", "sam", "$schema")
    assert problem.fix == "Unset it."


def test_an_email_listed_twice_is_fixed_by_listing_it_once() -> None:
    assert _fixes({"emails": [EMAIL, EMAIL.upper()]}) == ["List it once in people.sam.emails."]


def test_a_role_listed_twice_is_fixed_by_listing_it_once() -> None:
    assert _fixes({"roles": ["director", "director"]}) == ["List it once in people.sam.roles."]


def test_an_email_two_people_list_is_fixed_by_removing_it_from_either() -> None:
    [problem] = people_problems({"lee": {"emails": [EMAIL]}, "sam": {"emails": [EMAIL]}}, {})
    assert problem.fix == "Remove it from people.sam.emails or from people.lee.emails."


def test_fields_from_inside_a_value_are_counted_against_the_person_schema() -> None:
    [problem] = person_problems("sam", {"nick": "x"}, DECLARED, typed=[("people",)])
    assert problem.path == ("people", "sam")
    assert problem.rule == (
        "it holds 1 field the person schema doesn't define (it defines: $schema, emails, roles)"
    )


def test_a_bad_handle_doesnt_stop_the_email_check_for_the_people_after_it() -> None:
    found = people_problems({"Bad": {}, "lee": {"emails": [EMAIL]}, "sam": {"emails": [EMAIL]}}, {})
    assert any(problem.rule.startswith(f"{EMAIL} is already lee's") for problem in found)


def test_a_bare_name_doesnt_stop_the_email_check_for_the_emails_after_it() -> None:
    people = {"lee": {"emails": [EMAIL]}, "sam": {"emails": ["sam", EMAIL]}}
    found = people_problems(people, {})
    assert any(problem.rule.startswith(f"{EMAIL} is already lee's") for problem in found)


def test_people_problems_are_reported_with_the_other_kinds() -> None:
    config = {"flows": "a value", "people": {"sam": {"emails": ["sam"]}}}
    paths = [problem.path for problem in problems(config)]
    assert ("flows",) in paths
    assert ("people", "sam", "emails") in paths


def test_a_change_to_the_whole_people_kind_names_no_one() -> None:
    assert unmatched_notices({"people": {"sam": {}}}, [{"path": ["people"]}]) == []


def test_a_change_to_an_actor_named_like_a_person_sends_them_no_notice() -> None:
    assert unmatched_notices({"people": {"sam": {}}}, [{"path": ["actors", "sam"]}]) == []


@pytest.mark.parametrize("people", [None, "a value"])
def test_renaming_a_role_with_no_people_group_carries_no_one(people: Any) -> None:  # noqa: ANN401
    tree = {"roles": {"qa": {"description": "x"}}, "people": people}
    [entry] = rename(tree, ("roles", "quality"), ("roles", "qa"))
    assert entry["renamedFrom"] == ["roles", "qa"]


@pytest.mark.parametrize("people", [None, "a value", ["a", "list"]])
def test_people_that_arent_a_group_project_no_person_files(people: object) -> None:
    assert not [path for path in render({"people": people}) if path.startswith("people/")]
