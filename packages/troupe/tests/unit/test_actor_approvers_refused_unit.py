"""An actor's approvers are refused, before the schema, on any config and at perform, and a role's
rename has none to carry (spec: actors, "An actor has no approvers"; config-renames; remove-gates
design D1)."""

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from troupe.cli.values import value_of
from troupe.core.config.changes import Rename, change, value_hash
from troupe.core.config.kind_checks import flow_problems
from troupe.core.config.kinds import (
    Problem,
    actor_problems,
    check_actor,
    problems,
)
from troupe.core.errors import TroupeError
from troupe.core.refused_keys import refused_whatever_its_value

SCRIPTED: dict[str, Any] = {
    "runner": "scripted",
    "options": {"script": {"steps": [{"exit": 0}]}},
    "expect": [],
}
WORKTREE: dict[str, Any] = {**SCRIPTED, "workspace": "worktree"}
THEATRE: dict[str, Any] = {**SCRIPTED, "workspace": "theatre"}
QA = {"description": "Checks behaviour before release"}
REFUSED = Problem(
    ("actors", "writer", "approvers"),
    "an actor has no approvers: an approval is a flow's step",
    "troupe config unset actors.writer.approvers, and write a flow whose step approves, as the "
    "audition's review flow does (troupe init --audition).",
)


# An actor's approvers


@pytest.mark.parametrize("actor", [WORKTREE, THEATRE, SCRIPTED])
@pytest.mark.parametrize("approvers", [["director"], ["troupe", "director"], [], "director"])
def test_an_actors_approvers_are_refused_alone_whatever_they_hold_and_wherever_it_works(
    actor: dict[str, Any], approvers: object
) -> None:
    assert actor_problems("writer", {**actor, "approvers": approvers}) == [REFUSED]


def test_an_actor_without_approvers_has_no_problem() -> None:
    assert actor_problems("writer", WORKTREE) == []


def test_approvers_are_refused_beside_the_actors_other_problems() -> None:
    found = actor_problems("writer", {**WORKTREE, "approvers": ["director"], "workspace": "x"})
    assert REFUSED in found
    assert [problem.path for problem in found if problem != REFUSED] == [
        ("actors", "writer", "workspace")
    ]


def test_check_actor_refuses_an_actor_recorded_with_approvers_naming_the_path_and_fix() -> None:
    config: dict[str, Any] = {"actors": {"writer": {**WORKTREE, "approvers": ["director"]}}}
    with pytest.raises(TroupeError) as refused:
        check_actor("writer", config)
    assert refused.value.code == "config.invalid"
    assert refused.value.details["path"] == ["actors", "writer", "approvers"]
    assert refused.value.problem == f"actors.writer.approvers: {REFUSED.rule}."
    assert refused.value.fix == REFUSED.fix
    check_actor("writer", {"actors": {"writer": WORKTREE}})


def test_problems_refuses_approvers_on_an_actor_the_change_doesnt_touch() -> None:
    config: dict[str, Any] = {
        "actors": {"writer": {**WORKTREE, "approvers": ["director"]}, "critic": WORKTREE}
    }
    assert REFUSED in problems(config, touched=("critic",))


@given(st.lists(st.sampled_from(["troupe", "director", "qa", "reviewer"]), max_size=4))
def test_any_approvers_list_is_refused_with_the_one_problem(approvers: list[str]) -> None:
    assert actor_problems("writer", {**WORKTREE, "approvers": approvers}) == [REFUSED]


def test_check_actor_takes_a_runtime_config_declares() -> None:
    config: dict[str, Any] = {
        "runtimes": {"gpu-box": {"endpoint": "http://gpu:11434"}},
        "actors": {"lead": {"runner": "ollama", "runtime": "gpu-box", "expect": []}},
    }
    check_actor("lead", config)


@pytest.mark.parametrize(
    ("path", "refused"),
    [
        (("actors", "writer", "approvers"), True),
        (("actors", "writer", "workspace"), False),
        (("actors", "writer", "approvers", "0"), False),
        (("flows", "review", "approvers"), False),
        (("roles", "approvers"), False),
    ],
)
def test_only_an_actors_approvers_are_refused_whatever_their_value(
    path: tuple[str, ...], refused: bool
) -> None:
    assert refused_whatever_its_value(path) is refused


@pytest.mark.parametrize(
    ("text", "read"), [('["director"]', ["director"]), ("[]", []), ("director", "director")]
)
def test_the_cli_reads_an_actors_approvers_as_json_else_text_for_config_to_refuse(
    text: str, read: object
) -> None:
    assert value_of(("actors", "writer", "approvers"), text, runner=None, as_json=False) == read


# A flow step's approvers


def test_a_steps_approvers_are_refused_saying_an_approval_is_a_step() -> None:
    flow = {"steps": {"write": {"performer": "writer", "approvers": ["troupe", "qa"]}}}
    [problem] = flow_problems("review", flow, {"writer": WORKTREE}, roles=("director", "qa"))
    assert problem.path == ("flows", "review", "steps", "write", "approvers")
    assert problem.rule == (
        "step write's approvers: a step has no approvers: an approval is a step whose exits are "
        "its outcomes"
    )
    assert problem.fix == (
        "Unset flows.review.steps.write.approvers, and add a step that approves, as the "
        "audition's review flow does (troupe init --audition)."
    )


def test_problems_passes_what_was_typed_to_a_flows_checks() -> None:
    config: dict[str, Any] = {"flows": {"Review": {"steps": {"write": {"performer": "writer"}}}}}
    [untyped] = problems(config)
    [typed] = problems(config, typed=[("flows",)])
    assert "Review" in untyped.rule
    assert "Review" not in typed.rule


# A role's rename


QUALITY = (("roles", "quality"), Rename(("roles", "qa")))


def _carried(tree: dict[str, Any]) -> list[dict[str, Any]]:
    return [entry for entry in change(tree, [QUALITY]) if "renamedFrom" not in entry]


def test_a_roles_rename_leaves_a_flows_steps_that_dont_ask_it_alone() -> None:
    steps = {"write": {"performer": "writer"}}
    tree: dict[str, Any] = {"roles": {"qa": QA}, "flows": {"review": {"steps": steps}}}
    assert _carried(tree) == []


def test_a_roles_rename_passes_over_an_actor_or_flow_that_isnt_a_group() -> None:
    ask = {"tool": "ask", "with": {"question": "Ship it?", "to": "qa"}}
    tree: dict[str, Any] = {
        "roles": {"qa": QA},
        "actors": {"broken": "not a group", "writer": WORKTREE},
        "flows": {"also-broken": ["not", "a", "group"], "review": {"steps": {"confirm": ask}}},
    }
    assert [entry["path"] for entry in _carried(tree)] == [
        ["flows", "review", "steps", "confirm", "with", "to"],
    ]


def test_a_roles_rename_goes_on_past_a_flow_whose_steps_arent_a_map() -> None:
    ask = {"tool": "ask", "with": {"question": "Ship it?", "to": "qa"}}
    tree: dict[str, Any] = {
        "roles": {"qa": QA},
        "flows": {"a-broken": {"steps": [ask]}, "review": {"steps": {"confirm": ask}}},
    }
    assert _carried(tree) == [
        {
            "path": ["flows", "review", "steps", "confirm", "with", "to"],
            "before": value_hash("qa"),
            "after": "quality",
        }
    ]


def test_a_roles_rename_sets_each_ask_step_that_asks_it_in_its_own_entry() -> None:
    ask = {"tool": "ask", "with": {"question": "Ship it?", "to": "qa"}}
    steps = {"confirm": {**ask, "next": "write"}, "write": {"performer": "writer"}, "last": ask}
    tree: dict[str, Any] = {
        "roles": {"qa": QA},
        "actors": {"writer": {**WORKTREE, "questions": {"to": "qa"}}},
        "flows": {"release": {"start": "confirm", "steps": steps}},
    }
    assert [(entry["path"], entry["after"]) for entry in _carried(tree)] == [
        (["actors", "writer", "questions", "to"], "quality"),
        (["flows", "release", "steps", "confirm", "with", "to"], "quality"),
        (["flows", "release", "steps", "last", "with", "to"], "quality"),
    ]


def test_a_roles_rename_carries_its_questions_and_holders_together_and_no_approvers() -> None:
    ask = {"tool": "ask", "with": {"question": "Ship it?", "to": "qa"}}
    tree: dict[str, Any] = {
        "roles": {"qa": QA},
        "theatre": {"questions": {"to": "qa"}},
        "actors": {"writer": {**WORKTREE, "approvers": ["troupe", "qa"]}},
        "flows": {"release": {"steps": {"confirm": ask}}},
        "people": {"ada": {"emails": ["ada@example.com"], "roles": ["director", "qa"]}},
    }
    carried = {tuple(entry["path"]): entry.get("after") for entry in _carried(tree)}
    assert carried == {
        ("flows", "release", "steps", "confirm", "with", "to"): "quality",
        ("people", "ada", "roles"): ["director", "quality"],
        ("theatre", "questions", "to"): "quality",
    }
