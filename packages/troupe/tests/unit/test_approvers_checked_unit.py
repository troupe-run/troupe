"""Where config's checks put the approvers rules, and how a role's rename finds the approvers
that name it, in this process (spec: actors, "An actor's approvers name troupe and declared
roles"; config-renames, "A role's rename carries the approvers that name it"; gates-to-roles
design D1, D2, D6). The rules' wording is test_approvers_rules's."""

from typing import Any

import pytest

from troupe.core.config.approver_checks import actor_approvers_problems, step_approvers_problems
from troupe.core.config.changes import Rename, change, value_hash
from troupe.core.config.kind_checks import flow_problems
from troupe.core.config.kinds import Problem, actor_problems, check_actor, problems
from troupe.core.errors import TroupeError

SCRIPTED: dict[str, Any] = {
    "runner": "scripted",
    "options": {"script": {"steps": [{"exit": 0}]}},
    "expect": [],
}
WORKTREE: dict[str, Any] = {**SCRIPTED, "workspace": "worktree"}
THEATRE: dict[str, Any] = {**SCRIPTED, "workspace": "theatre"}
QA = {"description": "Checks behaviour before release"}


# An actor's approvers


def test_a_theatre_actors_approvers_are_refused_relating_its_workspace() -> None:
    [problem] = actor_approvers_problems(
        "writer", {**THEATRE, "approvers": ["troupe", "director"]}, ("director",)
    )
    assert problem == Problem(
        ("actors", "writer", "approvers"),
        "an actor that works in the theatre has no gate: its work lands as it's made "
        "(actors.writer.workspace is theatre)",
        "Unset approvers, or set workspace to worktree.",
        (("actors", "writer", "workspace"),),
    )


def test_a_worktree_actors_undeclared_approver_relates_only_that_role() -> None:
    [problem] = actor_approvers_problems(
        "writer", {**WORKTREE, "approvers": ["troupe", "qa"]}, ("director",)
    )
    assert problem.path == ("actors", "writer", "approvers")
    assert problem.rule.startswith("qa isn't a declared role")
    assert not problem.rule.endswith("is theatre)")
    assert problem.fix.startswith("Declare it first")
    assert problem.related == (("roles", "qa"),)


def test_an_actors_approvers_with_no_roles_given_are_checked_against_an_empty_configs() -> None:
    assert actor_problems("writer", {**WORKTREE, "approvers": ["troupe", "director"]}) == []
    [problem] = actor_problems("writer", {**WORKTREE, "approvers": ["troupe", "qa"]})
    assert "the roles are director," in problem.rule


def test_check_actor_refuses_an_undeclared_approver_and_takes_a_declared_one() -> None:
    config: dict[str, Any] = {"actors": {"writer": {**WORKTREE, "approvers": ["troupe", "qa"]}}}
    with pytest.raises(TroupeError) as refused:
        check_actor("writer", config)
    assert "qa isn't a declared role" in refused.value.problem
    check_actor("writer", {**config, "roles": {"qa": QA}})


def test_check_actor_takes_a_runtime_config_declares() -> None:
    config: dict[str, Any] = {
        "runtimes": {"gpu-box": {"endpoint": "http://gpu:11434"}},
        "actors": {"lead": {"runner": "ollama", "runtime": "gpu-box", "expect": []}},
    }
    check_actor("lead", config)


# A flow step's approvers


def test_a_steps_approvers_problem_keeps_its_rules_fix() -> None:
    [problem] = step_approvers_problems(
        ("flows", "review", "steps"), "step 1", ["director", "director"], ("director",)
    )
    assert problem == Problem(
        ("flows", "review", "steps"),
        "step 1's approvers: director is named more than once",
        "Name each role once.",
        (),
    )


def test_a_flows_step_approvers_are_checked_against_the_roles_given() -> None:
    actors = {"writer": WORKTREE}
    flow = {"steps": [{"actor": "writer", "approvers": ["troupe", "qa"]}]}
    assert flow_problems("review", flow, actors, roles=("director", "qa")) == []
    [problem] = flow_problems("review", flow, actors, roles=("director",))
    assert "the roles are director," in problem.rule
    assert problem.related == (("roles", "qa"),)


def test_a_steps_approvers_problem_is_added_to_the_steps_other_problems() -> None:
    flow = {"steps": [{"actor": "writer", "approvers": ["director", "director"]}]}
    rules = [
        problem.rule
        for problem in flow_problems("review", flow, {"writer": THEATRE}, roles=("director",))
    ]
    assert len(rules) == 2
    assert any("works in the theatre" in rule for rule in rules)
    assert any("named more than once" in rule for rule in rules)


def test_problems_passes_what_was_typed_to_a_flows_checks() -> None:
    config: dict[str, Any] = {"flows": {"Review": {"steps": [{"actor": "writer"}]}}}
    [untyped] = problems(config)
    [typed] = problems(config, typed=[("flows",)])
    assert "Review" in untyped.rule
    assert "Review" not in typed.rule


# A role's rename


QUALITY = (("roles", "quality"), Rename(("roles", "qa")))


def _carried(tree: dict[str, Any]) -> list[dict[str, Any]]:
    return [entry for entry in change(tree, [QUALITY]) if "renamedFrom" not in entry]


def test_a_roles_rename_with_no_actors_still_carries_a_flows_approvers() -> None:
    steps = [{"actor": "writer", "approvers": ["qa"]}]
    tree: dict[str, Any] = {"roles": {"qa": QA}, "flows": {"review": {"steps": steps}}}
    assert [entry["path"] for entry in _carried(tree)] == [["flows", "review", "steps"]]


def test_a_roles_rename_passes_over_an_actor_or_flow_that_isnt_a_group() -> None:
    steps = [{"actor": "writer", "approvers": ["qa"]}]
    tree: dict[str, Any] = {
        "roles": {"qa": QA},
        "actors": {"broken": "not a group", "writer": {**WORKTREE, "approvers": ["qa"]}},
        "flows": {"also-broken": ["not", "a", "group"], "review": {"steps": steps}},
    }
    assert [entry["path"] for entry in _carried(tree)] == [
        ["actors", "writer", "approvers"],
        ["flows", "review", "steps"],
    ]


def test_a_roles_rename_goes_on_past_a_flow_whose_steps_arent_a_list() -> None:
    steps = [{"actor": "writer", "approvers": ["qa"]}]
    tree: dict[str, Any] = {
        "roles": {"qa": QA},
        "flows": {"a-broken": {"steps": "not a list"}, "review": {"steps": steps}},
    }
    assert _carried(tree) == [
        {
            "path": ["flows", "review", "steps"],
            "before": value_hash(steps),
            "after": [{"actor": "writer", "approvers": ["quality"]}],
        }
    ]


def test_a_roles_rename_sets_a_flow_that_asks_and_approves_it_in_one_entry() -> None:
    ask = {"tool": "ask", "with": {"question": "Ship it?", "to": "qa"}}
    steps = [ask, {"actor": "writer", "approvers": ["troupe", "qa"]}]
    tree: dict[str, Any] = {
        "roles": {"qa": QA},
        "actors": {"writer": {**WORKTREE, "questions": {"to": "qa"}, "approvers": ["qa"]}},
        "flows": {"release": {"steps": steps}},
    }
    assert _carried(tree) == [
        {
            "path": ["actors", "writer", "approvers"],
            "before": value_hash(["qa"]),
            "after": ["quality"],
        },
        {
            "path": ["actors", "writer", "questions", "to"],
            "before": value_hash("qa"),
            "after": "quality",
        },
        {
            "path": ["flows", "release", "steps"],
            "before": value_hash(steps),
            "after": [
                {"tool": "ask", "with": {"question": "Ship it?", "to": "quality"}},
                {"actor": "writer", "approvers": ["troupe", "quality"]},
            ],
        },
    ]


def test_a_roles_rename_carries_its_questions_approvers_and_holders_together() -> None:
    ask = {"tool": "ask", "with": {"question": "Ship it?", "to": "qa"}}
    steps = [ask, {"actor": "writer", "approvers": ["troupe", "qa"]}]
    tree: dict[str, Any] = {
        "roles": {"qa": QA},
        "theatre": {"questions": {"to": "qa"}},
        "actors": {"writer": {**WORKTREE, "approvers": ["troupe", "qa"]}},
        "flows": {"release": {"steps": steps}},
        "people": {"ada": {"emails": ["ada@example.com"], "roles": ["director", "qa"]}},
    }
    carried = {tuple(entry["path"]): entry.get("after") for entry in _carried(tree)}
    assert carried == {
        ("actors", "writer", "approvers"): ["troupe", "quality"],
        ("flows", "release", "steps"): [
            {"tool": "ask", "with": {"question": "Ship it?", "to": "quality"}},
            {"actor": "writer", "approvers": ["troupe", "quality"]},
        ],
        ("people", "ada", "roles"): ["director", "quality"],
        ("theatre", "questions", "to"): "quality",
    }
