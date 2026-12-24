"""Other commands refused at a person's step say what it waits for and name troupe done: accept,
diff of its run, answer, and discard of one of its runs (person-steps design D4; review of
bc8b6adf). troupe resume is named only when the step has a deadline, since before then, or with
none, resume is refused too."""

from pathlib import Path
from typing import Any

import pytest

from configrecording import record_change
from flowtesting import ADA, actor, run_flow, runs_of, settle
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.client import messages as m
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config
from troupe.core.errors import TroupeError
from troupe.core.runs import changes
from troupe.core.runs.answer import answer

SAM = {"emails": ["sam@example.com"], "roles": ["editor"]}
WAITS = "waits for a person who holds editor to do step review"


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    made = committed(tmp_path)
    made.git("config", "user.name", "Ada")
    made.git("config", "user.email", "ada@example.com")
    return made


def _waiting(repo: Repo, **review: Any) -> tuple[Harness, str, str, str]:  # noqa: ANN401
    """publish waiting at review, a person's step for editor: the harness, the performance,
    write's run and review's."""
    made = Harness(repo)
    actor(made, "writer", INIT, write("post.md", "# post\n"), OK)
    flow = {
        "start": "write",
        "steps": {
            "write": {"performer": "writer", "next": "review"},
            "review": {"performer": "editor", "next": {"approve": "land", "reject": "discard"}}
            | review,
        },
    }
    store = git_service(repo, env={**ADA, **made.env})
    record_change(
        store,
        [
            (["roles"], {"editor": {"description": "Edits drafts"}}),
            (["people", "sam"], SAM),
            (["flows", "publish"], flow),
        ],
    )
    flush(repo.path, read_config(store).config, {})
    repo.commit_all("config")
    performance = run_flow(made, "publish").performance_id
    first, second = runs_of(made, performance)
    return made, performance, first, second


def _refused(made: Harness, handler: Any, request: Any) -> TroupeError:  # noqa: ANN401
    with pytest.raises(TroupeError) as refused:
        settle(made, handler, request)
    return refused.value


def _names_done_not_resume(refusal: TroupeError, performance: str) -> None:
    assert f"troupe done {performance[:8]} --exit approve|reject" in refusal.fix
    assert "troupe resume" not in refusal.fix
    assert f"troupe discard {performance[:8]}" in refusal.fix


def test_accept_at_a_step_with_no_deadline_names_done_and_not_resume(repo: Repo) -> None:
    made, performance, _, review = _waiting(repo)
    refusal = _refused(made, changes.accept, m.AcceptRequest.from_data({"run": performance}))
    assert refusal.code == "performance.waiting"
    assert f"Performance {performance} {WAITS}: its work is kept" in refusal.problem
    _names_done_not_resume(refusal, performance)
    assert refusal.details == {"performance": performance, "run": review}


def test_accept_at_a_step_with_a_deadline_names_resume_once_it_has_passed(repo: Repo) -> None:
    made, performance, _, _ = _waiting(repo, timeout="2h")
    refusal = _refused(made, changes.accept, m.AcceptRequest.from_data({"run": performance}))
    assert f"{WAITS}, by " in refusal.problem
    assert "its deadline" in refusal.problem
    assert f"once its deadline has passed, troupe resume {performance[:8]}" in refusal.fix
    assert "--now" not in refusal.fix
    assert "until" in refusal.details


def test_diff_of_the_persons_run_says_done_captures_its_changes(repo: Repo) -> None:
    made, performance, _, review = _waiting(repo)
    refusal = _refused(made, changes.diff, m.DiffRequest.from_data({"run": review}))
    assert refusal.code == "run.not-ended"
    assert WAITS in refusal.problem
    assert "is the person's step, and its changes are captured only when troupe done" in (
        refusal.problem
    )
    assert "mid-step" not in refusal.problem
    _names_done_not_resume(refusal, performance)


def test_answer_at_a_persons_step_says_what_it_waits_for(repo: Repo) -> None:
    made, performance, _, _ = _waiting(repo)
    request = m.AnswerRequest.from_data({"run": performance, "value": "yes", "reason": "ok"})
    refusal = _refused(made, answer, request)
    assert refusal.code == "performance.not-asking"
    assert f"has no open question: it {WAITS}." in refusal.problem
    _names_done_not_resume(refusal, performance)


def test_discarding_one_of_its_runs_names_done(repo: Repo) -> None:
    made, performance, write_run, _ = _waiting(repo)
    refusal = _refused(made, changes.discard, m.DiscardRequest.from_data({"run": write_run}))
    assert refusal.code == "performance.settled-whole"
    _names_done_not_resume(refusal, performance)
