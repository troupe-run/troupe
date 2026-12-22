"""wait-for's declaration and the rules config checks a wait-for step's inputs by when a flow is
set (spec: tools, "wait-for is declared in the contract's shape", "There are four tool names, all
available"; spec: wait-for, "wait-for waits for a pull request's transition"; wait-for design
D1)."""

from decimal import Decimal
from typing import Any

import pytest

from flowmaps import as_map
from troupe.core import interim, tools
from troupe.core.config.kinds import check, problems
from troupe.core.tools import running
from troupe_plugin_sdk import values

WRITER: dict[str, Any] = {
    "runner": "scripted",
    "options": {"script": {"steps": [{"exit": 0}]}},
    "expect": [],
    "workspace": "worktree",
    "outputs": {"pr": {"type": "number", "precision": 0}},
}

TRANSITIONS = ("opened", "ready", "blocked", "merged", "closed")
PR = (values.Number(precision=0, min=Decimal(1)),)


def config(*steps: dict[str, Any]) -> dict[str, Any]:
    return {"actors": {"writer": WRITER}, "flows": {"release": as_map(steps)}}


def wait_for(**given: object) -> dict[str, Any]:
    """A wait-for step, its id ``merge``: a step is named by its id, then its tool."""
    return {
        "id": "merge",
        "tool": "wait-for",
        "with": {"source": "github", "pr": 12, "transition": "merged"} | given,
    }


def rules(*steps: dict[str, Any]) -> list[str]:
    return [p.rule for p in problems(config(*steps))]


# Requirement: wait-for is declared in the contract's shape


def test_wait_for_takes_source_pr_transition_and_an_optional_repo_and_pauses() -> None:
    declared = tools.declaration("wait-for")
    assert declared.pauses
    assert {key: field.required for key, field in declared.inputs.items()} == {
        "source": True,
        "pr": True,
        "transition": True,
        "repo": False,
    }
    assert declared.inputs["source"].value == (values.Text(),)
    assert declared.inputs["pr"].value == PR
    assert declared.inputs["repo"].value == (values.Text(),)
    [transition] = declared.inputs["transition"].value
    assert isinstance(transition, values.Choice)
    assert tuple(option.label for option in transition.options) == TRANSITIONS


def test_wait_for_outputs_what_troupe_saw_with_pr_repo_transition_and_at_always_present() -> None:
    declared = tools.declaration("wait-for")
    assert {key: field.required for key, field in declared.outputs.items()} == {
        "pr": True,
        "repo": True,
        "transition": True,
        "at": True,
        "by": False,
        "reasons": False,
    }
    assert declared.outputs["at"].value == (values.DateTime(),)
    [reasons] = declared.outputs["reasons"].value
    assert isinstance(reasons, values.Choice)
    assert reasons.several
    assert tuple(option.label for option in reasons.options) == (
        "conflict",
        "failing-check",
        "missing-review",
    )


# Requirement: A declaration's midStep says whether a tool can be called mid-step


def test_wait_for_mid_step_takes_the_same_inputs_as_its_step() -> None:
    declared = tools.declaration("wait-for")
    assert declared.mid_step is not None
    assert {key: (f.required, f.value) for key, f in declared.mid_step.items()} == {
        key: (f.required, f.value) for key, f in declared.inputs.items()
    }
    assert "wait-for" in tools.mid_step()
    assert tools.pausing_tool("wait-for").name == "wait-for"


# Requirement: There are four tool names, all available


def test_a_flow_with_a_wait_for_step_is_set() -> None:
    check(config(wait_for()))


# spec: wait-for. Requirement: wait-for waits for a pull request's transition


def test_a_flow_step_waiting_for_the_merge_of_the_pr_an_earlier_step_made_is_set() -> None:
    check(
        config(
            {"id": "write", "actor": "writer"},
            wait_for(pr={"step": "write", "output": "pr"}),
        )
    )


@pytest.mark.parametrize("repo", ["troupe-run/troupe", "group/sub/project"])
def test_a_repo_is_any_text_the_source_checks(repo: str) -> None:
    check(config(wait_for(repo=repo)))


def test_an_unknown_source_is_refused_naming_the_step_with_source_and_the_sources_known() -> None:
    found = problems(config(wait_for(source="gitlab")))
    assert [(p.rule, p.fix) for p in found] == [
        (
            "step merge (wait-for)'s with.source isn't a source troupe knows: it knows github",
            "Step merge: Set with.source to one of: github.",
        )
    ]
    assert "gitlab" not in found[0].rule
    assert found[0].path == ("flows", "release", "steps", "merge")  # the step's own (D10)


def test_the_sources_named_are_troupes() -> None:
    [rule] = running.problems("wait-for", {"source": "nope"})
    assert rule.problem.endswith("it knows " + ", ".join(sorted(interim.SOURCES)))
    for source in interim.SOURCES:
        assert running.problems("wait-for", {"source": source}) == []


def test_an_unknown_transition_is_refused_naming_the_five() -> None:
    [rule] = rules(wait_for(transition="approved"))
    assert rule.startswith("step merge (wait-for)'s with.transition")
    for transition in TRANSITIONS:
        assert transition in rule


@pytest.mark.parametrize("pr", [12.5, 0, -3, "twelve"])
def test_a_pr_that_isnt_a_whole_number_from_1_is_refused_naming_pr(pr: object) -> None:
    [rule] = rules(wait_for(pr=pr))
    assert rule.startswith("step merge (wait-for)'s with.pr")


@pytest.mark.parametrize("missing", ["source", "pr", "transition"])
def test_a_required_input_left_out_is_refused_naming_it(missing: str) -> None:
    step = wait_for()
    del step["with"][missing]
    [rule] = rules(step)
    assert rule.startswith(f"step merge (wait-for)'s with.{missing} is required")


def test_the_sdks_fixture_is_wait_for_as_run_start_offers_it() -> None:
    """The scripted and Claude Code runners' tests read wait-for from this file: this keeps it what
    troupe sends."""
    import json

    from protocol_schemas import ROOT

    fixture = ROOT / "packages/troupe-plugin-sdk/tests/wait_for_pausing.json"
    assert (
        json.loads(fixture.read_text(encoding="utf-8")) == tools.pausing_tool("wait-for").to_data()
    )
