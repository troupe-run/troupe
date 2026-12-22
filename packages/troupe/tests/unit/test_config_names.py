"""The names actors, roles and flows share, and the reserved ones none of them may take (spec:
config, "Actors, roles and flows share one set of names", "Some names are reserved"; shared-names
design D1, D2)."""

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from troupe.core.config.kinds import Problem, problems
from troupe.core.config.names import RESERVED_NAMES, reserved_problem, shared_problems
from troupe.core.config.role_checks import role_problems

ACTOR: dict[str, Any] = {
    "runner": "scripted",
    "options": {"script": {"steps": [{"exit": 0}]}},
    "expect": [],
    "workspace": "worktree",
}
ROLE = {"description": "Checks behaviour before release"}


def _flow(actor: str = "writer") -> dict[str, Any]:
    return {"steps": {actor: {"performer": actor}}}


def _only(config: dict[str, Any]) -> Problem:
    [problem] = problems(config)
    return problem


# Requirement: Some names are reserved


def test_the_reserved_names_are_troupe_land_discard_and_stop() -> None:
    assert sorted(RESERVED_NAMES) == ["discard", "land", "stop", "troupe"]


def test_declaring_the_role_troupe_is_refused_naming_troupe_itself() -> None:
    problem = _only({"roles": {"troupe": {"description": "Automatic checks"}}})
    assert problem.path == ("roles", "troupe")
    assert problem.rule == (
        "troupe is reserved: it's troupe itself, as its landing check is recorded, so no actor, "
        "role, flow or step can take it"
    )
    assert problem.fix == (
        "Give the role another name. To rename one config holds: troupe config mv roles.troupe "
        "roles.<name>"
    )


def test_a_reserved_name_from_inside_a_value_is_named_by_its_group() -> None:
    [problem] = role_problems("troupe", ROLE, typed=[("roles",)])
    assert problem.path == ("roles",)
    assert problem.rule.startswith("it holds a role named troupe, which is reserved")
    assert problem.fix == "Set roles without it, and give the role another name."


def test_the_role_troupe_is_refused_whatever_it_holds() -> None:
    assert [p.path for p in problems({"roles": {"troupe": "x"}})] == [("roles", "troupe")]


def test_an_actor_named_discard_is_refused_as_a_built_in_end() -> None:
    problem = _only({"actors": {"discard": ACTOR}})
    assert problem.path == ("actors", "discard")
    assert problem.rule.startswith("discard is reserved: it's a built-in end of a flow")
    assert "troupe config mv actors.discard actors.<name>" in problem.fix


def test_a_flow_named_stop_is_refused_as_a_built_in_end() -> None:
    problem = _only({"actors": {"writer": ACTOR}, "flows": {"stop": _flow()}})
    assert problem.path == ("flows", "stop")
    assert problem.rule.startswith("stop is reserved: it's a built-in end of a flow")
    assert "troupe config mv flows.stop flows.<name>" in problem.fix


def test_a_role_named_land_is_refused_as_the_built_in_end_that_lands_the_work() -> None:
    problem = _only({"roles": {"land": ROLE}})
    assert problem.path == ("roles", "land")
    assert problem.rule.startswith(
        "land is reserved: it's a built-in end of a flow, which lands the work"
    )
    assert "troupe config mv roles.land roles.<name>" in problem.fix


def test_an_actor_named_troupe_is_refused_as_troupes_automatic_approver() -> None:
    problem = _only({"actors": {"troupe": ACTOR}})
    assert problem.path == ("actors", "troupe")
    assert "troupe itself, as its landing check is recorded" in problem.rule


@pytest.mark.parametrize("name", sorted(RESERVED_NAMES))
@pytest.mark.parametrize(
    ("kind", "config"),
    [
        ("actors", lambda name: {"actors": {name: ACTOR}}),
        ("roles", lambda name: {"roles": {name: ROLE}}),
        ("flows", lambda name: {"actors": {"writer": ACTOR}, "flows": {name: _flow()}}),
    ],
)
def test_each_reserved_name_is_one_problem_for_each_kind(
    name: str,
    kind: str,
    config: Any,  # noqa: ANN401
) -> None:
    problem = _only(config(name))
    assert problem.path == (kind, name)
    assert problem.rule.startswith(f"{name} is reserved: it's {RESERVED_NAMES[name]}")


@pytest.mark.parametrize("name", sorted(RESERVED_NAMES))
def test_a_reserved_step_id_is_refused_naming_the_step_and_why(name: str) -> None:
    # spec: flows, "A reserved step id" (flow-steps-map task 2.5).
    flow = {"start": name, "steps": {name: {"performer": "writer"}}}
    problem = _only({"actors": {"writer": ACTOR}, "flows": {"review": flow}})
    assert problem.path == ("flows", "review", "steps", name)
    assert problem.rule == (
        f"{name} is reserved: it's {RESERVED_NAMES[name]}, so no actor, role, flow or step can "
        "take it"
    )
    assert problem.fix == (
        f"Give the step another name. To rename one config holds: troupe config mv "
        f"flows.review.steps.{name} flows.review.steps.<name>"
    )


def test_a_reserved_step_id_typed_in_a_flow_is_named_by_the_steps_group() -> None:
    flow = {"steps": {"stop": {"performer": "writer"}}}
    [problem] = [
        p
        for p in problems(
            {"actors": {"writer": ACTOR}, "flows": {"review": flow}}, typed=[("flows", "review")]
        )
        if p.path[:3] == ("flows", "review", "steps")
    ]
    assert problem.path == ("flows", "review", "steps")
    assert problem.rule.startswith("it holds a step named stop, which is reserved")
    assert problem.fix == "Set flows.review.steps without it, and give the step another name."


def test_a_reserved_step_name_reads_as_a_step() -> None:
    problem = reserved_problem("step", ("flows", "review", "steps", "stop"))
    assert problem.path == ("flows", "review", "steps", "stop")
    assert problem.fix.startswith("Give the step another name.")


# Requirement: Actors, roles and flows share one set of names


def test_a_role_named_like_an_actor_is_refused_on_the_role_naming_both() -> None:
    problem = _only({"actors": {"qa": ACTOR}, "roles": {"qa": ROLE}})
    assert problem.path == ("roles", "qa")
    assert problem.related == (("actors", "qa"),)
    assert problem.rule == (
        "an actor is named 'qa' too: actors, roles and flows share one set of names, so a name a "
        "step or troupe perform gives means one of them"
    )
    assert problem.fix == "Rename one of them: troupe config mv roles.qa roles.<name>"


def test_a_flow_named_like_a_role_is_refused_on_the_flow_naming_the_role() -> None:
    problem = _only(
        {"actors": {"writer": ACTOR}, "roles": {"editor": ROLE}, "flows": {"editor": _flow()}}
    )
    assert problem.path == ("flows", "editor")
    assert problem.related == (("roles", "editor"),)
    assert problem.rule.startswith("a role is named 'editor' too")


def test_a_flow_named_like_an_actor_is_refused_naming_both() -> None:
    problem = _only({"actors": {"writer": ACTOR}, "flows": {"writer": _flow()}})
    assert problem.path == ("flows", "writer")
    assert problem.related == (("actors", "writer"),)
    assert problem.rule.startswith("an actor is named 'writer' too")
    assert problem.fix == "Rename one of them: troupe config mv flows.writer flows.<name>"


def test_an_actor_named_like_the_built_in_role_is_refused_on_the_actor() -> None:
    problem = _only({"actors": {"director": ACTOR}})
    assert problem.path == ("actors", "director")
    assert problem.related == (("roles", "director"),)
    assert problem.rule.startswith("the built-in role is named 'director' too")
    assert problem.fix == "Rename the actor: troupe config mv actors.director actors.<name>"


def test_a_flow_named_director_is_refused_on_the_flow_even_with_directors_override() -> None:
    problem = _only(
        {
            "actors": {"writer": ACTOR},
            "roles": {"director": {"description": "Signs off"}},
            "flows": {"director": _flow()},
        }
    )
    assert problem.path == ("flows", "director")
    assert problem.related == (("roles", "director"),)
    assert problem.fix == "Rename the flow: troupe config mv flows.director flows.<name>"


def test_a_name_all_three_hold_is_refused_on_the_role_and_the_flow() -> None:
    found = problems(
        {
            "actors": {"qa": ACTOR, "writer": ACTOR},
            "roles": {"qa": ROLE},
            "flows": {"qa": _flow()},
        }
    )
    assert [(p.path, p.related) for p in found] == [
        (("flows", "qa"), (("actors", "qa"), ("roles", "qa"))),
        (("roles", "qa"), (("actors", "qa"),)),
    ]
    assert found[0].rule.startswith("an actor and a role are named 'qa' too")


def test_an_actor_named_director_and_a_flow_named_director_both_name_the_role() -> None:
    found = shared_problems(
        {"actors": {"director": ACTOR, "writer": ACTOR}, "flows": {"director": _flow()}}
    )
    assert [(p.path, p.related) for p in found] == [
        (("actors", "director"), (("roles", "director"),)),
        (("flows", "director"), (("roles", "director"), ("actors", "director"))),
    ]


def test_names_no_two_kinds_share_have_no_problem() -> None:
    assert (
        shared_problems(
            {"actors": {"writer": ACTOR}, "roles": {"qa": ROLE}, "flows": {"review": _flow()}}
        )
        == []
    )


@pytest.mark.parametrize(
    "config",
    [
        {"actors": {"troupe": ACTOR}, "roles": {"troupe": ROLE}},
        {"actors": {"Q_A": ACTOR}, "flows": {"Q_A": _flow()}},
        {"actors": {"qa": "x"}, "roles": {"qa": ROLE}},
        {"actors": {"qa": ACTOR}, "roles": {"qa": {"description": " "}}},
    ],
    ids=["reserved", "not-a-name", "not-a-group", "role-without-description"],
)
def test_a_name_another_rule_refuses_isnt_also_a_shared_name(config: dict[str, Any]) -> None:
    assert shared_problems(config) == []


def test_a_role_with_a_reserved_name_isnt_declared() -> None:
    from troupe.core import roles

    declared = roles.names(
        {"roles": {"discard": ROLE, "land": ROLE, "stop": ROLE, "troupe": ROLE, "qa": ROLE}}
    )
    assert declared == ("director", "qa")


_NAMES = st.sampled_from(["qa", "writer", "director", "review"])


@given(
    actors=st.sets(_NAMES),
    roles=st.sets(_NAMES),
    flows=st.sets(_NAMES),
)
def test_each_shared_name_is_one_problem_on_each_holder_but_the_first_or_the_built_in(
    actors: set[str], roles: set[str], flows: set[str]
) -> None:
    config = {
        "actors": {name: ACTOR for name in actors},
        "roles": {name: ROLE for name in roles},
        "flows": {name: _flow() for name in flows},
    }
    found = shared_problems(config)
    paths = [problem.path for problem in found]
    assert len(paths) == len(set(paths))
    for name in actors | roles | flows | {"director"}:
        holders = [
            kind
            for kind, held in (
                ("actors", actors),
                ("roles", roles | {"director"}),
                ("flows", flows),
            )
            if name in held
        ]
        flagged = [path[0] for path in paths if path[1] == name]
        if len(holders) < 2:
            assert flagged == []
        elif name == "director":
            assert flagged == [kind for kind in holders if kind != "roles"]
        else:
            assert flagged == holders[1:]
    for problem in found:
        assert problem.path not in problem.related
        assert all(related[1] == problem.path[1] for related in problem.related)


def test_a_step_named_land_is_refused_as_the_built_in_end_that_lands_the_work() -> None:
    flow = {"steps": {"land": {"performer": "writer"}}}
    [problem] = [
        p
        for p in problems({"actors": {"writer": ACTOR}, "flows": {"review": flow}})
        if p.path[:3] == ("flows", "review", "steps")
    ]
    assert "land is reserved: it's a built-in end of a flow, which lands the work" in problem.rule
