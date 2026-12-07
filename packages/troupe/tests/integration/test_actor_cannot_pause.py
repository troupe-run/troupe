"""An actor offered pausing tools runs only on a runner that can resume: perform and perform
--rehearse refuse it at planning, before anything is recorded (spec: actors, "An actor offered
tools runs on a runner that can resume"; runner-resume design D1, D3, D12)."""

from cli_runs_shared import cli, repo_fixture  # noqa: F401
from gitrepo import Repo
from storetesting import git_service
from troupe.core import interim
from troupe.core.config import aggregate
from troupe.core.exit_codes import ExitCode

SCRIPT = '[{"exit": 0}]'
CANNOT_PAUSE = "'reviewer' is offered wait mid-step, but its runner, claude-code, can't pause"


def _set(*assignments: str) -> None:
    code, _, err = cli("config", "set", *assignments)
    assert code == 0, err


def _actors(repo: Repo) -> None:
    """reviewer, on Claude Code, which can't resume, offered wait; tester, on the scripted runner,
    which can, offered wait too. Both work in worktrees, made at the commit this makes."""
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


def test_the_same_actor_in_a_flow_step_that_lists_no_tools_isnt_refused(repo: Repo) -> None:
    _actors(repo)
    _set('flows.review.steps=[{"actor": "tester"}, {"actor": "reviewer", "tools": []}]')
    code, out, err = cli("perform", "review", "--rehearse")
    assert code == ExitCode.WOULD_CHANGE, err
    assert "reviewer" in out


def test_a_flow_step_that_offers_wait_to_a_claude_code_actor_is_refused_naming_the_step(
    repo: Repo,
) -> None:
    _actors(repo)
    code, _, err = cli("config", "unset", "actors.reviewer.tools")
    assert code == 0, err
    _set('flows.review.steps=[{"actor": "tester"}, {"actor": "reviewer", "tools": ["wait"]}]')
    before = _recorded(repo)
    code, out, err = cli("perform", "review", "--rehearse")
    assert (code, out) == (ExitCode.FAILURE, "")
    assert "step 2's actor 'reviewer' is offered wait mid-step" in err
    assert "set step 2's tools to [] in flows.review.steps" in err
    assert _recorded(repo) == before
    assert _no_runs(repo)
