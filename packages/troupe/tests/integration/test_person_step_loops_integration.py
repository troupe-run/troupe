"""A person's step round a loop, in process against a real git theatre through the scripted runner:
an ``amend`` sends the work back to ``write``, which is told what the person said, and the
second visit of ``review`` waits on its own branch ``review-2``, built on the work so far; a step
whose deadline passes routes its ``timeout`` exit back the same way; an exit to a step that has had
its visit limit's runs is refused unless overridden (spec: person-steps, "troupe prepares a person
step's branch and worktree", "A second visit", "An exit to a step at its visit limit"; flows, "A
person step's message is the next step's brief"; person-steps design D4, D9, D14, D19; step-loops
design D6). Its read-back in a later step's worktree is validated against step.schema.json."""

import dataclasses
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from client_schemas import check
from configrecording import record_change
from flowtesting import ADA, actor, events, run_flow, runs_of, settle
from gitrepo import Repo
from protocol_schemas import PROTOCOL_BASE, SCRIPTED, validator_for
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.errors import TroupeError
from troupe.core.runs.changes import discard
from troupe.core.runs.done import done
from troupe.core.runs.resume import resume
from troupe.core.workspaces import HISTORY

STEP = validator_for(PROTOCOL_BASE + "performance/step.schema.json", SCRIPTED)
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


def _publish(
    repo: Repo,
    write_visits: int | None = None,
    *,
    reads: bool = False,
    **review: Any,  # noqa: ANN401
) -> _Clocked:
    """``write`` by ``writer`` goes on to ``review``, sam's as ``editor``, whose ``approve`` lands
    and whose ``amend`` sends the work back to ``write``, which may run ``write_visits`` times.
    With ``reads``, writer first reads the earlier steps with ``Steps``."""
    made = _Clocked(repo)
    steps_call = ({"tool": {"name": "Steps", "input": {}}},) if reads else ()
    actor(made, "writer", INIT, *steps_call, write("post.md", "# post\n"), OK)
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
    return listed.split()


def test_an_amend_sends_the_work_back_and_the_second_visit_has_its_own_branch(
    repo: Repo,
) -> None:
    made = _publish(repo)
    performance = run_flow(made, "publish").performance_id
    _, first = runs_of(made, performance)
    made.env = {**made.env, **SAM_ENV}
    _commit(repo, _worktree(made, first), "notes.md", "Shorten the intro.\n")
    _done(
        made,
        performance,
        exit="amend",
        commit=f"troupe/{performance}/review-1",
        message="The intro is too long",
    )
    _, _, rewrite, second = runs_of(made, performance)
    # write runs again, told who did review, the exit, and what they said.
    started = _found(made, rewrite, "Run.Started")
    assert (started["step"], started["came_from"]) == ("write", {"run": first, "exit": "amend"})
    told = made.backends().artifact_store(made.session()).read(started["direction"])
    brief = told.decode("utf-8")
    assert "done by sam, as editor, with the exit amend" in brief
    assert "What sam said: The intro is too long" in brief
    assert "notes.md" in brief
    # review's second visit waits on review-2, built on the work so far after write's second
    # run: sam's notes from the first visit are in it.
    again = _found(made, second, "Run.Started")
    assert again["workspace"]["branch"] == f"troupe/{performance}/review-2"
    assert again["workspace"]["builtOn"] == rewrite
    worktree = _worktree(made, second)
    assert (worktree / "notes.md").read_text("utf-8") == "Shorten the intro.\n"
    # It reads review's first visit back as a person's, saying who did it.
    read = json.loads((worktree / HISTORY / "2-review" / "step.json").read_text("utf-8"))
    assert list(STEP.iter_errors(read)) == []
    assert (read["kind"], read["performer"], read["person"], read["exit"]) == (
        "person",
        "editor",
        {"by": "sam", "holder": True},
        "amend",
    )
    # The first visit's branch is kept until the work it's part of settles (design D5).
    assert _branches(repo) == [f"troupe/{performance}/review-{visit}" for visit in (1, 2)]
    _done(made, performance, exit="approve", message="Reads well")
    assert _found(made, performance, "Performance.Ended")["outcome"] == "completed"
    assert (repo.path / "notes.md").read_text("utf-8") == "Shorten the intro.\n"
    assert _branches(repo) == []
    assert not worktree.exists()


def test_an_agent_after_a_persons_step_reads_it_with_steps_naming_who_did_it(repo: Repo) -> None:
    """spec: step-tools, "A person's step before an agent's"; person-steps design D20."""
    made = _publish(repo, reads=True)
    performance = run_flow(made, "publish").performance_id
    made.env = {**made.env, **SAM_ENV}
    _done(made, performance, exit="amend", message="The intro is too long")
    rewrite = runs_of(made, performance)[2]
    [listed] = [
        state["event"]["outputSummary"]
        for topic, state in events(made, rewrite)
        if topic == "Run.Reported" and state["event"]["type"] == "tool_result"
    ]
    assert listed.splitlines()[0].startswith("write (#1): performer writer, succeeded, exit done")
    assert listed.splitlines()[2].startswith(
        "review (#2): role editor, done by sam, succeeded, exit amend"
    )


def test_discarding_at_a_second_visit_reports_both_visits_branches(repo: Repo) -> None:
    # The second visit's branch goes with its worktree; the first's, whose work went on, with
    # the sweep after it. discard's result names both (person-steps design D5).
    made = _publish(repo)
    performance = run_flow(made, "publish").performance_id
    _, first = runs_of(made, performance)
    made.env = {**made.env, **SAM_ENV}
    _commit(repo, _worktree(made, first), "notes.md", "Shorten the intro.\n")
    _done(made, performance, exit="amend", commit=f"troupe/{performance}/review-1", message="Long")
    result = settle(made, discard, m.DiscardRequest.from_data({"run": performance}))
    check(result.to_data(), "discard-result.schema.json")
    assert sorted((branch.name, branch.deleted) for branch in result.branches or []) == [
        (f"troupe/{performance}/review-{visit}", True) for visit in (1, 2)
    ]
    assert _branches(repo) == []


def test_an_overdue_step_routed_back_waits_again_on_its_next_visit(repo: Repo) -> None:
    made = _publish(repo, timeout="2h", next={"approve": "land", "timeout": "write"})
    performance = run_flow(made, "publish").performance_id
    _, first = runs_of(made, performance)
    made.now = NOW + timedelta(hours=3)
    settle(made, resume, m.ResumeRequest.from_data({"run": performance}))
    exited = _found(made, first, "Run.Exited")
    assert (exited["exit"], exited["role"], exited["holder"]) == ("timeout", "editor", True)
    _, _, rewrite, second = runs_of(made, performance)
    assert _found(made, rewrite, "Run.Started")["came_from"] == {"run": first, "exit": "timeout"}
    again = _found(made, second, "Run.Started")
    assert again["workspace"]["branch"] == f"troupe/{performance}/review-2"
    # The first visit's branch is kept until the work so far settles (design D5).
    assert _branches(repo) == [f"troupe/{performance}/review-{visit}" for visit in (1, 2)]
    paused = _found(made, second, "Run.Paused")
    assert paused["cue"]["kind"] == "step"
    # Its deadline counts from its own visit's start.
    assert datetime.fromisoformat(paused["cue"]["until"]) == made.now + timedelta(hours=2)


# Requirement: An exit to a step at its visit limit


def _at_the_limit(repo: Repo) -> tuple[_Clocked, str, str]:
    """review waits for sam, and write, which amend goes back to, may run only once."""
    made = _publish(repo, write_visits=1)
    performance = run_flow(made, "publish").performance_id
    _, review = runs_of(made, performance)
    made.env = {**made.env, **SAM_ENV}
    return made, performance, review


@pytest.mark.parametrize("rehearse", [False, True], ids=["done", "rehearsal"])
def test_an_exit_to_a_step_at_its_visit_limit_is_refused_naming_the_open_exits(
    repo: Repo, rehearse: bool
) -> None:
    made, performance, review = _at_the_limit(repo)
    given = {"exit": "amend", "message": "Still too long"} | (
        {"rehearse": True} if rehearse else {}
    )
    with pytest.raises(TroupeError) as refused:
        _done(made, performance, **given)
    error = refused.value
    assert error.code == "step.visit-limit"
    assert "chose its exit amend, which goes to step write" in error.problem
    assert "already run 1 time in this performance, its visit limit (set by write's visits)" in (
        error.problem
    )
    assert "The exit still open is approve." in error.problem
    short = performance[:8]
    assert f'troupe done {short} --exit approve --message "Still too long"' in error.fix
    assert f'troupe done {short} --exit amend --message "Still too long" --override' in error.fix
    assert "failed (reason visit-limit)" in error.fix
    # Nothing is recorded: review still waits, on its branch.
    assert [name for name, _ in events(made, review) if name in ("Run.Ended", "Run.Exited")] == []
    assert _branches(repo) == [f"troupe/{performance}/review-1"]


def test_overriding_the_visit_limit_fails_the_step_as_the_person(repo: Repo) -> None:
    made, performance, review = _at_the_limit(repo)
    _done(made, performance, exit="amend", message="Still too long", override=True)
    exited = _found(made, review, "Run.Exited")
    assert (exited["exit"], exited["reason"]) == ("failed", "visit-limit")
    assert exited["visitLimit"] == {"step": "write", "visit": 2, "limit": 1, "chose": "amend"}
    # sam holds editor: overriding the limit says nothing about the role.
    assert (exited["role"], exited["holder"]) == ("editor", True)
    assert exited["_lineage"]["actor"]["id"] == "sam@example.com"
    # failed isn't routed, so the performance fails, and write doesn't run again.
    assert _found(made, performance, "Performance.Ended")["outcome"] == "failed"
    assert len(runs_of(made, performance)) == 2


def test_rehearsing_the_override_shows_the_failed_exit_and_records_nothing(repo: Repo) -> None:
    made, performance, review = _at_the_limit(repo)
    result = _done(
        made, performance, exit="amend", message="Still too long", override=True, rehearse=True
    )
    check(result.to_data(), "done-result.schema.json")
    doing = result.doing
    assert (doing.exit, doing.goes, doing.holder) == ("failed", "failed", True)
    assert doing.visit_limit.to_data() == {
        "step": "write",
        "visit": 2,
        "limit": 1,
        "chose": "amend",
    }
    assert [name for name, _ in events(made, review) if name == "Run.Ended"] == []


def test_troupes_timeout_to_a_step_at_its_visit_limit_fails_the_step_as_troupe(
    repo: Repo,
) -> None:
    made = _publish(
        repo, write_visits=1, timeout="2h", next={"approve": "land", "timeout": "write"}
    )
    performance = run_flow(made, "publish").performance_id
    _, review = runs_of(made, performance)
    made.now = NOW + timedelta(hours=3)
    settle(made, resume, m.ResumeRequest.from_data({"run": performance}))
    exited = _found(made, review, "Run.Exited")
    assert (exited["exit"], exited["reason"]) == ("failed", "visit-limit")
    assert exited["visitLimit"] == {"step": "write", "visit": 2, "limit": 1, "chose": "timeout"}
    assert exited["_lineage"]["actor"]["kind"] == "system"
    assert _found(made, performance, "Performance.Ended")["outcome"] == "failed"
