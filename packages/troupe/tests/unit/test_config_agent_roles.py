"""Agents hold roles: an actor's roles, and the one-agent rule for a role a step names (spec:
actors, "An actor declares the roles it holds", "An actor can't hold a built-in role"; roles, "A
step names a role only when exactly one agent holds it", "The one-agent rule refuses whichever
change breaks it"; flows, "A flow's steps must be performable", "A role's agent works in a
worktree"; agent-roles design D3, D4, D6)."""

import copy
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from configtesting import TESTER
from troupe.core import roles
from troupe.core.config.agent_roles import agent_for, agents_holding
from troupe.core.config.kinds import Problem, problems
from troupe.core.config.projection import render

EDITOR = {"description": "Edits drafts"}
PERFORMER = ("flows", "publish", "steps", "review", "performer")


def _agent(*held: str, **fields: object) -> dict[str, Any]:
    return {**copy.deepcopy(TESTER), "roles": list(held), **fields}


def _config(
    agents: dict[str, list[str]] | None = None,
    people: dict[str, list[str]] | None = None,
    performer: str | None = "editor",
) -> dict[str, Any]:
    """``writer`` and the given agents, the role ``editor``, the given people, and the flow
    ``publish`` (``write`` then ``review``, performed by ``performer``) when it's given."""
    config: dict[str, Any] = {
        "actors": {"writer": copy.deepcopy(TESTER)},
        "roles": {"editor": EDITOR, "reviewer": {"description": "Reviews"}},
    }
    for name, held in (agents or {}).items():
        config["actors"][name] = _agent(*held)
    if people:
        config["people"] = {
            handle: {"emails": [f"{handle}@example.com"], "roles": held}
            for handle, held in people.items()
        }
    if performer is not None:
        config["flows"] = {
            "publish": {
                "start": "write",
                "steps": {
                    "write": {"performer": "writer", "next": "review"},
                    "review": {"performer": performer},
                },
            }
        }
    return config


def _only(config: dict[str, Any]) -> Problem:
    [problem] = problems(config)
    return problem


# Requirement: An actor declares the roles it holds


def test_an_agent_holding_a_declared_role_is_valid() -> None:
    assert problems(_config({"claude-editor": ["editor"]}, performer=None)) == []


def test_an_agents_file_lists_its_roles_after_its_workspace() -> None:
    config = {"roles": {"editor": EDITOR}, "actors": {"claude-editor": _agent("editor")}}
    text = render(config)["actors/claude-editor.yaml"].decode("utf-8")
    assert "roles:\n  - editor\n" in text
    assert text.index("expect:") < text.index("roles:")


def test_an_undeclared_role_is_refused_naming_it_and_the_command_that_declares_it() -> None:
    problem = _only(_config({"claude-editor": ["nobody"]}, performer=None))
    assert problem.path == ("actors", "claude-editor", "roles")
    assert "nobody isn't a declared role" in problem.rule
    assert 'troupe config set roles.nobody.description="<what it\'s for>"' in problem.fix


def test_a_role_listed_twice_is_refused_naming_it() -> None:
    problem = _only(_config({"claude-editor": ["editor", "editor"]}, performer=None))
    assert problem.path == ("actors", "claude-editor", "roles")
    assert problem.rule == "editor is listed twice"


def test_roles_that_arent_a_list_are_refused_by_the_schema() -> None:
    config = _config(performer=None)
    config["actors"]["claude-editor"] = {**copy.deepcopy(TESTER), "roles": "editor"}
    assert [p.path for p in problems(config)] == [("actors", "claude-editor", "roles")]


# Requirement: An actor can't hold a built-in role


@pytest.mark.parametrize("built_in", sorted(roles.BUILT_IN))
def test_a_built_in_role_is_refused_naming_it_and_the_fix_to_declare_one(built_in: str) -> None:
    problem = _only(_config({"claude-editor": [built_in]}, performer=None))
    assert problem.path == ("actors", "claude-editor", "roles")
    assert problem.rule == (
        f"{built_in} is one of troupe's built-in roles, which only people hold, so an agent can't "
        "list it"
    )
    assert 'troupe config set roles.<name>.description="<what it\'s for>"' in problem.fix
    assert "troupe config set --json actors.claude-editor.roles='[\"<name>\"]'" in problem.fix


def test_the_refusal_hangs_on_being_built_in_not_on_the_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(roles, "BUILT_IN", {})
    config = _config({"claude-editor": ["director"]}, performer=None)
    config["roles"]["director"] = {"description": "Decides"}
    assert problems(config) == []


# Requirement: A step names a role only when exactly one agent holds it


def test_a_step_naming_a_role_one_agent_holds_is_valid() -> None:
    config = _config({"claude-editor": ["editor"]})
    assert problems(config) == []
    assert agent_for(config, "editor") == "claude-editor"


def test_a_step_naming_a_role_two_agents_hold_is_refused_naming_both() -> None:
    problem = _only(_config({"claude-editor": ["editor"], "gpt-editor": ["editor"]}))
    assert problem.path == ("actors", "gpt-editor", "roles")
    assert "step review of publish names the role editor" in problem.rule
    assert "the agents claude-editor and gpt-editor" in problem.rule
    assert PERFORMER in problem.related
    assert ("actors", "claude-editor", "roles") in problem.related
    assert "flows.publish.steps.review.performer=<agent>" in problem.fix


def test_the_fix_for_a_second_holder_is_the_full_command_that_takes_it_back() -> None:
    # Its other roles stay in the command, so running it as given drops only the one role.
    problem = _only(_config({"claude-editor": ["editor"], "gpt-editor": ["reviewer", "editor"]}))
    assert "troupe config set --json actors.gpt-editor.roles='[\"reviewer\"]'" in problem.fix


def test_a_person_holding_a_role_an_agent_performs_is_refused_naming_both() -> None:
    problem = _only(_config({"claude-editor": ["editor"]}, {"sam": ["editor"]}))
    assert problem.path == ("people", "sam", "roles")
    assert "the agent claude-editor and the person sam" in problem.rule
    assert PERFORMER in problem.related
    assert "troupe config set --json people.sam.roles='[]'" in problem.fix


def test_a_role_only_people_hold_is_refused_with_a_fix_that_also_takes_it_from_them() -> None:
    problem = _only(_config(people={"sam": ["editor", "reviewer"]}))
    assert problem.path == PERFORMER
    assert "no agent holds it (the person sam holds it)" in problem.rule
    # One change gives it to an agent and takes it from sam, or it'd be refused as shared next.
    assert (
        "troupe config set --json actors.<agent>.roles='[\"editor\"]' "
        "people.sam.roles='[\"reviewer\"]'"
    ) in problem.fix
    assert agent_for(_config(people={"sam": ["editor"]}), "editor") is None


def test_a_role_nobody_holds_is_refused_naming_the_step() -> None:
    problem = _only(_config())
    assert problem.path == PERFORMER
    assert "names the role editor as its performer, but no agent holds it:" in problem.rule
    assert ("roles", "editor") in problem.related


def test_the_built_in_director_as_a_performer_is_refused_as_no_agents() -> None:
    problem = _only(_config(performer="director"))
    assert problem.path == PERFORMER
    assert "no agent holds it" in problem.rule
    # An agent can't list a built-in role, so the fix offers only an actor (#910 review).
    assert "actors.<agent>" not in problem.fix
    assert "troupe config set flows.publish.steps.review.performer=<actor>" in problem.fix


def test_a_role_no_step_names_may_be_held_by_any_number_of_agents_and_people() -> None:
    config = _config(
        {"claude-editor": ["reviewer"], "gpt-editor": ["reviewer"]},
        {"sam": ["reviewer"]},
        performer=None,
    )
    assert problems(config) == []
    assert agents_holding(config, "reviewer") == ("claude-editor", "gpt-editor")


def test_a_performer_neither_an_actor_nor_a_role_is_refused_naming_both_kinds() -> None:
    problem = _only(_config(performer="nobody"))
    assert problem.path == PERFORMER
    assert problem.rule == "step review's performer nobody isn't an actor or a role config has"
    assert "troupe config get roles" in problem.fix
    assert 'troupe config set roles.nobody.description="<what it\'s for>"' in problem.fix


def test_removing_a_role_a_step_performs_is_refused_naming_the_step() -> None:
    config = _config({"claude-editor": ["editor"]})
    del config["roles"]["editor"]
    paths = [p.path for p in problems(config)]
    assert PERFORMER in paths


# Requirement: A role's agent works in a worktree


def test_a_roles_agent_working_in_the_theatre_is_refused_naming_its_workspace() -> None:
    config = _config({"claude-editor": ["editor"]})
    config["actors"]["claude-editor"]["workspace"] = "theatre"
    problem = _only(config)
    assert problem.path == PERFORMER
    assert "held by claude-editor, which works in the theatre" in problem.rule
    assert ("actors", "claude-editor", "workspace") in problem.related
    assert "troupe config set actors.claude-editor.workspace=worktree" in problem.fix
    assert "troupe config set flows.publish.steps.review.performer=<actor>" in problem.fix


# The rule, for any holders


@given(
    agents=st.sets(st.sampled_from(["a-one", "a-two", "a-three"])),
    handles=st.sets(st.sampled_from(["p-one", "p-two"])),
)
def test_a_step_named_role_is_accepted_exactly_when_one_agent_and_no_person_holds_it(
    agents: set[str], handles: set[str]
) -> None:
    config = _config({a: ["editor"] for a in agents}, {h: ["editor"] for h in handles})
    found = problems(config)
    if len(agents) == 1 and not handles:
        assert found == []
        return
    assert found
    holders = [("actors", a, "roles") for a in sorted(agents)]
    holders += [("people", h, "roles") for h in sorted(handles)]
    for problem in found:
        spans = {problem.path, *problem.related}
        assert PERFORMER in spans or not agents
        assert all(holder in spans for holder in holders)


# Requirement: A role's rename carries the agents that hold it and the steps it performs


def test_a_roles_rename_carries_its_agents_roles_and_the_steps_it_performs() -> None:
    from troupe.core.config.changes import RENAMED_FROM, rename

    config = _config({"claude-editor": ["reviewer", "editor"]})
    entries = rename(config, ("roles", "copy-editor"), ("roles", "editor"))
    assert entries[0]["path"] == ["roles", "copy-editor"]
    assert entries[0][RENAMED_FROM] == ["roles", "editor"]
    assert [(e["path"], e.get("after")) for e in entries[1:]] == [
        (["actors", "claude-editor", "roles"], ["reviewer", "copy-editor"]),
        (list(PERFORMER), "copy-editor"),
    ]
