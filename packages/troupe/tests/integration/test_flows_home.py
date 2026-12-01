"""A performance answered and settled only in its home (spec: flows, performances; owner
decision 7 on #124, 2026-11-29). Nothing ends it from elsewhere: a clone that's gone leaves it
unfinished elsewhere, a known gap (owner, 2026-11-30; troupe#571), and only its home records its
end, so its stream never forks; one that has anyway is refused, never settled."""

import shutil
from pathlib import Path
from typing import Any, Literal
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
from troupe.core.runs.performance import Performance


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


def _ended_by_hand(made: Harness, performance: str, outcome: Literal["failed", "rejected"]) -> None:
    """An end recorded straight into the store, not by any command troupe has: how a fork of a
    performance's stream could still arise (a hand-made or foreign event)."""
    store = made.backends().event_store(made.session())
    loaded = store.load(UUID(performance))
    assert isinstance(loaded, Performance)
    loaded.end(outcome)
    command = store.command(via="cli", reason="by hand").in_performance(performance)
    store.record_with_lineages(list(loaded.collect_events()), [command.lineage()])


def _forked(repo: Repo) -> str:
    made = Harness(repo)
    perf = _waiting(made).performance_id
    repo.commit_all("the flow waits")
    branch = repo.git("branch", "--show-current").strip()
    repo.git("branch", "other")
    _ended_by_hand(Harness(repo), perf, "failed")
    repo.commit_all("one end")
    repo.git("switch", "-q", "other")
    _ended_by_hand(Harness(repo), perf, "rejected")
    repo.commit_all("another end")
    repo.git("switch", "-q", branch)
    repo.git("merge", "-q", "--no-edit", "other")
    assert UUID(perf) in git_service(repo).forks()
    return perf


def test_a_forked_performance_is_refused_never_settled(repo: Repo) -> None:
    perf = _forked(repo)
    store = git_service(repo)
    with pytest.raises(TroupeError) as read:
        queries.read_performances(store)
    assert read.value.code == "events.stream-forked"
    with pytest.raises(TroupeError) as folded:
        handling.read_state(store, repo.path, perf)
    assert folded.value.code == "events.stream-forked"
    with pytest.raises(TroupeError) as discarded:
        settle(Harness(repo), changes.discard, m.DiscardRequest.from_data({"run": perf}))
    assert discarded.value.code == "events.stream-forked"
    assert UUID(perf) in git_service(repo).forks()  # nothing was recorded to settle it
