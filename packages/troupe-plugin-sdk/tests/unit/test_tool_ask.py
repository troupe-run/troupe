"""An agent's ask call, checked whole by the SDK before it pauses: a malformed question is an error
result naming every problem, which the agent can fix and call again; a valid one pauses with its
input as given (spec: runner-tools, "An ask call is checked whole before it pauses", "A model is
told an ask's inputs in full"; agent-questions, "An agent's question brings a recommendation",
"A malformed question from an agent is an error result", "An agent's question can be for any
declared role", "An agent's call can't set a question's time limit"; plugin-sdk, "The SDK checks a
question as troupe does"; mid-step-ask design D2, D3; questions-to-roles design D4).

``ask_pausing.json`` is ask as troupe's run start offers it for a theatre declaring qa beside
director; troupe's own tests check it's still what ``tools.pausing_tool("ask", roles)`` gives."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from runner_schemas import validate
from sdk_tools import RUN, no_context, workspace
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk.events import EventNumbering
from troupe_plugin_sdk.messages import ProtocolError
from troupe_plugin_sdk.tools import PauseStep, PendingPause, Tools, ToolStep

ASK: dict[str, Any] = json.loads(
    (Path(__file__).parent.parent / "ask_pausing.json").read_text(encoding="utf-8")
)
WAIT: dict[str, Any] = {
    "name": "wait",
    "description": "Wait for a length of time, then carry on.",
    "inputs": {
        "for": {"description": "How long to wait.", "required": True, "value": {"type": "duration"}}
    },
}
NOW = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
QUESTION: dict[str, Any] = {
    "headline": "Keep the v1 flag or drop it?",
    "synopsis": "Nothing in the theatre reads --v1 any more.",
    "answer": {"type": "choice", "options": [{"label": "keep"}, {"label": "drop"}]},
    "recommendation": {"answer": "drop", "rationale": "nobody passes it"},
}


def _tools(tmp_path: Path, zone: str = "Australia/Sydney", now: datetime = NOW) -> Tools:
    """The SDK's tools for a run start offering wait and ask, with ``zone``, the machine's, at
    ``now``."""
    pausing = p.Pausing.from_data({"tools": [WAIT, ASK], "conversation": "/state/c.json"})
    root = tmp_path / "workspace"
    if not root.exists():
        workspace(tmp_path, {"README.md": b"hello\n"})
    return Tools(root, pausing=pausing, clock=lambda: now, zone=zone)


def _numbering() -> EventNumbering:
    return EventNumbering(RUN, 65536, next_seq=1, send_context=no_context)


def _refused(tmp_path: Path, given: object) -> str:
    step = _tools(tmp_path).call("q1", "ask", given, _numbering())  # type: ignore[arg-type]
    assert isinstance(step, ToolStep)
    assert step.is_error
    assert step.output.startswith(
        "ask's call isn't valid, so nothing was asked. Fix it and call ask again:\n- "
    )
    for event in step.events:
        validate(event.to_data(), "run-event.schema.json#/$defs/event", runner=None)
    return step.output


# Requirement: An ask call is checked whole before it pauses (runner-tools)


def test_a_valid_question_pauses_with_its_input_as_given(tmp_path: Path) -> None:
    step = _tools(tmp_path).call("q1", "ask", QUESTION, _numbering())
    assert isinstance(step, PauseStep)
    assert step.pause == p.PauseCall(call_id="q1", tool="ask", input=QUESTION)
    result = p.ResultEvent(
        run_id=RUN, seq=2, status="paused", message="paused on ask", pause=step.pause
    )
    validate(result.to_data(), "run-event.schema.json#/$defs/result")


def test_a_question_given_as_json_text_pauses_too(tmp_path: Path) -> None:
    step = _tools(tmp_path).call("q1", "ask", json.dumps(QUESTION), _numbering())
    assert isinstance(step, PauseStep)
    assert step.pause.input == QUESTION


def test_a_question_with_detail_and_to_director_pauses(tmp_path: Path) -> None:
    question = {
        **QUESTION,
        "detail": [{"text": "grep finds no --v1"}],
        "to": "director",
    }
    assert isinstance(_tools(tmp_path).call("q1", "ask", question, _numbering()), PauseStep)


# Requirement: An agent's question brings a recommendation (agent-questions)


def test_a_question_without_a_recommendation_is_refused_saying_why_one_is_required(
    tmp_path: Path,
) -> None:
    question = {key: value for key, value in QUESTION.items() if key != "recommendation"}
    said = _refused(tmp_path, question)
    assert "recommendation is required: an agent's question brings the answer it recommends" in said


def test_a_recommendation_that_isnt_an_answer_the_type_takes_is_refused(tmp_path: Path) -> None:
    question = {**QUESTION, "recommendation": {"answer": "remove", "rationale": "unused"}}
    said = _refused(tmp_path, question)
    assert "recommendation.answer" in said
    assert "keep" in said  # what it takes
    assert "drop" in said


@pytest.mark.parametrize(("zone", "pauses"), [("Australia/Sydney", False), ("UTC", True)])
def test_a_today_bound_is_read_in_the_run_starts_zone(
    tmp_path: Path, zone: str, pauses: bool
) -> None:
    # 20:00 UTC on the 10th is 07:00 on the 11th in Sydney: from today on takes the 10th only in
    # UTC.
    question = {
        **QUESTION,
        "answer": {"type": "date", "min": "today"},
        "recommendation": {"answer": "2026-12-10", "rationale": "tonight"},
    }
    tools = _tools(tmp_path, zone, datetime(2026, 12, 10, 20, 0, tzinfo=UTC))
    step = tools.call("q1", "ask", question, _numbering())
    assert isinstance(step, PauseStep) is pauses
    if not pauses:
        assert isinstance(step, ToolStep)
        assert "- recommendation.answer" in step.output


# Requirement: A malformed question from an agent is an error result (agent-questions)


def test_a_headline_alone_is_refused_naming_every_problem_at_once(tmp_path: Path) -> None:
    said = _refused(tmp_path, {"headline": QUESTION["headline"]})
    lines = said.splitlines()[1:]
    assert len(lines) >= 3  # synopsis or detail, answer, recommendation
    assert any(line.startswith("- answer") for line in lines)
    assert any("recommendation is required" in line for line in lines)


@pytest.mark.parametrize(
    ("changes", "names"),
    [
        ({"headline": "x" * 121}, "headline"),
        ({"headline": "two\nlines"}, "headline"),
        ({"synopsis": "   "}, "synopsis"),
        ({"answer": {"type": "colour"}}, "answer"),
        ({"answer": {"type": "number", "min": 10, "max": 1}}, "answer"),
        ({"detail": [{"url": "not a url"}]}, "detail"),
        ({"surprise": True}, "surprise"),
    ],
    ids=[
        "a headline too long",
        "a headline of two lines",
        "a blank synopsis",
        "an answer type troupe hasn't",
        "bounds the wrong way round",
        "a link that isn't one",
        "a field a question hasn't",
    ],
)
def test_a_malformed_question_is_an_error_result_naming_the_field(
    tmp_path: Path, changes: dict[str, Any], names: str
) -> None:
    assert f"- {names}" in _refused(tmp_path, {**QUESTION, **changes})


def test_a_malformed_call_leaves_no_pause_held_and_the_fixed_one_pauses(tmp_path: Path) -> None:
    pending = PendingPause(_tools(tmp_path))
    numbering = _numbering()
    first = pending.call("q1", "ask", {"headline": "Keep it?"}, numbering)
    assert isinstance(first, ToolStep)
    assert pending.pause is None
    assert isinstance(pending.call("q2", "ask", QUESTION, numbering), PauseStep)


def test_input_that_isnt_json_is_refused_as_any_tools_is(tmp_path: Path) -> None:
    step = _tools(tmp_path).call("q1", "ask", "{not json", _numbering())
    assert isinstance(step, ToolStep)
    assert step.is_error


# Requirement: An agent's question can be for any declared role (agent-questions)


def test_a_question_to_a_role_run_start_offers_pauses(tmp_path: Path) -> None:
    step = _tools(tmp_path).call("q1", "ask", {**QUESTION, "to": "qa"}, _numbering())
    assert isinstance(step, PauseStep)
    assert step.pause.input["to"] == "qa"


def test_a_question_to_a_role_that_isnt_declared_is_refused_naming_every_role(
    tmp_path: Path,
) -> None:
    said = _refused(tmp_path, {**QUESTION, "to": "reviewer"})
    assert "- to isn't a declared role; valid: one of the declared roles: director, qa" in said
    assert "reviewer" not in said


@pytest.mark.parametrize("role", ["troupe", "Reviewer", 3])
def test_a_role_that_cant_be_declared_is_refused_as_one_that_isnt(
    tmp_path: Path, role: object
) -> None:
    assert "- to isn't a declared role" in _refused(tmp_path, {**QUESTION, "to": role})


def test_after_a_role_that_isnt_declared_the_agent_asks_again_and_pauses(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    first = tools.call("q1", "ask", {**QUESTION, "to": "reviewer"}, _numbering())
    assert isinstance(first, ToolStep)
    assert first.is_error
    second = tools.call("q2", "ask", {**QUESTION, "to": "qa"}, _numbering())
    assert isinstance(second, PauseStep)


def test_asks_to_is_offered_to_the_model_as_the_declared_roles(tmp_path: Path) -> None:
    [ask] = [tool for tool in _tools(tmp_path).offered() if tool.name == "ask"]
    assert ask.input_schema["properties"]["to"]["enum"] == ["director", "qa"]
    assert "- qa: Checks behaviour before release" in ask.description


@pytest.mark.parametrize(
    "schema",
    [
        None,
        {"title": "Role", "type": "string"},
        {"title": "Role", "enum": []},
        {"title": "Role", "enum": ["director", "Not A Name"]},
        {"title": "Role", "enum": ["director", 3]},
    ],
    ids=["no to", "no enum", "an empty enum", "a name that isn't one", "a name that isn't text"],
)
def test_a_run_start_whose_ask_doesnt_list_its_roles_is_a_protocol_error(
    schema: dict[str, Any] | None,
) -> None:
    inputs = {key: value for key, value in ASK["inputs"].items() if key != "to"}
    if schema is not None:
        inputs["to"] = {**ASK["inputs"]["to"], "schema": schema}
    data = {"tools": [{**ASK, "inputs": inputs}], "conversation": "/state/c.json"}
    with pytest.raises(
        ProtocolError, match=r"^Pausing\.tools\[0\]\.inputs\.to: ask's to is shaped"
    ):
        p.Pausing.from_data(data)


# Requirement: An agent's call can't set a question's time limit (agent-questions)


@pytest.mark.parametrize("limit", ["timeout", "onTimeout"])
def test_a_limit_in_the_call_is_refused_naming_config(tmp_path: Path, limit: str) -> None:
    said = _refused(tmp_path, {**QUESTION, limit: "1h" if limit == "timeout" else "fail"})
    assert f"ask doesn't take {limit}: a question's time limit comes from config" in said
    assert "questions.timeout and questions.onTimeout" in said


# Requirement: A pausing call pauses after the rest of its turn (runner-tools)


def test_a_read_beside_an_ask_is_carried_out_and_the_ask_is_held(tmp_path: Path) -> None:
    pending = PendingPause(_tools(tmp_path))
    numbering = _numbering()
    asked = pending.call("q1", "ask", QUESTION, numbering)
    read = pending.call("c2", "Read", {"file_path": "README.md"}, numbering)
    assert isinstance(asked, PauseStep)
    assert isinstance(read, ToolStep)
    assert "hello" in read.output
    assert pending.pause is asked


def test_an_ask_beside_a_wait_in_one_turn_is_an_error_and_the_first_is_kept(
    tmp_path: Path,
) -> None:
    pending = PendingPause(_tools(tmp_path))
    numbering = _numbering()
    first = pending.call("c1", "wait", {"for": "15m"}, numbering)
    second = pending.call("q1", "ask", QUESTION, numbering)
    assert isinstance(second, ToolStep)
    assert second.is_error
    assert pending.pause is first


# Requirement: A model is told an ask's inputs in full (runner-tools)


def test_asks_definition_carries_each_inputs_schema_with_its_description(tmp_path: Path) -> None:
    [ask] = [tool for tool in _tools(tmp_path).offered() if tool.name == "ask"]
    schema = ask.input_schema
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {"headline", "answer", "recommendation"}
    for name, field in ASK["inputs"].items():
        offered = schema["properties"][name]
        assert offered["description"] == field["description"]
        assert "$ref" not in json.dumps(offered)


# Requirement: The SDK's tools take the pausing tools from run start (plugin-sdk)


def test_a_shaped_input_on_a_tool_the_sdk_cant_check_is_a_protocol_error(tmp_path: Path) -> None:
    other = {**ASK, "name": "ask-twice"}
    pausing = p.Pausing.from_data({"tools": [other], "conversation": "/state/c.json"})
    with pytest.raises(ProtocolError, match="ask-twice"):
        Tools(workspace(tmp_path), pausing=pausing, clock=lambda: NOW)


def test_asking_an_ask_built_without_its_roles_for_them_names_the_tool_and_the_form() -> None:
    # Built in code rather than read, so only roles() can say what's missing.
    tool = p.PausingTool(name="ask", description="Ask a role.", inputs={})
    with pytest.raises(
        ProtocolError,
        match=r"^PausingTool\.inputs\.to: ask's to is shaped, with the roles it may name as its "
        r"schema's enum: a list of one or more role names$",
    ):
        tool.roles()
