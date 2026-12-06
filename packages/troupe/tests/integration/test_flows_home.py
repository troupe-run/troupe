"""A performance answered and settled only in its home (spec: flows, performances; owner
decision 7 on #124, 2026-11-29). Nothing ends it from elsewhere: a clone that's gone leaves it
unfinished elsewhere, a known gap (owner, 2026-11-30; troupe#571). Its home can still carry it on
along two branches that are then merged; it's then split, and troupe picks none of what they left
(owner, 2026-11-30, "One idea: 'split'").

Here, the splits that need real git: real handlers on real branches, a git merge of their event
files, and a discard removing worktrees on both. The refusals and reads, at home and outside it,
and the other split shapes are in unit/test_flows_home_unit.py at the store layer (#587's test
layers)."""

from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from flowtesting import FAIL, actor, flow, run_flow, settle, three_steps
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.runs import carry_on, changes, gate, handling, queries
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


HANDLERS: dict[str, tuple[Any, Any]] = {
    "approve": (carry_on.approve, m.ApproveRequest),
    "reject": (gate.reject, m.RejectRequest),
    "accept": (changes.accept, m.AcceptRequest),
    "discard": (changes.discard, m.DiscardRequest),
    "diff": (changes.diff, m.DiffRequest),
}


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


def test_a_performance_ended_differently_on_two_branches_is_split_and_stops_nothing_else(
    repo: Repo,
) -> None:
    made, perf = _ended_differently(repo)
    status = Harness(repo).status()
    [summary] = [p for p in status.performances if p.performance_id == perf]
    assert (summary.state, summary.outcome) == ("split", "split")
    assert sorted(end.outcome for end in summary.ends or []) == ["completed", "rejected"]
    assert all(end.branch is not None for end in summary.ends or [])
    [notice] = [n for n in status.notices if n.code == "performance.split"]
    assert "rejected on one" in notice.problem
    assert "completed on one" in notice.problem
    assert len(_ends_of(perf, repo)) == 2
    # And it never stops anything else: a new perform's closing summary reads every
    # performance, and status and logs still read each.
    other = run_flow(made, "solo")
    assert other.outcome == "succeeded"
    listed = {summary.performance_id for summary in Harness(repo).status().performances}
    assert {other.performance_id, perf} <= listed
    assert Harness(repo).logs(run=other.performance_id[:8]).run.run_id == other.run_id
    assert Harness(repo).logs(run=perf[:8]).run.performance_id == perf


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


def _forked_run(repo: Repo) -> tuple[str, str]:
    """A one-step flow's run waiting at its gate, approved on one branch and rejected on another,
    then merged: the run's own stream forks, not only its performance (#572)."""
    made = Harness(repo)
    actor(made, "solo", INIT, write("src/solo.txt", "solo\n"), OK)
    flow(made, "one", [{"actor": "solo", "approvers": ["director"]}])
    waiting = run_flow(made, "one")
    assert waiting.changes is not None
    assert waiting.changes.state == "waiting"
    perf, run = waiting.performance_id, waiting.run_id
    _on_two_branches(repo, perf, _approve(repo), _reject(repo))
    assert UUID(run) in git_service(repo).forks()
    return perf, run


def _ends_said(changes: dict[str, Any]) -> list[tuple[str, str | None]]:
    return sorted((end["state"], end.get("branch")) for end in changes.get("ends", []))


def test_a_run_settled_differently_on_two_branches_reads_forked_with_every_end(
    repo: Repo,
) -> None:
    perf, run = _forked_run(repo)
    branch = repo.git("branch", "--show-current").strip()
    status = Harness(repo).status()
    [summary] = [r for r in status.runs if r.run_id == run]
    read = summary.to_data()["changes"]
    # Neither branch's settle is the run's: it holds both (troupe never picks a winner).
    assert read["state"] == "forked"
    assert _ends_said(read) == [("accepted", branch), ("rejected", "other")]
    assert all(end["file"].startswith(".troupe/events/") for end in read["ends"])
    assert "settledAt" not in read
    [notice] = [n for n in status.notices if n.code == "run.forked"]
    assert run in notice.problem
    assert f"accepted on {branch}" in notice.problem
    assert "rejected on other" in notice.problem
    assert "settling event" not in notice.fix
    assert notice.details is not None
    assert notice.details["performance"] == perf
    # Logs and diff read it alike.
    logged = Harness(repo).logs(run=run[:8]).run.to_data()["changes"]
    assert logged["state"] == "forked"
    assert _ends_said(logged) == _ends_said(read)
    shown = settle(Harness(repo), changes.diff, m.DiffRequest.from_data({"run": run}))
    assert shown.changes.to_data()["state"] == "forked"
    assert "src/solo.txt" in shown.patch


@pytest.mark.parametrize("command", ["approve", "reject", "accept", "discard"])
@pytest.mark.parametrize("names", ["run", "performance"])
def test_every_settling_command_naming_a_forked_run_is_refused_and_records_nothing(
    repo: Repo, command: str, names: str
) -> None:
    perf, run = _forked_run(repo)
    # Every event in the theatre, not just the run's own stream: a refusal that wrote to the
    # performance's stream, or another run's, would record something too.
    before = git_service(repo).recorder.max_notification_id()
    assert before is not None
    handler, request = HANDLERS[command]
    data: dict[str, Any] = {"run": run if names == "run" else perf}
    if command == "reject":
        data["reason"] = "no"
    with pytest.raises(TroupeError) as refused:
        settle(Harness(repo), handler, request.from_data(data))
    assert refused.value.code == "performance.split"
    assert "settling event" not in f"{refused.value.problem} {refused.value.fix}"
    assert git_service(repo).recorder.max_notification_id() == before
