"""An actor offered pausing tools runs only on a runner that can resume: perform and perform
--rehearse refuse it at planning, before anything is recorded (spec: actors, "An actor offered
tools runs on a runner that can resume" and "An actor offered ask runs on a runner that can
resume"; runner-resume design D1, D3, D12).

Every runner troupe ships can resume since #655, so these tests patch Claude Code's entry to one
that can't (claude-code-resume task 2.2). A Claude Code actor as it ships is rehearsed with its
tools (spec: claude-code-pausing, "The Claude Code runner can carry a run on")."""

import dataclasses

import pytest

from cli_runs_shared import cli, repo_fixture  # noqa: F401
from gitrepo import Repo
from storetesting import git_service
from troupe.core import interim
from troupe.core.config import aggregate
from troupe.core.exit_codes import ExitCode

SCRIPT = '[{"exit": 0}]'
CANNOT_PAUSE = "'reviewer' is offered wait mid-step, but its runner, claude-code, can't pause"


@pytest.fixture
def cant_resume(monkeypatch: pytest.MonkeyPatch) -> None:
    entry = dataclasses.replace(interim.RUNNERS["claude-code"], resumes=False)
    monkeypatch.setitem(interim.RUNNERS, "claude-code", entry)


def _set(*assignments: str) -> None:
    code, _, err = cli("config", "set", *assignments)
    assert code == 0, err


def _actors(repo: Repo) -> None:
    """reviewer, on Claude Code (patched, by ``cant_resume``, to a runner that can't resume),
    offered wait; tester, on the scripted runner, which can, offered wait too. Both work in
    worktrees, made at the commit this makes."""
    repo.write("README.md", "a theatre\n")
    repo.commit_all()
    _set(
        "actors.reviewer.runner=claude-code",
        "actors.reviewer.expect=[]",
        'actors.reviewer.tools=["wait"]',
        "actors.tester.runner=scripted",
        "actors.tester.expect=[]",
        f"actors.tester.options.script.steps={SCRIPT}",
        'actors.tester.tools=["wait"]',
    )


def _recorded(repo: Repo) -> int:
    """How many config events the theatre has: performing records nothing in it, and a refused
    perform no run either."""
    return len(git_service(repo).history(aggregate.STREAM))


def _no_runs(repo: Repo) -> bool:
    return not (repo.path / ".troupe" / "local" / "runs").exists()


@pytest.mark.usefixtures("cant_resume")
def test_a_claude_code_actor_offered_wait_is_refused_by_rehearse_naming_it_all(
    repo: Repo,
) -> None:
    _actors(repo)
    before = _recorded(repo)
    code, out, err = cli("perform", "reviewer", "--rehearse")
    assert (code, out) == (ExitCode.FAILURE, "")
    assert CANNOT_PAUSE in err
    can = ", ".join(sorted(name for name, entry in interim.RUNNERS.items() if entry.resumes))
    assert f"Run it on a runner that can ({can})" in err
    assert "unset actors.reviewer.tools" in err
    assert _recorded(repo) == before
    assert _no_runs(repo)


@pytest.mark.usefixtures("cant_resume")
def test_a_claude_code_actor_offered_wait_is_refused_by_perform_before_anything_is_recorded(
    repo: Repo,
) -> None:
    _actors(repo)
    before = _recorded(repo)
    code, out, err = cli("perform", "reviewer")
    assert (code, out) == (ExitCode.FAILURE, "")
    assert CANNOT_PAUSE in err
    assert _recorded(repo) == before
    assert _no_runs(repo)


def test_an_actor_on_a_runner_that_can_resume_is_rehearsed_with_its_tools(repo: Repo) -> None:
    _actors(repo)
    code, out, err = cli("perform", "tester", "--rehearse")
    assert code == ExitCode.WOULD_CHANGE, err
    assert "would perform tester" in out


@pytest.mark.usefixtures("cant_resume")
def test_the_same_actor_in_a_flow_step_that_lists_no_tools_isnt_refused(repo: Repo) -> None:
    _actors(repo)
    _set(
        "flows.review.start=tester",
        "flows.review.steps.tester.performer=tester",
        "flows.review.steps.tester.next=reviewer",
        "flows.review.steps.reviewer.performer=reviewer",
        "flows.review.steps.reviewer.tools=[]",
    )
    code, out, err = cli("perform", "review", "--rehearse")
    assert code == ExitCode.WOULD_CHANGE, err
    assert "reviewer" in out


@pytest.mark.usefixtures("cant_resume")
def test_a_flow_step_that_offers_wait_to_a_claude_code_actor_is_refused_naming_the_step(
    repo: Repo,
) -> None:
    _actors(repo)
    code, _, err = cli("config", "unset", "actors.reviewer.tools")
    assert code == 0, err
    _set(
        "flows.review.start=tester",
        "flows.review.steps.tester.performer=tester",
        "flows.review.steps.tester.next=reviewer",
        "flows.review.steps.reviewer.performer=reviewer",
        'flows.review.steps.reviewer.tools=["wait"]',
    )
    before = _recorded(repo)
    code, out, err = cli("perform", "review", "--rehearse")
    assert (code, out) == (ExitCode.FAILURE, "")
    assert "step reviewer's actor 'reviewer' is offered wait mid-step" in err
    assert "set flows.review.steps.reviewer.tools to []" in err
    assert _recorded(repo) == before
    assert _no_runs(repo)


def test_a_claude_code_actor_offered_wait_is_rehearsed_as_it_ships(repo: Repo) -> None:
    # Claude Code can resume (#655): rehearsing it with wait isn't refused.
    _actors(repo)
    assert interim.RUNNERS["claude-code"].resumes
    code, out, err = cli("perform", "reviewer", "--rehearse")
    assert "actor.cannot-pause" not in err
    assert CANNOT_PAUSE not in err
    assert code == ExitCode.WOULD_CHANGE, err
    assert "would perform reviewer" in out


@pytest.mark.usefixtures("cant_resume")
def test_an_actor_offered_ask_on_a_runner_that_cant_resume_is_refused_naming_it_all(
    repo: Repo,
) -> None:
    # spec: actors, "An actor offered ask runs on a runner that can resume" (mid-step-ask).
    _actors(repo)
    _set('actors.reviewer.tools=["ask"]')
    before = _recorded(repo)
    code, out, err = cli("perform", "reviewer", "--rehearse")
    assert (code, out) == (ExitCode.FAILURE, "")
    assert "'reviewer' is offered ask mid-step, but its runner, claude-code, can't pause" in err
    assert _recorded(repo) == before
    assert _no_runs(repo)


def test_a_claude_code_actor_offered_ask_is_rehearsed_as_it_ships(repo: Repo) -> None:
    # Claude Code can resume (#655), so its agent is offered ask as on any runner that can.
    _actors(repo)
    _set('actors.reviewer.tools=["ask"]')
    code, out, err = cli("perform", "reviewer", "--rehearse")
    assert "actor.cannot-pause" not in err
    assert code == ExitCode.WOULD_CHANGE, err
    assert "would perform reviewer" in out
