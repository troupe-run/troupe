"""diff, accept and discard: what a person does with a worktree run's changes, end to end against
a real git theatre (spec: run-workspaces; worktree-stage design D6; account-for-every-worktree
design D5, D6).

The decisions and refusals around them run in process in unit/test_run_settling_unit.py, over a
theatre with no version control (#587's test layers); what git does with a diff is in
troupe-vcs-git's test_git_worktrees.py; schema checks are in unit/test_run_changes_unit.py."""

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from gitrepo import Repo
from run_changes_shared import call_discard
from run_workspaces_shared import configured, write
from runtesting import (
    ADA,
    ALLOW,
    INIT,
    OK,
    Harness,
    committed,
    theatre,
)
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.runs.changes import accept, diff
from troupe.core.workspaces import worktree_path

TESTS_ROOT = next(p for p in Path(__file__).resolve().parents if p.name == "tests")
"""This suite's tests directory, found by name so the file can sit at any depth under it."""

CHILD = TESTS_ROOT / "settle_child.py"


def call_diff(made: Harness, run: str) -> m.DiffResult:
    return asyncio.run(
        diff(m.DiffRequest(run=run), made.session(), made.send, backends=made.backends())
    )


def call_accept(made: Harness, run: str, **fields: Any) -> m.AcceptResult:  # noqa: ANN401
    return asyncio.run(
        accept(
            m.AcceptRequest.from_data({"run": run, **fields}),
            made.session(),
            made.send,
            backends=made.backends(),
        )
    )


def last_event(made: Harness, run_id: str) -> tuple[str, dict[str, Any]]:
    [*_, event] = made.stores[-1].history(UUID(run_id))
    return event.topic.split(":")[1], json.loads(event.state)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def changed_run(made: Harness) -> m.RunSummary:
    """A worktree run that modified src/a.txt and added out/hello.txt, with its changes pending.
    Its actor declares no effects, so the audit finds both changes outside the declaration and the
    run ends failed: it reaches no gate (spec: gates, "A worktree run that succeeds with changes
    passes a gate"), and accept and discard settle it. test_run_gates.py covers runs that do."""
    asked = configured(made, INIT, write("src/a.txt", "two\n"), write("out/hello.txt", "hi\n"), OK)
    run = made.perform(asked).run
    assert run.outcome == "failed"
    assert run.changes is not None
    assert run.changes.state == "pending"
    return run


# Requirement: A run's changes can be shown


# Requirement: Accepting applies the changes to the working tree, all or nothing


def test_a_clean_accept_shows_then_writes_the_changes_unstaged_and_records_who_and_when(
    repo: Repo,
) -> None:
    made = Harness(repo)
    run = changed_run(made)
    head = repo.git("rev-parse", "HEAD").strip()
    # The diff it shows is the artifact the run's end references, byte for byte, on HEAD.
    shown = call_diff(made, run.run_id[:8])
    assert shown.encoding == "utf-8"
    assert run.changes is not None
    assert run.changes.diff is not None
    stored = made.backends().artifact_store(made.session()).read(run.changes.diff)
    assert (shown.patch or "").encode("utf-8") == stored
    assert shown.base == head
    result = call_accept(made, run.run_id, reason="looks right")
    assert result.files == ["out/hello.txt", "src/a.txt"]
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "two\n"
    assert (repo.path / "out" / "hello.txt").read_text(encoding="utf-8") == "hi\n"
    assert repo.git("diff", "--cached", "--name-only") == ""
    assert repo.git("rev-parse", "HEAD").strip() == head
    assert not worktree_path(repo.path, run.run_id).exists()
    # Recorded as the person, through the cli, with the reason and no stage.
    topic, state = last_event(made, run.run_id)
    assert topic == "Run.ChangesAccepted"
    lineage = state["lineage"]
    assert lineage["actor"] == {"kind": "human", "id": "ada@example.com", "source": "env"}
    assert lineage["via"] == "cli"
    assert lineage["reason"] == "looks right"
    assert "stage" not in lineage
    assert state["diff"] == run.changes.diff
    assert state["files"] == ["out/hello.txt", "src/a.txt"]
    # Status shows when, and no worktree.
    [summary] = made.status(run=run.run_id).runs
    assert summary.changes is not None
    assert summary.changes.state == "accepted"
    assert summary.changes.settled_at is not None
    assert summary.changes.worktree is None


# Requirement: Discarding removes the worktree


def test_discarding_removes_the_worktree_and_leaves_the_theatre_as_it_was(repo: Repo) -> None:
    made = Harness(repo)
    run = changed_run(made)
    result = call_discard(made, run.run_id)
    assert result.worktree == f".troupe/local/worktrees/{run.run_id}"
    assert not worktree_path(repo.path, run.run_id).exists()
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "one\n"
    assert last_event(made, run.run_id)[0] == "Run.ChangesDiscarded"
    assert run.changes is not None
    assert run.changes.diff is not None
    assert made.backends().artifact_store(made.session()).contains(run.changes.diff)


# Requirement: Accepting and discarding are recorded, and final


def test_two_accepts_at_once_apply_the_diff_once_and_refuse_the_other(repo: Repo) -> None:
    made = Harness(repo)
    run = changed_run(made)
    env = json.dumps({**repo.env, **ADA, **ALLOW})
    children = [
        subprocess.Popen(
            [sys.executable, str(CHILD), str(repo.path), env, "accept", run.run_id],
            stdout=subprocess.PIPE,
            env={**repo.env, **ADA, **ALLOW},
        )
        for _ in range(2)
    ]
    outputs = sorted(child.communicate(timeout=120)[0].decode().strip() for child in children)
    assert outputs == ["OK", "run.changes-settled"]
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "two\n"
    topics = [
        e.topic.split(":")[1]
        for e in made.backends().event_store(made.session()).history(UUID(run.run_id))
    ]
    assert topics.count("Run.ChangesAccepted") == 1


def test_a_theatre_with_no_commit_is_untouched_by_a_diff_query(tmp_path: Path) -> None:
    made = Harness(theatre(tmp_path))
    with pytest.raises(TroupeError) as caught:
        call_diff(made, "0f8fad5b")
    assert caught.value.code == "run.not-found"


# Requirement: Diff, accept and discard are protocol calls


def test_an_accept_request_that_names_a_diff_is_refused_naming_the_field(repo: Repo) -> None:
    from troupe.core.client.dispatch import call

    made = Harness(repo)
    with pytest.raises(TroupeError) as caught:
        asyncio.run(call("accept", {"run": "0f8fad5b", "diff": "x"}, made.session()))
    assert caught.value.code == "client.invalid-request"
    assert "'diff'" in caught.value.problem
