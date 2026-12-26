"""A person's step, in process against a real git theatre through the scripted runner: perform
reaches it, makes its branch and worktree on the work so far, committed as the person running
troupe, and stops, waiting for a person who holds its role; then ``troupe done`` finishes it
(spec: person-steps, "troupe prepares a person step's branch and worktree", "A person step waits
for the person", "troupe done finishes a person step", "A commit must descend from the step's
start", "Without --commit, the step changed nothing", "Uncommitted changes are left out";
run-workspaces, "Where the person works"; person-steps design D1 to D3, D9, D10, D12, D14)."""

import asyncio
import dataclasses
import re
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest

from client_schemas import check
from configrecording import record_change
from flowtesting import ADA, actor, events, run_flow, runs_of, settle
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from storetesting import git_service
from troupe.cli.render import render_performance_line, render_run, render_run_line, render_step
from troupe.core.client import messages as m
from troupe.core.client.dispatch import call
from troupe.core.client.session import Session
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.errors import TroupeError
from troupe.core.events import EventStore
from troupe.core.runs.changes import discard
from troupe.core.runs.done import done
from troupe.core.runs.perform import perform
from troupe.core.runs.queries import status
from troupe.core.runs.resume import resume
from troupe.core.vcs import load_vcs

EDITOR = {"editor": {"description": "Edits drafts"}}
SAM = {"emails": ["sam@example.com"], "roles": ["editor"]}


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    made = committed(tmp_path)
    made.git("config", "user.name", "Ada")
    made.git("config", "user.email", "ada@example.com")
    return made


def _publish(
    made: Harness,
    first: str = "write",
    *,
    people: bool = True,
    **review: Any,  # noqa: ANN401
) -> None:
    """``write`` by ``writer`` goes on to ``review``, done by a person who holds ``editor``, which
    lands on ``approve`` and discards on ``reject``. ``first`` picks the start; without
    ``people``, config lists nobody, and anyone may do it."""
    store = git_service(made.repo, env={**ADA, **made.env})
    steps: dict[str, Any] = {
        "write": {"performer": "writer", "next": "review"},
        "review": {"performer": "editor", "next": {"approve": "land", "reject": "discard"}}
        | review,
    }
    if first == "review":
        del steps["write"]
    flow = {"start": first, "steps": steps}
    sam = [(["people", "sam"], SAM)] if people else []
    record_change(store, [(["roles"], EDITOR), *sam, (["flows", "publish"], flow)])
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("config")


def _found(made: Harness, stream: str, topic: str) -> dict[str, Any]:
    [found] = [data for name, data in events(made, stream) if name == topic]
    return found


def _cast(made: Harness, **review: Any) -> None:  # noqa: ANN401
    actor(made, "writer", INIT, write("post.md", "# post\n"), OK)
    _publish(made, **review)


def test_perform_stops_at_a_person_step_on_its_branch_with_the_work_so_far(repo: Repo) -> None:
    made = Harness(repo)
    _cast(made)
    last = run_flow(made, "publish")
    performance = last.performance_id
    _, review = runs_of(made, performance)
    started = _found(made, review, "Run.Started")
    branch = f"troupe/{performance}/review-1"
    assert started["person"] == {"role": "editor"}
    assert "actor" not in started
    assert started["workspace"]["branch"] == branch
    made_ = _found(made, review, "Run.WorktreeMade")
    paused = _found(made, review, "Run.Paused")
    assert paused["cue"] == {"kind": "step", "role": "editor", "exits": ["approve", "reject"]}
    # The branch's one commit holds write's change, by the person running troupe.
    log = repo.git("log", "--format=%an <%ae>|%s", f"HEAD..{branch}").strip().splitlines()
    assert log == [
        f"Ada <ada@example.com>|troupe: the work so far of performance {performance}, before "
        "step review (visit 1)"
    ]
    assert made_["base"] == repo.git("rev-parse", branch).strip()
    worktree = repo.path / started["workspace"]["path"]
    assert (worktree / "post.md").read_text("utf-8") == "# post\n"
    assert (
        repo.git("-C", str(worktree), "status", "--porcelain", "--untracked-files=no").strip() == ""
    )
    # Perform said where the person works.
    [update] = [u for u in made.updates if u.get("kind") == "paused" and u["runId"] == review]
    assert update["branch"] == branch
    assert update["role"] == "editor"
    # Perform's result, the person's step's summary, matches its schema.
    assert last.to_data()["person"] == {"role": "editor", "base": made_["base"]}
    check({"run": last.to_data()}, "perform-result.schema.json")


def test_following_a_flows_logs_names_a_person_steps_role_and_branch(repo: Repo) -> None:
    made = Harness(repo)
    _cast(made)
    performance = run_flow(made, "publish").performance_id
    _, review = runs_of(made, performance)
    made.updates.clear()
    timer = threading.Timer(20.0, made.cancel.request)  # a bound, should following never stop
    timer.start()
    try:
        made.logs(run=performance, follow=True)
    finally:
        timer.cancel()
    [started] = [u for u in made.updates if u.get("kind") == "started" and u["runId"] == review]
    check(started, "logs-update.schema.json")
    assert started["role"] == "editor"
    assert started["branch"] == f"troupe/{performance}/review-1"
    assert started["worktree"] == f".troupe/local/worktrees/{review}"
    assert "actor" not in started


def _files_vcs(store: EventStore) -> EventStore:
    # The git adapter always has its theatre; the Vcs port doesn't name it.
    store.vcs = load_vcs("files", cast(Any, store.vcs).theatre)
    return store


@pytest.mark.parametrize("rehearse", [False, True], ids=["perform", "rehearsal"])
def test_a_person_step_no_worktree_can_be_made_for_is_refused_before_any_step_runs(
    repo: Repo, rehearse: bool
) -> None:
    made = Harness(repo)
    store = git_service(made.repo, env={**ADA, **made.env})
    flow = {
        "start": "pause",
        "steps": {
            "pause": {"tool": "wait", "with": {"for": "0s"}, "next": "review"},
            "review": {"performer": "editor", "next": {"approve": "land", "reject": "discard"}},
        },
    }
    record_change(
        store, [(["roles"], EDITOR), (["people", "sam"], SAM), (["flows", "publish"], flow)]
    )
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("config")
    files = Harness(repo, store_wrapper=_files_vcs)
    with pytest.raises(TroupeError) as refused:
        asyncio.run(
            perform(
                m.PerformRequest.from_data({"actor": "publish", "rehearse": rehearse}),
                files.session(),
                files.send,
                backends=files.backends(),
            )
        )
    assert refused.value.code == "vcs.worktrees-unsupported"
    # The wait never ran, and nothing started: the refusal came before any step.
    assert [u for u in files.updates if u.get("kind") in ("started", "performance-started")] == []
    assert files.updates == [] or all(u.get("kind") == "notice" for u in files.updates)


def test_a_first_person_step_is_at_head(repo: Repo) -> None:
    made = Harness(repo)
    _cast(made)
    _publish(made, first="review")
    last = run_flow(made, "publish")
    [review] = runs_of(made, last.performance_id)
    head = repo.git("rev-parse", "HEAD").strip()
    assert _found(made, review, "Run.WorktreeMade")["base"] == head
    assert repo.git("rev-parse", f"troupe/{last.performance_id}/review-1").strip() == head


def test_a_step_timeout_is_its_cues_deadline(repo: Repo) -> None:
    made = _Clocked(repo)
    _cast(made, timeout="2h")
    last = run_flow(made, "publish")
    _, review = runs_of(made, last.performance_id)
    cue = _found(made, review, "Run.Paused")["cue"]
    assert set(cue) == {"kind", "role", "exits", "until"}
    # Two hours from when the step began waiting, on the session's clock.
    assert datetime.fromisoformat(cue["until"]) == NOW + timedelta(hours=2)


def test_preparing_that_fails_leaves_no_branch_or_worktree(repo: Repo) -> None:
    made = Harness(repo)
    _cast(made)
    made.repo.git("config", "commit.gpgsign", "true")
    made.repo.git("config", "gpg.program", "troupe-no-such-gpg")
    with pytest.raises(TroupeError) as failed:
        run_flow(made, "publish")
    # troupe's git has no terminal: the fix says a passphrase can't be asked for, and what to do.
    assert failed.value.code == "vcs.failed"
    assert "can't ask for a passphrase" in failed.value.fix
    assert "gpg-agent or ssh-agent" in failed.value.fix
    branches = repo.git("for-each-ref", "--format=%(refname)", "refs/heads/troupe/").strip()
    assert branches == ""
    [review] = [
        u["runId"] for u in made.updates if u.get("kind") == "started" and u.get("role") == "editor"
    ]
    ended = _found(made, review, "Run.Ended")
    assert ended["outcome"]["outcome"] == "could-not-start"
    assert not (repo.path / _found(made, review, "Run.Started")["workspace"]["path"]).exists()


SAM_ENV = {"TROUPE_ACTOR": "human:sam@example.com"}
NOW = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)


class _Clocked(Harness):
    """A harness whose sessions read ``now``."""

    now: datetime = NOW

    def session(self) -> Session:
        return dataclasses.replace(super().session(), clock=lambda: self.now)


def _waiting(repo: Repo, **review: Any) -> tuple[_Clocked, str, str, Path]:  # noqa: ANN401
    """A performance of publish waiting at review: the harness acting as sam, the performance,
    review's run and its worktree."""
    made = _Clocked(repo)
    _cast(made, **review)
    last = run_flow(made, "publish")
    performance = last.performance_id
    _, run = runs_of(made, performance)
    worktree = repo.path / _found(made, run, "Run.Started")["workspace"]["path"]
    made.env = {**made.env, **SAM_ENV}
    return made, performance, run, worktree


def _done(made: Harness, performance: str, **given: Any) -> Any:  # noqa: ANN401
    """Do the step through the core, checking the request and its result against their schemas."""
    request = m.DoneRequest.from_data({"run": performance, "message": "Reads well", **given})
    check(request.to_data(), "done-request.schema.json")
    result = settle(made, done, request)
    check(result.to_data(), "done-result.schema.json")
    return result


def _refused(made: Harness, performance: str, **given: Any) -> TroupeError:  # noqa: ANN401
    with pytest.raises(TroupeError) as refused:
        _done(made, performance, **given)
    return refused.value


def _commit(repo: Repo, worktree: Path, name: str, text: str) -> str:
    (worktree / name).write_text(text, "utf-8")
    repo.git("-C", str(worktree), "add", "-A", "--", name)
    repo.git("-C", str(worktree), "commit", "-q", "-m", f"edit {name}")
    return repo.git("-C", str(worktree), "rev-parse", "HEAD").strip()


# Requirement: troupe done finishes a person step


def test_done_with_a_commit_records_its_changes_and_exit_as_the_person(repo: Repo) -> None:
    made, performance, run, worktree = _waiting(repo)
    commit = _commit(repo, worktree, "post.md", "# post\n\nEdited.\n")
    _done(made, performance, commit=f"troupe/{performance}/review-1", exit="approve")
    ended = _found(made, run, "Run.Ended")
    assert ended["outcome"] == {"outcome": "succeeded"}
    assert ended["changes"]["modified"] == 1
    assert "diff" in ended["changes"]
    assert "sofar" in ended["changes"]
    exited = _found(made, run, "Run.Exited")
    shown = {key: exited[key] for key in ("exit", "reason", "role", "holder")}
    assert shown == {"exit": "approve", "reason": "Reads well", "role": "editor", "holder": True}
    assert exited["_lineage"]["actor"]["person"] == {"kind": "person", "handle": "sam"}
    # approve lands: the theatre has the person's edit on top of write's.
    assert (repo.path / "post.md").read_text("utf-8") == "# post\n\nEdited.\n"
    assert ended["commit"] == commit


def test_done_without_a_commit_takes_the_work_so_far_unchanged(repo: Repo) -> None:
    made, performance, run, _ = _waiting(repo)
    _done(made, performance, exit="approve")
    ended = _found(made, run, "Run.Ended")
    assert ended["changes"]["added"] == ended["changes"]["modified"] == 0
    assert (repo.path / "post.md").read_text("utf-8") == "# post\n"


def test_done_needs_an_exit_when_the_step_has_several(repo: Repo) -> None:
    made, performance, _, _ = _waiting(repo)
    refused = _refused(made, performance)
    assert refused.code == "step.exit-needed"
    assert "--exit approve|reject" in refused.fix
    other = _refused(made, performance, exit="ship")
    assert other.code == "step.no-such-exit"
    assert "has no exit ship: its exits are approve, reject" in other.problem


# Requirement: The first holder's done does the step


def test_a_second_done_is_refused_naming_who_did_it(repo: Repo) -> None:
    made, performance, run, _ = _waiting(repo, next={"approve": "stop", "reject": "discard"})
    _done(made, performance, exit="approve")
    # ada holds editor too, and finishes it after sam.
    store = git_service(made.repo, env={**ADA, **made.env})
    record_change(
        store, [(["people", "ada"], {"emails": ["ada@example.com"], "roles": ["editor"]})]
    )
    made.env = {**made.env, **ADA}
    refused = _refused(made, f"{run}", exit="reject")
    assert refused.code == "step.already-done"
    assert re.search(r"was already done by sam at \d\d:\d\d UTC \(exit approve\)", refused.problem)
    assert f"troupe status {performance[:8]}" in refused.fix


# Requirement: Doing a step for a role you don't hold needs --override


def test_done_by_someone_who_does_not_hold_the_role_needs_override(repo: Repo) -> None:
    made, performance, run, _ = _waiting(repo)
    made.env = {**made.env, **ADA}
    refused = _refused(made, performance, exit="approve")
    assert refused.code == "step.not-held"
    assert "held by sam" in refused.problem
    assert refused.fix.endswith("--override")
    assert "for the role editor" in refused.problem
    _done(made, performance, exit="approve", override=True)
    exited = _found(made, run, "Run.Exited")
    assert exited["holder"] is False
    assert exited["_lineage"]["actor"]["id"] == "ada@example.com"


def test_done_by_an_agent_is_refused(repo: Repo) -> None:
    made, performance, _, _ = _waiting(repo)
    made.env = {**made.env, "TROUPE_ACTOR": "agent:claude"}
    assert _refused(made, performance, exit="approve", override=True).code == "step.not-a-person"


# Requirement: A commit must descend from the step's start


def test_a_commit_the_repository_lacks_is_refused(repo: Repo) -> None:
    made, performance, _, _ = _waiting(repo)
    refused = _refused(made, performance, exit="approve", commit="no-such-branch")
    assert refused.code == "step.no-commit"
    assert "--commit no-such-branch names no commit" in refused.problem


def test_a_commit_that_does_not_build_on_the_branch_is_refused(repo: Repo) -> None:
    made, performance, _, _ = _waiting(repo)
    refused = _refused(made, performance, exit="approve", commit="HEAD")
    assert refused.code == "step.not-descended"
    assert f"troupe/{performance}/review-1" in refused.problem
    # git checks a branch out in one place: the fix makes a branch of the person's own from it.
    assert f"git switch -c review troupe/{performance}/review-1" in refused.fix


# Requirement: Without --commit, the step changed nothing


def test_commits_on_the_branch_without_commit_are_refused(repo: Repo) -> None:
    made, performance, _, worktree = _waiting(repo)
    _commit(repo, worktree, "post.md", "# changed\n")
    _commit(repo, worktree, "post.md", "# changed again\n")
    refused = _refused(made, performance, exit="approve")
    assert refused.code == "step.branch-moved"
    assert "has 2 commits since the step started" in refused.problem
    assert f"--commit troupe/{performance}/review-1" in refused.fix


def test_uncommitted_changes_without_commit_are_refused(repo: Repo) -> None:
    made, performance, _, worktree = _waiting(repo)
    (worktree / "post.md").write_text("# changed\n", "utf-8")
    refused = _refused(made, performance, exit="approve")
    assert refused.code == "step.uncommitted"
    assert "post.md" in refused.problem
    # The fix stages the files by name: `git add -A` would commit troupe's own .troupe/ too.
    assert "git add post.md, then git commit" in refused.fix


def test_many_uncommitted_files_are_staged_from_git_status_leaving_out_troupes_own(
    repo: Repo,
) -> None:
    made, performance, _, worktree = _waiting(repo)
    for index in range(6):
        (worktree / f"note-{index}.md").write_text("# note\n", "utf-8")
    refused = _refused(made, performance, exit="approve")
    assert refused.code == "step.uncommitted"
    assert "and 1 more" in refused.problem
    assert "git add the files git status lists, leaving out .troupe/" in refused.fix


# Requirement: Uncommitted changes are left out


def test_uncommitted_changes_beside_a_commit_are_left_out_with_a_notice(repo: Repo) -> None:
    made, performance, run, worktree = _waiting(repo)
    _commit(repo, worktree, "post.md", "# post\n\nEdited.\n")
    (worktree / "notes.md").write_text("scratch\n", "utf-8")
    _done(made, performance, exit="approve", commit=f"troupe/{performance}/review-1")
    notices = [u for u in made.updates if u.get("kind") == "notice"]
    [left_out] = [
        n["notice"] for n in notices if n["notice"]["code"] == "step.uncommitted-left-out"
    ]
    assert "notes.md" in left_out["problem"]
    assert _found(made, run, "Run.Ended")["changes"]["added"] == 0
    assert not (repo.path / "notes.md").exists()


# Requirement: troupe done can be rehearsed


def test_rehearsing_done_records_nothing_and_says_what_it_would_record(repo: Repo) -> None:
    made, performance, run, worktree = _waiting(repo)
    branch = f"troupe/{performance}/review-1"
    _commit(repo, worktree, "post.md", "# post\n\nEdited.\n")
    commit = _commit(repo, worktree, "notes.md", "# notes\n")
    result = _done(made, performance, exit="approve", commit=branch, rehearse=True)
    assert result.rehearsed
    assert [name for name, _ in events(made, run) if name == "Run.Ended"] == []
    # Done by sam, as editor, holding it; one file added and one modified; approve → land,
    # which would apply cleanly (design D6).
    doing = result.doing
    assert (doing.by, doing.role, doing.holder) == ("sam", "editor", True)
    assert (doing.added, doing.modified, doing.deleted) == (1, 1, 0)
    assert (doing.exit, doing.goes, doing.commit) == ("approve", "land", commit)
    assert (doing.lands, doing.conflicts) == (True, None)
    assert doing.branch == branch
    assert repo.git("branch", "--list", branch).strip()
    assert worktree.is_dir()


# Requirement: A flow's rehearsal names a person step's holders (spec: flows)


@pytest.mark.parametrize(
    ("first", "people", "holders"),
    [("write", True, ["sam"]), ("review", True, ["sam"]), ("write", False, [])],
    ids=["after an agent's step", "first", "no people configured"],
)
def test_a_rehearsed_person_step_matches_the_perform_result_schema(
    repo: Repo, first: str, people: bool, holders: list[str]
) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, write("post.md", "# post\n"), OK)
    _publish(made, first, people=people, timeout="1d")
    result = asyncio.run(
        perform(
            m.PerformRequest.from_data({"actor": "publish", "rehearse": True}),
            made.session(),
            made.send,
            backends=made.backends(),
        )
    )
    data = result.to_data()
    check(data, "perform-result.schema.json")
    [review] = [step for step in data["rehearsal"]["steps"] if step["step"] == "review"]
    assert (review["role"], review["holders"]) == ("editor", holders)
    assert review["timeout"] == {"timeout": 86400, "timeoutSource": "step"}
    assert not {"actor", "runner", "stage", "workspace", "tool"} & set(review)
    if first == "review":
        assert data["rehearsal"]["role"] == "editor"
    # A rehearsal starts nothing.
    assert [u for u in made.updates if u.get("kind") == "started"] == []


# Requirement: A person step's timeout is its deadline


def _resume(made: Harness, performance: str, **given: Any) -> Any:  # noqa: ANN401
    return settle(made, resume, m.ResumeRequest.from_data({"run": performance, **given}))


def test_resume_before_the_deadline_is_refused_naming_done(repo: Repo) -> None:
    made, performance, _, _ = _waiting(repo, timeout="2h")
    made.now = NOW + timedelta(hours=1)
    with pytest.raises(TroupeError) as refused:
        _resume(made, performance)
    assert refused.value.code == "performance.not-due"
    assert f"troupe done {performance[:8]} --exit approve|reject" in refused.value.fix
    assert "its deadline, which hasn't passed. Only troupe done, or the deadline" in (
        refused.value.problem
    )


def test_resume_now_cannot_cut_a_person_step_short(repo: Repo) -> None:
    made, performance, _, _ = _waiting(repo, timeout="2h")
    with pytest.raises(TroupeError) as refused:
        _resume(made, performance, now=True, reason="sam's away")
    assert refused.value.code == "performance.cannot-cut-short"
    assert "--now can't cut it short: only troupe done" in refused.value.problem


def test_resume_now_after_the_deadline_says_a_plain_resume_takes_the_timeout_exit(
    repo: Repo,
) -> None:
    made, performance, _, _ = _waiting(repo, timeout="2h")
    made.now = NOW + timedelta(hours=3)
    with pytest.raises(TroupeError) as refused:
        _resume(made, performance, now=True, reason="sam's away")
    assert refused.value.code == "performance.cannot-cut-short"
    assert "has passed: there's nothing for --now to cut short" in refused.value.problem
    assert f"troupe resume {performance[:8]};" in refused.value.fix


def test_resume_after_the_deadline_takes_the_timeout_exit_as_troupe(repo: Repo) -> None:
    made, performance, run, worktree = _waiting(repo, timeout="2h")
    _commit(repo, worktree, "post.md", "# unfinished\n")
    made.now = NOW + timedelta(hours=2)
    _resume(made, performance)
    exited = _found(made, run, "Run.Exited")
    assert (exited["exit"], exited["role"], exited["holder"]) == ("timeout", "editor", True)
    assert exited["_lineage"]["actor"]["kind"] == "system"
    ended = _found(made, run, "Run.Ended")
    assert ended["outcome"] == {"outcome": "failed"}
    # The work held is the work so far as the step started, not sam's unfinished commit.
    assert "diff" not in ended["changes"]
    assert "sofar" in ended["changes"]
    assert _found(made, performance, "Performance.Ended")["outcome"] == "timed-out"


def test_a_step_with_no_timeout_has_no_deadline_to_resume_at(repo: Repo) -> None:
    made, performance, _, _ = _waiting(repo)
    made.now = NOW + timedelta(days=30)
    with pytest.raises(TroupeError) as refused:
        _resume(made, performance)
    assert refused.value.code == "performance.not-due"
    assert "no deadline" in refused.value.problem
    assert "troupe done" in refused.value.fix
    assert f"troupe discard {performance[:8]}" in refused.value.fix


def test_done_after_the_deadline_before_any_resume_is_the_persons(repo: Repo) -> None:
    made, performance, run, _ = _waiting(repo, timeout="2h")
    made.now = NOW + timedelta(hours=3)
    _done(made, performance, exit="approve")
    exited = _found(made, run, "Run.Exited")
    assert (exited["exit"], exited["_lineage"]["actor"]["id"]) == ("approve", "sam@example.com")


# Requirement: A person step's branch is cleaned up when its changes settle


def _branches(repo: Repo) -> str:
    return repo.git("for-each-ref", "--format=%(refname:short)", "refs/heads/troupe/").strip()


def test_the_landing_removes_the_steps_worktree_and_deletes_its_branch(repo: Repo) -> None:
    made, performance, _, worktree = _waiting(repo)
    _commit(repo, worktree, "post.md", "# post\n\nEdited.\n")
    _done(made, performance, exit="approve", commit=f"troupe/{performance}/review-1")
    assert not worktree.exists()
    assert _branches(repo) == ""


def test_work_on_a_branch_of_the_persons_own_deletes_troupes_branch_and_keeps_theirs(
    repo: Repo,
) -> None:
    made, performance, _, worktree = _waiting(repo)
    # The person's own branch from the step's, as status says (git checks a branch out once).
    repo.git("-C", str(worktree), "switch", "-q", "-c", "mine")
    _commit(repo, worktree, "post.md", "# post\n\nEdited.\n")
    _done(made, performance, exit="approve", commit="mine")
    assert _branches(repo) == ""
    notices = [u["notice"]["code"] for u in made.updates if u.get("kind") == "notice"]
    assert "step.branch-kept" not in notices
    assert repo.git("branch", "--list", "mine").strip()


def test_discarding_a_waiting_step_removes_its_worktree_and_branch(repo: Repo) -> None:
    made, performance, run, worktree = _waiting(repo)
    result = settle(made, discard, m.DiscardRequest.from_data({"run": performance}))
    check(result.to_data(), "discard-result.schema.json")
    branch = f"troupe/{performance}/review-1"
    assert result.branches == [m.DiscardedBranch(name=branch, deleted=True)]
    assert _found(made, run, "Run.Ended")["outcome"] == {"outcome": "cancelled"}
    assert _found(made, performance, "Performance.Ended")["outcome"] == "rejected"
    assert not worktree.exists()
    assert _branches(repo) == ""


def test_a_branch_that_moved_after_done_is_kept_with_a_notice(repo: Repo) -> None:
    made, performance, _, worktree = _waiting(repo, next={"approve": "stop", "reject": "discard"})
    branch = f"troupe/{performance}/review-1"
    _commit(repo, worktree, "post.md", "# post\n\nEdited.\n")
    _done(made, performance, exit="approve", commit=branch)
    _commit(repo, worktree, "post.md", "# post\n\nLater.\n")
    result = settle(made, discard, m.DiscardRequest.from_data({"run": performance}))
    assert _branches(repo) == branch
    [reached] = result.branches
    assert (reached.name, reached.deleted) == (branch, False)
    notices = [u["notice"] for u in made.updates if u.get("kind") == "notice"]
    [kept] = [n for n in notices if n["code"] == "step.branch-kept"]
    assert "has moved on" in kept["problem"]
    assert f"{reached.reason}." in kept["problem"]


# Requirement: Status tells a role's holders where to go


def _status(made: Harness, **given: Any) -> dict[str, Any]:  # noqa: ANN401
    result: m.StatusResult = settle(made, status, m.StatusRequest.from_data(given))
    data = result.to_data()
    check(data, "status-result.schema.json")
    return data


def test_status_lists_the_waiting_step_for_its_holder_with_where_to_work(repo: Repo) -> None:
    made, performance, run, _ = _waiting(repo, timeout="2h")
    [step] = _status(made)["steps"]
    assert step["run"] == run
    assert (step["role"], step["holders"], step["yours"]) == ("editor", ["sam"], True)
    assert step["branch"] == f"troupe/{performance}/review-1"
    assert step["exits"] == ["approve", "reject"]
    assert step["overdue"] is False
    lines = render_step(step, you="sam")
    assert "step review waits for you to do it, as editor (held by you)" in lines[0]
    assert f"git switch -c review troupe/{performance}/review-1" in lines[1]
    assert f"troupe done {performance[:8]} --exit approve|reject" in lines[2]


def test_status_names_the_holders_for_someone_else_and_the_overdue_deadline(repo: Repo) -> None:
    made, _, _, _ = _waiting(repo, timeout="2h")
    made.env = {**made.env, **ADA}
    made.now = NOW + timedelta(hours=3)
    [step] = _status(made)["steps"]
    assert step["yours"] is False
    assert step["overdue"] is True
    line = render_step(step)[0]
    assert "waits for a person who holds editor to do it (held by sam)" in line
    assert "overdue since" in line
    assert "resume exits timeout and ends timed-out" in line


def test_a_done_step_is_no_longer_listed(repo: Repo) -> None:
    made, performance, _, _ = _waiting(repo)
    _done(made, performance, exit="approve")
    assert "steps" not in _status(made)


def test_status_shows_a_person_steps_run_waiting_and_done(repo: Repo) -> None:
    made, performance, run, worktree = _waiting(repo)
    data = _status(made, run=performance)
    waiting = "\n".join(render_run({r["runId"]: r for r in data["runs"]}[run]))
    assert f"for a person who holds editor, on the branch troupe/{performance}/review-1" in waiting
    assert "for a person who holds editor\n" in waiting + "\n"
    assert "changes:" not in waiting
    assert "step review: waiting for a person who holds editor" in render_performance_line(
        data["performances"][0]
    )
    _commit(repo, worktree, "post.md", "# post\n\nEdited.\n")
    commit = repo.git("-C", str(worktree), "rev-parse", "HEAD").strip()
    _done(made, performance, exit="approve", commit=f"troupe/{performance}/review-1")
    summary = {r["runId"]: r for r in _status(made, run=performance)["runs"]}[run]
    assert summary["person"] | {"base": "-"} == {
        "role": "editor",
        "base": "-",
        "doneBy": "sam",
        "holder": True,
        "commit": commit,
    }
    done_ = "\n".join(render_run(summary))
    assert f"done by sam, as editor (holds it): commit {commit[:7]}" in done_
    assert "a person's work isn't checked against declared effects" in done_
    assert "a person (editor)" in render_run_line(summary)


# Requirement: troupe done finishes a person step with an exit and a message (more)


def test_with_no_people_configured_anyone_does_it_holding_the_role(repo: Repo) -> None:
    made, performance, run, _ = _waiting(repo, people=False)
    _done(made, performance, exit="approve")
    exited = _found(made, run, "Run.Exited")
    assert (exited["exit"], exited["holder"]) == ("approve", True)
    assert exited["_lineage"]["actor"]["id"] == "sam@example.com"


def test_with_no_people_configured_the_step_is_yours_and_status_mine_lists_it(
    repo: Repo,
) -> None:
    made = _Clocked(repo)
    _cast(made, people=False)
    # perform's result through the client says the step waits for you: anyone may do it.
    request = m.PerformRequest.from_data({"actor": "publish"})
    result = m.PerformResult.from_data(
        asyncio.run(call("perform", request.to_data(), made.session(), lambda _: None))
    )
    assert result.waits == m.Waits(role="editor", holders=[], yours=True)
    performance = result.run.performance_id if result.run is not None else ""
    # status lists it as yours, so --mine keeps it.
    [step] = _status(made, mine=True)["steps"]
    assert (step["performance"], step["holders"], step["yours"]) == (performance, [], True)
    assert "waits for a person who holds editor to do it" in render_step(step, you=None)[0]


def test_a_step_with_the_one_exit_done_takes_it_without_exit(repo: Repo) -> None:
    made, performance, run, _ = _waiting(repo, next="land")
    [step] = _status(made)["steps"]
    assert step["exits"] == ["done"]
    assert "--exit" not in render_step(step, you="sam")[2]
    _done(made, performance)
    assert _found(made, run, "Run.Exited")["exit"] == "done"


def test_rehearsing_a_refusal_reports_it_and_records_nothing(repo: Repo) -> None:
    made, performance, run, _ = _waiting(repo)
    made.env = {**made.env, "TROUPE_ACTOR": "human:bob@example.com"}
    refused = _refused(made, performance, exit="approve", rehearse=True)
    assert refused.code == "step.not-held"
    assert [name for name, _ in events(made, run) if name == "Run.Ended"] == []


def test_done_at_a_performance_waiting_on_a_question_is_refused_naming_answer(
    repo: Repo,
) -> None:
    made = _Clocked(repo)
    _cast(made)
    store = git_service(made.repo, env={**ADA, **made.env})
    asking = {
        "start": "confirm",
        "steps": {
            "confirm": {
                "tool": "ask",
                "with": {
                    "headline": "Ship it?",
                    "synopsis": "The post is written.",
                    "to": "editor",
                    "answer": {"type": "yes-no"},
                },
            }
        },
    }
    record_change(store, [(["flows", "asking"], asking)])
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("asking")
    last = run_flow(made, "asking")
    made.env = {**made.env, **SAM_ENV}
    refused = _refused(made, last.performance_id)
    assert refused.code == "step.not-waiting"
    assert "troupe answer" in refused.problem + refused.fix


def test_performs_timeout_gives_a_person_step_no_deadline(repo: Repo) -> None:
    made = _Clocked(repo)
    _cast(made)
    asked = m.PerformRequest.from_data({"actor": "publish", "timeout": "5m"})
    result = asyncio.run(perform(asked, made.session(), made.send, backends=made.backends()))
    assert result.run is not None
    _, review = runs_of(made, result.run.performance_id)
    assert "until" not in _found(made, review, "Run.Paused")["cue"]


def test_the_landings_approvals_name_the_person_their_role_and_holder(repo: Repo) -> None:
    made, performance, _, _ = _waiting(repo)
    _done(made, performance, exit="approve")
    approvals = [
        approval
        for stream in (performance, *runs_of(made, performance))
        for _, data in events(made, stream)
        for approval in data["_lineage"].get("approvals") or []
    ]
    by_step = {approval["step"]: approval for approval in approvals if "step" in approval}
    assert by_step["write"]["exit"] == "done"
    review = by_step["review"]
    assert (review["exit"], review["role"], review["holder"]) == ("approve", "editor", True)
    assert review["actor"]["id"] == "sam@example.com"
    assert review["visit"] == 1
    assert review["actor"]["person"]["handle"] == "sam"
    assert [a["landing"] for a in approvals if "landing" in a] == [{"outcome": "clean"}]


def test_the_landings_approval_of_an_override_says_its_doer_doesnt_hold_the_role(
    repo: Repo,
) -> None:
    made, performance, _, _ = _waiting(repo)
    made.env = {**made.env, **ADA}
    _done(made, performance, exit="approve", override=True)
    approvals = [
        approval
        for stream in (performance, *runs_of(made, performance))
        for _, data in events(made, stream)
        for approval in data["_lineage"].get("approvals") or []
    ]
    [review] = [approval for approval in approvals if approval.get("step") == "review"]
    assert (review["role"], review["holder"]) == ("editor", False)
    assert review["actor"]["id"] == "ada@example.com"


# Requirement: An agent step after a person step builds on the person's commit; a person step's
# message is the next step's brief


def test_an_agent_after_a_person_builds_on_their_commit_and_is_told_what_they_did(
    repo: Repo,
) -> None:
    made = _Clocked(repo)
    actor(made, "writer", INIT, write("post.md", "# post\n"), OK)
    actor(made, "polisher", INIT, write("notes.md", "polished\n"), OK)
    store = git_service(made.repo, env={**ADA, **made.env})
    flow = {
        "start": "write",
        "steps": {
            "write": {"performer": "writer", "next": "review"},
            "review": {
                "performer": "editor",
                "next": {"approve": "polish", "reject": "discard"},
            },
            "polish": {"performer": "polisher", "next": "land"},
        },
    }
    record_change(
        store, [(["roles"], EDITOR), (["people", "sam"], SAM), (["flows", "publish"], flow)]
    )
    flush(made.repo.path, read_config(store).config, {})
    made.repo.commit_all("config")
    performance = run_flow(made, "publish").performance_id
    _, review = runs_of(made, performance)
    worktree = repo.path / _found(made, review, "Run.Started")["workspace"]["path"]
    made.env = {**made.env, **SAM_ENV}
    branch = f"troupe/{performance}/review-1"
    _commit(repo, worktree, "post.md", "# post\n\nEdited by sam.\n")
    _done(made, performance, exit="approve", commit=branch, message="Tightened the intro")
    _, _, polish = runs_of(made, performance)
    started = _found(made, polish, "Run.Started")
    # polish is built on review's run, and told who did review, as which role, how, and why.
    assert started["workspace"]["builtOn"] == review
    told = made.backends().artifact_store(made.session()).read(started["direction"])
    brief = told.decode("utf-8")
    assert "Tightened the intro" in brief
    assert "sam" in brief
    assert "editor" in brief
    assert "approve" in brief
    assert "post.md" in brief
    # The landing holds sam's commit and polish's work on it; later work settling deletes
    # review's branch and worktree.
    assert _found(made, performance, "Performance.Ended")["outcome"] == "completed"
    assert (repo.path / "post.md").read_text("utf-8") == "# post\n\nEdited by sam.\n"
    assert (repo.path / "notes.md").read_text("utf-8") == "polished\n"
    assert not worktree.exists()
    assert _branches(repo) == ""


def test_an_exit_routed_to_discard_removes_the_steps_worktree_and_branch(repo: Repo) -> None:
    made, performance, run, worktree = _waiting(repo)
    _commit(repo, worktree, "post.md", "# post\n\nEdited.\n")
    _done(
        made,
        performance,
        exit="reject",
        commit=f"troupe/{performance}/review-1",
        message="Not this one",
    )
    assert _found(made, run, "Run.Exited")["exit"] == "reject"
    assert _found(made, performance, "Performance.Ended")["outcome"] == "rejected"
    assert not worktree.exists()
    assert _branches(repo) == ""
    assert not (repo.path / "post.md").exists()


# Requirement: A person step's branch is cleaned up when its changes settle (more)


def test_a_branch_deleted_by_hand_is_nothing_to_do_when_the_work_lands(repo: Repo) -> None:
    made, performance, _, worktree = _waiting(repo)
    branch = f"troupe/{performance}/review-1"
    commit = _commit(repo, worktree, "post.md", "# post\n\nEdited.\n")
    repo.git("-C", str(worktree), "switch", "-q", "--detach")
    repo.git("branch", "-D", branch)
    _done(made, performance, exit="approve", commit=commit)
    assert not worktree.exists()
    assert (repo.path / "post.md").read_text("utf-8") == "# post\n\nEdited.\n"
    notices = [u["notice"]["code"] for u in made.updates if u.get("kind") == "notice"]
    assert "step.branch-kept" not in notices
