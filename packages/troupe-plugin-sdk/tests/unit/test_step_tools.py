"""The step tools in the SDK's ``Tools``: ``Steps``, which reads back the earlier steps, and
``Output``, which sets the actor's declared outputs (spec: step-tools; agent-step-tools design D3,
D4, D5). The ``step.json`` files here are written as troupe writes them; Steps reading the files
core's ``history_files`` writes is covered end to end in
packages/troupe/tests/integration/test_flows_actor_outputs.py."""

import json
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from sdk_tools import call, workspace
from sdk_values import RECORDING, SCHEMA_PATH, declarations, labels, value_validator
from troupe_plugin_sdk import values
from troupe_plugin_sdk.defaults import ToolLimits
from troupe_plugin_sdk.outputs import Output
from troupe_plugin_sdk.step_tools import HISTORY, Outputs, StepToolError
from troupe_plugin_sdk.tools import Tools

PR = {"pr": Output(values.Number(precision=0))}
STEP_TOOLS_SCHEMA = SCHEMA_PATH.parent / "runner" / "step-tools.schema.json"

WRITER = {
    "step": "write",
    "seq": 1,
    "kind": "actor",
    "performer": "writer",
    "inputs": {},
    "outputs": {"pr": {"type": "number", "value": 12}},
    "status": {"outcome": "succeeded", "changes": "went-on"},
}
PAUSE = {
    "step": "pause",
    "seq": 2,
    "kind": "tool",
    "tool": "wait",
    "inputs": {"for": {"type": "duration", "value": 5400}},
    "outputs": {"early": {"type": "yes-no", "value": "no"}},
    "status": {"outcome": "succeeded"},
}


def _history(
    tmp_path: Path, *records: dict[str, Any], extra: dict[str, bytes] | None = None
) -> Path:
    files = {
        f"{HISTORY}/{record['seq']}-{record['step']}/step.json": json.dumps(record).encode()
        for record in records
    }
    return workspace(tmp_path, {**files, **(extra or {})})


# Steps


def test_steps_lists_each_earlier_step_with_its_outcome_and_typed_values(tmp_path: Path) -> None:
    tools = Tools(_history(tmp_path, WRITER, PAUSE), step_tools=True)
    step = call(tools, "Steps", {})
    assert not step.is_error
    assert step.output == (
        "write (#1): performer writer, succeeded, changes went-on\n"
        "  output pr (number): 12\n"
        "pause (#2): tool wait, succeeded\n"
        "  input for (duration): 1h30m\n"
        "  output early (yes-no): no"
    )


WRITTEN = {**WRITER, "exit": "done"}


def test_steps_lists_an_earlier_steps_exit_after_its_outcome(tmp_path: Path) -> None:
    # spec: step-tools, "A writer before a tester"
    step = call(Tools(_history(tmp_path, WRITTEN), step_tools=True), "Steps", {})
    assert not step.is_error
    assert step.output == (
        "write (#1): performer writer, succeeded, exit done, changes went-on\n"
        "  output pr (number): 12"
    )


def test_steps_reads_one_step_by_id_with_its_exit(tmp_path: Path) -> None:
    # spec: step-tools, "By id"
    root = _history(tmp_path, WRITTEN)
    step = call(Tools(root, step_tools=True), "Steps", {"step": "write"})
    assert not step.is_error
    assert step.output == (
        "write (#1): performer writer, succeeded, exit done, changes went-on\n"
        "  output pr (number): 12\n"
        f"  files in {HISTORY}/1-write/: step.json"
    )


def test_steps_in_a_performances_first_step_says_there_are_none_and_isnt_an_error(
    tmp_path: Path,
) -> None:
    step = call(Tools(workspace(tmp_path), step_tools=True), "Steps", {})
    assert not step.is_error
    assert step.output == "There are no earlier steps: this is the performance's first."


def test_steps_orders_by_the_step_seq_not_the_folders_text(tmp_path: Path) -> None:
    records = [{**PAUSE, "seq": n, "step": f"wait{n}"} for n in (10, 2, 1)]
    output = call(Tools(_history(tmp_path, *records), step_tools=True), "Steps", {}).output
    headings = [line for line in output.splitlines() if not line.startswith(" ")]
    assert headings == [f"wait{n} (#{n}): tool wait, succeeded" for n in (1, 2, 10)]


@pytest.mark.parametrize("wanted", ["write", "#1"])
def test_steps_reads_one_step_in_full_by_id_or_seq(tmp_path: Path, wanted: str) -> None:
    root = _history(tmp_path, WRITER, extra={f"{HISTORY}/1-write/diff.patch": b"diff\n"})
    step = call(Tools(root, step_tools=True), "Steps", {"step": wanted})
    assert not step.is_error
    assert step.output == (
        "write (#1): performer writer, succeeded, changes went-on\n"
        "  output pr (number): 12\n"
        f"  files in {HISTORY}/1-write/: diff.patch, step.json"
    )


def test_a_step_that_isnt_earlier_is_an_error_listing_the_earlier_ones(tmp_path: Path) -> None:
    step = call(Tools(_history(tmp_path, WRITER, PAUSE), step_tools=True), "Steps", {"step": "#3"})
    assert step.is_error
    assert (
        step.output
        == "There's no earlier step '#3'. The earlier steps are: write (#1), pause (#2)."
    )


def test_a_step_asked_for_in_the_first_step_is_an_error_saying_there_are_none(
    tmp_path: Path,
) -> None:
    step = call(Tools(workspace(tmp_path), step_tools=True), "Steps", {"step": "write"})
    assert step.is_error
    assert "this is the performance's first" in step.output


def test_a_long_value_is_cut_naming_the_step_json_that_holds_it(tmp_path: Path) -> None:
    summary = "x" * 500
    record = {**WRITER, "outputs": {"summary": {"type": "text", "value": summary}}}
    tools = Tools(_history(tmp_path, record), step_tools=True)
    listed = call(tools, "Steps", {}).output
    assert (
        f"{'x' * 200} [cut at 200 bytes: the whole value is in {HISTORY}/1-write/step.json]"
        in listed
    )
    assert summary in call(tools, "Steps", {"step": "write"}).output


def test_the_value_limits_are_the_named_ones_and_a_runner_can_lower_them(tmp_path: Path) -> None:
    record = {**WRITER, "outputs": {"summary": {"type": "text", "value": "abcdefghij"}}}
    tools = Tools(
        _history(tmp_path, record), limits=ToolLimits(steps_value_max_bytes=4), step_tools=True
    )
    assert "abcd [cut at 4 bytes" in call(tools, "Steps", {"step": "#1"}).output


def test_the_whole_list_is_capped_saying_how_to_read_the_rest(tmp_path: Path) -> None:
    records = [{**PAUSE, "seq": n, "step": f"wait{n}"} for n in range(1, 6)]
    first = len(
        "wait1 (#1): tool wait, succeeded\n"
        "  input for (duration): 1h30m\n"
        "  output early (yes-no): no\n"
    )
    tools = Tools(
        _history(tmp_path, *records), limits=ToolLimits(steps_max_bytes=first * 2), step_tools=True
    )
    output = call(tools, "Steps", {}).output
    assert output.endswith('[3 more steps not shown: read one with Steps(step: "#3").]')
    assert output.count("tool wait") == 2


def test_an_unreadable_step_json_is_left_out_with_a_note(tmp_path: Path) -> None:
    root = _history(tmp_path, WRITER, extra={f"{HISTORY}/2-tester/step.json": b"{not json"})
    step = call(Tools(root, step_tools=True), "Steps", {})
    assert not step.is_error
    assert step.output.splitlines()[-1] == (
        f"[{HISTORY}/2-tester/step.json couldn't be read as a step, so it's left out.]"
    )
    assert "write (#1)" in step.output


REVIEW = {
    "step": "review",
    "seq": 2,
    "kind": "person",
    "performer": "editor",
    "person": {"by": "sam", "holder": True},
    "inputs": {},
    "outputs": {},
    "status": {"outcome": "succeeded", "changes": "went-on"},
    "exit": "amend",
}
"""A person's step as troupe reads it back (person-steps design D20)."""


@pytest.mark.parametrize(
    ("person", "exit", "said"),
    [
        ({"by": "sam", "holder": True}, "amend", "role editor, done by sam"),
        (
            {"by": "bob", "holder": False},
            "approve",
            "role editor, done by bob, who doesn't hold it",
        ),
        (None, "timeout", "role editor, nobody did it by its deadline"),
    ],
    ids=["a holder", "someone else", "nobody by its deadline"],
)
def test_steps_lists_a_persons_step_with_its_role_and_who_did_it(
    tmp_path: Path, person: dict[str, Any] | None, exit: str, said: str
) -> None:
    review = {k: v for k, v in REVIEW.items() if k != "person"} | {"exit": exit}
    if person is not None:
        review["person"] = person
    step = call(Tools(_history(tmp_path, WRITTEN, review), step_tools=True), "Steps", {})
    assert not step.is_error
    assert step.output.splitlines()[2:] == [
        f"review (#2): {said}, succeeded, exit {exit}, changes went-on",
        "  no inputs or outputs",
    ]


@pytest.mark.parametrize(
    ("label", "record"),
    [
        ("an actor's step saying who did it", {**WRITER, "person": {"by": "sam", "holder": True}}),
        ("a person's step whose person isn't one", {**REVIEW, "person": "sam"}),
        ("a person's step with no holder", {**REVIEW, "person": {"by": "sam"}}),
        ("a person's step with no role", {k: v for k, v in REVIEW.items() if k != "performer"}),
    ],
)
def test_a_step_json_whose_person_doesnt_read_is_left_out(
    tmp_path: Path, label: str, record: dict[str, Any]
) -> None:
    folder = f"{HISTORY}/{record['seq']}-{record['step']}"
    step = call(Tools(_history(tmp_path, record), step_tools=True), "Steps", {})
    note = f"[{folder}/step.json couldn't be read as a step, so it's left out.]"
    assert step.output.splitlines()[-1] == note, label


def test_steps_changes_nothing_and_needs_no_effect(tmp_path: Path) -> None:
    root = _history(tmp_path, WRITER)
    before = sorted((p.relative_to(root), p.read_bytes()) for p in root.rglob("*") if p.is_file())
    call(Tools(root, step_tools=True), "Steps", {})
    after = sorted((p.relative_to(root), p.read_bytes()) for p in root.rglob("*") if p.is_file())
    assert after == before


def test_steps_takes_only_step(tmp_path: Path) -> None:
    step = call(Tools(workspace(tmp_path), step_tools=True), "Steps", {"id": "write"})
    assert step.is_error
    assert step.output == "Steps doesn't take id. It takes step."


def test_a_runner_without_the_capability_offers_no_step_tools(tmp_path: Path) -> None:
    tools = Tools(_history(tmp_path, WRITER), outputs=PR, zone="UTC")
    assert "Steps" not in tools.names()
    assert "Output" not in tools.names()
    step = call(tools, "Steps", {})
    assert step.is_error
    assert step.output.startswith("There's no tool named 'Steps'.")


# Output


def _tools(tmp_path: Path, outputs: dict[str, Output] = PR) -> Tools:
    return Tools(workspace(tmp_path), outputs=outputs, zone="Australia/Sydney", step_tools=True)


@pytest.mark.parametrize("value", [12, "12"])
def test_output_sets_a_number_from_its_text_or_a_json_number(tmp_path: Path, value: object) -> None:
    tools = _tools(tmp_path)
    step = call(tools, "Output", {"name": "pr", "value": value})
    assert not step.is_error, step.output
    assert step.output == "Set pr to 12."
    assert tools.outputs_data() == {"pr": {"type": "number", "value": 12}}


def test_output_sets_a_choice_of_several_from_a_list(tmp_path: Path) -> None:
    labels_ = values.Choice(
        options=(values.Option("bug", None), values.Option("docs", None)), several=True
    )
    tools = _tools(tmp_path, {"labels": Output(labels_)})
    step = call(tools, "Output", {"name": "labels", "value": ["docs", "bug"]})
    assert not step.is_error, step.output
    assert tools.outputs_data() == {"labels": {"type": "choice", "value": ["bug", "docs"]}}


def test_a_datetime_without_an_offset_is_read_in_run_starts_zone(tmp_path: Path) -> None:
    tools = _tools(tmp_path, {"due": Output(values.DateTime())})
    assert not call(tools, "Output", {"name": "due", "value": "2026-12-24T09:00"}).is_error
    assert tools.outputs_data() == {
        "due": {"type": "datetime", "value": "2026-12-24T09:00:00+11:00"}
    }


def test_the_wrong_type_is_an_error_naming_the_output_and_its_form(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    step = call(tools, "Output", {"name": "pr", "value": "twelve"})
    assert step.is_error
    assert step.output.startswith(
        "pr wasn't set: it's a number, and the value isn't a bare number."
    )
    assert tools.outputs_data() is None


def test_an_output_not_declared_is_an_error_naming_it_and_the_declared_ones(
    tmp_path: Path,
) -> None:
    step = call(_tools(tmp_path), "Output", {"name": "url", "value": "https://x"})
    assert step.is_error
    assert (
        step.output == "This actor declares no output 'url', so it wasn't set. Its outputs are: pr."
    )


def test_the_last_value_accepted_wins_and_a_refused_one_changes_nothing(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    assert not call(tools, "Output", {"name": "pr", "value": 12}).is_error
    second = call(tools, "Output", {"name": "pr", "value": 13})
    assert second.output == "Set pr to 13. It replaces 12."
    assert call(tools, "Output", {"name": "pr", "value": "x"}).is_error
    assert tools.outputs_data() == {"pr": {"type": "number", "value": 13}}


@pytest.mark.parametrize("value", [True, None, {"a": 1}, [1, 2]])
def test_a_value_that_isnt_a_string_number_or_list_of_strings_is_an_input_error(
    tmp_path: Path, value: object
) -> None:
    step = call(_tools(tmp_path), "Output", {"name": "pr", "value": value})
    assert step.is_error
    assert step.output == "Output's value must be a string, a JSON number or a list of strings."


def test_an_actor_with_no_outputs_has_no_output_tool(tmp_path: Path) -> None:
    tools = Tools(workspace(tmp_path), step_tools=True)
    step = call(tools, "Output", {"name": "pr", "value": 12})
    assert step.is_error
    assert step.output == (
        "There's no tool named 'Output'. The tools are Read, Write, Edit, Glob, Grep, Delete, "
        "Move, Steps."
    )
    assert tools.outputs_data() is None


def test_outputs_keep_the_declarations_order(tmp_path: Path) -> None:
    tools = _tools(
        tmp_path, {"a": Output(values.Text()), "b": Output(values.Text(), required=False)}
    )
    call(tools, "Output", {"name": "b", "value": "two"})
    call(tools, "Output", {"name": "a", "value": "one"})
    assert list(tools.outputs_data() or {}) == ["a", "b"]


givens = st.one_of(
    st.text(max_size=30),
    labels,
    st.integers(min_value=-(10**6), max_value=10**6),
    st.floats(allow_nan=False, allow_infinity=False),
    st.lists(labels, max_size=3),
    st.sampled_from(["12", "1h30m", "2026-12-24", "12:00", "2026-12-24T09:00", "yes", "UTC"]),
)


@settings(max_examples=300)
@given(declaration=declarations, value=givens)
def test_an_accepted_value_reads_back_and_passes_its_declarations_check(
    declaration: values.Declaration, value: object
) -> None:
    outputs = Outputs({"out": Output(declaration)}, RECORDING.zone_name)
    outputs.recording = lambda: RECORDING  # type: ignore[method-assign]
    try:
        outputs.set({"name": "out", "value": value})
    except StepToolError:
        assert outputs.data() == {}
        return
    data = outputs.data()["out"]
    assert list(value_validator().iter_errors(data)) == []
    read = values.read_value(data, field="out")
    values.check(declaration, read, field="out", recording=RECORDING)


def test_the_sdks_definitions_are_the_ones_the_contract_publishes(tmp_path: Path) -> None:
    published = json.loads((STEP_TOOLS_SCHEMA).read_text(encoding="utf-8"))["$defs"]
    tools = Tools(
        workspace(tmp_path), outputs=PR, zone="Australia/Sydney", step_tools=True, exits=EXITS
    )
    offered = {d.name: d.input_schema for d in tools.offered()}
    # A run narrows Finish's exit to its step's exits (step-exits design D3).
    assert offered["Finish"]["properties"]["exit"].pop("enum") == list(EXITS)
    for name, schema in published.items():
        assert offered[name] == {key: value for key, value in schema.items() if key != "title"}, (
            name
        )


# Finish (spec: step-tools, "Finish is offered at a step of several exits", "Finish checks its
# call, and the last choice wins"; step-exits design D3)

EXITS = ("keep", "throw-away")


def _finishing(tmp_path: Path, exits: tuple[str, ...] = EXITS) -> Tools:
    return Tools(workspace(tmp_path), step_tools=True, exits=exits)


def test_finish_is_offered_after_output_naming_the_steps_exits(tmp_path: Path) -> None:
    tools = Tools(
        workspace(tmp_path), outputs=PR, zone="Australia/Sydney", step_tools=True, exits=EXITS
    )
    assert tools.names()[-3:] == ["Steps", "Output", "Finish"]
    [finish] = [d for d in tools.offered() if d.name == "Finish"]
    assert "keep or throw-away" in finish.description
    assert finish.input_schema["properties"]["exit"]["enum"] == ["keep", "throw-away"]
    assert finish.input_schema["required"] == ["exit", "reason"]


def test_finish_isnt_offered_without_exits_or_without_the_capability(tmp_path: Path) -> None:
    root = workspace(tmp_path)
    assert "Finish" not in Tools(root, step_tools=True).names()
    assert "Finish" not in Tools(root, exits=EXITS).names()
    step = call(Tools(root, step_tools=True), "Finish", {"exit": "keep"})
    assert step.is_error
    assert step.output.startswith("There's no tool named 'Finish'.")


def test_finish_chooses_an_exit_with_its_reason(tmp_path: Path) -> None:
    tools = _finishing(tmp_path)
    step = call(tools, "Finish", {"exit": "keep", "reason": "the tests pass"})
    assert not step.is_error, step.output
    assert step.output == "This step will exit keep when you finish."
    assert tools.exit_data() == {"exit": "keep", "reason": "the tests pass"}


def test_a_later_choice_replaces_an_earlier_one(tmp_path: Path) -> None:
    tools = _finishing(tmp_path)
    call(tools, "Finish", {"exit": "keep", "reason": "looks fine"})
    step = call(tools, "Finish", {"exit": "throw-away", "reason": "it breaks the build"})
    assert step.output == "This step will exit throw-away when you finish. It replaces keep."
    assert tools.exit_data() == {"exit": "throw-away", "reason": "it breaks the build"}


def test_an_exit_the_step_hasnt_is_an_error_naming_its_exits_and_changes_nothing(
    tmp_path: Path,
) -> None:
    tools = _finishing(tmp_path)
    call(tools, "Finish", {"exit": "keep", "reason": "looks fine"})
    step = call(tools, "Finish", {"exit": "land", "reason": "ship it"})
    assert step.is_error
    assert step.output == (
        "This step has no exit 'land', so none was chosen. Its exits are keep or throw-away."
    )
    assert tools.exit_data() == {"exit": "keep", "reason": "looks fine"}


@pytest.mark.parametrize("arguments", [{"exit": "keep"}, {"exit": "keep", "reason": "  "}])
def test_a_missing_or_blank_reason_is_an_error_and_chooses_nothing(
    tmp_path: Path, arguments: dict[str, Any]
) -> None:
    tools = _finishing(tmp_path)
    step = call(tools, "Finish", arguments)
    assert step.is_error
    assert tools.exit_data() is None


def test_a_run_that_never_calls_finish_chose_no_exit(tmp_path: Path) -> None:
    assert _finishing(tmp_path).exit_data() is None


@settings(max_examples=30, deadline=None)
@given(choices=st.lists(st.sampled_from([*EXITS, "land", "done"]), min_size=1, max_size=6))
def test_the_last_valid_choice_is_the_one_kept(choices: list[str]) -> None:
    from troupe_plugin_sdk.step_tools import Finish

    finish = Finish(EXITS)
    kept = None
    for choice in choices:
        try:
            finish.choose({"exit": choice, "reason": f"because {choice}"})
            kept = {"exit": choice, "reason": f"because {choice}"}
        except StepToolError:
            assert choice not in EXITS
    assert finish.data() == kept
