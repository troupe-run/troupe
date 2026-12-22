"""A flow's step ids, typed inputs and references, as config checks them when a flow is set or swept
(spec: step-references, tools; step-references design D1-D3; flow-steps-map design D10, D11). Each
flow is written as its steps in the order they run (``flowmaps.as_map``)."""

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from flowmaps import as_map
from troupe.core import schemas
from troupe.core.config.kinds import FLOW_SCHEMA, Problem, check, problems
from troupe.core.config.references import InputRef, StepRef, fit_problem, reference
from troupe.core.errors import TroupeError
from troupe_plugin_sdk import values

WRITER: dict[str, Any] = {
    "runner": "scripted",
    "options": {"script": {"steps": [{"exit": 0}]}},
    "expect": [],
    "workspace": "worktree",
}


def config(*steps: dict[str, Any], inputs: dict[str, Any] | None = None) -> dict[str, Any]:
    flow = as_map(steps) if inputs is None else as_map(steps, inputs=inputs)
    return {"actors": {"writer": WRITER}, "flows": {"release": flow}}


def rules(*steps: dict[str, Any], inputs: dict[str, Any] | None = None) -> list[str]:
    return [p.rule for p in problems(config(*steps, inputs=inputs))]


def wait(for_: object, **extra: Any) -> dict[str, Any]:  # noqa: ANN401 - a step as written
    return {"tool": "wait", "with": {"for": for_}, **extra}


DELAY = {"delay": {"type": "duration"}}


def _schema_errors(flow: dict[str, Any]) -> list[str]:
    return [str(e.message) for e in schemas.validator(FLOW_SCHEMA).iter_errors(flow)]


# Requirement: A flow is a config kind of its own (the schema's forms)


def test_the_flow_schema_takes_inputs_ids_and_both_reference_forms() -> None:
    flow = {
        "inputs": {"delay": {"type": "duration", "max": "1h"}},
        **as_map(
            [
                {"id": "first", "tool": "wait", "with": {"for": {"input": "delay"}}},
                {
                    "id": "second",
                    "tool": "wait",
                    "with": {"for": {"step": "first", "output": "for"}},
                },
                {"id": "write", "actor": "writer"},
            ]
        ),
    }
    assert _schema_errors(flow) == []


@pytest.mark.parametrize(
    "value",
    [{"input": "delay", "step": "first"}, {"step": "first"}, {"input": "delay", "x": "y"}, {}],
)
def test_the_flow_schema_refuses_an_object_that_is_neither_reference_form(value: object) -> None:
    assert _schema_errors({"steps": {"wait": {"tool": "wait", "with": {"for": value}}}})


def test_the_flow_schema_refuses_an_input_whose_declaration_is_malformed() -> None:
    assert _schema_errors(
        {"inputs": {"pr": {"type": "boolean"}}, "steps": {"writer": {"performer": "writer"}}}
    )


# Requirement: A step's id is its key in the flow's steps


def test_a_step_with_an_id_is_valid() -> None:
    check(config({"actor": "writer"}, wait("10m", id="merged")))


def test_a_step_with_an_id_field_is_refused_naming_its_key() -> None:
    whole = {
        "actors": {"writer": WRITER},
        "flows": {"release": {"steps": {"check": wait("1m", id="check")}}},
    }
    with pytest.raises(TroupeError) as caught:
        check(whole)
    assert caught.value.code == "config.invalid"
    assert [p.path for p in problems(whole)] == [("flows", "release", "steps", "check", "id")]


@pytest.mark.parametrize("bad", ["Open PR", "sk-ant-SECRET value"])
def test_an_id_that_isnt_a_name_is_refused_naming_the_rule_without_repeating_it(
    bad: str,
) -> None:
    whole = {
        "actors": {"writer": WRITER},
        "flows": {"release": {"steps": {bad: {"performer": "writer"}}}},
    }
    [found] = problems(whole)
    assert found.path == ("flows", "release", "steps")
    assert found.rule.startswith("a step's id isn't a name: lowercase letters")
    assert bad not in found.rule
    assert bad not in found.fix


# Requirement: A flow may declare typed inputs


def test_a_flow_with_an_input_is_valid() -> None:
    check(config({"actor": "writer"}, inputs={"pr": {"type": "number"}}))


def test_an_input_of_a_type_that_doesnt_exist_is_refused_naming_the_eight() -> None:
    found = problems(config({"actor": "writer"}, inputs={"pr": {"type": "boolean"}}))
    assert [p.path for p in found] == [("flows", "release", "inputs", "pr")]
    assert found[0].rule.startswith("the input pr's inputs.pr.type isn't a type: it takes ")
    assert "yes-no" in found[0].rule
    assert "boolean" not in found[0].rule


def test_an_input_whose_min_is_above_its_max_is_refused_naming_the_input() -> None:
    [found] = problems(
        config({"actor": "writer"}, inputs={"wait": {"type": "duration", "min": "2h", "max": "1h"}})
    )
    assert found.path == ("flows", "release", "inputs", "wait")
    assert "the input wait's" in found.rule


def test_an_input_name_that_isnt_a_name_is_refused_without_repeating_it() -> None:
    [rule] = rules({"actor": "writer"}, inputs={"API KEY": {"type": "text"}})
    assert rule.startswith("an input's name isn't a name")
    assert "API KEY" not in rule


# Requirement: A tool step's input can be a reference


def test_a_reference_to_a_declared_input_of_the_same_type_is_valid() -> None:
    check(config(wait({"input": "delay"}), inputs=DELAY))


def test_a_template_string_is_refused_as_a_duration_in_the_wrong_form() -> None:
    [rule] = rules(wait("${delay}"), inputs=DELAY)
    assert rule.startswith("step wait's with.for isn't a duration")


@pytest.mark.parametrize(
    "value", [{"input": "delay", "step": "check"}, {"step": "check"}, {"input": "Not A Name"}]
)
def test_an_object_that_isnt_a_reference_is_refused_naming_the_two_forms(value: object) -> None:
    [rule] = rules(wait(value), inputs=DELAY)
    assert rule == (
        "step wait's with.for is an object that isn't a reference: a reference is "
        "{input: <name>} or {step: <id>, output: <name>}"
    )


def test_reference_reads_only_the_two_exact_forms() -> None:
    assert reference({"input": "pr"}) == InputRef("pr")
    assert reference({"step": "open-pr", "output": "pr"}) == StepRef("open-pr", "pr")
    assert reference({"input": "pr", "extra": "x"}) is None
    assert reference("pr") is None


# Requirement: A reference counts as a given input; spec: tools, A tool step whose input is a
# reference


def test_a_required_input_filled_by_a_reference_isnt_missing() -> None:
    assert rules(wait({"input": "delay"}), inputs=DELAY) == []


# Requirement: A reference must name something that will be there


def test_an_input_the_flow_doesnt_declare_is_refused_naming_it() -> None:
    [rule] = rules(wait({"input": "delay"}))
    assert rule == "step wait's with.for: the flow has no input delay (its inputs: none)"


def test_a_step_id_no_step_has_is_refused() -> None:
    [rule] = rules(wait({"step": "nowhere", "output": "for"}))
    assert rule == "step wait's with.for: the flow has no step nowhere (its steps: wait)"


def test_a_reference_to_a_later_step_is_refused_naming_the_rule() -> None:
    [rule] = rules(
        {"actor": "writer"},
        wait({"step": "later", "output": "due"}, id="pause"),
        wait("1m", id="later"),
    )
    assert rule == (
        "step pause (wait)'s with.for: later isn't before pause on the path from start, and a "
        "reference names a step before it"
    )


def test_a_reference_to_its_own_step_is_refused() -> None:
    [rule] = rules(wait({"step": "self", "output": "for"}, id="self"))
    assert "self isn't before self on the path from start, and a reference names a step" in rule


def _declaring(outputs: dict[str, Any]) -> dict[str, Any]:
    """Config whose writer declares ``outputs``, with no flow yet."""
    return {"actors": {"writer": {**WRITER, "outputs": outputs}}}


def actor_rules(outputs: dict[str, Any], *steps: dict[str, Any]) -> list[Problem]:
    return problems({**_declaring(outputs), "flows": {"release": as_map(steps)}})


PR_OUTPUT = {"pr": {"type": "number"}}
WRITE = {"actor": "writer", "id": "write"}


def test_a_reference_to_an_actor_steps_declared_output_of_the_right_type_is_valid() -> None:
    delay = {"delay": {"type": "duration", "required": False}}
    assert actor_rules(delay, WRITE, wait({"step": "write", "output": "delay"})) == []


def test_an_output_the_actor_doesnt_declare_is_refused_naming_its_outputs() -> None:
    [problem] = actor_rules(PR_OUTPUT, WRITE, wait({"step": "write", "output": "url"}))
    assert problem.rule == "step wait's with.for: writer has no output url (its outputs: pr)"
    assert "troupe config set actors.writer.outputs.url.type=<type>" in problem.fix
    assert problem.related == (("actors", "writer", "outputs"),)


def test_a_reference_to_an_actor_that_declares_no_outputs_is_refused_naming_none() -> None:
    [rule] = rules(WRITE, wait({"step": "write", "output": "pr"}))
    assert rule == "step wait's with.for: writer has no output pr (its outputs: none)"


def test_an_actor_steps_output_of_the_wrong_type_is_refused_naming_both_types() -> None:
    [problem] = actor_rules(PR_OUTPUT, WRITE, wait({"step": "write", "output": "pr"}))
    assert problem.rule == (
        "step wait's with.for: {step: write, output: pr} gives a number, and it takes a duration"
    )
    assert problem.related == (("actors", "writer", "outputs", "pr"),)


def test_a_reference_to_an_actor_config_doesnt_have_is_refused_once_as_a_missing_actor() -> None:
    steps = [{"actor": "ghost", "id": "write"}, wait({"step": "write", "output": "pr"})]
    found = problems({"actors": {"writer": WRITER}, "flows": {"release": as_map(steps)}})
    assert [p.rule for p in found] == ["step write's performer ghost isn't an actor config has"]


def test_changing_the_actors_output_type_leaves_the_flow_invalid() -> None:
    flow = as_map([WRITE, wait({"step": "write", "output": "pr"})])
    duration = {"pr": {"type": "duration"}}
    check({**_declaring(duration), "flows": {"release": flow}})
    with pytest.raises(TroupeError) as caught:
        check({**_declaring(PR_OUTPUT), "flows": {"release": flow}})
    assert "gives a number, and it takes a duration" in caught.value.problem


def test_an_output_the_tool_doesnt_declare_is_refused_naming_its_outputs() -> None:
    [rule] = rules(wait("1m", id="pause"), wait({"step": "pause", "output": "when"}))
    assert rule == (
        "step wait's with.for: wait has no output when (its outputs: for, due, resumed, early)"
    )


def test_a_reference_refusal_is_on_the_field_it_fills_and_names_the_flow() -> None:
    with pytest.raises(TroupeError) as caught:
        check(config(wait({"input": "delay"})))
    assert caught.value.details["path"] == ["flows", "release", "steps", "wait", "with", "for"]


# Requirement: A reference's type must fit the input it fills


def test_an_input_of_the_wrong_type_is_refused_naming_both_types() -> None:
    [rule] = rules(wait({"input": "delay"}), inputs={"delay": {"type": "number"}})
    assert rule == "step wait's with.for: {input: delay} gives a number, and it takes a duration"


def test_an_earlier_output_of_the_wrong_type_is_refused() -> None:
    [rule] = rules(wait("1m", id="first"), wait({"step": "first", "output": "due"}))
    assert rule == (
        "step wait's with.for: {step: first, output: due} gives a datetime, and it takes a duration"
    )


def test_an_earlier_output_that_fits_is_valid() -> None:
    check(config(wait("0s", id="first"), wait({"step": "first", "output": "for"})))


def test_bounds_dont_have_to_match_for_a_reference_to_fit() -> None:
    check(config(wait({"input": "delay"}), inputs={"delay": {"type": "duration", "max": "3d"}}))


def _choice(labels: list[str], *, several: bool = False, other: bool = False) -> values.Choice:
    data: dict[str, Any] = {"type": "choice", "options": [{"label": x} for x in labels]}
    if several:
        data["several"] = True
    if other:
        data["other"] = "allowed"
    declaration = values.read_declaration(data, field="test")
    assert isinstance(declaration, values.Choice)
    return declaration


LABELS = ["cli", "docs", "core", "site"]


@given(
    source=st.lists(st.sampled_from(LABELS), min_size=2, max_size=4, unique=True),
    target=st.lists(st.sampled_from(LABELS), min_size=2, max_size=4, unique=True),
    source_several=st.booleans(),
    target_several=st.booleans(),
)
def test_a_choice_fits_when_its_labels_are_the_targets_and_several_goes_only_to_several(
    source: list[str], target: list[str], source_several: bool, target_several: bool
) -> None:
    unfit = fit_problem(
        _choice(source, several=source_several), _choice(target, several=target_several)
    )
    fits = set(source) <= set(target) and (target_several or not source_several)
    assert (unfit is None) == fits


def test_a_choice_with_other_text_fits_only_one_that_allows_it() -> None:
    assert fit_problem(_choice(LABELS, other=True), _choice(LABELS)) == (
        "can give other text, and it takes only its labels"
    )
    assert fit_problem(_choice(LABELS, other=True), _choice(LABELS, other=True)) is None


def test_every_type_fits_itself_and_no_other() -> None:
    declarations = [
        values.read_declaration({"type": name}, field="t")
        for name in ("text", "number", "duration", "date", "time", "datetime", "yes-no")
    ]
    for source in declarations:
        for target in declarations:
            assert (fit_problem(source, target) is None) == (source.TYPE == target.TYPE)


def _paths(found: list[Problem]) -> list[tuple[str, ...]]:
    return [p.path for p in found]


def test_unsetting_an_input_a_reference_names_leaves_config_invalid_naming_the_step() -> None:
    whole = config(wait({"input": "delay"}), inputs=DELAY)
    del whole["flows"]["release"]["inputs"]
    assert _paths(problems(whole)) == [("flows", "release", "steps", "wait", "with", "for")]


# An ask step beside references (spec: questions, "An ask step is checked when the flow is set or
# swept"; questions design D3)

ASK: dict[str, Any] = {
    "id": "ship",
    "tool": "ask",
    "with": {"headline": "Ship it?", "synopsis": "see the diff", "answer": {"type": "yes-no"}},
}


def test_an_ask_steps_question_is_never_read_as_references() -> None:
    assert rules(ASK, wait({"input": "delay"}), inputs=DELAY) == []


def test_a_reference_to_an_asks_shaped_answer_is_refused_naming_the_output() -> None:
    [rule] = rules(ASK, wait({"step": "ship", "output": "answer"}))
    assert rule == (
        "step wait's with.for: ask's answer is JSON of a shape, not a typed value, and a "
        "reference takes a typed value"
    )


# A reference on a flow that branches (step-exits design D6)


def _branching(steps: dict[str, Any], start: str) -> list[str]:
    return [
        p.rule
        for p in problems(
            {"actors": {"writer": WRITER}, "flows": {"release": {"start": start, "steps": steps}}}
        )
    ]


def test_a_reference_to_a_step_on_one_branch_only_is_refused_naming_both() -> None:
    steps = {
        "review": {"performer": "writer", "next": {"approve": "publish", "amend": "fix"}},
        "fix": {**wait("1m"), "next": "publish"},
        "publish": wait({"step": "fix", "output": "for"}),
    }
    [rule] = _branching(steps, "review")
    assert rule == (
        "step publish (wait)'s with.for: fix isn't on every path from start to publish, so it may "
        "not have run, and a reference names a step every path passes"
    )


def test_a_reference_to_a_step_on_every_branch_is_valid() -> None:
    steps = {
        "write": {"performer": "writer", "next": "review"},
        "review": {"performer": "writer", "next": {"approve": "publish", "amend": "fix"}},
        "fix": {**wait("1m"), "next": "publish"},
        "publish": wait({"step": "review", "output": "for"}),
    }
    rules_found = _branching(steps, "write")
    assert all("isn't on every path" not in rule for rule in rules_found)


def test_a_reference_to_a_step_left_by_failed_is_refused_naming_its_exit() -> None:
    steps = {
        "test": {**wait("1m"), "next": {"done": "report", "failed": "report"}},
        "report": wait({"step": "test", "output": "for"}),
    }
    [rule] = _branching(steps, "test")
    assert rule.startswith("step report (wait)'s with.for: test's failed exit reaches report")
    assert "after which test has no outputs" in rule


def test_a_reference_to_a_step_left_by_timeout_is_refused_naming_its_exit() -> None:
    steps = {
        "merged": {
            "tool": "wait-for",
            "timeout": "1h",
            "next": {"done": "report", "timeout": "report"},
            "with": {"pr": 12, "state": "merged"},
        },
        "report": wait({"step": "merged", "output": "for"}),
    }
    found = _branching(steps, "merged")
    assert any("merged's timeout exit reaches report" in rule for rule in found)
