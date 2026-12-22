"""An actor's declared outputs in a flow, performed in process against a real git theatre (spec:
step-tools; step-references delta, "A reference can take an actor step's output"; flows; design
D9-D11): the writer sets ``pr`` with Output, a later step reads it back with Steps, in its brief and
in its history files, and a tool step's input takes it by reference.

No tool this troupe has takes a number, so the reference tests add ``count``, a test-only tool
that takes a number ``n`` and gives it back, through the tools registry's own reader."""

import asyncio
import json
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from flowtesting import actor, direction_of, events, flow, run_flow, runs_of, settle
from gitrepo import Repo
from runtesting import INIT, OK, Harness, committed
from troupe.core import interim, tools
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.runs.perform import perform
from troupe.core.runs.resume import resume
from troupe.core.tools import running

PR = {"pr": {"type": "number"}}
SUMMARY = {"summary": {"type": "text", "required": False}}
TWELVE = {"type": "number", "value": 12}
COUNT = {
    "name": "count",
    "description": "Give back the number it's given.",
    "pauses": False,
    "inputs": {"n": {"description": "A number.", "required": True, "value": {"type": "number"}}},
    "outputs": {"n": {"description": "The number.", "required": True, "value": {"type": "number"}}},
}


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


@pytest.fixture
def count(monkeypatch: pytest.MonkeyPatch) -> None:
    """``count`` available: it takes a number ``n`` and is done at once, giving it back."""
    declared = tools.read_declaration(COUNT, where="test")
    real_problem, real_declaration, real_start = tools.problem, tools.declaration, running.start

    def problem(name: str) -> str | None:
        return None if name == "count" else real_problem(name)

    def declaration(name: str) -> tools.Declaration:
        return declared if name == "count" else real_declaration(name)

    def start(name: str, inputs: Mapping[str, Any], context: Any) -> Any:  # noqa: ANN401
        if name != "count":
            return real_start(name, inputs, context)
        return running.Done({"n": inputs["n"]})

    monkeypatch.setattr(tools, "problem", problem)
    monkeypatch.setattr(tools, "declaration", declaration)
    monkeypatch.setattr(running, "start", start)


def _tool(name: str, input_: dict[str, Any]) -> dict[str, Any]:
    return {"tool": {"name": name, "input": input_}}


def _set_pr(value: object = 12) -> dict[str, Any]:
    return _tool("Output", {"name": "pr", "value": value})


def _reported(made: Harness, run: str, kind: str) -> list[dict[str, Any]]:
    return [
        state["event"]
        for topic, state in events(made, run)
        if topic == "Run.Reported" and state["event"]["type"] == kind
    ]


def _ended(made: Harness, run: str) -> dict[str, Any]:
    return dict(events(made, run))["Run.Ended"]


def _started(made: Harness, run: str) -> dict[str, Any]:
    return dict(events(made, run))["Run.Started"]


def _performance_outcome(made: Harness, performance: str) -> str:
    return str(dict(events(made, performance))["Performance.Ended"]["outcome"])


# Requirement: Output sets the step's declared outputs, recorded at the run's end


def test_the_writers_output_is_recorded_in_its_runs_end(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, _set_pr(), OK, outputs=PR)
    actor(made, "reader", INIT, OK)
    flow(made, "release", [{"actor": "writer", "id": "write"}, {"actor": "reader"}])
    run = run_flow(made, "release")
    writer, _reader = runs_of(made, run.performance_id)
    [result] = _reported(made, writer, "tool_result")
    assert result["outputSummary"] == "Set pr to 12."
    assert _ended(made, writer)["outcome"]["result"]["outputs"] == {"pr": TWELVE}


def test_a_required_output_not_set_fails_the_step_and_stops_the_flow(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, OK, outputs=PR)
    actor(made, "reader", INIT, OK)
    flow(made, "release", [{"actor": "writer"}, {"actor": "reader"}])
    run = run_flow(made, "release")
    [writer] = runs_of(made, run.performance_id)
    ended = _ended(made, writer)
    assert ended["outcome"]["outcome"] == "failed"
    assert ended["outcome"]["error"]["code"] == "run.output-missing"
    assert _performance_outcome(made, run.performance_id) == "failed"


# Requirement: Steps reads every earlier step; the history and the brief carry the outputs


def test_a_later_step_reads_the_writers_output_with_steps_its_files_and_its_brief(
    repo: Repo,
) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, _set_pr(), OK, outputs=PR)
    actor(made, "reader", INIT, _tool("Steps", {}), _tool("Steps", {"step": "write"}), OK)
    flow(made, "release", [{"actor": "writer", "id": "write"}, {"actor": "reader"}])
    run = run_flow(made, "release")
    _writer, reader = runs_of(made, run.performance_id)
    listed, one = (r["outputSummary"] for r in _reported(made, reader, "tool_result"))
    assert listed == (
        "write (#1): performer writer, succeeded, exit done, changes none\n  output pr (number): 12"
    )
    assert one.startswith(listed + "\n")
    assert "files in .troupe/performance/1-write/: " in one
    assert "output.json" in one
    assert "Outputs: pr: 12" in direction_of(made, reader)


def _numbered(text: str) -> Any:  # noqa: ANN401 - JSON as read
    """The JSON a Read showed, its lines numbered ``n<tab>``."""
    return json.loads("\n".join(line.split("\t", 1)[1] for line in text.splitlines()))


def test_the_reader_reads_step_json_and_output_json_in_its_worktree(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, _set_pr(), OK, outputs=PR)
    history = ".troupe/performance/1-write"
    copy = [
        _tool("Read", {"file_path": f"{history}/{name}"}) for name in ("step.json", "output.json")
    ]
    actor(made, "reader", INIT, *copy, OK)
    flow(made, "release", [{"actor": "writer", "id": "write"}, {"actor": "reader"}])
    run = run_flow(made, "release")
    _writer, reader = runs_of(made, run.performance_id)
    step, output = (_numbered(r["outputSummary"]) for r in _reported(made, reader, "tool_result"))
    assert step["outputs"] == {"pr": TWELVE}
    assert step["kind"] == "actor"
    assert output == {"pr": TWELVE}


def test_an_actor_without_outputs_gets_no_output_tool(repo: Repo) -> None:
    made = Harness(repo)
    error = {"tool": {"name": "Output", "input": {"name": "pr", "value": 1}, "isError": True}}
    actor(made, "writer", INIT, error, OK)
    flow(made, "release", [{"actor": "writer"}])
    run = run_flow(made, "release")
    [writer] = runs_of(made, run.performance_id)
    [result] = _reported(made, writer, "tool_result")
    assert result["outputSummary"].startswith("There's no tool named 'Output'.")


# Requirement: A reference can take an actor step's output


@pytest.mark.usefixtures("count")
def test_a_tool_steps_input_takes_the_writers_output_and_steps_reads_it_all(repo: Repo) -> None:
    """The end-to-end flow (task 4.7): writer sets pr, count takes it by reference, and a later
    scripted step reads both earlier steps with Steps."""
    made = Harness(repo)
    actor(made, "writer", INIT, _set_pr(), OK, outputs=PR)
    actor(made, "reader", INIT, _tool("Steps", {}), OK)
    flow(
        made,
        "release",
        [
            {"actor": "writer", "id": "write"},
            {"tool": "count", "id": "counted", "with": {"n": {"step": "write", "output": "pr"}}},
            {"actor": "reader"},
        ],
    )
    run = run_flow(made, "release")
    _writer, counted, reader = runs_of(made, run.performance_id)
    assert _started(made, counted)["tool"]["inputs"] == {"n": TWELVE}
    assert _ended(made, counted)["output"] == {"n": TWELVE}
    [listed] = (r["outputSummary"] for r in _reported(made, reader, "tool_result"))
    assert listed == (
        "write (#1): performer writer, succeeded, exit done, changes none\n"
        "  output pr (number): 12\n"
        "counted (#2): tool count, succeeded, exit done\n"
        "  input n (number): 12\n"
        "  output n (number): 12"
    )
    assert _performance_outcome(made, run.performance_id) == "completed"


@pytest.mark.usefixtures("count")
def test_an_optional_output_not_set_ends_the_referring_step_could_not_start(repo: Repo) -> None:
    made = Harness(repo)
    declared = {**PR, "count": {"type": "number", "required": False}}
    actor(made, "writer", INIT, _set_pr(), OK, outputs=declared)
    flow(
        made,
        "release",
        [
            {"actor": "writer", "id": "write"},
            {"tool": "count", "with": {"n": {"step": "write", "output": "count"}}},
        ],
    )
    run = run_flow(made, "release")
    _writer, counted = runs_of(made, run.performance_id)
    ended = _ended(made, counted)
    assert ended["outcome"]["outcome"] == "could-not-start"
    error = ended["outcome"]["error"]
    assert error["code"] == "run.reference-refused"
    assert error["details"] == {
        "step": "count",
        "input": "n",
        "reference": {"step": "write", "output": "count"},
        "problem": "isn't set: writer didn't set count",
        "valid": "a number",
    }
    assert error["problem"] == (
        "Step count's with.n is {step: write, output: count}, which isn't set: writer didn't "
        "set count, so the step couldn't start."
    )
    assert _started(made, counted)["tool"]["inputs"] == {}
    assert _performance_outcome(made, run.performance_id) == "failed"


def _resumed(made: Harness, performance: str) -> m.ResumeResult:
    """The flow carried on from its paused wait, at once."""
    request = m.ResumeRequest.from_data({"run": performance, "now": True, "reason": "go on"})
    result: m.ResumeResult = settle(made, resume, request)
    return result


@pytest.mark.usefixtures("count")
def test_a_resumed_flow_resolves_a_reference_to_the_writers_output(repo: Repo) -> None:
    """Carrying the flow on rebuilds the earlier steps from what was recorded, the writer's
    outputs with them (#719 review)."""
    made = Harness(repo)
    actor(made, "writer", INIT, _set_pr(), OK, outputs=PR)
    actor(made, "reader", INIT, OK)
    flow(
        made,
        "release",
        [
            {"actor": "writer", "id": "write"},
            {"tool": "wait", "with": {"for": "1h"}},
            {"tool": "count", "with": {"n": {"step": "write", "output": "pr"}}},
            {"actor": "reader"},
        ],
    )
    paused = run_flow(made, "release")
    _resumed(made, paused.performance_id)
    _writer, _wait, counted, reader = runs_of(made, paused.performance_id)
    assert _started(made, counted)["tool"]["inputs"] == {"n": TWELVE}
    assert "write (writer), succeeded, 0 files: .troupe/performance/1-write/" in direction_of(
        made, reader
    )
    assert _performance_outcome(made, paused.performance_id) == "completed"


@pytest.mark.usefixtures("count")
def test_a_resumed_flow_refuses_an_unset_optional_output_without_crashing(repo: Repo) -> None:
    made = Harness(repo)
    declared = {**PR, "count": {"type": "number", "required": False}}
    actor(made, "writer", INIT, _set_pr(), OK, outputs=declared)
    flow(
        made,
        "release",
        [
            {"actor": "writer", "id": "write"},
            {"tool": "wait", "with": {"for": "1h"}},
            {"tool": "count", "with": {"n": {"step": "write", "output": "count"}}},
        ],
    )
    paused = run_flow(made, "release")
    _resumed(made, paused.performance_id)
    _writer, _wait, counted = runs_of(made, paused.performance_id)
    error = _ended(made, counted)["outcome"]["error"]
    assert error["code"] == "run.reference-refused"
    assert error["details"]["problem"] == "isn't set: writer didn't set count"


# Requirement: perform refuses an actor with outputs on a runner without the step tools


@pytest.mark.parametrize("rehearse", [False, True])
def test_a_runner_without_step_tools_is_refused_before_anything_is_recorded(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, rehearse: bool
) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, OK, outputs=PR)
    scripted = interim.RUNNERS["scripted"]
    monkeypatch.setitem(interim.RUNNERS, "scripted", replace(scripted, step_tools=False))
    parsed = m.PerformRequest.from_data({"actor": "writer", "rehearse": rehearse})
    with pytest.raises(TroupeError) as caught:
        perform_now(made, parsed)
    assert caught.value.code == "performance.runner-lacks-step-tools"
    assert caught.value.details == {"actor": "writer", "runner": "scripted"}
    assert [u for u in made.updates if u.get("kind") == "started"] == []


# Requirement: an actor with outputs needs a machine whose zone can be named


@pytest.mark.parametrize("rehearse", [False, True])
def test_an_actor_with_outputs_on_a_machine_whose_zone_cant_be_named_is_refused_before_starting(
    repo: Repo, rehearse: bool
) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, OK, outputs=PR)
    made.env = {**made.env, "TZ": "Mars/Olympus"}
    parsed = m.PerformRequest.from_data({"actor": "writer", "rehearse": rehearse})
    with pytest.raises(TroupeError) as caught:
        perform_now(made, parsed)
    assert caught.value.code == "environment.zone-unknown"
    assert caught.value.details == {"reason": "tz-not-a-zone", "tz": "Mars/Olympus"}
    assert [u for u in made.updates if u.get("kind") == "started"] == []


def test_an_actor_without_outputs_performs_on_a_machine_whose_zone_cant_be_named(
    repo: Repo,
) -> None:
    made = Harness(repo)
    actor(made, "plain", INIT, OK)
    made.env = {**made.env, "TZ": "Mars/Olympus"}
    perform_now(made, m.PerformRequest.from_data({"actor": "plain"}))
    assert [u for u in made.updates if u.get("kind") == "started"] != []


def perform_now(made: Harness, parsed: m.PerformRequest) -> m.PerformResult:
    return asyncio.run(perform(parsed, made.session(), made.send, backends=made.backends()))
