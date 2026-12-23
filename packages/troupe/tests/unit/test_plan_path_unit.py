"""perform runs a flow's steps on the path from its start, whatever order its map keys them in
(spec: flows, "Performing a flow runs its steps in order"; flow-steps-map design D9)."""

from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from resumetesting import SYDNEY, Theatre, files_theatre, wait
from runtesting import INIT, OK, script
from troupe.core.config.stream import read as read_config
from troupe.core.runs import run_limits
from troupe.core.runs.plan import _StepPlan, _ToolStepPlan, plan_steps
from troupe.core.settings import read_step_visits

PATH = ["settle", "pause", "hold", "rest"]
"""The path from start: each step's next is the one after it."""


def _steps() -> dict[str, dict[str, object]]:
    steps: dict[str, dict[str, object]] = {}
    for at, sid in enumerate(PATH):
        step: dict[str, object] = dict(wait(at + 1))
        if at + 1 < len(PATH):
            step["next"] = PATH[at + 1]
        steps[sid] = step
    return steps


@settings(
    max_examples=12, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(order=st.permutations(PATH))
def test_the_plan_walks_the_path_from_start_whatever_the_maps_key_order(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch, order: list[str]
) -> None:
    theatre = files_theatre(Path(tmp_path_factory.mktemp("plan")), monkeypatch)
    steps = _steps()
    theatre.configure(
        ["flows", "rests"], {"start": PATH[0], "steps": {sid: steps[sid] for sid in order}}
    )
    _, plan = plan_steps(
        read_config(theatre.store()),
        "rests",
        theatre.now,
        lambda: SYDNEY,
        visits=read_step_visits({}),
    )
    planned = list(plan.steps.values())
    assert all(isinstance(step, _ToolStepPlan) for step in planned)
    assert [step.position.step for step in planned] == PATH
    # A step's seq is given when the drive reaches it (step-exits design D2).
    assert (plan.start, plan.first().position.index) == (PATH[0], 1)
    assert [step.position.goes_on("done") for step in planned] == [*PATH[1:], None]


def _actors(theatre: Theatre, *names: str) -> None:
    """Each of ``names`` a scripted actor that works in its own worktree."""
    for name in names:
        theatre.configure(
            ["actors", name],
            {
                "runner": "scripted",
                "options": script(INIT, OK),
                "workspace": "worktree",
                "effects": {"write": ["**"]},
                "expect": [],
            },
        )


def test_the_last_actor_step_keeps_its_work_for_the_flows_end_when_tool_steps_follow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # pause-and-resume D13: the landing is the path's last actor step, not its last step.
    theatre = files_theatre(tmp_path, monkeypatch)
    _actors(theatre, "writer", "reviewer")
    steps = {
        "rest": wait(5),
        "review": {"performer": "reviewer", "next": "rest"},
        "write": {"performer": "writer", "next": "review"},
    }
    theatre.configure(["flows", "post"], {"start": "write", "steps": steps})
    _, plan = plan_steps(
        read_config(theatre.store()),
        "post",
        theatre.now,
        lambda: SYDNEY,
        visits=read_step_visits({}),
    )
    planned = list(plan.steps.values())
    assert [step.position.step for step in planned] == ["write", "review", "rest"]
    # review's exit keeps the work for the flow's end, which rest's done exit lands (D8).
    assert [step.position.reach("done") for step in planned] == ["goes-on", "keeps", "lands"]
    assert [step.position.route("done") for step in planned] == ["review", "rest", "land"]


def test_the_last_step_lands_when_it_is_an_actors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    theatre = files_theatre(tmp_path, monkeypatch)
    _actors(theatre, "writer", "reviewer")
    steps = {
        "write": {"performer": "writer", "next": "review"},
        "review": {"performer": "reviewer"},
    }
    theatre.configure(["flows", "post"], {"start": "write", "steps": steps})
    _, plan = plan_steps(
        read_config(theatre.store()),
        "post",
        theatre.now,
        lambda: SYDNEY,
        visits=read_step_visits({}),
    )
    planned = list(plan.steps.values())
    assert [(step.position.step, step.position.reach("done")) for step in planned] == [
        ("write", "goes-on"),
        ("review", "lands"),
    ]
    assert planned[-1].position.route("done") == "land"


def test_a_one_actor_plan_is_one_step_named_for_its_actor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # flow-steps-map D6: `troupe perform writer` plans one step whose id is writer.
    theatre = files_theatre(tmp_path, monkeypatch)
    _actors(theatre, "writer")
    performed, plan = plan_steps(
        read_config(theatre.store()),
        "writer",
        theatre.now,
        lambda: SYDNEY,
        visits=read_step_visits({}),
    )
    assert performed.to_data() == {"kind": "actor", "name": "writer"}
    [step] = plan.steps.values()
    assert isinstance(step, _StepPlan)
    assert step.step_id == "writer"
    assert (plan.first().position.index, step.position.total) == (1, 1)
    assert step.position.goes_on("done") is None
    assert step.position.reach("done") == "lands"
    assert step.recorded()["exits"]["done"] == {"lands": True}


def _write_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, timeout: str | None
) -> dict[str, object]:
    """The run timeout write's run resolves to, its step setting timeout: 2h, under perform's
    ``timeout``."""
    theatre = files_theatre(tmp_path, monkeypatch)
    _actors(theatre, "writer", "reviewer")
    steps = {
        "write": {"performer": "writer", "timeout": "2h", "next": "review"},
        "review": {"performer": "reviewer"},
    }
    theatre.configure(["flows", "post"], {"start": "write", "steps": steps})
    _, plan = plan_steps(
        read_config(theatre.store()),
        "post",
        theatre.now,
        lambda: SYDNEY,
        visits=read_step_visits({}),
    )
    write = plan.steps["write"]
    assert isinstance(write, _StepPlan)
    resolved = run_limits.resolved_for(
        write.what.run_limits, run_limits.FromEnv(), run_limits.flag_of(timeout)
    )
    return resolved["run_timeout"].to_data()


def test_a_steps_timeout_is_its_runs_without_the_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # spec: flows, "An actor step's timeout is its run's timeout" (flow-steps-map D2).
    limit = _write_limits(tmp_path, monkeypatch, None)
    assert (limit["value"], limit["source"]) == (7200.0, "step")
    assert limit["set_by"] == "flows.post.steps.write.timeout"


def test_perform_timeout_beats_a_steps_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # spec: run-limits, "Perform's timeout is a parameter of the command": the flag is the top
    # layer, above the step's own.
    limit = _write_limits(tmp_path, monkeypatch, "3h")
    assert limit == {"value": 10800.0, "source": "flag", "set_by": "--timeout"}
