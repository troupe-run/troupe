"""Reading a flow back, at the store layer: status lists its performance with its progress and runs,
a performance id stands for its whole work, and diff shows the work accept would keep (spec:
performances, "A run is listed and summarised with its performance", "A performance id is taken
wherever a run id is"; actor-sequences design D9, D10; #587's test layers). Each state is
flowstates.py's, read through the real queries and handlers.

What only a real perform shows (the work-so-far diff's contents beside a step's own, logs of each
step, and following a flow from another process) is in integration/test_flows_reading.py."""

from pathlib import Path

import pytest

from flowstates import F, S, built, line
from settletesting import PATCH
from troupe.core.runs import queries
from troupe.core.runs.projections import RunView

CONFLICTS = (3, S, "work", F, F, S, "work", F, F, S, "work", "conflict", F)
FAILED_AT_TWO = (3, S, "work", F, F, "failed", "work", F)
COMPLETED = (3, S, "work", F, F, S, "work", F, F, S, "work", "clean", F)


# Requirement: A run is listed and summarised with its performance


@pytest.mark.parametrize(
    ("draws", "expected", "runs"),
    [
        (CONFLICTS, ("waiting", None, "actor3", 3), 3),
        (FAILED_AT_TWO, ("ended", "failed", "actor2", 2), 2),
        (COMPLETED, ("ended", "completed", "actor3", 3), 3),
    ],
    ids=["waiting", "failed", "completed"],
)
def test_status_lists_a_flow_where_it_is_with_every_run(
    tmp_path: Path, draws: tuple[object, ...], expected: tuple[object, ...], runs: int
) -> None:
    state = built(tmp_path, None, *draws)
    result = state.status()
    [performance] = result.performances
    assert performance.performance_id == state.performance
    assert performance.performed.to_data() == {"kind": "flow", "name": "f"}
    assert (
        performance.state,
        performance.outcome,
        performance.step,
        performance.seq,
    ) == expected
    assert performance.steps == 3
    assert performance.runs == state.runs()
    assert len(performance.runs) == runs
    assert {run.run_id for run in result.runs} == set(performance.runs)


def test_status_of_a_performance_shows_every_step(tmp_path: Path) -> None:
    state = built(tmp_path, None, *FAILED_AT_TWO)
    result = state.status(run=state.performance[:8])
    assert sorted((run.seq, run.step) for run in result.runs) == [(1, "actor1"), (2, "actor2")]
    [performance] = result.performances
    assert performance.performance_id == state.performance


def test_status_of_one_step_of_a_flow_shows_that_run_and_its_performance(tmp_path: Path) -> None:
    state = built(tmp_path, None, *FAILED_AT_TWO)
    first, _ = state.runs()
    result = state.status(run=first[:8])
    assert [run.run_id for run in result.runs] == [first]
    [performance] = result.performances
    assert performance.steps == 3


@pytest.mark.parametrize("limit", [1, 2])
def test_status_limit_counts_performances_listing_every_run_of_each(
    tmp_path: Path, limit: int
) -> None:
    # A flow is one performance, never cut part-way (#553, GitHub's review of 5f0472dc).
    single = line(tmp_path, 1, S, "work", "clean", F).performance
    state = built(tmp_path, None, *COMPLETED)
    listed = state.status(limit=limit)
    expected = [state.performance] if limit == 1 else [state.performance, single]
    assert [p.performance_id for p in listed.performances] == expected
    assert len([r for r in listed.runs if r.performance_id == state.performance]) == 3


def test_the_limit_check_fails_when_status_counts_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A planted wrong decision (#587 design D1): the limit cuts the newest runs, not performances.
    real = queries._newest_performances

    def by_runs(runs: dict[str, RunView], limit: int) -> list[RunView]:
        newest = real(runs, len(runs))
        return newest[:limit]

    monkeypatch.setattr(queries, "_newest_performances", by_runs)
    with pytest.raises(AssertionError):
        test_status_limit_counts_performances_listing_every_run_of_each(tmp_path, 1)


# Requirement: A performance id is taken wherever a run id is


def test_diffing_a_stranded_flow_shows_the_work_accept_would_keep(tmp_path: Path) -> None:
    # The second step's worktree couldn't be built on the writer's work, so it never ran: accept
    # would keep the writer's work, and diff shows that (#553 deep review F3).
    state = built(tmp_path, None, 2, S, "work", F, F, "could-not-start", "nothing", F)
    first, _ = state.runs()
    shown = state.run("diff", state.performance, rehearse=False)
    assert shown.run == first
    assert shown.patch == PATCH.decode("utf-8")
    assert shown.changes.state == "went-on"
