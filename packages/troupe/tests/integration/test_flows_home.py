"""A performance answered and settled only in its home (spec: flows, performances; owner
decision 7 on #124, 2026-11-29). Nothing ends it from elsewhere: a clone that's gone leaves it
unfinished elsewhere, a known gap (owner, 2026-11-30; troupe#571). Its home can still carry it on
along two branches that are then merged; it's then split, and troupe picks none of what they left
(owner, 2026-11-30, "One idea: 'split'").

Here, the splits that need real git: real handlers on real branches, a git merge of their event
files, and a discard removing worktrees on both. The refusals and reads, at home and outside it,
and the other split shapes are in unit/test_flows_home_unit.py at the store layer (#587's test
layers)."""

import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from flowtesting import FAIL, actor, flow, run_flow, settle
from gitrepo import Repo
from run_workspaces_shared import Recording, write
from runtesting import INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.runs import changes, handling, queries
from troupe.core.workspaces import worktree_path


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _conflicted(repo: Repo, name: str, steps: list[str]) -> m.RunSummary:
    """The flow ``name`` of ``steps``, the first writing src/a.txt, performed while the person
    edits src/a.txt during the last: its landing conflicts (remove-gates design D3)."""
    made = Recording(repo)
    actor(made, "writer", INIT, write("src/a.txt", "from the writer\n"), OK)
    actor(made, "tester", INIT, write("src/c.txt", "from the tester\n"), OK)
    flow(made, name, [{"actor": step} for step in steps])
    count = {"n": 0}

    def edit() -> None:
        count["n"] += 1
        if count["n"] == len(steps):
            (repo.path / "src" / "a.txt").write_bytes(b"mine\n")

    made.on_running = edit
    waiting = run_flow(made, name)
    assert waiting.changes is not None
    assert waiting.changes.state == "conflicted"
    return waiting


HANDLERS: dict[str, tuple[Any, Any]] = {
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


def _discard(repo: Repo) -> Callable[[str], object]:
    return lambda perf: settle(
        Harness(repo), changes.discard, m.DiscardRequest.from_data({"run": perf, "reason": "no"})
    )


def _accept(repo: Repo) -> Callable[[str], object]:
    """The person restores src/a.txt, so the conflicted landing applies, and accepts it."""

    def accept(perf: str) -> object:
        (repo.path / "src" / "a.txt").write_bytes(b"one\n")  # as committed at the start
        return settle(Harness(repo), changes.accept, m.AcceptRequest.from_data({"run": perf}))

    return accept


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
    """A conflicted landing discarded on one branch, accepted to completion on another, then
    merged."""
    perf = _conflicted(repo, "review", ["writer", "tester"]).performance_id
    made = Harness(repo)
    actor(made, "solo", INIT, write("src/solo.txt", "solo\n"), OK)
    made.repo.commit_all("config")
    _on_two_branches(repo, perf, _discard(repo), _accept(repo))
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


def _forked_run(repo: Repo) -> tuple[str, str]:
    """A one-step flow's run whose landing conflicts, accepted on one branch and discarded on
    another, then merged: the run's own stream forks, not only its performance (#572)."""
    waiting = _conflicted(repo, "one", ["writer"])
    perf, run = waiting.performance_id, waiting.run_id
    _on_two_branches(repo, perf, _accept(repo), _discard(repo))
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
    assert _ends_said(read) == [("accepted", branch), ("discarded", "other")]
    assert all(end["file"].startswith(".troupe/events/") for end in read["ends"])
    assert "settledAt" not in read
    [notice] = [n for n in status.notices if n.code == "run.forked"]
    assert run in notice.problem
    assert f"accepted on {branch}" in notice.problem
    assert "discarded on other" in notice.problem
    assert "settling event" not in notice.fix
    assert notice.details is not None
    assert notice.details["performance"] == perf
    # Logs and diff read it alike.
    logged = Harness(repo).logs(run=run[:8]).run.to_data()["changes"]
    assert logged["state"] == "forked"
    assert _ends_said(logged) == _ends_said(read)
    shown = settle(Harness(repo), changes.diff, m.DiffRequest.from_data({"run": run}))
    assert shown.changes.to_data()["state"] == "forked"
    assert "src/a.txt" in shown.patch


@pytest.mark.parametrize("command", ["accept", "discard"])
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
    with pytest.raises(TroupeError) as refused:
        settle(Harness(repo), handler, request.from_data(data))
    assert refused.value.code == "performance.split"
    assert "settling event" not in f"{refused.value.problem} {refused.value.fix}"
    assert git_service(repo).recorder.max_notification_id() == before


ASK: dict[str, Any] = {
    "tool": "ask",
    "with": {
        "headline": "Go on to the breaker?",
        "synopsis": "writer wrote src/a.txt.",
        "answer": {"type": "yes-no"},
    },
}


def _answer(repo: Repo) -> Callable[[str], object]:
    """The performance's question answered yes: the flow goes on to its failing step."""
    from troupe.core.runs.answer import answer

    return lambda perf: settle(
        Harness(repo),
        answer,
        m.AnswerRequest.from_data({"run": perf, "reason": "go on", "value": "yes"}),
    )


def test_discarding_a_split_performance_settles_every_run_its_branches_left(repo: Repo) -> None:
    # Work left on two branches (spec: performances, "troupe picks none of what a split
    # performance's branches left"): the question answered on both, so both breakers failed with
    # work pending and both ended it failed. accept would pick one; discard settles both, and
    # records nothing on the performance, which each branch had ended.
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "breaker", INIT, write("src/b.txt", "broken\n"), FAIL)
    flow(made, "f", [{"actor": "writer"}, ASK, {"actor": "breaker"}])
    perf = run_flow(made, "f").performance_id
    _on_two_branches(repo, perf, _answer(repo), _answer(repo))
    summary = _summary(repo, perf)
    assert (summary.state, summary.outcome) == ("split", "split")
    assert [end.outcome for end in summary.ends or []] == ["failed", "failed"]
    left = [part.run for part in summary.open or []]
    assert len(left) == 2
    assert _refused(repo, "accept", perf).code == "performance.split"
    diffed = _refused(repo, "diff", perf)  # two runs hold work: diff picks neither
    assert all(f"troupe diff {run[:8]}" in diffed.fix for run in left)
    ends_before = _ends_of(perf, repo)
    discarded = settle(Harness(repo), changes.discard, m.DiscardRequest.from_data({"run": perf}))
    assert isinstance(discarded, m.DiscardResult)
    assert sorted(each.run for each in discarded.discarded or []) == sorted(left)
    assert all(each.worktree is not None for each in discarded.discarded or [])
    assert [_states(repo, perf)[run] for run in left] == ["discarded", "discarded"]
    assert not any(worktree_path(repo.path, run).exists() for run in left)
    assert _ends_of(perf, repo) == ends_before
    assert _refused(repo, "discard", perf).code == "performance.split"


def _asks_then_tests(repo: Repo) -> str:
    """writer, a question, then tester: performed to the question, which waits."""
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "from the writer\n"), OK)
    actor(made, "tester", INIT, write("src/c.txt", "from the tester\n"), OK)
    flow(made, "asks", [{"actor": "writer"}, ASK, {"actor": "tester"}])
    return run_flow(made, "asks").performance_id


def _answer_into_a_conflict(repo: Repo) -> Callable[[str], object]:
    """The question answered yes, while the person edits src/a.txt during tester's run: the
    landing of writer's and tester's work conflicts, waiting for director."""
    from troupe.core.runs.answer import answer

    def answered(perf: str) -> object:
        made = Recording(repo)
        made.on_running = lambda: (repo.path / "src" / "a.txt").write_bytes(b"mine\n")
        request = m.AnswerRequest.from_data({"run": perf, "reason": "go on", "value": "yes"})
        result = settle(made, answer, request)
        (repo.path / "src" / "a.txt").write_bytes(b"one\n")  # as committed, for the next branch
        return result

    return answered


def test_a_landing_conflicting_on_each_of_two_branches_is_discarded_rejected(repo: Repo) -> None:
    # Two steps waiting (spec: performances, "troupe picks none of what a split performance's
    # branches left"): each branch has its landing waiting for director; the performance has no
    # end. accept would settle one and leave the other.
    perf = _asks_then_tests(repo)
    # The question's run records each answer, so its stream forks; the performance's own records
    # nothing on either branch, as neither ended it.
    _on_two_branches(
        repo, perf, _answer_into_a_conflict(repo), _answer_into_a_conflict(repo), forks=False
    )
    summary = _summary(repo, perf)
    assert (summary.state, summary.outcome) == ("split", None)
    waiting = [part.run for part in summary.open or []]
    assert [part.state for part in summary.open or []] == ["conflicted", "conflicted"]
    assert Harness(repo).status().cues == []  # nobody can settle one alone
    assert _refused(repo, "accept", perf).code == "performance.split"
    settle(Harness(repo), changes.discard, m.DiscardRequest.from_data({"run": perf}))
    assert [_states(repo, perf)[run] for run in waiting] == ["discarded", "discarded"]
    assert not any(worktree_path(repo.path, run).exists() for run in waiting)
    assert len(_ends_of(perf, repo)) == 1
    assert _summary(repo, perf).outcome == "rejected"


def test_a_conflict_waiting_on_one_branch_beside_a_discard_on_another_is_split(
    repo: Repo,
) -> None:
    # A later step waiting on one branch (spec: performances, "Status shows what each branch of
    # a split performance left"): discarded at its question on one branch; on the other,
    # answered, its landing waits for director.
    perf = _asks_then_tests(repo)
    _on_two_branches(repo, perf, _discard(repo), _answer_into_a_conflict(repo), forks=False)
    summary = _summary(repo, perf)
    assert (summary.state, summary.outcome) == ("split", "rejected")
    [waiting] = [part.run for part in summary.open or []]
    assert [part.state for part in summary.open or []] == ["conflicted"]
    assert Harness(repo).status().cues == []
    assert _refused(repo, "accept", perf).code == "performance.split"
    settle(Harness(repo), changes.discard, m.DiscardRequest.from_data({"run": perf}))
    assert _states(repo, perf)[waiting] == "discarded"
    assert not worktree_path(repo.path, waiting).exists()
    assert len(_ends_of(perf, repo)) == 1  # an ended performance records nothing more
    after = _summary(repo, perf)
    assert (after.state, after.outcome, after.open) == ("split", "rejected", [])


def _losing_its_end() -> Callable[[Any], Any]:
    """A store wrapper that fails a runner's first event as a full disk would, and every run end
    after it: the carried-on step's perform stops with no end recorded, as if it died mid-run."""
    failed = {"yet": False}

    def wrap(store: Any) -> Any:  # noqa: ANN401
        original = store.record_with_lineages

        def record(events: Any, lineage: Any, **kwargs: Any) -> Any:  # noqa: ANN401
            for event in events:
                name = type(event).__qualname__
                if name == "Run.Reported" or (failed["yet"] and name == "Run.Ended"):
                    failed["yet"] = True
                    raise TroupeError(
                        "artifact.write-failed",
                        problem="No space left on device.",
                        fix="Free some.",
                    )
            return original(events, lineage, **kwargs)

        store.record_with_lineages = record
        return store

    return wrap


def _answer_into_an_unfinished_step(repo: Repo) -> Callable[[str], object]:
    """The question answered yes; tester's run then loses its end, and its lease, as a run
    another clone started and never finished does."""
    from troupe.core.runs.answer import answer
    from troupe.core.runs.backends import lease_dir

    def answered(perf: str) -> object:
        made = Harness(repo, store_wrapper=_losing_its_end())
        request = m.AnswerRequest.from_data({"run": perf, "reason": "go on", "value": "yes"})
        with pytest.raises(TroupeError):
            settle(made, answer, request)
        latest = _summary(repo, perf).runs[-1]
        shutil.rmtree(lease_dir(repo.path, latest))
        return None

    return answered


def test_discard_lets_a_split_performances_run_unfinished_elsewhere_through(repo: Repo) -> None:
    # Spec: performances, discard "SHALL let a run with no end through unless it's running here",
    # in a split (R5-3): answered on one branch, whose tester never ended and was started
    # elsewhere; discarded at its question on the other. Discard names it and settles it.
    perf = _asks_then_tests(repo)
    # The question's run forks (answered here, cancelled there); the performance's doesn't, as only
    # the discard ended it.
    _on_two_branches(repo, perf, _answer_into_an_unfinished_step(repo), _discard(repo), forks=False)
    summary = _summary(repo, perf)
    assert (summary.state, summary.outcome) == ("split", "rejected")
    assert [part.state for part in summary.open or []] == ["unfinished-elsewhere"]
    assert summary.settle == ["discard"]
    assert _refused(repo, "accept", perf).code == "performance.split"
    settle(Harness(repo), changes.discard, m.DiscardRequest.from_data({"run": perf}))
    after = _summary(repo, perf)
    assert (after.state, after.outcome, after.open) == ("split", "rejected", [])


def test_an_open_split_performance_outside_its_home_names_discard_there(repo: Repo) -> None:
    # Outside its home, a split performance says only discard works, and only there.
    from troupe.core.runs.backends import lease_dir

    perf = _asks_then_tests(repo)
    _on_two_branches(
        repo, perf, _answer_into_a_conflict(repo), _answer_into_a_conflict(repo), forks=False
    )
    # Its runs' leases make this clone its home: gone, it was performed elsewhere.
    state, _ = handling.read_state(git_service(repo), repo.path, perf)
    for view in state.runs:
        shutil.rmtree(lease_dir(repo.path, view.run_id), ignore_errors=True)
    error = _refused(repo, "accept", perf)
    assert error.code == "performance.elsewhere"
    assert f"troupe discard {perf[:8]} there" in error.fix
    assert "Answer it" not in error.fix
