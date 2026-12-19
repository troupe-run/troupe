"""What each role refusal says, word for word, and the reads that skip a role config holds in the
wrong (spec: roles; config-renames, "A built-in runtime or role is never renamed"). The other role
tests check a refusal's code and path; these pin its words, so a changed message is a failing
test, not a silent one."""

from typing import Any

import pytest

from troupe.core import gates
from troupe.core.config.moves import refuse_move
from troupe.core.config.projection import render
from troupe.core.config.role_checks import role_problems
from troupe.core.errors import TroupeError
from troupe.core.roles import declared

QA = {"description": "Checks behaviour before release"}


def _refused(config: dict[str, Any], path: tuple[str, ...], source: tuple[str, ...]) -> TroupeError:
    with pytest.raises(TroupeError) as caught:
        refuse_move(config, path, source)
    return caught.value


def test_renaming_part_of_a_role_says_what_can_be_renamed_and_how() -> None:
    error = _refused({"roles": {"qa": QA}}, ("roles", "qa", "x"), ("roles", "qa", "description"))
    assert error.problem.endswith(
        ": only actors.<name>, runtimes.<name>, flows.<name>, roles.<name> and people.<handle> can"
        " be renamed."
    )
    assert error.fix == (
        "Name the actor, runtime, flow, role or person itself, such as troupe config mv "
        "actors.tester actors.qa; to change a value, use troupe config set."
    )


def test_renaming_director_says_its_an_override_and_how_to_declare_another_role() -> None:
    config = {"roles": {"director": {"description": "Signs off"}}}
    error = _refused(config, ("roles", "lead"), ("roles", "director"))
    assert error.problem == (
        "director is troupe's built-in role: roles.director in config holds an override of its "
        "built-in description, not a role of its own, so it's never renamed to or from."
    )
    assert error.fix == (
        "To declare another role, set its description under its own name with troupe config set "
        "roles.<name>.description=..."
    )


def test_troupe_from_inside_a_value_is_refused_as_troupes_automatic_approver() -> None:
    [problem] = role_problems("troupe", QA, typed=[("roles",)])
    assert problem.rule == (
        "it holds a role named troupe, which is reserved: troupe is troupe's own automatic "
        "approver, never a role config declares"
    )


def test_a_bad_role_name_is_fixed_by_unsetting_it() -> None:
    [problem] = role_problems("Bad Name", QA)
    assert problem.fix == "Unset roles.Bad Name, and use a name that fits."


def test_a_role_that_is_a_value_is_fixed_by_unsetting_it() -> None:
    [problem] = role_problems("qa", "a value")
    assert problem.fix == "Unset it."


def test_a_field_troupe_writes_is_fixed_by_unsetting_it() -> None:
    [problem] = role_problems("qa", {**QA, "$schema": "../role.schema.json"})
    assert problem.path == ("roles", "qa", "$schema")
    assert problem.fix == "Unset it."


def test_every_undeclared_approver_role_is_named_once_in_order() -> None:
    [rule] = [
        problem.rule
        for problem in gates.approvers_problems(
            ["reviewer", "auditor", "director"], workspace=None, roles=("director",)
        )
        if "declared role" in problem.rule
    ]
    assert rule == (
        "reviewer and auditor aren't declared roles: the roles are director, and troupe, troupe's "
        "own automatic approver"
    )


@pytest.mark.parametrize("skipped", ["troupe", "Bad Name"])
def test_a_role_left_out_doesnt_stop_the_ones_after_it(skipped: str) -> None:
    assert "qa" in declared({"roles": {skipped: QA, "qa": QA}})


@pytest.mark.parametrize("roles", [None, "a value", ["a", "list"]])
def test_roles_that_arent_a_group_project_no_role_files(roles: object) -> None:
    assert not [path for path in render({"roles": roles}) if path.startswith("roles/")]
