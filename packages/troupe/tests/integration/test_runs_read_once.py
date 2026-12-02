"""A settling or answering command reads the runs once before its locks, and once more inside them
(spec: vcs, "A command asks git each question once"; git-once-per-command design D2).

Reading the runs is a store read, not a git command while the branch token is unchanged, so the
git-call count can't see a repeat of it: these count the reads themselves."""

import asyncio
import contextlib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from gitrepo import Repo
from run_changes_shared import call_discard
from run_workspaces_shared import configured, write
from runtesting import INIT, OK, Harness, committed
from troupe.core.client import messages as m
from troupe.core.runs import carry_on, changes, gate, handling
from troupe.core.runs.queries import read_runs

EVERYWHERE = {"write": ["**"]}


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Each read of the runs the handlers make, named by whether a settle lock was held."""
    seen: list[str] = []
    held = {"n": 0}
    settle_lock = handling._settle_lock

    def counted(store: Any) -> Any:  # noqa: ANN401
        seen.append("inside" if held["n"] else "outside")
        return read_runs(store)

    def lock(theatre: Path) -> Callable[..., Any]:
        take = settle_lock(theatre)

        def taken(*args: Any) -> Any:  # noqa: ANN401
            @contextlib.contextmanager
            def holding() -> Iterator[None]:
                with take(*args):
                    held["n"] += 1
                    try:
                        yield
                    finally:
                        held["n"] -= 1

            return holding()

        return taken

    monkeypatch.setattr(handling, "read_runs", counted)
    monkeypatch.setattr(handling, "_settle_lock", lock)
    return seen


def _call(made: Harness, handler: Any, request: Any) -> Any:  # noqa: ANN401
    return asyncio.run(handler(request, made.session(), made.send, backends=made.backends()))


def _at_gate(repo: Repo) -> tuple[Harness, str]:
    made = Harness(repo)
    asked = configured(made, INIT, write("src/a.txt", "two\n"), OK, effects=EVERYWHERE)
    asked["approvers"] = ["director"]
    made.configure(asked)
    repo.commit_all("approvers")
    return made, made.perform(asked).run.run_id


def _pending(repo: Repo) -> tuple[Harness, str]:
    """A run whose audit failed, so its changes reach no gate and wait for accept or discard."""
    made = Harness(repo)
    asked = configured(made, INIT, write("src/a.txt", "two\n"), OK)
    return made, made.perform(asked).run.run_id


def test_approve_reads_the_runs_once_outside_its_locks(repo: Repo, reads: list[str]) -> None:
    made, run = _at_gate(repo)
    reads.clear()
    _call(made, carry_on.approve, m.ApproveRequest.from_data({"run": run}))
    assert reads == ["outside", "inside"]


def test_reject_reads_the_runs_once_outside_its_locks(repo: Repo, reads: list[str]) -> None:
    made, run = _at_gate(repo)
    reads.clear()
    _call(made, gate.reject, m.RejectRequest.from_data({"run": run}))
    assert reads == ["outside", "inside"]


def test_accept_reads_the_runs_once_outside_its_locks(repo: Repo, reads: list[str]) -> None:
    made, run = _pending(repo)
    reads.clear()
    _call(made, changes.accept, m.AcceptRequest.from_data({"run": run}))
    assert reads == ["outside", "inside"]


def test_discard_reads_the_runs_once_outside_its_locks(repo: Repo, reads: list[str]) -> None:
    made, run = _pending(repo)
    reads.clear()
    call_discard(made, run)
    assert reads == ["outside", "inside"]


def test_diff_reads_the_runs_once(repo: Repo, reads: list[str]) -> None:
    made, run = _pending(repo)
    reads.clear()
    handling.diff(m.DiffRequest.from_data({"run": run}), made.session(), made.backends())
    assert reads == ["outside"]
