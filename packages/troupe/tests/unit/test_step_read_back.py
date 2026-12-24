"""Every earlier step reads back the same way, whatever its kind: ``step.json`` in its history
folder, and the performance's ``inputs.json`` (spec: step-references' flows delta, "Every earlier
step reads back the same way, whatever its kind", "The performance's inputs are readable in each
step's worktree"; step-references design D8). Each written ``step.json`` is validated against
protocol/schemas/performance/step.schema.json."""

import dataclasses
import json
from typing import Any

import pytest

from protocol_schemas import PROTOCOL_BASE, SCRIPTED, validator_for
from troupe.core.runs.briefs import Earlier, ToolBrief, history_files
from troupe.core.workspaces import HISTORY

STEP = validator_for(PROTOCOL_BASE + "performance/step.schema.json", SCRIPTED)
WAIT_OUTPUT = {
    "for": {"type": "duration", "value": 0},
    "due": {"type": "datetime", "value": "2026-12-05T14:32:00+11:00"},
    "resumed": {"type": "datetime", "value": "2026-12-05T14:32:00+11:00"},
    "early": {"type": "yes-no", "value": "no"},
}
PR = {"pr": {"type": "number", "value": 12}}


def _writer(changes: str | None = "went-on", outputs: dict[str, Any] | None = None) -> Earlier:
    return Earlier(
        1,
        "writer",
        "succeeded",
        ("src/a.txt",),
        "done",
        b"diff --git a/x b/x\n",
        (),
        step_id="writer",
        exit="done",
        changes=changes,
        outputs=outputs,
    )


def _pause() -> Earlier:
    return Earlier(
        2,
        "wait",
        "succeeded",
        (),
        None,
        None,
        (),
        tool=ToolBrief(inputs={"for": {"type": "duration", "value": 0}}, output=WAIT_OUTPUT),
        step_id="pause",
        exit="done",
    )


def _read(files: dict[str, bytes], path: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(files[f"{HISTORY}/{path}"])
    if path.endswith("step.json"):
        assert list(STEP.iter_errors(data)) == []
    return data


def test_an_actor_step_reads_back_its_kind_empty_values_outcome_and_changes() -> None:
    files = history_files([_writer()])
    assert _read(files, "1-writer/step.json") == {
        "step": "writer",
        "seq": 1,
        "visit": 1,
        "kind": "actor",
        "performer": "writer",
        "inputs": {},
        "outputs": {},
        "status": {"outcome": "succeeded", "changes": "went-on"},
        "exit": "done",
    }


def test_an_actor_step_in_the_theatre_reads_back_with_no_changes_state() -> None:
    files = history_files([_writer(changes=None)])
    assert _read(files, "1-writer/step.json")["status"] == {"outcome": "succeeded"}


def test_a_tool_step_reads_back_its_id_tool_typed_inputs_outputs_and_outcome() -> None:
    files = history_files([_writer(), _pause()])
    assert _read(files, "2-pause/step.json") == {
        "step": "pause",
        "seq": 2,
        "visit": 1,
        "kind": "tool",
        "tool": "wait",
        "inputs": {"for": {"type": "duration", "value": 0}},
        "outputs": WAIT_OUTPUT,
        "status": {"outcome": "succeeded"},
        "exit": "done",
    }


def test_an_actor_steps_outputs_read_back_in_step_json_and_output_json() -> None:
    files = history_files([_writer(outputs=PR)])
    assert _read(files, "1-writer/step.json")["outputs"] == PR
    assert _read(files, "1-writer/output.json") == PR


def test_an_actor_that_declares_outputs_but_set_none_has_an_empty_output_json() -> None:
    files = history_files([_writer(outputs={})])
    assert _read(files, "1-writer/step.json")["outputs"] == {}
    assert _read(files, "1-writer/output.json") == {}


def test_an_actor_that_declares_no_outputs_has_no_output_json() -> None:
    assert f"{HISTORY}/1-writer/output.json" not in history_files([_writer()])


def test_an_actor_steps_brief_lists_its_outputs_after_what_it_said_last() -> None:
    summary = {"type": "text", "value": "Adds the parser."}
    brief = _writer(outputs={**PR, "summary": summary}).brief()
    assert brief.splitlines()[-2:] == [
        "What it said last: done",
        "Outputs: pr: 12, summary: Adds the parser.",
    ]


@pytest.mark.parametrize("outputs", [None, {}])
def test_an_actor_step_with_no_outputs_has_no_outputs_line(outputs: dict[str, Any] | None) -> None:
    assert "Outputs:" not in _writer(outputs=outputs).brief()


def test_the_performances_inputs_are_written_as_recorded() -> None:
    files = history_files([], PR)
    assert sorted(files) == [f"{HISTORY}/inputs.json"]
    assert _read(files, "inputs.json") == PR


@pytest.mark.parametrize("inputs", [None, {}])
def test_no_inputs_no_file(inputs: dict[str, Any] | None) -> None:
    assert f"{HISTORY}/inputs.json" not in history_files([_writer()], inputs)


@pytest.mark.parametrize(
    ("label", "data"),
    [
        (
            "a tool step with a changes state",
            {
                "step": "pause",
                "seq": 2,
                "visit": 1,
                "kind": "tool",
                "tool": "wait",
                "inputs": {},
                "outputs": {},
                "status": {"outcome": "succeeded", "changes": "went-on"},
            },
        ),
        (
            "an actor step with inputs",
            {
                "step": "writer",
                "seq": 1,
                "visit": 1,
                "kind": "actor",
                "performer": "writer",
                "inputs": {"for": {"type": "duration", "value": 0}},
                "outputs": {},
                "status": {"outcome": "succeeded"},
            },
        ),
        (
            "an untyped input",
            {
                "step": "pause",
                "seq": 2,
                "visit": 1,
                "kind": "tool",
                "tool": "wait",
                "inputs": {"for": "0s"},
                "outputs": {},
                "status": {"outcome": "succeeded"},
            },
        ),
        (
            "a step named by its number",
            {
                "step": 1,
                "seq": 1,
                "visit": 1,
                "kind": "actor",
                "performer": "writer",
                "inputs": {},
                "outputs": {},
                "status": {"outcome": "succeeded"},
            },
        ),
        (
            "a tool step naming a performer",
            {
                "step": "pause",
                "seq": 2,
                "visit": 1,
                "kind": "tool",
                "tool": "wait",
                "performer": "writer",
                "inputs": {},
                "outputs": {},
                "status": {"outcome": "succeeded"},
            },
        ),
        (
            "an unknown field",
            {
                "step": "writer",
                "seq": 1,
                "visit": 1,
                "kind": "actor",
                "performer": "writer",
                "inputs": {},
                "outputs": {},
                "status": {"outcome": "succeeded"},
                "diff": "x",
            },
        ),
        (
            "no visit",
            {
                "step": "writer",
                "seq": 1,
                "kind": "actor",
                "performer": "writer",
                "inputs": {},
                "outputs": {},
                "status": {"outcome": "succeeded"},
            },
        ),
        (
            "a visit 0",
            {
                "step": "writer",
                "seq": 1,
                "visit": 0,
                "kind": "actor",
                "performer": "writer",
                "inputs": {},
                "outputs": {},
                "status": {"outcome": "succeeded"},
            },
        ),
    ],
)
def test_a_read_back_breaking_its_form_does_not_validate(label: str, data: dict[str, Any]) -> None:
    del label
    assert not STEP.is_valid(data)


def test_a_step_run_again_reads_back_its_second_visit() -> None:
    """spec: step-visits, "A second visit read back", "A first visit read back"."""
    again = dataclasses.replace(_writer(), index=3)
    files = history_files([_writer(), _pause(), again])
    assert _read(files, "1-writer/step.json")["visit"] == 1
    assert (
        _read(files, "3-writer/step.json")["seq"],
        _read(files, "3-writer/step.json")["visit"],
    ) == (3, 2)


def _reviewer(person: dict[str, Any], exit: str = "amend") -> Earlier:
    return Earlier(
        2,
        "editor",
        "succeeded",
        ("post.md",),
        "Too long",
        b"diff --git a/post.md b/post.md\n",
        (),
        step_id="review",
        exit=exit,
        changes="went-on",
        person=person,
    )


@pytest.mark.parametrize(
    ("person", "exit"),
    [
        ({"by": "sam", "holder": True}, "amend"),
        ({"by": "bob", "holder": False}, "approve"),
        ({"by": None, "holder": True}, "timeout"),
    ],
    ids=["a holder", "someone else", "nobody by its deadline"],
)
def test_a_persons_step_reads_back_as_a_person_for_its_role(
    person: dict[str, Any], exit: str
) -> None:
    """spec: person-steps, a person's step reads back with who did it."""
    files = history_files([_writer(), _reviewer(person, exit)])
    assert _read(files, "2-review/step.json") == {
        "step": "review",
        "seq": 2,
        "visit": 1,
        "kind": "person",
        "performer": "editor",
        **({"person": person} if person["by"] is not None else {}),
        "inputs": {},
        "outputs": {},
        "status": {"outcome": "succeeded", "changes": "went-on"},
        "exit": exit,
    }
    assert "person" not in _read(files, "1-writer/step.json")


PERSON_STEP: dict[str, Any] = {
    "step": "review",
    "seq": 2,
    "visit": 1,
    "kind": "person",
    "performer": "editor",
    "person": {"by": "sam", "holder": True},
    "inputs": {},
    "outputs": {},
    "status": {"outcome": "succeeded"},
}


@pytest.mark.parametrize(
    ("label", "data"),
    [
        ("a person's step saying nobody did it", {**PERSON_STEP, "person": None}),
        (
            "a person's step saying who did it as nobody",
            {**PERSON_STEP, "person": {"holder": True}},
        ),
        (
            "a person's step without its role",
            {k: v for k, v in PERSON_STEP.items() if k != "performer"},
        ),
        ("a person's step naming a tool", {**PERSON_STEP, "tool": "wait"}),
        ("a person's step with inputs", {**PERSON_STEP, "inputs": PR}),
        ("an actor's step saying who did it", {**PERSON_STEP, "kind": "actor"}),
        (
            "a tool's step saying who did it",
            {
                **{k: v for k, v in PERSON_STEP.items() if k != "performer"},
                "kind": "tool",
                "tool": "wait",
            },
        ),
        ("a person with no holder", {**PERSON_STEP, "person": {"by": "sam"}}),
        ("a person who is empty", {**PERSON_STEP, "person": {"by": "", "holder": True}}),
        (
            "a person with more",
            {**PERSON_STEP, "person": {"by": "sam", "holder": True, "role": "x"}},
        ),
    ],
)
def test_a_persons_read_back_breaking_its_form_does_not_validate(
    label: str, data: dict[str, Any]
) -> None:
    assert STEP.is_valid(PERSON_STEP)
    assert STEP.is_valid({k: v for k, v in PERSON_STEP.items() if k != "person"})
    assert not STEP.is_valid(data), label
