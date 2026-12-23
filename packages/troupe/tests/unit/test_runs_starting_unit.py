"""perform's start as a decider row (#591; flow-steps-map design D12): the performance's start
and its first run's, decided pure, planned as streams the batch starts, and checked by the store
before anything is recorded."""

from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from recorded_limits import DEFAULT_LIMITS
from runtesting import STAGE
from storetesting import files_service, snapshot
from troupe.core.errors import TroupeError
from troupe.core.events import Command, EventStore
from troupe.core.runs.aggregate import Run
from troupe.core.runs.handling import plan_for
from troupe.core.runs.performance import Performance
from troupe.core.runs.starting import Start, check_start, decide_start, record_start

MISSING = "sha256:" + "f" * 64


def run_started(run_id: str) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "actor": "tester",
        "runner_requested": "scripted",
        "stage": STAGE,
        "effect_check": {"kind": "none"},
        "direction": "sha256:" + "a" * 64,
        "config": ["sha256:" + "b" * 64],
        "workspace": {"kind": "theatre"},
        "on_context_full": {"value": "fail", "source": "default"},
        "limits": DEFAULT_LIMITS,
        "step": "tester",
        "seq": 1,
    }


def began(performance: str) -> dict[str, Any]:
    exits = {"done": {"lands": True}, "failed": {"ends": "failed"}, "timeout": {"ends": "failed"}}
    return {
        "performance_id": performance,
        "performed": {"kind": "actor", "name": "tester"},
        "steps": {
            "tester": {
                "performer": "tester",
                "exits": exits,
                "visits": {"limit": 10, "source": "default"},
            }
        },
        "start": "tester",
        "direction": "sha256:" + "a" * 64,
        "config": ["sha256:" + "b" * 64],
        "inputs": {},
        "timeout": None,
    }


def first(config: tuple[str, ...] = ()) -> tuple[str, str, Start]:
    performance, run = str(uuid4()), str(uuid4())
    return performance, run, Start(run_started(run), config, began(performance))


def test_a_first_runs_start_emits_its_performances_start_then_its_own_requiring_the_config() -> (
    None
):
    performance, run, start = first(("sha256:" + "c" * 64,))
    decided = decide_start(start)
    assert [(emit.stream, emit.new) for emit in decided.emits] == [
        (UUID(performance), Performance),
        (UUID(run), Run),
    ]
    assert decided.requires == ("sha256:" + "c" * 64,)
    assert not decided.effects


def test_a_later_runs_start_emits_only_its_own() -> None:
    run = str(uuid4())
    decided = decide_start(Start(run_started(run), ()))
    assert [(emit.stream, emit.new) for emit in decided.emits] == [(UUID(run), Run)]


def test_the_plan_starts_both_streams_at_version_1_and_the_performances_chain(
    tmp_path: Path,
) -> None:
    store = files_service(tmp_path)
    performance, run, start = first(("sha256:" + "c" * 64,))
    decided = decide_start(start)
    plan = plan_for(store, decided.emits, lambda _: performance, decided.requires)
    assert set(plan.entries) == {
        (UUID(performance), 1, performance),
        (UUID(run), 1, performance),
    }
    assert plan.starts == frozenset({performance})
    assert plan.requires == ("sha256:" + "c" * 64,)


def test_a_start_is_recorded_in_one_batch(tmp_path: Path) -> None:
    store = files_service(tmp_path)
    performance, run, start = first()
    record_start(store, store.command(via="cli", performance=performance), start)
    [started] = store.history(UUID(performance))
    [run_start] = store.history(UUID(run))
    assert started.version == run_start.version == 1
    loaded = store.load(UUID(run))
    assert isinstance(loaded, Run)
    assert loaded.step == "tester"


@pytest.mark.parametrize("check", [check_start, record_start])
def test_a_start_whose_config_is_gone_is_refused_and_records_nothing(
    tmp_path: Path, check: Callable[[EventStore, Command, Start], None]
) -> None:
    store = files_service(tmp_path)
    performance, _, start = first((MISSING,))
    before = snapshot(tmp_path)
    with pytest.raises(TroupeError) as caught:
        check(store, store.command(via="cli", performance=performance), start)
    assert caught.value.code == "events.required-missing"
    assert caught.value.details["missing"] == [MISSING]
    assert snapshot(tmp_path) == before
