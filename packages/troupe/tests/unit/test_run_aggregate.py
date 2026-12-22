"""The run aggregate refuses a run event out of sequence (spec: runs; perform-status-logs design
D8; account-for-every-worktree design D4, D7)."""

from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from recorded_limits import DEFAULT_LIMITS
from runtesting import PERFORMANCE, STAGE, outcome, performance_store
from storetesting import snapshot
from troupe.core.errors import TroupeError
from troupe.core.events import EventStore
from troupe.core.runs.aggregate import (
    ENDED,
    EXITED,
    NOTICED,
    REPORTED,
    STARTED,
    WORKTREE_MADE,
    Run,
)

WORKTREE = {
    "kind": "worktree",
    "path": ".troupe/local/worktrees/run",
    "base": "c" * 40,
    "dirty": False,
}


def new_run(run_id: str | None = None, workspace: dict[str, Any] | None = None) -> Run:
    return Run(
        run_id=run_id or str(uuid4()),
        actor="tester",
        runner_requested="scripted",
        stage=STAGE,
        effect_check={"kind": "none"},
        direction="sha256:" + "a" * 64,
        config=["sha256:" + "b" * 64],
        workspace=workspace or {"kind": "theatre"},
        on_context_full={"value": "fail", "source": "default"},
        limits=DEFAULT_LIMITS,
        step="tester",
        seq=1,
    )


def log(run: Run, seq: int) -> dict[str, Any]:
    return {"runId": run.run_id, "seq": seq, "type": "log", "level": "info", "message": str(seq)}


def recorded(tmp_path: Path) -> tuple[EventStore, Run]:
    """A run whose start and first two events are recorded."""
    store = performance_store(tmp_path)
    run = new_run()
    run.report(0, log(run, 0))
    run.report(1, log(run, 1))
    store.command(via="runner", performance=PERFORMANCE).record(run.collect_events())
    return store, run


@pytest.mark.parametrize(
    ("seq", "expected"), [(1, 2), (0, 2), (3, 2), (5, 2)], ids=["repeat", "replay", "gap", "jump"]
)
def test_a_seq_that_isnt_the_next_is_refused_and_nothing_is_written(
    tmp_path: Path, seq: int, expected: int
) -> None:
    _, run = recorded(tmp_path)
    before = snapshot(tmp_path)
    with pytest.raises(TroupeError) as caught:
        run.report(seq, log(run, seq))
    assert caught.value.code == "run.out-of-sequence"
    assert caught.value.details == {"run": run.run_id, "seq": seq, "expected": expected}
    assert run.collect_events() == []
    assert snapshot(tmp_path) == before


def test_an_event_whose_own_seq_disagrees_with_the_report_is_refused(tmp_path: Path) -> None:
    _, run = recorded(tmp_path)
    with pytest.raises(TroupeError) as caught:
        run.report(2, log(run, 3))
    assert caught.value.code == "run.out-of-sequence"


def test_a_report_after_the_end_is_refused(tmp_path: Path) -> None:
    _, run = recorded(tmp_path)
    run.end(outcome("succeeded"), None)
    run.collect_events()
    with pytest.raises(TroupeError) as caught:
        run.report(2, log(run, 2))
    assert caught.value.code == "run.out-of-sequence"
    assert "after the run ended" in caught.value.problem


def test_a_second_end_is_refused(tmp_path: Path) -> None:
    _, run = recorded(tmp_path)
    run.end(outcome("succeeded"), None)
    run.collect_events()
    with pytest.raises(TroupeError) as caught:
        run.end(outcome("failed"), None)
    assert caught.value.code == "run.out-of-sequence"


SILENT = {
    "code": "run.silent",
    "problem": "The run has sent no event for 30s.",
    "fix": "Wait, or cancel the run if it seems stuck.",
    "details": {"seconds": 30.0},
}

# Requirement: A run's notices are recorded only between its start and its end


def test_a_notice_between_the_start_and_the_end_is_recorded_and_the_next_seq_is_unchanged(
    tmp_path: Path,
) -> None:
    store, run = recorded(tmp_path)
    run.notice(SILENT)
    run.report(2, log(run, 2))
    run.end(outcome("succeeded"), None)
    store.command(via="runner", performance=PERFORMANCE).record(run.collect_events())
    topics = [recording.topic for recording in store.history(UUID(run.run_id))]
    assert topics == [STARTED, REPORTED, REPORTED, NOTICED, REPORTED, ENDED, EXITED]


def test_a_notice_after_the_end_is_refused_and_nothing_is_written(tmp_path: Path) -> None:
    store, run = recorded(tmp_path)
    run.end(outcome("succeeded"), None)
    store.command(via="runner", performance=PERFORMANCE).record(run.collect_events())
    before = snapshot(tmp_path)
    with pytest.raises(TroupeError) as caught:
        run.notice(SILENT)
    assert caught.value.code == "run.out-of-sequence"
    assert "run.silent arrived after the run ended" in caught.value.problem
    assert run.collect_events() == []
    assert snapshot(tmp_path) == before


def test_a_second_start_for_a_recorded_run_is_refused_by_the_store_and_writes_nothing(
    tmp_path: Path,
) -> None:
    store, run = recorded(tmp_path)
    before = snapshot(tmp_path)
    with pytest.raises(TroupeError) as caught:
        store.command(via="runner", performance=PERFORMANCE).record(
            new_run(run.run_id).collect_events()
        )
    assert caught.value.code == "events.version-conflict"
    assert snapshot(tmp_path) == before


@settings(
    max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(count=st.integers(0, 12), end=st.booleans())
def test_any_gap_free_sequence_is_accepted_and_reads_back_in_order(
    tmp_path_factory: pytest.TempPathFactory, count: int, end: bool
) -> None:
    store = performance_store(tmp_path_factory.mktemp("run"))
    run = new_run()
    store.command(via="cli", performance=PERFORMANCE).record(run.collect_events())
    for seq in range(count):
        run.report(seq, log(run, seq))
        store.command(via="runner", performance=PERFORMANCE).record(run.collect_events())
    if end:
        run.end(outcome("succeeded"), None)
        store.command(via="runner", performance=PERFORMANCE).record(run.collect_events())
    history = store.history(UUID(run.run_id))
    ended = [ENDED, EXITED] if end else []
    assert [r.topic for r in history] == [STARTED, *[REPORTED] * count, *ended]
    assert [r.version for r in history] == list(range(1, len(history) + 1))
    loaded = store.load(UUID(run.run_id))
    assert isinstance(loaded, Run)
    assert loaded.next_seq == count
    assert loaded.ended is end


def test_a_worktree_made_after_the_start_is_recorded_before_the_first_report(
    tmp_path: Path,
) -> None:
    store = performance_store(tmp_path)
    run = new_run(workspace=WORKTREE)
    run.made_worktree(["clonefile"])
    run.report(0, log(run, 0))
    store.command(via="cli", performance=PERFORMANCE).record(run.collect_events())
    history = store.history(UUID(run.run_id))
    assert [r.topic for r in history] == [STARTED, WORKTREE_MADE, REPORTED]
    loaded = store.load(UUID(run.run_id))
    assert isinstance(loaded, Run)
    assert loaded.worktree_made is True


def made(run: Run) -> Run:
    run.made_worktree(["copy"])
    return run


def reported(run: Run) -> Run:
    run.report(0, log(run, 0))
    return run


def ended(run: Run) -> Run:
    run.end(outcome("succeeded"), None)
    return run


@pytest.mark.parametrize(
    ("workspace", "before", "problem"),
    [
        ({"kind": "theatre"}, lambda run: run, "a run in the theatre"),
        (WORKTREE, made, "already recorded as made"),
        (WORKTREE, reported, "after its runner reported"),
        (WORKTREE, ended, "or it ended"),
    ],
    ids=["theatre", "twice", "after-a-report", "after-the-end"],
)
def test_a_worktree_made_out_of_place_is_refused_as_out_of_sequence(
    workspace: dict[str, Any], before: Callable[[Run], Run], problem: str
) -> None:
    run = before(new_run(workspace=workspace))
    run.collect_events()
    with pytest.raises(TroupeError) as caught:
        run.made_worktree(["copy"])
    assert caught.value.code == "run.out-of-sequence"
    assert problem in caught.value.problem
    assert run.collect_events() == []


def test_a_worktree_runs_start_replays_with_its_workspace(tmp_path: Path) -> None:
    store = performance_store(tmp_path)
    run = new_run(workspace=WORKTREE)
    store.command(via="cli", performance=PERFORMANCE).record(run.collect_events())
    loaded = store.load(UUID(run.run_id))
    assert isinstance(loaded, Run)
    assert loaded.workspace == WORKTREE


# A landing conflict (spec: landing-check; remove-gates design D3, D5)

DIFF = "sha256:" + "d" * 64


def ended_worktree_run() -> Run:
    run = new_run(workspace=WORKTREE)
    run.end(outcome("succeeded"), None)
    run.collect_events()
    return run


def _refused(call: Callable[[], None]) -> TroupeError:
    with pytest.raises(TroupeError) as caught:
        call()
    return caught.value


def test_a_landing_conflict_before_the_end_is_out_of_sequence() -> None:
    run = new_run(workspace=WORKTREE)
    error = _refused(lambda: run.conflict_landing(["NOTES.md"], "director"))
    assert error.code == "run.out-of-sequence"


def test_a_second_landing_conflict_is_out_of_sequence() -> None:
    run = ended_worktree_run()
    run.conflict_landing(["NOTES.md"], "director")
    error = _refused(lambda: run.conflict_landing(["NOTES.md"], "director"))
    assert error.code == "run.out-of-sequence"


@pytest.mark.parametrize("settle", ["accept", "discard"])
def test_a_landing_conflict_after_a_settle_is_out_of_sequence(settle: str) -> None:
    run = ended_worktree_run()
    if settle == "accept":
        run.accept_changes(DIFF, ["NOTES.md"])
    else:
        run.discard_changes()
    error = _refused(lambda: run.conflict_landing(["NOTES.md"], "director"))
    assert error.code == "run.out-of-sequence"


@pytest.mark.parametrize("settle", ["accept", "discard"])
def test_settling_a_conflict_names_its_role_and_holder(settle: str) -> None:
    run = ended_worktree_run()
    run.conflict_landing(["NOTES.md"], "director")
    run.collect_events()
    if settle == "accept":
        error = _refused(lambda: run.accept_changes(DIFF, ["NOTES.md"]))
        assert error.code == "run.out-of-sequence"
        run.accept_changes(DIFF, ["NOTES.md"], role="director", holder=False)
    else:
        error = _refused(lambda: run.discard_changes())
        assert error.code == "run.out-of-sequence"
        run.discard_changes(role="director", holder=True)
    [settled] = run.collect_events()
    assert settled.role == "director"  # type: ignore[attr-defined]
    assert settled.holder is (settle == "discard")  # type: ignore[attr-defined]


def test_a_settle_naming_a_role_with_no_conflict_is_out_of_sequence() -> None:
    run = ended_worktree_run()
    error = _refused(lambda: run.accept_changes(DIFF, ["NOTES.md"], role="director", holder=True))
    assert error.code == "run.out-of-sequence"
    assert run.collect_events() == []


def test_a_conflict_records_its_files_and_role() -> None:
    run = ended_worktree_run()
    run.conflict_landing(["NOTES.md"], "director")
    [conflicted] = run.collect_events()
    assert type(conflicted).__qualname__ == "Run.LandingConflicted"
    assert conflicted.files == ["NOTES.md"]  # type: ignore[attr-defined]
    assert conflicted.role == "director"  # type: ignore[attr-defined]
