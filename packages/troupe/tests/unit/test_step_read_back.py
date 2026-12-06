"""Every earlier step reads back the same way, whatever its kind: ``step.json`` in its history
folder, and the performance's ``inputs.json`` (spec: step-references' flows delta, "Every earlier
step reads back the same way, whatever its kind", "The performance's inputs are readable in each
step's worktree"; step-references design D8). Each written ``step.json`` is validated against
protocol/schemas/performance/step.schema.json."""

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


def _writer(changes: str | None = "approved") -> Earlier:
    return Earlier(
        1,
        "writer",
        "succeeded",
        ("src/a.txt",),
        "done",
        b"diff --git a/x b/x\n",
        (),
        changes=changes,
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
    )


def _read(files: dict[str, bytes], path: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(files[f"{HISTORY}/{path}"])
    if path.endswith("step.json"):
        assert list(STEP.iter_errors(data)) == []
    return data


def test_an_actor_step_reads_back_its_kind_empty_values_outcome_and_changes() -> None:
    files = history_files([_writer()])
    assert _read(files, "1-writer/step.json") == {
        "step": 1,
        "kind": "actor",
        "name": "writer",
        "inputs": {},
        "outputs": {},
        "status": {"outcome": "succeeded", "changes": "approved"},
    }


def test_an_actor_step_in_the_theatre_reads_back_with_no_changes_state() -> None:
    files = history_files([_writer(changes=None)])
    assert _read(files, "1-writer/step.json")["status"] == {"outcome": "succeeded"}


def test_a_tool_step_reads_back_its_id_tool_typed_inputs_outputs_and_outcome() -> None:
    files = history_files([_writer(), _pause()])
    assert _read(files, "2-wait/step.json") == {
        "step": 2,
        "id": "pause",
        "kind": "tool",
        "name": "wait",
        "inputs": {"for": {"type": "duration", "value": 0}},
        "outputs": WAIT_OUTPUT,
        "status": {"outcome": "succeeded"},
    }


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
                "step": 2,
                "kind": "tool",
                "name": "wait",
                "inputs": {},
                "outputs": {},
                "status": {"outcome": "succeeded", "changes": "approved"},
            },
        ),
        (
            "an actor step with outputs",
            {
                "step": 1,
                "kind": "actor",
                "name": "writer",
                "inputs": {},
                "outputs": {"for": {"type": "duration", "value": 0}},
                "status": {"outcome": "succeeded"},
            },
        ),
        (
            "an untyped input",
            {
                "step": 2,
                "kind": "tool",
                "name": "wait",
                "inputs": {"for": "0s"},
                "outputs": {},
                "status": {"outcome": "succeeded"},
            },
        ),
        (
            "an unknown field",
            {
                "step": 1,
                "kind": "actor",
                "name": "writer",
                "inputs": {},
                "outputs": {},
                "status": {"outcome": "succeeded"},
                "diff": "x",
            },
        ),
    ],
)
def test_a_read_back_breaking_its_form_does_not_validate(label: str, data: dict[str, Any]) -> None:
    del label
    assert not STEP.is_valid(data)
