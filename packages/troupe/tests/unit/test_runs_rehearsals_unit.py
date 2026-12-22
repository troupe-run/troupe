"""What a rehearsal shows, in-process: an actor's one run, or a flow's first step with every step
beside it; each actor step's character and direction summarised by hash and length, its stage,
workspace, runtime and approvers; a tool step's inputs with an input reference resolved and a
step-output reference shown as what it names (spec: flows, "Rehearsing a flow"; spec: tools,
"Rehearsing a flow shows its tool steps"; step-references design D7). The CLI's end-to-end
tests run the same code in a subprocess, which mutmut can't see (#716)."""

import hashlib
from dataclasses import dataclass
from typing import Any

import pytest

from troupe.core.client import messages as m
from troupe.core.config import references
from troupe.core.runs import rehearsals
from troupe.core.runs.perform import _Ready
from troupe.core.runs.plan import (
    ContextFull,
    Performed,
    StepPosition,
    _StepPlan,
    _ToolStepPlan,
    _What,
)
from troupe.core.runs.routes import Routes
from troupe.core.runtimes import Resolved, RunRuntime, Sourced
from troupe_plugin_sdk import runner as p
from troupe_plugin_sdk import values

BASE = ("a" * 40, "troupe/")
CONFIG = ("c0ffee",)
STAGE = {"name": "local", "effects": "enforced"}
INPUTS = {"pr": values.TextValue("12")}
EFFECTS = p.EffectsDeclaration(write=["out.txt"], delete=[], move=[])
FAILS = {"ends": "failed"}
TIMES_OUT = {"ends": "timed-out"}
LANDS = {"done": {"lands": True}, "failed": FAILS, "timeout": TIMES_OUT}
"""A last step's exits: done lands its work, failed and timeout end it (flow-steps-map D3, D5)."""


@dataclass(frozen=True)
class _Admission:
    data: dict[str, str]

    def to_data(self) -> dict[str, str]:
        return self.data


@dataclass(frozen=True)
class _Prepared:
    """The one part of a prepared perform a rehearsal reads: what admitted the stage."""

    admission: _Admission


PREPARED: Any = _Prepared(_Admission(STAGE))


def _summary(text: str) -> dict[str, object]:
    return {"hash": "sha256:" + hashlib.sha256(text.encode()).hexdigest(), "length": len(text)}


def _ready(
    actor: str = "dev",
    *,
    workspace: str = "worktree",
    character: str | None = "Be careful.",
    own_direction: str | None = None,
    approvers: tuple[str, ...] | None = None,
    runtime: RunRuntime | None = None,
    position: StepPosition | None = None,
) -> _Ready:
    """``actor``'s step, by default an actor's performance's one step, named for its actor."""
    what = _What(
        actor=actor,
        runner="claude",
        options={},
        effect_check=m.NoEffectCheck(),
        character=character,
        config=CONFIG,
        workspace=workspace,  # type: ignore[arg-type]
        effects=EFFECTS,
        approvers=approvers,
    )
    placed = position or StepPosition(1, 1, step=actor)
    step = _StepPlan(what, placed, own_direction=own_direction)
    return _Ready(step, ["claude"], ContextFull("compact", "default"), runtime)


def _tool(
    refs: dict[str, references.Reference] | None = None, position: StepPosition | None = None
) -> _ToolStepPlan:
    return _ToolStepPlan(
        "notify",
        {"channel": values.TextValue("ops")},
        position or StepPosition(2, 2, step="notify"),
        CONFIG,
        references=refs or {},
    )


def _actor(
    ready: _Ready, direction: str = "Fix it.", base: tuple[str, str] | None = BASE
) -> dict[str, Any]:
    rehearsal = rehearsals.rehearsed(
        PREPARED, Performed("actor", ready.step.what.actor), [ready], direction, base, {}
    )
    return rehearsal.to_data()


def test_an_actors_rehearsal_shows_its_one_run_as_it_would_start() -> None:
    runtime = RunRuntime(
        Resolved("anthropic", None, Sourced("sonnet", "actor"), None, {}),
        Sourced("sonnet", "actor"),
        None,
    )
    assert _actor(_ready(runtime=runtime)) == {
        "actor": "dev",
        "runner": "claude",
        "stage": STAGE,
        "effectCheck": {"kind": "none"},
        "effects": {"write": ["out.txt"], "delete": [], "move": []},
        "config": ["c0ffee"],
        "character": _summary("Be careful."),
        "direction": _summary("Fix it."),
        "workspace": {"kind": "worktree", "base": "a" * 40},
        "runtime": {"name": "anthropic", "model": {"value": "sonnet", "source": "actor"}},
        "passthrough": {
            "names": [],
            "source": "default",
            "unset": [],
            "runner": [],
            "unmasked": [],
        },
        "approvers": {"value": ["troupe", "director"], "source": "default"},
    }


def test_an_actors_rehearsal_is_told_the_direction_alone_and_has_no_flow_or_steps() -> None:
    rehearsal = _actor(_ready(own_direction="Ignored for an actor."))
    assert rehearsal["direction"] == _summary("Fix it.")
    assert "flow" not in rehearsal
    assert "steps" not in rehearsal


def test_a_run_in_the_theatre_has_no_base_and_no_approvers() -> None:
    rehearsal = _actor(_ready(workspace="theatre"))
    assert rehearsal["workspace"] == {"kind": "theatre"}
    assert "approvers" not in rehearsal


def test_a_worktree_run_given_no_base_shows_no_base() -> None:
    assert _actor(_ready(), base=None)["workspace"] == {"kind": "worktree"}


def test_no_character_and_no_direction_show_no_summaries() -> None:
    rehearsal = _actor(_ready(character=None), direction="")
    assert "character" not in rehearsal
    assert "direction" not in rehearsal


def test_an_empty_character_shows_no_summary() -> None:
    assert "character" not in _actor(_ready(character=""))


def test_a_run_with_no_runtime_shows_no_runtime() -> None:
    assert "runtime" not in _actor(_ready(runtime=None))


def test_a_summary_counts_characters_and_hashes_the_utf8_text() -> None:
    rehearsal = _actor(_ready(character="Né"))
    assert rehearsal["character"] == {
        "hash": "sha256:" + hashlib.sha256("Né".encode()).hexdigest(),
        "length": 2,
    }


@pytest.mark.parametrize(
    ("actors", "shown"),
    [
        (("troupe",), {"value": ["troupe"], "source": "actor"}),
        (None, {"value": ["troupe", "director"], "source": "default"}),
    ],
)
def test_the_approvers_shown_are_the_actors_else_the_default(
    actors: tuple[str, ...] | None, shown: dict[str, object]
) -> None:
    # A step sets no approvers of its own (flow-steps-map design D5, D10).
    assert _actor(_ready(approvers=actors))["approvers"] == shown


def test_an_actor_performance_whose_step_is_a_tools_is_refused() -> None:
    with pytest.raises(TypeError, match=r"^an actor's performance has an actor's step$"):
        rehearsals.rehearsed(PREPARED, Performed("actor", "dev"), [_tool()], "go", BASE, {})


def test_a_flows_rehearsal_is_its_first_step_with_the_flow_and_every_step() -> None:
    routes = Routes(
        "build",
        {
            "build": {"done": "check", "failed": None, "timeout": None},
            "check": {"done": "land", "failed": None, "timeout": None},
        },
        frozenset({"build", "check"}),
    )
    first = _ready("dev", position=StepPosition(1, 2, "build", routes))
    second = _ready("reviewer", workspace="theatre", position=StepPosition(2, 2, "check", routes))
    flow = rehearsals.rehearsed(
        PREPARED, Performed("flow", "release"), [first, second], "Ship.", BASE, {}
    )
    data = flow.to_data()
    steps = data.pop("steps")
    assert data.pop("flow") == "release"
    assert data.pop("start") == "build"
    assert [step["actor"] for step in steps] == ["dev", "reviewer"]
    # Each step by its id, with the step its done exit goes on to (flow-steps-map design D5).
    assert [(step["step"], step.get("next")) for step in steps] == [
        ("build", "check"),
        ("check", None),
    ]
    assert [step["exits"]["done"] for step in steps] == [{"step": "check"}, {"lands": True}]
    assert all(step["exits"]["failed"] == FAILS for step in steps)
    assert all(step["exits"]["timeout"] == TIMES_OUT for step in steps)
    assert data == steps[0]
    assert steps[1]["workspace"] == {"kind": "theatre"}
    assert steps[1]["direction"] == _summary("Ship.")


def test_a_flows_worktree_step_shows_the_performances_base() -> None:
    flow = rehearsals.rehearsed(
        PREPARED, Performed("flow", "release"), [_ready()], "Ship.", BASE, {}
    )
    assert flow.to_data()["steps"][0]["workspace"] == {"kind": "worktree", "base": "a" * 40}


def test_each_flow_step_is_told_the_flows_direction_its_inputs_and_its_own() -> None:
    ready = _ready(own_direction="Look at the tests.")
    flow = rehearsals.rehearsed(
        PREPARED, Performed("flow", "release"), [ready], "Ship.", BASE, INPUTS
    )
    told = "Ship.\n\nThe performance's inputs:\npr: 12\n\nLook at the tests."
    assert flow.to_data()["steps"][0]["direction"] == _summary(told)


def test_a_flows_tool_step_shows_its_tool_and_inputs_with_input_references_resolved() -> None:
    tool = _tool({"pr": references.InputRef("pr"), "base": references.StepRef("build", "commit")})
    flow = rehearsals.rehearsed(
        PREPARED, Performed("flow", "release"), [_ready(), tool], "Ship.", BASE, INPUTS
    )
    assert flow.to_data()["steps"][1] == {
        "tool": {
            "name": "notify",
            "inputs": {
                "channel": {"type": "text", "value": "ops"},
                "pr": {"type": "text", "value": "12"},
            },
        },
        "references": {"base": {"step": "build", "output": "commit"}},
        "step": "notify",
        "exits": LANDS,
    }


def test_a_tool_step_with_no_step_output_references_shows_no_references() -> None:
    flow = rehearsals.rehearsed(
        PREPARED,
        Performed("flow", "release"),
        [_tool({"pr": references.InputRef("pr")})],
        "Ship.",
        BASE,
        INPUTS,
    )
    assert flow.to_data()["steps"] == [
        {
            "tool": {
                "name": "notify",
                "inputs": {
                    "channel": {"type": "text", "value": "ops"},
                    "pr": {"type": "text", "value": "12"},
                },
            },
            "step": "notify",
            "exits": LANDS,
        }
    ]


def test_an_input_reference_overrides_a_tool_steps_own_input_of_the_same_name() -> None:
    tool = _tool({"channel": references.InputRef("pr")})
    flow = rehearsals.rehearsed(
        PREPARED, Performed("flow", "release"), [tool], "Ship.", BASE, INPUTS
    )
    assert flow.to_data()["steps"][0]["tool"]["inputs"] == {
        "channel": {"type": "text", "value": "12"}
    }


def test_a_flow_that_starts_with_a_tool_step_shows_the_tool_first() -> None:
    flow = rehearsals.rehearsed(
        PREPARED, Performed("flow", "release"), [_tool(), _ready()], "Ship.", BASE, {}
    )
    data = flow.to_data()
    assert data["tool"]["name"] == "notify"
    assert data["flow"] == "release"
    assert "actor" not in data
