"""Flows whose worktrees can't be removed: a later run's when a flow is settled, and a step's
once the next is built on it (spec: flows, "A stopped flow stops whole")."""

import os
import stat
import sys
from pathlib import Path
from typing import Any

import pytest

from flowtesting import actor, events, flow, run_flow, runs_of, settle, three_steps
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.runs import changes, gate
from troupe.core.workspaces import worktree_path


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


# Requirement: a later run's worktree that can't be removed (#553 deep review pass 4, P4-2)


def _three_with_noop_failing_removal(made_repo: Repo) -> tuple[Harness, str, dict[str, str]]:
    """writer, a middle step that changes nothing, a third that can't start; then the middle
    step's worktree can't be removed (the run id goes into the returned dict to arm it)."""
    armed: dict[str, str] = {}
    adds = {"n": 0}

    def wrap(store: Any) -> Any:  # noqa: ANN401
        inner = store.vcs

        def add_worktree(*args: Any) -> Any:  # noqa: ANN401
            adds["n"] += 1
            if adds["n"] > 2:
                raise TroupeError(
                    "vcs.failed",
                    problem="git worktree add failed",
                    fix="f",
                    details={"command": "git worktree add", "exitStatus": 128},
                )
            return inner.add_worktree(*args)

        def remove_worktree(path: Path) -> Any:  # noqa: ANN401
            if armed.get("run") == path.name:
                raise TroupeError(
                    "vcs.failed",
                    problem="git worktree remove failed: a file is in use",
                    fix="f",
                    details={"command": "git worktree remove", "exitStatus": 1},
                )
            return inner.remove_worktree(path)

        class _Vcs:
            def __getattr__(self, name: str) -> Any:  # noqa: ANN401
                return {"add_worktree": add_worktree, "remove_worktree": remove_worktree}.get(
                    name, getattr(inner, name)
                )

        store.vcs = _Vcs()
        return store

    made = Harness(made_repo, store_wrapper=wrap)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "middle", INIT, OK)
    actor(made, "tester", INIT, OK)
    flow(made, "f", [{"actor": "writer"}, {"actor": "middle"}, {"actor": "tester"}])
    with pytest.raises(TroupeError):
        run_flow(made, "f")
    performance = next(
        u["performanceId"] for u in made.updates if u.get("kind") == "performance-started"
    )
    return made, performance, armed


def test_a_discard_that_cant_remove_a_later_worktree_records_nothing(repo: Repo) -> None:
    made, performance, armed = _three_with_noop_failing_removal(repo)
    first, middle, third = runs_of(made, performance)
    assert worktree_path(repo.path, middle).exists()
    armed["run"] = middle
    with pytest.raises(TroupeError):
        settle(made, changes.discard, m.DiscardRequest.from_data({"run": performance}))
    # Nothing recorded, so a retry can settle it.
    assert [t for t, _ in events(made, first)][-1] == "Run.ChangesApproved"
    assert [t for t, _ in events(made, middle)][-1] == "Run.Ended"
    armed.clear()
    settle(made, changes.discard, m.DiscardRequest.from_data({"run": performance}))
    for run_id in (first, middle, third):
        assert not worktree_path(repo.path, run_id).exists()


def test_an_accept_that_cant_remove_a_later_worktree_says_so_and_succeeds(repo: Repo) -> None:
    made, performance, armed = _three_with_noop_failing_removal(repo)
    _, middle, _ = runs_of(made, performance)
    armed["run"] = middle
    made.updates.clear()
    result = settle(made, changes.accept, m.AcceptRequest.from_data({"run": performance}))
    assert result.files == ["src/a.txt"]
    notices = [u["notice"] for u in made.updates if u.get("kind") == "notice"]
    assert [n["code"] for n in notices] == ["workspace.not-removed"]
    assert middle in notices[0]["problem"]
    assert [t for t, _ in events(made, middle)][-1] == "Run.ChangesDiscarded"


# Requirement: a step's worktree that can't be removed once the next is built on it (#553 deep
# review pass 9, N9-2)


def _first_removal_fails(made_repo: Repo) -> tuple[Harness, dict[str, int]]:
    """A harness whose VCS fails the first worktree removal it's asked for, as a file still in
    use does on Windows."""
    tries = {"n": 0}

    def wrap(store: Any) -> Any:  # noqa: ANN401
        inner = store.vcs

        def remove_worktree(path: Path) -> Any:  # noqa: ANN401
            tries["n"] += 1
            if tries["n"] == 1:
                raise TroupeError(
                    "vcs.failed",
                    problem="git worktree remove failed: a file is in use",
                    fix="f",
                    details={"command": "git worktree remove", "exitStatus": 1},
                )
            return inner.remove_worktree(path)

        class _Vcs:
            def __getattr__(self, name: str) -> Any:  # noqa: ANN401
                return remove_worktree if name == "remove_worktree" else getattr(inner, name)

        store.vcs = _Vcs()
        return store

    return Harness(made_repo, store_wrapper=wrap), tries


def test_a_step_whose_worktree_cant_be_removed_lets_the_flow_go_on_and_land(repo: Repo) -> None:
    made, _ = _first_removal_fails(repo)
    three_steps(made)
    last = run_flow(made, "review")
    first, second, third = runs_of(made, last.performance_id)
    assert last.changes is not None
    assert last.changes.state == "accepted"
    notices = [u["notice"] for u in made.updates if u.get("kind") == "notice"]
    assert [n["code"] for n in notices] == ["workspace.not-removed"]
    assert first in notices[0]["problem"]
    assert "went on" in notices[0]["problem"]
    # The last gate's settle removed every worktree the flow made.
    for run_id in (first, second, third):
        assert not worktree_path(repo.path, run_id).exists()


def test_rejecting_a_flow_removes_a_worktree_an_earlier_step_left(repo: Repo) -> None:
    made, _ = _first_removal_fails(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK)
    flow(made, "f", [{"actor": "writer"}, {"actor": "reviewer", "approvers": ["director"]}])
    waiting = run_flow(made, "f")
    first, second = runs_of(made, waiting.performance_id)
    assert worktree_path(repo.path, first).exists()  # its removal failed
    request = m.RejectRequest.from_data({"run": waiting.performance_id, "reason": "no"})
    settle(made, gate.reject, request)
    for run_id in (first, second):
        assert not worktree_path(repo.path, run_id).exists()


@pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0,
    reason="a read-only directory stands in for a file in use, which only POSIX non-root keeps",
)
def test_a_worktree_still_stuck_when_the_flow_ends_is_named_not_raised(repo: Repo) -> None:
    # git unregisters a worktree it fails to delete, so the settle that ends the flow retries
    # one with the directory alone; a failure there is a notice too, not a raw OSError (#553
    # deep review pass 10, P10-1).
    stuck: list[Path] = []

    def wrap(store: Any) -> Any:  # noqa: ANN401
        inner = store.vcs

        def remove_worktree(path: Path) -> Any:  # noqa: ANN401
            if not stuck:
                held = path / "held"
                held.mkdir()
                (held / "f").write_bytes(b"in use")
                held.chmod(stat.S_IREAD | stat.S_IEXEC)
                stuck.append(held)
            return inner.remove_worktree(path)

        class _Vcs:
            def __getattr__(self, name: str) -> Any:  # noqa: ANN401
                return remove_worktree if name == "remove_worktree" else getattr(inner, name)

        store.vcs = _Vcs()
        return store

    made = Harness(repo, store_wrapper=wrap)
    three_steps(made)
    try:
        last = run_flow(made, "review")
    finally:
        for held in stuck:
            held.chmod(stat.S_IRWXU)
    assert last.changes is not None
    assert last.changes.state == "accepted"
    first, second, third = runs_of(made, last.performance_id)
    notices = [u["notice"] for u in made.updates if u.get("kind") == "notice"]
    assert [n["code"] for n in notices] == ["workspace.not-removed"] * 2
    assert all(first in n["problem"] for n in notices)
    for run_id in (second, third):
        assert not worktree_path(repo.path, run_id).exists()
