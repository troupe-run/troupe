"""The rule that a questions.to names a declared role, and a role's rename carrying every to
(questions-to-roles design D1, D5; flow-steps-map design D10: one entry per ask step's with.to).
"""

from typing import Any

import pytest

from troupe.core.config import question_roles
from troupe.core.config.changes import rename

QA = {"description": "Checks behaviour before release"}


def _found(config: dict[str, Any]) -> list[tuple[tuple[str, ...], tuple[tuple[str, ...], ...]]]:
    return [(p.path, p.related) for p in question_roles.problems(config)]


def test_a_declared_role_anywhere_is_no_problem() -> None:
    config = {
        "roles": {"qa": QA},
        "theatre": {"questions": {"to": "qa"}},
        "actors": {"writer": {"questions": {"to": "director"}}},
    }
    assert _found(config) == []


def test_each_to_that_isnt_declared_is_named_by_its_path_relating_to_the_role() -> None:
    config = {
        "theatre": {"questions": {"to": "qa"}},
        "actors": {"b": {"questions": {"to": "ops"}}, "a": {"questions": {"to": "qa"}}},
    }
    assert _found(config) == [
        (("theatre", "questions", "to"), (("roles", "qa"),)),
        (("actors", "a", "questions", "to"), (("roles", "qa"),)),
        (("actors", "b", "questions", "to"), (("roles", "ops"),)),
    ]


@pytest.mark.parametrize("to", [3, None, ["qa"], "Not A Name", ""])
def test_a_to_that_isnt_a_roles_name_is_refused_relating_to_nothing(to: object) -> None:
    assert _found({"theatre": {"questions": {"to": to}}}) == [(("theatre", "questions", "to"), ())]


def test_an_actor_whose_name_breaks_the_rule_is_left_to_its_own_check() -> None:
    assert _found({"actors": {"Bad Name": {"questions": {"to": "qa"}}}}) == []


@pytest.mark.parametrize(
    "config",
    [
        {"theatre": "x", "actors": "y"},
        {"theatre": {"questions": "x"}, "actors": {"a": "x", "b": {"questions": ["to"]}}},
        {"actors": {"a": {}}},
    ],
)
def test_a_tree_of_other_shapes_has_no_to_to_check(config: dict[str, Any]) -> None:
    assert _found(config) == []


def test_the_refusal_names_the_declared_roles_and_how_to_fix_it() -> None:
    [problem] = question_roles.problems(
        {"roles": {"qa": QA}, "theatre": {"questions": {"to": "ops"}}}
    )
    assert problem.rule == "it isn't a declared role: the roles declared are director, qa"
    assert problem.fix == (
        "Set theatre.questions.to to one of them, or unset it; or declare the role first, with "
        "troupe config set roles.<name>.description=<what it's for>."
    )


# A role's rename carries every to that names it


def test_a_roles_rename_sets_each_to_naming_it_after_the_rename_entry() -> None:
    tree: dict[str, Any] = {
        "roles": {"qa": QA},
        "theatre": {"questions": {"to": "qa", "timeout": "1h"}},
        "actors": {
            "writer": {"questions": {"to": "qa"}},
            "reader": {"questions": {"to": "director"}},
            "odd": "x",
        },
        "flows": {
            "release": {
                "steps": {
                    "ship": {"tool": "ask", "with": {"headline": "Ship?", "to": "qa"}},
                    "pause": {"tool": "wait", "with": {"for": "1h", "to": "qa"}},
                    "writer": {"performer": "writer"},
                    "again": {"tool": "ask", "with": {"headline": "Again?"}},
                    "check": {"tool": "ask", "with": {"headline": "Check?", "to": "qa"}},
                    "odd": "odd",
                }
            },
            "other": {
                "steps": {"ask": {"tool": "ask", "with": {"headline": "x", "to": "director"}}}
            },
            "broken": {"steps": "x"},
        },
    }
    entries = rename(tree, ("roles", "quality"), ("roles", "qa"))
    assert [entry["path"] for entry in entries] == [
        ["roles", "quality"],
        ["theatre", "questions", "to"],
        ["actors", "writer", "questions", "to"],
        ["flows", "release", "steps", "check", "with", "to"],
        ["flows", "release", "steps", "ship", "with", "to"],
    ]
    assert [entry["after"] for entry in entries[1:]] == ["quality"] * 4


def test_a_roles_rename_leaves_a_to_given_by_reference_alone() -> None:
    step = {"tool": "ask", "with": {"headline": "Ship?", "to": {"input": "role"}}}
    tree = {"roles": {"qa": QA}, "flows": {"f": {"steps": {"ask": step}}}}
    assert [entry["path"] for entry in rename(tree, ("roles", "x"), ("roles", "qa"))] == [
        ["roles", "x"]
    ]
