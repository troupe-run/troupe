"""ask offered mid-step, and troupe's re-check of an ask its runner paused on (spec: tools, "ask's
mid-step inputs are its question's fields"; runner-protocol, "A pausing tool's shaped input
carries its schema", "The host re-checks an ask it's paused on", "Run start's ask carries the
declared roles"; agent-questions, "The ask tool tells the agent what each role is for"; mid-step-ask
design D1, D3, D5; questions-to-roles design D3, D4).

The SDK's own tests read ask as run start offers it from ``ask_pausing.json``: the first test here
keeps that file what troupe sends."""

import json
from pathlib import Path
from typing import Any

import pytest

from protocol_schemas import ROOT
from troupe.core import roles, tools
from troupe.core.runners.pausing import pause_problem
from troupe.core.tools import Shaped
from troupe_plugin_sdk import runner as p

QUESTION: dict[str, Any] = {
    "headline": "Keep the v1 flag or drop it?",
    "synopsis": "Nothing in the theatre reads --v1 any more.",
    "answer": {"type": "choice", "options": [{"label": "keep"}, {"label": "drop"}]},
    "recommendation": {"answer": "drop", "rationale": "nobody passes it"},
}
SDK_FIXTURE = ROOT / "packages/troupe-plugin-sdk/tests/ask_pausing.json"
QA = "Checks behaviour before release"
DECLARED = tuple(roles.declared({"roles": {"qa": {"description": QA}}}).values())
"""The roles of a theatre that declares qa beside the built-in director."""


def _ask() -> p.PausingTool:
    return tools.pausing_tool("ask", DECLARED)


def test_the_sdks_fixture_is_ask_as_run_start_offers_it() -> None:
    fixture = json.loads(SDK_FIXTURE.read_text(encoding="utf-8"))
    assert fixture == _ask().to_data()


# Requirement: Run start's ask carries the declared roles (runner-protocol)


def test_asks_to_may_name_exactly_the_declared_roles() -> None:
    to = _ask().inputs["to"]
    assert to.schema is not None
    assert to.schema["enum"] == ["director", "qa"]
    assert _ask().roles() == ("director", "qa")


def test_with_no_roles_declared_ask_offers_director_alone() -> None:
    offered = tools.pausing_tool("ask", tuple(roles.declared({}).values()))
    assert offered.roles() == ("director",)


def test_asks_description_lists_each_role_with_what_its_for() -> None:
    description = _ask().description
    assert f"- director: {roles.BUILT_IN['director']}" in description
    assert f"- qa: {QA}" in description
    assert description.index("- director:") < description.index("- qa:")


def test_asks_description_gives_directors_description_as_config_overrides_it() -> None:
    config = {"roles": {"director": {"description": "Signs off each release"}}}
    offered = tools.pausing_tool("ask", tuple(roles.declared(config).values()))
    assert "- director: Signs off each release" in offered.description
    assert roles.BUILT_IN["director"] not in offered.description


def test_ask_is_never_offered_without_the_roles() -> None:
    with pytest.raises(ValueError, match="only ask, is offered with the roles"):
        tools.pausing_tool("ask")


def test_no_other_pausing_tool_takes_roles() -> None:
    with pytest.raises(ValueError, match="only ask, is offered with the roles"):
        tools.pausing_tool("wait", DECLARED)


def _keys(node: object) -> set[str]:
    if isinstance(node, dict):
        return set(node) | {key for value in node.values() for key in _keys(value)}
    if isinstance(node, list):
        return {key for value in node for key in _keys(value)}
    return set()


def test_each_shaped_input_carries_its_schema_resolved_in_full() -> None:
    offered = _ask()
    assert set(offered.inputs) == {
        "headline",
        "synopsis",
        "detail",
        "answer",
        "recommendation",
        "to",
    }
    for name, field in offered.inputs.items():
        assert field.shaped, name
        assert field.schema is not None
        assert not {"$ref", "$defs", "$id", "$schema", "$dynamicRef"} & _keys(field.schema), name
    required = {name for name, field in offered.inputs.items() if field.required}
    assert required == {"headline", "answer", "recommendation"}


def test_ask_json_declares_no_limit_mid_step() -> None:
    declared = json.loads((Path(tools.__file__).parent / "ask.json").read_text(encoding="utf-8"))
    assert not {"timeout", "onTimeout"} & set(declared["midStep"]["inputs"])


# Requirement: The host re-checks an ask it's paused on (runner-protocol)


def _problem(given: dict[str, Any]) -> str | None:
    pause = p.PauseCall(call_id="q1", tool="ask", input=given)
    return pause_problem(pause, [_ask()], {"q1": "ask"})


def test_a_checked_ask_passes_and_parses_to_shaped_inputs() -> None:
    assert _problem(QUESTION) is None
    parsed = tools.mid_step_inputs("ask", QUESTION, roles=("director",))
    assert all(isinstance(value, Shaped) for value in parsed.values())
    assert parsed["recommendation"] == Shaped(
        "https://troupe.run/protocol/question.schema.json#/$defs/recommendation",
        QUESTION["recommendation"],
    )


@pytest.mark.parametrize(
    ("given", "said"),
    [
        (
            {key: value for key, value in QUESTION.items() if key != "recommendation"},
            "recommendation is missing",
        ),
        ({**QUESTION, "timeout": "1h"}, "doesn't take timeout"),
        ({**QUESTION, "headline": 3}, "headline isn't JSON of"),
        ({**QUESTION, "to": "reviewer"}, "to isn't a declared role"),
        ({**QUESTION, "to": "Reviewer"}, "to isn't JSON of"),
        (
            {**QUESTION, "recommendation": {"answer": "remove", "rationale": "x"}},
            "recommendation.answer",
        ),
        (
            {key: value for key, value in QUESTION.items() if key != "synopsis"},
            "isn't valid",
        ),
    ],
    ids=[
        "no recommendation",
        "a limit in the call",
        "a headline that isn't text",
        "a role run start didn't offer",
        "a role that isn't a name",
        "a recommendation the type doesn't take",
        "neither a synopsis nor detail",
    ],
)
def test_an_ask_the_runner_shouldnt_have_paused_on_is_its_protocol_violation(
    given: dict[str, Any], said: str
) -> None:
    problem = _problem(given)
    assert problem is not None
    assert problem.startswith("a paused result's input for ask isn't one it takes: ")
    assert said in problem


def test_an_ask_to_a_role_run_start_offered_is_taken() -> None:
    assert _problem({**QUESTION, "to": "qa"}) is None


def test_the_host_checks_an_asks_role_against_what_run_start_offered_not_config() -> None:
    # Offered director alone, the runner shouldn't have paused on qa, whatever config says now.
    pause = p.PauseCall(call_id="q1", tool="ask", input={**QUESTION, "to": "qa"})
    alone = tools.pausing_tool("ask", tuple(roles.declared({}).values()))
    problem = pause_problem(pause, [alone], {"q1": "ask"})
    assert problem is not None
    assert "to isn't a declared role; valid: one of the declared roles: director" in problem


def test_a_recommendation_outside_a_today_bound_is_left_to_troupes_record() -> None:
    # The runner checked it a moment before, perhaps on the other side of midnight: troupe's
    # recording decides, so a day's change is the step's failure, never the runner's violation.
    question = {
        **QUESTION,
        "answer": {"type": "date", "min": "today"},
        "recommendation": {"answer": "2000-01-01", "rationale": "long ago"},
    }
    assert _problem(question) is None


# The SDK's PauseCall takes any JSON input now that ask's are shaped, so the host's re-check is
# what refuses a wait paused on input it doesn't take (review of #740).


@pytest.mark.parametrize(
    "given",
    [["15m"], True, {"minutes": 15}, None],
    ids=["a list", "a yes or no", "an object", "null"],
)
def test_the_host_refuses_a_wait_paused_on_input_that_isnt_text_or_a_number(given: object) -> None:
    pause = p.PauseCall(call_id="w1", tool="wait", input={"for": given})
    problem = pause_problem(pause, [tools.pausing_tool("wait")], {"w1": "wait"})
    assert problem == (
        "a paused result's input for wait isn't one it takes: wait's for isn't written as a "
        "string or a number"
    )


def test_the_host_takes_a_wait_paused_on_text() -> None:
    pause = p.PauseCall(call_id="w1", tool="wait", input={"for": "15m"})
    assert pause_problem(pause, [tools.pausing_tool("wait")], {"w1": "wait"}) is None
