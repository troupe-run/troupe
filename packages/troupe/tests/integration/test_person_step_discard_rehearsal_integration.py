"""A rehearsed discard at a person's step says what the discard would do with each person's step's
branch, by the check the discard makes: run first, then the discard itself on the same state,
the two say the same, for a branch deleted and for each way one is kept, and for the first
visit's branch the sweep reaches (spec: person-steps, "A person step's branch is cleaned up when
its changes settle"; person-steps design D5; coordinator decision, 2026-12-26: A)."""

import dataclasses
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from client_schemas import check
from configrecording import record_change
from flowtesting import ADA, actor, events, run_flow, runs_of, settle
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.runs.changes import discard
from troupe.core.runs.done import done

SAM_ENV = {"TROUPE_ACTOR": "human:sam@example.com"}
NOW = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)


class _Clocked(Harness):
    """A harness whose sessions read ``now``."""

    now: datetime = NOW

    def session(self) -> Session:
        return dataclasses.replace(super().session(), clock=lambda: self.now)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    made = committed(tmp_path)
    made.git("config", "user.name", "Ada")
    made.git("config", "user.email", "ada@example.com")
    return made


def _publish(repo: Repo, write_visits: int | None = None, **review: Any) -> _Clocked:  # noqa: ANN401
    """``write`` by ``writer`` goes on to ``review``, sam's as ``editor``, whose ``approve`` lands
    and whose ``amend`` sends the work back to ``write``, which may run ``write_visits`` times."""
    made = _Clocked(repo)
    actor(made, "writer", INIT, write("post.md", "# post\n"), OK)
    store = git_service(made.repo, env={**ADA, **made.env})
    flow = {
        "start": "write",
        "steps": {
            "write": {"performer": "writer", "next": "review"}
            | ({"visits": write_visits} if write_visits is not None else {}),
            "review": {"performer": "editor", "next": {"approve": "land", "amend": "write"}}
            | review,
        },
    }
    record_change(
        store,
        [
            (["roles"], {"editor": {"description": "Edits drafts"}}),
            (["people", "sam"], {"emails": ["sam@example.com"], "roles": ["editor"]}),
            (["flows", "publish"], flow),
        ],
    )
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("config")
    return made


def _found(made: Harness, stream: str, topic: str) -> dict[str, Any]:
    [found] = [data for name, data in events(made, stream) if name == topic]
    return found


def _worktree(made: Harness, run: str) -> Path:
    return made.repo.path / str(_found(made, run, "Run.Started")["workspace"]["path"])


def _commit(repo: Repo, worktree: Path, name: str, text: str) -> None:
    (worktree / name).write_text(text, "utf-8")
    repo.git("-C", str(worktree), "add", "-A", "--", name)
    repo.git("-C", str(worktree), "commit", "-q", "-m", f"edit {name}")


def _done(made: Harness, performance: str, **given: Any) -> Any:  # noqa: ANN401
    return settle(made, done, m.DoneRequest.from_data({"run": performance, **given}))


def _branches(repo: Repo) -> list[str]:
    listed = repo.git("for-each-ref", "--format=%(refname:short)", "refs/heads/troupe/")
    return sorted(listed.split())


def _waiting(repo: Repo) -> tuple[_Clocked, str, Path]:
    """publish waiting at review's first visit, as sam: the harness, the performance, the
    worktree."""
    made = _publish(repo)
    performance = run_flow(made, "publish").performance_id
    _, review = runs_of(made, performance)
    made.env = {**made.env, **SAM_ENV}
    return made, performance, _worktree(made, review)


def _rehearsed_then_discarded(made: Harness, performance: str) -> tuple[Any, Any]:
    branches = _branches(made.repo)
    request = {"run": performance}
    rehearsed = settle(made, discard, m.DiscardRequest.from_data(request | {"rehearse": True}))
    check(rehearsed.to_data(), "discard-result.schema.json")
    assert rehearsed.rehearsed
    assert _branches(made.repo) == branches  # the rehearsal deleted nothing
    real = settle(made, discard, m.DiscardRequest.from_data(request))
    check(real.to_data(), "discard-result.schema.json")
    return rehearsed, real


def test_a_branch_the_discard_deletes_is_one_its_rehearsal_would(repo: Repo) -> None:
    made, performance, _ = _waiting(repo)
    rehearsed, real = _rehearsed_then_discarded(made, performance)
    branch = f"troupe/{performance}/review-1"
    assert real.branches == [m.DiscardedBranch(name=branch, deleted=True)]
    assert rehearsed.branches == real.branches
    assert _branches(repo) == []


def _kept_said(made: Harness) -> str:
    [kept] = [
        u["notice"]
        for u in made.updates
        if u.get("kind") == "notice" and u["notice"]["code"] == "step.branch-kept"
    ]
    return str(kept["problem"])


def test_a_branch_that_moved_on_is_kept_as_its_rehearsal_said(repo: Repo) -> None:
    made, performance, worktree = _waiting(repo)
    _commit(repo, worktree, "post.md", "# post\n\nUnfinished.\n")
    rehearsed, real = _rehearsed_then_discarded(made, performance)
    [branch] = real.branches
    assert (branch.deleted, branch.reason is not None) == (False, True)
    assert "has moved on since the step was done" in branch.reason
    assert rehearsed.branches == real.branches
    assert branch.reason in _kept_said(made)
    assert _branches(repo) == [f"troupe/{performance}/review-1"]


def test_a_branch_checked_out_elsewhere_is_kept_as_its_rehearsal_said(repo: Repo) -> None:
    made, performance, _ = _waiting(repo)
    name = f"troupe/{performance}/review-1"
    other = repo.path.parent / "elsewhere"
    # git checks a branch out once: --force puts it in a second worktree beside troupe's.
    repo.git("worktree", "add", "--quiet", "--force", str(other), name)
    rehearsed, real = _rehearsed_then_discarded(made, performance)
    [branch] = real.branches
    assert branch.deleted is False
    assert branch.reason == f"it's checked out in {other.resolve()}"
    assert rehearsed.branches == real.branches
    assert branch.reason in _kept_said(made)


def test_the_first_visits_branch_the_sweep_reaches_is_in_the_rehearsal(repo: Repo) -> None:
    made, performance, worktree = _waiting(repo)
    _commit(repo, worktree, "notes.md", "Shorten the intro.\n")
    _done(made, performance, exit="amend", commit=f"troupe/{performance}/review-1", message="Long")
    rehearsed, real = _rehearsed_then_discarded(made, performance)
    assert sorted((branch.name, branch.deleted) for branch in real.branches or []) == [
        (f"troupe/{performance}/review-{visit}", True) for visit in (1, 2)
    ]
    assert rehearsed.branches == real.branches
    assert _branches(repo) == []
