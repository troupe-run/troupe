"""perform's ``--timeout`` carried on, and a run's limits recorded, in this process: the steps
``remaining`` readies after a pause take the timeout their performance's start recorded, and the
recorder records the limits it's given and the performance's timeout (spec: run-limits, "Perform's
timeout is a parameter of the command"; run-limits design D4, D8; run-limits-runtime-tests design
D4). Carrying a flow on for real, its actor's runner started, is in
integration/test_perform_run_limits.py."""

import asyncio
import importlib
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID, uuid4

import pytest

from configrecording import record_change
from configtesting import TESTER
from flowmaps import recorded
from resumetesting import Theatre, files_theatre, wait
from runtesting import PERFORMANCE, STAGE, outcome
from storetesting import files_service
from troupe.core.client import messages as m
from troupe.core.config.stream import read as read_config
from troupe.core.events import EventStore
from troupe.core.identity import Identity
from troupe.core.runners.limit_layers import ResolvedLimits
from troupe.core.runners.limits import RunLimits
from troupe.core.runs.aggregate import STARTED
from troupe.core.runs.carry_on import remaining
from troupe.core.runs.passthrough import NONE
from troupe.core.runs.perform import _Ready, prepare
from troupe.core.runs.performance import STARTED as PERFORMANCE_STARTED
from troupe.core.runs.performance import Performance
from troupe.core.runs.plan import PerformanceStart, Performed

perform_module = importlib.import_module("troupe.core.runs.perform")


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    made = files_theatre(tmp_path, monkeypatch)
    made.writer()
    made.flow("timed", [wait(5), {"actor": "writer"}])
    return made


def _recorded_with(theatre: Theatre, performance_id: str, timeout: float) -> str:
    """A performance as ``performance_id``'s start recorded it, but with ``timeout``: what perform
    --timeout records when the flow's first step is an actor's (#761 is the first tool's)."""
    started = theatre.event(performance_id, "Performance.Started")
    copied = str(uuid4())
    performance = Performance(
        performance_id=copied,
        performed=started["performed"],
        start=started["start"],
        steps=started["steps"],
        direction=started["direction"],
        config=started["config"],
        inputs=started["inputs"],
        timeout=timeout,
    )
    command = theatre.store().command(via="cli", performance=copied)
    command.record(list(performance.collect_events()))
    return copied


def _carried_on(theatre: Theatre, performance_id: str) -> _Ready:
    async def carry() -> Any:  # noqa: ANN401
        prepared = await prepare(theatre.session(), theatre.sent.append, theatre.backends)
        # Carried on at the wait, the flow's first step, as a resume of it would be.
        paused = cast("Any", SimpleNamespace(run_id="the wait's run", started={"step": "wait"}))
        return await remaining(prepared, performance_id, paused)

    rest = asyncio.run(carry())
    ready = rest.steps["writer"]
    assert isinstance(ready, _Ready)
    return ready


def test_a_step_carried_on_runs_under_the_timeout_its_performance_s_start_recorded(
    theatre: Theatre,
) -> None:
    performed = theatre.perform("timed")
    timed = _recorded_with(theatre, performed.performance_id, 7200.0)
    limit = _carried_on(theatre, timed).limits["run_timeout"]
    assert (limit.value, limit.source) == (7200.0, "flag")


def test_a_step_carried_on_with_no_recorded_timeout_runs_under_the_default(
    theatre: Theatre,
) -> None:
    performed = theatre.perform("timed")
    limit = _carried_on(theatre, performed.performance_id).limits["run_timeout"]
    assert (limit.value, limit.source) == (RunLimits().run_timeout, "default")


# The recorder


def _recorder(
    store: EventStore,
    run_id: str,
    *,
    limits: ResolvedLimits | None = None,
    start: PerformanceStart | None = None,
) -> Any:  # noqa: ANN401
    """perform's recorder for a run of tester in the theatre, outside perform, as
    test_run_notices_unit's: called on the event loop."""
    person = store.command(via="cli")
    agent = person.acting_as(Identity(kind="agent", id="tester", source="troupe"), via="runner")
    record_change(store, [(("actors", "tester"), TESTER)], command=person)
    merged = read_config(store)
    what = perform_module._What(
        actor="tester",
        runner="scripted",
        options={},
        effect_check=m.NoEffectCheck(),
        character=None,
        config=tuple(merged.heads),
        workspace="theatre",
    )
    return perform_module._Recorder(
        PERFORMANCE,
        run_id,
        what,
        store,
        person.in_performance(PERFORMANCE),
        agent.in_performance(PERFORMANCE),
        STAGE,
        "sha256:" + "a" * 64,
        lambda _: None,
        asyncio.Event(),
        perform_module.ContextFull("fail", "default"),
        passthrough=NONE,
        limits=limits,
        start=start,
    )


def _recorded(store: EventStore, stream: str, topic: str) -> dict[str, Any]:
    states: list[dict[str, Any]] = [
        json.loads(event.state) for event in store.history(UUID(stream)) if event.topic == topic
    ]
    [state] = states
    return state


def _recording(store: EventStore, run_id: str, **given: Any) -> Any:  # noqa: ANN401
    async def scenario() -> Any:  # noqa: ANN401
        recorder = _recorder(store, run_id, **given)
        await recorder.start({"kind": "theatre"})
        await recorder.end(outcome("succeeded"), None)
        return recorder

    return asyncio.run(scenario())


def test_a_run_s_start_records_the_limits_its_recorder_was_given(tmp_path: Path) -> None:
    store = files_service(tmp_path)
    run_id = str(uuid4())
    limits = ResolvedLimits.given(RunLimits(run_timeout=321.0), "tester")
    recorder = _recording(store, run_id, limits=limits)
    assert recorder.limits is limits
    assert _recorded(store, run_id, STARTED)["limits"] == limits.to_data()


def test_a_first_step_s_start_records_its_performance_s_timeout(tmp_path: Path) -> None:
    store = files_service(tmp_path)
    start = PerformanceStart(
        PERFORMANCE, Performed("actor", "tester"), **recorded([{"actor": "tester"}]), timeout=5400.0
    )
    _recording(store, str(uuid4()), start=start)
    assert _recorded(store, PERFORMANCE, PERFORMANCE_STARTED)["timeout"] == 5400.0
