"""The declared roles, as other kinds read them (spec: roles, "director is built in", "The declared
roles are director and every role config declares"; roles-config design D1, D4)."""

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from troupe.core import gates, roles
from troupe.core.roles import BUILT_IN, DIRECTOR, TROUPE, Role, declared, names

QA = {"description": "Checks behaviour before release"}


def test_with_no_roles_in_config_director_alone_is_declared_with_its_built_in_description() -> None:
    assert declared({}) == {DIRECTOR: Role(DIRECTOR, BUILT_IN[DIRECTOR], built_in=True)}
    assert names({}) == (DIRECTOR,)


def test_a_declared_role_is_beside_director_with_configs_description_in_name_order() -> None:
    config = {"roles": {"qa": QA, "auditor": {"description": "Reads the books"}}}
    assert declared(config) == {
        "auditor": Role("auditor", "Reads the books", built_in=False),
        DIRECTOR: Role(DIRECTOR, BUILT_IN[DIRECTOR], built_in=True),
        "qa": Role("qa", QA["description"], built_in=False),
    }
    assert names(config) == ("auditor", DIRECTOR, "qa")


def test_configs_description_overrides_directors_and_it_stays_built_in() -> None:
    config = {"roles": {DIRECTOR: {"description": "Signs off each release"}}}
    assert declared(config)[DIRECTOR] == Role(DIRECTOR, "Signs off each release", built_in=True)


def test_directors_built_in_description_says_what_it_does_without_naming_who_holds_it() -> None:
    assert BUILT_IN == {
        DIRECTOR: "Answers the questions and approves the work that no other role is asked about."
    }


@pytest.mark.parametrize(
    "config",
    [
        pytest.param({"roles": "qa"}, id="roles that aren't a group"),
        pytest.param({"roles": {"qa": "Checks"}}, id="a role that's a value"),
        pytest.param({"roles": {"qa": {}}}, id="no description"),
        pytest.param({"roles": {"qa": {"description": "  \n"}}}, id="a blank description"),
        pytest.param({"roles": {"qa": {"description": 3}}}, id="a description that isn't text"),
        pytest.param({"roles": {TROUPE: QA}}, id="the reserved troupe"),
        pytest.param({"roles": {"Q_A": QA}}, id="a name that isn't one"),
        pytest.param({"roles": {"q" * 65: QA}}, id="a name too long"),
        pytest.param({"roles": {DIRECTOR: {"description": ""}}}, id="director overridden blank"),
    ],
)
def test_a_role_that_breaks_a_rule_is_left_out_without_raising(config: dict[str, Any]) -> None:
    assert declared(config) == {DIRECTOR: Role(DIRECTOR, BUILT_IN[DIRECTOR], built_in=True)}


@given(st.recursive(st.none() | st.text() | st.integers(), lambda c: st.dictionaries(st.text(), c)))
def test_any_tree_under_roles_reads_without_raising_and_declares_director(tree: object) -> None:
    assert DIRECTOR in declared({"roles": tree})


def test_gates_names_the_same_roles_as_roles_does() -> None:
    assert (gates.TROUPE, gates.DIRECTOR) == (roles.TROUPE, roles.DIRECTOR)
