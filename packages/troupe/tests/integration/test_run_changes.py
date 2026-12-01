"""diff, accept and discard: what a person does with a worktree run's changes (spec:
run-workspaces; worktree-stage design D6; account-for-every-worktree design D5, D6).

Its tests that stay in their own process are in unit/test_run_changes_unit.py."""

import asyncio
import base64
import json
import subprocess
import sys
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from gitrepo import Repo
from run_changes_shared import call_discard
from run_workspaces_shared import Recording, configured, write
from runtesting import (
    ADA,
    ALLOW,
    INIT,
    OK,
    PERFORMANCE,
    Harness,
    committed,
    ensure_performance,
    request,
    script,
    theatre,
)
from storetesting import git_service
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


def test_the_diff_is_the_artifact_the_runs_end_references_byte_for_byte(repo: Repo) -> None:
    made = Harness(repo)
    run = changed_run(made)
    shown = call_diff(made, run.run_id[:8])
    assert shown.encoding == "utf-8"
    assert run.changes is not None
    assert run.changes.diff is not None
    stored = made.backends().artifact_store(made.session()).read(run.changes.diff)
    assert (shown.patch or "").encode("utf-8") == stored
    assert shown.base == repo.git("rev-parse", "HEAD").strip()


def test_a_diff_that_isnt_utf_8_is_returned_as_base64_of_its_bytes(repo: Repo) -> None:
    made = Recording(repo)
    asked = configured(made, INIT, OK)
    # Latin-1 bytes written into the worktree while the run goes, as an actor's tool might.
    made.on_running = lambda: (
        worktree_path(repo.path, made.updates[-1]["runId"]) / "menu.txt"
    ).write_bytes(b"caf\xe9\n")
    run = made.perform(asked).run
    shown = call_diff(made, run.run_id)
    assert shown.encoding == "base64"
    assert run.changes is not None
    assert run.changes.diff is not None
    stored = made.backends().artifact_store(made.session()).read(run.changes.diff)
    assert b"caf\xe9" in stored
    assert base64.b64decode(shown.patch or "") == stored


def test_a_run_that_changed_nothing_has_no_diff_and_state_none(repo: Repo) -> None:
    made = Harness(repo)
    run = made.perform(configured(made, INIT, OK)).run
    shown = call_diff(made, run.run_id)
    assert shown.patch is None
    assert shown.changes.state == "none"


def test_a_run_in_the_theatre_has_no_diff_to_show(repo: Repo) -> None:
    made = Harness(repo)
    run = made.perform(request(script(INIT, OK))).run
    with pytest.raises(TroupeError) as caught:
        call_diff(made, run.run_id)
    assert caught.value.code == "run.not-a-worktree"


def test_a_run_with_no_end_pulled_from_another_clone_is_refused_as_elsewhere(repo: Repo) -> None:
    made = Harness(repo)
    asked = configured(made, INIT, OK)
    run = made.perform(asked).run
    store = made.stores[-1]
    # A run whose end isn't recorded, started in another clone: this clone has no lease for it.
    from troupe.core.runs.aggregate import Run

    other = Run(
        run_id="0f8fad5b-d9cb-469f-a165-70867728950e",
        actor="tester",
        runner_requested="scripted",
        stage=json.loads(store.history(UUID(run.run_id))[0].state)["stage"],
        effect_check={"kind": "none"},
        direction="sha256:" + "a" * 64,
        config=json.loads(store.history(UUID(run.run_id))[0].state)["config"],
        workspace={
            **json.loads(store.history(UUID(run.run_id))[0].state)["workspace"],
            "path": ".troupe/local/worktrees/0f8fad5b-d9cb-469f-a165-70867728950e",
        },
        on_context_full={"value": "fail", "source": "default"},
        step=1,
        approvers={"value": ["troupe", "director"], "source": "default"},
    )
    from troupe.core.runs.performance import Performance

    performance = Performance(
        performance_id=PERFORMANCE,
        performed={"kind": "actor", "name": "tester"},
        steps=[{"actor": "tester"}],
        direction="sha256:" + "a" * 64,
        config=json.loads(store.history(UUID(run.run_id))[0].state)["config"],
    )
    store.command(via="cli", performance=PERFORMANCE).record(
        [*performance.collect_events(), *other.collect_events()]
    )
    with pytest.raises(TroupeError) as caught:
        call_diff(made, other.run_id)
    # Its lease isn't here: it was performed in another clone, which alone answers or settles
    # it (#553, owner decision 7, strict).
    assert caught.value.code == "performance.elsewhere"


def test_a_run_whose_performances_start_is_missing_is_refused_not_guessed(repo: Repo) -> None:
    # Its performance's start isn't in the store (an event file not pulled): what it performed,
    # and how many steps it has, can't be known, so it's refused rather than read as one step
    # (owner: a missing input is an error, never a fall-through).
    made = Harness(repo)
    asked = configured(made, INIT, OK)
    run = made.perform(asked).run
    store = made.stores[-1]
    from troupe.core.runs.aggregate import Run

    started = json.loads(store.history(UUID(run.run_id))[0].state)
    orphan = Run(
        run_id="1f8fad5b-d9cb-469f-a165-70867728950f",
        actor="tester",
        runner_requested="scripted",
        stage=started["stage"],
        effect_check={"kind": "none"},
        direction="sha256:" + "a" * 64,
        config=started["config"],
        workspace={**started["workspace"], "path": ".troupe/local/worktrees/orphan"},
        on_context_full={"value": "fail", "source": "default"},
        step=1,
        approvers={"value": ["troupe", "director"], "source": "default"},
    )
    # Its start is recorded first, as perform records it, then its file goes (not pulled).
    events = repo.path / ".troupe" / "events"
    before = set(events.glob("*.jsonl"))
    ensure_performance(git_service(repo))
    [start_file] = set(events.glob("*.jsonl")) - before
    git_service(repo).command(via="cli", performance=PERFORMANCE).record(orphan.collect_events())
    start_file.unlink()
    with pytest.raises(TroupeError) as caught:
        call_diff(made, orphan.run_id)
    assert caught.value.code == "performance.out-of-sequence"
    assert caught.value.details == {"performance": PERFORMANCE}


def test_status_lists_everything_else_beside_a_cued_run_whose_performances_start_is_missing(
    repo: Repo,
) -> None:
    # GitHub's review of 2c2d2bf1: a run waiting at its gate whose performance's start isn't
    # here (an event file not pulled) has a cue no one can answer here; status lists the rest.
    from runtesting import outcome
    from troupe.core.runs.aggregate import Run

    made = Harness(repo)
    asked = configured(
        made,
        INIT,
        write("src/a.txt", "two\n"),
        OK,
        effects={"write": ["**"]},
        approvers=["director"],
    )
    other = made.perform(asked).run
    store = made.stores[-1]
    history = [json.loads(event.state) for event in store.history(UUID(other.run_id))]
    started = history[0]
    (ended,) = [state for state in history if "changes" in state and "outcome" in state]
    (cued,) = [state for state in history if "brief" in state]
    orphan = Run(
        run_id="2f8fad5b-d9cb-469f-a165-70867728950f",
        actor=started["actor"],
        runner_requested="scripted",
        stage=started["stage"],
        effect_check={"kind": "none"},
        direction="sha256:" + "a" * 64,
        config=started["config"],
        workspace={**started["workspace"], "path": ".troupe/local/worktrees/orphan"},
        on_context_full={"value": "fail", "source": "default"},
        step=1,
        approvers={"value": ["director"], "source": "actor"},
    )
    orphan.end(outcome("succeeded"), None, ended["changes"])
    orphan.raise_cue(cued["role"], cued["brief"])
    events = repo.path / ".troupe" / "events"
    before = set(events.glob("*.jsonl"))
    ensure_performance(git_service(repo))
    [start_file] = set(events.glob("*.jsonl")) - before
    git_service(repo).command(via="cli", performance=PERFORMANCE).record(orphan.collect_events())
    start_file.unlink()
    result = made.status()
    assert other.performance_id in [p.performance_id for p in result.performances or []]
    assert [cue.run for cue in result.cues or []] == [other.run_id]


# Requirement: Accepting applies the changes to the working tree, all or nothing


def test_a_clean_accept_writes_the_changes_unstaged_and_removes_the_worktree(repo: Repo) -> None:
    made = Harness(repo)
    run = changed_run(made)
    head = repo.git("rev-parse", "HEAD").strip()
    result = call_accept(made, run.run_id)
    assert result.files == ["out/hello.txt", "src/a.txt"]
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "two\n"
    assert (repo.path / "out" / "hello.txt").read_text(encoding="utf-8") == "hi\n"
    assert repo.git("diff", "--cached", "--name-only") == ""
    assert repo.git("rev-parse", "HEAD").strip() == head
    assert not worktree_path(repo.path, run.run_id).exists()


def test_an_accept_that_conflicts_changes_nothing_and_keeps_the_worktree(repo: Repo) -> None:
    made = Harness(repo)
    run = changed_run(made)
    repo.write("src/a.txt", "the person's own edit\n")
    with pytest.raises(TroupeError) as caught:
        call_accept(made, run.run_id)
    error = caught.value
    assert error.code == "run.changes-conflict"
    assert error.details["files"] == ["src/a.txt"]
    assert run.changes is not None
    assert error.details["diff"] == run.changes.diff
    assert error.details["worktree"] == f".troupe/local/worktrees/{run.run_id}"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "the person's own edit\n"
    assert not (repo.path / "out" / "hello.txt").exists()
    assert worktree_path(repo.path, run.run_id).is_dir()
    assert last_event(made, run.run_id)[0] == "Run.Ended"


def test_a_rehearsed_accept_names_the_files_and_changes_nothing(repo: Repo) -> None:
    made = Harness(repo)
    run = changed_run(made)
    result = call_accept(made, run.run_id, rehearse=True)
    assert result.rehearsed is True
    assert result.files == ["out/hello.txt", "src/a.txt"]
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "one\n"
    assert last_event(made, run.run_id)[0] == "Run.Ended"


def test_a_rehearsed_accept_that_would_conflict_is_refused_naming_the_files(repo: Repo) -> None:
    made = Harness(repo)
    run = changed_run(made)
    repo.write("src/a.txt", "mine\n")
    with pytest.raises(TroupeError) as caught:
        call_accept(made, run.run_id, rehearse=True)
    assert caught.value.code == "run.changes-conflict"
    assert last_event(made, run.run_id)[0] == "Run.Ended"


def test_accepting_a_run_that_changed_nothing_is_refused_as_no_changes(repo: Repo) -> None:
    made = Harness(repo)
    run = made.perform(configured(made, INIT, OK)).run
    with pytest.raises(TroupeError) as caught:
        call_accept(made, run.run_id)
    assert caught.value.code == "run.no-changes"


def test_accepting_uncaptured_changes_is_refused_naming_the_worktree(repo: Repo) -> None:
    from run_workspaces_shared import _replacing, _vcs_failed

    made = Harness(repo, store_wrapper=_replacing("capture", _vcs_failed))
    run = made.perform(configured(made, INIT, write("a.txt", "a\n"), OK)).run
    made.store_wrapper = None
    with pytest.raises(TroupeError) as caught:
        call_accept(made, run.run_id)
    assert caught.value.code == "run.changes-uncaptured"
    assert caught.value.details["worktree"] == f".troupe/local/worktrees/{run.run_id}"
    assert caught.value.details["error"]["code"] == "vcs.failed"


def test_accepting_a_run_in_another_clone_whose_diff_isnt_here_is_refused(repo: Repo) -> None:
    made = Harness(repo)
    run = changed_run(made)
    store = made.backends().artifact_store(made.session())
    assert run.changes is not None
    assert run.changes.diff is not None
    stored = repo.path / ".troupe" / "local" / "artifacts"
    for path in stored.rglob("*"):
        if path.is_file() and run.changes.diff.removeprefix("sha256:") in path.name:
            path.unlink()
    assert not store.contains(run.changes.diff)
    with pytest.raises(TroupeError) as caught:
        call_accept(made, run.run_id)
    assert caught.value.code == "artifact.missing"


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


def test_a_rehearsed_discard_names_the_worktree_and_removes_nothing(repo: Repo) -> None:
    made = Harness(repo)
    run = changed_run(made)
    result = call_discard(made, run.run_id, rehearse=True)
    assert result.rehearsed is True
    assert worktree_path(repo.path, run.run_id).is_dir()
    assert last_event(made, run.run_id)[0] == "Run.Ended"


def test_discarding_an_interrupted_run_removes_its_worktree_and_records_the_discard(
    repo: Repo,
) -> None:
    made = Harness(repo)
    run = made.perform(configured(made, INIT, write("a.txt", "a\n"), OK)).run
    store = made.stores[-1]
    # Take the end away, as if perform had been killed before recording it: its lease is free.
    from run_workspaces_shared import history

    started = history(made, run.run_id)[0]
    from troupe.core.runs.aggregate import Run

    other_id = "0f8fad5b-d9cb-469f-a165-70867728950e"
    interrupted = Run(
        run_id=other_id,
        actor="tester",
        runner_requested="scripted",
        stage=started["stage"],
        effect_check={"kind": "none"},
        direction="sha256:" + "a" * 64,
        config=started["config"],
        workspace={**started["workspace"], "path": f".troupe/local/worktrees/{other_id}"},
        on_context_full={"value": "fail", "source": "default"},
        step=1,
        approvers={"value": ["troupe", "director"], "source": "default"},
    )
    from troupe.core.runs.performance import Performance

    performance = Performance(
        performance_id=PERFORMANCE,
        performed={"kind": "actor", "name": "tester"},
        steps=[{"actor": "tester"}],
        direction="sha256:" + "a" * 64,
        config=started["config"],
    )
    store.command(via="cli", performance=PERFORMANCE).record(
        [*performance.collect_events(), *interrupted.collect_events()]
    )
    lease = repo.path / ".troupe" / "local" / "runs" / other_id
    lease.mkdir(parents=True)  # a free lease, with the pid perform wrote here before the start
    (lease / "perform.pid").write_bytes(b"1\nended\n")
    worktree = worktree_path(repo.path, other_id)
    store.vcs.add_worktree(worktree, started["workspace"]["base"])
    call_discard(made, other_id)
    assert not worktree.exists()
    assert last_event(made, other_id)[0] == "Run.ChangesDiscarded"
    # Nothing more will happen in its performance, which its perform left open: the discard ends
    # it (spec: performances, "Settling a run ends a performance its perform left open").
    [*_, ended] = store.history(UUID(PERFORMANCE))
    assert json.loads(ended.state)["outcome"] == "rejected"


def test_discarding_a_run_that_couldnt_start_removes_the_worktree_it_left(repo: Repo) -> None:
    from run_workspaces_shared import _replacing, _vcs_failed

    made = Harness(repo, store_wrapper=_replacing("shared_state", _vcs_failed))
    asked = configured(made, INIT, OK)
    with pytest.raises(TroupeError):
        made.perform(asked)
    [started] = [u for u in made.updates if u.get("kind") == "started"]
    run_id = started["runId"]
    assert worktree_path(repo.path, run_id).is_dir()
    call_discard(made, run_id)
    assert not worktree_path(repo.path, run_id).exists()
    assert f"worktrees/{run_id}" not in repo.git("worktree", "list", "--porcelain")
    assert last_event(made, run_id)[0] == "Run.ChangesDiscarded"


# Requirement: Accepting and discarding are recorded, and final


def test_an_accepts_lineage_is_the_person_through_the_cli_with_the_reason_and_no_stage(
    repo: Repo,
) -> None:
    made = Harness(repo)
    run = changed_run(made)
    call_accept(made, run.run_id, reason="looks right")
    topic, state = last_event(made, run.run_id)
    assert topic == "Run.ChangesAccepted"
    lineage = state["lineage"]
    assert lineage["actor"] == {"kind": "human", "id": "ada@example.com", "source": "env"}
    assert lineage["via"] == "cli"
    assert lineage["reason"] == "looks right"
    assert "stage" not in lineage
    assert run.changes is not None
    assert state["diff"] == run.changes.diff
    assert state["files"] == ["out/hello.txt", "src/a.txt"]


def test_accepting_after_a_discard_is_refused_naming_the_discard(repo: Repo) -> None:
    made = Harness(repo)
    run = changed_run(made)
    call_discard(made, run.run_id)
    with pytest.raises(TroupeError) as caught:
        call_accept(made, run.run_id)
    assert caught.value.code == "run.changes-settled"
    assert caught.value.details["settled"] == "discarded"
    assert "at" in caught.value.details


def test_discarding_after_an_accept_is_refused(repo: Repo) -> None:
    made = Harness(repo)
    run = changed_run(made)
    call_accept(made, run.run_id)
    with pytest.raises(TroupeError) as caught:
        call_discard(made, run.run_id)
    assert caught.value.code == "run.changes-settled"
    assert caught.value.details["settled"] == "accepted"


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


def test_a_worktree_that_cant_be_removed_after_an_accept_is_a_notice_and_the_accept_stands(
    repo: Repo,
) -> None:
    from run_workspaces_shared import _replacing

    def cannot(*_: object) -> None:
        raise TroupeError(
            "vcs.failed",
            problem="git worktree remove failed",
            fix="f",
            details={"command": "git worktree remove", "exitStatus": 128},
        )

    made = Harness(repo)
    run = changed_run(made)
    made.store_wrapper = _replacing("remove_worktree", cannot)
    result = call_accept(made, run.run_id)
    [notice] = result.notices
    assert notice.code == "workspace.not-removed"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "two\n"
    assert last_event(made, run.run_id)[0] == "Run.ChangesAccepted"


def test_a_settled_runs_status_shows_when_and_no_worktree(repo: Repo) -> None:
    made = Harness(repo)
    run = changed_run(made)
    call_accept(made, run.run_id)
    [summary] = made.status(run=run.run_id).runs
    assert summary.changes is not None
    assert summary.changes.state == "accepted"
    assert summary.changes.settled_at is not None
    assert summary.changes.worktree is None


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
