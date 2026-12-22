"""What the roles a question may name reach, line by line, where the end-to-end tests don't: a
rename's entries in full, trees of odd shapes, the roles a problem relates to, the recording an ask
step is checked against, the roles a performance keeps, and a mid-step call's own field names
(questions-to-roles design D1, D3, D5)."""

from typing import Any

import pytest

from configtesting import TESTER
from flowmaps import as_map
from troupe.core import roles, tools
from troupe.core.config.changes import rename, value_hash
from troupe.core.config.kinds import problems
from troupe.core.runs.plan import Asking

QA = {"description": "Checks behaviour before release"}
WRITER = TESTER
SHIP: dict[str, Any] = {
    "headline": "Ship the writer's change to reviewers?",
    "synopsis": "writer changed the CLI's flags; see the diff.",
    "answer": {"type": "yes-no"},
}
MID: dict[str, Any] = {**SHIP, "recommendation": {"answer": "yes", "rationale": "it's tested"}}
"""A question as an agent asks it: an agent's question always recommends."""


def _flow(*steps: dict[str, Any], **more: Any) -> dict[str, Any]:  # noqa: ANN401 - config
    return {"actors": {"writer": WRITER}, "flows": {"review": as_map(steps)}, **more}


def _ask(**given: Any) -> dict[str, Any]:  # noqa: ANN401 - config
    return {"tool": "ask", "with": {**SHIP, **given}}


# A role's rename (config.changes._role_references)


def test_a_renames_entry_for_a_to_holds_the_old_values_hash_as_its_before() -> None:
    tree = {"roles": {"qa": QA}, "theatre": {"questions": {"to": "qa"}}}
    entries = rename(tree, ("roles", "quality"), ("roles", "qa"))
    assert entries[1] == {
        "path": ["theatre", "questions", "to"],
        "before": value_hash("qa"),
        "after": "quality",
    }


@pytest.mark.parametrize(
    "flows", ["x", ["review"], {"review": "x"}, {"review": ["x"]}, {"review": {"steps": "x"}}]
)
def test_a_rename_reads_past_flows_of_any_other_shape(flows: object) -> None:
    tree = {"roles": {"qa": QA}, "flows": flows}
    entries = rename(tree, ("roles", "quality"), ("roles", "qa"))
    assert [entry["path"] for entry in entries] == [["roles", "quality"]]


# The theatre's to (config.question_roles) and the schema's check of the rest


def test_the_theatres_to_that_isnt_a_roles_name_is_refused_once() -> None:
    # question_roles refuses it; the schema, which checks the rest of the group, never repeats it.
    found = problems({"theatre": {"questions": {"to": "Reviewer"}}})
    assert [p.path for p in found] == [("theatre", "questions", "to")]


def test_the_theatres_to_is_checked_alongside_each_actors() -> None:
    config = {
        "theatre": {"questions": {"to": "ops"}},
        "actors": {"writer": {**WRITER, "questions": {"to": "qa"}}},
    }
    assert [p.path for p in problems(config)] == [
        ("actors", "writer", "questions", "to"),
        ("theatre", "questions", "to"),
    ]


# An ask step's problems (config.tool_steps)


def test_a_flow_with_a_bad_name_set_inside_a_value_is_named_by_its_group() -> None:
    # The name came from inside the value set at flows, so it's never repeated (kinds' typed).
    found = problems(
        _flow({"actor": "writer"}) | {"flows": {"Review": {"steps": []}}}, (), {("flows",)}
    )
    assert [p.path for p in found] == [("flows",)]
    assert "Review" not in found[0].rule


@pytest.mark.parametrize("to", ["Reviewer", "a" * 65])
def test_an_ask_steps_to_that_isnt_a_roles_name_relates_to_no_role(to: str) -> None:
    [found] = problems(_flow(_ask(to=to)))
    assert found.related == ()


def test_an_ask_steps_other_problems_relate_to_no_role_even_when_it_names_one() -> None:
    [found] = problems(_flow(_ask(to="qa", headline=""), roles={"qa": QA}))
    assert "with.headline" in found.rule
    assert found.related == ()


def test_an_ask_steps_recommendation_is_checked_against_todays_date() -> None:
    step = _ask(
        answer={"type": "date", "min": "today"},
        recommendation={"answer": "2000-01-01", "rationale": "long ago"},
    )
    [found] = problems(_flow(step))
    assert "with.recommendation.answer" in found.rule


# The roles a performance keeps (runs.plan.Asking)


def test_a_performances_asking_keeps_the_roles_config_declares() -> None:
    asking = Asking.of({"roles": {"qa": QA}}, {})
    assert asking.roles == tuple(roles.declared({"roles": {"qa": QA}}).values())
    assert [role.name for role in asking.roles] == ["director", "qa"]


# A mid-step ask's inputs (tools.mid_step_inputs)


def test_a_mid_step_ask_checked_without_roles_takes_the_role_it_names() -> None:
    # None: the host has checked it against the roles run start offered already.
    parsed = tools.mid_step_inputs("ask", {**MID, "to": "qa"}, roles=None)
    assert "to" in parsed


def test_a_mid_step_asks_problem_names_its_field_without_a_prefix() -> None:
    with pytest.raises(
        ValueError,
        match=r"^ask's question isn't valid: to isn't a declared role; valid: one of the declared "
        r"roles: director$",
    ):
        tools.mid_step_inputs("ask", {**MID, "to": "qa"}, roles=("director",))
