"""A performance answered and settled only in its home (spec: flows, performances; owner
decision 7 on #124, 2026-11-29). Nothing ends it from elsewhere: a clone that's gone leaves it
unfinished elsewhere, a known gap (owner, 2026-11-30; troupe#571). Its home can still carry it on
along two branches that are then merged; it's then split, and troupe picks none of what they left
(owner, 2026-11-30, "One idea: 'split'")."""

import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from flowtesting import FAIL, actor, flow, run_flow, runs_of, settle, three_steps
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.runs import carry_on, changes, gate, handling, queries
from troupe.core.runs.backends import lease_dir
from troupe.core.workspaces import worktree_path


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _waiting(made: Harness) -> m.RunSummary:
    three_steps(made)
    flow(
        made,
        "review",
        [
            {"actor": "writer", "approvers": ["director"]},
            {"actor": "reviewer"},
            {"actor": "tester"},
        ],
    )
    waiting = run_flow(made, "review")
    assert waiting.changes is not None
    assert waiting.changes.state == "waiting"
    return waiting


def _no_longer_home(repo: Repo, run_id: str) -> None:
    """This clone's .troupe/local mark of having run step 1 goes, as when it's cleared, or the
    flow is read in another clone that pulled its events."""
    shutil.rmtree(lease_dir(repo.path, run_id))


HANDLERS: dict[str, tuple[Any, Any]] = {
    "approve": (carry_on.approve, m.ApproveRequest),
    "reject": (gate.reject, m.RejectRequest),
    "accept": (changes.accept, m.AcceptRequest),
    "discard": (changes.discard, m.DiscardRequest),
    "diff": (changes.diff, m.DiffRequest),
}


@pytest.mark.parametrize("command", list(HANDLERS))
def test_a_performance_outside_its_home_is_refused_whatever_is_asked(
    repo: Repo, command: str
) -> None:
    made = Harness(repo)
    waiting = _waiting(made)
    _no_longer_home(repo, waiting.run_id)
    handler, request = HANDLERS[command]
    with pytest.raises(TroupeError) as refused:
        settle(Harness(repo), handler, request.from_data({"run": waiting.performance_id}))
    assert refused.value.code == "performance.elsewhere"
    # If its home is gone, nothing needs doing, and no command is offered (troupe#571).
    assert "nothing needs doing" in refused.value.fix
    assert "troupe#571" in refused.value.fix
    assert "troupe discard" not in refused.value.fix


def test_the_settle_field_outside_its_home_names_nothing(repo: Repo) -> None:
    # Asked of the decider, with this clone's checks: outside its home, nothing settles it here
    # (#553 review r2, R2-4).
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "breaker", INIT, write("src/b.txt", "broken\n"), FAIL)
    flow(made, "f", [{"actor": "writer"}, {"actor": "breaker"}])
    run_flow(made, "f")
    perf = next(u["performanceId"] for u in made.updates if u.get("kind") == "performance-started")
    store = git_service(repo)
    assert queries.summarise_performance(store, perf, repo.path).settle == ["accept", "discard"]
    _no_longer_home(repo, runs_of(made, perf)[0])
    assert queries.summarise_performance(git_service(repo), perf, repo.path).settle is None


def _on_two_branches(
    repo: Repo,
    perf: str,
    here: Callable[[str], object],
    there: Callable[[str], object],
    *,
    forks: bool = True,
) -> None:
    """The home alone forks a performance: ``here`` on one branch, ``there`` on another where
    it's as it was (``.troupe/local`` isn't branch-scoped, so both are its home), then merged
    (#553 review r3, R3-1)."""
    repo.commit_all("before the branches")
    branch = repo.git("branch", "--show-current").strip()
    repo.git("branch", "other")
    here(perf)
    repo.commit_all("ended here")
    repo.git("switch", "-q", "other")
    there(perf)
    repo.commit_all("ended there")
    repo.git("switch", "-q", branch)
    repo.git("merge", "-q", "--no-edit", "other")
    # Only ends that differ fork the performance's stream: equal ends are one event.
    assert (UUID(perf) in git_service(repo).forks()) is forks


def _reject(repo: Repo) -> Callable[[str], object]:
    return lambda perf: settle(
        Harness(repo), gate.reject, m.RejectRequest.from_data({"run": perf, "reason": "no"})
    )


def _approve(repo: Repo) -> Callable[[str], object]:
    return lambda perf: settle(
        Harness(repo), carry_on.approve, m.ApproveRequest.from_data({"run": perf})
    )


def _discard(repo: Repo) -> Callable[[str], object]:
    return lambda perf: settle(
        Harness(repo), changes.discard, m.DiscardRequest.from_data({"run": perf})
    )


def _ends_of(perf: str, repo: Repo) -> list[str]:
    return [
        event.topic
        for event in git_service(repo).history(UUID(perf))
        if event.topic.endswith("Performance.Ended")
    ]


def _summary(repo: Repo, perf: str) -> m.PerformanceSummary:
    return queries.summarise_performance(git_service(repo), perf, repo.path)


def _states(repo: Repo, perf: str) -> dict[str, str | None]:
    state, _ = handling.read_state(git_service(repo), repo.path, perf)
    return {view.run_id: (view.changes() or {}).get("state") for view in state.runs}


def _refused(repo: Repo, command: str, perf: str) -> TroupeError:
    handler, request = HANDLERS[command]
    with pytest.raises(TroupeError) as refused:
        settle(Harness(repo), handler, request.from_data({"run": perf}))
    return refused.value


def _ended_differently(repo: Repo) -> tuple[Harness, str]:
    """Rejected on one branch, approved to completion on another, then merged."""
    made = Harness(repo)
    actor(made, "solo", INIT, write("src/solo.txt", "solo\n"), OK)
    perf = _waiting(made).performance_id
    _on_two_branches(repo, perf, _reject(repo), _approve(repo))
    return made, perf


def test_a_performance_ended_differently_on_two_branches_is_split_holding_both_ends(
    repo: Repo,
) -> None:
    _, perf = _ended_differently(repo)
    status = Harness(repo).status()
    [summary] = [p for p in status.performances if p.performance_id == perf]
    assert (summary.state, summary.outcome) == ("split", "split")
    assert sorted(end.outcome for end in summary.ends or []) == ["completed", "rejected"]
    assert all(end.branch is not None for end in summary.ends or [])
    [notice] = [n for n in status.notices if n.code == "performance.split"]
    assert "rejected on one" in notice.problem
    assert "completed on one" in notice.problem
    assert len(_ends_of(perf, repo)) == 2


def test_a_split_performance_never_stops_anything_else(repo: Repo) -> None:
    made, split = _ended_differently(repo)
    other = run_flow(made, "solo")  # its closing summary reads every performance
    assert other.outcome == "succeeded"
    listed = {summary.performance_id for summary in Harness(repo).status().performances}
    assert {other.performance_id, split} <= listed
    assert Harness(repo).logs(run=other.performance_id[:8]).run.run_id == other.run_id
    assert Harness(repo).logs(run=split[:8]).run.performance_id == split


@pytest.mark.parametrize("command", ["approve", "reject", "accept", "discard"])
def test_a_settled_split_performance_refuses_every_settling_command(
    repo: Repo, command: str
) -> None:
    _, perf = _ended_differently(repo)
    refused = _refused(repo, command, perf)
    assert refused.code == "performance.split"
    assert "rejected on one" in refused.problem
    assert "settling event" not in refused.fix
    assert len(_ends_of(perf, repo)) == 2  # nothing recorded on the performance


def _two_steps(repo: Repo, second: dict[str, Any]) -> tuple[Harness, str]:
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "breaker", INIT, write("src/b.txt", "broken\n"), FAIL)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK)
    actor(made, "tester", INIT, write("src/c.txt", "tested\n"), OK)
    steps = [{"actor": "writer", "approvers": ["director"]}, second]
    if second.get("approvers"):
        steps.append({"actor": "tester"})
    flow(made, "f", steps)
    return made, run_flow(made, "f").performance_id


def test_a_later_gate_waiting_on_one_branch_after_a_reject_on_another_is_split(
    repo: Repo,
) -> None:
    # S1 (#553 review r4): rejected on one branch; on the other, step 2 waits at its gate.
    _, perf = _two_steps(repo, {"actor": "reviewer", "approvers": ["director"]})
    _on_two_branches(repo, perf, _reject(repo), _approve(repo), forks=False)
    summary = _summary(repo, perf)
    assert (summary.state, summary.outcome) == ("split", "rejected")
    assert [(part.step, part.state) for part in summary.open or []] == [(2, "waiting")]
    assert Harness(repo).status().cues == []  # nobody can answer it
    for command in ("approve", "reject", "accept"):
        assert _refused(repo, command, perf).code == "performance.split"
    [waiting] = [part.run for part in summary.open or []]
    assert worktree_path(repo.path, waiting).exists()
    _discard(repo)(perf)
    assert _states(repo, perf)[waiting] == "discarded"
    assert not worktree_path(repo.path, waiting).exists()
    assert len(_ends_of(perf, repo)) == 1  # an ended performance records nothing more


def test_discarding_a_split_performance_settles_every_run_its_branches_left(repo: Repo) -> None:
    # S2/S5 (#553 review r4): both branches approved, so both step 2s failed with work pending
    # and both ended it failed: accept would pick one; discard settles both. The two ends are
    # two events, each after its own branch's history (owner, 2026-11-30, "B: exact chain").
    _, perf = _two_steps(repo, {"actor": "breaker"})
    _on_two_branches(repo, perf, _approve(repo), _approve(repo))
    summary = _summary(repo, perf)
    assert (summary.state, summary.outcome) == ("split", "split")
    assert [end.outcome for end in summary.ends or []] == ["failed", "failed"]
    left = [part.run for part in summary.open or []]
    assert len(left) == 2
    assert _refused(repo, "accept", perf).code == "performance.split"
    diffed = _refused(repo, "diff", perf)  # two runs hold work: diff picks neither
    assert all(f"troupe diff {run[:8]}" in diffed.fix for run in left)
    for run in left:
        shown = settle(Harness(repo), changes.diff, m.DiffRequest.from_data({"run": run}))
        assert shown is not None
    discarded = settle(Harness(repo), changes.discard, m.DiscardRequest.from_data({"run": perf}))
    assert isinstance(discarded, m.DiscardResult)
    # Every run it settled, each with the worktree removed (#553 review r6, R6-3).
    assert sorted(each.run for each in discarded.discarded or []) == sorted(left)
    assert all(each.worktree is not None for each in discarded.discarded or [])
    assert [_states(repo, perf)[run] for run in left] == ["discarded", "discarded"]
    assert not any(worktree_path(repo.path, run).exists() for run in left)
    assert _refused(repo, "discard", perf).code == "performance.split"


def test_an_open_split_performance_is_answered_by_neither_branch_and_discarded_rejected(
    repo: Repo,
) -> None:
    # S4 (#553 review r4): both branches approved step 1, so each has a step 2 waiting at its
    # gate; the performance has no end. approve would answer one and sweep the other.
    _, perf = _two_steps(repo, {"actor": "reviewer", "approvers": ["director"]})
    _on_two_branches(repo, perf, _approve(repo), _approve(repo), forks=False)
    summary = _summary(repo, perf)
    assert (summary.state, summary.outcome) == ("split", None)
    waiting = [part.run for part in summary.open or []]
    assert [part.state for part in summary.open or []] == ["waiting", "waiting"]
    assert Harness(repo).status().cues == []
    for command in ("approve", "reject"):
        assert _refused(repo, command, perf).code == "performance.split"
    assert all(worktree_path(repo.path, run).exists() for run in waiting)
    _discard(repo)(perf)  # nothing ended it, so discarding ends it rejected (owner, 2026-11-30)
    assert [_states(repo, perf)[run] for run in waiting] == ["discarded", "discarded"]
    assert len(_ends_of(perf, repo)) == 1
    assert _summary(repo, perf).outcome == "rejected"


def test_a_waiting_flow_outside_its_home_is_unfinished_elsewhere_with_no_open_cue(
    repo: Repo,
) -> None:
    # Its gate can be answered only in its home, so status here offers no answer (#553 review
    # r3, R3-2).
    made = Harness(repo)
    waiting = _waiting(made)
    assert len(Harness(repo).status().cues) == 1
    _no_longer_home(repo, waiting.run_id)
    status = Harness(repo).status()
    [summary] = [p for p in status.performances if p.performance_id == waiting.performance_id]
    assert summary.state == "unfinished-elsewhere"
    assert status.cues == []


def test_a_flow_pending_after_its_last_step_outside_its_home_is_unfinished_elsewhere(
    repo: Repo,
) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK)
    flow(made, "f", [{"actor": "writer"}, {"actor": "reviewer", "approvers": ["director"]}])
    last = run_flow(made, "f")
    assert last.changes is not None
    assert last.changes.state == "waiting"
    first = runs_of(made, last.performance_id)[0]
    _no_longer_home(repo, first)
    summary = queries.summarise_performance(git_service(repo), last.performance_id, repo.path)
    assert summary.state == "unfinished-elsewhere"


class _Died(BaseException):
    """perform dying before the next step starts."""


def test_a_split_discard_settles_work_one_branch_let_go_on_and_never_landed(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    # #553 review r8, shape C: on one branch step 2 was approved and perform died before step 3
    # (gone on, its work never landed); on the other, step 2 waits at its gate. Discard settles
    # both step 2s, and the sweep never takes one's worktree with the other's discard.
    _, perf = _two_steps(repo, {"actor": "reviewer", "approvers": ["director"]})

    def approve_twice_and_die(perf: str) -> object:
        _approve(repo)(perf)

        async def dies(*args: object, **kwargs: object) -> object:
            raise _Died()

        monkeypatch.setattr(carry_on, "_drive", dies)
        with pytest.raises(_Died):
            _approve(repo)(perf)
        monkeypatch.undo()
        return None

    _on_two_branches(repo, perf, approve_twice_and_die, _approve(repo), forks=False)
    summary = _summary(repo, perf)
    assert summary.state == "split"
    said = sorted((line.phase, line.step) for line in summary.lines or [])
    assert said == [("gone-on", 2), ("waiting", 2)]
    left = [r for r, s in _states(repo, perf).items() if s in ("approved", "waiting") and r]
    step_2 = [r for r in left if worktree_path(repo.path, r).exists()]
    assert len(step_2) == 2
    discarded = settle(Harness(repo), changes.discard, m.DiscardRequest.from_data({"run": perf}))
    assert isinstance(discarded, m.DiscardResult)
    assert sorted(each.run for each in discarded.discarded or []) == sorted(step_2)
    assert [_states(repo, perf)[r] for r in step_2] == ["discarded", "discarded"]
    assert not any(worktree_path(repo.path, r).exists() for r in step_2)
