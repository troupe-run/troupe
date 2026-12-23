"""perform's ``--timeout`` and a step's limits, in this process: what ``prepare`` holds, the limits
``_ready`` resolves for an actor's step, fresh or carried on mid-step, and what perform records
and readies its steps with (spec: run-limits; run-limits design D4, D8; run-limits-runtime-tests
design D2). An actor's step runs its runner in a process of its own, so no step is run here: the
driver perform hands its steps to is replaced. Running them for real is in
integration/test_perform_run_limits.py."""

import asyncio
import dataclasses
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from resumetesting import SYDNEY, Theatre, files_theatre, wait
from troupe.core import defaults, runtimes
from troupe.core.client import messages as m
from troupe.core.config.stream import read as read_config
from troupe.core.interim import runner_command
from troupe.core.runners.limit_layers import Flag, ResolvedLimits
from troupe.core.runners.limits import RunLimits
from troupe.core.runs import perform as perform_module
from troupe.core.runs.backends import Backends
from troupe.core.runs.perform import _Prepared, _Ready, _ready, prepare
from troupe.core.runs.plan import ContextFull, _StepPlan, plan_steps
from troupe.core.settings import read_step_visits
from troupe.core.stages import load_stage
from troupe.core.zones import machine_zone


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    made = files_theatre(tmp_path, monkeypatch)
    made.writer()
    return made


def _prepared(theatre: Theatre, flag: Flag | None, limits: RunLimits | None = None) -> _Prepared:
    backends = Backends(
        event_store=theatre.backends.event_store,
        artifact_store=theatre.backends.artifact_store,
        limits=limits,
    )
    return asyncio.run(prepare(theatre.session(), theatre.sent.append, backends, flag))


def _step(theatre: Theatre, actor: str = "writer") -> tuple[_StepPlan, Any]:
    merged = read_config(theatre.store())
    [step] = plan_steps(merged, actor, theatre.now, lambda: SYDNEY, visits=read_step_visits({}))[
        1
    ].steps.values()
    assert isinstance(step, _StepPlan)
    return step, merged


# prepare


def test_prepare_holds_who_is_performing_the_stage_the_scratch_root_and_the_flag(
    theatre: Theatre,
) -> None:
    prepared = _prepared(theatre, Flag(90.0))
    assert prepared.person == theatre.store().identify()
    assert type(prepared.stage) is type(load_stage(defaults.STAGE))
    assert prepared.scratch_root == defaults.run_scratch_root().resolve()
    assert prepared.flag == Flag(90.0)


# _ready: a step starting fresh


def test_a_fresh_step_s_run_timeout_is_the_flag_s_and_its_start_timeout_the_backends(
    theatre: Theatre,
) -> None:
    step, merged = _step(theatre)
    ready = _ready(_prepared(theatre, Flag(90.0), RunLimits(start_timeout=7.0)), step, merged)
    assert (ready.limits["run_timeout"].value, ready.limits["run_timeout"].source) == (
        90.0,
        "flag",
    )
    assert (ready.limits["start_timeout"].value, ready.limits["start_timeout"].source) == (
        7.0,
        "caller",
    )
    assert ready.limits.actor == "writer"


def test_a_fresh_step_with_no_flag_or_given_limits_runs_under_the_defaults(
    theatre: Theatre,
) -> None:
    step, merged = _step(theatre)
    ready = _ready(_prepared(theatre, None), step, merged)
    assert ready.limits.limits == RunLimits()
    assert {limit.source for limit in ready.limits.by_limit.values()} == {"default"}


def test_a_ready_step_holds_its_runner_command_and_context_policy(theatre: Theatre) -> None:
    step, merged = _step(theatre)
    ready = _ready(_prepared(theatre, None), step, merged)
    assert ready.step == step
    assert ready.argv == list(runner_command("scripted"))
    assert ready.context_full == ContextFull("fail", "default")
    assert ready.runtime is None
    assert ready.zone is None


def test_a_step_offered_ask_is_ready_with_the_machine_s_zone(theatre: Theatre) -> None:
    theatre.configure(["actors", "writer", "tools"], ["ask"])
    step, merged = _step(theatre)
    ready = _ready(_prepared(theatre, None), step, merged)
    assert ready.zone == str(machine_zone(theatre.session()).key)


def test_a_ready_step_holds_the_runtime_its_actor_resolved_to(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    resolved: Any = SimpleNamespace(resolved=SimpleNamespace(name="gpu-box", credential=None))
    asked: list[tuple[Any, ...]] = []

    def for_run(*given: Any, **named: Any) -> object:  # noqa: ANN401
        asked.append(given)
        return resolved

    monkeypatch.setattr(runtimes, "for_run", for_run)
    step, merged = _step(theatre)
    step = dataclasses.replace(step, what=dataclasses.replace(step.what, runtime="gpu-box"))
    ready = _ready(_prepared(theatre, None), step, merged)
    assert ready.runtime is resolved
    assert asked[0][:2] == ("gpu-box", "writer")


# _ready: a run carried on mid-step


def test_a_carried_step_runs_under_the_limits_its_start_recorded_as_its_actor_s(
    theatre: Theatre,
) -> None:
    step, merged = _step(theatre)
    recorded = ResolvedLimits.given(RunLimits(run_timeout=321.0, start_timeout=9.0)).to_data()
    ready = _ready(_prepared(theatre, Flag(90.0)), step, merged, {"limits": recorded})
    assert ready.limits == ResolvedLimits.read(recorded, "writer")
    assert ready.limits.actor == "writer"
    assert ready.limits.limits.run_timeout == 321.0


# perform


class _StoppedError(Exception):
    """Raised by the replaced driver, so perform goes no further than handing it its steps."""


class _Handed:
    """What perform handed its driver: its actor steps, readied, and the performance's start."""

    def __init__(self) -> None:
        self.steps: list[_Ready] = []
        self.start: Any = None


def _perform_handing_steps(
    theatre: Theatre,
    monkeypatch: pytest.MonkeyPatch,
    **asked: Any,  # noqa: ANN401
) -> _Handed:
    handed = _Handed()

    async def drive(prepared: Any, steps: dict[str, Any], *_: Any, **named: Any) -> None:  # noqa: ANN401
        handed.steps.extend(step for step in steps.values() if isinstance(step, _Ready))
        handed.start = named["start"]
        raise _StoppedError

    monkeypatch.setattr(perform_module, "_drive", drive)
    with pytest.raises(_StoppedError):
        theatre.call(perform_module.perform, m.PerformRequest.from_data(asked))
    return handed


def test_perform_readies_its_actor_steps_with_its_timeout_as_the_flag(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    theatre.flow("timed", [wait(5), {"actor": "writer"}])
    [ready] = _perform_handing_steps(theatre, monkeypatch, actor="timed", timeout="1h").steps
    assert (ready.limits["run_timeout"].value, ready.limits["run_timeout"].source) == (
        3600.0,
        "flag",
    )


def test_perform_starts_its_performance_with_its_timeout_in_seconds_and_its_inputs(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The start the first step records as ``Performance.Started``, as it's handed to the driver."""
    theatre.flow("timed", [wait(5), {"actor": "writer"}])
    theatre.configure(["flows", "timed", "inputs"], {"note": {"type": "text"}})
    start = _perform_handing_steps(
        theatre, monkeypatch, actor="timed", timeout="1h", inputs={"note": "ship it"}
    ).start
    assert start.timeout == 3600.0
    assert start.inputs_data() == {"note": {"type": "text", "value": "ship it"}}


def test_perform_without_a_timeout_starts_its_performance_with_none(
    theatre: Theatre, monkeypatch: pytest.MonkeyPatch
) -> None:
    theatre.flow("untimed", [wait(5), {"actor": "writer"}])
    assert _perform_handing_steps(theatre, monkeypatch, actor="untimed").start.timeout is None
