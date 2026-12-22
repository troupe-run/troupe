"""A run in its own worktree: made at HEAD, worked in, and its changes captured when it ends
(spec: run-workspaces, runs, stages; worktree-stage design D2, D7, D8, D10)."""

import importlib
import json
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from gitrepo import Repo
from run_changes_shared import call_discard
from run_workspaces_shared import (
    Recording,
    _replacing,
    _vcs_failed,
    _Wrapped,
    configured,
    history,
    worktree_request,
    write,
)
from runtesting import (
    ADA,
    ALLOW,
    INIT,
    OK,
    Harness,
    committed,
    failing_at,
    request,
    script,
    theatre,
)
from troupe.core.errors import TroupeError
from troupe.core.events import EventStore
from troupe.core.vcs import load_vcs
from troupe.core.workspaces import worktree_path

perform_module = importlib.import_module("troupe.core.runs.perform")
FAIL = {
    "event": {"type": "result", "status": "error", "reason": "other", "message": "it went wrong"}
}


def harness(repo: Repo, **options: Any) -> Recording:  # noqa: ANN401
    made = Recording(repo, **options)
    return made


def event_of(made: Harness, run_id: str, topic: str) -> dict[str, Any]:
    """The state of the run's one recorded event with this topic, found by topic, not position: a
    workspace.waiting notice can be recorded between any two of a worktree run's events (#402)."""
    found: list[dict[str, Any]] = [
        json.loads(event.state)
        for event in made.stores[-1].history(UUID(run_id))
        if event.topic.rsplit(":", 1)[1] == topic
    ]
    assert len(found) == 1, f"{len(found)} {topic} events in {topics(made, run_id)}"
    return found[0]


def notices(made: Harness, code: str) -> list[dict[str, Any]]:
    return [
        update["notice"]
        for update in made.updates
        if update.get("kind") == "notice" and update["notice"]["code"] == code
    ]


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


# Requirement: A worktree run works in its own worktree at HEAD


def test_a_writing_worktree_run_performed_once(repo: Repo, subtests: pytest.Subtests) -> None:
    # One worktree run that writes a new file, changes one, writes under .troupe and writes an
    # ignored file, read for each claim below (#587's test layers, design D5): each subtest is
    # named for the test it was, and checks what that test checked.
    made = harness(repo)
    asked = configured(
        made,
        INIT,
        write("out/hello.txt", "hello\n"),
        write("src/a.txt", "two\n"),
        write(".troupe/events/forged.jsonl", "{}\n"),
        write("build/out.bin", "built\n"),
        OK,
    )
    run = made.perform(asked).run
    path = worktree_path(repo.path, run.run_id)
    changes = event_of(made, run.run_id, "Run.Ended")["changes"]
    diff = made.backends().artifact_store(made.session()).read(changes["diff"])

    with subtests.test("a run's files land in its worktree and the theatre is untouched"):
        assert (path / "out" / "hello.txt").read_text(encoding="utf-8") == "hello\n"
        assert (path / "src" / "a.txt").read_text(encoding="utf-8") == "two\n"
        assert not (repo.path / "out" / "hello.txt").exists()
        assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "one\n"

    with subtests.test("a run's end records its diff by reference with the counts"):
        assert (changes["added"], changes["modified"], changes["deleted"]) == (1, 1, 0)
        assert b"+hello" in diff
        assert b"+two" in diff
        assert run.changes is not None
        assert run.changes.state == "pending"

    with subtests.test("an actor writing under .troupe is left out of the diff and counted"):
        assert changes["leftOut"] == 1
        assert b".troupe" not in diff

    with subtests.test("an ignored file the run wrote is still in its worktree"):
        assert (path / "build" / "out.bin").is_file()
        assert b"build/out.bin" not in diff
        assert run.changes is not None
        assert run.changes.worktree == f".troupe/local/worktrees/{run.run_id}"

    with subtests.test("a run that changes nothing shared records no shared and sends no notice"):
        assert "shared" not in changes
        assert notices(made, "workspace.shared-git-changed") == []


def test_two_runs_get_two_worktrees_and_neither_sees_the_others_files(repo: Repo) -> None:
    made = harness(repo)
    first = made.perform(configured(made, INIT, write("first.txt", "1\n"), OK)).run
    second = made.perform(configured(made, INIT, write("second.txt", "2\n"), OK)).run
    one, two = worktree_path(repo.path, first.run_id), worktree_path(repo.path, second.run_id)
    assert one != two
    assert (one / "first.txt").exists()
    assert not (one / "second.txt").exists()
    assert (two / "second.txt").exists()
    assert not (two / "first.txt").exists()


def test_the_worktree_holds_head_not_an_uncommitted_edit(repo: Repo) -> None:
    made = harness(repo)
    asked = configured(made, INIT, OK)
    repo.write("src/a.txt", "edited, not committed\n")
    run = made.perform(asked).run
    path = worktree_path(repo.path, run.run_id)
    assert (path / "src" / "a.txt").read_text(encoding="utf-8") == "one\n"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "edited, not committed\n"


# Requirement: Uncommitted changes are left out, with a warning


def test_an_uncommitted_edit_is_warned_about_and_recorded_as_dirty(repo: Repo) -> None:
    made = harness(repo)
    asked = configured(made, INIT, OK)
    repo.write("src/a.txt", "edited\n")
    run = made.perform(asked).run
    [notice] = notices(made, "workspace.uncommitted-unseen")
    assert notice["details"]["count"] == 1
    assert notice["details"]["paths"] == ["src/a.txt"]
    assert run.outcome == "succeeded"
    assert history(made, run.run_id)[0]["workspace"]["dirty"] is True


def test_a_clean_theatre_with_troupes_own_uncommitted_events_isnt_dirty(repo: Repo) -> None:
    made = harness(repo)
    asked = configured(made, INIT, OK)
    made.perform(asked)  # its events are uncommitted, under .troupe/
    run = made.perform(asked).run
    assert notices(made, "workspace.uncommitted-unseen") == []
    assert history(made, run.run_id)[0]["workspace"]["dirty"] is False


# Requirement: Files that match HEAD are cloned copy-on-write


def test_a_plain_worktree_run_performed_once(repo: Repo, subtests: pytest.Subtests) -> None:
    # One worktree run that changes nothing, read for each claim below (#587's test layers,
    # design D5): each subtest is named for the test it was, and checks what that test checked.
    made = harness(repo)
    run_id = check_the_start_and_worktree_made(made, repo)
    [run] = made.status(run=run_id).runs

    with subtests.test("a worktree run's lineage still says its effects were unenforced"):
        for event in made.stores[-1].history(UUID(run_id)):
            stage = json.loads(event.state)["lineage"]["stage"]
            assert stage == {
                "name": "local",
                "effects": "unenforced",
                "allowedBy": {"setting": "allow_unenforced_local_stage", "source": "env"},
            }

    with subtests.test("a run that changes nothing records no diff and state none"):
        assert "diff" not in event_of(made, run_id, "Run.Ended")["changes"]
        assert run.changes is not None
        assert run.changes.state == "none"

    with subtests.test("the started update names the worktree"):
        [started] = [u for u in made.updates if u.get("kind") == "started"]
        assert started["worktree"] == f".troupe/local/worktrees/{run_id}"


def test_worktree_made_is_found_with_a_waiting_notice_recorded_before_it(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the threshold at 0, making the worktree always raises workspace.waiting, recorded
    before Run.WorktreeMade: what a loaded runner did by chance in #402."""
    from troupe.core import defaults

    monkeypatch.setattr(defaults, "WORKSPACE_ANNOUNCE_AFTER_SECONDS", 0)
    made = harness(repo)
    run_id = check_the_start_and_worktree_made(made, repo)
    recorded = topics(made, run_id)
    assert "Run.Noticed" in recorded[: recorded.index("Run.WorktreeMade")], recorded


def check_the_start_and_worktree_made(made: Recording, repo: Repo) -> str:
    """Perform a worktree run; check its start names the worktree and Run.WorktreeMade records
    its clones. Returns the run's id."""
    asked = configured(made, INIT, OK)
    head = repo.git("rev-parse", "HEAD").strip()
    run = made.perform(asked).run
    start = event_of(made, run.run_id, "Run.Started")
    worktree_made = event_of(made, run.run_id, "Run.WorktreeMade")
    assert start["workspace"] == {
        "kind": "worktree",
        "path": f".troupe/local/worktrees/{run.run_id}",
        "base": head,
        "dirty": False,
    }
    clones = worktree_made["clones"]
    assert clones  # whatever this file system gave: clonefile, ficlone, copy...
    assert set(clones) <= {"clonefile", "ficlone", "copyfile2", "copy", "symlink"}
    assert run.to_data()["workspace"] == {**start["workspace"], "clones": clones}
    return run.run_id


# Requirement: A worktree needs git and a commit


def test_a_theatre_with_no_commit_is_refused_as_no_head_and_nothing_is_recorded(
    tmp_path: Path,
) -> None:
    made = harness(theatre(tmp_path))
    with pytest.raises(TroupeError) as caught:
        made.perform(worktree_request(INIT, OK))
    assert caught.value.code == "workspace.no-head"
    assert "actors.tester.workspace=theatre" in caught.value.fix
    assert not (tmp_path / "theatre" / ".troupe" / "local" / "worktrees").exists()


def _files_vcs(store: EventStore) -> EventStore:
    store.vcs = load_vcs("files", store.vcs.theatre if hasattr(store.vcs, "theatre") else Path())
    return store


def test_a_theatre_whose_vcs_cant_make_worktrees_is_refused_naming_the_fix(repo: Repo) -> None:
    made = harness(repo, store_wrapper=_files_vcs)
    asked = configured(made, INIT, OK)
    with pytest.raises(TroupeError) as caught:
        made.perform(asked)
    assert caught.value.code == "vcs.worktrees-unsupported"
    assert "actors.<name>.workspace=theatre" in caught.value.fix
    assert not (repo.path / ".troupe" / "local" / "worktrees").exists()


# Requirement: A stage admits an actor before it runs


def test_a_refused_perform_makes_no_worktree(repo: Repo) -> None:
    made = harness(repo, env=dict(ADA))
    asked = configured(made, INIT, OK)
    with pytest.raises(TroupeError) as caught:
        made.perform(asked)
    assert caught.value.code == "stage.effects-unenforced"
    assert not (repo.path / ".troupe" / "local" / "worktrees").exists()


def topics(made: Harness, run_id: str) -> list[str]:
    return [event.topic.rsplit(":", 1)[1] for event in made.stores[-1].history(UUID(run_id))]


def topics_besides_notices(made: Harness, run_id: str) -> list[str]:
    """The run's recorded topics, less any Run.Noticed. A worktree step slower than
    WORKSPACE_ANNOUNCE_AFTER_SECONDS, as on a loaded machine, raises workspace.waiting, which the
    run keeps in its history (#336, #357). Every other topic stays, so an exact comparison still
    fails on one that shouldn't be there."""
    return [topic for topic in topics(made, run_id) if topic != "Run.Noticed"]


def assert_no_gap(made: Harness, run_id: str) -> None:
    """The run's versions run 1, 2, ... with none missing: each event was built on the run as
    recorded, not on a version that counted an event that was never recorded."""
    versions = [event.version for event in made.stores[-1].history(UUID(run_id))]
    assert versions == list(range(1, len(versions) + 1))


def test_a_worktree_that_fails_to_fill_ends_the_run_could_not_start_and_leaves_no_worktree(
    repo: Repo,
) -> None:
    made = harness(repo, store_wrapper=_replacing("fill_worktree", _vcs_failed))
    asked = configured(made, INIT, OK)
    worktrees = repo.git("worktree", "list")
    with pytest.raises(TroupeError) as caught:
        made.perform(asked)
    assert caught.value.code == "vcs.failed"
    assert repo.git("worktree", "list") == worktrees
    assert list((repo.path / ".troupe" / "local" / "worktrees").iterdir()) == []
    [started] = [u for u in made.updates if u.get("kind") == "started"]
    run_id = started["runId"]
    assert topics_besides_notices(made, run_id) == ["Run.Started", "Run.Ended", "Run.Exited"]
    outcome = event_of(made, run_id, "Run.Ended")["outcome"]
    assert (outcome["outcome"], outcome["ending"]) == ("could-not-start", "never-started")
    assert outcome["error"]["code"] == "vcs.failed"
    assert "changes" not in event_of(made, run_id, "Run.Ended")
    assert "audit" not in outcome, "the runner never started, so there's nothing to audit"


def failing_worktree_made(store: EventStore) -> EventStore:
    """A store whose write of Run.WorktreeMade fails as a full disk would."""
    original = store.record_with_lineages

    def record(events: Any, lineages: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        if any(type(event).__qualname__ == "Run.WorktreeMade" for event in events):
            raise TroupeError("artifact.write-failed", problem="No space.", fix="Free some.")
        return original(events, lineages, **kwargs)

    store.record_with_lineages = record  # type: ignore[method-assign]
    return store


def _slow_to_add(store: EventStore) -> EventStore:
    """A store whose VCS takes long enough adding a worktree for troupe to announce the wait."""
    import time

    real = store.vcs.add_worktree

    def slow(*args: object) -> Any:  # noqa: ANN401
        time.sleep(0.5)
        return real(*args)  # type: ignore[arg-type]

    store.vcs = _Wrapped(store.vcs, "add_worktree", slow)
    return store


@pytest.mark.parametrize("slow", [False, True], ids=["prompt", "announced-as-slow"])
def test_a_worktree_made_that_cant_be_recorded_ends_the_run_could_not_start_with_that_error(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, slow: bool
) -> None:
    from troupe.core import defaults

    if slow:  # as a loaded machine makes it (#357): the wait is announced, and kept in history
        monkeypatch.setattr(defaults, "WORKSPACE_ANNOUNCE_AFTER_SECONDS", 0.05)
    made = harness(
        repo,
        store_wrapper=(
            (lambda store: failing_worktree_made(_slow_to_add(store)))
            if slow
            else failing_worktree_made
        ),
    )
    asked = configured(made, INIT, OK)
    with pytest.raises(TroupeError) as caught:
        made.perform(asked)
    assert caught.value.code == "artifact.write-failed"
    [started] = [u for u in made.updates if u.get("kind") == "started"]
    run_id = started["runId"]
    if slow:
        assert "Run.Noticed" in topics(made, run_id)
    assert topics_besides_notices(made, run_id) == ["Run.Started", "Run.Ended", "Run.Exited"]
    # The end follows the start, and any notice, with no gap: the run was reloaded, not built on
    # the version that counted the unrecorded event.
    assert_no_gap(made, run_id)
    outcome = event_of(made, run_id, "Run.Ended")["outcome"]
    assert (outcome["outcome"], outcome["error"]["code"]) == (
        "could-not-start",
        "artifact.write-failed",
    )
    assert (repo.path / started["worktree"]).is_dir()


def test_a_shared_state_that_cant_be_read_ends_the_run_keeping_its_worktree_for_discard(
    repo: Repo,
) -> None:
    made = harness(repo, store_wrapper=_replacing("shared_state", _vcs_failed))
    asked = configured(made, INIT, OK)
    with pytest.raises(TroupeError) as caught:
        made.perform(asked)
    assert caught.value.code == "vcs.failed"
    [started] = [u for u in made.updates if u.get("kind") == "started"]
    run_id = started["runId"]
    assert topics_besides_notices(made, run_id) == [
        "Run.Started",
        "Run.WorktreeMade",
        "Run.Ended",
        "Run.Exited",
    ]
    assert event_of(made, run_id, "Run.Ended")["outcome"]["outcome"] == "could-not-start"
    assert (repo.path / started["worktree"]).is_dir()
    [run] = made.status(run=run_id).runs
    changes = run.to_data()["changes"]
    assert (changes["state"], changes["worktree"]) == ("uncaptured", started["worktree"])
    # Discarding it then removes the worktree it left, and its registration in git.
    call_discard(made, run_id)
    assert not worktree_path(repo.path, run_id).exists()
    assert f"worktrees/{run_id}" not in repo.git("worktree", "list", "--porcelain")
    assert topics_besides_notices(made, run_id)[-1] == "Run.ChangesDiscarded"


def test_a_worktree_failure_whose_end_cant_be_recorded_names_both_and_reads_interrupted(
    repo: Repo,
) -> None:
    fill_fails = _replacing("fill_worktree", _vcs_failed)
    end_fails = failing_at(-1, end_too=True)
    made = harness(repo, store_wrapper=lambda store: end_fails(fill_fails(store)))
    asked = configured(made, INIT, OK)
    with pytest.raises(TroupeError) as caught:
        made.perform(asked)
    assert caught.value.code == "run.recording-failed"
    details = caught.value.details
    assert details["error"]["code"] == "vcs.failed"
    assert details["endError"]["code"] == "artifact.write-failed"
    assert "failedAt" not in details
    # What settles it is named once, from the decider (#591).
    assert caught.value.fix.count("troupe discard") == 1
    assert f"troupe discard {details['run'][:8]}" in caught.value.fix
    [run] = harness(repo).status(run=details["run"]).runs
    assert run.state == "interrupted"


# Requirement: Every worktree troupe makes is named by an event


@pytest.mark.parametrize(
    ("stop", "steps", "made"),
    [
        ("before-worktree", [INIT, OK], False),
        ("worktree-added", [INIT, OK], True),
        ("before-init", [{"hang": True}], True),
    ],
)
@pytest.mark.timing_sensitive
def test_a_perform_killed_before_init_leaves_a_run_that_names_its_worktree_and_discards(
    repo: Repo, stop: str, steps: list[dict[str, Any]], made: bool
) -> None:
    from run_queries_shared import Child

    configured(harness(repo), *steps)
    child = Child(repo, script(*steps), stop=stop, workspace="worktree")
    worktree = f".troupe/local/worktrees/{child.run_id}"
    assert (repo.path / worktree).is_dir() == made
    child.kill()
    reader = harness(repo)
    result = reader.status(run=child.run_id)
    [run] = result.runs
    assert run.state == "interrupted"
    assert [n.code for n in result.notices] == ["run.interrupted"]
    changes = run.to_data()["changes"]
    assert (changes["state"], changes["worktree"]) == ("uncaptured", worktree)
    call_discard(reader, child.run_id)
    assert not (repo.path / worktree).exists()
    assert worktree not in repo.git("worktree", "list", "--porcelain")
    assert topics(reader, child.run_id)[-1] == "Run.ChangesDiscarded"


# Requirement: The local stage's workspace is the theatre (a worktree is still unenforced)


# Requirement: The effect check reads the run's workspace


def test_an_expected_file_in_the_worktree_passes_the_effect_check(repo: Repo) -> None:
    made = harness(repo)
    asked = configured(
        made,
        INIT,
        write("out/hello.txt", "hello\n"),
        OK,
        effect={"kind": "files", "paths": ["out/hello.txt"]},
        approvers=["director"],
    )
    run = made.perform(asked).run
    assert run.outcome == "succeeded"
    # It waits at its gate for director, so the theatre doesn't have it yet.
    assert not (repo.path / "out" / "hello.txt").exists()


# Requirement: A run's changes are captured when it ends


def test_a_failed_runs_changes_are_still_captured_pending_and_past_no_gate(repo: Repo) -> None:
    made = harness(repo)
    run = made.perform(configured(made, INIT, write("out/partial.txt", "x\n"), FAIL)).run
    assert run.outcome == "failed"
    assert event_of(made, run.run_id, "Run.Ended")["changes"]["added"] == 1
    # A failed run reaches no gate: its changes are pending, and nothing reached the theatre.
    assert run.changes is not None
    assert run.changes.state == "pending"
    assert run.gate is None
    assert not (repo.path / "out" / "partial.txt").exists()


def test_a_worktree_run_whose_runner_never_started_still_records_its_changes(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(perform_module, "runner_command", lambda _: ["troupe-no-such-runner"])
    made = harness(repo)
    run = made.perform(configured(made, INIT, OK)).run
    assert run.outcome == "could-not-start"
    assert event_of(made, run.run_id, "Run.Ended")["changes"]["added"] == 0
    assert worktree_path(repo.path, run.run_id).is_dir()


# Requirement: Changes under .troupe/ are left out of the diff


# Requirement: A capture that fails keeps the worktree and is recorded


def test_a_capture_that_fails_is_recorded_and_the_worktree_kept(repo: Repo) -> None:
    made = harness(repo, store_wrapper=_replacing("capture", _vcs_failed))
    run = made.perform(configured(made, INIT, write("a.txt", "a\n"), OK)).run
    changes = event_of(made, run.run_id, "Run.Ended")["changes"]
    assert changes["error"]["code"] == "vcs.failed"
    assert "diff" not in changes
    assert (worktree_path(repo.path, run.run_id) / "a.txt").is_file()
    assert run.changes is not None
    assert run.changes.state == "uncaptured"


def test_a_run_whose_capture_fails_ends_its_performance_failed(repo: Repo) -> None:
    # Its work can never reach its gate, so the performance fails though the run succeeded
    # (spec: performances; owner, 2026-11-28, troupe#545).
    made = harness(repo, store_wrapper=_replacing("capture", _vcs_failed))
    asked = configured(made, INIT, write("a.txt", "a\n"), OK, effects={"write": ["**"]})
    run = made.perform(asked).run
    assert run.outcome == "succeeded"
    assert run.changes is not None
    assert run.changes.state == "uncaptured"
    store = made.stores[-1]
    [*_, ended] = store.history(UUID(run.performance_id))
    assert ended.topic.endswith("Performance.Ended")
    assert json.loads(ended.state)["outcome"] == "failed"


# Requirement: The worktree is kept until the changes are accepted or discarded


# Requirement: Changes to the shared repository during a run are reported


def test_a_branch_made_during_the_run_is_recorded_and_announced(repo: Repo) -> None:
    made = harness(repo)
    asked = configured(made, INIT, OK)
    made.on_running = lambda: repo.git("branch", "scratch")
    run = made.perform(asked).run
    shared = event_of(made, run.run_id, "Run.Ended")["changes"]["shared"]
    assert shared == {"refs": [{"name": "refs/heads/scratch", "change": "added"}]}
    [notice] = notices(made, "workspace.shared-git-changed")
    assert "refs/heads/scratch added" in notice["problem"]
    assert "won't undo" in notice["problem"]


def test_a_hook_written_during_the_run_is_named_first(repo: Repo) -> None:
    made = harness(repo)
    asked = configured(made, INIT, OK)

    def tag_and_hook() -> None:
        repo.git("tag", "v0")
        (repo.path / ".git" / "hooks" / "pre-commit").write_text("#!/bin/sh\n", encoding="utf-8")

    made.on_running = tag_and_hook
    made.perform(asked)
    [notice] = notices(made, "workspace.shared-git-changed")
    assert notice["problem"].index("hook pre-commit added") < notice["problem"].index("refs/tags")
    assert "next time git uses it" in notice["problem"]


def test_a_config_change_during_the_run_is_recorded(repo: Repo) -> None:
    made = harness(repo)
    asked = configured(made, INIT, OK)
    made.on_running = lambda: repo.git("config", "core.hooksPath", "elsewhere-hooks")
    run = made.perform(asked).run
    assert event_of(made, run.run_id, "Run.Ended")["changes"]["shared"]["config"] == [
        {"name": "config", "change": "changed"}
    ]


# Requirement: Perform says where a worktree run works; rehearsal


def test_rehearsing_a_worktree_perform_names_the_base_and_approvers_and_makes_no_worktree(
    repo: Repo,
) -> None:
    made = harness(repo)
    asked = configured(made, INIT, OK, rehearse=True)
    result = made.perform_result(asked)
    assert result.rehearsal is not None
    assert result.rehearsal.workspace is not None
    assert result.rehearsal.workspace.kind == "worktree"
    assert result.rehearsal.workspace.base == repo.git("rev-parse", "HEAD").strip()
    assert not (repo.path / ".troupe" / "local" / "worktrees").exists()
    # The approvers it would use: the actor sets none, so troupe then director.
    assert result.rehearsal.approvers is not None
    assert result.rehearsal.approvers.to_data() == {
        "value": ["troupe", "director"],
        "source": "default",
    }


def test_a_run_in_the_theatre_records_workspace_theatre_and_no_changes_or_approvers(
    repo: Repo,
) -> None:
    made = harness(repo, env={**ADA, **ALLOW})
    asked = request(script(INIT, write("out/hello.txt", "hello\n"), OK))
    run = made.perform(asked).run
    events = history(made, run.run_id)
    assert events[0]["workspace"] == {"kind": "theatre"}
    assert "changes" not in event_of(made, run.run_id, "Run.Ended")
    assert run.changes is None
    assert "approvers" not in events[0]
    assert run.approvers is None
    assert (repo.path / "out" / "hello.txt").is_file()


# Requirement: Workspace settings are named (a slow operation is announced)


def test_a_slow_worktree_operation_is_announced_naming_it(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time

    from troupe.core import defaults

    monkeypatch.setattr(defaults, "WORKSPACE_ANNOUNCE_AFTER_SECONDS", 0.05)
    made = harness(repo)
    asked = configured(made, INIT, OK)
    real: list[Any] = []

    def slow(*args: object) -> Any:  # noqa: ANN401
        time.sleep(0.5)
        return real[0](*args)

    def wrap(store: EventStore) -> EventStore:
        real[:] = [store.vcs.differing_from_head]
        store.vcs = _Wrapped(store.vcs, "differing_from_head", slow)
        return store

    made.store_wrapper = wrap
    made.perform(asked)
    operations = [notice["details"]["operation"] for notice in notices(made, "workspace.waiting")]
    assert operations.count("looking for changes the run won't see") == 1
