"""The approvers' rules, the default list and troupe's own actor (spec: gates, config; manual-gates
design D2, D5)."""

import re

import pytest
from hypothesis import given
from hypothesis import strategies as st

from event_schemas import is_valid, lineage
from troupe.core import gates
from troupe.platform import processes

ROLES = ("director", "qa")
"""The roles a theatre declaring qa has: director is built in."""


def rules(approvers: list[str], workspace: str | None = None) -> list[str]:
    return [
        problem.rule
        for problem in gates.approvers_problems(approvers, workspace=workspace, roles=ROLES)
    ]


def test_an_actor_that_sets_no_approvers_gets_troupe_then_director() -> None:
    assert gates.resolve(None) == gates.Approvers(("troupe", "director"), "default")


def test_an_actor_that_sets_approvers_gets_its_own_with_source_actor() -> None:
    assert gates.resolve(["director"]) == gates.Approvers(("director",), "actor")


@pytest.mark.parametrize(
    "approvers", [["director"], ["troupe", "director"], ["qa"], ["troupe", "qa"]]
)
def test_a_list_ending_in_a_declared_role_with_troupe_only_first_is_accepted(
    approvers: list[str],
) -> None:
    assert rules(approvers) == []


def test_troupe_alone_is_refused_because_the_last_approver_must_be_a_role_other_than_troupe() -> (
    None
):
    [rule] = rules(["troupe"])
    assert rule == (
        "the last approver must be a role other than troupe, such as director, so work troupe "
        "can't keep is always cued to a role"
    )


def test_troupe_after_another_role_is_refused_saying_it_can_come_only_first() -> None:
    assert "troupe can come only first: after another role, it could never be reached" in rules(
        ["director", "troupe"]
    )


def test_an_empty_list_is_refused_and_the_fix_says_unsetting_gives_the_default() -> None:
    [problem] = gates.approvers_problems([], workspace=None, roles=ROLES)
    assert "a role other than troupe" in problem.rule
    assert "unset approvers to get the default, troupe, director" in problem.fix


def test_a_role_named_twice_is_refused_naming_it() -> None:
    assert rules(["director"] * 2) == ["director is named more than once"]


def test_a_role_that_isnt_declared_is_refused_naming_it_and_the_declared_roles() -> None:
    [problem] = gates.approvers_problems(["reviewer"], workspace=None, roles=ROLES)
    assert problem.rule == (
        "reviewer isn't a declared role: the roles are director and qa, and troupe, troupe's own "
        "automatic approver"
    )
    assert 'troupe config set roles.reviewer.description="..."' in problem.fix
    assert problem.undeclared == ("reviewer",)


def test_two_undeclared_roles_are_named_together_once_each() -> None:
    [problem, *_] = gates.approvers_problems(
        ["ops", "reviewer", "ops"], workspace=None, roles=ROLES
    )
    assert problem.rule.startswith("ops and reviewer aren't declared roles")
    assert problem.undeclared == ("ops", "reviewer")


def test_three_undeclared_roles_and_three_declared_are_each_listed_with_commas_then_and() -> None:
    [problem, *_] = gates.approvers_problems(
        ["ops", "reviewer", "auditor", "director"],
        workspace=None,
        roles=("director", "qa", "release"),
    )
    assert problem.rule == (
        "ops, reviewer and auditor aren't declared roles: the roles are director, qa and release, "
        "and troupe, troupe's own automatic approver"
    )
    assert problem.fix == (
        'Declare it first (troupe config set roles.ops.description="..."), or name a declared role.'
    )


def test_a_role_nobody_holds_is_accepted_since_no_rule_asks_who_holds_one() -> None:
    # The rules take only the declared roles' names: there's nothing about holders to ask.
    assert gates.approvers_problems(["troupe", "qa"], workspace=None, roles=ROLES) == []


def test_two_roles_after_troupe_are_refused_keeping_the_first() -> None:
    [problem] = gates.approvers_problems(["troupe", "qa", "director"], workspace=None, roles=ROLES)
    assert problem.rule == (
        "only one role after troupe can be reached until approvals can time out: use [troupe, qa]"
    )
    assert problem.fix == (
        "Set approvers to [troupe, qa], or unset them to get the default, troupe, director."
    )


def test_two_roles_without_troupe_are_refused_keeping_the_first() -> None:
    assert rules(["qa", "director"]) == [
        "only one role can be reached until approvals can time out: use [qa]"
    ]


def test_no_rule_names_an_issue() -> None:
    every = [
        ["troupe"],
        [],
        ["director", "troupe"],
        ["director", "director"],
        ["reviewer"],
        ["troupe", "qa", "director"],
        ["qa", "director"],
    ]
    for approvers in every:
        for problem in gates.approvers_problems(approvers, workspace=None, roles=ROLES):
            assert "#" not in problem.rule + problem.fix


def test_approvers_on_an_actor_that_works_in_the_theatre_are_refused() -> None:
    [rule] = rules(["director"], workspace="theatre")
    assert "works in the theatre has no gate" in rule


@given(st.lists(st.sampled_from(["troupe", "director", "qa", "reviewer"]), max_size=4))
def test_a_list_is_accepted_exactly_when_it_keeps_every_rule(approvers: list[str]) -> None:
    others = [name for name in approvers if name != "troupe"]
    keeps = (
        bool(approvers)
        and len(set(approvers)) == len(approvers)
        and "troupe" not in approvers[1:]
        and approvers[-1] != "troupe"
        and set(others) <= set(ROLES)
        and len(others) == 1
    )
    assert (rules(approvers) == []) == keeps


def test_troupes_actor_names_the_core_on_this_host_and_fits_the_lineage_schema() -> None:
    actor = gates.troupe_actor()
    assert actor.id == f"core@{processes.host_name()}"
    assert is_valid(lineage(actor=actor.to_data()), "lineage.schema.json")


@pytest.mark.parametrize(
    ("given_name", "expected"),
    [
        ("Build-01.local", "build-01.local"),
        ("my host", "my-host"),
        ("a@b", "a-b"),
        ("  ", "localhost"),
    ],
)
def test_the_host_name_is_lower_case_with_no_space_or_at_sign(
    monkeypatch: pytest.MonkeyPatch, given_name: str, expected: str
) -> None:
    import socket

    monkeypatch.setattr(socket, "gethostname", lambda: given_name)
    assert processes.host_name() == expected
    assert re.fullmatch(r"[^\s@]+", processes.host_name())
