"""References in a tool step's with, resolved when the step starts, in process against a real git
theatre: from the performance's inputs, from an earlier step's output, after a resume, and checked
against the tool input's bounds (spec: step-references, "A reference is resolved when its step
starts", "A resolved value is checked against the input it fills"; step-references design D6).

No tool this troupe has takes a bounded input, so the bound tests give ``wait-until`` a
declaration through the tools registry's own reader: ``wait``'s, with ``for`` at most 1h. It's the
shape a plugin's tool will declare (spec: tools, "The built-in tools are declared in the
contract's shape")."""

import asyncio
import copy
import dataclasses
import io
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from configrecording import record_change
from event_service_shared import recorded_lines
from flowmaps import as_map
from flowtesting import ADA, events, runs_of, settle
from gitrepo import Repo
from runtesting import Harness, committed
from storetesting import git_service
from troupe.cli.commands import _performed
from troupe.core import tools
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.errors import TroupeError
from troupe.core.exit_codes import ExitCode
from troupe.core.runs.perform import perform
from troupe.core.runs.resume import resume

NOW = datetime(2026, 12, 5, 3, 22, tzinfo=UTC)
DELAY = {"delay": {"type": "duration"}}


class _Clocked(Harness):
    def session(self) -> Session:
        return dataclasses.replace(super().session(), clock=lambda: NOW)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


@pytest.fixture
def bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    """``wait-until`` available, declared as ``wait`` with ``for`` at most 1h."""
    path = Path(tools.__file__).with_name("wait.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    data = copy.deepcopy(data)
    data["name"] = "wait-until"
    data["inputs"]["for"]["value"] = {"type": "duration", "max": "1h"}
    declared = tools.read_declaration(data, where="test")
    real_problem, real_declaration = tools.problem, tools.declaration

    def problem(name: str) -> str | None:
        return None if name == "wait-until" else real_problem(name)

    def declaration(name: str) -> tools.Declaration:
        return declared if name == "wait-until" else real_declaration(name)

    monkeypatch.setattr(tools, "problem", problem)
    monkeypatch.setattr(tools, "declaration", declaration)


def _flow(made: Harness, flow: dict[str, Any]) -> None:
    """The flow ``release``: its ``steps`` run in the order given, as a map (``as_map``)."""
    steps, rest = flow["steps"], {key: value for key, value in flow.items() if key != "steps"}
    made.env = {**made.env, "TZ": "Australia/Sydney"}
    store = git_service(made.repo, env={**ADA, **made.env})
    record_change(store, [(["flows", "release"], as_map(steps, **rest))])
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("config")


def _perform(made: Harness, **asked: Any) -> m.PerformResult:  # noqa: ANN401
    parsed = m.PerformRequest.from_data({"actor": "release", **asked})
    return asyncio.run(perform(parsed, made.session(), made.send, backends=made.backends()))


def _tool_inputs(made: Harness, run: str) -> dict[str, Any]:
    [(topic, started), *_] = events(made, run)
    assert topic == "Run.Started"
    inputs: dict[str, Any] = started["tool"]["inputs"]
    return inputs


def _ended(made: Harness, run: str) -> dict[str, Any]:
    return dict(events(made, run))["Run.Ended"]


# Requirement: A reference is resolved when its step starts


def test_a_wait_waits_as_long_as_the_input_says_and_records_it_resolved(repo: Repo) -> None:
    made = _Clocked(repo)
    _flow(made, {"inputs": DELAY, "steps": [{"tool": "wait", "with": {"for": {"input": "delay"}}}]})
    result = _perform(made, inputs={"delay": "0s"})
    assert result.run is not None
    [wait] = runs_of(made, result.run.performance_id)
    assert _tool_inputs(made, wait) == {"for": {"type": "duration", "value": 0}}
    assert "Run.Paused" not in [topic for topic, _ in events(made, wait)]
    assert result.performance is not None
    assert result.performance.outcome == "completed"


def test_a_steps_output_is_carried_into_the_next_as_its_end_recorded_it(repo: Repo) -> None:
    made = _Clocked(repo)
    _flow(
        made,
        {
            "steps": [
                {"id": "first", "tool": "wait", "with": {"for": "0s"}},
                {"tool": "wait", "with": {"for": {"step": "first", "output": "for"}}},
            ]
        },
    )
    result = _perform(made)
    assert result.run is not None
    first, second = runs_of(made, result.run.performance_id)
    assert _tool_inputs(made, second)["for"] == _ended(made, first)["output"]["for"]


# Resume resolves references from the same records (tasks 3.3)


def test_a_resumed_flow_resolves_a_reference_from_the_paused_steps_recorded_output(
    repo: Repo,
) -> None:
    made = _Clocked(repo)
    _flow(
        made,
        {
            "steps": [
                {"id": "first", "tool": "wait", "with": {"for": "1m"}},
                {"tool": "wait", "with": {"for": {"step": "first", "output": "for"}}},
            ]
        },
    )
    paused = _perform(made)
    assert paused.run is not None
    assert paused.run.state == "waiting"
    request = m.ResumeRequest.from_data(
        {"run": paused.run.performance_id, "now": True, "reason": "go on"}
    )
    settle(made, resume, request)
    first, second = runs_of(made, paused.run.performance_id)
    assert _tool_inputs(made, second) == {"for": {"type": "duration", "value": 60}}
    assert _tool_inputs(made, second)["for"] == _ended(made, first)["output"]["for"]


# Requirement: A resolved value is checked against the input it fills


@pytest.mark.usefixtures("bounded")
def test_an_input_outside_a_tools_bounds_refuses_the_perform_before_anything_is_recorded(
    repo: Repo,
) -> None:
    made = _Clocked(repo)
    _flow(
        made,
        {"inputs": DELAY, "steps": [{"tool": "wait-until", "with": {"for": {"input": "delay"}}}]},
    )
    before = [line["topic"] for line in recorded_lines(repo.path)]
    with pytest.raises(TroupeError) as refused:
        _perform(made, inputs={"delay": "2h"})
    assert refused.value.code == "performance.input-refused"
    assert refused.value.details["input"] == "delay"
    assert refused.value.details["step"] == "wait-until"
    assert "1h" in refused.value.details["valid"]
    assert "step wait-until's with.for" in refused.value.problem
    assert [line["topic"] for line in recorded_lines(repo.path)] == before


@pytest.mark.usefixtures("bounded")
def test_an_input_inside_a_tools_bounds_is_let_through(repo: Repo) -> None:
    made = _Clocked(repo)
    _flow(
        made,
        {"inputs": DELAY, "steps": [{"tool": "wait-until", "with": {"for": {"input": "delay"}}}]},
    )
    parsed = m.PerformRequest.from_data(
        {"actor": "release", "inputs": {"delay": "30m"}, "rehearse": True}
    )
    result = asyncio.run(perform(parsed, made.session(), made.send, backends=made.backends()))
    assert result.rehearsal is not None


@pytest.mark.usefixtures("bounded")
def test_an_output_outside_a_tools_bounds_ends_the_step_could_not_start_and_stops_the_flow(
    repo: Repo,
) -> None:
    made = _Clocked(repo)
    _flow(
        made,
        {
            "steps": [
                {"id": "first", "tool": "wait", "with": {"for": "2h"}},
                {"tool": "wait-until", "with": {"for": {"step": "first", "output": "for"}}},
                {"tool": "wait", "with": {"for": "0s"}},
            ]
        },
    )
    paused = _perform(made)
    assert paused.run is not None
    request = m.ResumeRequest.from_data(
        {"run": paused.run.performance_id, "now": True, "reason": "go on"}
    )
    result: m.ResumeResult = settle(made, resume, request)
    _first, second = runs_of(made, paused.run.performance_id)
    ended = _ended(made, second)
    assert ended["outcome"]["outcome"] == "could-not-start"
    error = ended["outcome"]["error"]
    assert error["code"] == "run.reference-refused"
    assert error["details"]["reference"] == {"step": "first", "output": "for"}
    assert error["details"]["input"] == "for"
    assert "1h" in error["details"]["valid"]
    assert "output" not in ended
    # The run's start records what the reference resolved to, and the flow stops there.
    assert _tool_inputs(made, second) == {"for": {"type": "duration", "value": 7200}}
    performance = dict(events(made, paused.run.performance_id))
    assert performance["Performance.Ended"]["outcome"] == "failed"
    assert result.carried_on is not None
    assert result.carried_on.run is not None
    assert result.carried_on.run.outcome == "could-not-start"
    # The summary carries the run's error, so every surface can say why (#686 review).
    assert result.carried_on.run.error is not None
    assert result.carried_on.run.error.code == "run.reference-refused"


@pytest.mark.usefixtures("bounded")
def test_resume_shows_a_refused_reference_and_exits_failed_through_the_cli(repo: Repo) -> None:
    """The command line's rendering of the real result: the error names the reference and the
    bound, never an internal error (#686 review)."""
    made = _Clocked(repo)
    _flow(
        made,
        {
            "steps": [
                {"id": "first", "tool": "wait", "with": {"for": "2h"}},
                {"tool": "wait-until", "with": {"for": {"step": "first", "output": "for"}}},
            ]
        },
    )
    paused = _perform(made)
    assert paused.run is not None
    request = m.ResumeRequest.from_data(
        {"run": paused.run.performance_id, "now": True, "reason": "go on"}
    )
    result: m.ResumeResult = settle(made, resume, request)
    assert result.carried_on is not None
    stdout, stderr = io.StringIO(), io.StringIO()
    code = _performed(result.carried_on.to_data(), stdout, stderr, flow=True)
    assert code == ExitCode.FAILURE
    shown = stderr.getvalue()
    assert "with.for is {step: first, output: for}" in shown
    assert "1h" in shown
    assert "(could-not-start)" in shown


# Rehearsal: input references shown resolved, step-output references as what they name (D7)


def test_a_rehearsal_shows_input_references_resolved_and_output_references_named(
    repo: Repo,
) -> None:
    made = _Clocked(repo)
    _flow(
        made,
        {
            "inputs": DELAY,
            "steps": [
                {"id": "first", "tool": "wait", "with": {"for": {"input": "delay"}}},
                {"tool": "wait", "with": {"for": {"step": "first", "output": "for"}}},
            ],
        },
    )
    before = [line["topic"] for line in recorded_lines(repo.path)]
    result = _perform(made, inputs={"delay": "10m"}, rehearse=True)
    assert result.rehearsal is not None
    assert result.rehearsal.steps is not None
    first, second = result.rehearsal.steps
    assert first.tool is not None
    assert first.tool.inputs == {"for": {"type": "duration", "value": 600}}
    assert first.references is None
    assert second.tool is not None
    assert second.tool.inputs == {}
    assert second.references is not None
    assert {k: v.to_data() for k, v in second.references.items()} == {
        "for": {"step": "first", "output": "for"}
    }
    assert [line["topic"] for line in recorded_lines(repo.path)] == before
