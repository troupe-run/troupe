"""A performance an older troupe recorded reads as history, and only discard settles it (spec:
performances, "A performance recorded by an older troupe reads as history, and only discard
settles it"; flow-steps-map design D8). Its records are written as troupe before 0.8.0 wrote
them: a list of steps with no start, and a run's step a number with no seq."""

import asyncio
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from gitrepo import Repo
from protocol_guard import unchecked
from recorded_limits import DEFAULT_LIMITS
from runtesting import STAGE, Harness, committed, outcome
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.runs import carry_on, changes
from troupe.core.runs.aggregate import Run
from troupe.core.runs.backends import PERFORM_PID_FILE, lease_dir
from troupe.core.runs.performance import Performance
from troupe.core.workspaces import worktree_path

CONFIG = "sha256:" + "b" * 64
DIRECTION = "sha256:" + "a" * 64


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _old(made: Harness, *, ended: bool, worktree: bool = False) -> tuple[str, str]:
    """A one-actor performance as troupe before 0.8.0 recorded it: its start, its run's start
    and end, and, when ``ended``, its end."""
    performance, run_id = str(uuid4()), str(uuid4())
    begun = Performance(
        performance_id=performance,
        performed={"kind": "actor", "name": "tester"},
        steps=[{"actor": "tester"}],
        direction=DIRECTION,
        config=[CONFIG],
        inputs={},
    )
    workspace: dict[str, Any] = {"kind": "theatre"}
    if worktree:
        path = worktree_path(made.repo.path, run_id)
        path.mkdir(parents=True)
        workspace = {
            "kind": "worktree",
            "path": path.relative_to(made.repo.path).as_posix(),
            "base": "0" * 40,
            "dirty": False,
        }
    run = Run(
        run_id=run_id,
        actor="tester",
        runner_requested="scripted",
        stage=STAGE,
        effect_check={"kind": "none"},
        direction=DIRECTION,
        config=[CONFIG],
        workspace=workspace,
        on_context_full={"value": "fail", "source": "default"},
        limits=DEFAULT_LIMITS,
        step=1,
        approvers={"value": ["troupe", "director"], "source": "default"} if worktree else None,
    )
    run.end(outcome("failed"), None)
    events = [*begun.collect_events(), *run.collect_events()]
    if ended:
        begun.end("failed")
        events += begun.collect_events()
    store = made.backends().event_store(made.session())
    with unchecked():
        store.command(via="cli", performance=performance).record(events)
    # Performed in this clone: its run's lease holds the pid perform wrote, which makes it home.
    lease = lease_dir(made.repo.path, run_id)
    lease.mkdir(parents=True)
    (lease / PERFORM_PID_FILE).write_bytes(b"1\nended\n")
    return performance, run_id


def _recorded(made: Harness, *streams: str) -> list[tuple[str, int]]:
    """Each event of ``streams``, by id and version, in the order recorded."""
    store = made.backends().event_store(made.session())
    return [(event.id, event.version) for s in streams for event in store.history(UUID(s))]


def _call(made: Harness, handler: Any, request: Any) -> Any:  # noqa: ANN401
    return asyncio.run(handler(request, made.session(), made.send, backends=made.backends()))


def test_an_ended_old_performance_is_listed_as_recorded_and_marked(repo: Repo) -> None:
    made = Harness(repo)
    performance, run_id = _old(made, ended=True)
    [listed] = [p for p in made.status().performances or [] if p.performance_id == performance]
    assert listed.recorded_before is True
    assert listed.outcome == "failed"
    assert not listed.settle
    logs = made.logs(run=performance)
    [notice] = [n for n in logs.notices if n.code == "performance.older-record"]
    assert "recorded by an older troupe" in notice.problem
    assert "troupe discard" not in notice.fix
    assert logs.run.run_id == run_id


def test_an_open_old_performance_is_refused_to_approve_and_named_for_discard(repo: Repo) -> None:
    made = Harness(repo)
    performance, run_id = _old(made, ended=False)
    recorded = _recorded(made, performance, run_id)
    request = m.ApproveRequest.from_data({"run": performance})
    with pytest.raises(TroupeError) as caught:
        _call(made, carry_on.approve, request)
    assert caught.value.code == "performance.recorded-before"
    assert _recorded(made, performance, run_id) == recorded
    assert caught.value.fix.startswith(f"troupe discard {performance[:8]}")
    [listed] = [p for p in made.status().performances or [] if p.performance_id == performance]
    assert listed.recorded_before is True
    assert listed.settle == ["discard"]
    [notice] = [
        n for n in made.logs(run=performance).notices if n.code == "performance.older-record"
    ]
    assert f"troupe discard {performance[:8]}" in notice.fix


def test_discarding_an_open_old_performance_ends_it_in_this_troupes_shape(repo: Repo) -> None:
    made = Harness(repo)
    performance, run_id = _old(made, ended=False, worktree=True)
    store = made.backends().event_store(made.session())
    before = {event.id for stream in (performance, run_id) for event in store.history(UUID(stream))}
    request = m.DiscardRequest.from_data({"run": performance})
    _call(made, changes.discard, request)
    assert not worktree_path(repo.path, run_id).exists()
    # What discard wrote is this troupe's shape: the protocol guard checks every event recorded
    # outside unchecked() against today's schema, and none of it is a start in the old shape.
    store = made.backends().event_store(made.session())
    written = [
        event.topic.rsplit(":", 1)[-1]
        for stream in (performance, run_id)
        for event in store.history(UUID(stream))
        if event.id not in before
    ]
    assert sorted(written) == ["Performance.Ended", "Run.ChangesDiscarded"]
    [listed] = [p for p in made.status().performances or [] if p.performance_id == performance]
    assert listed.outcome is not None
    assert not listed.settle
    # It reads as history still: the start it holds is in the older shape.
    assert listed.recorded_before is True
